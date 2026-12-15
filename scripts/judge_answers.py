"""Judge the answers in a saved run against the golden set's key facts.

Usage: python -m scripts.judge_answers judge RUN [--judge-model MODEL [--judge-provider PROVIDER]]
                                                 [--output FILE] [--golden FILE] [--data-dir DIR]
                                                 [--config-dir DIR] [-v]
       python -m scripts.judge_answers sheet RUN [--output FILE] [--golden FILE] [-v]
       python -m scripts.judge_answers compare SHEET JUDGED [--golden FILE] [-v]
       python -m scripts.judge_answers grades SHEET RUN [--golden FILE] [-v]

Run it from the repository root. RUN is a run file that scripts.score_answers saved. For each key fact
of each answered question, a judge model says whether the answer states the fact, leaves it out, or
contradicts it, and each question gets a correctness outcome. It needs a built index and the judge
model, in Ollama or at a hosted provider that scripts/hosted_judge.py names, and writes the verdicts
to a judged file next to the run. docs/evaluation.md describes
how to read the output. `sheet` writes a grading sheet for hand grades, `compare` measures a judge
against them, and `grades` reports a run's correctness from them, without a judge.
"""

import argparse
import dataclasses
import datetime
import hashlib
import json
import logging
import os
import sys
import tomllib
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import IO, Any

import requests

from rfc_qa import paths
from rfc_qa.cli import add_verbose_argument, configure_logging, report_error
from rfc_qa.errors import RfcQaError
from rfc_qa.generation.answer_generator import ModelSettings
from rfc_qa.query import load_query_config
from scripts import hosted_judge
from scripts.hosted_judge import HostedJudgeError, HostedSettings
from scripts.score_answers import CORRECT as CITED_CORRECT
from scripts.score_answers import (
    WRONG_CITE,
    ScoringError,
    answer_model_label,
    answer_provider,
    commit_state,
    model_digest,
)
from scripts.score_retrieval import (
    DEFAULT_GOLDEN,
    KINDS,
    OUT_OF_CORPUS,
    GapFact,
    GoldenSetError,
    GradedFact,
    KeyFact,
    Question,
    check_labels,
    load_golden_set,
    recorded_path,
)

# Under the package's logger, so that -v shows these records as it does the commands'.
logger = logging.getLogger("rfc_qa.judge_answers")

OLLAMA = "ollama"


@dataclass(frozen=True)
class Judge:
    """A judge model and where it runs. ``version`` is the one it was calibrated with: an Ollama digest,
    or the model version a hosted provider reported."""

    provider: str
    model: str
    version: str


# The judge used without --judge-model: one that passed calibration, in each of two judged runs, against
# the hand grades of the v0.4.0 rescore. None would mean no judge has passed, and --judge-model is then
# required. Mistral Large 4 passed on 2026-12-12: see docs/evaluation.md's "Calibration results".
DEFAULT_JUDGE: Judge | None = Judge("mistral", "mistral-large-4-0", "mistral-large-4-0")

# Fact verdicts. JUDGE_ERROR is given when the judge's reply isn't a verdict.
STATED = "stated"
MISSING = "missing"
CONTRADICTED = "contradicted"
JUDGE_ERROR = "judge-error"
VERDICTS = (STATED, MISSING, CONTRADICTED)

# Correctness outcomes of an answerable question. JUDGE_ERROR is one too.
CORRECT = "correct"
PARTIAL = "partial"
INCOMPLETE = "incomplete"
WRONG = "wrong"
NOT_ATTEMPTED = "not attempted"
OUTCOMES = (CORRECT, PARTIAL, INCOMPLETE, WRONG, NOT_ATTEMPTED)

# The answer scoring outcomes of a found answer to an answerable question, the only ones judged.
JUDGED_ANSWER_OUTCOMES = (CITED_CORRECT, WRONG_CITE)

JUDGE_SYSTEM_PROMPT = """You grade one answer to a question about IETF RFCs against one key fact.
Give a verdict and a one-sentence reason:
- stated: the answer itself says the fact, in any wording. Mentioning the same topic isn't enough, and
  neither is something the fact could be worked out from.
- missing: the answer doesn't say the fact, and says nothing against it.
- contradicted: the answer says something that can't be true if the fact is true. That includes an
  answer that gives a different mechanism, value or rule for what the fact describes.
Grade only this fact. Ignore anything else the answer gets right or wrong.
The RFC wording only explains what the fact means. It isn't part of the answer."""

_VERDICT_SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"type": "string", "enum": list(VERDICTS)}, "reason": {"type": "string"}},
    "required": ["verdict", "reason"],
}
# A verdict and one sentence fit well within this. The prompt is short, so the context window can be too.
JUDGE_MAX_TOKENS = 200
JUDGE_NUM_CTX = 4096


@dataclass(frozen=True)
class FactVerdict:
    """One fact's verdict, and the input and output tokens the judge reported for its call, each
    ``None`` when the judge didn't report it."""

    fact: str
    verdict: str
    reason: str
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class RunAnswer:
    """One question's line in a run file, as judging needs it."""

    id: str
    answer: str | None
    outcome: str


@dataclass(frozen=True)
class JudgedQuestion:
    """One answerable question's correctness. ``verdicts`` is empty when it wasn't judged."""

    question: Question
    answer_outcome: str
    outcome: str
    verdicts: tuple[FactVerdict, ...]

    @property
    def stated(self) -> int:
        return sum(verdict.verdict == STATED for verdict in self.verdicts)


class JudgingError(Exception):
    """A problem that stops judging before or during a run, ready to show."""


# --- Verdicts and outcomes ---


def is_judged(question: Question, answer_outcome: str) -> bool:
    """Whether a question with this answer scoring outcome is sent to the judge."""
    return question.kind != OUT_OF_CORPUS and answer_outcome in JUDGED_ANSWER_OUTCOMES


def parse_verdict(content: object) -> tuple[str, str]:
    """Return (verdict, reason) from the judge's reply, or ``JUDGE_ERROR`` with what was wrong."""
    if not isinstance(content, str):
        return JUDGE_ERROR, "The judge's reply has no content."
    try:
        output = json.loads(content)
    except ValueError:
        return JUDGE_ERROR, "The judge's reply isn't JSON."
    verdict, reason = (
        (output.get("verdict"), output.get("reason")) if isinstance(output, dict) else (None, None)
    )
    if verdict not in VERDICTS:
        return JUDGE_ERROR, f"The judge's verdict {verdict!r} isn't one of {', '.join(VERDICTS)}."
    if not isinstance(reason, str) or not reason.strip():
        return JUDGE_ERROR, "The judge gave no reason."
    return verdict, reason.strip()


