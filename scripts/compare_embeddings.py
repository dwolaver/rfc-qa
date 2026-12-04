"""Compare embedding models, and their hybrid with keyword search, on the golden question set.

Usage: python -m scripts.compare_embeddings [--variant NAME ...] [--data-dir DIR] [--golden FILE] [-v]

Run it from the repository root. For each variant (an Ollama embedding model with the task prefixes it
expects), it embeds every chunk in the index and every answerable golden question, ranks the chunks by
cosine similarity, and scores the first 20 as scripts/score_retrieval.py does. It also scores each
model fused with keyword search by reciprocal rank fusion, and counts the questions keyword search
misses that each one finds. It needs a built index and Ollama with the models pulled, and never
changes the index. Chunk vectors are kept in eval-runs/embeddings/ in the data directory, so a rerun
doesn't embed the corpus again. docs/evaluation.md describes how to read the output.
"""

import argparse
import array
import hashlib
import json
import logging
import math
import os
import re
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import requests

from rfc_qa import paths
from rfc_qa.chunk import Chunk
from rfc_qa.cli import add_verbose_argument, configure_logging, report_error
from rfc_qa.errors import RfcQaError
from rfc_qa.query import load_query_config
from rfc_qa.retrieval.keyword_index import SearchResult, read_chunks, read_metadata, search
from scripts.score_answers import RUNS_FOLDER
from scripts.score_retrieval import (
    DEFAULT_GOLDEN,
    HIT_KS,
    OUT_OF_CORPUS,
    SEARCH_DEPTH,
    GoldenSetError,
    Question,
    Score,
    Summary,
    check_labels,
    format_report,
    load_golden_set,
    recorded_path,
    score_question,
    summarize,
)

# Under the package's logger, so that -v shows these records as it does the commands'.
logger = logging.getLogger("rfc_qa.compare_embeddings")

# The folder, in the data directory, that keeps each variant's chunk vectors.
CACHE_FOLDER = os.path.join(RUNS_FOLDER, "embeddings")
# Inputs sent in one /api/embed call.
BATCH_SIZE = 32
# Reciprocal rank fusion: a result at rank r adds 1 / (FUSION_K + r) to its score.
FUSION_K = 60
# The most context asked of Ollama. Every chunk is far shorter, and a larger context only costs memory.
MAX_CONTEXT = 8192
# The rank within which keyword misses found are also counted.
NEAR_TOP = 5
# How many chunks are embedded one at a time to find the longest in tokens. The longest by estimate
# isn't always the longest, but it's been among the first few.
PROBED_CHUNKS = 32

_QWEN3_INSTRUCTION = "Instruct: Given a question, retrieve RFC passages that answer it\nQuery: "


@dataclass(frozen=True)
class Variant:
    """A model and the text it's given: a prefix for chunks, one for questions, and the heading line.

    ``in_table`` is false for a model named on the command line that isn't in :data:`VARIANTS`, which
    runs with no prefixes.
    """

    name: str
    model: str
    chunk_prefix: str = ""
    question_prefix: str = ""
    heading: bool = True
    in_table: bool = True


# The prefixes each model card asks for. design.md in the compare-embedding-models change explains them.
VARIANTS = (
    Variant("nomic-embed-text", "nomic-embed-text", "search_document: ", "search_query: "),
    Variant("nomic-embed-text/no-prefix", "nomic-embed-text"),
    Variant("nomic-embed-text/no-heading", "nomic-embed-text", "search_document: ", "search_query: ", False),
    Variant("embeddinggemma", "embeddinggemma", "title: none | text: ", "task: search result | query: "),
    Variant("qwen3-embedding:0.6b", "qwen3-embedding:0.6b", "", _QWEN3_INSTRUCTION),
    Variant("bge-m3", "bge-m3"),
)


def find_variant(name: str) -> Variant:
    """Return the variant named ``name``, or the model ``name`` with no prefixes if no variant has it."""
    for variant in VARIANTS:
        if variant.name == name:
            return variant
    return Variant(name, name, in_table=False)


def heading_line(chunk: Chunk) -> str:
    return f"RFC {chunk.rfc_number} section {chunk.section_number}: {chunk.section_title}"


def chunk_text(variant: Variant, chunk: Chunk) -> str:
    """The text embedded for ``chunk``: its prefix, its heading line if the variant has one, then its text."""
    body = f"{heading_line(chunk)}\n{chunk.text}" if variant.heading else chunk.text
    return variant.chunk_prefix + body


