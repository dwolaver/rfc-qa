"""Top-level query interface for rfc-qa.

This is the service's main entry point. ``query`` is the programmatic API, and ``main`` is a thin
console wrapper. A query retrieves RFC passages from the index, asks the configured model, Claude
through Anthropic's API or a local Ollama model, to answer from them, and returns the answer with
checked citations and timings.
"""

import argparse
import logging
import math
import os
import re
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from rfc_qa import paths
from rfc_qa.chunk import Chunk
from rfc_qa.cli import add_verbose_argument, configure_logging, report_error
from rfc_qa.embedding import EmbeddingService
from rfc_qa.errors import (
    ConfigError,
    IndexUnavailableError,
    ModelResponseError,
    ModelUnavailableError,
    RfcQaError,
)
from rfc_qa.generation.answer_generator import (
    NOT_FOUND_ANSWER,
    AnswerModel,
    GenerationResult,
    ModelSettings,
    OllamaModel,
    generate_answer,
)
from rfc_qa.generation.anthropic_model import (
    ANTHROPIC_API_KEY_ENV,
    EFFORTS,
    AnthropicModel,
    AnthropicSettings,
)
from rfc_qa.retrieval import retriever
from rfc_qa.retrieval.keyword_index import obsolete_rfcs, read_metadata

logger = logging.getLogger(__name__)

# When set and not empty, replaces the configured ollama.base_url.
OLLAMA_BASE_URL_ENV = "OLLAMA_BASE_URL"

# The answer providers llm.provider may name.
ANTHROPIC = "anthropic"
OLLAMA = "ollama"
PROVIDERS = (ANTHROPIC, OLLAMA)

# Tokens reserved for the instructions, passage labels and the question.
PROMPT_ALLOWANCE_TOKENS = 512

# Where a citation's link points. Only a section number of one of these two shapes becomes a
# fragment, so nothing else from the index reaches a URL. [0-9] because \d matches any script's digits.
_RFC_PAGE = "https://www.rfc-editor.org/rfc/rfc{:d}.html"
_NUMBERED_SECTION = re.compile(r"[0-9]+(\.[0-9]+)*")
_APPENDIX = re.compile(r"[A-Z](\.[0-9]+)*")

# A model load at least this long means Ollama had to load the model for this query.
COLD_START_THRESHOLD_MS = 500


class QueryErrorCode(IntEnum):
    """Enumerated failure kinds carried by a :class:`QueryResponse`.

    Values may be renumbered until the first release. After that, a removed value is retired and not
    reused.
    """

    INVALID_QUERY = 1
    INDEX_UNAVAILABLE = 2
    MODEL_UNAVAILABLE = 3
    MODEL_INVALID_RESPONSE = 4
    CONFIG_INVALID = 5


@dataclass(frozen=True)
class Citation:
    """An RFC section an answer was drawn from.

    ``url`` links to the section, as :func:`citation_url` works out. ``obsolete`` is whether the
    index records another RFC in the corpus that obsoletes this one, whether or not the question
    named it.
    """

    chunk_id: str
    rfc_number: int
    rfc_title: str
    section_number: str
    section_title: str
    url: str
    obsolete: bool


@dataclass(frozen=True)
class Timings:
    """Where a query's time went. Model fields are ``None`` when the model wasn't called."""

    total_ms: int
    retrieval_ms: int | None = None
    model_load_ms: int | None = None
    generation_ms: int | None = None
    prompt_tokens: int | None = None
    answer_tokens: int | None = None
    cold_start: bool = False


@dataclass
class QueryResponse:
    """Structured result of a query.

    ``found`` is ``None`` on failure. On success it says whether the indexed RFCs answered the
    question, and ``citations`` is non-empty only when they did. ``answer_rejected`` is true when the
    response is not found because the model's answer was rejected: it said it found an answer, but
    no citation named a passage it was sent, or the answer was blank. It is false otherwise,
    including on failure.
    """

    success: bool
    answer: str | None = None
    found: bool | None = None
    citations: list[Citation] = field(default_factory=list)
    timings: Timings | None = None
    error_string: str | None = None
    error_code: QueryErrorCode | None = None
    answer_rejected: bool = False


