"""The FastAPI application: ``POST /api/query``, ``/health`` and ``/ready``, and, only when turned
on, ``POST /api/query/{query_id}/without-rfcs`` and a built web page at ``/``.

Every question is answered by :func:`rfc_qa.query.query`, unchanged, in a worker thread, so that one
visitor's wait for a model never holds up another's. A question waits at most ``timeout_seconds``
for its answer, and at most ``max_in_flight`` questions are worked on at once; a question past the
cap is turned away at once. A thread can't be cancelled, so a question that times out keeps its
slot until its thread finishes.

A response never carries ``query()``'s detailed failure message, which can name paths,
configuration and a provider's reply. The visitor gets the error code's name and a fixed message,
and the request log keeps the detail under the request's ID. That holds for every response to an
``/api`` route: a body over the byte cap, a route or method the API doesn't have, and a bug.

Unless it's told to log questions, the server's output holds no question's text: the log has its
length, and a path or method that's typed rather than known is a placeholder. A bug's message can
quote a question, and asyncio and uvicorn print the exceptions they meet. So a bug is contained
where it happens: work in a thread returns it instead of raising it, the outermost middleware
catches the rest, and only the request log records it, as types and frames.

With ``memory_answers`` above 0, the server remembers found answers' questions for a short time, and
answers one of them without the RFCs when it's named by its ID, at most that many times a run. That
path never takes question text from the request, and is the only one that doesn't call ``query()``.
"""

import asyncio
import json
import logging
import math
import os
import re
import traceback
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from http import HTTPMethod
from typing import Any, Literal, cast

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, StrictStr
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from rfc_qa import embedding, paths
from rfc_qa.api import limits
from rfc_qa.api.page import check_page_dir, page_mount
from rfc_qa.api.recent import RecentAnswers
from rfc_qa.api.visitors import Address, RegionList, VisitorLimits, visitor_address
from rfc_qa.errors import ConfigError, RfcQaError
from rfc_qa.generation.answer_generator import AnswerModel, MemoryModel
from rfc_qa.memory_answer import MemoryAnswer, answer_without_rfcs
from rfc_qa.provider_text import redacting
from rfc_qa.query import (
    OLLAMA,
    QueryConfig,
    QueryErrorCode,
    QueryResponse,
    Timings,
    budget_error,
    configured_model,
    load_query_config,
    query,
    rfc_url,
)
from rfc_qa.retrieval import keyword_index, retriever
from rfc_qa.retrieval.retriever import IndexEmbedding

logger = logging.getLogger(__name__)

# The request log: one JSON line for each request to an /api route. rfc-serve writes it to standard
# error whatever -v says, so it has its own logger.
REQUEST_LOGGER = "rfc_qa.api.requests"
request_logger = logging.getLogger(REQUEST_LOGGER)

ErrorCode = Literal[
    "INVALID_QUERY",
    "INDEX_UNAVAILABLE",
    "MODEL_UNAVAILABLE",
    "MODEL_INVALID_RESPONSE",
    "CONFIG_INVALID",
    "TIMED_OUT",
    "BUSY",
    "REGION_NOT_SERVED",
    "RATE_LIMITED",
    "NOT_FOUND",
    "METHOD_NOT_ALLOWED",
    "INTERNAL_ERROR",
]
# The codes of the route for answers without the RFCs. Its two own aren't in ErrorCode, so that the
# schema is the same as ever while that route is off.
MemoryErrorCode = Literal[ErrorCode, "ANSWER_NOT_AVAILABLE", "MEMORY_LIMIT_REACHED"]

EMPTY_QUESTION = "The question is empty."
QUESTION_TOO_LONG = f"The question is longer than {limits.QUESTION_MAX_CHARS} characters."
MALFORMED_REQUEST = "The request must be a JSON object with a question string."
TIMED_OUT = "The answer took too long. Try again later."
BUSY = "The server is busy. Try again in a moment."
REGION_NOT_SERVED = "Questions are answered only for visitors in the United States and Canada."
RATE_LIMITED = "You've asked too many questions. Try again later."
NOT_FOUND = "The API has no such route."
METHOD_NOT_ALLOWED = "This route doesn't accept that method."
INTERNAL_ERROR = "Something went wrong on the server."
ANSWER_NOT_AVAILABLE = "There's no recent answer with that ID to compare."
MEMORY_LIMIT_REACHED = "The server has used up its answers without the RFCs."

# The routing errors an /api route answers with the error body; any other keeps FastAPI's.
ROUTING_ERRORS: dict[int, tuple[ErrorCode, str]] = {
    404: ("NOT_FOUND", NOT_FOUND),
    405: ("METHOD_NOT_ALLOWED", METHOD_NOT_ALLOWED),
}

# The status and fixed message for each failure query() reports. INVALID_QUERY only comes from
# query() for a question the endpoint has already turned away as empty.
QUERY_ERRORS: dict[QueryErrorCode, tuple[int, str]] = {
    QueryErrorCode.INVALID_QUERY: (400, EMPTY_QUESTION),
    QueryErrorCode.INDEX_UNAVAILABLE: (503, "The RFC index isn't available right now. Try again later."),
    QueryErrorCode.MODEL_UNAVAILABLE: (503, "The answer model isn't available right now. Try again later."),
    QueryErrorCode.MODEL_INVALID_RESPONSE: (
        502,
        "The answer model gave a reply that couldn't be used. Try asking again.",
    ),
    QueryErrorCode.CONFIG_INVALID: (500, "The server isn't configured correctly."),
}


class Question(BaseModel):
    """The body of ``POST /api/query``."""

    question: StrictStr