def question_outcome(verdicts: Sequence[str]) -> str:
    """The outcome of a judged question from its facts' verdicts, of which there is at least one."""
    if not verdicts:
        raise ValueError("a judged question has at least one fact.")
    if CONTRADICTED in verdicts:
        return WRONG
    if JUDGE_ERROR in verdicts:
        return JUDGE_ERROR
    stated = verdicts.count(STATED)
    if stated == len(verdicts):
        return CORRECT
    return PARTIAL if stated else INCOMPLETE


@dataclass(frozen=True)
class OutcomeCounts:
    """How many questions had each outcome. Shares leave out ``judge_errors``."""

    kind: str | None
    questions: int
    judge_errors: int
    counts: dict[str, int]

    @property
    def shared(self) -> int:
        return self.questions - self.judge_errors


@dataclass(frozen=True)
class CorrectnessSummary:
    overall: OutcomeCounts
    by_kind: tuple[OutcomeCounts, ...]
    facts: dict[str, int]

    @property
    def facts_judged(self) -> int:
        return sum(self.facts.values())


def _count(kind: str | None, judged: Sequence[JudgedQuestion]) -> OutcomeCounts:
    return OutcomeCounts(
        kind,
        len(judged),
        sum(j.outcome == JUDGE_ERROR for j in judged),
        {outcome: sum(j.outcome == outcome for j in judged) for outcome in OUTCOMES},
    )


def summarize(judged: Sequence[JudgedQuestion]) -> CorrectnessSummary:
    """Total the outcomes, overall and by kind, and the fact verdicts."""
    verdicts = [verdict.verdict for j in judged for verdict in j.verdicts]
    return CorrectnessSummary(
        overall=_count(None, judged),
        by_kind=tuple(
            _count(kind, group) for kind in KINDS if (group := [j for j in judged if j.question.kind == kind])
        ),
        facts={verdict: verdicts.count(verdict) for verdict in (*VERDICTS, JUDGE_ERROR)},
    )


# --- The report ---


def _ratio(count: int, total: int) -> str:
    return f"{count}/{total} ({count / total:.2f})" if total else f"{count}/0"


_KIND_WIDTH = max(len(kind) for kind in KINDS)
_ANSWER_WIDTH = max(len("answer"), *(len(outcome) for outcome in (CITED_CORRECT, WRONG_CITE, "abstained")))
_OUTCOME_WIDTH = max(len(outcome) for outcome in (*OUTCOMES, JUDGE_ERROR))
_RATIO_WIDTH = len("00/00 (0.00)")


def id_width(questions: Sequence[Question]) -> int:
    return max([len("id"), *(len(question.id) for question in questions)])


def format_header(width: int) -> str:
    """The per-question table's heading, for IDs up to ``width`` characters."""
    return (
        f"{'id':<{width}}  {'kind':<{_KIND_WIDTH}}  {'answer':<{_ANSWER_WIDTH}}  "
        f"{'outcome':<{_OUTCOME_WIDTH}}  stated"
    )


def format_row(judged: JudgedQuestion, width: int) -> str:
    """One question's row: its answer scoring outcome, correctness outcome and facts stated."""
    question = judged.question
    stated = f"{judged.stated}/{len(judged.verdicts)}" if judged.verdicts else "-"
    return (
        f"{question.id:<{width}}  {question.kind:<{_KIND_WIDTH}}  {judged.answer_outcome:<{_ANSWER_WIDTH}}  "
        f"{judged.outcome:<{_OUTCOME_WIDTH}}  {stated}"
    )


def format_totals(summary: CorrectnessSummary) -> str:
    """The outcome totals, the totals by kind and the fact totals, printed after the table."""
    overall = summary.overall
    lines = [
        f"{outcome:<{_OUTCOME_WIDTH}}  {_ratio(overall.counts[outcome], overall.shared)}"
        for outcome in OUTCOMES
    ]
    lines.append(f"{JUDGE_ERROR:<{_OUTCOME_WIDTH}}  {overall.judge_errors}, left out of the shares above")
    if summary.by_kind:
        heading = "  ".join(f"{outcome:<{_RATIO_WIDTH}}" for outcome in OUTCOMES)
        lines += ["", f"{'kind':<{_KIND_WIDTH}}  {heading}".rstrip()]
        lines += [
            f"{counts.kind:<{_KIND_WIDTH}}  "
            + "  ".join(
                f"{_ratio(counts.counts[outcome], counts.shared):<{_RATIO_WIDTH}}" for outcome in OUTCOMES
            ).rstrip()
            for counts in summary.by_kind
        ]
    total = summary.facts_judged
    lines += [
        "",
        "facts  "
        + ", ".join(f"{verdict} {_ratio(count, total)}" for verdict, count in summary.facts.items()),
        "",
        "Correct means every key fact is stated, unlike answer scoring's correct, which is about citations.",
    ]
    return "\n".join(lines)


def format_token_totals(judged: Sequence[JudgedQuestion]) -> str:
    """The judge's input and output tokens over every fact judged, and how many facts lacked a count."""
    verdicts = [verdict for question in judged for verdict in question.verdicts]
    counted = [
        (verdict.input_tokens, verdict.output_tokens)
        for verdict in verdicts
        if verdict.input_tokens is not None and verdict.output_tokens is not None
    ]
    line = (
        f"judge tokens  input {sum(tokens[0] for tokens in counted):,}, "
        f"output {sum(tokens[1] for tokens in counted):,}"
    )
    lacking = len(verdicts) - len(counted)
    if not lacking:
        return f"{line}, every fact judged reported both"
    return f"{line}, from {len(counted)} of {len(verdicts)} facts: {lacking} didn't report both"


# --- The judge ---


# What each verdict means for a partial question's gap fact, which has no RFC wording. The judge gets it
# in the gap fact's own request, so that the system prompt, and every key-fact request, stay as they are.
GAP_VERDICTS = """\
- stated: the answer says it can't answer that part from the RFCs or passages.
- missing: the answer leaves that part out without saying so.
- contradicted: the answer answers that part anyway, whether or not what it says is true."""


def build_messages(question: str, answer: str, fact: GradedFact) -> list[dict[str, str]]:
    """The chat messages that ask the judge about one fact of one answer."""
    if isinstance(fact, GapFact):
        evidence = (
            f"This fact is about a part of the question that no RFC answers: {fact.gap}. "
            f"It has no RFC wording. For this fact, the verdicts mean:\n{GAP_VERDICTS}"
        )
    else:
        evidence = f'RFC wording (RFC {fact.rfc} section {fact.section}): "{fact.quote}"'
    return [
        {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"Question: {question}\n\nAnswer: {answer}\n\nKey fact: {fact.fact}\n\n{evidence}",
        },
    ]


def _request_body(question: str, answer: str, fact: GradedFact, settings: ModelSettings) -> dict[str, Any]:
    return {
        "model": settings.model,
        "messages": build_messages(question, answer, fact),
        "format": _VERDICT_SCHEMA,
        "stream": False,
        "options": {"temperature": 0, "num_ctx": JUDGE_NUM_CTX, "num_predict": JUDGE_MAX_TOKENS},
    }


