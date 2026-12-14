"""Work out a baseline's figures from its committed files, and compare them with the previous baseline.

Usage: python -m scripts.compare_baselines JUDGED [JUDGED ...] --retrieval FILE [--hand-check SHEET ...]
       --previous-grades SHEET --previous-retrieval FILE [-v]

Run it from the repository root. Each JUDGED is a judged file of one of the baseline's answer runs,
which is read from the judged file's folder. Each SHEET given with --hand-check is the owner's grades
of the facts one judged file graded contradicted, matched to it by the judged file's SHA-256.
--retrieval is the baseline's saved score_retrieval output. --previous-grades is the previous
baseline's fully graded sheet, whose run is read from its folder, and --previous-retrieval that
baseline's saved retrieval output. Each golden set is read with git at the commit its run records.

It prints each run's figures and their medians, from the judge and with the hand check, the verdicts
the hand check changed, the tokens each run used, and the comparison with the previous baseline on the
questions and facts both golden sets share. It makes no model call. docs/evaluation.md describes it.
"""

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rfc_qa.cli import add_verbose_argument, configure_logging, report_error
from scripts import judge_answers, score_answers
from scripts.judge_answers import (
    CONTRADICTED,
    INCOMPLETE,
    JUDGE_ERROR,
    MISSING,
    NOT_ATTEMPTED,
    PARTIAL,
    STATED,
    VERDICTS,
    WRONG,
    JudgingError,
    is_judged,
    question_outcome,
    read_judged,
    read_sheet,
)
from scripts.score_retrieval import (
    GAP_FACT_PREFIX,
    KINDS,
    OUT_OF_CORPUS,
    ROOT,
    STALE_TRAP,
    GoldenSetError,
    Question,
    load_golden_set,
    recorded_path,
)

# The repository whose history holds the golden sets the runs record.
REPOSITORY = ROOT

# A judged question's outcomes, as judge_answers names them. CORRECT there is every fact stated.
OUTCOMES = (judge_answers.CORRECT, PARTIAL, INCOMPLETE, WRONG, NOT_ATTEMPTED, JUDGE_ERROR)
FACT_VERDICTS = (STATED, MISSING, CONTRADICTED, JUDGE_ERROR)


class BaselineError(Exception):
    """A problem with the files that stops the figures, ready to show."""


@dataclass(frozen=True)
class Ratio:
    count: int
    total: int


# A measure's value in one run: a count out of a total, or a mean such as MRR.
Value = Ratio | float

# A fact's verdict, by question ID and the fact's wording.
Verdicts = Mapping[tuple[str, str], str]


# --- Reading the files ---


@dataclass(frozen=True)
class RetrievalRow:
    """One question's row in score_retrieval's output. ``trap`` and ``exposed`` are ``None`` for a
    question that isn't a stale trap."""

    rank: int | None
    trap: bool | None
    exposed: bool | None


def _flag(value: str, where: str) -> bool | None:
    if value == "-":
        return None
    if value in ("yes", "no"):
        return value == "yes"
    raise BaselineError(f"{where} has {value!r} where yes, no or - belongs.")


def read_retrieval(path: str) -> dict[str, RetrievalRow]:
    """Each question's rank, trap and exposure, from a saved score_retrieval output."""
    try:
        with open(path, encoding="utf-8") as file:
            lines = file.read().splitlines()
    except OSError as exc:
        raise BaselineError(f"Can't read the retrieval output {path!r}: {exc}") from exc
    heading = next(
        (n for n, line in enumerate(lines) if line.split() == ["id", "kind", "rank", "trap", "exposed"]), None
    )
    if heading is None:
        raise BaselineError(
            f"{path!r} isn't score_retrieval's output: it has no id, kind, rank, trap, exposed table."
        )
    rows: dict[str, RetrievalRow] = {}
    for number, line in enumerate(lines[heading + 1 :], start=heading + 2):
        if not line.strip():
            break
        fields = line.split()
        where = f"{path!r} line {number}"
        if len(fields) != 5:
            raise BaselineError(f"{where} isn't a row of id, kind, rank, trap and exposed.")
        question_id, _, rank, trap, exposed = fields
        if rank != "-" and not (rank.isdigit() and int(rank) > 0):
            raise BaselineError(f"{where} has the rank {rank!r}: a rank is a whole number from 1, or -.")
        rows[question_id] = RetrievalRow(
            None if rank == "-" else int(rank), _flag(trap, where), _flag(exposed, where)
        )
    if not rows:
        raise BaselineError(f"{path!r} has no question rows.")
    return rows


