"""The rfc-search command: show the passages a query would retrieve, or those another method finds.

It ranks with :func:`~rfc_qa.retrieval.retriever.retrieve`, by its default method unless ``--method``
names another, embedding the search text through the Ollama that the query configuration names.
``--method keyword`` reads no configuration and needs no Ollama. ``--status-aware`` and
``--no-status-aware`` turn status-aware ranking on or off, which otherwise follows the default.
"""

import argparse
import sys
from collections.abc import Sequence

from rfc_qa import paths
from rfc_qa.cli import add_verbose_argument, configure_logging, report_error
from rfc_qa.errors import RfcQaError
from rfc_qa.query import load_query_config
from rfc_qa.retrieval import keyword_index, retriever
from rfc_qa.retrieval.keyword_index import SearchResult


def _search(args: argparse.Namespace, index_path: str) -> list[SearchResult]:
    service = None
    if args.method != "keyword":
        config_dir = paths.resolve_config_dir(args.config_dir)
        service = load_query_config(config_dir.file(paths.QUERY_CONFIG_FILE)).embedding_service
    return retriever.retrieve(
        index_path, args.query, args.limit, service, method=args.method, status_aware=args.status_aware
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Console entry point: print the matching chunks and return an exit code."""
    default_data_dir = paths.default_data_dir()
    parser = argparse.ArgumentParser(
        description="Search the RFC index, as a query retrieves or by another method."
    )
    parser.add_argument("query", help="The search text.")
    parser.add_argument(
        "--method",
        choices=retriever.METHODS,
        default=retriever.METHOD,
        help=f"How to rank. The default, {retriever.METHOD}, is how a query retrieves. Every method but "
        "keyword needs Ollama.",
    )
    parser.add_argument(
        "--status-aware",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Move passages from obsolete RFCs below current ones, unless the search text names them, "
        f"or not. Defaults to {'on' if retriever.STATUS_AWARE else 'off'}, as a query retrieves.",
    )
    parser.add_argument(
        "--config-dir",
        help=f"Directory holding {paths.QUERY_CONFIG_FILE}, for Ollama's address. Defaults to "
        f"${paths.CONFIG_DIR_ENV}, then the packaged defaults.",
    )
    parser.add_argument(
        "--data-dir",
        help=f"Directory holding {paths.INDEX_FILE}. Defaults to ${paths.DATA_DIR_ENV}, then the user data "
        f"directory ({default_data_dir}).",
    )
    parser.add_argument("--index", help="Path to the index file, instead of the one in the data directory.")
    parser.add_argument("--limit", type=int, default=keyword_index.DEFAULT_LIMIT, help="Maximum results.")
    add_verbose_argument(parser)
    args = parser.parse_args(argv)
    configure_logging(args.verbose)

    try:
        index_path = args.index
        if index_path is None:
            index_path = paths.resolve_data_dir(args.data_dir).file(paths.INDEX_FILE)
        results = _search(args, index_path)
    except RfcQaError as exc:
        return report_error(exc)
    for result in results:
        chunk = result.chunk
        print(
            f"{chunk.chunk_id}  RFC {chunk.rfc_number} section {chunk.section_number}: {chunk.section_title}"
        )
        print("    " + keyword_index.excerpt(chunk.text))
    if not results:
        print("No matches.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
