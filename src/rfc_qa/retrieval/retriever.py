"""Find the passages for a question: the one retrieval that queries and their evaluation share.

``query()`` and the scoring scripts retrieve through :func:`retrieve`, so that the scores describe
what a query does, and a change to the ranking method changes both together. A script that compares
methods side by side may call a method directly instead.

Retrieval ranks chunks by the similarity of their vectors to the question's. The question is embedded
with the model and question prefix the index records, so it's always embedded as the chunks were.
"""

import logging
from dataclasses import dataclass

from rfc_qa import embedding
from rfc_qa.embedding import EmbeddingRejectedError, EmbeddingService
from rfc_qa.errors import IndexUnavailableError, ModelUnavailableError
from rfc_qa.retrieval import keyword_index
from rfc_qa.retrieval.keyword_index import SearchResult

logger = logging.getLogger(__name__)

# The name of the method that ranks the results, which scores and saved runs record.
METHOD = "vector"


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


def retrieve(index_path: str, question: str, limit: int, service: EmbeddingService) -> list[SearchResult]:
    """Return up to ``limit`` passages for ``question``, best first.

    The first N results of a retrieval with a larger limit are exactly the results of one with limit
    N. A blank question returns an empty list without calling Ollama. Raises
    :class:`~rfc_qa.errors.IndexUnavailableError` if the index is missing, can't be read, or doesn't
    match the model Ollama has, and :class:`~rfc_qa.errors.ModelUnavailableError` if the question
    can't be embedded.
    """
    if not question.strip():
        return []
    index = index_embedding(index_path)
    vector = _embed_question(service, index, index_path, question)
    return keyword_index.vector_search(index_path, vector, limit)