@dataclass(frozen=True)
class Answer:
    """What a run file records for one question, as the figures need it."""

    id: str
    outcome: str
    cause: str | None
    retrieval_rank: int | None
    stale_citation: bool
    input_tokens: int | None
    output_tokens: int | None


@dataclass(frozen=True)
class Run:
    path: str
    sha256: str
    header: dict[str, Any]
    answers: dict[str, Answer]


def file_sha256(path: str) -> str:
    with open(path, "rb") as file:
        return hashlib.sha256(file.read()).hexdigest()


def read_run(path: str, sha256: str) -> Run:
    """Read a run file and check that it is the one whose SHA-256 a judged file or a sheet records."""
    try:
        actual = file_sha256(path)
        with open(path, encoding="utf-8") as file:
            records = [json.loads(line) for line in file if line.strip()]
    except (OSError, ValueError) as exc:
        raise BaselineError(f"Can't read the run file {path!r}: {exc}") from exc
    if actual != sha256:
        raise BaselineError(f"{path!r} isn't the run that was judged or graded: its SHA-256 differs.")
    if not records or not isinstance(records[0], dict) or records[0].get("type") != "run":
        raise BaselineError(f"{path!r} isn't a run file: its first line isn't the run's metadata.")
    answers = {}
    for record in records[1:]:
        timings = (record.get("response") or {}).get("timings") or {}
        answers[record["id"]] = Answer(
            record["id"],
            record["outcome"],
            record.get("cause"),
            record.get("retrieval_rank"),
            bool(record.get("stale_citation")),
            timings.get("prompt_tokens"),
            timings.get("answer_tokens"),
        )
    return Run(path, actual, records[0], answers)


def _git_show(commit: str, path: str) -> bytes:
    try:
        result = subprocess.run(
            ["git", "show", f"{commit}:{path}"], cwd=REPOSITORY, capture_output=True, check=False
        )
    except OSError as exc:
        raise BaselineError(f"Can't run git to read {path!r} at {commit}: {exc}") from exc
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", "replace").strip()
        raise BaselineError(f"Can't read {path!r} at commit {commit}: {message}")
    return result.stdout


@dataclass(frozen=True)
class Golden:
    commit: str
    path: str
    sha256: str
    questions: tuple[Question, ...]


def golden_of(run: Run) -> Golden:
    """The golden set the run was scored on: its recorded path at its recorded commit."""
    commit, path = run.header.get("commit"), run.header.get("golden")
    if not isinstance(commit, str) or not isinstance(path, str):
        raise BaselineError(f"{run.path!r} doesn't record the commit and golden set it ran with.")
    if path.startswith(("~", "/")):
        raise BaselineError(f"{run.path!r} records the golden set {path!r}, which isn't in the repository.")
    content = _git_show(commit, path)
    with tempfile.TemporaryDirectory() as folder:
        copy = os.path.join(folder, "golden.toml")
        with open(copy, "wb") as file:
            file.write(content)
        try:
            questions = load_golden_set(copy)
        except GoldenSetError as exc:
            raise BaselineError(f"The golden set {path!r} at commit {commit}: {exc}") from exc
    # Verdicts are matched by question and fact wording, the one thing two golden sets share, so a
    # question can't list the same wording twice.
    for question in questions:
        facts = [fact.fact for fact in question.graded_facts()]
        repeated = sorted({fact for fact in facts if facts.count(fact) > 1})
        if repeated:
            raise BaselineError(
                f"The golden set {path!r} at commit {commit}: question {question.id!r} lists the fact "
                f"{repeated[0]!r} more than once, so its verdicts can't be told apart by wording."
            )
    return Golden(commit, path, hashlib.sha256(content).hexdigest(), tuple(questions))


@dataclass(frozen=True)
class Judged:
    """One judged run: its judged file, its run, the judge's verdicts and the judge's tokens."""

    path: str
    sha256: str
    header: dict[str, Any]
    run: Run
    verdicts: dict[tuple[str, str], str]
    input_tokens: int
    output_tokens: int
    lacking_tokens: int


