"""Compare embedding models, and their hybrid with keyword search, on the golden question set.

Usage: python -m scripts.compare_embeddings [--variant NAME ...] [--data-dir DIR] [--golden FILE]
       [--status-aware | --no-status-aware] [-v]

Run it from the repository root. For each variant (an Ollama embedding model with the task prefixes it
expects and a way of embedding the chunk's heading), it embeds every chunk in the index and every
answerable golden question, ranks the chunks by cosine similarity, and scores the first 20 as
scripts/score_retrieval.py does, with status-aware ranking on by default. It also scores each model
fused with keyword search, and each fusion of two models, by reciprocal rank fusion, and counts the
questions keyword search misses that each one finds. It times each question's embedding, and ends by
testing the candidates against the current model in a fixed order. It needs a built index and Ollama
with the models pulled, and never changes the index. Chunk vectors are kept in eval-runs/embeddings/ in
the data directory, so a rerun doesn't embed the corpus again. docs/evaluation.md describes how to read
the output.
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
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass

import requests

from rfc_qa import paths
from rfc_qa.chunk import Chunk
from rfc_qa.cli import add_verbose_argument, configure_logging, report_error
from rfc_qa.errors import RfcQaError
from rfc_qa.query import load_query_config
from rfc_qa.retrieval.keyword_index import SearchResult, obsolete_rfcs, read_chunks, read_metadata, search
from rfc_qa.retrieval.retriever import STATUS_AWARE, STATUS_SUFFIX, demote_obsolete, named_rfcs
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

# The significance level of each test in the fixed sequence.
ALPHA = 0.05

_QWEN3_INSTRUCTION = "Instruct: Given a question, retrieve RFC passages that answer it\nQuery: "
_GEMMA_DOCUMENT = "title: none | text: "
_GEMMA_QUERY = "task: search result | query: "

# How a variant embeds a chunk's heading: as a line before its text, not at all, or in the title field
# of the model's document prompt, as `title: <heading> | text: <text>`.
HEADING_LINE = "line"
HEADING_NONE = "none"
HEADING_TITLE = "title"
HEADINGS = (HEADING_LINE, HEADING_NONE, HEADING_TITLE)

# A variant's role: the current choice, a candidate tested against it in table order, or a ranking
# reported for information only.
CURRENT = "current"
TESTED = "tested"
INFORMATION = "information"


@dataclass(frozen=True)
class Variant:
    """A model and the text it's given: a prefix for chunks, one for questions, and the chunk's heading.

    ``heading`` is one of :data:`HEADINGS`. With :data:`HEADING_TITLE` the title field takes the place
    of ``chunk_prefix``, which should then be empty. ``rfc_title`` adds the RFC's title to the heading.
    ``in_table`` is false for a model named on the command line that isn't in :data:`VARIANTS`, which
    runs with no prefixes, for information.
    """

    name: str
    model: str
    chunk_prefix: str = ""
    question_prefix: str = ""
    heading: str = HEADING_LINE
    rfc_title: bool = False
    role: str = INFORMATION
    in_table: bool = True


@dataclass(frozen=True)
class Fusion:
    """Two variants' rankings fused by reciprocal rank fusion with k = :data:`FUSION_K` and equal
    weights, before status-aware ranking. ``first`` and ``second`` name variants in :data:`VARIANTS`."""

    name: str
    first: str
    second: str
    role: str = INFORMATION


Entry = Variant | Fusion

# The prefixes each model card asks for. design.md in the compare-embedding-models change explains the
# first models, and design.md in the compare-more-embeddings change the rest. The current variant is
# the one the index is built with (design.md in the switch-embedding-model change). Every other entry
# is for information: none can be tested again on the golden questions that chose the current one, so
# a candidate to test needs new questions.
VARIANTS: tuple[Entry, ...] = (
    Variant("embeddinggemma/title", "embeddinggemma", "", _GEMMA_QUERY, heading=HEADING_TITLE, role=CURRENT),
    Variant("nomic-embed-text", "nomic-embed-text", "search_document: ", "search_query: "),
    Variant("embeddinggemma-2:270m", "embeddinggemma-2:270m", _GEMMA_DOCUMENT, _GEMMA_QUERY),
    Fusion("nomic-embed-text + embeddinggemma", "nomic-embed-text", "embeddinggemma"),
    Variant("embeddinggemma", "embeddinggemma", _GEMMA_DOCUMENT, _GEMMA_QUERY),
    Variant("snowflake-arctic-embed2", "snowflake-arctic-embed2", "", "query: "),
    Variant("qwen3-embedding:4b", "qwen3-embedding:4b", "", _QWEN3_INSTRUCTION),
    Variant(
        "nomic-embed-text/rfc-title",
        "nomic-embed-text",
        "search_document: ",
        "search_query: ",
        rfc_title=True,
    ),
    Variant("qwen3-embedding:8b", "qwen3-embedding:8b", "", _QWEN3_INSTRUCTION),
    Variant("nomic-embed-text/no-prefix", "nomic-embed-text"),
    Variant(
        "nomic-embed-text/no-heading",
        "nomic-embed-text",
        "search_document: ",
        "search_query: ",
        heading=HEADING_NONE,
    ),
    Variant("qwen3-embedding:0.6b", "qwen3-embedding:0.6b", "", _QWEN3_INSTRUCTION),
    Variant("bge-m3", "bge-m3"),
)


def find_variant(name: str) -> Entry:
    """Return the entry named ``name``, or the model ``name`` with no prefixes if no entry has it."""
    for entry in VARIANTS:
        if entry.name == name:
            return entry
    return Variant(name, name, in_table=False)


def selected_entries(names: Sequence[str] | None) -> list[Entry]:
    """The entries to run, in table order, with each fusion's two variants added, then any model not in
    the table, in the order named. ``None`` means every entry in the table."""
    if names is None:
        return list(VARIANTS)
    wanted = {find_variant(name).name: find_variant(name) for name in names}
    for entry in list(wanted.values()):
        if isinstance(entry, Fusion):
            for part in (entry.first, entry.second):
                wanted.setdefault(part, find_variant(part))
    in_table = [entry for entry in VARIANTS if entry.name in wanted]
    return in_table + [
        entry for entry in wanted.values() if isinstance(entry, Variant) and not entry.in_table
    ]


def heading_line(chunk: Chunk, rfc_title: bool = False) -> str:
    rfc = f"RFC {chunk.rfc_number} ({chunk.rfc_title})" if rfc_title else f"RFC {chunk.rfc_number}"
    return f"{rfc} section {chunk.section_number}: {chunk.section_title}"


def chunk_text(variant: Variant, chunk: Chunk) -> str:
    """The text embedded for ``chunk``: its prefix and heading as the variant says, then its text."""
    heading = heading_line(chunk, variant.rfc_title)
    if variant.heading == HEADING_TITLE:
        return f"title: {heading} | text: {chunk.text}"
    body = f"{heading}\n{chunk.text}" if variant.heading == HEADING_LINE else chunk.text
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


def demote(
    results: Sequence[SearchResult], question: Question, obsolete: Collection[int] | None
) -> list[SearchResult]:
    """Status-aware ranking, as passage retrieval applies it: with ``obsolete``, the RFCs the index
    records as obsolete, their passages move below the rest of the first 20, unless the question names
    them. With ``None``, status-aware ranking is off and ``results`` are returned as they are."""
    if obsolete is None:
        return list(results)
    return demote_obsolete(results, obsolete, named_rfcs(question.question))


# --- The test ---

PASS = "passes"
FAIL = "fails"
NOT_TESTED = "not tested"


def sign_test_p(gained: int, lost: int) -> float:
    """The one-sided exact sign test: the chance of at least ``gained`` heads in gained + lost tosses of
    a fair coin. With no disagreements it is 1."""
    n = gained + lost
    return sum(math.comb(n, k) for k in range(gained, n + 1)) / (1 << n)


@dataclass(frozen=True)
class GainsAndLosses:
    """The questions a candidate finds in the first :data:`NEAR_TOP` and the current variant doesn't
    (gained), and the reverse (lost), in golden-set order."""

    gained: list[str]
    lost: list[str]

    @property
    def p_value(self) -> float:
        return sign_test_p(len(self.gained), len(self.lost))


def gains_and_losses(current: Sequence[Score], candidate: Sequence[Score]) -> GainsAndLosses:
    """Compare two rankings' scores on the same questions, in the first :data:`NEAR_TOP`."""
    if [s.question.id for s in current] != [s.question.id for s in candidate]:
        raise ValueError("the two rankings weren't scored on the same questions")
    gained, lost = [], []
    for ours, theirs in zip(current, candidate, strict=True):
        if theirs.hit(NEAR_TOP) and not ours.hit(NEAR_TOP):
            gained.append(ours.question.id)
        elif ours.hit(NEAR_TOP) and not theirs.hit(NEAR_TOP):
            lost.append(ours.question.id)
    return GainsAndLosses(gained, lost)