def question_text(variant: Variant, question: Question) -> str:
    return variant.question_prefix + question.question


# --- Ranking ---


Vector = Sequence[float]


def normalize(vector: Vector) -> list[float]:
    """Scale ``vector`` to unit length, so that a dot product is the cosine similarity."""
    length = math.sqrt(math.sumprod(vector, vector))
    return [value / length for value in vector] if length else list(vector)


def rank_chunks(
    question: Vector, chunks: Sequence[Chunk], vectors: Sequence[Vector], depth: int = SEARCH_DEPTH
) -> list[SearchResult]:
    """Return the ``depth`` chunks most similar to ``question``, best first, ties broken by chunk ID.

    All vectors must already be unit length.
    """
    similarities = [
        (math.sumprod(question, vector), chunk) for chunk, vector in zip(chunks, vectors, strict=True)
    ]
    similarities.sort(key=lambda pair: (-pair[0], pair[1].chunk_id))
    return [SearchResult(chunk, similarity) for similarity, chunk in similarities[:depth]]


def fuse(
    first: Sequence[SearchResult], second: Sequence[SearchResult], depth: int = SEARCH_DEPTH
) -> list[SearchResult]:
    """Fuse the first ``depth`` results of two rankings by reciprocal rank fusion with k = 60.

    A chunk at rank r in a list adds 1 / (60 + r) to its score. Ties are broken by chunk ID.
    """
    scores: dict[str, float] = {}
    chunks: dict[str, Chunk] = {}
    for results in (first, second):
        for rank, result in enumerate(results[:depth], start=1):
            chunk_id = result.chunk.chunk_id
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (FUSION_K + rank)
            chunks[chunk_id] = result.chunk
    ordered = sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunk_id))
    return [SearchResult(chunks[chunk_id], scores[chunk_id]) for chunk_id in ordered[:depth]]


@dataclass(frozen=True)
class Recovered:
    """Of the questions keyword search misses in its first 20, how many a ranking finds there and in its
    first 5."""

    misses: int
    found: int
    near_top: int


def recovered(keyword: Sequence[Score], scores: Sequence[Score]) -> Recovered:
    missed = {score.question.id for score in keyword if score.rank is None}
    found = [score for score in scores if score.question.id in missed and score.rank is not None]
    return Recovered(len(missed), len(found), sum(score.hit(NEAR_TOP) for score in found))


# --- Ollama ---


class ComparisonError(Exception):
    """A problem that stops the comparison, ready to show."""


class OllamaError(Exception):
    """Ollama answered a request with an error, or with something that isn't a valid response."""


def _get_json(url: str, timeout: float) -> object:
    """A GET to Ollama: the comparison's own network call, which tests replace."""
    response = requests.get(url, timeout=timeout)
    response.raise_for_status()
    return response.json()


def _post_json(url: str, body: dict[str, object], timeout: float) -> object:
    """A POST to Ollama: the comparison's own network call, which tests replace.

    Raises :class:`OllamaError` with Ollama's message for an error status, and
    :class:`requests.RequestException` when Ollama can't be reached.
    """
    response = requests.post(url, json=body, timeout=timeout)
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if response.status_code >= 400:
        message = payload.get("error") if isinstance(payload, dict) else None
        raise OllamaError(message if isinstance(message, str) else f"HTTP status {response.status_code}")
    if payload is None:
        raise OllamaError("the response isn't JSON")
    return payload


@dataclass(frozen=True)
class Ollama:
    base_url: str
    timeout: float

    def url(self, endpoint: str) -> str:
        return self.base_url.rstrip("/") + endpoint

    def unreachable(self) -> ComparisonError:
        return ComparisonError(
            f"Can't reach Ollama at {self.base_url}. Start Ollama, for example with `ollama serve`."
        )


@dataclass(frozen=True)
class ModelInfo:
    """What Ollama reports about an installed model. ``context`` is the context the comparison asks for."""

    name: str
    digest: str
    size: int | None
    context: int


def _installed_entry(listing: object, model: str) -> dict[str, object] | None:
    names = {model} if ":" in model else {model, f"{model}:latest"}
    models = listing.get("models") if isinstance(listing, dict) else None
    for entry in models if isinstance(models, list) else []:
        if isinstance(entry, dict) and names & {entry.get("name"), entry.get("model")}:
            return entry
    return None


