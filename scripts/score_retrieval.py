"""Score retrieval against the golden question set.

Usage: python scripts/score_retrieval.py [--method METHOD [--fusion-k K] [--vector-weight W]]
       [--data-dir DIR] [--config-dir DIR] [--golden FILE] [-v]

The golden set, eval/golden.toml, lists questions and the RFC sections that answer them. This script
checks the set's structure, checks that every labeled section is in the index, then retrieves
passages for each question as a query does, or by the method --method names, and reports where the
first expected section ranks. It needs a built index, and Ollama with the index's embedding model to
embed each question unless the method is keyword, but no answer model. docs/evaluation.md describes
the format and how to read the output.
"""

import argparse
import logging
import math
import os
import sys
import tomllib
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any

from rfc_qa import paths
from rfc_qa.cli import add_verbose_argument, configure_logging, report_error
from rfc_qa.errors import RfcQaError
from rfc_qa.query import load_query_config
from rfc_qa.retrieval import retriever
from rfc_qa.retrieval.keyword_index import SearchResult, obsolete_rfcs, read_section_texts

# Under the package's logger, so that -v shows these records as it does the commands'.
logger = logging.getLogger("rfc_qa.score_retrieval")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_GOLDEN = os.path.join(ROOT, "eval", "golden.toml")


def recorded_path(path: str) -> str:
    """The form of a path that a saved file records, which names no user's home directory.

    A path in the repository is relative to its root, a path in the home directory starts with ~, and
    any other path is absolute. Run files and judged files are committed, so they mustn't hold a
    username.
    """
    absolute = os.path.abspath(path)
    home = os.path.expanduser("~")
    if os.path.commonpath([absolute, ROOT]) == ROOT:
        return os.path.relpath(absolute, ROOT)
    if home != "/" and os.path.commonpath([absolute, home]) == home:
        return os.path.join("~", os.path.relpath(absolute, home))
    return absolute


DIRECT = "direct"
MULTI_SECTION = "multi-section"
STALE_TRAP = "stale-trap"
VERSION_SPECIFIC = "version-specific"
PARTIAL = "partial"
OUT_OF_CORPUS = "out-of-corpus"
KINDS = (DIRECT, MULTI_SECTION, STALE_TRAP, VERSION_SPECIFIC, PARTIAL, OUT_OF_CORPUS)

# How many results each question's search returns. A rank deeper than this is reported as not found.
SEARCH_DEPTH = 20
# hit@k is reported for these k. 5 is the number of passages a query sends the model.
HIT_KS = (1, 5)

# A stale-trap question is exposed when a result this high comes from an obsolete RFC: the passages a
# query sends the model.
EXPOSURE_DEPTH = 5
# How many of each question's results -v shows.
_LOGGED_RESULTS = 5

# The most facts a question can be graded on: its key facts, and a partial question's gap with them.
# Each fact states one claim, so a claim with two parts takes two facts.
MAX_KEY_FACTS = 5
# A partial question's gap is graded as one more fact, worded this way and placed after its key facts.
GAP_FACT_PREFIX = "The answer says the RFCs don't answer "

_QUESTION_KEYS = {"id", "kind", "question", "expected", "obsolete", "key_facts", "gap"}
_EXPECTED_KEYS = {"rfc", "section", "quote", "replaced_by"}
_OBSOLETE_KEYS = {"rfc", "section", "replaced_by"}
_KEY_FACT_KEYS = {"fact", "rfc", "section", "quote"}


class GoldenSetError(Exception):
    """A problem with the golden set or its labels, ready to show."""


@dataclass(frozen=True)
class Label:
    """An RFC section named by a question. ``replaced_by`` is the newest RFC that obsoletes ``rfc``."""

    rfc: int
    section: str
    quote: str | None = None
    replaced_by: int | None = None


@dataclass(frozen=True)
class KeyFact:
    """A statement a correct answer makes, with the expected section and quote that support it."""

    fact: str
    rfc: int
    section: str
    quote: str


@dataclass(frozen=True)
class GapFact:
    """The part of a partial question that no RFC in the corpus answers, graded as its last fact.

    It has no section or quote: the answer is meant to say it can't answer this part.
    """

    gap: str

    @property
    def fact(self) -> str:
        return GAP_FACT_PREFIX + self.gap


# A fact that a question's answer is graded on.
GradedFact = KeyFact | GapFact