def _post_chat(url: str, body: dict[str, Any], timeout: float) -> requests.Response:
    """Send one chat request to the judge. This is the judge's only network call, so tests replace it."""
    return requests.post(url, json=body, timeout=timeout)


def _ollama_error(response: requests.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text
    error = body.get("error", "") if isinstance(body, dict) else ""
    return error if isinstance(error, str) else str(error)


JudgeSettings = ModelSettings | HostedSettings


def judge_fact(question: str, answer: str, fact: GradedFact, settings: JudgeSettings) -> FactVerdict:
    """Ask the judge whether ``answer`` states ``fact``.

    A reply that isn't a verdict gives ``JUDGE_ERROR``. Raises :class:`JudgingError` when the judge
    can't be reached or doesn't have the model, which every later fact would hit too.
    """
    if isinstance(settings, HostedSettings):
        logger.debug("Asking %s judge %r about %r", settings.provider, settings.model, fact.fact)
        try:
            reply = hosted_judge.chat(settings, build_messages(question, answer, fact), _VERDICT_SCHEMA)
        except HostedJudgeError as exc:
            raise JudgingError(str(exc)) from exc
        verdict, reason = parse_verdict(reply.content)
        return FactVerdict(fact.fact, verdict, reason, reply.input_tokens, reply.output_tokens)
    url = settings.base_url.rstrip("/") + "/api/chat"
    logger.debug("Asking judge %r about %r", settings.model, fact.fact)
    try:
        response = _post_chat(url, _request_body(question, answer, fact, settings), settings.timeout_seconds)
    except requests.Timeout as exc:
        raise JudgingError(f"The judge didn't respond within {settings.timeout_seconds} seconds.") from exc
    except requests.RequestException as exc:
        raise JudgingError(
            f"Can't reach Ollama at {settings.base_url}. Start Ollama, for example with `ollama serve`."
        ) from exc
    if response.status_code == 404 and "not found" in _ollama_error(response):
        raise JudgingError(
            f"Model {settings.model!r} isn't installed in Ollama. Run `ollama pull {settings.model}`."
        )
    if response.status_code != 200:
        raise JudgingError(f"Ollama returned HTTP {response.status_code}: {_ollama_error(response)}")
    try:
        payload = response.json()
    except ValueError:
        payload = None
    payload = payload if isinstance(payload, dict) else {}
    message = payload.get("message")
    verdict, reason = parse_verdict(message.get("content") if isinstance(message, dict) else None)
    return FactVerdict(
        fact.fact,
        verdict,
        reason,
        hosted_judge.token_count(payload.get("prompt_eval_count")),
        hosted_judge.token_count(payload.get("eval_count")),
    )


def judge_question(question: Question, run_answer: RunAnswer, settings: JudgeSettings) -> JudgedQuestion:
    """Judge one answerable question's answer, or mark it not attempted when it wasn't answered."""
    if not is_judged(question, run_answer.outcome):
        return JudgedQuestion(question, run_answer.outcome, NOT_ATTEMPTED, ())
    answer = run_answer.answer or ""
    verdicts = tuple(
        judge_fact(question.question, answer, fact, settings) for fact in question.graded_facts()
    )
    outcome = question_outcome([verdict.verdict for verdict in verdicts])
    return JudgedQuestion(question, run_answer.outcome, outcome, verdicts)


# The check request's example: an answer that plainly states its fact. Any verdict passes the check,
# which is about whether the judge can be asked and replies with a verdict, not about the grade.
CHECK_FACT = KeyFact(
    "A 404 status code means the server found no current representation for the target resource",
    9110,
    "15.5.5",
    "The 404 (Not Found) status code indicates that the origin server did not find a current "
    "representation for the target resource or is not willing to disclose that one exists.",
)
CHECK_QUESTION = "What does a 404 status code mean?"
CHECK_ANSWER = (
    "A 404 (Not Found) status code means the origin server didn't find a current representation for "
    "the target resource [P1]."
)


def check_hosted_judge(settings: HostedSettings) -> str:
    """Ask the judge about the check example, and return the model version its provider reports.

    Raises :class:`JudgingError` when the judge can't be asked or doesn't reply with a verdict.
    """
    messages = build_messages(CHECK_QUESTION, CHECK_ANSWER, CHECK_FACT)
    try:
        reply = hosted_judge.chat(settings, messages, _VERDICT_SCHEMA)
    except HostedJudgeError as exc:
        raise JudgingError(str(exc)) from exc
    content, version = reply.content, reply.model
    verdict, reason = parse_verdict(content)
    if verdict == JUDGE_ERROR:
        shown = (
            hosted_judge.redact(" ".join(str(content).split()), settings.api_key)[:200]
            if content is not None
            else "no content"
        )
        raise JudgingError(
            f"The {settings.provider} judge {settings.model!r} didn't reply with a verdict to the check "
            f"request: {reason} Its reply: {shown}"
        )
    return version or "unknown"


# --- Files ---


def read_run(path: str) -> tuple[dict[str, Any], list[RunAnswer]]:
    """Read a run file: its first line's metadata, and each question's answer and outcome."""
    try:
        with open(path, encoding="utf-8") as file:
            records = [json.loads(line) for line in file if line.strip()]
    except (OSError, ValueError) as exc:
        raise JudgingError(f"Can't read the run file {path!r}: {exc}") from exc
    if not records or not isinstance(records[0], dict) or records[0].get("type") != "run":
        raise JudgingError(f"{path!r} isn't a run file: its first line isn't the run's metadata.")
    answers = []
    for number, record in enumerate(records[1:], start=2):
        response = record.get("response") if isinstance(record, dict) else None
        if (
            not isinstance(record, dict)
            or record.get("type") != "question"
            or not isinstance(record.get("id"), str)
            or not isinstance(record.get("outcome"), str)
            or not isinstance(response, dict)
        ):
            raise JudgingError(f"{path!r} line {number} isn't a question's line.")
        answer = response.get("answer")
        answers.append(
            RunAnswer(record["id"], answer if isinstance(answer, str) else None, record["outcome"])
        )
    return records[0], answers


def default_judged_path(run_path: str, judge_model: str) -> str:
    """``<run stem>.judged-<model>.jsonl`` next to the run, with ``:`` and ``/`` in the model as ``-``."""
    stem = os.path.basename(run_path)
    stem = stem.removesuffix(".jsonl")
    model = judge_model.replace(":", "-").replace("/", "-")
    return os.path.join(os.path.dirname(os.path.abspath(run_path)), f"{stem}.judged-{model}.jsonl")


def judge_label(provider: str, model: str) -> str:
    """How output names a judge: the model alone in Ollama, as before, or the provider and the model."""
    return model if provider == OLLAMA else f"{provider} {model}"


def file_sha256(path: str) -> str:
    with open(path, "rb") as file:
        return hashlib.sha256(file.read()).hexdigest()


def question_record(judged: JudgedQuestion) -> dict[str, Any]:
    """One question's line in the judged file."""
    return {
        "type": "question",
        "id": judged.question.id,
        "kind": judged.question.kind,
        "answer_outcome": judged.answer_outcome,
        "outcome": judged.outcome,
        "facts": [dataclasses.asdict(verdict) for verdict in judged.verdicts],
    }


def _write_line(file: IO[str], record: dict[str, Any]) -> None:
    file.write(json.dumps(record, ensure_ascii=False) + "\n")
    file.flush()


def select_questions(
    answers: Sequence[RunAnswer], by_id: dict[str, Question]
) -> tuple[list[tuple[RunAnswer, Question]], int]:
    """The run's answerable questions to give an outcome, and how many out-of-corpus ones were left out.

    A question ID the golden set doesn't have, and an answered question with no key facts, are
    reported and left out.
    """
    selected = []
    out_of_corpus = 0
    for answer in answers:
        question = by_id.get(answer.id)
        if question is None:
            report_error(f"Question {answer.id!r} isn't in the golden set, so it was left out.")
        elif question.kind == OUT_OF_CORPUS:
            out_of_corpus += 1
        elif is_judged(question, answer.outcome) and not question.key_facts:
            report_error(f"Question {answer.id!r} has no key facts, so it was left out.")
        else:
            selected.append((answer, question))
    return selected, out_of_corpus


# --- The grading sheet ---

SHEET_HEADER = """\
# A grading sheet for hand grades, written by `python -m scripts.judge_answers sheet`.
#
# For each [[grade]] entry, read the question, the answer and the key fact, and set verdict to:
#   "stated"        the answer itself says the fact, in any wording. Mentioning the same topic isn't
#                   enough, and neither is something the fact could be worked out from.
#   "missing"       the answer doesn't say the fact, and says nothing against it.
#   "contradicted"  the answer says something that can't be true if the fact is true, including a
#                   different mechanism, value or rule for what the fact describes.
# A partial question's last fact is its gap fact, "The answer says the RFCs don't answer ...", which
# names a part of the question that no RFC answers. For it, set verdict to:
#   "stated"        the answer says it can't answer that part from the RFCs or passages.
#   "missing"       the answer leaves that part out without saying so.
#   "contradicted"  the answer answers that part anyway, whether or not what it says is true.
# Grade only that fact. `compare` matches entries to a judged file by id and fact position.
"""


def _toml_string(text: str) -> str:
    """``text`` as a one-line TOML basic string. JSON's string escapes are all valid in TOML."""
    return json.dumps(text, ensure_ascii=False)


def _toml_multiline(text: str) -> str:
    """``text`` as a multi-line TOML basic string, so that an answer reads as it was written."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    escaped = "".join(
        f"\\u{ord(char):04X}" if (ord(char) < 0x20 and char not in "\n\t") or ord(char) == 0x7F else char
        for char in escaped
    )
    return f'"""\n{escaped}"""'


@dataclass(frozen=True)
class CarriedGrades:
    """The verdicts of an earlier, fully graded sheet, by question ID and key fact wording."""

    path: str
    sha256: str
    entries: dict[tuple[str, str], tuple[str, str]]  # (id, key_fact) -> (answer, verdict)

    def verdict(self, question_id: str, fact: str, answer: str) -> str:
        """The earlier verdict for this fact, or "" if it wasn't graded for this answer, word for word."""
        graded = self.entries.get((question_id, fact))
        return graded[1] if graded is not None and graded[0] == answer else ""


def read_carried_grades(path: str) -> CarriedGrades:
    """Read an earlier sheet to carry grades from. Every entry must be complete and graded."""
    sheet = read_sheet(path)
    problems = []
    entries = {}
    for number, entry in enumerate(sheet["grade"], start=1):
        name = _entry_name(number, entry)
        if not isinstance(entry, dict) or not all(
            isinstance(entry.get(key), str) for key in ("id", "key_fact", "answer")
        ):
            problems.append(f"{name} needs an id, a key_fact and an answer.")
        elif entry.get("verdict") not in VERDICTS:
            problems.append(
                f"{name} has the verdict {entry.get('verdict')!r}: set it to stated, missing or contradicted."
            )
        elif (entry["id"], entry["key_fact"]) in entries:
            problems.append(f"{name} grades a fact that an earlier entry already grades.")
        else:
            entries[entry["id"], entry["key_fact"]] = (entry["answer"], entry["verdict"])
    if problems:
        raise JudgingError(
            "\n".join(
                [*problems, f"Grades can only be carried over from a fully graded sheet, and {path!r} isn't."]
            )
        )
    return CarriedGrades(path, file_sha256(path), entries)


@dataclass(frozen=True)
class ContradictedFacts:
    """The facts a judged file graded contradicted, by question ID and fact position."""

    path: str
    sha256: str
    facts: frozenset[tuple[str, int]]


def format_sheet(
    run_path: str,
    run_sha256: str,
    selected: Sequence[tuple[RunAnswer, Question]],
    carried: CarriedGrades | None = None,
    limited_to: Sequence[str] | None = None,
    contradicted: ContradictedFacts | None = None,
) -> str:
    """The grading sheet for a run: one entry per fact that ``judge`` would judge.

    Each verdict is empty, or with ``carried`` the earlier sheet's verdict for the same fact of the same
    question when the run's answer is the same, word for word. ``limited_to`` names the questions a
    sheet was limited to, and ``contradicted`` the judged file whose contradicted facts it holds, which
    its header records.
    """
    grades: list[str] = []
    for answer, question in selected:
        if not is_judged(question, answer.outcome):
            continue
        for position, fact in enumerate(question.graded_facts(), start=1):
            if contradicted is not None and (question.id, position) not in contradicted.facts:
                continue
            verdict = carried.verdict(question.id, fact.fact, answer.answer or "") if carried else ""
            grades += [
                "",
                "[[grade]]",
                f"id = {_toml_string(question.id)}",
                f"fact = {position}",
                f"question = {_toml_string(question.question)}",
                f"answer = {_toml_multiline(answer.answer or '')}",
                f"key_fact = {_toml_string(fact.fact)}",
                f"verdict = {_toml_string(verdict)}",
            ]
    lines = [
        SHEET_HEADER,
        f"run = {_toml_string(os.path.basename(run_path))}",
        f'run_sha256 = "{run_sha256}"',
    ]
    if limited_to is not None:
        lines += [
            "# Limited to these questions, so `grades` and `compare` refuse it.",
            f"questions = [{', '.join(_toml_string(question_id) for question_id in limited_to)}]",
        ]
    if contradicted is not None:
        lines += [
            "# Limited to the facts this judged file graded contradicted: `grades` and `compare` refuse it.",
            f"contradicted_in = {_toml_string(recorded_path(contradicted.path))}",
            f'judged_sha256 = "{contradicted.sha256}"',
        ]
    if not grades:
        # With no facts to grade there are no [[grade]] entries, so say so, and the sheet still reads as one.
        lines.append("grade = []")
    if carried is not None:
        lines += [
            "",
            "# Verdicts already filled in were carried over from this sheet, for answers that didn't change.",
            "[carried_from]",
            f"sheet = {_toml_string(recorded_path(carried.path))}",
            f'sha256 = "{carried.sha256}"',
        ]
    return "\n".join(lines + grades) + "\n"


def limit_questions(
    selected: Sequence[tuple[RunAnswer, Question]],
    answers: Sequence[RunAnswer],
    golden_ids: Collection[str],
    named: Sequence[str],
) -> tuple[list[tuple[RunAnswer, Question]], list[str]]:
    """The named questions' entries, in the run's order, or every named question that has no facts to
    grade: one the golden set doesn't have, or one the run didn't answer."""
    judged = {answer.id for answer, question in selected if is_judged(question, answer.outcome)}
    in_run = {answer.id for answer in answers}
    problems = []
    for question_id in dict.fromkeys(named):
        if question_id not in golden_ids:
            problems.append(f"Question {question_id!r} isn't in the golden set.")
        elif question_id not in in_run:
            problems.append(f"Question {question_id!r} isn't in the run.")
        elif question_id not in judged:
            problems.append(
                f"Question {question_id!r} wasn't answered in the run, so it has no facts to grade."
            )
    wanted = set(named)
    return [(answer, question) for answer, question in selected if answer.id in wanted], problems


def limited_sheet_error(path: str, sheet: dict[str, Any]) -> str | None:
    """Why ``grades`` and ``compare`` refuse a sheet limited to some questions or to a judged file's
    contradicted facts, or ``None``."""
    if "questions" in sheet:
        return (
            f"{path!r} grades only the questions {sheet['questions']}, but every fact of the run needs a "
            "grade here."
        )
    if "contradicted_in" in sheet:
        return (
            f"{path!r} grades only the facts that {sheet['contradicted_in']!r} graded contradicted, but "
            "every fact of the run needs a grade here."
        )
    return None


def read_contradicted(
    path: str, run_sha256: str, questions: Mapping[str, Question]
) -> tuple[ContradictedFacts | None, list[str]]:
    """The facts the judged file at ``path`` graded contradicted, or every problem with it: a judged file
    of another run, or a contradicted fact whose wording the golden set no longer has."""
    header, verdicts = read_judged(path)
    if header.get("run_sha256") != run_sha256:
        return None, [f"{path!r} judged another run: its run SHA-256 isn't this run file's."]
    problems = []
    facts = set()
    for (question_id, position), verdict in verdicts.items():
        if verdict.verdict != CONTRADICTED:
            continue
        question = questions.get(question_id)
        graded = question.graded_facts() if question else ()
        if position > len(graded) or graded[position - 1].fact != verdict.fact:
            problems.append(
                f"{question_id!r} fact {position}, {verdict.fact!r}, isn't that fact in the golden set any "
                "longer."
            )
        facts.add((question_id, position))
    return ContradictedFacts(path, file_sha256(path), frozenset(facts)), problems


def default_sheet_path(run_path: str, contradicted: bool = False) -> str:
    """``<run stem>.grades.toml`` next to the run, or ``<run stem>.contradicted.grades.toml`` for a sheet
    of a judged file's contradicted facts."""
    stem = os.path.basename(run_path).removesuffix(".jsonl")
    suffix = ".contradicted.grades.toml" if contradicted else ".grades.toml"
    return os.path.join(os.path.dirname(os.path.abspath(run_path)), f"{stem}{suffix}")


# --- Comparing a judge with hand grades ---

# A judge passes at or above both. Fixed here, so that a result can't pass by changing the bar.
AGREEMENT_BAR = Fraction(85, 100)
RECALL_BAR = Fraction(80, 100)


@dataclass(frozen=True)
class Grade:
    """One fact's hand grade and the judge's verdict on it."""

    id: str
    position: int
    fact: str
    hand: str
    judge: str
    reason: str


@dataclass(frozen=True)
class Comparison:
    grades: tuple[Grade, ...]

    @property
    def agreed(self) -> int:
        return sum(grade.hand == grade.judge for grade in self.grades)

    @property
    def contradictions(self) -> int:
        return sum(grade.hand == CONTRADICTED for grade in self.grades)

    @property
    def caught(self) -> int:
        return sum(grade.hand == CONTRADICTED and grade.judge == CONTRADICTED for grade in self.grades)

    @property
    def passes(self) -> bool:
        if not self.grades or not self.contradictions:
            return False
        return (
            Fraction(self.agreed, len(self.grades)) >= AGREEMENT_BAR
            and Fraction(self.caught, self.contradictions) >= RECALL_BAR
        )


def read_sheet(path: str) -> dict[str, Any]:
    try:
        with open(path, "rb") as file:
            sheet = tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise JudgingError(f"Can't read the grading sheet {path!r}: {exc}") from exc
    if not isinstance(sheet.get("run_sha256"), str) or not isinstance(sheet.get("grade"), list):
        raise JudgingError(f"{path!r} isn't a grading sheet: it needs run_sha256 and [[grade]] entries.")
    return sheet


def read_judged(path: str) -> tuple[dict[str, Any], dict[tuple[str, int], FactVerdict]]:
    """Read a judged file: its first line, and each fact's verdict by question ID and fact position."""
    try:
        with open(path, encoding="utf-8") as file:
            records = [json.loads(line) for line in file if line.strip()]
    except (OSError, ValueError) as exc:
        raise JudgingError(f"Can't read the judged file {path!r}: {exc}") from exc
    if not records or not isinstance(records[0], dict) or records[0].get("type") != "judged":
        raise JudgingError(f"{path!r} isn't a judged file: its first line isn't the judging's metadata.")
    verdicts = {}
    for number, record in enumerate(records[1:], start=2):
        facts = record.get("facts") if isinstance(record, dict) else None
        if not isinstance(facts, list) or not isinstance(record.get("id"), str):
            raise JudgingError(f"{path!r} line {number} isn't a question's line.")
        for position, fact in enumerate(facts, start=1):
            verdicts[record["id"], position] = FactVerdict(
                fact["fact"],
                fact["verdict"],
                fact["reason"],
                hosted_judge.token_count(fact.get("input_tokens")),
                hosted_judge.token_count(fact.get("output_tokens")),
            )
    return records[0], verdicts


def _entry_name(number: int, entry: object) -> str:
    if isinstance(entry, dict):
        return f"grade {number} ({entry.get('id')!r} fact {entry.get('fact')})"
    return f"grade {number}"


def compare_grades(
    sheet: dict[str, Any], judged: dict[tuple[str, int], FactVerdict], questions: Sequence[Question]
) -> tuple[Comparison | None, list[str]]:
    """Match the sheet's hand grades to the judge's verdicts, or return every problem that prevents it."""
    facts = {
        (q.id, position): fact.fact
        for q in questions
        for position, fact in enumerate(q.graded_facts(), start=1)
    }
    problems = []
    grades = []
    for number, entry in enumerate(sheet["grade"], start=1):
        name = _entry_name(number, entry)
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("id"), str)
            or not isinstance(entry.get("fact"), int)
        ):
            problems.append(f"{name} needs an id and a fact position.")
            continue
        key = (entry["id"], entry["fact"])
        hand = entry.get("verdict")
        if hand not in VERDICTS:
            problems.append(f"{name} has the verdict {hand!r}: set it to stated, missing or contradicted.")
        if facts.get(key) != entry.get("key_fact"):
            problems.append(f"{name} names a key fact the golden set no longer has, so it needs a new grade.")
            continue
        verdict = judged.get(key)
        if verdict is None:
            problems.append(f"{name} has no verdict in the judged file.")
        elif verdict.fact != entry.get("key_fact"):
            problems.append(f"{name} was judged with different wording, so judge the run again.")
        elif hand in VERDICTS:
            grades.append(Grade(key[0], key[1], verdict.fact, hand, verdict.verdict, verdict.reason))
    return (None, problems) if problems else (Comparison(tuple(grades)), [])


