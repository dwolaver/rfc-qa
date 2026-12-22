"""``rfc-serve``: serve the HTTP API.

FastAPI and uvicorn are imported only after the arguments are parsed, so that ``rfc-serve --help``
works without the ``api`` extra, and so that without it the command says which extra to install.
"""

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from rfc_qa import paths
from rfc_qa.api import limits
from rfc_qa.api.visitors import RegionList, guards_line, load_region_list
from rfc_qa.cli import add_verbose_argument, configure_logging, report_error
from rfc_qa.errors import RfcQaError
from rfc_qa.query import load_query_config

# The packages the api extra brings, by top-level name.
EXTRA_PACKAGES = frozenset({"fastapi", "uvicorn", "starlette"})
EXTRA_MISSING = "rfc-serve needs the api extra: install it with pip install 'rfc-qa[api]'."
# The file a built page's directory must hold, served at /.
INDEX_FILE = "index.html"


def check_page_dir(directory: str | os.PathLike[str]) -> Path:
    """Return a built page's directory as a path, or raise ``ValueError`` if it can't hold one: it
    doesn't exist, isn't a directory, or has no ``index.html`` that the page's files would serve.

    The index must resolve to a regular file inside the directory. The page's files don't follow a
    symbolic link out of it, so an index linked to a file outside would be accepted here and then
    never served. Here rather than with the page's mount, so that ``rfc-serve`` checks its flag
    without FastAPI."""
    path = Path(directory)
    if not path.is_dir():
        raise ValueError(f"{str(path)!r} doesn't exist or isn't a directory")
    index = path / INDEX_FILE
    if not index.is_file():
        raise ValueError(f"{str(path)!r} has no {INDEX_FILE}; build the page first")
    if not index.resolve().is_relative_to(path.resolve()):
        raise ValueError(f"{str(path)!r} has an {INDEX_FILE} that leads outside the directory")
    return path


def _positive_seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"must be a number of seconds, got {text!r}") from None
    if not value > 0 or value == float("inf"):
        raise argparse.ArgumentTypeError(f"must be more than 0 seconds, got {text!r}")
    return value


def _slots(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"must be a whole number, got {text!r}") from None
    if not 1 <= value <= limits.MAX_IN_FLIGHT_LIMIT:
        raise argparse.ArgumentTypeError(f"must be from 1 to {limits.MAX_IN_FLIGHT_LIMIT}, got {value}")
    return value


def _answers(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"must be a whole number, got {text!r}") from None
    if value < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, got {value}")
    return value