@dataclass(frozen=True)
class Question:
    id: str
    kind: str
    question: str
    expected: tuple[Label, ...]
    obsolete: tuple[Label, ...]
    key_facts: tuple[KeyFact, ...] = ()
    gap: str | None = None

    def graded_facts(self) -> tuple[GradedFact, ...]:
        """The facts an answer to this question is graded on: its key facts, then its gap fact."""
        if self.gap is None:
            return self.key_facts
        return (*self.key_facts, GapFact(self.gap))


def _is_rfc_number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _parse_label(raw: object, where: str, allowed: set[str]) -> Label:
    if not isinstance(raw, dict):
        raise GoldenSetError(f'{where} must be a table, such as {{ rfc = 9110, section = "15.5.5" }}.')
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise GoldenSetError(f"{where} has unknown fields: {', '.join(unknown)}.")
    rfc = raw.get("rfc")
    if not _is_rfc_number(rfc):
        raise GoldenSetError(f"{where} needs an RFC number in 'rfc'.")
    section = raw.get("section")
    if not isinstance(section, str) or not section.strip():
        raise GoldenSetError(f"{where} needs a section number in 'section', as a string such as \"3.4\".")
    quote = raw.get("quote")
    if quote is not None and (not isinstance(quote, str) or not quote.strip()):
        raise GoldenSetError(f"{where} has an empty 'quote'.")
    replaced_by = raw.get("replaced_by")
    if replaced_by is not None:
        if not _is_rfc_number(replaced_by):
            raise GoldenSetError(f"{where} needs an RFC number in 'replaced_by'.")
        if replaced_by == rfc:
            raise GoldenSetError(f"{where} can't be replaced by its own RFC.")
    assert isinstance(rfc, int)
    return Label(rfc, section, quote, replaced_by)


def _parse_labels(raw: dict[str, Any], key: str, where: str, allowed: set[str]) -> tuple[Label, ...]:
    entries = raw.get(key, [])
    if not isinstance(entries, list):
        raise GoldenSetError(f"{where}: '{key}' must be a list of sections.")
    return tuple(_parse_label(entry, f"{where}: {key} {i + 1}", allowed) for i, entry in enumerate(entries))


def _parse_key_fact(raw: object, where: str) -> KeyFact:
    if not isinstance(raw, dict):
        raise GoldenSetError(
            f"{where} must be a table, such as "
            '{ fact = "...", rfc = 9110, section = "15.5.5", quote = "..." }.'
        )
    unknown = sorted(set(raw) - _KEY_FACT_KEYS)
    if unknown:
        raise GoldenSetError(f"{where} has unknown fields: {', '.join(unknown)}.")
    fact = raw.get("fact")
    if not isinstance(fact, str) or not fact.strip():
        raise GoldenSetError(f"{where} needs the statement in 'fact'.")
    quote = raw.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        raise GoldenSetError(f"{where} needs a 'quote' from its section.")
    label = _parse_label({"rfc": raw.get("rfc"), "section": raw.get("section")}, where, {"rfc", "section"})
    return KeyFact(fact, label.rfc, label.section, quote)


def _parse_key_facts(raw: dict[str, Any], where: str) -> tuple[KeyFact, ...]:
    entries = raw.get("key_facts", [])
    if not isinstance(entries, list):
        raise GoldenSetError(f"{where}: 'key_facts' must be a list of facts.")
    if len(entries) > MAX_KEY_FACTS:
        raise GoldenSetError(f"{where}: lists {len(entries)} key facts, more than {MAX_KEY_FACTS}.")
    return tuple(_parse_key_fact(entry, f"{where}: key fact {i + 1}") for i, entry in enumerate(entries))


def _check_key_facts(question: Question, where: str) -> None:
    if question.kind == OUT_OF_CORPUS and question.key_facts:
        raise GoldenSetError(f"{where}: an {OUT_OF_CORPUS} question has no key facts.")
    expected = {(label.rfc, label.section) for label in question.expected}
    for position, fact in enumerate(question.key_facts, start=1):
        if (fact.rfc, fact.section) not in expected:
            raise GoldenSetError(
                f"{where}: key fact {position} names RFC {fact.rfc} section {fact.section}, "
                "which isn't one of its expected sections."
            )


def _check_gap(question: Question, where: str) -> None:
    if question.kind != PARTIAL:
        if question.gap is not None:
            raise GoldenSetError(f"{where}: only a {PARTIAL} question has a 'gap'.")
        return
    if question.gap is None:
        raise GoldenSetError(f"{where}: a {PARTIAL} question needs a 'gap': the part no RFC answers.")
    if len(question.key_facts) + 1 > MAX_KEY_FACTS:
        raise GoldenSetError(
            f"{where}: lists {len(question.key_facts)} key facts and a gap, more than {MAX_KEY_FACTS} "
            "facts in all."
        )