def _context_length(details: object) -> int | None:
    info = details.get("model_info") if isinstance(details, dict) else None
    for key, value in info.items() if isinstance(info, dict) else []:
        if key.endswith(".context_length") and isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def model_info(ollama: Ollama, model: str) -> ModelInfo:
    """Return the model's digest, size and context, raising :class:`ComparisonError` if it isn't installed."""
    try:
        entry = _installed_entry(_get_json(ollama.url("/api/tags"), ollama.timeout), model)
        if entry is None:
            raise ComparisonError(f"Model {model!r} isn't installed in Ollama. Run `ollama pull {model}`.")
        details = _post_json(ollama.url("/api/show"), {"model": model}, ollama.timeout)
    except (requests.RequestException, ValueError, OllamaError) as exc:
        raise ollama.unreachable() from exc
    context = _context_length(details)
    if context is None:
        raise ComparisonError(f"Ollama doesn't report a context length for {model!r}.")
    digest = entry.get("digest")
    size = entry.get("size")
    return ModelInfo(
        model,
        digest if isinstance(digest, str) else "unknown",
        size if isinstance(size, int) else None,
        min(context, MAX_CONTEXT),
    )


def _is_vector(value: object) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(x, (int, float)) for x in value)


def embed_call(ollama: Ollama, model: ModelInfo, texts: Sequence[str]) -> tuple[list[list[float]], int]:
    """Embed ``texts`` in one call and return the vectors and the tokens counted.

    Raises :class:`OllamaError` when Ollama rejects them, or when the tokens counted suggest one was
    truncated: a single text at the context, or a batch over the context for each text.
    """
    body: dict[str, object] = {
        "model": model.name,
        "input": list(texts),
        "truncate": False,
        "options": {"num_ctx": model.context},
    }
    try:
        payload = _post_json(ollama.url("/api/embed"), body, ollama.timeout)
    except requests.Timeout as exc:
        raise OllamaError(f"no response within {ollama.timeout} seconds") from exc
    embeddings = payload.get("embeddings") if isinstance(payload, dict) else None
    tokens = payload.get("prompt_eval_count") if isinstance(payload, dict) else None
    if (
        not isinstance(embeddings, list)
        or len(embeddings) != len(texts)
        or not all(map(_is_vector, embeddings))
    ):
        raise OllamaError("the response doesn't hold one embedding for each input")
    if not isinstance(tokens, int):
        raise OllamaError("the response doesn't count the input's tokens")
    if tokens >= model.context * len(texts):
        raise OllamaError(
            f"it counted {tokens} tokens, at least the context of {model.context}, "
            "so it may have been truncated"
        )
    return [[float(x) for x in vector] for vector in embeddings], tokens


def embed_all(
    ollama: Ollama, model: ModelInfo, labeled: Sequence[tuple[str, str]], what: str
) -> list[list[float]]:
    """Embed each ``(label, text)`` in batches, and return unit-length vectors.

    A batch that fails is retried one text at a time, so that the error names the text. Raises
    :class:`ComparisonError` for a text the model can't embed whole, or when Ollama can't be reached.
    """
    vectors: list[list[float]] = []
    for start in range(0, len(labeled), BATCH_SIZE):
        batch = labeled[start : start + BATCH_SIZE]
        try:
            try:
                vectors += embed_call(ollama, model, [text for _, text in batch])[0]
            except OllamaError as exc:
                logger.info("A batch of %d failed (%s). Retrying one at a time.", len(batch), exc)
                for label, text in batch:
                    try:
                        vectors += embed_call(ollama, model, [text])[0]
                    except OllamaError as single:
                        raise ComparisonError(
                            f"{model.name} can't embed {label} whole: {single}."
                        ) from single
        except requests.RequestException as exc:
            raise ollama.unreachable() from exc
        logger.info("Embedded %d of %d %s with %s", len(vectors), len(labeled), what, model.name)
    dimensions = {len(vector) for vector in vectors}
    if len(dimensions) > 1:
        raise ComparisonError(f"{model.name} returned vectors of different lengths: {sorted(dimensions)}.")
    return [_as_float32(normalize(vector)) for vector in vectors]


def _as_float32(vector: Vector) -> list[float]:
    """Round ``vector`` to 32-bit floats, as the cache keeps it, so a cached run ranks as a fresh one."""
    return array.array("f", vector).tolist()