@dataclass(frozen=True)
class OllamaService:
    """``[ollama]``: the Ollama that embeds each question, and answers when the provider is Ollama."""

    base_url: str
    timeout_seconds: float


@dataclass(frozen=True)
class PromptBudget:
    """The active provider's characters per token, the limit the prompt must fit in, and its setting."""

    chars_per_token: float
    limit: int
    setting: str


@dataclass(frozen=True)
class QueryConfig:
    retrieval_limit: int
    # "anthropic" or "ollama": which of the two models below answers.
    provider: str
    ollama: OllamaService
    # The Ollama answer model, from [llm.ollama], with [ollama]'s address and timeout. Its
    # max_answer_tokens, from [llm], is the answer limit for either provider.
    model: ModelSettings
    # [llm.ollama]'s characters per token, measured for its tokenizer on this corpus.
    ollama_chars_per_token: float
    anthropic: AnthropicSettings

    @property
    def embedding_service(self) -> EmbeddingService:
        """The Ollama that embeds each question."""
        return EmbeddingService(self.ollama.base_url, self.ollama.timeout_seconds)

    @property
    def prompt_budget(self) -> PromptBudget:
        """The active provider's ratio and limit."""
        if self.provider == ANTHROPIC:
            return PromptBudget(
                self.anthropic.chars_per_token,
                self.anthropic.max_prompt_tokens,
                "llm.anthropic.max_prompt_tokens",
            )
        return PromptBudget(self.ollama_chars_per_token, self.model.num_ctx, "llm.ollama.num_ctx")


def _positive_integer(value: object, name: str) -> int:
    # bool is a subclass of int but is not a valid value here.
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigError(f"Config {name} must be a positive integer, got {value!r}.")
    return value


def _positive_number(value: object, name: str) -> float:
    # nan and inf pass a plain "> 0" test, so finiteness is checked too.
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ConfigError(f"Config {name} must be a positive finite number, got {value!r}.")
    return value


def _non_empty_string(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"Config {name} must be a non-empty string, got {value!r}.")
    return value


def _section(data: Mapping[str, Any], name: str, shown: str | None = None) -> dict[str, Any]:
    section = data.get(name)
    if not isinstance(section, dict):
        raise ConfigError(f"Config {shown or name} must be an object, got {section!r}.")
    return section


