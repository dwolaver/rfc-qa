"""Find the passages for a question: the one retrieval that queries and their evaluation share.

``query()`` and the scoring scripts retrieve through :func:`retrieve`, so that the scores describe
what a query does, and a change to the ranking method changes both together. A script that compares
methods side by side may call a method directly instead.

Retrieval ranks by one of :data:`METHODS`, :data:`METHOD` unless a caller chooses another: ``vector``
ranks chunks by the similarity of their vectors to the question's, ``keyword`` by BM25, and ``hybrid``
fuses the two rankings. The question is embedded with the model and question prefix the index records,
so it's always embedded as the chunks were.
"""

import logging
from collections.abc import Sequence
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
) -> list[SearchResult]:
    """Return up to ``limit`` passages for ``question``, best first, ranked by ``method``.

    The first N results of a retrieval with a larger limit are exactly the results of one with limit
    N. A blank question returns an empty list without calling Ollama, and the ``keyword`` method never
    calls it, so it needs no ``service``. ``hybrid_settings`` applies only to ``hybrid``.

    Raises :class:`ValueError` for a method not in :data:`METHODS`, or for one that embeds the question
    without a ``service``. Raises :class:`~rfc_qa.errors.IndexUnavailableError` if the index is
    missing, can't be read, or doesn't match the model Ollama has, and
    :class:`~rfc_qa.errors.ModelUnavailableError` if the question can't be embedded.
    """
    if method not in METHODS:
        raise ValueError(f"Unknown retrieval method {method!r}. Choose one of: {', '.join(METHODS)}.")
    if not question.strip():
        return []
    if method == "keyword":
        return keyword_index.search(index_path, question, limit)
    if service is None:
        raise ValueError(f"The {method} method embeds the question, so it needs an embedding service.")
    if method == "vector":
        return _vector(index_path, question, limit, service)
    vector_results = _vector(index_path, question, FUSION_DEPTH, service)
    keyword_results = keyword_index.search(index_path, question, FUSION_DEPTH)
    return fuse(vector_results, keyword_results, hybrid_settings, limit)