class CitationBody(BaseModel):
    """An RFC section the answer was drawn from: ``url`` links to it, and ``obsolete`` is whether
    another RFC in the corpus obsoletes its RFC."""

    chunk_id: str
    rfc_number: int
    rfc_title: str
    section_number: str
    section_title: str
    url: str
    obsolete: bool


class TimingsBody(BaseModel):
    """Where the question's time went, and its tokens. A figure that wasn't measured is null."""

    total_ms: int
    retrieval_ms: int | None
    generation_ms: int | None
    prompt_tokens: int | None
    answer_tokens: int | None


class AnswerBody(BaseModel):
    """An answer, or a question the indexed RFCs don't answer (``found`` false). ``without_rfcs_url``
    is the path to post to for this question's answer without the RFCs, or ``null`` when there is
    none: the server has them switched off, or the answer wasn't found."""

    id: str
    found: bool
    answer: str
    citations: list[CitationBody]
    timings: TimingsBody
    without_rfcs_url: str | None


class CorpusRfcBody(BaseModel):
    """An RFC in the index: its number, title and family, its page at the RFC Editor, and the
    corpus RFCs that obsolete it, empty for a current RFC."""

    number: int
    title: str
    family: str
    url: str
    obsoleted_by: list[int]


class CorpusBody(BaseModel):
    """The RFCs in the index the server uses, in ascending order of number."""

    id: str
    rfcs: list[CorpusRfcBody]


class ErrorDetail(BaseModel):
    code: ErrorCode
    message: str


class ErrorBody(BaseModel):
    """A failure: the request's ID, the error code's name and a fixed message for it."""

    id: str
    error: ErrorDetail


class MemoryAnswerBody(BaseModel):
    """An answer without the RFCs, for information: it has no sources, isn't checked and may be
    wrong. Show it as text, never as HTML. ``query_id`` is the earlier answer's ID, and ``cut_off``
    is whether the text was cut off at the answer limit."""

    id: str
    query_id: str
    answer: str
    cut_off: bool
    timings: TimingsBody


class MemoryErrorDetail(BaseModel):
    code: MemoryErrorCode
    message: str


class MemoryErrorBody(BaseModel):
    """A failure of a request for an answer without the RFCs."""

    id: str
    error: MemoryErrorDetail


class Guards(BaseModel):
    """Which visitor guards the server was started with."""

    behind_proxy: bool
    region_check: bool
    visitor_limits: bool


class Readiness(BaseModel):
    """Whether the server can answer now, and each check's result: ``ok`` or a fixed word. ``guards``
    says which visitor guards are on, and doesn't change ``ready``: a server with them off, such as a
    private one, can be ready."""

    ready: bool
    checks: dict[str, str]
    guards: Guards


# What the request log has in place of a path or method that isn't one the API knows. Both are text
# the client typed, so the placeholders don't depend on whether questions are logged.
UNKNOWN_PATH = "(unknown)"
OTHER_METHOD = "(other)"
STANDARD_METHODS = frozenset(method.value for method in HTTPMethod)
QUERY_ROUTE = "/api/query"
CORPUS_ROUTE = "/api/corpus"
MEMORY_PATH = re.compile(r"/api/query/[0-9a-f]{32}/without-rfcs")

# How much of a bug is logged: its exceptions, and each one's innermost frames.
MAX_CHAINED_BUGS = 8
MAX_BUG_FRAMES = 50


def _types_and_frames(exc: BaseException) -> str:
    """A bug as each exception's type and frames, causes first. Never an exception's message, which
    can quote a question, so ``str()`` is never called on one."""
    found: list[BaseException] = []
    waiting = [exc]
    while waiting and len(found) < MAX_CHAINED_BUGS:
        current = waiting.pop(0)
        if any(current is seen for seen in found):
            continue
        found.append(current)
        if isinstance(current, BaseExceptionGroup):
            waiting.extend(current.exceptions)
        before = current.__cause__ or (None if current.__suppress_context__ else current.__context__)
        if before is not None:
            waiting.append(before)
    parts = []
    for each in reversed(found):
        frames = "".join(traceback.format_tb(each.__traceback__, -MAX_BUG_FRAMES))
        parts.append(f"Traceback (most recent call last):\n{frames}{type(each).__qualname__}")
    return "\n\n".join(parts)


@dataclass(frozen=True)
class LogSettings:
    """What the request log may hold: ``questions`` is whether their text is logged, and ``compares``
    whether the route for answers without the RFCs exists, whose path holds an ID."""

    questions: bool = False
    compares: bool = False

    def path(self, scope: Scope) -> str:
        # The scope's path, as the request's URL would end it at a decoded ? or #.
        path: str = scope["path"]
        if path in (QUERY_ROUTE, CORPUS_ROUTE) or (self.compares and MEMORY_PATH.fullmatch(path)):
            return path
        return UNKNOWN_PATH

    def method(self, scope: Scope) -> str:
        method: str = scope["method"]
        return method if method in STANDARD_METHODS else OTHER_METHOD

    def bug(self, exc: BaseException) -> str:
        """A bug as the log records it: whole only while questions are logged."""
        if self.questions:
            return "".join(traceback.format_exception(exc)).rstrip()
        return _types_and_frames(exc)

    def question(self, question: str | None) -> str | None:
        return question[: limits.QUESTION_MAX_CHARS] if self.questions and question is not None else None