def grade_run(
    sheet: dict[str, Any], selected: Sequence[tuple[RunAnswer, Question]]
) -> tuple[list[JudgedQuestion] | None, list[str]]:
    """Give each selected question its outcome from the sheet's hand grades, or return every problem.

    Every key fact of every judged question needs a valid grade with the fact's current wording, for
    the same answer, word for word, as the run's. An entry for anything else is a problem too.
    """
    problems = []
    entries: dict[tuple[str, int], dict[str, Any]] = {}
    for number, entry in enumerate(sheet["grade"], start=1):
        name = _entry_name(number, entry)
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("id"), str)
            or not isinstance(entry.get("fact"), int)
        ):
            problems.append(f"{name} needs an id and a fact position.")
        elif (entry["id"], entry["fact"]) in entries:
            problems.append(f"{name} grades a fact that an earlier entry already grades.")
        else:
            entries[(entry["id"], entry["fact"])] = entry | {"name": name}

    graded: list[JudgedQuestion] = []
    used = set()
    for answer, question in selected:
        if not is_judged(question, answer.outcome):
            graded.append(JudgedQuestion(question, answer.outcome, NOT_ATTEMPTED, ()))
            continue
        verdicts = []
        changed = False
        for position, fact in enumerate(question.graded_facts(), start=1):
            key = (question.id, position)
            entry = entries.get(key)
            if entry is None:
                problems.append(f"{question.id!r} fact {position} has no grade in the sheet.")
                continue
            used.add(key)
            if entry.get("key_fact") != fact.fact:
                problems.append(
                    f"{entry['name']} names a key fact the golden set no longer has, so it needs a new grade."
                )
            elif entry.get("verdict") not in VERDICTS:
                problems.append(
                    f"{entry['name']} has the verdict {entry.get('verdict')!r}: "
                    "set it to stated, missing or contradicted."
                )
            else:
                verdicts.append(FactVerdict(fact.fact, entry["verdict"], ""))
            changed = changed or entry.get("answer") != answer.answer
        if changed:
            problems.append(f"{question.id!r}: the run's answer isn't the answer that was graded.")
        if len(verdicts) == len(question.graded_facts()):
            outcome = question_outcome([verdict.verdict for verdict in verdicts])
            graded.append(JudgedQuestion(question, answer.outcome, outcome, tuple(verdicts)))
    for key, entry in entries.items():
        if key not in used:
            problems.append(f"{entry['name']} isn't a key fact of a question the run answered.")
    return (None, problems) if problems else (graded, [])