def in_sequence(entries: Sequence[Entry]) -> list[str]:
    """The names of the selected entries that enter the sequence: the tested candidates in table order,
    up to the first one that wasn't selected. A tested candidate after a gap is for information only, so
    a run of some entries can't start the sequence over at a later candidate."""
    selected = {entry.name for entry in entries}
    names: list[str] = []
    for entry in VARIANTS:
        if entry.role != TESTED:
            continue
        if entry.name not in selected:
            break
        names.append(entry.name)
    return names


OUT_OF_SEQUENCE = "an earlier tested candidate wasn't run"


def fixed_sequence(p_values: Sequence[float], alpha: float = ALPHA) -> list[str]:
    """Test each p-value in order at ``alpha``, stopping at the first failure.

    Each is :data:`PASS` or :data:`FAIL` until the first failure, and :data:`NOT_TESTED` after it. A
    test spends the full ``alpha`` only because every test before it passed, so the chance that any
    passes by luck is at most ``alpha``.
    """
    outcomes: list[str] = []
    for p_value in p_values:
        if outcomes and outcomes[-1] != PASS:
            outcomes.append(NOT_TESTED)
        else:
            outcomes.append(PASS if p_value <= alpha else FAIL)
    return outcomes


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


def embed_questions(
    ollama: Ollama,
    model: ModelInfo,
    labeled: Sequence[tuple[str, str]],
    clock: Callable[[], float] = time.perf_counter,
) -> tuple[list[list[float]], float]:
    """Embed each ``(label, text)`` alone, as a query does, and return unit-length vectors and the mean
    time of one call in milliseconds.

    The first text is embedded once before timing starts, so that loading the model isn't counted.
    Raises :class:`ComparisonError` as :func:`embed_all` does.
    """
    vectors: list[list[float]] = []
    elapsed = 0.0
    label = labeled[0][0] if labeled else ""
    try:
        if labeled:
            embed_call(ollama, model, [labeled[0][1]])
        for item_label, text in labeled:
            label = item_label
            start = clock()
            vectors += embed_call(ollama, model, [text])[0]
            elapsed += clock() - start
    except OllamaError as exc:
        raise ComparisonError(f"{model.name} can't embed {label} whole: {exc}.") from exc
    except requests.RequestException as exc:
        raise ollama.unreachable() from exc
    logger.info("Embedded %d questions one at a time with %s", len(vectors), model.name)
    dimensions = {len(vector) for vector in vectors}
    if len(dimensions) > 1:
        raise ComparisonError(f"{model.name} returned vectors of different lengths: {sorted(dimensions)}.")
    mean_ms = 1000 * elapsed / len(labeled) if labeled else 0.0
    return [_as_float32(normalize(vector)) for vector in vectors], mean_ms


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
        "rfc_title": variant.rfc_title,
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
    """One ranking's scores: keyword search, a variant, a fusion, or a hybrid with keyword search.

    ``ms_per_question`` is the mean time to embed one question: a model's own, or the sum of a
    fusion's two models'. Keyword search and hybrids have none.
    """

    name: str
    scores: list[Score]
    summary: Summary
    ms_per_question: float | None = None


