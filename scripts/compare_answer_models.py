"""Choose among candidate answer models by the rule fixed before their runs.

Usage: python -m scripts.compare_answer_models --candidate JUDGED --candidate JUDGED [...]
           --prices FILE [--reference JUDGED] [--hand-grades SHEET] [--golden FILE]

Run it from the repository root. Each JUDGED file is a judged file from scripts/judge_answers.py,
whose first line names the run file it judged; that run file is read too, and must still have the
SHA-256 the judged file records. Every file must have been judged by the same judge model and version
on the same golden set.

The rule, with quality first and cost as the tie-breaker:

- The leader is the candidate whose answers state the most facts, over the answerable questions.
- It wins on quality only if it beats each other candidate: more of the questions where the two
  differ have more facts stated by the leader, with a two-sided exact sign test at p <= 0.05.
  Questions where the two state the same number, or where either has a judge error, are left out.
- Otherwise the cheapest per question wins, among the leader and the candidates it doesn't beat.
- A quality win is checked by hand: the report names the questions that decided each test, and with
  --hand-grades their hand grades replace the judge's verdicts and the tests are run again.

A reference run is reported beside the candidates, and is never the leader or the winner.
docs/evaluation.md describes the rule and why it was chosen.
"""

import argparse
import json
import math
import os
import statistics
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from rfc_qa.cli import add_verbose_argument, configure_logging, report_error
from scripts.candidate_test import ALPHA, two_sided_sign_test_p
from scripts.judge_answers import (
    JUDGE_ERROR,
    OLLAMA,
    STATED,
    VERDICTS,
    JudgingError,
    file_sha256,
    judge_label,
    read_run,
    read_sheet,
)
from scripts.score_answers import ABSTAINED, answer_model_label
from scripts.score_retrieval import (
    DEFAULT_GOLDEN,
    OUT_OF_CORPUS,
    ROOT,
    GoldenSetError,
    Question,
    load_golden_set,
    recorded_path,
)

CANDIDATE = "candidate"
REFERENCE = "reference"


class ComparisonError(Exception):
    """A problem that stops the comparison before any decision, ready to show."""


# --- Reading the runs ---


def stored_path(recorded: str) -> str:
    """The path a saved file recorded with ``recorded_path``, as a path to open."""
    if recorded.startswith("~"):
        return os.path.expanduser(recorded)
    return recorded if os.path.isabs(recorded) else os.path.join(ROOT, recorded)


@dataclass
class Entry:
    """One judged run: its facts stated per answerable question and what its run file records."""

    path: str
    role: str
    label: str
    model: str
    run_path: str
    run_sha256: str
    judge: tuple[str, str, str]
    golden_sha256: str
    # Each answerable question's verdicts, in its graded facts' order. A question that wasn't answered
    # has none.
    verdicts: dict[str, list[str]]
    asked: int
    cited: int
    declined: int
    out_of_corpus: int
    median_ms: float | None
    tokens: list[tuple[int, int]] = field(default_factory=list)
    hand_graded: set[tuple[str, int]] = field(default_factory=set)

    def stated(self, question_id: str) -> int:
        return sum(verdict == STATED for verdict in self.verdicts.get(question_id, []))

    def judge_error(self, question_id: str) -> bool:
        return JUDGE_ERROR in self.verdicts.get(question_id, [])

    def total_stated(self) -> int:
        return sum(self.stated(question_id) for question_id in self.verdicts)


def _judge_key(header: Mapping[str, Any]) -> tuple[str, str, str]:
    provider = str(header.get("judge_provider") or OLLAMA)
    version = header.get("judge_model_digest") if provider == OLLAMA else header.get("judge_model_version")
    return provider, str(header.get("judge_model")), str(version)


def _judge_name(judge: tuple[str, str, str]) -> str:
    provider, model, version = judge
    shown = version[:12] if provider == OLLAMA else version
    return f"{judge_label(provider, model)} ({shown})"