@dataclass
class _Server:
    """What every request shares: the settings, the slots and the questions still running."""

    config_dir: str | None
    data_dir: str | None
    answer_model: AnswerModel | None
    timeout_seconds: float
    slots: asyncio.Semaphore
    log: LogSettings
    memory_model: MemoryModel | None = None
    # The visitor guards: whether the address is the proxy's entry, the places served, and the
    # per-visitor limits. Each is off when false or None.
    behind_proxy: bool = False
    region_list: RegionList | None = None
    visitor_limits: VisitorLimits | None = None
    # Work that outlived its request but is still running, kept so its tasks aren't garbage collected.
    running: set["asyncio.Task[Any]"] = field(default_factory=set)
    # The readiness check in progress, which every probe shares, and the results it has so far.
    readiness: "asyncio.Task[_Ended[None]] | None" = None
    readiness_results: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _Ended[T]:
    """How work in a thread ended: its value, or the bug it met as the log's text. Its ``repr`` holds
    neither, since asyncio prints the reprs of what its tasks return."""

    result: T | None = field(default=None, repr=False)
    bug: str | None = field(default=None, repr=False)

    @property
    def value(self) -> T:
        return cast(T, self.result)


def _contained[T](
    log: LogSettings, call: Callable[[], T], question: str | None = None
) -> Callable[[], _Ended[T]]:
    """``call``, to run in a thread: a bug comes back as a value, so that no future ever holds an
    exception, whose message asyncio would print. Unless questions are logged, providers' messages
    made by ``call`` don't quote ``question``."""

    def work() -> _Ended[T]:
        try:
            with redacting(None if log.questions else question):
                return _Ended(call())
        except BaseException as exc:
            return _Ended(bug=log.bug(exc))

    return work


def new_request_id() -> str:
    """A random 128-bit ID, as 32 lowercase hexadecimal characters."""
    return uuid.uuid4().hex


def outcome(response: QueryResponse) -> str:
    """``answered``, ``declined``, ``rejected`` or ``failed``."""
    if not response.success:
        return "failed"
    if response.found:
        return "answered"
    return "rejected" if response.answer_rejected else "declined"


def _timing_fields(timings: Timings | None) -> dict[str, Any]:
    names = (
        "total_ms",
        "retrieval_ms",
        "model_load_ms",
        "generation_ms",
        "prompt_tokens",
        "answer_tokens",
        "cold_start",
    )
    return {name: (getattr(timings, name) if timings is not None else None) for name in names}


def log_request(
    log: LogSettings,
    request_id: str,
    scope: Scope,
    status: int,
    outcome: str,
    *,
    question: str | None,
    response: QueryResponse | None = None,
    timings: Timings | None = None,
    error_code: str | None = None,
    error_detail: str | None = None,
    late: bool = False,
) -> None:
    """Write the request log's line for one request, as one JSON object, as far as ``log`` allows.
    ``question_chars`` is the question's length; its text, at most ``QUESTION_MAX_CHARS`` characters,
    is kept only when questions are logged. A ``response`` gives the timings and the error; a request
    that has none passes them itself."""
    if response is not None and not response.success and response.error_code is not None:
        error_code = response.error_code.name
    if response is not None:
        error_detail = response.error_string
        timings = response.timings
    line = {
        "id": request_id,
        "method": log.method(scope),
        "path": log.path(scope),
        "status": status,
        "outcome": outcome,
        "late": late,
        "error_code": error_code,
        "error_detail": error_detail,
        "answer_rejected": response.answer_rejected if response is not None else False,
        "question": log.question(question),
        "question_chars": len(question) if question is not None else None,
        **_timing_fields(timings),
    }
    request_logger.info("%s", json.dumps(line, ensure_ascii=False))


def error_response(
    request_id: str, status: int, code: ErrorCode, message: str, **headers: str
) -> JSONResponse:
    body = ErrorBody(id=request_id, error=ErrorDetail(code=code, message=message))
    return JSONResponse(
        body.model_dump(), status_code=status, headers={"X-Request-ID": request_id, **headers}
    )


def memory_error_response(
    request_id: str, status: int, code: MemoryErrorCode, message: str, **headers: str
) -> JSONResponse:
    body = MemoryErrorBody(id=request_id, error=MemoryErrorDetail(code=code, message=message))
    return JSONResponse(
        body.model_dump(), status_code=status, headers={"X-Request-ID": request_id, **headers}
    )


def _timings_body(timings: Timings | None) -> TimingsBody:
    timings = timings or Timings(total_ms=0)
    return TimingsBody(
        total_ms=timings.total_ms,
        retrieval_ms=timings.retrieval_ms,
        generation_ms=timings.generation_ms,
        prompt_tokens=timings.prompt_tokens,
        answer_tokens=timings.answer_tokens,
    )


def memory_answer_response(request_id: str, query_id: str, result: MemoryAnswer) -> JSONResponse:
    body = MemoryAnswerBody(
        id=request_id,
        query_id=query_id,
        answer=result.answer or "",
        cut_off=result.cut_off,
        timings=_timings_body(result.timings),
    )
    return JSONResponse(body.model_dump(), headers={"X-Request-ID": request_id})


MEMORY_ROUTE = "/api/query/{query_id}/without-rfcs"


def memory_path(query_id: str) -> str:
    """The path of the route for an answer without the RFCs, for one answer's ID."""
    return MEMORY_ROUTE.format(query_id=query_id)


def answer_response(request_id: str, response: QueryResponse, without_rfcs_url: str | None) -> JSONResponse:
    body = AnswerBody(
        id=request_id,
        found=bool(response.found),
        answer=response.answer or "",
        citations=[
            CitationBody(
                chunk_id=c.chunk_id,
                rfc_number=c.rfc_number,
                rfc_title=c.rfc_title,
                section_number=c.section_number,
                section_title=c.section_title,
                url=c.url,
                obsolete=c.obsolete,
            )
            for c in response.citations
        ],
        timings=_timings_body(response.timings),
        without_rfcs_url=without_rfcs_url,
    )
    return JSONResponse(body.model_dump(), headers={"X-Request-ID": request_id})