def read_judged_run(path: str) -> Judged:
    """Read a judged file, and the run it judged from the same folder."""
    try:
        header, by_position = read_judged(path)
        sha256 = file_sha256(path)
    except (JudgingError, OSError) as exc:
        raise BaselineError(str(exc)) from exc
    recorded = header.get("run")
    if not isinstance(recorded, str) or not isinstance(header.get("run_sha256"), str):
        raise BaselineError(f"{path!r} doesn't record the run it judged.")
    run = read_run(os.path.join(os.path.dirname(path), os.path.basename(recorded)), header["run_sha256"])
    verdicts = {}
    counted = [(v.input_tokens, v.output_tokens) for v in by_position.values()]
    for (question_id, _), verdict in by_position.items():
        verdicts[question_id, verdict.fact] = verdict.verdict
    complete = [(i, o) for i, o in counted if i is not None and o is not None]
    return Judged(
        path,
        sha256,
        header,
        run,
        verdicts,
        sum(i for i, _ in complete),
        sum(o for _, o in complete),
        len(counted) - len(complete),
    )


@dataclass(frozen=True)
class HandCheck:
    """A judged run's verdicts with the owner's grades in place of the judge's contradicted ones."""

    verdicts: dict[tuple[str, str], str]
    changed: tuple[tuple[str, str, str, str], ...]  # question, fact, the judge's verdict, the owner's
    ungraded: tuple[tuple[str, str], ...]


def sheet_grades(path: str, sheet: Mapping[str, Any]) -> dict[tuple[str, str], str]:
    """A sheet's verdicts by question ID and fact wording. An empty verdict is left out."""
    grades = {}
    for number, entry in enumerate(sheet["grade"], start=1):
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("id"), str)
            or not isinstance(entry.get("key_fact"), str)
        ):
            raise BaselineError(f"{path!r} grade {number} needs an id and a key_fact.")
        verdict = entry.get("verdict")
        if verdict == "":
            continue
        if verdict not in VERDICTS:
            raise BaselineError(f"{path!r} grade {number} has the verdict {verdict!r}.")
        grades[entry["id"], entry["key_fact"]] = verdict
    return grades


def hand_check(judged: Judged, grades: Mapping[tuple[str, str], str]) -> HandCheck:
    """Replace the judge's contradicted verdicts with the owner's grades, and name any left ungraded."""
    verdicts = dict(judged.verdicts)
    changed = []
    ungraded = []
    for key, verdict in judged.verdicts.items():
        if verdict != CONTRADICTED:
            continue
        if key not in grades:
            ungraded.append(key)
            continue
        verdicts[key] = grades[key]
        if grades[key] != verdict:
            changed.append((*key, verdict, grades[key]))
    return HandCheck(verdicts, tuple(changed), tuple(ungraded))


# --- The common part of two golden sets ---


@dataclass(frozen=True)
class Scope:
    """The questions the figures cover, and for each the facts by wording."""

    questions: tuple[Question, ...]
    facts: dict[str, tuple[str, ...]]
    left_out: tuple[str, ...] = ()


def whole(questions: Sequence[Question]) -> Scope:
    return Scope(tuple(questions), {q.id: tuple(f.fact for f in q.graded_facts()) for q in questions})


def _same_question(a: Question, b: Question) -> bool:
    return (a.question, a.kind, a.expected, a.obsolete) == (b.question, b.kind, b.expected, b.obsolete)


def common_part(previous: Sequence[Question], current: Sequence[Question]) -> tuple[Scope, Scope]:
    """Each side's scope on the questions whose wording, kind and labels match in both golden sets, and
    their facts whose wording matches. Both scopes name everything left out."""
    before = {q.id: q for q in previous}
    left_out = []
    kept = []
    facts: dict[str, tuple[str, ...]] = {}
    for question in current:
        old = before.get(question.id)
        if old is None:
            left_out.append(f"question {question.id}: only in the current golden set")
            continue
        if not _same_question(old, question):
            left_out.append(f"question {question.id}: its wording, kind or labels changed")
            continue
        old_facts = [f.fact for f in old.graded_facts()]
        new_facts = [f.fact for f in question.graded_facts()]
        shared = tuple(fact for fact in new_facts if fact in old_facts)
        left_out += [
            f"fact of {question.id}, only in the previous set: {fact!r}"
            for fact in old_facts
            if fact not in new_facts
        ]
        left_out += [
            f"fact of {question.id}, only in the current set: {fact!r}"
            for fact in new_facts
            if fact not in old_facts
        ]
        if not shared and new_facts:
            left_out.append(f"question {question.id}: no fact is in both sets")
            continue
        kept.append(question)
        facts[question.id] = shared
    current_ids = {q.id for q in current}
    left_out += [
        f"question {q.id}: only in the previous golden set" for q in previous if q.id not in current_ids
    ]
    kept_ids = {q.id for q in kept}
    return (
        Scope(tuple(before[q] for q in before if q in kept_ids), facts, tuple(left_out)),
        Scope(tuple(kept), facts, tuple(left_out)),
    )