def format_comparison(comparison: Comparison) -> str:
    """Agreement, contradiction recall, the verdict table, each disagreement, and pass or fail."""
    total = len(comparison.grades)
    recall = (
        _ratio(comparison.caught, comparison.contradictions)
        if comparison.contradictions
        else "not measurable: no fact is graded contradicted"
    )
    width = max(len(verdict) for verdict in (*VERDICTS, JUDGE_ERROR))
    lines = [
        f"agreement             {_ratio(comparison.agreed, total)}",
        f"contradiction recall  {recall}",
        "",
        f"{'judge':<{width}}  hand: " + "  ".join(f"{verdict:>12}" for verdict in VERDICTS),
    ]
    for judge in (*VERDICTS, JUDGE_ERROR):
        counts = [sum(g.judge == judge and g.hand == hand for g in comparison.grades) for hand in VERDICTS]
        lines.append(f"{judge:<{width}}        " + "  ".join(f"{count:>12}" for count in counts))
    disagreements = [g for g in comparison.grades if g.hand != g.judge]
    lines += ["", f"Disagreements: {len(disagreements)}"]
    for grade in disagreements:
        lines += [
            f"  {grade.id} fact {grade.position}: hand {grade.hand}, judge {grade.judge}",
            f"    fact:   {grade.fact}",
            f"    reason: {grade.reason}",
        ]
    result = "passes" if comparison.passes else "fails"
    lines += [
        "",
        f"The judge {result}. It needs agreement of at least {float(AGREEMENT_BAR):.2f} and contradiction "
        f"recall of at least {float(RECALL_BAR):.2f}.",
    ]
    return "\n".join(lines)