def read_corpus(data_dir: str | None) -> list[CorpusRfcBody]:
    """The RFCs in the index, read now, each with the corpus RFCs that obsolete it. Raises
    :class:`~rfc_qa.errors.RfcQaError` when the index is missing or can't be read."""
    index_path = paths.resolve_data_dir(data_dir, explicit_source="data_dir argument").file(paths.INDEX_FILE)
    rfcs = keyword_index.list_rfcs(index_path)
    obsolete = keyword_index.obsolete_rfcs(index_path)
    return [
        CorpusRfcBody(
            number=number,
            title=title,
            family=family,
            url=rfc_url(number),
            obsoleted_by=sorted(obsolete.get(number, ())),
        )
        for number, title, family in rfcs
    ]


def invalid_reason(question: str) -> str | None:
    """The fixed message for a question the API turns away, or ``None`` when it's acceptable."""
    if not question.strip():
        return EMPTY_QUESTION
    if len(question) > limits.QUESTION_MAX_CHARS:
        return QUESTION_TOO_LONG
    return None


def log_bug(
    log: LogSettings,
    request_id: str,
    scope: Scope,
    status: int,
    detail: str,
    *,
    question: str | None = None,
    late: bool = False,
) -> None:
    """The request log's line for a bug, which is the only record of it."""
    log_request(
        log,
        request_id,
        scope,
        status,
        "failed",
        question=question,
        error_code="INTERNAL_ERROR",
        error_detail=detail,
        late=late,
    )


def bug_response(request_id: str, scope: Scope) -> JSONResponse:
    """The 500 for a bug: under /api the error body with the ID, and elsewhere FastAPI's own body."""
    if scope["path"].startswith("/api/"):
        return error_response(request_id, 500, "INTERNAL_ERROR", INTERNAL_ERROR)
    return JSONResponse({"detail": "Internal Server Error"}, status_code=500)


class ContainBugs:
    """The outermost user middleware: a bug nothing else caught gets one line in the request log and,
    if no response started, the 500. It isn't raised again, so the web server doesn't print it."""

    def __init__(self, app: ASGIApp, log: LogSettings) -> None:
        self.app = app
        self.log = log

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        sent_status: int | None = None

        async def watched(message: Message) -> None:
            nonlocal sent_status
            if message["type"] == "http.response.start":
                sent_status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, watched)
        except Exception as exc:
            request_id = new_request_id()
            log_bug(self.log, request_id, scope, sent_status or 500, self.log.bug(exc))
            if sent_status is None:
                await bug_response(request_id, scope)(scope, receive, send)


class BodyCap:
    """ASGI middleware that turns away a POST to an ``/api`` route whose body is over
    ``limits.MAX_BODY_BYTES``, reading no more of it than that, so that an oversized question is
    never parsed or held whole. A body within the cap is passed on as it came."""

    def __init__(self, app: ASGIApp, log: LogSettings) -> None:
        self.app = app
        self.log = log

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length", b"")
        too_large = declared.isdigit() and int(declared) > limits.MAX_BODY_BYTES
        chunks: list[bytes] = []
        size = 0
        more = not too_large
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > limits.MAX_BODY_BYTES:
                too_large = True
                break
            chunks.append(chunk)
            more = message.get("more_body", False)
        if too_large:
            request_id = new_request_id()
            log_request(self.log, request_id, scope, 400, "failed", question=None, error_code="INVALID_QUERY")
            response = error_response(request_id, 400, "INVALID_QUERY", QUESTION_TOO_LONG)
            await response(scope, receive, send)
            return

        body = b"".join(chunks)
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


READINESS_CHECKS = ("index", "embedding_model", "answer_model")


def _readiness(server: _Server, checks: dict[str, str]) -> None:
    """Run the index, embedding model and answer model checks, writing each one's result into
    ``checks`` as soon as it's known, so that a deadline can report which checks never finished.
    Never calls a paid provider."""
    index_path = paths.resolve_data_dir(server.data_dir, explicit_source="data_dir argument").file(
        paths.INDEX_FILE
    )
    index: IndexEmbedding | None = None
    max_chunk_chars = 0
    try:
        # The same reads a question makes, so that an index a question can't use isn't ready.
        index = retriever.index_embedding(index_path)
        max_chunk_chars = int(keyword_index.read_metadata(index_path).get("max_chunk_chars", "0") or 0)
        if max_chunk_chars <= 0:
            raise RfcQaError(f"The index at {index_path!r} doesn't record a usable max_chunk_chars.")
        keyword_index.obsolete_rfcs(index_path)
        checks["index"] = "ok"
    except (RfcQaError, ValueError) as exc:
        logger.warning("Not ready: the index: %s", exc)
        checks["index"] = "unavailable"
        index = None

    config: QueryConfig | None = None
    try:
        directory = paths.resolve_config_dir(server.config_dir, explicit_source="config_dir argument")
        config = load_query_config(directory.file(paths.QUERY_CONFIG_FILE))
    except ConfigError as exc:
        logger.warning("Not ready: the query configuration: %s", exc)
        checks["embedding_model"] = "unchecked"
        checks["answer_model"] = "invalid_config"
        return

    if index is None:
        checks["embedding_model"] = "unchecked"
    else:
        try:
            digest = embedding.model_digest(config.embedding_service, index.model)
            checks["embedding_model"] = "ok" if digest == index.digest else "changed"
            if digest != index.digest:
                logger.warning("Not ready: Ollama's %s isn't the model the index was built with", index.model)
        except RfcQaError as exc:
            logger.warning("Not ready: the embedding model: %s", exc)
            checks["embedding_model"] = "unavailable"

    budget = budget_error(config, max_chunk_chars) if index is not None else None
    if budget is not None:
        logger.warning("Not ready: the query configuration: %s", budget)
        checks["answer_model"] = "invalid_config"
    elif server.answer_model is not None:
        checks["answer_model"] = "ok"
    elif config.provider == OLLAMA:
        try:
            embedding.model_digest(config.embedding_service, config.model.model)
            checks["answer_model"] = "ok"
        except RfcQaError as exc:
            logger.warning("Not ready: the answer model: %s", exc)
            checks["answer_model"] = "unavailable"
    else:
        try:
            configured_model(config)
            checks["answer_model"] = "ok"
        except ConfigError as exc:
            logger.warning("Not ready: the answer model: %s", exc)
            checks["answer_model"] = "no_key"