def _parse_gap(raw: dict[str, Any], where: str) -> str | None:
    gap = raw.get("gap")
    if gap is None:
        return None
    if not isinstance(gap, str) or not gap.strip():
        raise GoldenSetError(f"{where}: 'gap' must name the part of the question no RFC answers.")
    return gap


def _check_kind_rules(question: Question, where: str) -> None:
    if question.kind == OUT_OF_CORPUS:
        if question.expected:
            raise GoldenSetError(f"{where}: an {OUT_OF_CORPUS} question has no expected sections.")
    elif not question.expected:
        raise GoldenSetError(f"{where}: needs at least one expected section.")
    for label in question.expected:
        if label.quote is None:
            raise GoldenSetError(
                f"{where}: expected section RFC {label.rfc} {label.section} needs a 'quote'."
            )
    if question.kind == STALE_TRAP and not question.obsolete:
        raise GoldenSetError(f"{where}: a {STALE_TRAP} question needs at least one obsolete section.")
    if question.kind != STALE_TRAP and question.obsolete:
        raise GoldenSetError(f"{where}: only a {STALE_TRAP} question lists obsolete sections.")
    for label in question.obsolete:
        if label.replaced_by is None:
            raise GoldenSetError(
                f"{where}: obsolete section RFC {label.rfc} {label.section} needs 'replaced_by'."
            )
    for label in question.expected:
        if question.kind == VERSION_SPECIFIC and label.replaced_by is None:
            raise GoldenSetError(
                f"{where}: expected section RFC {label.rfc} {label.section} of a {VERSION_SPECIFIC} "
                "question needs 'replaced_by'."
            )
        if question.kind != VERSION_SPECIFIC and label.replaced_by is not None:
            raise GoldenSetError(
                f"{where}: only a {VERSION_SPECIFIC} question's expected sections have 'replaced_by'."
            )


def _parse_question(raw: object, index: int) -> Question:
    where = f"question {index}"
    if not isinstance(raw, dict):
        raise GoldenSetError(f"{where} must be a [[question]] table.")
    question_id = raw.get("id")
    if not isinstance(question_id, str) or not question_id.strip():
        raise GoldenSetError(f"{where} needs an 'id'.")
    where = f"question {question_id!r}"
    unknown = sorted(set(raw) - _QUESTION_KEYS)
    if unknown:
        raise GoldenSetError(f"{where} has unknown fields: {', '.join(unknown)}.")
    kind = raw.get("kind")
    if kind not in KINDS:
        raise GoldenSetError(f"{where}: 'kind' must be one of {', '.join(KINDS)}, not {kind!r}.")
    text = raw.get("question")
    if not isinstance(text, str) or not text.strip():
        raise GoldenSetError(f"{where} needs the question text in 'question'.")
    assert isinstance(kind, str)
    question = Question(
        question_id,
        kind,
        text,
        _parse_labels(raw, "expected", where, _EXPECTED_KEYS),
        _parse_labels(raw, "obsolete", where, _OBSOLETE_KEYS),
        _parse_key_facts(raw, where),
        _parse_gap(raw, where),
    )
    _check_kind_rules(question, where)
    _check_key_facts(question, where)
    _check_gap(question, where)
    return question


def load_golden_set(path: str) -> list[Question]:
    """Read the golden set at ``path`` and check its structure.

    Raises :class:`GoldenSetError` naming the file, and the question when there is one.
    """
    try:
        with open(path, "rb") as file:
            document = tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise GoldenSetError(f"Failed to read golden set {path!r}: {exc}") from exc
    raw_questions = document.get("question")
    unknown = sorted(set(document) - {"question"})
    try:
        if unknown:
            raise GoldenSetError(f"unknown top-level fields: {', '.join(unknown)}.")
        if not isinstance(raw_questions, list) or not raw_questions:
            raise GoldenSetError("no [[question]] tables.")
        questions = [_parse_question(raw, i + 1) for i, raw in enumerate(raw_questions)]
        seen: set[str] = set()
        for question in questions:
            if question.id in seen:
                raise GoldenSetError(f"question {question.id!r} appears more than once.")
            seen.add(question.id)
    except GoldenSetError as exc:
        raise GoldenSetError(f"Golden set {path!r}: {exc}") from None
    return questions