# --- Measures ---


def _answer(run: Run, question: Question) -> Answer:
    answer = run.answers.get(question.id)
    if answer is None:
        raise BaselineError(f"{run.path!r} has no answer to {question.id!r}.")
    return answer


def check_ranks(run: Run, scope: Scope, retrieval: Mapping[str, RetrievalRow], retrieval_path: str) -> None:
    """Stop when the run's retrieval ranks aren't the saved retrieval output's."""
    differ = []
    for question in scope.questions:
        if question.kind == OUT_OF_CORPUS:
            continue
        row = retrieval.get(question.id)
        if row is None:
            raise BaselineError(f"{retrieval_path!r} has no row for {question.id!r}.")
        rank = _answer(run, question).retrieval_rank
        if rank != row.rank:
            differ.append(f"{question.id} (run {rank}, retrieval output {row.rank})")
    if differ:
        raise BaselineError(
            f"{run.path!r} and {retrieval_path!r} rank these questions differently: {', '.join(differ)}. "
            "The runs don't share one retrieval."
        )


def measures(
    scope: Scope,
    run: Run,
    retrieval: Mapping[str, RetrievalRow],
    verdicts: Verdicts | None,
    by_kind: bool = True,
) -> list[tuple[str, Value]]:
    """The run's figures on the scope, in order. Without ``verdicts``, no correctness figures."""
    answerable = [q for q in scope.questions if q.kind != OUT_OF_CORPUS]
    out_of_corpus = [q for q in scope.questions if q.kind == OUT_OF_CORPUS]
    traps = [q for q in answerable if q.kind == STALE_TRAP]
    answers = {q.id: _answer(run, q) for q in scope.questions}
    rows: list[tuple[str, Value]] = []

    def hits(questions: Sequence[Question], k: int) -> Ratio:
        ranks = [answers[q.id].retrieval_rank for q in questions]
        return Ratio(sum(rank is not None and rank <= k for rank in ranks), len(questions))

    rows += [("hit@1", hits(answerable, 1)), ("hit@5", hits(answerable, 5))]
    ranks = [answers[q.id].retrieval_rank for q in answerable]
    rows.append(("MRR", sum(1 / rank for rank in ranks if rank) / len(answerable) if answerable else 0.0))
    rows.append(("trap rate", Ratio(sum(bool(retrieval[q.id].trap) for q in traps), len(traps))))
    rows.append(("stale exposure", Ratio(sum(bool(retrieval[q.id].exposed) for q in traps), len(traps))))

    def cited(questions: Sequence[Question]) -> Ratio:
        return Ratio(sum(answers[q.id].outcome == score_answers.CORRECT for q in questions), len(questions))

    def outcome_count(questions: Sequence[Question], outcome: str) -> Ratio:
        return Ratio(sum(answers[q.id].outcome == outcome for q in questions), len(questions))

    rows += [
        ("cited an expected section", cited(answerable)),
        (
            "misses put down to retrieval",
            Ratio(sum(answers[q.id].cause == score_answers.RETRIEVAL for q in answerable), len(answerable)),
        ),
        (
            "misses put down to generation",
            Ratio(sum(answers[q.id].cause == score_answers.GENERATION for q in answerable), len(answerable)),
        ),
        ("stale citations", Ratio(sum(answers[q.id].stale_citation for q in traps), len(traps))),
        ("out-of-corpus declined", outcome_count(out_of_corpus, score_answers.ABSTAINED)),
        ("answerable declined", outcome_count(answerable, score_answers.ABSTAINED)),
        ("rejected", outcome_count(scope.questions, score_answers.REJECTED)),
        ("errors", outcome_count(scope.questions, score_answers.ERROR)),
    ]
    outcomes: dict[str, str] = {}
    fact_verdicts: list[tuple[str, str]] = []
    if verdicts is not None:
        for question in answerable:
            if not is_judged(question, answers[question.id].outcome):
                outcomes[question.id] = NOT_ATTEMPTED
                continue
            graded = []
            for fact in scope.facts[question.id]:
                verdict = verdicts.get((question.id, fact))
                if verdict is None:
                    raise BaselineError(f"No verdict for {question.id!r} fact {fact!r} of {run.path!r}.")
                graded.append(verdict)
                fact_verdicts.append((fact, verdict))
            outcomes[question.id] = question_outcome(graded)
        rows += [
            (outcome, Ratio(sum(o == outcome for o in outcomes.values()), len(answerable)))
            for outcome in OUTCOMES
        ]
        rows += [
            (f"facts {v}", Ratio(sum(fv == v for _, fv in fact_verdicts), len(fact_verdicts)))
            for v in FACT_VERDICTS
        ]
        gaps = [fv for fact, fv in fact_verdicts if fact.startswith(GAP_FACT_PREFIX)]
        rows += [(f"gap facts {v}", Ratio(gaps.count(v), len(gaps))) for v in FACT_VERDICTS]
    if by_kind:
        for kind in KINDS:
            group = [q for q in scope.questions if q.kind == kind]
            if not group or kind == OUT_OF_CORPUS:
                continue
            rows += [
                (f"{kind} hit@1", hits(group, 1)),
                (f"{kind} hit@5", hits(group, 5)),
                (f"{kind} cited", cited(group)),
            ]
            if verdicts is not None:
                rows += [
                    (f"{kind} {outcome}", Ratio(sum(outcomes[q.id] == outcome for q in group), len(group)))
                    for outcome in OUTCOMES
                ]
    return rows


