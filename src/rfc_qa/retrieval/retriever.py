"""Find the passages for a question: the one retrieval that queries and their evaluation share.

``query()`` and the scoring scripts retrieve through :func:`retrieve`, so that the scores describe
what a query does, and a change to the ranking method changes both together. A script that compares
methods side by side may call a method directly instead.
"""

from rfc_qa.retrieval import keyword_index
from rfc_qa.retrieval.keyword_index import SearchResult

# The name of the method that ranks the results, which scores and saved runs record.
METHOD = "keyword"


def retrieve(index_path: str, question: str, limit: int) -> list[SearchResult]:
    """Return up to ``limit`` passages for ``question``, best first.

    The first N results of a retrieval with a larger limit are exactly the results of one with limit
    N. Returns an empty list when nothing matches. Raises
    :class:`~rfc_qa.errors.IndexUnavailableError` if the index is missing or can't be read.
    """
    return keyword_index.search(index_path, question, limit)
