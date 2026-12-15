"""The FastAPI application: ``POST /api/query``, ``/healthz`` and ``/readyz``.

Every question is answered by :func:`rfc_qa.query.query`, unchanged, in a worker thread, so that one
visitor's wait for a model never holds up another's. A question waits at most ``timeout_seconds``
for its answer, and at most ``max_in_flight`` questions are worked on at once; a question past the
cap is turned away at once. A thread can't be cancelled, so a question that times out keeps its
slot until its thread finishes.

A response never carries ``query()``'s detailed failure message, which can name paths,
configuration and a provider's reply. The visitor gets the error code's name and a fixed message,
and the request log keeps the detail under the request's ID.
"""

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StrictStr
from starlette.concurrency import run_in_threadpool

from rfc_qa import embedding, paths
from rfc_qa.api import limits
from rfc_qa.errors import ConfigError, RfcQaError
from rfc_qa.generation.answer_generator import AnswerModel
from rfc_qa.query import (
    OLLAMA,
    QueryConfig,
    QueryErrorCode,
    QueryResponse,
    Timings,
    configured_model,
    load_query_config,
    query,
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
]

EMPTY_QUESTION = "The question is empty."
QUESTION_TOO_LONG = f"The question is longer than {limits.QUESTION_MAX_CHARS} characters."
MALFORMED_REQUEST = "The request must be a JSON object with a question string."
TIMED_OUT = "The answer took too long. Try again later."
BUSY = "The server is busy. Try again in a moment."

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
    """An RFC section the answer was drawn from."""

    chunk_id: str
    rfc_number: int
    rfc_title: str
    section_number: str
    section_title: str


class TimingsBody(BaseModel):
    """Where the question's time went, and its tokens. A figure that wasn't measured is null."""

    total_ms: int
    retrieval_ms: int | None
    generation_ms: int | None
    prompt_tokens: int | None
    answer_tokens: int | None


class AnswerBody(BaseModel):
    """An answer, or a question the indexed RFCs don't answer (``found`` false)."""

    id: str
    found: bool
    answer: str
    citations: list[CitationBody]
    timings: TimingsBody


class ErrorDetail(BaseModel):
    code: ErrorCode
    message: str


class ErrorBody(BaseModel):
    """A failure: the request's ID, the error code's name and a fixed message for it."""

    id: str
    error: ErrorDetail


class Readiness(BaseModel):
    """Whether the server can answer now, and each check's result: ``ok`` or a fixed word."""

    ready: bool
    checks: dict[str, str]


@dataclass
class _Server:
    """What every request shares: the settings, the slots and the questions still running."""

    config_dir: str | None
    data_dir: str | None
    answer_model: AnswerModel | None
    timeout_seconds: float
    slots: asyncio.Semaphore
    # Work that outlived its request but is still running, kept so its tasks aren't garbage collected.
    running: set["asyncio.Task[Any]"] = field(default_factory=set)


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
    request_id: str,
    request: Request,
    status: int,
    outcome: str,
    *,
    question: str | None,
    response: QueryResponse | None = None,
    error_code: str | None = None,
    late: bool = False,
) -> None:
    """Write the request log's line for one request, as one JSON object."""
    if response is not None and not response.success and response.error_code is not None:
        error_code = response.error_code.name
    line = {
        "id": request_id,
        "method": request.method,
        "path": request.url.path,
        "status": status,
        "outcome": outcome,
        "late": late,
        "error_code": error_code,
        "error_detail": response.error_string if response is not None else None,
        "answer_rejected": response.answer_rejected if response is not None else False,
        "question": question,
        "question_chars": len(question) if question is not None else None,
        **_timing_fields(response.timings if response is not None else None),
    }
    request_logger.info("%s", json.dumps(line, ensure_ascii=False))


def error_response(
    request_id: str, status: int, code: ErrorCode, message: str, **headers: str
) -> JSONResponse:
    body = ErrorBody(id=request_id, error=ErrorDetail(code=code, message=message))
    return JSONResponse(
        body.model_dump(), status_code=status, headers={"X-Request-ID": request_id, **headers}
    )


def answer_response(request_id: str, response: QueryResponse) -> JSONResponse:
    timings = response.timings or Timings(total_ms=0)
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
            )
            for c in response.citations
        ],
        timings=TimingsBody(
            total_ms=timings.total_ms,
            retrieval_ms=timings.retrieval_ms,
            generation_ms=timings.generation_ms,
            prompt_tokens=timings.prompt_tokens,
            answer_tokens=timings.answer_tokens,
        ),
    )
    return JSONResponse(body.model_dump(), headers={"X-Request-ID": request_id})


def invalid_reason(question: str) -> str | None:
    """The fixed message for a question the API turns away, or ``None`` when it's acceptable."""
    if not question.strip():
        return EMPTY_QUESTION
    if len(question) > limits.QUESTION_MAX_CHARS:
        return QUESTION_TOO_LONG
    return None


READINESS_CHECKS = ("index", "embedding_model", "answer_model")


def _readiness(server: _Server, checks: dict[str, str]) -> None:
    """Run the index, embedding model and answer model checks, writing each one's result into
    ``checks`` as soon as it's known, so that a deadline can report which checks never finished.
    Never calls a paid provider."""
    index_path = paths.resolve_data_dir(server.data_dir, explicit_source="data_dir argument").file(
        paths.INDEX_FILE
    )
    index: IndexEmbedding | None = None
    try:
        index = retriever.index_embedding(index_path)
        if int(keyword_index.read_metadata(index_path).get("max_chunk_chars", "0") or 0) <= 0:
            raise RfcQaError(f"The index at {index_path!r} doesn't record a usable max_chunk_chars.")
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

    if server.answer_model is not None:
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