def _refused(
    server: _Server, request_id: str, scope: Scope, address: Address | None, question: str | None
) -> JSONResponse | None:
    """The response for a visitor at ``address``, which may be ``None``, outside the places served, or
    ``None`` when the check is off or the address is served. Logs no address."""
    if server.region_list is None or address in server.region_list:
        return None
    log_request(
        server.log, request_id, scope, 403, "refused", question=question, error_code="REGION_NOT_SERVED"
    )
    return error_response(request_id, 403, "REGION_NOT_SERVED", REGION_NOT_SERVED)


async def _compare(server: _Server, recent: RecentAnswers, query_id: str, request: Request) -> JSONResponse:
    """Answer a remembered question without the RFCs.

    From the lookup to storing the task nothing awaits, apart from taking a slot known to be free,
    which doesn't suspend. So two requests can't both start the last call, or two for one ID.
    """
    request_id = new_request_id()
    # Before the lookup, so that a visitor from elsewhere learns nothing about the IDs remembered.
    address = visitor_address(request.scope, server.behind_proxy)
    refusal = _refused(server, request_id, request.scope, address, None)
    if refusal is not None:
        return refusal
    entry = recent.get(query_id)
    if entry is None:
        code: MemoryErrorCode = "ANSWER_NOT_AVAILABLE"
        log_request(server.log, request_id, request.scope, 404, "failed", question=None, error_code=code)
        return memory_error_response(request_id, 404, code, ANSWER_NOT_AVAILABLE)
    question = entry.question
    if entry.saved is not None:
        log_request(server.log, request_id, request.scope, 200, "saved", question=question)
        return memory_answer_response(request_id, query_id, entry.saved)

    task = entry.task
    started_call = task is None
    timed_out = False
    if task is None:
        # The limit before the slot: BUSY invites a retry, which couldn't work once it's used up.
        if recent.used_up:
            code = "MEMORY_LIMIT_REACHED"
            log_request(
                server.log, request_id, request.scope, 503, "limited", question=question, error_code=code
            )
            return memory_error_response(request_id, 503, code, MEMORY_LIMIT_REACHED)
        if server.slots.locked():
            log_request(
                server.log, request_id, request.scope, 503, "busy", question=question, error_code="BUSY"
            )
            return memory_error_response(
                request_id, 503, "BUSY", BUSY, **{"Retry-After": str(limits.RETRY_AFTER_SECONDS)}
            )
        await server.slots.acquire()
        # Never taken back: a call that failed, or that nobody waited for, may still have been billed.
        recent.calls += 1

        def finished(done: "asyncio.Task[_Ended[MemoryAnswer]]") -> None:
            # Added before any request waits on the task, so it runs before any of them resumes.
            server.slots.release()
            server.running.discard(done)
            entry.task = None
            if done.cancelled():
                return
            ended = done.result()
            result = ended.result
            if result is not None and result.success:
                entry.saved = result
            if timed_out:
                _log_call(server, request_id, request, 504, question, result, ended.bug, late=True)

        work = _contained(
            server.log,
            lambda: answer_without_rfcs(question, config_dir=server.config_dir, model=server.memory_model),
            question,
        )
        task = asyncio.ensure_future(run_in_threadpool(work))
        entry.task = task
        server.running.add(task)
        task.add_done_callback(finished)

    try:
        # shield: one visitor's deadline doesn't cancel the call that others may be waiting for.
        await asyncio.wait_for(asyncio.shield(task), server.timeout_seconds)
    except TimeoutError:
        # The deadline only if the work is still going: it can end just as the deadline passes.
        if not task.done():
            timed_out = True
            log_request(
                server.log,
                request_id,
                request.scope,
                504,
                "timed_out",
                question=question,
                error_code="TIMED_OUT",
            )
            return memory_error_response(request_id, 504, "TIMED_OUT", TIMED_OUT)
    ended = task.result()
    if ended.bug is not None:
        # answer_without_rfcs() reports every expected failure in its result, so this is a bug.
        _log_call(server, request_id, request, 500, question, None, ended.bug)
        return memory_error_response(request_id, 500, "INTERNAL_ERROR", INTERNAL_ERROR)

    result = ended.value
    if result.success:
        if started_call:
            _log_call(server, request_id, request, 200, question, result)
        else:
            log_request(server.log, request_id, request.scope, 200, "saved", question=question)
        return memory_answer_response(request_id, query_id, result)
    failure = result.error_code or QueryErrorCode.CONFIG_INVALID
    status, message = QUERY_ERRORS[failure]
    _log_call(server, request_id, request, status, question, result, with_timings=started_call)
    return memory_error_response(request_id, status, cast(ErrorCode, failure.name), message)