def _ratio(count: int, total: int) -> str:
    return f"{count}/{total} ({count / total:.2f})" if total else f"{count}/0"


def _size(size: int | None) -> str:
    return "unknown size" if size is None else f"{size / 1_000_000:,.0f} MB"


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def describe_heading(variant: Variant) -> str:
    """How the header names a variant's heading setting."""
    described = {
        HEADING_LINE: "heading line",
        HEADING_NONE: "no heading",
        HEADING_TITLE: "heading in the title field",
    }[variant.heading]
    if variant.rfc_title and variant.heading != HEADING_NONE:
        described += " with the RFC's title"
    return described


def describe_roles(entries: Sequence[Entry]) -> dict[str, str]:
    """Each entry's role as the header names it, with each tested candidate's place in the sequence. A
    tested candidate outside :func:`in_sequence` is for information."""
    sequence = in_sequence(entries)
    roles: dict[str, str] = {}
    for entry in entries:
        if entry.name in sequence:
            roles[entry.name] = f"tested, {_ordinal(sequence.index(entry.name) + 1)}"
        elif entry.role == TESTED:
            roles[entry.name] = f"{INFORMATION}, {OUT_OF_SEQUENCE}"
        else:
            roles[entry.name] = entry.role
    return roles


def ranking_name(name: str, status_aware: bool) -> str:
    """A ranking's name in the reports, with :data:`STATUS_SUFFIX` when status-aware ranking is on."""
    return name + STATUS_SUFFIX if status_aware else name