def create_app(
    config_dir: str | None = None,
    data_dir: str | None = None,
    answer_model: AnswerModel | None = None,
    timeout_seconds: float | None = None,
    max_in_flight: int | None = None,
) -> FastAPI:
    """Build the API's application.

    ``config_dir`` and ``data_dir`` are passed to every :func:`~rfc_qa.query.query` call, and
    ``answer_model`` too, for tests and evaluations. ``timeout_seconds`` is how long a visitor waits
    for an answer, and ``max_in_flight`` how many questions are worked on at once. Each defaults to
    the value in :mod:`rfc_qa.api.limits`.
    """
    server = _Server(
        config_dir=config_dir,
        data_dir=data_dir,
        answer_model=answer_model,
        timeout_seconds=limits.DEFAULT_TIMEOUT_SECONDS if timeout_seconds is None else timeout_seconds,
        slots=asyncio.Semaphore(limits.DEFAULT_MAX_IN_FLIGHT if max_in_flight is None else max_in_flight),
    )
    app = FastAPI(
        title="rfc-qa",
        summary="Answers questions from the indexed RFCs, with the sections they come from.",
    )

    async def malformed(request: Request, exc: Exception) -> JSONResponse:
        request_id = new_request_id()
        log_request(request_id, request, 400, "failed", question=None, error_code="INVALID_QUERY")
        return error_response(request_id, 400, "INVALID_QUERY", MALFORMED_REQUEST)

    app.add_exception_handler(RequestValidationError, malformed)

    errors: dict[int | str, dict[str, Any]] = {
        status: {"model": ErrorBody} for status in (400, 500, 502, 503, 504)
    }

    @app.post("/api/query", response_model=AnswerBody, responses=errors)
    async def ask(body: Question, request: Request) -> JSONResponse:
        """Answer a question from the indexed RFCs."""
        request_id = new_request_id()
        question = body.question
        reason = invalid_reason(question)
        if reason is not None:
            log_request(request_id, request, 400, "failed", question=question, error_code="INVALID_QUERY")
            return error_response(request_id, 400, "INVALID_QUERY", reason)
        if server.slots.locked():
            log_request(request_id, request, 503, "busy", question=question, error_code="BUSY")
            return error_response(
                request_id, 503, "BUSY", BUSY, **{"Retry-After": str(limits.RETRY_AFTER_SECONDS)}
            )
        # The slot is free, so this doesn't wait. Nothing runs between the check and taking it.
        await server.slots.acquire()
        timed_out = False

        def finished(task: "asyncio.Task[QueryResponse]") -> None:
            # The slot is held until the thread finishes, not until the visitor stops waiting.
            server.slots.release()
            server.running.discard(task)
            if timed_out and not task.cancelled():
                exc = task.exception()
                if exc is None:
                    late = task.result()
                    log_request(
                        request_id, request, 504, outcome(late), question=question, response=late, late=True
                    )
                else:
                    logger.error("A timed-out question failed later: %r", exc)

        task = asyncio.ensure_future(
            run_in_threadpool(
                query,
                question,
                config_dir=server.config_dir,
                data_dir=server.data_dir,
                answer_model=server.answer_model,
            )
        )
        server.running.add(task)
        task.add_done_callback(finished)
        try:
            # shield: the deadline stops the waiting, not the work, which can't be cancelled.
            response = await asyncio.wait_for(asyncio.shield(task), server.timeout_seconds)
        except TimeoutError:
            timed_out = True
            log_request(request_id, request, 504, "timed_out", question=question, error_code="TIMED_OUT")
            return error_response(request_id, 504, "TIMED_OUT", TIMED_OUT)

        if response.success:
            log_request(request_id, request, 200, outcome(response), question=question, response=response)
            return answer_response(request_id, response)
        code = response.error_code or QueryErrorCode.CONFIG_INVALID
        status, message = QUERY_ERRORS[code]
        log_request(request_id, request, status, "failed", question=question, response=response)
        return error_response(request_id, status, cast(ErrorCode, code.name), message)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        """The process is up. Checks nothing else, and never needs a worker thread."""
        return {"status": "ok"}

    @app.get("/readyz", response_model=Readiness, responses={503: {"model": Readiness}})
    async def readyz() -> JSONResponse:
        """Whether the server can answer a question now. Never calls a paid provider, and answers
        within the same deadline as a question."""
        capacity = "busy" if server.slots.locked() else "ok"
        finished: dict[str, str] = {}
        task = asyncio.ensure_future(run_in_threadpool(_readiness, server, finished))
        server.running.add(task)
        task.add_done_callback(server.running.discard)
        try:
            # shield: a check that hangs, such as Ollama's, keeps its thread until its own timeout.
            await asyncio.wait_for(asyncio.shield(task), server.timeout_seconds)
        except TimeoutError:
            logger.warning("Not ready: the checks took longer than %g s", server.timeout_seconds)
        done = dict(finished)
        checks = {name: done.get(name, "timed_out") for name in READINESS_CHECKS}
        checks["capacity"] = capacity
        ready = all(value == "ok" for value in checks.values())
        body = Readiness(ready=ready, checks=checks)
        return JSONResponse(body.model_dump(), status_code=200 if ready else 503)

    return app
