"""Compare chunk sizes on the golden question set, one index for each size.

Usage: python -m scripts.compare_chunk_sizes DIR [DIR ...] [--golden FILE] [--config-dir DIR] [-v]

Run it from the repository root. Each DIR is a data directory holding an index built by rfc-ingest,
and the indexes may differ only in chunk size. Each index is named by the maximum chunk size it
records, which gives it its role from the :data:`SIZES` table. Every answerable golden question is
retrieved from each index as a query retrieves by default, and scored as scripts/score_retrieval.py
scores it. It ends by testing the tested sizes against the current one in a fixed order, with the test
scripts/compare_embeddings.py uses. It needs Ollama with the indexes' embedding model, and never
changes an index. docs/evaluation.md describes how to read the output.
"""

import argparse
import hashlib
import logging
import os
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from rfc_qa import paths
from rfc_qa.cli import add_verbose_argument, configure_logging, report_error
from rfc_qa.embedding import EmbeddingService
from rfc_qa.errors import RfcQaError
from rfc_qa.query import load_query_config
from rfc_qa.retrieval import retriever
from rfc_qa.retrieval.keyword_index import SearchResult, obsolete_rfcs, read_chunks, read_metadata
from scripts import candidate_test
from scripts.candidate_test import CURRENT, INFORMATION, NEAR_TOP, TESTED, Passed, Ranking
from scripts.score_retrieval import (
    DEFAULT_GOLDEN,
    OUT_OF_CORPUS,
    SEARCH_DEPTH,
    GoldenSetError,
    Question,
    Score,
    check_labels,
    describe_method,
    load_golden_set,
    recorded_path,
    score_question,
    summarize,
)

# Under the package's logger, so that -v shows these records as it does the commands'.
logger = logging.getLogger("rfc_qa.compare_chunk_sizes")


@dataclass(frozen=True)
class Size:
    """A chunk size in the table: the most characters a chunk may hold, and its role."""

    chars: int
    role: str

    @property
    def name(self) -> str:
        return size_name(self.chars)


def size_name(chars: int) -> str:
    return f"{chars:,} chars"


# Each size's role, fixed before the comparison was run: the current size, the sizes tested against it
# in this order, and sizes measured for information only. design.md in the choose-chunk-size change
# explains the choice.
SIZES = (
    Size(1760, CURRENT),
    Size(880, TESTED),
    Size(2640, TESTED),
    Size(1320, INFORMATION),
    Size(2200, INFORMATION),
)

# The settings every index must share, so that the chunk size is the only difference. Each index also
# has to hold the same RFCs and record the same obsolete ones.
SHARED_SETTINGS = (
    "embedding_model_name",
    "embedding_model_digest",
    "embedding_dimensions",
    "embedding_max_tokens",
    "document_prefix",
    "query_prefix",
    "embedding_heading",
)


class ComparisonError(Exception):
    """A problem that stops the comparison, ready to show."""


ONLY_CHUNK_SIZE = "Compare indexes that differ only in chunk size."


@dataclass(frozen=True)
class Index:
    """One data directory's index: its path, the size it records, and what it holds."""

    path: str
    chars: int
    chunk_count: int
    metadata: dict[str, str]
    rfcs: frozenset[int]
    obsolete: dict[int, frozenset[int]]

    @property
    def name(self) -> str:
        return size_name(self.chars)

    @property
    def role(self) -> str:
        return next((size.role for size in SIZES if size.chars == self.chars), INFORMATION)


def read_index(data_dir: str) -> Index:
    """Read what the comparison needs from the index in ``data_dir``, without changing it."""
    path = os.path.join(data_dir, paths.INDEX_FILE)
    metadata = read_metadata(path)
    try:
        chars = int(metadata["max_chunk_chars"])
    except (KeyError, ValueError):
        raise ComparisonError(
            f"The index at {recorded_path(path)} doesn't record a usable max_chunk_chars. "
            "Rebuild it with rfc-ingest."
        ) from None
    chunks = read_chunks(path)
    return Index(
        path, chars, len(chunks), metadata, frozenset(c.rfc_number for c in chunks), obsolete_rfcs(path)
    )