def format_header(
    entries: Sequence[Entry],
    models: dict[str, ModelInfo],
    index_path: str,
    chunk_count: int,
    metadata: dict[str, str],
    golden: str,
    golden_sha256: str,
    questions: int,
    status_aware: bool,
) -> str:
    settings = ", ".join(f"{key} = {value}" for key, value in sorted(metadata.items()))
    lines = [
        f"Embedding comparison on {questions} questions (search depth {SEARCH_DEPTH}, "
        f"fusion k = {FUSION_K} over each list's first {SEARCH_DEPTH}, "
        f"status-aware ranking {'on' if status_aware else 'off'})",
        "",
        f"Index   {recorded_path(index_path)}: {chunk_count} chunks; {settings}",
        f"Golden  {recorded_path(golden)}: SHA-256 {golden_sha256}",
        "",
        "Variants",
    ]
    roles = describe_roles(entries)
    for entry in entries:
        if isinstance(entry, Fusion):
            lines += [
                f"  {entry.name}: fusion of {entry.first} and {entry.second}, k = {FUSION_K}, equal weights",
                f"    {roles[entry.name]}",
            ]
            continue
        model = models[entry.model]
        prefixes = (
            f"chunk prefix {json.dumps(entry.chunk_prefix)}, question prefix "
            f"{json.dumps(entry.question_prefix)}"
        )
        if not entry.in_table:
            prefixes = "no prefixes (not in the variant table)"
        lines += [
            f"  {entry.name}: {model.name}, digest {model.digest}, {_size(model.size)}, "
            f"context {model.context}",
            f"    {roles[entry.name]}; {prefixes}; {describe_heading(entry)}",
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
    """The side-by-side totals, with the time to embed a question and the keyword misses each finds."""
    width = max(len(ranking.name) for ranking in rankings)
    columns = [f"{f'hit@{k}':<14}" for k in HIT_KS]
    lines = [
        "== Comparison ==",
        "",
        f"{'ranking':<{width}}  {''.join(columns)}MRR   trap rate     ms/question  "
        "keyword misses found (top 20, top 5)",
    ]
    for ranking in rankings:
        summary = ranking.summary
        hits = "".join(f"{_ratio(summary.hits[k], summary.scored):<14}" for k in HIT_KS)
        traps = _ratio(summary.traps_caught, summary.traps) if summary.traps else "-"
        timing = "-" if ranking.ms_per_question is None else f"{ranking.ms_per_question:.1f}"
        if ranking is keyword:
            found = "-"
        else:
            counts = recovered(keyword.scores, ranking.scores)
            found = f"{counts.found}/{counts.misses}, {counts.near_top}/{counts.misses}"
        mrr = f"{summary.mean_reciprocal_rank:.2f}"
        lines.append(f"{ranking.name:<{width}}  {hits}{mrr}  {traps:<12}  {timing:<11}  {found}".rstrip())
    return "\n".join(lines)


def guardrails(current: Summary, candidate: Summary) -> list[str]:
    """The measures on which a passing candidate is worse than the current variant, with both values:
    a lower mean reciprocal rank or a higher trap rate."""
    notes = []
    if candidate.mean_reciprocal_rank < current.mean_reciprocal_rank:
        notes.append(f"MRR {candidate.mean_reciprocal_rank:.2f} against {current.mean_reciprocal_rank:.2f}")
    if candidate.traps and candidate.traps_caught * current.traps > current.traps_caught * candidate.traps:
        notes.append(
            f"trap rate {candidate.traps_caught}/{candidate.traps} against "
            f"{current.traps_caught}/{current.traps}"
        )
    return notes


def _counts(name: str, result: GainsAndLosses) -> str:
    def listed(ids: Sequence[str]) -> str:
        return f"{len(ids)} ({', '.join(ids)})" if ids else "0"

    n = len(result.gained) + len(result.lost)
    return (
        f"{name}: gained {listed(result.gained)}; lost {listed(result.lost)}; "
        f"n = {n}, p = {result.p_value:.4f}"
    )


def format_test(
    current: tuple[str, Ranking],
    tested: Sequence[tuple[str, Ranking]],
    information: Sequence[tuple[str, Ranking]],
    out_of_sequence: Sequence[tuple[str, Ranking]] = (),
) -> str:
    """The test against the current variant: each tested candidate in order, then each information
    variant, then the outcome. Each pair is an entry's name and its ranking. ``out_of_sequence`` holds
    tested candidates run without an earlier one in the sequence: they're reported for information
    first, saying why."""
    current_name, current_ranking = current
    lines = [
        f"== Against {current_ranking.name}, in the first {NEAR_TOP} ==",
        "",
        f"Tested in order, each with a one-sided exact sign test at p ≤ {ALPHA:g}. The first failure ends "
        "the sequence.",
        "",
    ]
    results = [gains_and_losses(current_ranking.scores, ranking.scores) for _, ranking in tested]
    outcomes = fixed_sequence([result.p_value for result in results])
    passed = []
    for place, ((name, ranking), result, outcome) in enumerate(
        zip(tested, results, outcomes, strict=True), start=1
    ):
        line = f"{place}. {_counts(ranking.name, result)}: "
        if outcome == PASS:
            notes = guardrails(current_ranking.summary, ranking.summary)
            line += PASS + (f", review needed: {'; '.join(notes)}" if notes else "")
            passed.append((name, bool(notes)))
        elif outcome == FAIL:
            line += FAIL
        else:
            line += "not tested, the sequence stopped (for information)"
        lines.append(line)
    if not tested:
        lines.append("No tested candidate was run.")
    if information or out_of_sequence:
        lines += ["", "For information, not tested:", ""]
        for _, ranking in out_of_sequence:
            result = gains_and_losses(current_ranking.scores, ranking.scores)
            lines.append(f"{_counts(ranking.name, result)} ({OUT_OF_SEQUENCE})")
        for _, ranking in information:
            lines.append(_counts(ranking.name, gains_and_losses(current_ranking.scores, ranking.scores)))
    lines.append("")
    if not tested:
        lines.append(f"Outcome: nothing was tested, so {current_name} stays.")
    elif not passed:
        lines.append(f"Outcome: no tested candidate passes, so {current_name} stays.")
    elif len(passed) == 1:
        name, review = passed[0]
        lines.append(
            f"Outcome: {name} passes{', review needed' if review else ''}. A follow-up change switches to "
            "it after the owner's review."
        )
    else:
        names = ", ".join(f"{name}{' (review needed)' if review else ''}" for name, review in passed)
        lines.append(
            f"Outcome: {names} pass. Prefer the cheapest per query, unless a costlier one beats it "
            f"directly at p ≤ {ALPHA:g}."
        )
    return "\n".join(lines)


# --- The command ---


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    names = ", ".join(entry.name for entry in VARIANTS)
    parser = argparse.ArgumentParser(
        prog="python -m scripts.compare_embeddings",
        description="Compare embedding models, and their hybrid with keyword search, on the golden set. "
        "Needs Ollama.",
    )
    parser.add_argument(
        "--variant",
        action="append",
        help=f"A variant to run; repeat for more. Defaults to every variant: {names}. A fusion runs its "
        "two variants too. Another name runs that Ollama model with no prefixes.",
    )
    parser.add_argument(
        "--data-dir",
        help=f"Directory holding {paths.INDEX_FILE}. Defaults to ${paths.DATA_DIR_ENV}, then the user data "
        "directory.",
    )
    parser.add_argument(
        "--golden", default=DEFAULT_GOLDEN, help="The golden set. Defaults to eval/golden.toml."
    )
    parser.add_argument(
        "--status-aware",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Move passages from obsolete RFCs below current ones in every ranking, unless the question "
        f"names them, or not. Defaults to {'on' if STATUS_AWARE else 'off'}, as queries retrieve.",
    )
    add_verbose_argument(parser)
    return parser.parse_args(argv)


def _score_all(
    name: str,
    questions: Sequence[Question],
    results: Sequence[Sequence[SearchResult]],
    skipped: int,
    obsolete: Collection[int] | None,
    ms_per_question: float | None = None,
) -> Ranking:
    """Score each question's results after status-aware ranking, when ``obsolete`` turns it on."""
    scores = [
        score_question(question, demote(ranked, question, obsolete), obsolete)
        for question, ranked in zip(questions, results, strict=True)
    ]
    return Ranking(name, scores, summarize(scores, skipped), ms_per_question)


def main(argv: Sequence[str] | None = None) -> int:
    """Compare the variants: 0 once every one is scored, 1 when the comparison can't finish."""
    args = _parse_args(argv)
    configure_logging(args.verbose)
    entries = selected_entries(args.variant)
    variants = [entry for entry in entries if isinstance(entry, Variant)]
    status_aware = STATUS_AWARE if args.status_aware is None else args.status_aware

    try:
        data_dir = paths.resolve_data_dir(args.data_dir)
        index_path = data_dir.file(paths.INDEX_FILE)
        all_questions = load_golden_set(args.golden)
        problems = check_labels(all_questions, index_path)
        if problems:
            for message in problems:
                report_error(message)
            return report_error("Nothing was scored. Fix the labels, or rebuild the index with rfc-ingest.")
        obsolete = frozenset(obsolete_rfcs(index_path)) if status_aware else None
        config = load_query_config(paths.resolve_config_dir().file(paths.QUERY_CONFIG_FILE))
        ollama = Ollama(config.model.base_url, config.model.timeout_seconds)
        index_sha256 = file_sha256(index_path)
        chunks = read_chunks(index_path)
        metadata = read_metadata(index_path)
        models = {variant.model: model_info(ollama, variant.model) for variant in variants}
        questions = [question for question in all_questions if question.kind != OUT_OF_CORPUS]
        skipped = len(all_questions) - len(questions)
        keyword_results = [search(index_path, question.question, SEARCH_DEPTH) for question in questions]
        keyword = _score_all(
            ranking_name("keyword", status_aware), questions, keyword_results, skipped, obsolete
        )
    except (GoldenSetError, RfcQaError, ComparisonError, OSError) as exc:
        return report_error(exc)

    print(
        format_header(
            entries,
            models,
            index_path,
            len(chunks),
            metadata,
            args.golden,
            file_sha256(args.golden),
            len(questions),
            status_aware,
        )
    )
    print()
    print(format_section(keyword), flush=True)

    # Each variant's ranking before status-aware ranking, for its hybrid and any fusion.
    ranked_by: dict[str, list[list[SearchResult]]] = {}
    timing_by: dict[str, float] = {}
    rankings: dict[str, Ranking] = {}
    hybrids: dict[str, Ranking] = {}
    for variant in variants:
        model = models[variant.model]
        try:
            vectors = chunk_vectors(ollama, model, variant, chunks, index_sha256, data_dir.path)
            labeled = [(f"question {q.id!r}", question_text(variant, q)) for q in questions]
            question_vectors, ms = embed_questions(ollama, model, labeled)
        except ComparisonError as exc:
            report_error(exc)
            return report_error(f"Nothing was scored for {variant.name}.")
        ranked = [rank_chunks(vector, chunks, vectors.vectors) for vector in question_vectors]
        ranked_by[variant.name], timing_by[variant.name] = ranked, ms
        name = ranking_name(variant.name, status_aware)
        ranking = _score_all(name, questions, ranked, skipped, obsolete, ms)
        fused = [fuse(results, other) for results, other in zip(ranked, keyword_results, strict=True)]
        hybrid = _score_all(
            ranking_name(f"{variant.name} + keyword", status_aware), questions, fused, skipped, obsolete
        )
        rankings[variant.name], hybrids[variant.name] = ranking, hybrid
        timing = f"embedded in {vectors.seconds:.0f} s" + (
            ", reused from the cache" if vectors.cached else ""
        )
        note = (
            f"{len(chunks)} chunks {timing}. Longest chunk {vectors.longest_chunk}: "
            f"{vectors.longest_tokens} tokens of {model.context}. {ms:.1f} ms to embed a question."
        )
        print()
        print(format_section(ranking, note))
        print()
        print(format_section(hybrid), flush=True)

    for entry in entries:
        if isinstance(entry, Fusion):
            pairs = zip(ranked_by[entry.first], ranked_by[entry.second], strict=True)
            fused = [fuse(first, second) for first, second in pairs]
            ms = timing_by[entry.first] + timing_by[entry.second]
            ranking = _score_all(
                ranking_name(entry.name, status_aware), questions, fused, skipped, obsolete, ms
            )
            rankings[entry.name] = ranking
            print()
            print(format_section(ranking, f"{ms:.1f} ms to embed a question with both models."), flush=True)

    ordered = [rankings[entry.name] for entry in entries]
    print()
    print(format_comparison([keyword, *ordered, *hybrids.values()], keyword))

    current = [entry for entry in entries if entry.role == CURRENT]
    if current:
        sequence = in_sequence(entries)
        others = [entry for entry in entries if entry.role != CURRENT]

        def entries_where(keep: Callable[[Entry], bool]) -> list[tuple[str, Ranking]]:
            return [(entry.name, rankings[entry.name]) for entry in others if keep(entry)]

        print()
        print(
            format_test(
                (current[0].name, rankings[current[0].name]),
                entries_where(lambda entry: entry.name in sequence),
                entries_where(lambda entry: entry.role != TESTED),
                entries_where(lambda entry: entry.role == TESTED and entry.name not in sequence),
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