def estimated_tokens(text: str) -> int:
    """A rough token count: words and punctuation marks. Dense text, such as ABNF, has many of both."""
    return len(re.findall(r"\w+|[^\w\s]", text))


def longest_chunk_tokens(
    ollama: Ollama, model: ModelInfo, variant: Variant, chunks: Sequence[Chunk]
) -> tuple[str, int]:
    """Embed the chunks likeliest to be longest, each alone, and return the longest one's ID and tokens.

    This tests the chunks at the limit on purpose, because Ollama counts the tokens of a call, not of
    each text in it. The candidates are the :data:`PROBED_CHUNKS` with the most estimated tokens.
    """
    candidates = sorted(
        chunks, key=lambda chunk: (-estimated_tokens(chunk_text(variant, chunk)), chunk.chunk_id)
    )
    longest = ("", 0)
    for chunk in candidates[:PROBED_CHUNKS]:
        try:
            tokens = embed_call(ollama, model, [chunk_text(variant, chunk)])[1]
        except OllamaError as exc:
            raise ComparisonError(f"{model.name} can't embed chunk {chunk.chunk_id} whole: {exc}.") from exc
        except requests.RequestException as exc:
            raise ollama.unreachable() from exc
        if tokens > longest[1]:
            longest = (chunk.chunk_id, tokens)
    return longest


# --- The vector cache ---


def file_sha256(path: str) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def cache_path(data_dir: str, variant: Variant) -> str:
    return os.path.join(data_dir, CACHE_FOLDER, re.sub(r"[^\w.-]", "_", variant.name) + ".vectors")


@dataclass(frozen=True)
class ChunkVectors:
    """A variant's chunk vectors, and what was measured when they were embedded."""

    vectors: list[list[float]]
    longest_chunk: str
    longest_tokens: int
    seconds: float
    cached: bool = False


def _cache_key(variant: Variant, model: ModelInfo, index_sha256: str) -> dict[str, object]:
    """What the vectors depend on. Any change means the chunks are embedded again."""
    return {
        "model": variant.model,
        "digest": model.digest,
        "chunk_prefix": variant.chunk_prefix,
        "heading": variant.heading,
        "index_sha256": index_sha256,
    }


def read_cache(path: str, key: dict[str, object], count: int) -> ChunkVectors | None:
    """Return the vectors kept at ``path`` if they were embedded with ``key``, or ``None``."""
    try:
        with open(path, "rb") as file:
            header = json.loads(file.readline())
            data = array.array("f")
            data.frombytes(file.read())
    except (OSError, ValueError) as exc:
        logger.debug("No usable vectors at %r: %s", path, exc)
        return None
    if not isinstance(header, dict) or header.get("key") != key or header.get("count") != count:
        logger.info("The vectors at %r were embedded from something else. Embedding again.", path)
        return None
    dimensions = header.get("dimensions")
    longest, tokens, seconds = (
        header.get("longest_chunk"),
        header.get("longest_tokens"),
        header.get("seconds"),
    )
    if (
        not isinstance(dimensions, int)
        or dimensions <= 0
        or len(data) != count * dimensions
        or not isinstance(longest, str)
        or not isinstance(tokens, int)
        or not isinstance(seconds, (int, float))
    ):
        logger.info("The vectors at %r are incomplete. Embedding again.", path)
        return None
    values = data.tolist()
    vectors = [values[i : i + dimensions] for i in range(0, len(values), dimensions)]
    return ChunkVectors(vectors, longest, tokens, float(seconds), cached=True)


def write_cache(path: str, key: dict[str, object], vectors: ChunkVectors) -> None:
    """Keep ``vectors`` at ``path``, replacing the file atomically. A failure is logged, not raised."""
    dimensions = len(vectors.vectors[0]) if vectors.vectors else 0
    header = {
        "key": key,
        "count": len(vectors.vectors),
        "dimensions": dimensions,
        "longest_chunk": vectors.longest_chunk,
        "longest_tokens": vectors.longest_tokens,
        "seconds": vectors.seconds,
    }
    data = array.array("f", (value for vector in vectors.vectors for value in vector))
    tmp_path = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".vectors.", suffix=".tmp")
        with os.fdopen(fd, "wb") as file:
            file.write(json.dumps(header).encode() + b"\n")
            file.write(data.tobytes())
        os.replace(tmp_path, path)
    except OSError as exc:
        if tmp_path is not None and os.path.exists(tmp_path):
            os.remove(tmp_path)
        logger.warning("Couldn't keep the vectors at %r: %s", path, exc)