def rfcs_outside(questions: list[Question], corpus: set[int]) -> list[str]:
    """Return a message for each label whose RFC, or replacing RFC, isn't in ``corpus``."""
    return [
        f"question {question.id!r}: RFC {number} isn't in the corpus."
        for question in questions
        for label in (*question.expected, *question.obsolete)
        for number in (label.rfc, label.replaced_by)
        if number is not None and number not in corpus
    ]


@dataclass(frozen=True)
class Score:
    """Where a question's first expected and first obsolete results ranked, counting from 1."""

    question: Question
    rank: int | None
    obsolete_rank: int | None = None
    # For a stale-trap question scored with the index's status: an obsolete RFC in the first results.
    exposed: bool | None = None

    def hit(self, k: int) -> bool:
        return self.rank is not None and self.rank <= k

    @property
    def reciprocal_rank(self) -> float:
        return 0.0 if self.rank is None else 1.0 / self.rank

    @property
    def trap_caught(self) -> bool:
        """A stale-trap question whose obsolete result ranks above every expected result."""
        if self.question.kind != STALE_TRAP or self.obsolete_rank is None:
            return False
        return self.rank is None or self.obsolete_rank < self.rank


def _first_rank(labels: Sequence[Label], results: Sequence[SearchResult]) -> int | None:
    sections = {(label.rfc, label.section) for label in labels}
    for position, result in enumerate(results[:SEARCH_DEPTH], start=1):
        if (result.chunk.rfc_number, result.chunk.section_number) in sections:
            return position
    return None


def score_question(
    question: Question, results: Sequence[SearchResult], obsolete: Collection[int] | None = None
) -> Score:
    """Rank ``results``, best first, against the question's labels. Only exact sections match.

    With ``obsolete``, the RFCs the index records as obsolete, a stale-trap question is also scored for
    exposure: whether any of its first :data:`EXPOSURE_DEPTH` results comes from one of them.
    """
    if question.kind == OUT_OF_CORPUS:
        raise ValueError(f"question {question.id!r} is {OUT_OF_CORPUS}, which retrieval doesn't score.")
    exposed = None
    if obsolete is not None and question.kind == STALE_TRAP:
        exposed = any(result.chunk.rfc_number in obsolete for result in results[:EXPOSURE_DEPTH])
    return Score(
        question,
        _first_rank(question.expected, results),
        _first_rank(question.obsolete, results),
        exposed,
    )


@dataclass(frozen=True)
class KindTotals:
    kind: str
    scored: int
    hits: dict[int, int]


@dataclass(frozen=True)
class Summary:
    scored: int
    hits: dict[int, int]
    mean_reciprocal_rank: float
    traps: int
    traps_caught: int
    by_kind: tuple[KindTotals, ...]
    skipped: int
    # Stale-trap questions exposed to an obsolete RFC, or None when exposure wasn't scored.
    traps_exposed: int | None = None


def summarize(scores: Sequence[Score], skipped: int = 0) -> Summary:
    """Total the scores. ``skipped`` is the number of out-of-corpus questions left out."""
    by_kind = tuple(
        KindTotals(kind, len(group), {k: sum(s.hit(k) for s in group) for k in HIT_KS})
        for kind in KINDS
        if (group := [s for s in scores if s.question.kind == kind])
    )
    traps = [s for s in scores if s.question.kind == STALE_TRAP]
    measured = [s for s in traps if s.exposed is not None]
    return Summary(
        scored=len(scores),
        hits={k: sum(s.hit(k) for s in scores) for k in HIT_KS},
        mean_reciprocal_rank=sum(s.reciprocal_rank for s in scores) / len(scores) if scores else 0.0,
        traps=len(traps),
        traps_caught=sum(s.trap_caught for s in traps),
        by_kind=by_kind,
        skipped=skipped,
        traps_exposed=sum(bool(s.exposed) for s in measured) if measured else None,
    )


def missing_labels(questions: Sequence[Question], sections: set[tuple[int, str]]) -> list[str]:
    """Return a message for each expected or obsolete section with no chunk in the index."""
    return [
        f"question {question.id!r}: RFC {label.rfc} section {label.section} isn't in the index."
        for question in questions
        for label in (*question.expected, *question.obsolete)
        if (label.rfc, label.section) not in sections
    ]


def _collapse(text: str) -> str:
    return " ".join(text.split())