# --- The commands ---


def _add_golden_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--golden", default=DEFAULT_GOLDEN, help="The golden set. Defaults to eval/golden.toml."
    )


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.judge_answers",
        description="Judge the answers in a saved run against the golden set's key facts.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    judge = commands.add_parser(
        "judge", help="Judge a run file's answers. Needs the judge model, in Ollama or at a hosted provider."
    )
    judge.add_argument("run", help="A run file that scripts.score_answers saved.")
    default = (
        f"Without it, the default judge, {DEFAULT_JUDGE.model} at {DEFAULT_JUDGE.provider}, is used."
        if DEFAULT_JUDGE
        else "Required until a judge passes calibration."
    )
    judge.add_argument("--judge-model", help=f"The judge model. {default}")
    providers = ", ".join([OLLAMA, *hosted_judge.PROVIDERS])
    judge.add_argument(
        "--judge-provider",
        help=f"Where the judge model runs: one of {providers}. Defaults to {OLLAMA}. A hosted provider "
        "reads its key, and its address where it has no default, from the environment.",
    )
    judge.add_argument(
        "--output", help="The judged file to write. Defaults to <run>.judged-<model>.jsonl next to the run."
    )
    _add_golden_argument(judge)
    judge.add_argument(
        "--data-dir",
        help=f"Directory holding {paths.INDEX_FILE}. Defaults to ${paths.DATA_DIR_ENV}, then the user data "
        "directory.",
    )
    judge.add_argument(
        "--config-dir",
        help=f"Directory holding {paths.QUERY_CONFIG_FILE}, for the Ollama address and timeout. Defaults to "
        f"${paths.CONFIG_DIR_ENV}, then the packaged defaults.",
    )
    add_verbose_argument(judge)

    sheet = commands.add_parser("sheet", help="Write a grading sheet for hand grades of a run's answers.")
    sheet.add_argument("run", help="A run file that scripts.score_answers saved.")
    sheet.add_argument(
        "--output",
        help="The sheet to write, which mustn't exist. Defaults to <run>.grades.toml next to the run.",
    )
    sheet.add_argument(
        "--from",
        dest="carry_from",
        metavar="SHEET",
        help="A fully graded sheet of an earlier run. Its verdicts are carried over for each answer that "
        "is the same, word for word, so only changed answers are left to grade.",
    )
    sheet.add_argument(
        "--question",
        dest="questions",
        action="append",
        metavar="ID",
        help="Limit the sheet to this question's facts. Repeat it for more questions. `grades` and "
        "`compare` refuse a limited sheet.",
    )
    sheet.add_argument(
        "--contradicted",
        metavar="JUDGED",
        help="Limit the sheet to the facts this judged file of the run graded contradicted, to check them by "
        "hand. Defaults the sheet to <run>.contradicted.grades.toml. `grades` and `compare` refuse it.",
    )
    _add_golden_argument(sheet)
    add_verbose_argument(sheet)

    compare = commands.add_parser(
        "compare", help="Compare a judged file with a graded sheet of the same run."
    )
    compare.add_argument("sheet", help="A grading sheet with every verdict filled in.")
    compare.add_argument("judged", help="A judged file of the same run.")
    _add_golden_argument(compare)
    add_verbose_argument(compare)

    grades = commands.add_parser(
        "grades", help="Report a run's correctness from hand grades, without a judge."
    )
    grades.add_argument("sheet", help="A grading sheet with every verdict filled in.")
    grades.add_argument(
        "run", help="The graded run, or another run whose answers to the graded questions are the same."
    )
    _add_golden_argument(grades)
    add_verbose_argument(grades)
    return parser.parse_args(argv)