def check_indexes(indexes: Sequence[Index]) -> None:
    """Raise :class:`ComparisonError` unless the indexes differ only in chunk size, each size appears
    once, and the current size is among them."""
    first = indexes[0]
    for index in indexes[1:]:
        both = f"{recorded_path(index.path)} and {recorded_path(first.path)}"
        for key in SHARED_SETTINGS:
            if index.metadata.get(key) != first.metadata.get(key):
                raise ComparisonError(
                    f"{both} record a different {key}: {index.metadata.get(key)!r} and "
                    f"{first.metadata.get(key)!r}. {ONLY_CHUNK_SIZE}"
                )
        if index.rfcs != first.rfcs:
            raise ComparisonError(f"{both} hold different RFCs. {ONLY_CHUNK_SIZE}")
        if index.obsolete != first.obsolete:
            raise ComparisonError(f"{both} record different obsolete RFCs. {ONLY_CHUNK_SIZE}")
    seen: dict[int, Index] = {}
    for index in indexes:
        if index.chars in seen:
            raise ComparisonError(
                f"{recorded_path(seen[index.chars].path)} and {recorded_path(index.path)} both record "
                f"{size_name(index.chars)}. Give each size one index."
            )
        seen[index.chars] = index
    current = next(size for size in SIZES if size.role == CURRENT)
    if current.chars not in seen:
        raise ComparisonError(
            f"The current size's index, {current.name}, is missing. Every size is tested against it."
        )


def ordered(indexes: Sequence[Index]) -> list[Index]:
    """The indexes in :data:`SIZES` order, then any size the table doesn't list, smallest first."""
    place = {size.chars: position for position, size in enumerate(SIZES)}
    return sorted(indexes, key=lambda index: (place.get(index.chars, len(SIZES)), index.chars))


def distinct_sections(results: Sequence[SearchResult]) -> int:
    """How many different sections the first :data:`NEAR_TOP` results come from."""
    return len({(r.chunk.rfc_number, r.chunk.section_number) for r in results[:NEAR_TOP]})


@dataclass(frozen=True)
class Scored:
    """One index's ranking, with its mean distinct sections in the first :data:`NEAR_TOP`."""

    index: Index
    ranking: Ranking
    mean_distinct: float


def score_index(
    index: Index, questions: Sequence[Question], skipped: int, service: EmbeddingService
) -> Scored:
    """Retrieve every question from ``index`` as a query does by default, and score it."""
    obsolete = frozenset(index.obsolete)
    scores: list[Score] = []
    distinct = []
    start = time.perf_counter()
    for question in questions:
        results = retriever.retrieve(index.path, question.question, SEARCH_DEPTH, service)
        scores.append(score_question(question, results, obsolete))
        distinct.append(distinct_sections(results))
    ms = (time.perf_counter() - start) * 1000 / len(questions) if questions else 0.0
    ranking = Ranking(index.name, scores, summarize(scores, skipped), ms)
    return Scored(index, ranking, sum(distinct) / len(distinct) if distinct else 0.0)


def choose(passed: Sequence[Passed]) -> str:
    """The outcome when at least one tested size passes: the one with the higher hit@5, and the first in
    table order when two are equal."""
    best = passed[0]
    for entry in passed[1:]:
        if entry.ranking.summary.hits[NEAR_TOP] > best.ranking.summary.hits[NEAR_TOP]:
            best = entry
    review = ", review needed" if best.review else ""
    if len(passed) == 1:
        return f"Outcome: {best.name} passes{review}, so the chunk size becomes {best.name}."
    hits = {entry.ranking.summary.hits[NEAR_TOP] for entry in passed}
    why = (
        f"the higher hit@{NEAR_TOP}"
        if len(hits) > 1
        else f"equal hit@{NEAR_TOP} and comes first in the table"
    )
    return (
        f"Outcome: {', '.join(entry.name for entry in passed)} pass. {best.name} has {why}{review}, so "
        f"the chunk size becomes {best.name}, after the owner's review."
    )


def _ratio(count: int, total: int) -> str:
    return f"{count}/{total}"


def format_header(indexes: Sequence[Index], golden: str, golden_sha256: str, questions: int) -> str:
    first = indexes[0].metadata
    lines = [
        f"Chunk-size comparison on {questions} questions ({describe_method(retriever.METHOD)}, search depth "
        f"{SEARCH_DEPTH}, status-aware ranking {'on' if retriever.STATUS_AWARE else 'off'})",
        "",
        f"Embedding model {first.get('embedding_model_name')}, digest {first.get('embedding_model_digest')}; "
        f"document prefix {first.get('document_prefix', '')!r}, question prefix "
        f"{first.get('query_prefix', '')!r}, heading {first.get('embedding_heading', 'line')}",
        f"Golden  {recorded_path(golden)}: SHA-256 {golden_sha256}",
        "",
        "Indexes",
    ]
    lines += [
        f"  {index.name}: {index.role}; {index.chunk_count} chunks; {recorded_path(index.path)}"
        for index in indexes
    ]
    return "\n".join(lines)