def unsupported_quotes(questions: Sequence[Question], texts: dict[tuple[int, str], str]) -> list[str]:
    """Return a message for each key fact whose quote isn't in its section's text, whitespace aside."""
    collapsed = {key: _collapse(text) for key, text in texts.items()}
    return [
        f"question {question.id!r}: key fact {position}'s quote isn't in "
        f"RFC {fact.rfc} section {fact.section}."
        for question in questions
        for position, fact in enumerate(question.key_facts, start=1)
        if _collapse(fact.quote) not in collapsed.get((fact.rfc, fact.section), "")
    ]


def check_labels(questions: Sequence[Question], index_path: str) -> list[str]:
    """Check the labels against the index: each section has a chunk, and each key-fact quote is there.

    Returns a message for each problem. Raises :class:`~rfc_qa.errors.IndexUnavailableError` if the
    index is missing or can't be read.
    """
    texts = read_section_texts(index_path)
    return missing_labels(questions, set(texts)) + unsupported_quotes(questions, texts)


def _ratio(count: int, total: int) -> str:
    return f"{count}/{total} ({count / total:.2f})" if total else f"{count}/0"


def describe_method(
    method: str, settings: retriever.HybridSettings | None = None, status_aware: bool | None = None
) -> str:
    """How a report's first line names a retrieval method, as passage retrieval names it, with its
    fusion settings for ``hybrid``. ``status_aware`` of ``None`` means passage retrieval's default."""
    name = retriever.method_name(method, status_aware)
    if method != "hybrid":
        return f"{name} retrieval"
    settings = settings or retriever.HYBRID_SETTINGS
    return (
        f"{name} retrieval, k = {settings.fusion_k:g}, w = {settings.vector_weight:g}, "
        f"fusion depth {retriever.FUSION_DEPTH}"
    )


def format_report(
    scores: Sequence[Score],
    summary: Summary,
    index_path: str,
    title: str | None = None,
    method: str | None = None,
) -> str:
    """The per-question table, the totals and the totals by kind, as printed.

    ``title`` replaces the first line, which otherwise names the index and ``method``, a description
    from :func:`describe_method` that defaults to the default method's.
    """
    id_width = max([len("id"), *(len(s.question.id) for s in scores)])
    kind_width = max(len(kind) for kind in KINDS)
    if title is None:
        title = (
            f"Retrieval scores for {summary.scored} questions, from {index_path} "
            f"({method or describe_method(retriever.METHOD)}, search depth {SEARCH_DEPTH})"
        )
    # The exposed column and total appear only when exposure was scored.
    with_exposure = summary.traps_exposed is not None
    header = f"{'id':<{id_width}}  {'kind':<{kind_width}}  {'rank':>4}  trap"
    lines = [title, "", header + ("  exposed" if with_exposure else "")]
    for score in scores:
        rank = "-" if score.rank is None else str(score.rank)
        trap = ("yes" if score.trap_caught else "no") if score.question.kind == STALE_TRAP else "-"
        row = f"{score.question.id:<{id_width}}  {score.question.kind:<{kind_width}}  {rank:>4}  {trap}"
        if with_exposure:
            exposed = "-" if score.exposed is None else ("yes" if score.exposed else "no")
            row = f"{row:<{len(header)}}  {exposed}"
        lines.append(row)
    hits = "    ".join(f"hit@{k}  {_ratio(summary.hits[k], summary.scored)}" for k in HIT_KS)
    traps = _ratio(summary.traps_caught, summary.traps) if summary.traps else "-"
    exposure = ""
    if summary.traps_exposed is not None:
        exposure = f"    stale exposure {_ratio(summary.traps_exposed, summary.traps)}"
    lines += ["", f"{hits}    MRR {summary.mean_reciprocal_rank:.2f}{exposure}    trap rate {traps}"]
    if summary.by_kind:
        header = "".join(f"{f'hit@{k}':<15}" for k in HIT_KS).rstrip()
        lines += ["", f"{'kind':<{kind_width}}  {header}"]
        for totals in summary.by_kind:
            cells = "".join(f"{_ratio(totals.hits[k], totals.scored):<15}" for k in HIT_KS).rstrip()
            lines.append(f"{totals.kind:<{kind_width}}  {cells}")
    lines += ["", f"Skipped {summary.skipped} {OUT_OF_CORPUS} questions."]
    return "\n".join(lines)


def _log_results(question: Question, results: Sequence[SearchResult]) -> None:
    logger.info("%s: %s", question.id, question.question)
    for position, result in enumerate(results[:_LOGGED_RESULTS], start=1):
        chunk = result.chunk
        logger.info(
            "  %d. RFC %d section %s: %s",
            position,
            chunk.rfc_number,
            chunk.section_number,
            chunk.section_title,
        )


