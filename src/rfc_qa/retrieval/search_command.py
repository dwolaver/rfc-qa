"""The rfc-search command: show the passages a query would retrieve, or search by keyword.

By default it ranks with :func:`~rfc_qa.retrieval.retriever.retrieve`, as a query does, embedding the
search text through the Ollama that the query configuration names. ``--method keyword`` searches by
keyword instead, which reads no configuration and needs no Ollama.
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

METHODS = (retriever.METHOD, "keyword")


def _search(args: argparse.Namespace, index_path: str) -> list[SearchResult]:
    if args.method == "keyword":
        return keyword_index.search(index_path, args.query, args.limit)
    config_dir = paths.resolve_config_dir(args.config_dir)
    config = load_query_config(config_dir.file(paths.QUERY_CONFIG_FILE))
    return retriever.retrieve(index_path, args.query, args.limit, config.embedding_service)


def main(argv: Sequence[str] | None = None) -> int:
    """Console entry point: print the matching chunks and return an exit code."""
    default_data_dir = paths.default_data_dir()
    parser = argparse.ArgumentParser(description="Search the RFC index, as a query retrieves or by keyword.")
    parser.add_argument("query", help="The search text.")
    parser.add_argument(
        "--method",
        choices=METHODS,
        default=retriever.METHOD,
        help=f"How to rank: {retriever.METHOD}, as a query retrieves (the default, which needs Ollama), or "
        "keyword.",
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