def format_totals(scored: Sequence[Scored]) -> str:
    width = max(len(entry.index.name) for entry in scored)
    lines = [
        f"{'size':<{width}}  {'role':<11}  {'chunks':>6}  hit@1   hit@5   MRR   trap   exposure  "
        f"sections in first {NEAR_TOP}  ms/question"
    ]
    for entry in scored:
        summary = entry.ranking.summary
        exposure = "-" if summary.traps_exposed is None else _ratio(summary.traps_exposed, summary.traps)
        lines.append(
            f"{entry.index.name:<{width}}  {entry.index.role:<11}  {entry.index.chunk_count:>6}  "
            f"{_ratio(summary.hits[1], summary.scored):<6}  "
            f"{_ratio(summary.hits[NEAR_TOP], summary.scored):<6}  "
            f"{summary.mean_reciprocal_rank:.2f}  {_ratio(summary.traps_caught, summary.traps):<5}  "
            f"{exposure:<8}  {entry.mean_distinct:<19.2f}  {entry.ranking.ms_per_question or 0:.1f}"
        )
    return "\n".join(lines)


def format_ranks(scored: Sequence[Scored]) -> str:
    """Each question's rank in each index, for comparing them question by question."""
    width = max(len(score.question.id) for score in scored[0].ranking.scores)
    lines = [f"{'question':<{width}}  " + "  ".join(f"{entry.index.name:>11}" for entry in scored)]
    for position, score in enumerate(scored[0].ranking.scores):
        ranks = [entry.ranking.scores[position].rank for entry in scored]
        lines.append(
            f"{score.question.id:<{width}}  " + "  ".join(f"{'-' if r is None else r:>11}" for r in ranks)
        )
    return "\n".join(lines)


def format_test(scored: Sequence[Scored]) -> str:
    current = next(entry for entry in scored if entry.index.role == CURRENT)
    others = [entry for entry in scored if entry.index.role != CURRENT]
    selected = {entry.index.name for entry in scored}
    sequence = candidate_test.in_sequence(SIZES, selected)

    def pairs(keep: Callable[[Scored], bool]) -> list[tuple[str, Ranking]]:
        return [(entry.index.name, entry.ranking) for entry in others if keep(entry)]

    return candidate_test.format_test(
        (current.index.name, current.ranking),
        pairs(lambda entry: entry.index.name in sequence),
        pairs(lambda entry: entry.index.role != TESTED),
        pairs(lambda entry: entry.index.role == TESTED and entry.index.name not in sequence),
        noun="size",
        outcome=choose,
    )


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    sizes = ", ".join(f"{size.name} ({size.role})" for size in SIZES)
    parser = argparse.ArgumentParser(
        prog="python -m scripts.compare_chunk_sizes",
        description=f"Compare chunk sizes on the golden set, one index for each: {sizes}. Needs Ollama.",
    )
    parser.add_argument(
        "data_dirs", nargs="+", metavar="DIR", help=f"A data directory holding {paths.INDEX_FILE}."
    )
    parser.add_argument(
        "--golden", default=DEFAULT_GOLDEN, help="The golden set. Defaults to eval/golden.toml."
    )
    parser.add_argument(
        "--config-dir",
        help=f"Directory holding {paths.QUERY_CONFIG_FILE}, for Ollama's address. Defaults to "
        f"${paths.CONFIG_DIR_ENV}, then the packaged defaults.",
    )
    add_verbose_argument(parser)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Compare the sizes: 0 once every index is scored, 1 when the comparison can't finish."""
    args = _parse_args(argv)
    configure_logging(args.verbose)
    try:
        indexes = ordered([read_index(data_dir) for data_dir in args.data_dirs])
        check_indexes(indexes)
        all_questions = load_golden_set(args.golden)
        for index in indexes:
            problems = check_labels(all_questions, index.path)
            if problems:
                for message in problems:
                    report_error(message)
                return report_error(
                    f"Nothing was scored. Fix the labels, or rebuild {recorded_path(index.path)}."
                )
        service = load_query_config(paths.resolve_config_dir(args.config_dir).file(paths.QUERY_CONFIG_FILE))
        questions = [question for question in all_questions if question.kind != OUT_OF_CORPUS]
        skipped = len(all_questions) - len(questions)
        with open(args.golden, "rb") as golden_file:
            golden_sha256 = hashlib.sha256(golden_file.read()).hexdigest()
        scored = []
        for index in indexes:
            logger.info("Scoring %s", index.name)
            scored.append(score_index(index, questions, skipped, service.embedding_service))
    except (GoldenSetError, ComparisonError, OSError) as exc:
        return report_error(exc)
    except RfcQaError as exc:
        report_error(exc)
        return report_error("Nothing was scored.")

    print(format_header(indexes, args.golden, golden_sha256, len(questions)))
    print()
    print(format_totals(scored))
    print()
    print(format_ranks(scored))
    print()
    print(format_test(scored))
    return 0


if __name__ == "__main__":
    sys.exit(main())