def _hybrid_settings(
    parser: argparse.ArgumentParser, args: argparse.Namespace
) -> retriever.HybridSettings | None:
    """The fusion settings the flags give, or exit with status 2 when they don't apply or aren't valid."""
    if args.fusion_k is None and args.vector_weight is None:
        return None
    if args.method != "hybrid":
        parser.error("--fusion-k and --vector-weight apply only to --method hybrid.")
    default = retriever.HYBRID_SETTINGS
    settings = retriever.HybridSettings(
        fusion_k=default.fusion_k if args.fusion_k is None else args.fusion_k,
        vector_weight=default.vector_weight if args.vector_weight is None else args.vector_weight,
    )
    if not all(map(math.isfinite, (settings.fusion_k, settings.vector_weight))):
        parser.error("--fusion-k and --vector-weight must be finite numbers.")
    if settings.fusion_k < 0 or settings.vector_weight <= 0:
        parser.error("--fusion-k must be at least 0, and --vector-weight more than 0.")
    return settings


def main(argv: Sequence[str] | None = None) -> int:
    """Score retrieval against the golden set: 0 once scored, 1 for a problem with the set or the index."""
    parser = argparse.ArgumentParser(description="Score retrieval against the golden question set.")
    parser.add_argument(
        "--data-dir",
        help=f"Directory holding {paths.INDEX_FILE}. Defaults to ${paths.DATA_DIR_ENV}, then the user data "
        "directory.",
    )
    parser.add_argument(
        "--config-dir",
        help=f"Directory holding {paths.QUERY_CONFIG_FILE}, for Ollama's address. Defaults to "
        f"${paths.CONFIG_DIR_ENV}, then the packaged defaults.",
    )
    parser.add_argument(
        "--golden", default=DEFAULT_GOLDEN, help="The golden set. Defaults to eval/golden.toml."
    )
    parser.add_argument(
        "--method",
        choices=retriever.METHODS,
        default=retriever.METHOD,
        help=f"The retrieval method to score. Defaults to {retriever.METHOD}, the one queries use.",
    )
    parser.add_argument(
        "--fusion-k",
        type=float,
        help="With --method hybrid, the fusion constant k. Defaults to "
        f"{retriever.HYBRID_SETTINGS.fusion_k:g}.",
    )
    parser.add_argument(
        "--vector-weight",
        type=float,
        help="With --method hybrid, the weight of the vector ranking. Defaults to "
        f"{retriever.HYBRID_SETTINGS.vector_weight:g}.",
    )
    parser.add_argument(
        "--status-aware",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Move passages from obsolete RFCs below current ones, unless the question names them, or "
        f"not. Defaults to {'on' if retriever.STATUS_AWARE else 'off'}, as queries retrieve.",
    )
    add_verbose_argument(parser)
    args = parser.parse_args(argv)
    settings = _hybrid_settings(parser, args)
    configure_logging(args.verbose)

    index_path = paths.resolve_data_dir(args.data_dir).file(paths.INDEX_FILE)
    try:
        service = None
        if args.method != "keyword":
            config_dir = paths.resolve_config_dir(args.config_dir)
            service = load_query_config(config_dir.file(paths.QUERY_CONFIG_FILE)).embedding_service
        questions = load_golden_set(args.golden)
        problems = check_labels(questions, index_path)
        if problems:
            for message in problems:
                report_error(message)
            return report_error("Nothing was scored. Fix the labels, or rebuild the index with rfc-ingest.")
        obsolete = obsolete_rfcs(index_path)
        scores = []
        for question in questions:
            if question.kind == OUT_OF_CORPUS:
                continue
            results = retriever.retrieve(
                index_path,
                question.question,
                SEARCH_DEPTH,
                service,
                method=args.method,
                hybrid_settings=settings or retriever.HYBRID_SETTINGS,
                status_aware=args.status_aware,
            )
            _log_results(question, results)
            scores.append(score_question(question, results, obsolete))
    except (GoldenSetError, RfcQaError) as exc:
        return report_error(exc)
    skipped = sum(question.kind == OUT_OF_CORPUS for question in questions)
    summary = summarize(scores, skipped)
    method = describe_method(args.method, settings, args.status_aware)
    print(format_report(scores, summary, index_path, method=method))
    return 0


if __name__ == "__main__":
    sys.exit(main())