def chunk_vectors(
    ollama: Ollama,
    model: ModelInfo,
    variant: Variant,
    chunks: Sequence[Chunk],
    index_sha256: str,
    data_dir: str,
    clock: Callable[[], float] = time.perf_counter,
) -> ChunkVectors:
    """Return the variant's chunk vectors, from the cache when nothing they depend on has changed."""
    path = cache_path(data_dir, variant)
    key = _cache_key(variant, model, index_sha256)
    kept = read_cache(path, key, len(chunks))
    if kept is not None:
        logger.info("Reusing the vectors for %s", variant.name)
        return kept
    longest, tokens = longest_chunk_tokens(ollama, model, variant, chunks)
    start = clock()
    labeled = [(f"chunk {chunk.chunk_id}", chunk_text(variant, chunk)) for chunk in chunks]
    vectors = embed_all(ollama, model, labeled, "chunks")
    result = ChunkVectors(vectors, longest, tokens, clock() - start)
    write_cache(path, key, result)
    return result


# --- The report ---


@dataclass(frozen=True)
class Ranking:
    """One ranking's scores: keyword search, a variant, or a variant's hybrid."""

    name: str
    scores: list[Score]
    summary: Summary


def _ratio(count: int, total: int) -> str:
    return f"{count}/{total} ({count / total:.2f})" if total else f"{count}/0"


def _size(size: int | None) -> str:
    return "unknown size" if size is None else f"{size / 1_000_000:,.0f} MB"


def format_header(
    variants: Sequence[Variant],
    models: dict[str, ModelInfo],
    index_path: str,
    chunk_count: int,
    metadata: dict[str, str],
    golden: str,
    golden_sha256: str,
    questions: int,
) -> str:
    settings = ", ".join(f"{key} = {value}" for key, value in sorted(metadata.items()))
    lines = [
        f"Embedding comparison on {questions} questions (search depth {SEARCH_DEPTH}, "
        f"fusion k = {FUSION_K} over each list's first {SEARCH_DEPTH})",
        "",
        f"Index   {recorded_path(index_path)}: {chunk_count} chunks; {settings}",
        f"Golden  {recorded_path(golden)}: SHA-256 {golden_sha256}",
        "",
        "Variants",
    ]
    for variant in variants:
        model = models[variant.model]
        prefixes = (
            f"chunk prefix {json.dumps(variant.chunk_prefix)}, question prefix "
            f"{json.dumps(variant.question_prefix)}"
        )
        if not variant.in_table:
            prefixes = "no prefixes (not in the variant table)"
        lines += [
            f"  {variant.name}: {model.name}, digest {model.digest}, {_size(model.size)}, "
            f"context {model.context}",
            f"    {prefixes}; heading line {'yes' if variant.heading else 'no'}",
        ]
    return "\n".join(lines)


def format_section(ranking: Ranking, note: str | None = None) -> str:
    title = f"== {ranking.name} =="
    report = format_report(ranking.scores, ranking.summary, "", title=title)
    if note is None:
        return report
    first, _, rest = report.partition("\n")
    return f"{first}\n{note}\n{rest}"


def format_comparison(rankings: Sequence[Ranking], keyword: Ranking) -> str:
    """The side-by-side totals, with the keyword misses each ranking finds."""
    width = max(len(ranking.name) for ranking in rankings)
    columns = [f"{f'hit@{k}':<14}" for k in HIT_KS]
    lines = [
        "== Comparison ==",
        "",
        f"{'ranking':<{width}}  {''.join(columns)}MRR   trap rate     keyword misses found (top 20, top 5)",
    ]
    for ranking in rankings:
        summary = ranking.summary
        hits = "".join(f"{_ratio(summary.hits[k], summary.scored):<14}" for k in HIT_KS)
        traps = _ratio(summary.traps_caught, summary.traps) if summary.traps else "-"
        if ranking is keyword:
            found = "-"
        else:
            counts = recovered(keyword.scores, ranking.scores)
            found = f"{counts.found}/{counts.misses}, {counts.near_top}/{counts.misses}"
        mrr = f"{summary.mean_reciprocal_rank:.2f}"
        lines.append(f"{ranking.name:<{width}}  {hits}{mrr}  {traps:<12}  {found}".rstrip())
    return "\n".join(lines)