def _read_lines(path: str) -> list[dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as file:
            records = [json.loads(line) for line in file if line.strip()]
    except (OSError, ValueError) as exc:
        raise ComparisonError(f"Can't read {path!r}: {exc}") from exc
    if not all(isinstance(record, dict) for record in records):
        raise ComparisonError(f"{path!r} has a line that isn't a JSON object.")
    return records


def read_entry(path: str, role: str, questions: Sequence[Question]) -> Entry:
    """Read a judged file and the run it names, checking that the run is the one judged."""
    records = _read_lines(path)
    if not records or records[0].get("type") != "judged":
        raise ComparisonError(f"{path!r} isn't a judged file: its first line isn't the judging's metadata.")
    header = records[0]
    run_path = stored_path(str(header.get("run")))
    try:
        sha256 = file_sha256(run_path)
    except OSError as exc:
        raise ComparisonError(f"Can't read the run {run_path!r} that {path!r} judged: {exc}") from exc
    if sha256 != header.get("run_sha256"):
        raise ComparisonError(
            f"The run {run_path!r} has changed since {path!r} judged it: its SHA-256 doesn't match."
        )
    try:
        run, _ = read_run(run_path)
    except JudgingError as exc:
        raise ComparisonError(str(exc)) from exc
    run_lines = {line["id"]: line for line in _read_lines(run_path)[1:] if isinstance(line.get("id"), str)}

    by_id = {question.id: question for question in questions}
    missing = [question.id for question in questions if question.id not in run_lines]
    if missing:
        raise ComparisonError(
            f"The run {run_path!r} didn't ask {len(missing)} questions, such as {missing[0]!r}."
        )

    verdicts: dict[str, list[str]] = {}
    for number, record in enumerate(records[1:], start=2):
        question = by_id.get(str(record.get("id")))
        facts = record.get("facts")
        if question is None or not isinstance(facts, list):
            raise ComparisonError(f"{path!r} line {number} isn't a question of the golden set.")
        graded = question.graded_facts()
        if facts and [fact.get("fact") for fact in facts] != [fact.fact for fact in graded]:
            raise ComparisonError(
                f"{path!r} judged question {question.id!r} on facts the golden set doesn't have."
            )
        verdicts[question.id] = [str(fact.get("verdict")) for fact in facts]
    answerable = [question for question in questions if question.kind != OUT_OF_CORPUS]
    unjudged = [question.id for question in answerable if question.id not in verdicts]
    if unjudged:
        raise ComparisonError(
            f"{path!r} has no line for {len(unjudged)} answerable questions, such as {unjudged[0]!r}."
        )

    tokens = []
    times = []
    for line in run_lines.values():
        response = line.get("response")
        timings = response.get("timings") if isinstance(response, dict) else None
        if isinstance(timings, dict):
            prompt, answer = timings.get("prompt_tokens"), timings.get("answer_tokens")
            tokens.append(
                (prompt if isinstance(prompt, int) else 0, answer if isinstance(answer, int) else 0)
            )
            if isinstance(timings.get("generation_ms"), int):
                times.append(timings["generation_ms"])
    out_of_corpus = [question for question in questions if question.kind == OUT_OF_CORPUS]
    return Entry(
        path=path,
        role=role,
        label=answer_model_label(run),
        model=str(run.get("model")),
        run_path=run_path,
        run_sha256=sha256,
        judge=_judge_key(header),
        golden_sha256=str(header.get("golden_sha256")),
        verdicts=verdicts,
        asked=len(run_lines),
        cited=sum(
            isinstance(run_lines[q.id].get("cited_expected"), int) and run_lines[q.id]["cited_expected"] > 0
            for q in answerable
        ),
        declined=sum(run_lines[q.id].get("outcome") == ABSTAINED for q in out_of_corpus),
        out_of_corpus=len(out_of_corpus),
        median_ms=statistics.median(times) if times else None,
        tokens=tokens,
    )


def check_same_judging(entries: Sequence[Entry], golden_sha256: str) -> None:
    """Refuse entries judged by different judges, or on a golden set other than ``golden_sha256``."""
    judges = {entry.judge for entry in entries}
    if len(judges) > 1:
        names = ", ".join(sorted(_judge_name(judge) for judge in judges))
        raise ComparisonError(f"The runs were judged by different judges: {names}. Nothing was compared.")
    for entry in entries:
        if entry.golden_sha256 != golden_sha256:
            raise ComparisonError(
                f"{entry.path!r} was judged on a different golden set from the one given. "
                "Nothing was compared."
            )


# --- Prices ---


@dataclass(frozen=True)
class Price:
    input_per_million: float
    output_per_million: float
    page: str
    date: str


def read_prices(path: str) -> dict[str, Price]:
    """Read the prices file: a ``[models."MODEL"]`` table per model ID, with ``input_per_million`` and
    ``output_per_million`` in US dollars, and the ``page`` and ``date`` they came from."""
    try:
        with open(path, "rb") as file:
            data = tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ComparisonError(f"Can't read the prices file {path!r}: {exc}") from exc
    models = data.get("models")
    if not isinstance(models, dict):
        raise ComparisonError(f'{path!r} isn\'t a prices file: it needs a [models."MODEL"] table per model.')
    prices = {}
    for model, entry in models.items():
        fields = entry if isinstance(entry, dict) else {}
        rates = [_rate(fields.get(key)) for key in ("input_per_million", "output_per_million")]
        page, date = fields.get("page"), fields.get("date")
        if rates[0] is None or rates[1] is None or not isinstance(page, str) or not isinstance(date, str):
            raise ComparisonError(
                f"{path!r}: {model!r} needs input_per_million and output_per_million, numbers of US dollars "
                "at least 0, and the page and date they came from."
            )
        prices[model] = Price(rates[0], rates[1], page, date)
    return prices


def _rate(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value >= 0 else None


def cost_per_question(entry: Entry, price: Price) -> float:
    """The run's recorded input and output tokens at ``price``, over every question asked, in US dollars."""
    total = sum(
        prompt * price.input_per_million + answer * price.output_per_million
        for prompt, answer in entry.tokens
    )
    return total / 1_000_000 / entry.asked


# --- The rule ---


@dataclass(frozen=True)
class Test:
    """The leader against another candidate, on the answerable questions."""

    leader: str
    other: str
    more: tuple[str, ...]
    fewer: tuple[str, ...]
    left_out: tuple[str, ...]

    @property
    def p_value(self) -> float:
        return two_sided_sign_test_p(len(self.more), len(self.fewer))

    @property
    def beats(self) -> bool:
        return len(self.more) > len(self.fewer) and self.p_value <= ALPHA

    # Every answerable question, in golden-set order.
    answerable: tuple[str, ...] = ()

    @property
    def deciding(self) -> tuple[str, ...]:
        """The questions where the two differ, in golden-set order."""
        differ = set(self.more) | set(self.fewer)
        return tuple(question_id for question_id in self.answerable if question_id in differ)


def sign_test(leader: Entry, other: Entry, answerable: Sequence[str]) -> Test:
    more, fewer, left_out = [], [], []
    for question_id in answerable:
        if leader.judge_error(question_id) or other.judge_error(question_id):
            left_out.append(question_id)
        elif leader.stated(question_id) > other.stated(question_id):
            more.append(question_id)
        elif leader.stated(question_id) < other.stated(question_id):
            fewer.append(question_id)
    return Test(leader.label, other.label, tuple(more), tuple(fewer), tuple(left_out), tuple(answerable))


QUALITY = "quality"
COST = "cost"


@dataclass(frozen=True)
class Decision:
    leaders: tuple[str, ...]
    tests: tuple[Test, ...]
    winner: str
    basis: str
    # On cost: the candidates the winner was chosen from.
    pool: tuple[str, ...] = ()


def leaders(candidates: Sequence[Entry]) -> list[Entry]:
    most = max(entry.total_stated() for entry in candidates)
    return [entry for entry in candidates if entry.total_stated() == most]


def decide(
    candidates: Sequence[Entry],
    costs: Mapping[str, float],
    answerable: Sequence[str],
    leading: Sequence[Entry],
) -> Decision:
    """Apply the rule to ``candidates``, with ``leading`` as the leaders."""
    tests = [
        sign_test(leader, other, answerable)
        for leader in leading
        for other in candidates
        if other is not leader
    ]
    quality = [
        leader.label for leader in leading if all(test.beats for test in tests if test.leader == leader.label)
    ]
    names = tuple(leader.label for leader in leading)
    if len(quality) == 1:
        return Decision(names, tuple(tests), quality[0], QUALITY)
    pool = list(names)
    for test in tests:
        if not test.beats and test.other not in pool:
            pool.append(test.other)
    winner = min(pool, key=lambda label: (costs[label], label))
    return Decision(names, tuple(tests), winner, COST, tuple(pool))


# --- Hand grades ---


def apply_hand_grades(entries: Sequence[Entry], sheets: Sequence[str], questions: Sequence[Question]) -> None:
    """Replace the judge's verdicts with each sheet's hand grades, for the run the sheet grades."""
    by_sha = {entry.run_sha256: entry for entry in entries}
    by_id = {question.id: question for question in questions}
    for path in sheets:
        try:
            sheet = read_sheet(path)
        except JudgingError as exc:
            raise ComparisonError(str(exc)) from exc
        entry = by_sha.get(sheet["run_sha256"])
        if entry is None:
            raise ComparisonError(f"{path!r} grades a run that isn't one of the candidates'.")
        for number, grade in enumerate(sheet["grade"], start=1):
            question = by_id.get(str(grade.get("id"))) if isinstance(grade, dict) else None
            position = grade.get("fact") if isinstance(grade, dict) else None
            facts = question.graded_facts() if question is not None else ()
            if (
                question is None
                or not isinstance(position, int)
                or not 1 <= position <= len(facts)
                or grade.get("key_fact") != facts[position - 1].fact
            ):
                raise ComparisonError(f"{path!r} grade {number} isn't a fact of the golden set.")
            if grade.get("verdict") not in VERDICTS:
                raise ComparisonError(
                    f"{path!r} grade {number} has the verdict {grade.get('verdict')!r}: set it to stated, "
                    "missing or contradicted."
                )
            verdicts = entry.verdicts.get(question.id) or []
            if len(verdicts) != len(facts):
                raise ComparisonError(
                    f"{path!r} grades question {question.id!r}, which the run didn't answer."
                )
            verdicts[position - 1] = grade["verdict"]
            entry.hand_graded.add((question.id, position))


def ungraded_deciding(
    tests: Sequence[Test], entries: Mapping[str, Entry], questions: Sequence[Question]
) -> list[str]:
    """Each deciding question of a test, for either run, with a fact the hand grades don't cover."""
    facts = {question.id: len(question.graded_facts()) for question in questions}
    problems = []
    for test in tests:
        for label in (test.leader, test.other):
            entry = entries[label]
            for question_id in test.deciding:
                answered = bool(entry.verdicts.get(question_id))
                covered = all(
                    (question_id, position) in entry.hand_graded
                    for position in range(1, facts[question_id] + 1)
                )
                if answered and not covered:
                    problems.append(f"{label}'s answer to {question_id!r} has no hand grades.")
    return list(dict.fromkeys(problems))


# --- The report ---


def _ratio(count: int, total: int) -> str:
    return f"{count}/{total} ({count / total:.2f})" if total else f"{count}/0"


def format_measures(entries: Sequence[Entry], costs: Mapping[str, float], answerable: int, facts: int) -> str:
    width = max(len("model"), *(len(entry.label) for entry in entries))
    rows = [
        f"{'model':<{width}}  {'role':<9}  {'facts stated':<16}  {'cited':<14}  {'declined':<12}  "
        f"{'median ms':>9}  {'cost/question':>13}"
    ]
    for entry in entries:
        cost = f"${costs[entry.label]:.5f}" if entry.label in costs else "-"
        median = "-" if entry.median_ms is None else f"{entry.median_ms:.0f}"
        rows.append(
            f"{entry.label:<{width}}  {entry.role:<9}  {_ratio(entry.total_stated(), facts):<16}  "
            f"{_ratio(entry.cited, answerable):<14}  {_ratio(entry.declined, entry.out_of_corpus):<12}  "
            f"{median:>9}  {cost:>13}"
        )
    return "\n".join(rows)


def format_tests(tests: Sequence[Test]) -> str:
    rows = []
    for test in tests:
        verdict = "beats" if test.beats else "doesn't beat"
        left_out = f", {len(test.left_out)} left out for a judge error" if test.left_out else ""
        rows.append(
            f"  {test.leader} against {test.other}: more facts on {len(test.more)}, "
            f"fewer on {len(test.fewer)}{left_out}, p = {test.p_value:.4f}, {verdict}"
        )
    return "\n".join(rows)


def format_decision(decision: Decision, costs: Mapping[str, float]) -> str:
    if decision.basis == QUALITY:
        return f"{decision.winner} wins on quality: it beats every other candidate."
    others = [label for label in decision.pool if label != decision.winner]
    among = f", among {', '.join(decision.pool)}" if others else ""
    return (
        f"{decision.winner} wins on cost, at ${costs[decision.winner]:.5f} per question{among}, with no "
        "measurable difference in quality between them."
    )


def hand_check_sheets(
    decision: Decision, entries: Mapping[str, Entry]
) -> list[tuple[Entry, tuple[str, ...]]]:
    """Each run to grade by hand and its deciding questions, in golden-set order: the winner's for every
    test, then each other candidate's for its test. A run's sheet leaves out the questions it didn't
    answer: they state no facts with no verdict to check, and the sheet can't hold them. A run left with
    none has no sheet."""
    tests = [test for test in decision.tests if test.leader == decision.winner]
    union = {question_id for test in tests for question_id in test.deciding}
    order = tests[0].answerable if tests else ()
    sheets = [(entries[decision.winner], tuple(question_id for question_id in order if question_id in union))]
    sheets += [(entries[test.other], test.deciding) for test in tests]
    answered = [
        (entry, tuple(question_id for question_id in questions if entry.verdicts.get(question_id)))
        for entry, questions in sheets
    ]
    return [(entry, questions) for entry, questions in answered if questions]


def hand_check_sheet_path(run_path: str) -> str:
    """``<run stem>.hand-check.grades.toml`` next to the run, so it doesn't take the default sheet's name."""
    stem = os.path.basename(run_path).removesuffix(".jsonl")
    return os.path.join(os.path.dirname(run_path), f"{stem}.hand-check.grades.toml")


def format_hand_check(decision: Decision, entries: Mapping[str, Entry]) -> str:
    lines = [
        "The hand check: write these sheets, grade every entry, then run this comparison again with",
        "--hand-grades SHEET for each of them.",
    ]
    for entry, questions in hand_check_sheets(decision, entries):
        named = " ".join(f"--question {question_id}" for question_id in questions)
        run = recorded_path(entry.run_path)
        lines += [
            "",
            f"  {entry.label}, {len(questions)} questions:",
            f"    python -m scripts.judge_answers sheet {run} --output "
            f"{recorded_path(hand_check_sheet_path(entry.run_path))} {named}",
        ]
    return "\n".join(lines)


# --- The command ---


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.compare_answer_models",
        description="Choose among candidate answer models by facts stated, with cost as the tie-breaker.",
    )
    parser.add_argument(
        "--candidate",
        action="append",
        required=True,
        metavar="JUDGED",
        help="A candidate's judged run. Give two or more.",
    )
    parser.add_argument(
        "--reference",
        action="append",
        default=[],
        metavar="JUDGED",
        help="A judged run reported for information only.",
    )
    parser.add_argument(
        "--prices", required=True, help="The prices file, with each candidate's price per million tokens."
    )
    parser.add_argument(
        "--hand-grades",
        action="append",
        default=[],
        metavar="SHEET",
        help="A graded sheet of a candidate's run, whose verdicts replace the judge's in the hand check.",
    )
    parser.add_argument(
        "--golden", default=DEFAULT_GOLDEN, help="The golden set. Defaults to eval/golden.toml."
    )
    add_verbose_argument(parser)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Compare the candidates: 0 once a winner is chosen, or the hand check is asked for, 1 otherwise."""
    args = _parse_args(argv)
    configure_logging(args.verbose)
    try:
        if len(args.candidate) < 2:
            raise ComparisonError("Give two or more candidates to compare.")
        questions = load_golden_set(args.golden)
        golden_sha256 = file_sha256(args.golden)
        candidates = [read_entry(path, CANDIDATE, questions) for path in args.candidate]
        references = [read_entry(path, REFERENCE, questions) for path in args.reference]
        check_same_judging([*candidates, *references], golden_sha256)
        labels = [entry.label for entry in (*candidates, *references)]
        if len(set(labels)) != len(labels):
            raise ComparisonError(f"Two runs have the same answer model: {', '.join(labels)}.")
        prices = read_prices(args.prices)
        unpriced = [entry.model for entry in candidates if entry.model not in prices]
        if unpriced:
            raise ComparisonError(
                f"The prices file has no price for {', '.join(unpriced)}. Nothing was chosen."
            )
    except (ComparisonError, GoldenSetError, OSError) as exc:
        return report_error(exc)

    costs = {
        entry.label: cost_per_question(entry, prices[entry.model])
        for entry in (*candidates, *references)
        if entry.model in prices
    }
    answerable = [question.id for question in questions if question.kind != OUT_OF_CORPUS]
    facts = sum(len(question.graded_facts()) for question in questions if question.kind != OUT_OF_CORPUS)
    leading = leaders(candidates)
    decision = decide(candidates, costs, answerable, leading)

    judge = _judge_name(candidates[0].judge)
    print(
        f"Answer models compared on {len(questions)} questions, {len(answerable)} of them answerable with "
        f"{facts} facts, judged by {judge}"
    )
    print(f"Prices from {args.prices}")
    print()
    print(format_measures([*candidates, *references], costs, len(answerable), facts))
    print()
    print(f"Leader: {', '.join(decision.leaders)}, with {leading[0].total_stated()} facts stated")
    print()
    print("Tests of the leader, a two-sided exact sign test on facts stated per answerable question, at")
    print(f"p <= {ALPHA}:")
    print(format_tests(decision.tests))
    print()
    print(f"Decision: {format_decision(decision, costs)}")
    if decision.basis != QUALITY:
        if args.hand_grades:
            print()
            print("The leader didn't win on quality, so the hand grades weren't used.")
        return 0

    by_label = {entry.label: entry for entry in candidates}
    if not args.hand_grades:
        print()
        print(format_hand_check(decision, by_label))
        return 0

    try:
        apply_hand_grades(candidates, args.hand_grades, questions)
    except ComparisonError as exc:
        return report_error(exc)
    judged_tests = [test for test in decision.tests if test.leader == decision.winner]
    problems = ungraded_deciding(judged_tests, by_label, questions)
    if problems:
        for message in problems:
            report_error(message)
        return report_error("The hand check needs every deciding answer graded. Nothing was chosen.")
    winner = by_label[decision.winner]
    checked = decide(candidates, costs, answerable, [winner])
    print()
    print("With the hand grades in place of the judge's verdicts on the deciding questions:")
    print(format_tests(checked.tests))
    print()
    if checked.basis == QUALITY:
        print(f"Decision: {checked.winner} wins on quality, and the hand grades confirmed it.")
    else:
        print(f"Decision: the hand grades didn't confirm the quality win. {format_decision(checked, costs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