def _one_of(value: object, allowed: Sequence[str], name: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ConfigError(f"Config {name} must be one of {', '.join(allowed)}, got {value!r}.")
    return value


def load_query_config(path: paths.ConfigFile) -> QueryConfig:
    """Return the validated configuration, raising :class:`~rfc_qa.errors.ConfigError` if it's invalid.

    Both providers' sections are checked whichever ``llm.provider`` names, so that switching is one
    line. ``OLLAMA_BASE_URL``, when set and not empty, replaces ``ollama.base_url``. The file must
    still give a valid ``ollama.base_url``, so that it stays complete on its own.
    """
    data = paths.read_toml(path)
    retrieval = _section(data, "retrieval")
    ollama = _section(data, "ollama")
    llm = _section(data, "llm")
    anthropic = _section(llm, "anthropic", "llm.anthropic")
    local = _section(llm, "ollama", "llm.ollama")

    base_url = _non_empty_string(ollama.get("base_url"), "ollama.base_url")
    service = OllamaService(
        base_url=os.environ.get(OLLAMA_BASE_URL_ENV) or base_url,
        timeout_seconds=_positive_number(ollama.get("timeout_seconds"), "ollama.timeout_seconds"),
    )
    provider = _one_of(llm.get("provider"), PROVIDERS, "llm.provider")
    max_answer_tokens = _positive_integer(llm.get("max_answer_tokens"), "llm.max_answer_tokens")
    return QueryConfig(
        retrieval_limit=_positive_integer(retrieval.get("limit"), "retrieval.limit"),
        provider=provider,
        ollama=service,
        model=ModelSettings(
            model=_non_empty_string(local.get("model"), "llm.ollama.model"),
            base_url=service.base_url,
            num_ctx=_positive_integer(local.get("num_ctx"), "llm.ollama.num_ctx"),
            max_answer_tokens=max_answer_tokens,
            timeout_seconds=service.timeout_seconds,
        ),
        ollama_chars_per_token=_positive_number(local.get("chars_per_token"), "llm.ollama.chars_per_token"),
        anthropic=AnthropicSettings(
            model=_non_empty_string(anthropic.get("model"), "llm.anthropic.model"),
            effort=_one_of(anthropic.get("effort"), EFFORTS, "llm.anthropic.effort"),
            timeout_seconds=_positive_number(
                anthropic.get("timeout_seconds"), "llm.anthropic.timeout_seconds"
            ),
            deadline_seconds=_positive_number(
                anthropic.get("deadline_seconds"), "llm.anthropic.deadline_seconds"
            ),
            chars_per_token=_positive_number(
                anthropic.get("chars_per_token"), "llm.anthropic.chars_per_token"
            ),
            max_prompt_tokens=_positive_integer(
                anthropic.get("max_prompt_tokens"), "llm.anthropic.max_prompt_tokens"
            ),
        ),
    )


def configured_model(
    config: QueryConfig, environ: Mapping[str, str] | None = None
) -> AnthropicModel | OllamaModel:
    """The configured provider's model step, which can answer a query and, through
    :mod:`rfc_qa.memory_answer`, answer without the RFCs. Sends nothing.

    Raises :class:`~rfc_qa.errors.ConfigError` when the provider is Anthropic and ``ANTHROPIC_API_KEY``
    isn't set.
    """
    if config.provider == OLLAMA:
        return OllamaModel(config.model)
    env = os.environ if environ is None else environ
    api_key = env.get(ANTHROPIC_API_KEY_ENV)
    if not api_key:
        raise ConfigError(
            f"Set {ANTHROPIC_API_KEY_ENV} to your Anthropic API key: the query configuration's "
            f'llm.provider is "{ANTHROPIC}". Set it to "{OLLAMA}" to answer with a local model instead.'
        )
    return AnthropicModel(config.anthropic, api_key)


def _elapsed_ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


class _Clock:
    """Wall-clock timings for one query, combined with the model's own durations."""

    def __init__(self) -> None:
        self.start = time.perf_counter()
        self.retrieval_ms: int | None = None

    def timings(self, generation: GenerationResult | None = None) -> Timings:
        if generation is None:
            return Timings(_elapsed_ms(self.start), self.retrieval_ms)
        load_ms = generation.model_load_ms
        return Timings(
            total_ms=_elapsed_ms(self.start),
            retrieval_ms=self.retrieval_ms,
            model_load_ms=load_ms,
            generation_ms=generation.generation_ms,
            prompt_tokens=generation.prompt_tokens,
            answer_tokens=generation.answer_tokens,
            cold_start=load_ms is not None and load_ms >= COLD_START_THRESHOLD_MS,
        )


def _failure(code: QueryErrorCode, message: str, timings: Timings | None = None) -> QueryResponse:
    return QueryResponse(success=False, error_code=code, error_string=message, timings=timings)


def _not_found(timings: Timings, *, answer_rejected: bool = False) -> QueryResponse:
    return QueryResponse(
        success=True, answer=NOT_FOUND_ANSWER, found=False, timings=timings, answer_rejected=answer_rejected
    )


def _max_chunk_chars(index_path: str) -> int:
    """Return the most characters a chunk in the index may hold, raising if it doesn't record a usable
    value. Every index since v0.1.0 records it; a token target an older index also records is ignored."""
    value = read_metadata(index_path).get("max_chunk_chars")
    try:
        chars = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        chars = 0
    if chars <= 0:
        raise IndexUnavailableError(
            f"The index at {index_path!r} doesn't record a usable max_chunk_chars. "
            "Rebuild it with `rfc-ingest`."
        )
    return chars


def passage_tokens(max_chunk_chars: int, chars_per_token: float) -> int:
    """The tokens counted for the longest passage: its characters divided by the answer model's ratio,
    rounded up."""
    return math.ceil(max_chunk_chars / chars_per_token)


def budget_error(config: QueryConfig, max_chunk_chars: int) -> str | None:
    """Why ``config`` doesn't fit its prompt budget with an index of ``max_chunk_chars``-character
    chunks, or ``None`` when it does. ``query()`` fails with ``CONFIG_INVALID`` when it doesn't."""
    budget = config.prompt_budget
    chunk_tokens = passage_tokens(max_chunk_chars, budget.chars_per_token)
    needed = config.retrieval_limit * chunk_tokens + PROMPT_ALLOWANCE_TOKENS + config.model.max_answer_tokens
    logger.debug("Prompt budget: %d of %d tokens (%s)", needed, budget.limit, budget.setting)
    if needed <= budget.limit:
        return None
    return (
        f"Config doesn't fit the prompt budget: {config.retrieval_limit} passages x {chunk_tokens} tokens "
        f"+ {PROMPT_ALLOWANCE_TOKENS} for the prompt + {config.model.max_answer_tokens} for the answer is "
        f"{needed} tokens, more than {budget.setting} ({budget.limit})."
    )


def rfc_url(rfc_number: int) -> str:
    """The link to an RFC's page at the RFC Editor, worked out without the network."""
    return _RFC_PAGE.format(rfc_number)


def citation_url(rfc_number: int, section_number: str) -> str:
    """The link to a section of an RFC at the RFC Editor, worked out without the network.

    It opens at a numbered section or an appendix, and at the top of the document for any other
    section, or where an early RFC's page has no anchor for the section.
    """
    page = rfc_url(rfc_number)
    if _NUMBERED_SECTION.fullmatch(section_number):
        return f"{page}#section-{section_number}"
    if _APPENDIX.fullmatch(section_number):
        return f"{page}#appendix-{section_number}"
    return page


def _citation(chunk: Chunk, obsolete: bool) -> Citation:
    return Citation(
        chunk_id=chunk.chunk_id,
        rfc_number=chunk.rfc_number,
        rfc_title=chunk.rfc_title,
        section_number=chunk.section_number,
        section_title=chunk.section_title,
        url=citation_url(chunk.rfc_number, chunk.section_number),
        obsolete=obsolete,
    )


def _retrieve(clock: _Clock, index_path: str, user_query: str, config: QueryConfig) -> list[Chunk]:
    start = time.perf_counter()
    try:
        results = retriever.retrieve(index_path, user_query, config.retrieval_limit, config.embedding_service)
        chunks = [result.chunk for result in results]
    finally:
        clock.retrieval_ms = _elapsed_ms(start)
    logger.info("Retrieved %d passages in %d ms", len(chunks), clock.retrieval_ms)
    return chunks


def _answer(
    user_query: str, config: QueryConfig, index_path: str, answer_model: AnswerModel | None
) -> QueryResponse:
    clock = _Clock()
    try:
        budget_problem = budget_error(config, _max_chunk_chars(index_path))
        if budget_problem is not None:
            return _failure(QueryErrorCode.CONFIG_INVALID, budget_problem, clock.timings())
        # Built before retrieval, so that a missing key fails before anything is retrieved or sent.
        step = configured_model(config) if answer_model is None else answer_model
        chunks = _retrieve(clock, index_path, user_query, config)
        if not chunks:
            return _not_found(clock.timings())
        # Read before the model is called, so that a status that can't be read never costs a paid call.
        obsolete = obsolete_rfcs(index_path)
        model_start = time.perf_counter()
        generation = generate_answer(user_query, chunks, config.model, step)
    except ConfigError as exc:
        return _failure(QueryErrorCode.CONFIG_INVALID, str(exc), clock.timings())
    except IndexUnavailableError as exc:
        return _failure(QueryErrorCode.INDEX_UNAVAILABLE, str(exc), clock.timings())
    except ModelUnavailableError as exc:
        return _failure(QueryErrorCode.MODEL_UNAVAILABLE, str(exc), clock.timings())
    except ModelResponseError as exc:
        return _failure(QueryErrorCode.MODEL_INVALID_RESPONSE, str(exc), clock.timings())

    timings = clock.timings(generation)
    model_ms = _elapsed_ms(model_start)
    if generation.answer_rejected:
        logger.info(
            "The model's answer was rejected, in %d ms: it cited no passage it was sent, or was blank",
            model_ms,
        )
        return _not_found(timings, answer_rejected=True)
    if not generation.found:
        logger.info("The model found no answer in the passages, in %d ms", model_ms)
        return _not_found(timings)
    logger.info(
        "The model answered in %d ms, citing %d of %d passages", model_ms, len(generation.cited), len(chunks)
    )
    return QueryResponse(
        success=True,
        answer=generation.answer,
        found=True,
        citations=[_citation(chunk, chunk.rfc_number in obsolete) for chunk in generation.cited],
        timings=timings,
    )


def query(
    user_query: str,
    *,
    config_dir: str | None = None,
    data_dir: str | None = None,
    answer_model: AnswerModel | None = None,
) -> QueryResponse:
    """Answer a natural-language query about RFCs.

    The query configuration is read from ``config_dir`` if given, then from the directory named by
    ``RFC_QA_CONFIG_DIR``, then from the defaults installed with the package. The index is
    ``index.db`` in ``data_dir`` if given, then in the directory named by ``RFC_QA_DATA_DIR``, then in
    the user's data directory for rfc-qa, such as ``~/.local/share/rfc-qa`` on Linux.

    ``answer_model``, for programs that evaluate another model, answers in place of the configured
    model, which is then not called. Retrieval, the prompt, the answer schema, the citation
    check and the response stay the same, and its errors are reported as the configured model's are.
    The question is still embedded through the configured Ollama.

    Returns a :class:`QueryResponse`. Expected failures, such as an empty query, invalid
    configuration, a missing index or an unavailable model, are reported through the response
    rather than raised. A query that isn't a ``str`` is a bug in the caller and raises
    :class:`TypeError`.
    """
    if not isinstance(user_query, str):
        raise TypeError(f"Query must be a str, got {type(user_query).__name__}.")
    if not user_query.strip():
        return _failure(
            QueryErrorCode.INVALID_QUERY,
            "Query must be a non-empty string with at least one non-whitespace token.",
        )
    try:
        directory = paths.resolve_config_dir(config_dir, explicit_source="config_dir argument")
        config_file = directory.file(paths.QUERY_CONFIG_FILE)
        config = load_query_config(config_file)
    except ConfigError as exc:
        return _failure(QueryErrorCode.CONFIG_INVALID, str(exc))
    logger.debug("Query configuration %r", str(config_file))
    selected_data_dir = paths.resolve_data_dir(data_dir, explicit_source="data_dir argument")
    index_path = selected_data_dir.file(paths.INDEX_FILE)
    logger.debug("Index %r", index_path)
    return _answer(user_query, config, index_path, answer_model)


def _print_success(response: QueryResponse) -> None:
    print(response.answer)
    if response.citations:
        print()
        print("Sources:")
        for citation in response.citations:
            mark = " [obsolete]" if citation.obsolete else ""
            print(
                f"  RFC {citation.rfc_number} section {citation.section_number}: "
                f"{citation.section_title} ({citation.chunk_id}){mark}"
            )
            print(f"    {citation.url}")
    timings = response.timings
    if timings is not None and timings.cold_start and timings.model_load_ms is not None:
        load_seconds = timings.model_load_ms / 1000
        print()
        print(f"Note: the model was loaded for this query, which took {load_seconds:.1f} seconds.")


def main(argv: Sequence[str] | None = None) -> int:
    """Console entry point: print the answer or error and return an exit code."""
    default_data_dir = paths.default_data_dir()
    parser = argparse.ArgumentParser(description="Ask a question about RFCs.")
    parser.add_argument("query", help="The natural-language query to answer.")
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
    args = parser.parse_args(argv)
    configure_logging(args.verbose)

    # Resolved here, not in query(), so an error names the flag the user typed.
    try:
        config_dir = paths.resolve_config_dir(args.config_dir)
        data_dir = paths.resolve_data_dir(args.data_dir)
    except RfcQaError as exc:
        return report_error(exc)

    # The packaged defaults have no path to pass on, and query() selects them the same way.
    selected_config_dir = None if config_dir.is_packaged else str(config_dir.location)
    response = query(args.query, config_dir=selected_config_dir, data_dir=data_dir.path)
    if response.success:
        _print_success(response)
        return 0

    return report_error(response.error_string)


if __name__ == "__main__":
    sys.exit(main())