# --- The command ---


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    names = ", ".join(variant.name for variant in VARIANTS)
    parser = argparse.ArgumentParser(
        prog="python -m scripts.compare_embeddings",
        description="Compare embedding models, and their hybrid with keyword search, on the golden set. "
        "Needs Ollama.",
    )
    parser.add_argument(
        "--variant",
        action="append",
        help=f"A variant to run; repeat for more. Defaults to every variant: {names}. Another name runs "
        "that Ollama model with no prefixes.",
    )
    parser.add_argument(
        "--data-dir",
        help=f"Directory holding {paths.INDEX_FILE}. Defaults to ${paths.DATA_DIR_ENV}, then the user data "
        "directory.",
    )
    parser.add_argument(
        "--golden", default=DEFAULT_GOLDEN, help="The golden set. Defaults to eval/golden.toml."
    )
    add_verbose_argument(parser)
    return parser.parse_args(argv)


def _score_all(
    name: str, questions: Sequence[Question], results: Sequence[Sequence[SearchResult]], skipped: int
) -> Ranking:
    scores = [score_question(question, ranked) for question, ranked in zip(questions, results, strict=True)]
    return Ranking(name, scores, summarize(scores, skipped))


def main(argv: Sequence[str] | None = None) -> int:
    """Compare the variants: 0 once every one is scored, 1 when the comparison can't finish."""
    args = _parse_args(argv)
    configure_logging(args.verbose)
    variants = [find_variant(name) for name in dict.fromkeys(args.variant or [v.name for v in VARIANTS])]

    try:
        data_dir = paths.resolve_data_dir(args.data_dir)
        index_path = data_dir.file(paths.INDEX_FILE)
        all_questions = load_golden_set(args.golden)
        problems = check_labels(all_questions, index_path)
        if problems:
            for message in problems:
                report_error(message)
            return report_error("Nothing was scored. Fix the labels, or rebuild the index with rfc-ingest.")
        config = load_query_config(paths.resolve_config_dir().file(paths.QUERY_CONFIG_FILE))
        ollama = Ollama(config.model.base_url, config.model.timeout_seconds)
        index_sha256 = file_sha256(index_path)
        chunks = read_chunks(index_path)
        metadata = read_metadata(index_path)
        models = {variant.model: model_info(ollama, variant.model) for variant in variants}
        questions = [question for question in all_questions if question.kind != OUT_OF_CORPUS]
        skipped = len(all_questions) - len(questions)
        keyword_results = [search(index_path, question.question, SEARCH_DEPTH) for question in questions]
        keyword = _score_all("keyword", questions, keyword_results, skipped)
    except (GoldenSetError, RfcQaError, ComparisonError, OSError) as exc:
        return report_error(exc)

    print(
        format_header(
            variants,
            models,
            index_path,
            len(chunks),
            metadata,
            args.golden,
            file_sha256(args.golden),
            len(questions),
        )
    )
    print()
    print(format_section(keyword), flush=True)

    rankings: list[Ranking] = []
    hybrids: list[Ranking] = []
    for variant in variants:
        model = models[variant.model]
        try:
            vectors = chunk_vectors(ollama, model, variant, chunks, index_sha256, data_dir.path)
            labeled = [(f"question {q.id!r}", question_text(variant, q)) for q in questions]
            question_vectors = embed_all(ollama, model, labeled, "questions")
        except ComparisonError as exc:
            report_error(exc)
            return report_error(f"Nothing was scored for {variant.name}.")
        ranked = [rank_chunks(vector, chunks, vectors.vectors) for vector in question_vectors]
        ranking = _score_all(variant.name, questions, ranked, skipped)
        fused = [fuse(results, other) for results, other in zip(ranked, keyword_results, strict=True)]
        hybrid = _score_all(f"{variant.name} + keyword", questions, fused, skipped)
        rankings.append(ranking)
        hybrids.append(hybrid)
        timing = f"embedded in {vectors.seconds:.0f} s" + (
            ", reused from the cache" if vectors.cached else ""
        )
        note = (
            f"{len(chunks)} chunks {timing}. Longest chunk {vectors.longest_chunk}: "
            f"{vectors.longest_tokens} tokens of {model.context}."
        )
        print()
        print(format_section(ranking, note))
        print()
        print(format_section(hybrid), flush=True)

    print()
    print(format_comparison([keyword, *rankings, *hybrids], keyword))
    return 0


if __name__ == "__main__":
    sys.exit(main())
