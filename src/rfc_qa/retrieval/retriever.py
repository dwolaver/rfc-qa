"""Find the passages for a question: the one retrieval that queries and their evaluation share.

``query()`` and the scoring scripts retrieve through :func:`retrieve`, so that the scores describe
what a query does, and a change to the ranking method changes both together. A script that compares
methods side by side may call a method directly instead.

Retrieval ranks by one of :data:`METHODS`, :data:`METHOD` unless a caller chooses another: ``vector``
ranks chunks by the similarity of their vectors to the question's, ``keyword`` by BM25, and ``hybrid``
fuses the two rankings. The question is embedded with the model and question prefix the index records,
so it's always embedded as the chunks were.

After any method, status-aware ranking can move passages from obsolete RFCs below current ones,
except from an RFC the question names. :data:`STATUS_AWARE` says whether it does unless a caller
chooses.
"""

import logging
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from rfc_qa import embedding
from rfc_qa.chunk import Chunk
from rfc_qa.embedding import EmbeddingRejectedError, EmbeddingService
from rfc_qa.errors import IndexUnavailableError, ModelUnavailableError
from rfc_qa.retrieval import keyword_index
from rfc_qa.retrieval.keyword_index import SearchResult

logger = logging.getLogger(__name__)

# The name of the default method, which queries use and scores and saved runs record.
METHOD = "vector"

# Every method retrieve() can rank by.
METHODS = ("vector", "keyword", "hybrid")

# How many results of each method hybrid search fuses, whatever the limit, so that a deeper retrieval
# extends a shallower one. It's the depth retrieval scoring looks at.
FUSION_DEPTH = 20

# Whether retrieve() moves obsolete RFCs below current ones unless a caller chooses: on, as measured in
# eval/experiments/compare-status-2026-12-05.txt.
STATUS_AWARE = True

# How many of a method's first results status-aware ranking reorders, whatever the limit, so that a
# deeper retrieval extends a shallower one. Results past it keep the method's order.
STATUS_WINDOW = 20

# Added to a method's name when status-aware ranking is on, as in "vector+status".
STATUS_SUFFIX = "+status"

# "RFC 8446", "rfc7230", "RFC-7540", then any numbers joined to it: "RFCs 7231, 7232 or RFC 7233".
_NAMED_RFCS = re.compile(
    r"\bRFCs?[ -]?(?P<first>\d+)(?P<more>(?:(?:\s*(?:,|/|&|\band\b|\bor\b))+\s*(?:RFC[ -]?)?\d+)*)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class HybridSettings:
    """How hybrid search weighs the two rankings.

    A chunk at rank r adds ``vector_weight / (fusion_k + r)`` for its vector rank and ``1 / (fusion_k +
    r)`` for its keyword rank.
    """

    fusion_k: float
    vector_weight: float


# The settings hybrid search uses unless a caller gives others: the best of the grid measured in
# eval/experiments/compare-fusion-2026-12-05.txt.
HYBRID_SETTINGS = HybridSettings(fusion_k=10.0, vector_weight=2.0)


@dataclass(frozen=True)
class IndexEmbedding:
    """How an index's chunks were embedded, as its metadata records it."""

    model: str
    digest: str
    dimensions: int
    max_tokens: int
    query_prefix: str


def index_embedding(index_path: str) -> IndexEmbedding:
    """Return how the index's chunks were embedded.

    Raises :class:`~rfc_qa.errors.IndexUnavailableError` if the index is missing or can't be read, or
    was built before vector search.
    """
    metadata = keyword_index.read_metadata(index_path)
    try:
        return IndexEmbedding(
            model=metadata["embedding_model_name"],
            digest=metadata["embedding_model_digest"],
            dimensions=int(metadata["embedding_dimensions"]),
            max_tokens=int(metadata["embedding_max_tokens"]),
            query_prefix=metadata["query_prefix"],
        )
    except (KeyError, ValueError) as exc:
        raise keyword_index.no_vectors(index_path) from exc


def _embed_question(
    service: EmbeddingService, index: IndexEmbedding, index_path: str, question: str
) -> list[float]:
    digest = embedding.model_digest(service, index.model)
    if digest != index.digest:
        raise IndexUnavailableError(
            f"The index at {index_path!r} was embedded with {index.model} digest {index.digest[:12]}, but "
            f"Ollama now has digest {digest[:12]}. Run rfc-ingest again to rebuild it."
        )
    try:
        (vector,) = embedding.embed(service, index.model, [index.query_prefix + question], index.max_tokens)
    except EmbeddingRejectedError as exc:
        raise ModelUnavailableError(f"{index.model} can't embed the question whole. {exc}.") from exc
    if len(vector) != index.dimensions:
        raise IndexUnavailableError(
            f"{index.model} returned {len(vector)} dimensions, but the index at {index_path!r} has "
            f"{index.dimensions}. Run rfc-ingest again to rebuild it."
        )
    return vector


def fuse(
    vector_results: Sequence[SearchResult],
    keyword_results: Sequence[SearchResult],
    settings: HybridSettings,
    limit: int,
) -> list[SearchResult]:
    """Fuse two rankings by weighted reciprocal rank fusion, and return up to ``limit``, best first.

    Each result's score is its fused score, and ties are broken by chunk ID.
    """
    scores: dict[str, float] = {}
    chunks: dict[str, Chunk] = {}
    for results, weight in ((vector_results, settings.vector_weight), (keyword_results, 1.0)):
        for rank, result in enumerate(results, start=1):
            chunk_id = result.chunk.chunk_id
            chunks[chunk_id] = result.chunk
            scores[chunk_id] = scores.get(chunk_id, 0.0) + weight / (settings.fusion_k + rank)
    ranked = sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunk_id))
    return [SearchResult(chunks[chunk_id], scores[chunk_id]) for chunk_id in ranked[: max(limit, 0)]]