# --- Formatting ---


def format_value(value: Value) -> str:
    if isinstance(value, Ratio):
        share = value.count / value.total if value.total else 0.0
        return f"{value.count}/{value.total} ({share:.2f})"
    return f"{value:.2f}"


def median(values: Sequence[Value]) -> str:
    """The median of one measure across runs. A count's total is the same in every run, or the median
    share is given beside the median count."""
    if all(isinstance(v, Ratio) for v in values):
        ratios = [v for v in values if isinstance(v, Ratio)]
        count = statistics.median(r.count for r in ratios)
        if len({r.total for r in ratios}) == 1 and count == int(count):
            return format_value(Ratio(int(count), ratios[0].total))
        share = statistics.median(r.count / r.total if r.total else 0.0 for r in ratios)
        return f"{count:g} ({share:.2f})"
    return f"{statistics.median(float(v) if not isinstance(v, Ratio) else 0.0 for v in values):.2f}"


def format_table(headings: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    widths = [max(len(row[i]) for row in [headings, *rows]) for i in range(len(headings))]
    return "\n".join(
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in [headings, *rows]
    )


def runs_table(figures: Sequence[list[tuple[str, Value]]]) -> str:
    names = [name for name, _ in figures[0]]
    headings = ["measure", *(f"run {n}" for n in range(1, len(figures) + 1)), "median"]
    rows = []
    for index, name in enumerate(names):
        values = [run[index][1] for run in figures]
        rows.append([name, *(format_value(v) for v in values), median(values)])
    return format_table(headings, rows)


def _clean(header: Mapping[str, Any]) -> str:
    changed = header.get("working_tree_changed")
    return (
        "clean working tree"
        if changed is False
        else "working tree with changes"
        if changed
        else "working tree unknown"
    )


def _described(header: Mapping[str, Any], role: str) -> str:
    """Who answered or judged a run, as its file's first line records it, and where from."""
    if role == "answer":
        who = f"{header.get('answer_provider', 'ollama')} {header.get('model')}"
        version = header.get("answer_model_version") or header.get("model_digest")
    else:
        who = f"{header.get('judge_provider', 'ollama')} {header.get('judge_model')}"
        version = header.get("judge_model_version") or header.get("judge_model_digest")
    return f"{who} (reported {version}), commit {str(header.get('commit'))[:7]}, {_clean(header)}"


# --- The comparison ---


@dataclass(frozen=True)
class Inputs:
    judged: tuple[Judged, ...]
    hand_checks: tuple[HandCheck, ...] | None
    retrieval: dict[str, RetrievalRow]
    retrieval_path: str
    previous: Run
    previous_verdicts: dict[tuple[str, str], str]
    previous_retrieval: dict[str, RetrievalRow]
    previous_retrieval_path: str


def load(args: argparse.Namespace) -> tuple[Inputs, list[str]]:
    """Read and check every file. Returns the inputs, and every contradicted verdict left ungraded."""
    judged = tuple(read_judged_run(path) for path in args.judged)
    if len({j.run.sha256 for j in judged}) != len(judged):
        raise BaselineError("Two judged files judged the same run: give one judged file for each run.")
    sheets = {}
    for path in args.hand_checks:
        try:
            sheet = read_sheet(path)
        except JudgingError as exc:
            raise BaselineError(str(exc)) from exc
        sha256 = sheet.get("judged_sha256")
        match = next((j for j in judged if j.sha256 == sha256), None)
        if match is None:
            raise BaselineError(
                f"{path!r} doesn't check any of the judged files: its judged_sha256 isn't one of theirs."
            )
        if sheet["run_sha256"] != match.run.sha256:
            raise BaselineError(f"{path!r} was written for another run than {match.path!r} judged.")
        sheets[match.path] = sheet_grades(path, sheet)
    checks = tuple(hand_check(j, sheets.get(j.path, {})) for j in judged)
    ungraded = [
        f"{j.run.path}: {qid} fact {fact!r}"
        for j, check in zip(judged, checks, strict=True)
        for qid, fact in check.ungraded
    ]
    try:
        previous_sheet = read_sheet(args.previous_grades)
    except JudgingError as exc:
        raise BaselineError(str(exc)) from exc
    previous_run = read_run(
        os.path.join(os.path.dirname(args.previous_grades), str(previous_sheet.get("run"))),
        previous_sheet["run_sha256"],
    )
    return (
        Inputs(
            judged,
            None if ungraded else checks,
            read_retrieval(args.retrieval),
            args.retrieval,
            previous_run,
            sheet_grades(args.previous_grades, previous_sheet),
            read_retrieval(args.previous_retrieval),
            args.previous_retrieval,
        ),
        ungraded,
    )


def report(inputs: Inputs) -> str:
    """Every figure, as text."""
    goldens = [golden_of(j.run) for j in inputs.judged]
    if len({(g.commit, g.path, g.sha256) for g in goldens}) != 1:
        raise BaselineError("The runs were scored on different golden sets or commits.")
    golden = goldens[0]
    for j in inputs.judged:
        if j.header.get("golden_sha256") != golden.sha256:
            raise BaselineError(
                f"{j.path!r} judged against another golden set than {golden.path!r} at {golden.commit}: "
                "its golden SHA-256 differs."
            )
    previous_golden = golden_of(inputs.previous)
    current = whole(golden.questions)
    for j in inputs.judged:
        check_ranks(j.run, current, inputs.retrieval, inputs.retrieval_path)
    check_ranks(
        inputs.previous,
        whole(previous_golden.questions),
        inputs.previous_retrieval,
        inputs.previous_retrieval_path,
    )

    lines = []
    lines.append(f"Baseline figures from {len(inputs.judged)} runs, on {golden.path} at {golden.commit[:7]}")
    lines.append("")
    for n, j in enumerate(inputs.judged, start=1):
        lines.append(f"run {n}  {recorded_path(j.run.path)}: {_described(j.run.header, 'answer')}")
        lines.append(f"       judged in {recorded_path(j.path)}: {_described(j.header, 'judge')}")
    answerable = sum(q.kind != OUT_OF_CORPUS for q in golden.questions)
    facts = sum(len(f) for f in current.facts.values())
    lines += [
        "",
        f"The whole golden set: {len(golden.questions)} questions, {answerable} answerable, "
        f"{facts} graded facts",
        "",
    ]
    lines += [
        "From the judge",
        runs_table([measures(current, j.run, inputs.retrieval, j.verdicts) for j in inputs.judged]),
    ]
    if inputs.hand_checks is not None:
        lines += [
            "",
            "With the hand check",
            runs_table(
                [
                    measures(current, j.run, inputs.retrieval, c.verdicts)
                    for j, c in zip(inputs.judged, inputs.hand_checks, strict=True)
                ]
            ),
            "",
            "Verdicts the hand check changed",
        ]
        for n, (j, check) in enumerate(zip(inputs.judged, inputs.hand_checks, strict=True), start=1):
            contradicted = sum(v == CONTRADICTED for v in j.verdicts.values())
            lines.append(f"run {n}  {len(check.changed)} of {contradicted} contradicted verdicts")
            lines += [
                f"       {qid}: {fact!r}: {judge} -> {owner}" for qid, fact, judge, owner in check.changed
            ]

    lines += ["", "Tokens"]
    token_rows = []
    for n, j in enumerate(inputs.judged, start=1):
        answers = list(j.run.answers.values())
        token_rows.append(
            [
                f"run {n}",
                f"{sum(a.input_tokens or 0 for a in answers):,}",
                f"{sum(a.output_tokens or 0 for a in answers):,}",
                f"{sum(a.input_tokens is None or a.output_tokens is None for a in answers)}",
                f"{j.input_tokens:,}",
                f"{j.output_tokens:,}",
                f"{j.lacking_tokens}",
            ]
        )
    lines.append(
        format_table(
            [
                "run",
                "answer input",
                "answer output",
                "answers lacking",
                "judge input",
                "judge output",
                "facts lacking",
            ],
            token_rows,
        )
    )

    previous_scope, current_scope = common_part(previous_golden.questions, golden.questions)
    lines += [
        "",
        f"Compared with {recorded_path(inputs.previous.path)} on {previous_golden.path} at "
        f"{previous_golden.commit[:7]}, on the questions and facts both golden sets share",
    ]
    lines += [f"left out {item}" for item in current_scope.left_out] or ["nothing left out"]
    previous_rows = measures(
        previous_scope, inputs.previous, inputs.previous_retrieval, inputs.previous_verdicts, by_kind=False
    )
    judge_rows = [
        measures(current_scope, j.run, inputs.retrieval, j.verdicts, by_kind=False) for j in inputs.judged
    ]
    headings = ["measure", "previous", "median, judge"]
    checked_rows = None
    if inputs.hand_checks is not None:
        checked_rows = [
            measures(current_scope, j.run, inputs.retrieval, c.verdicts, by_kind=False)
            for j, c in zip(inputs.judged, inputs.hand_checks, strict=True)
        ]
        headings.append("median, hand-checked")
    rows = []
    for index, (name, value) in enumerate(previous_rows):
        row = [name, format_value(value), median([r[index][1] for r in judge_rows])]
        if checked_rows is not None:
            row.append(median([r[index][1] for r in checked_rows]))
        rows.append(row)
    lines += ["", format_table(headings, rows)]
    return "\n".join(lines)


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.compare_baselines",
        description="Work out a baseline's figures from its committed files, and compare them with the "
        "previous baseline on the questions and facts both golden sets share.",
    )
    parser.add_argument(
        "judged", nargs="+", help="A judged file of one of the baseline's runs, next to its run."
    )
    parser.add_argument("--retrieval", required=True, help="The baseline's saved score_retrieval output.")
    parser.add_argument(
        "--hand-check",
        dest="hand_checks",
        action="append",
        default=[],
        metavar="SHEET",
        help="The owner's grades of one judged file's contradicted facts. Repeat it for each.",
    )
    parser.add_argument(
        "--previous-grades",
        required=True,
        metavar="SHEET",
        help="The previous baseline's fully graded sheet.",
    )
    parser.add_argument(
        "--previous-retrieval",
        required=True,
        metavar="FILE",
        help="The previous baseline's retrieval output.",
    )
    add_verbose_argument(parser)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Print the figures: 0 with the hand-checked figures, 1 when a verdict is left ungraded or the files
    can't give the figures."""
    args = _parse_args(argv)
    configure_logging(args.verbose)
    try:
        inputs, ungraded = load(args)
        print(report(inputs))
    except BaselineError as exc:
        return report_error(f"{exc} No figures were reported.")
    if ungraded:
        for item in ungraded:
            report_error(f"Not graded by hand: {item}")
        return report_error(
            f"{len(ungraded)} contradicted verdicts have no hand grade, so no hand-checked figures were "
            "reported."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
