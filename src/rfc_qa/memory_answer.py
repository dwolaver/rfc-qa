"""An answer to a question without the RFCs, from the configured model's memory alone.

It shows, for information, what the same model says without this system: no system prompt, no
passages and no answer schema, only the question. It has no sources, nothing checks it, and it may
be wrong. It never reads the index and shares no step with a query's retrieval, prompt or citation
check, so :func:`rfc_qa.query.query` is the same with or without it.
"""

import logging
import time
from dataclasses import dataclass

from rfc_qa import paths
from rfc_qa.errors import ConfigError, ModelResponseError, ModelUnavailableError
from rfc_qa.generation.answer_generator import MemoryModel
from rfc_qa.query import (
    COLD_START_THRESHOLD_MS,
    QueryErrorCode,
    Timings,
    configured_model,
    load_query_config,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MemoryAnswer:
    """The result of :func:`answer_without_rfcs`.

    ``answer`` is the model's text, and ``cut_off`` whether it was stopped at the answer limit. On
    failure ``answer`` is ``None``, and ``error_code`` and ``error_string`` say what went wrong.
    """

    success: bool
    answer: str | None = None
    cut_off: bool = False
    timings: Timings | None = None
    error_string: str | None = None
    error_code: QueryErrorCode | None = None


def answer_without_rfcs(
    question: str, *, config_dir: str | None = None, model: MemoryModel | None = None
) -> MemoryAnswer:
    """Ask the configured model ``question`` alone, as given, with no RFCs.

    The query configuration is chosen and read as :func:`rfc_qa.query.query` does, on every call, and
    gives the provider, the model and the answer limit. The index isn't read. With Anthropic, each
    call is a paid one. ``model`` answers in place of the configured model, which then needs no key.

    Expected failures are returned in the result, with the query's error codes. A question that
    isn't a ``str`` raises :class:`TypeError`.
    """
    if not isinstance(question, str):
        raise TypeError(f"Question must be a str, got {type(question).__name__}.")
    if not question.strip():
        return MemoryAnswer(
            success=False,
            error_code=QueryErrorCode.INVALID_QUERY,
            error_string="Question must be a non-empty string with at least one non-whitespace token.",
        )
    try:
        directory = paths.resolve_config_dir(config_dir, explicit_source="config_dir argument")
        config = load_query_config(directory.file(paths.QUERY_CONFIG_FILE))
    except ConfigError as exc:
        return MemoryAnswer(success=False, error_code=QueryErrorCode.CONFIG_INVALID, error_string=str(exc))

    start = time.perf_counter()

    def failure(code: QueryErrorCode, message: str) -> MemoryAnswer:
        timings = Timings(total_ms=round((time.perf_counter() - start) * 1000))
        return MemoryAnswer(success=False, error_code=code, error_string=message, timings=timings)

    try:
        step = configured_model(config) if model is None else model
        logger.debug("Asking model %s without the RFCs", step.description)
        reply = step.answer_plain(question, config.model.max_answer_tokens)
    except ConfigError as exc:
        return failure(QueryErrorCode.CONFIG_INVALID, str(exc))
    except ModelUnavailableError as exc:
        return failure(QueryErrorCode.MODEL_UNAVAILABLE, str(exc))
    except ModelResponseError as exc:
        return failure(QueryErrorCode.MODEL_INVALID_RESPONSE, str(exc))

    text = reply.text.strip()
    if not text:
        # The package's models refuse this themselves; a supplied one might not.
        return failure(QueryErrorCode.MODEL_INVALID_RESPONSE, "The model's reply has no text.")
    timings = Timings(
        total_ms=round((time.perf_counter() - start) * 1000),
        model_load_ms=reply.model_load_ms,
        generation_ms=reply.generation_ms,
        prompt_tokens=reply.prompt_tokens,
        answer_tokens=reply.answer_tokens,
        cold_start=reply.model_load_ms is not None and reply.model_load_ms >= COLD_START_THRESHOLD_MS,
    )
    logger.debug(
        "Model reported %s prompt tokens and %s answer tokens", reply.prompt_tokens, reply.answer_tokens
    )
    logger.info(
        "The model answered without the RFCs in %d ms%s",
        timings.total_ms,
        ", cut off" if reply.cut_off else "",
    )
    return MemoryAnswer(success=True, answer=text, cut_off=reply.cut_off, timings=timings)