def _page_dir(text: str) -> Path:
    try:
        return check_page_dir(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _region_list(text: str) -> RegionList:
    # Loaded here, as the flag is parsed and before FastAPI is imported, so that a bad list stops the
    # server at once, with the flag in the message.
    try:
        return load_region_list(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def build_parser() -> argparse.ArgumentParser:
    default_data_dir = paths.default_data_dir()
    parser = argparse.ArgumentParser(description="Serve the HTTP API that answers questions about RFCs.")
    parser.add_argument(
        "--host", default="127.0.0.1", help="Address to listen on. Defaults to 127.0.0.1, this machine only."
    )
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on. Defaults to 8000.")
    parser.add_argument(
        "--timeout",
        type=_positive_seconds,
        default=limits.DEFAULT_TIMEOUT_SECONDS,
        help="Seconds a visitor waits for an answer before getting TIMED_OUT. Defaults to "
        f"{limits.DEFAULT_TIMEOUT_SECONDS:g}.",
    )
    parser.add_argument(
        "--max-in-flight",
        type=_slots,
        default=limits.DEFAULT_MAX_IN_FLIGHT,
        help="Questions worked on at once, from 1 to "
        f"{limits.MAX_IN_FLIGHT_LIMIT}. A question past it gets BUSY at once. Defaults to "
        f"{limits.DEFAULT_MAX_IN_FLIGHT}.",
    )
    parser.add_argument(
        "--memory-answers",
        type=_answers,
        metavar="N",
        default=limits.DEFAULT_MEMORY_ANSWERS,
        help="Answers without the RFCs this server run makes at most, for information, each of them a "
        f"model call that may be paid. 0 turns them off. Defaults to {limits.DEFAULT_MEMORY_ANSWERS}.",
    )
    parser.add_argument(
        "--web-dir",
        type=_page_dir,
        metavar="DIR",
        help=f"Directory of a built web page to serve at /, beside the API. It must hold {INDEX_FILE}. "
        "By default no page is served.",
    )
    parser.add_argument(
        "--no-docs",
        dest="api_docs",
        action="store_false",
        help="Don't serve the API's pages at /docs and /redoc, which load scripts from other sites. "
        "/openapi.json is still served. By default they're served.",
    )
    parser.add_argument(
        "--log-questions",
        action="store_true",
        help="For local use: log each question's text, bugs' whole tracebacks and providers' messages as "
        "they came, and leave ANTHROPIC_LOG to the SDK. By default the server's output holds no "
        "question's text.",
    )
    parser.add_argument(
        "--behind-proxy",
        action="store_true",
        help="Take a visitor's address from the last entry of X-Forwarded-For, which a proxy such as "
        "Cloud Run appends, and from no other entry or header. Only behind such a proxy: a visitor "
        "reaching the server directly can write that header. By default the address is the "
        "connection's.",
    )
    parser.add_argument(
        "--region-list",
        type=_region_list,
        metavar="FILE",
        help="Answer questions only from visitors whose address is in this list of ranges, plain or "
        "gzipped, as scripts/build_country_list.py builds it. Others get REGION_NOT_SERVED, as does a "
        "visitor with no address. By default every visitor is answered.",
    )
    parser.add_argument(
        "--visitor-limits",
        action="store_true",
        help=f"Limit each visitor, an IPv4 address or an IPv6 /64, to {limits.VISITOR_PER_MINUTE} "
        f"questions a minute and {limits.VISITOR_PER_DAY} a day; past them a question gets "
        "RATE_LIMITED. The counts are kept in memory. By default visitors aren't limited.",
    )
    parser.add_argument(
        "--config-dir",
        help=f"Directory holding {paths.QUERY_CONFIG_FILE}. Defaults to ${paths.CONFIG_DIR_ENV}, then the "
        "packaged defaults.",
    )
    parser.add_argument(
        "--data-dir",
        help=f"Directory holding {paths.INDEX_FILE}. Defaults to ${paths.DATA_DIR_ENV}, then the user data "
        f"directory ({default_data_dir}).",
    )
    add_verbose_argument(parser)
    return parser


def show_request_log() -> None:
    """Write the request log to standard error, one JSON line a request, whatever -v says.

    The request log has its own logger, which doesn't pass its records on to ``rfc_qa``'s, so that
    ``-v`` doesn't show each line twice.
    """
    from rfc_qa.api.app import REQUEST_LOGGER

    request_logger = logging.getLogger(REQUEST_LOGGER)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(message)s"))
    request_logger.handlers[:] = [handler]
    request_logger.setLevel(logging.INFO)
    request_logger.propagate = False


def main(argv: Sequence[str] | None = None) -> int:
    """Console entry point: serve the API until stopped, and return an exit code."""
    args = build_parser().parse_args(argv)
    configure_logging(args.verbose)
    if not args.log_questions:
        # The SDK's own log prints each request's body. It reads this when it's imported, which is at
        # the first question, so removing it here is early enough.
        os.environ.pop("ANTHROPIC_LOG", None)

    try:
        import uvicorn

        from rfc_qa.api.app import create_app
    except ModuleNotFoundError as exc:
        # Only the extra's own packages missing means the extra is missing; anything else is a real
        # failure, and its traceback says what.
        if (exc.name or "").partition(".")[0] not in EXTRA_PACKAGES:
            raise
        return report_error(EXTRA_MISSING)

    # Resolved once, here, so that a missing directory stops the server before it starts, with the
    # flag the user typed in the message.
    # The configuration is read here too, for the bound on a question's slot. Each question reads it
    # again, so an edit takes effect without a restart.
    try:
        config_dir = paths.resolve_config_dir(args.config_dir)
        data_dir = paths.resolve_data_dir(args.data_dir)
        config = load_query_config(config_dir.file(paths.QUERY_CONFIG_FILE))
    except RfcQaError as exc:
        return report_error(exc)

    print(limits.bound_line(config), file=sys.stderr, flush=True)
    print(guards_line(args.behind_proxy, args.region_list, args.visitor_limits), file=sys.stderr, flush=True)
    show_request_log()
    app = create_app(
        config_dir=None if config_dir.is_packaged else str(config_dir.location),
        data_dir=data_dir.path,
        timeout_seconds=args.timeout,
        max_in_flight=args.max_in_flight,
        memory_answers=args.memory_answers,
        web_dir=args.web_dir,
        log_questions=args.log_questions,
        api_docs=args.api_docs,
        behind_proxy=args.behind_proxy,
        region_list=args.region_list,
        visitor_limits=args.visitor_limits,
    )
    # proxy_headers off: uvicorn would otherwise take a client's address from X-Forwarded-For, by its
    # own rule, for connections from FORWARDED_ALLOW_IPS or loopback. The application's rule, used
    # only with --behind-proxy, is the one that reads that header.
    uvicorn.run(app, host=args.host, port=args.port, access_log=False, proxy_headers=False)
    return 0