def named_rfcs(question: str) -> frozenset[int]:
    """Return the RFCs that ``question`` names: each number after "RFC" or "RFCs", in any case, with
    the numbers joined to it by a comma, "and", "or", "/" or "&". A number alone names nothing.
    """
    named: set[int] = set()
    for match in _NAMED_RFCS.finditer(question):
        named.add(int(match["first"]))
        named.update(int(number) for number in re.findall(r"\d+", match["more"]))
    return frozenset(named)


def demote_obsolete(
    results: Sequence[SearchResult], obsolete: Collection[int], named: Collection[int]
) -> list[SearchResult]:
    """Move the results from obsolete RFCs, other than named ones, below the rest of the window.

    The first :data:`STATUS_WINDOW` results are split into those from current or named RFCs and those
    from other obsolete RFCs, each in its original order, current first. Later results follow unchanged.
    """
    window = results[:STATUS_WINDOW]

    def kept(result: SearchResult) -> bool:
        return result.chunk.rfc_number not in obsolete or result.chunk.rfc_number in named

    return [
        *(result for result in window if kept(result)),
        *(result for result in window if not kept(result)),
        *results[STATUS_WINDOW:],
    ]


def method_name(method: str = METHOD, status_aware: bool | None = None) -> str:
    """The name that scores and saved runs record for ``method``, with :data:`STATUS_SUFFIX` when
    status-aware ranking is on. ``None`` means :data:`STATUS_AWARE`."""
    on = STATUS_AWARE if status_aware is None else status_aware
    return method + STATUS_SUFFIX if on else method


def _vector(index_path: str, question: str, limit: int, service: EmbeddingService) -> list[SearchResult]:
    index = index_embedding(index_path)
    vector = _embed_question(service, index, index_path, question)
    return keyword_index.vector_search(index_path, vector, limit)


def retrieve(
    index_path: str,
    question: str,
    limit: int,
    service: EmbeddingService | None,
    method: str = METHOD,
    hybrid_settings: HybridSettings = HYBRID_SETTINGS,
    status_aware: bool | None = None,
) -> list[SearchResult]:
    """Return up to ``limit`` passages for ``question``, best first, ranked by ``method``.

    With ``status_aware`` on, :data:`STATUS_AWARE` when it's ``None``, passages from obsolete RFCs are
    then moved below current ones by :func:`demote_obsolete`, unless the question names them. The first
    N results of a retrieval with a larger limit are exactly the results of one with limit N. A blank
    question returns an empty list without calling Ollama, and the ``keyword`` method never calls it,
    so it needs no ``service``. ``hybrid_settings`` applies only to ``hybrid``.

    Raises :class:`ValueError` for a method not in :data:`METHODS`, or for one that embeds the question
    without a ``service``. Raises :class:`~rfc_qa.errors.IndexUnavailableError` if the index is
    missing, can't be read, doesn't match the model Ollama has, or, with status-aware ranking on,
    doesn't record which RFCs are obsolete, and :class:`~rfc_qa.errors.ModelUnavailableError` if the
    question can't be embedded.
    """
    if method not in METHODS:
        raise ValueError(f"Unknown retrieval method {method!r}. Choose one of: {', '.join(METHODS)}.")
    if not question.strip():
        return []
    if not (STATUS_AWARE if status_aware is None else status_aware):
        return _rank(index_path, question, limit, service, method, hybrid_settings)
    # Read the status first, so an index built before it fails without calling Ollama.
    obsolete = keyword_index.obsolete_rfcs(index_path)
    results = _rank(index_path, question, max(limit, STATUS_WINDOW), service, method, hybrid_settings)
    return demote_obsolete(results, obsolete, named_rfcs(question))[: max(limit, 0)]


def _rank(
    index_path: str,
    question: str,
    limit: int,
    service: EmbeddingService | None,
    method: str,
    hybrid_settings: HybridSettings,
) -> list[SearchResult]:
    if method == "keyword":
        return keyword_index.search(index_path, question, limit)
    if service is None:
        raise ValueError(f"The {method} method embeds the question, so it needs an embedding service.")
    if method == "vector":
        return _vector(index_path, question, limit, service)
    vector_results = _vector(index_path, question, FUSION_DEPTH, service)
    keyword_results = keyword_index.search(index_path, question, FUSION_DEPTH)
    return fuse(vector_results, keyword_results, hybrid_settings, limit)