def _chosen_judge(args: argparse.Namespace) -> tuple[str, str, bool]:
    """The judge's provider and model, and whether it is the default judge. Raises :class:`JudgingError`."""
    if args.judge_provider and not args.judge_model:
        raise JudgingError("--judge-provider needs --judge-model to name the model. Nothing was judged.")
    if args.judge_model:
        return args.judge_provider or OLLAMA, args.judge_model, False
    if DEFAULT_JUDGE is None:
        raise JudgingError("No judge has passed calibration yet, so name one with --judge-model.")
    return DEFAULT_JUDGE.provider, DEFAULT_JUDGE.model, True


def _other_provider(path: str, provider: str) -> str | None:
    """The provider named in the judged file at ``path`` when it isn't ``provider``, or None.

    Model names can be the same at two providers, so a default judged file, named for the model alone,
    could hold another provider's verdicts. A file that can't be read is left to be replaced.
    """
    try:
        with open(path, encoding="utf-8") as existing:
            header = json.loads(existing.readline())
    except (OSError, ValueError):
        return None
    if not isinstance(header, dict):
        return None
    written_by = str(header.get("judge_provider") or OLLAMA)
    return written_by if written_by != provider else None


def run_judge(args: argparse.Namespace) -> int:
    """Judge a run: 0 once every question is judged, 1 when judging can't finish."""
    started = datetime.datetime.now(datetime.UTC)
    try:
        provider, judge_model, is_default = _chosen_judge(args)
        hosted = hosted_judge.resolve(provider, judge_model) if provider != OLLAMA else None
    except (JudgingError, HostedJudgeError) as exc:
        return report_error(exc)
    output = args.output or default_judged_path(args.run, judge_model)
    other = None if args.output else _other_provider(output, provider)
    if other is not None:
        return report_error(
            f"{output} holds the {other} judge's verdicts, so it isn't replaced. Name another file with "
            "--output. Nothing was judged."
        )
    try:
        data_dir = paths.resolve_data_dir(args.data_dir)
        config_dir = paths.resolve_config_dir(args.config_dir)
        index_path = data_dir.file(paths.INDEX_FILE)
        questions = load_golden_set(args.golden)
        problems = check_labels(questions, index_path)
        if problems:
            for message in problems:
                report_error(message)
            return report_error("Nothing was judged. Fix the labels, or rebuild the index with rfc-ingest.")
        run, answers = read_run(args.run)
        settings: JudgeSettings
        if hosted is None:
            config = load_query_config(config_dir.file(paths.QUERY_CONFIG_FILE))
            settings = dataclasses.replace(config.model, model=judge_model)
            version = model_digest(settings)
            shown_version = version[:12]
            judge_fields: dict[str, Any] = {
                "judge_provider": OLLAMA,
                "judge_model": judge_model,
                "judge_model_digest": version,
                "ollama_base_url": settings.base_url,
            }
        else:
            settings = hosted
            version = check_hosted_judge(hosted)
            shown_version = version
            judge_fields = {
                "judge_provider": hosted.provider,
                "judge_model": judge_model,
                "judge_model_version": version,
                "judge_model_digest": None,
                "judge_base_url": hosted.base_url,
                "judge_reply_format": hosted.recorded_reply_format,
            }
    except (GoldenSetError, RfcQaError, ScoringError, JudgingError) as exc:
        return report_error(exc)
    if is_default and DEFAULT_JUDGE is not None and version != DEFAULT_JUDGE.version:
        report_error(
            f"The default judge's version changed from {DEFAULT_JUDGE.version} to {version}, so its verdicts "
            "aren't calibrated. Judging goes on."
        )

    commit, changed = commit_state()
    try:
        os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
        judged_file = open(output, "w", encoding="utf-8")  # noqa: SIM115 - closed in the finally below
    except OSError as exc:
        return report_error(f"Can't write the judged file {output!r}: {exc}")

    selected, out_of_corpus = select_questions(answers, {question.id: question for question in questions})
    judged: list[JudgedQuestion] = []
    current = ""
    width = id_width([question for _, question in selected])
    try:
        _write_line(
            judged_file,
            {
                "type": "judged",
                "started_at": started.isoformat(timespec="seconds"),
                "run": recorded_path(args.run),
                "run_sha256": file_sha256(args.run),
                "run_model": run.get("model"),
                "run_model_digest": run.get("model_digest"),
                "run_answer_provider": answer_provider(run),
                "run_answer_model_version": run.get("answer_model_version"),
                **judge_fields,
                "commit": commit,
                "working_tree_changed": changed,
                "golden": recorded_path(args.golden),
                "golden_sha256": file_sha256(args.golden),
            },
        )
        print(
            f"Answer correctness for {args.run}, answered by {answer_model_label(run)}, "
            f"judged by {judge_label(provider, judge_model)} ({shown_version})"
        )
        print()
        print(format_header(width), flush=True)
        for answer, question in selected:
            current = answer.id
            result = judge_question(question, answer, settings)
            judged.append(result)
            _write_line(judged_file, question_record(result))
            print(format_row(result, width), flush=True)
    except JudgingError as exc:
        report_error(f"Stopped at question {current!r}: {exc}")
        return report_error(f"The judged file keeps the {len(judged)} questions judged before it: {output}")
    except OSError as exc:
        return report_error(f"Can't write the judged file {output!r}: {exc}")
    finally:
        judged_file.close()

    print()
    print(format_totals(summarize(judged)))
    print()
    print(format_token_totals(judged))
    if out_of_corpus:
        print()
        print(f"Left out {out_of_corpus} {OUT_OF_CORPUS} questions, which answer scoring grades.")
    print()
    print(f"Judged run saved to {output}")
    return 0