def _log_call(
    server: _Server,
    request_id: str,
    request: Request,
    status: int,
    question: str,
    result: MemoryAnswer | None,
    bug: str | None = None,
    *,
    with_timings: bool = True,
    late: bool = False,
) -> None:
    """The request log's line for how a call for an answer without the RFCs ended. Only the request
    that started the call gives its timings, so that adding up the log counts each paid call once."""
    error_code = error_detail = None
    if bug is not None:
        error_code, error_detail = "INTERNAL_ERROR", bug
    elif result is not None and not result.success:
        error_code = result.error_code.name if result.error_code is not None else None
        error_detail = result.error_string
    log_request(
        server.log,
        request_id,
        request.scope,
        status,
        "answered" if result is not None and result.success else "failed",
        question=question,
        timings=result.timings if result is not None and with_timings else None,
        error_code=error_code,
        error_detail=error_detail,
        late=late,
    )


def create_app(
    config_dir: str | None = None,
    data_dir: str | None = None,
    answer_model: AnswerModel | None = None,
    timeout_seconds: float | None = None,
    max_in_flight: int | None = None,
    memory_answers: int | None = None,
    memory_model: MemoryModel | None = None,
    web_dir: str | os.PathLike[str] | None = None,
    log_questions: bool = False,
    api_docs: bool = True,
    behind_proxy: bool = False,
    region_list: RegionList | None = None,
    visitor_limits: bool = False,
) -> FastAPI:
    """Build the API's application.

    ``config_dir`` and ``data_dir`` are passed to every :func:`~rfc_qa.query.query` call, and
    ``answer_model`` too, for tests and evaluations. ``timeout_seconds`` is how long a visitor waits
    for an answer, and ``max_in_flight`` how many questions are worked on at once. Each defaults to
    the value in :mod:`rfc_qa.api.limits`.

    ``memory_answers`` is how many answers without the RFCs the application makes in its life. At
    0, the default, there's no route for them and nothing is remembered. ``memory_model`` gives
    those answers in place of the configured model, as ``answer_model`` does a question's.

    ``web_dir`` is a directory holding a built web page, served at ``/`` after every route. With
    ``None``, the default, the application serves no page.

    ``log_questions`` puts questions' text in the request log, and with it bugs' whole tracebacks
    and providers' messages as they came. It's off by default, and then the log has each question's
    length only. The application doesn't change ``ANTHROPIC_LOG``, which ``rfc-serve`` removes.

    ``api_docs`` is whether FastAPI's pages at ``/docs`` and ``/redoc`` are served, which load
    scripts from other sites. ``/openapi.json`` is served either way.

    The visitor guards are off by default. ``behind_proxy`` takes a visitor's address from the last
    entry of the request's one ``X-Forwarded-For`` header, the one a proxy such as Cloud Run appends,
    rather than from the connection. ``region_list`` answers questions only from addresses in it.
    ``visitor_limits`` limits each visitor to ``limits.VISITOR_PER_MINUTE`` questions a minute and
    ``limits.VISITOR_PER_DAY`` a day, counted when a question takes a slot.

    Raises :class:`ValueError` for a timeout that isn't a positive finite number, a cap that isn't
    a whole number from 1 to ``limits.MAX_IN_FLIGHT_LIMIT``, or ``memory_answers`` that isn't a
    whole number of 0 or more, or ``web_dir`` that doesn't exist or has no ``index.html``, as
    ``rfc-serve``'s flags do.
    """
    timeout = limits.DEFAULT_TIMEOUT_SECONDS if timeout_seconds is None else timeout_seconds
    cap = limits.DEFAULT_MAX_IN_FLIGHT if max_in_flight is None else max_in_flight
    number = isinstance(timeout, int | float) and not isinstance(timeout, bool)
    if not number or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(f"timeout_seconds must be a positive number of seconds, not {timeout!r}")
    if isinstance(cap, bool) or not isinstance(cap, int) or not 1 <= cap <= limits.MAX_IN_FLIGHT_LIMIT:
        raise ValueError(
            f"max_in_flight must be a whole number from 1 to {limits.MAX_IN_FLIGHT_LIMIT}, not {cap!r}"
        )
    allowed = limits.DEFAULT_MEMORY_ANSWERS if memory_answers is None else memory_answers
    if isinstance(allowed, bool) or not isinstance(allowed, int) or allowed < 0:
        raise ValueError(f"memory_answers must be a whole number of 0 or more, not {allowed!r}")
    page_dir = None if web_dir is None else check_page_dir(web_dir)
    recent = RecentAnswers(allowed) if allowed else None
    server = _Server(
        config_dir=config_dir,
        data_dir=data_dir,
        answer_model=answer_model,
        timeout_seconds=float(timeout),
        slots=asyncio.Semaphore(cap),
        log=LogSettings(questions=log_questions, compares=recent is not None),
        memory_model=memory_model,
        behind_proxy=behind_proxy,
        region_list=region_list,
        visitor_limits=VisitorLimits() if visitor_limits else None,
    )
    app = FastAPI(
        title="rfc-qa",
        summary="Answers questions from the indexed RFCs, with the sections they come from.",
        # None and not left out, which would keep both pages on.
        docs_url="/docs" if api_docs else None,
        redoc_url="/redoc" if api_docs else None,
    )
    app.add_middleware(BodyCap, log=server.log)
    # Added last, so it's outermost and catches the other middleware's bugs too.
    app.add_middleware(ContainBugs, log=server.log)

    async def malformed(request: Request, exc: Exception) -> JSONResponse:
        request_id = new_request_id()
        log_request(
            server.log, request_id, request.scope, 400, "failed", question=None, error_code="INVALID_QUERY"
        )
        return error_response(request_id, 400, "INVALID_QUERY", MALFORMED_REQUEST)

    async def routing_error(request: Request, exc: Exception) -> Response:
        """A route or method the API doesn't have: under /api, the error body with an ID."""
        assert isinstance(exc, StarletteHTTPException)
        known = ROUTING_ERRORS.get(exc.status_code)
        if not request.scope["path"].startswith("/api/") or known is None:
            return await http_exception_handler(request, exc)
        code, message = known
        request_id = new_request_id()
        log_request(
            server.log, request_id, request.scope, exc.status_code, "failed", question=None, error_code=code
        )
        return error_response(request_id, exc.status_code, code, message, **(exc.headers or {}))

    app.add_exception_handler(RequestValidationError, malformed)
    app.add_exception_handler(StarletteHTTPException, routing_error)

    errors: dict[int | str, dict[str, Any]] = {
        status: {"model": ErrorBody} for status in (400, 403, 429, 500, 502, 503, 504)
    }

    @app.post(QUERY_ROUTE, response_model=AnswerBody, responses=errors)
    async def ask(body: Question, request: Request) -> JSONResponse:
        """Answer a question from the indexed RFCs."""
        request_id = new_request_id()
        question = body.question
        reason = invalid_reason(question)
        if reason is not None:
            log_request(
                server.log,
                request_id,
                request.scope,
                400,
                "failed",
                question=question,
                error_code="INVALID_QUERY",
            )
            return error_response(request_id, 400, "INVALID_QUERY", reason)
        address = visitor_address(request.scope, server.behind_proxy)
        refusal = _refused(server, request_id, request.scope, address, question)
        if refusal is not None:
            return refusal
        # The limit before BUSY, so that a question turned away as BUSY isn't counted.
        wait = None if server.visitor_limits is None else server.visitor_limits.retry_after(address)
        if wait is not None:
            log_request(
                server.log,
                request_id,
                request.scope,
                429,
                "limited",
                question=question,
                error_code="RATE_LIMITED",
            )
            return error_response(request_id, 429, "RATE_LIMITED", RATE_LIMITED, **{"Retry-After": str(wait)})
        if server.slots.locked():
            log_request(
                server.log, request_id, request.scope, 503, "busy", question=question, error_code="BUSY"
            )
            return error_response(
                request_id, 503, "BUSY", BUSY, **{"Retry-After": str(limits.RETRY_AFTER_SECONDS)}
            )
        # Counted as it takes the slot, whatever comes of it: a failed or late call may still be billed.
        # The slot is free, so this doesn't wait. Nothing runs between the checks and taking it.
        if server.visitor_limits is not None:
            server.visitor_limits.count(address)
        await server.slots.acquire()
        timed_out = False

        def finished(task: "asyncio.Task[_Ended[QueryResponse]]") -> None:
            # The slot is held until the thread finishes, not until the visitor stops waiting.
            server.slots.release()
            server.running.discard(task)
            if timed_out and not task.cancelled():
                ended = task.result()
                if ended.bug is None:
                    late = ended.value
                    log_request(
                        server.log,
                        request_id,
                        request.scope,
                        504,
                        outcome(late),
                        question=question,
                        response=late,
                        late=True,
                    )
                else:
                    log_bug(
                        server.log, request_id, request.scope, 504, ended.bug, question=question, late=True
                    )

        work = _contained(
            server.log,
            lambda: query(
                question,
                config_dir=server.config_dir,
                data_dir=server.data_dir,
                answer_model=server.answer_model,
            ),
            question,
        )
        task = asyncio.ensure_future(run_in_threadpool(work))
        server.running.add(task)
        task.add_done_callback(finished)
        try:
            # shield: the deadline stops the waiting, not the work, which can't be cancelled.
            await asyncio.wait_for(asyncio.shield(task), server.timeout_seconds)
        except TimeoutError:
            # The deadline only if the work is still going: it can end just as the deadline passes.
            if not task.done():
                timed_out = True
                log_request(
                    server.log,
                    request_id,
                    request.scope,
                    504,
                    "timed_out",
                    question=question,
                    error_code="TIMED_OUT",
                )
                return error_response(request_id, 504, "TIMED_OUT", TIMED_OUT)
        ended = task.result()
        if ended.bug is not None:
            # query() reports every expected failure in its response, so this is a bug.
            log_bug(server.log, request_id, request.scope, 500, ended.bug, question=question)
            return error_response(request_id, 500, "INTERNAL_ERROR", INTERNAL_ERROR)

        response = ended.value
        if response.success:
            log_request(
                server.log,
                request_id,
                request.scope,
                200,
                outcome(response),
                question=question,
                response=response,
            )
            # Only here, so that a declined answer, a failure or a late answer is never remembered.
            without_rfcs_url = None
            if recent is not None and response.found:
                recent.remember(request_id, question)
                without_rfcs_url = memory_path(request_id)
            return answer_response(request_id, response, without_rfcs_url)
        code = response.error_code or QueryErrorCode.CONFIG_INVALID
        status, message = QUERY_ERRORS[code]
        log_request(
            server.log, request_id, request.scope, status, "failed", question=question, response=response
        )
        return error_response(request_id, status, cast(ErrorCode, code.name), message)

    if recent is not None:
        memory_errors: dict[int | str, dict[str, Any]] = {
            status: {"model": MemoryErrorBody} for status in (400, 403, 404, 500, 502, 503, 504)
        }

        @app.post(MEMORY_ROUTE, response_model=MemoryAnswerBody, responses=memory_errors)
        async def ask_without_rfcs(query_id: str, request: Request) -> JSONResponse:
            """Answer an earlier found answer's question from the model's memory alone, for information.

            Takes no body: the question is the one the server remembers under the answer's ID. Each
            new call may be paid, and counts toward the server's limit."""
            return await _compare(server, recent, query_id, request)

    @app.get(
        CORPUS_ROUTE, response_model=CorpusBody, responses={s: {"model": ErrorBody} for s in (500, 503, 504)}
    )
    async def corpus(request: Request) -> JSONResponse:
        """List the RFCs in the index the server uses. Reads the index on each request, takes no
        slot and never calls a model."""
        request_id = new_request_id()
        timed_out = False

        def read() -> list[CorpusRfcBody] | str:
            # An index that can't be read is expected, so it's returned as its message, not as a bug.
            try:
                return read_corpus(server.data_dir)
            except RfcQaError as exc:
                return str(exc)

        def finished(task: "asyncio.Task[_Ended[list[CorpusRfcBody] | str]]") -> None:
            server.running.discard(task)
            if timed_out and not task.cancelled() and (bug := task.result().bug) is not None:
                log_bug(server.log, request_id, request.scope, 504, bug, late=True)

        task = asyncio.ensure_future(run_in_threadpool(_contained(server.log, read)))
        server.running.add(task)
        task.add_done_callback(finished)
        try:
            # shield: the deadline stops the waiting; the read finishes in its thread.
            await asyncio.wait_for(asyncio.shield(task), server.timeout_seconds)
        except TimeoutError:
            if not task.done():
                timed_out = True
                log_request(
                    server.log,
                    request_id,
                    request.scope,
                    504,
                    "failed",
                    question=None,
                    error_code="TIMED_OUT",
                )
                return error_response(request_id, 504, "TIMED_OUT", TIMED_OUT)
        ended = task.result()
        if ended.bug is not None:
            log_bug(server.log, request_id, request.scope, 500, ended.bug)
            return error_response(request_id, 500, "INTERNAL_ERROR", INTERNAL_ERROR)
        rfcs = ended.value
        if isinstance(rfcs, str):
            status, message = QUERY_ERRORS[QueryErrorCode.INDEX_UNAVAILABLE]
            log_request(
                server.log,
                request_id,
                request.scope,
                status,
                "failed",
                question=None,
                error_code="INDEX_UNAVAILABLE",
                error_detail=rfcs,
            )
            return error_response(request_id, status, "INDEX_UNAVAILABLE", message)
        log_request(server.log, request_id, request.scope, 200, "listed", question=None)
        body = CorpusBody(id=request_id, rfcs=rfcs)
        return JSONResponse(body.model_dump(), headers={"X-Request-ID": request_id})

    @app.get("/health")
    async def health() -> dict[str, str]:
        """The process is up. Checks nothing else, and never needs a worker thread."""
        return {"status": "ok"}

    @app.get("/ready", response_model=Readiness, responses={503: {"model": Readiness}})
    async def ready(request: Request) -> JSONResponse:
        """Whether the server can answer a question now. Never calls a paid provider, and answers
        within the same deadline as a question."""
        # One check at a time: a probe that comes while one runs waits for it, rather than taking
        # another worker thread that a hung dependency could keep.
        request_id = new_request_id()
        timed_out = False
        if server.readiness is None or server.readiness.done():
            results: dict[str, str] = {}

            def finished(task: "asyncio.Task[_Ended[None]]") -> None:
                server.running.discard(task)
                # The bug's one line, however many probes share the checks. It's the line of the probe
                # that started them, and late when that one had already had its 503.
                if not task.cancelled() and (bug := task.result().bug) is not None:
                    status = 503 if timed_out else 500
                    log_bug(server.log, request_id, request.scope, status, bug, late=timed_out)

            work = _contained(server.log, lambda: _readiness(server, results))
            server.readiness = asyncio.ensure_future(run_in_threadpool(work))
            server.readiness_results = results
            server.running.add(server.readiness)
            server.readiness.add_done_callback(finished)
        task, results = server.readiness, server.readiness_results
        try:
            # shield: a check that hangs, such as Ollama's, keeps its thread until its own timeout.
            await asyncio.wait_for(asyncio.shield(task), server.timeout_seconds)
        except TimeoutError:
            if not task.done():
                timed_out = True
                logger.warning("Not ready: the checks took longer than %g s", server.timeout_seconds)
        if not timed_out and task.result().bug is not None:
            return bug_response(request_id, request.scope)
        done = dict(results)
        checks = {name: done.get(name, "timed_out") for name in READINESS_CHECKS}
        # Sampled after the checks, which can take most of the deadline.
        checks["capacity"] = "busy" if server.slots.locked() else "ok"
        all_ok = all(value == "ok" for value in checks.values())
        guards = Guards(
            behind_proxy=server.behind_proxy,
            region_check=server.region_list is not None,
            visitor_limits=server.visitor_limits is not None,
        )
        body = Readiness(ready=all_ok, checks=checks, guards=guards)
        return JSONResponse(body.model_dump(), status_code=200 if all_ok else 503)

    if page_dir is not None:
        # Last, so that every route above, and FastAPI's own, answers before the page.
        app.router.routes.append(page_mount(page_dir))
    return app