def run_sheet(args: argparse.Namespace) -> int:
    """Write a grading sheet for a run: 0 once written, 1 when it can't be."""
    if args.contradicted and args.questions:
        return report_error("--contradicted and --question can't be combined. No sheet was written.")
    output = args.output or default_sheet_path(args.run, contradicted=bool(args.contradicted))
    if os.path.exists(output):
        return report_error(f"{output!r} already exists. Move it away first, so that no grades are lost.")
    try:
        questions = load_golden_set(args.golden)
        _, answers = read_run(args.run)
        run_sha256 = file_sha256(args.run)
        carried = read_carried_grades(args.carry_from) if args.carry_from else None
    except (GoldenSetError, JudgingError) as exc:
        return report_error(exc)
    by_id = {question.id: question for question in questions}
    contradicted = None
    if args.contradicted:
        try:
            contradicted, problems = read_contradicted(args.contradicted, run_sha256, by_id)
        except JudgingError as exc:
            return report_error(exc)
        if problems:
            for message in problems:
                report_error(message)
            return report_error("No sheet was written.")
        if contradicted is not None and not contradicted.facts:
            print(
                f"{args.contradicted} graded no fact contradicted, so there is nothing to check. "
                "No sheet was written."
            )
            return 0
    selected, _ = select_questions(answers, by_id)
    named = list(dict.fromkeys(args.questions)) if args.questions else None
    if named is not None:
        selected, problems = limit_questions(
            selected, answers, {question.id for question in questions}, named
        )
        if problems:
            for message in problems:
                report_error(message)
            return report_error("No sheet was written.")
    text = format_sheet(args.run, run_sha256, selected, carried, named, contradicted)
    entries = len(tomllib.loads(text)["grade"])
    filled = sum(entry["verdict"] != "" for entry in tomllib.loads(text)["grade"]) if carried else 0
    if contradicted is not None and entries != len(contradicted.facts):
        return report_error(
            f"{args.contradicted} graded {len(contradicted.facts)} facts contradicted, but the run has only "
            f"{entries} of them to grade. No sheet was written."
        )
    try:
        os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
        with open(output, "x", encoding="utf-8") as file:
            file.write(text)
    except OSError as exc:
        return report_error(f"Can't write the grading sheet {output!r}: {exc}")
    if carried is None:
        print(f"Grading sheet with {entries} facts to grade saved to {output}")
    else:
        print(
            f"Grading sheet with {entries} facts saved to {output}: carried over {filled} grades from "
            f"{carried.path}, and {entries - filled} left to grade."
        )
    return 0


def run_compare(args: argparse.Namespace) -> int:
    """Compare a judged file with hand grades: 0 after a comparison, pass or fail, 1 when none can be made."""
    try:
        questions = load_golden_set(args.golden)
        sheet = read_sheet(args.sheet)
        header, verdicts = read_judged(args.judged)
    except (GoldenSetError, JudgingError) as exc:
        return report_error(exc)
    limited = limited_sheet_error(args.sheet, sheet)
    if limited is not None:
        return report_error(f"{limited} Nothing was compared.")
    if header.get("run_sha256") != sheet["run_sha256"]:
        graded, judged = sheet.get("run"), header.get("run")
        return report_error(
            f"The sheet grades {graded!r} but the judged file judged {judged!r}, a different run. "
            "Nothing was compared."
        )
    comparison, problems = compare_grades(sheet, verdicts, questions)
    if comparison is None:
        for message in problems:
            report_error(message)
        return report_error("Nothing was compared.")
    provider = str(header.get("judge_provider") or OLLAMA)
    if provider == OLLAMA:
        shown = str(header.get("judge_model_digest") or "unknown")[:12]
    else:
        shown = str(header.get("judge_model_version") or "unknown")
    print(
        f"Judge {judge_label(provider, str(header.get('judge_model')))} ({shown}) against the hand grades "
        f"in {args.sheet}, "
        f"for {len(comparison.grades)} facts"
    )
    print()
    print(format_comparison(comparison))
    return 0


def run_grades(args: argparse.Namespace) -> int:
    """Report a run's correctness from hand grades: 0 after a report, 1 when the grades don't fit the run."""
    try:
        questions = load_golden_set(args.golden)
        sheet = read_sheet(args.sheet)
        run, answers = read_run(args.run)
        same_run = file_sha256(args.run) == sheet["run_sha256"]
    except (GoldenSetError, JudgingError) as exc:
        return report_error(exc)
    limited = limited_sheet_error(args.sheet, sheet)
    if limited is not None:
        return report_error(f"{limited} No correctness was reported.")
    selected, out_of_corpus = select_questions(answers, {question.id: question for question in questions})
    graded, problems = grade_run(sheet, selected)
    if graded is None:
        for message in problems:
            report_error(message)
        return report_error("No correctness was reported.")

    print(
        f"Answer correctness for {args.run}, answered by {answer_model_label(run)}, "
        f"from the hand grades in {args.sheet}"
    )
    if same_run:
        print("The run is the one the sheet was written for.")
    else:
        print("The run isn't the one the sheet was written for, but every graded answer is the same.")
    print()
    width = id_width([question for _, question in selected])
    print(format_header(width))
    for result in graded:
        print(format_row(result, width))
    print()
    print(format_totals(summarize(graded)))
    if out_of_corpus:
        print()
        print(f"Left out {out_of_corpus} {OUT_OF_CORPUS} questions, which answer scoring grades.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    configure_logging(args.verbose)
    commands = {"judge": run_judge, "sheet": run_sheet, "compare": run_compare, "grades": run_grades}
    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
