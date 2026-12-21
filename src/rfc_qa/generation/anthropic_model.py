"""Answer with Claude through Anthropic's API, as an :class:`~rfc_qa.generation.answer_generator.AnswerModel`.

A query's request is the one change 7 measured when it chose ``claude-haiku-5-5``: thinking off, the
configured effort, no temperature, and the answer schema as strict structured output. An answer
without the RFCs has a second request, the same settings with the question alone: no system prompt
and no schema. The key comes from ``ANTHROPIC_API_KEY`` and never appears in a message, a log record
or a ``repr``.

The SDK does the retries, except that a wait of more than ``MAX_RETRY_WAIT_SECONDS`` that Anthropic
asks for isn't waited: the question fails at once instead of holding on for it. Each try's timeout
limits each wait on the connection, so a reply that trickles in never reaches it. The deadline limits
the whole call instead, every try and wait included: the call runs on the SDK's async client, in an
event loop of its own, and is cancelled when the deadline passes, which closes its connection.

The SDK takes over a second to import, so it's imported only when a client is built. Choosing the
Ollama provider, or searching, never loads it.
"""

import asyncio
import contextlib
import email.utils
import math
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

from rfc_qa.errors import ModelResponseError, ModelUnavailableError
from rfc_qa.generation.answer_generator import ModelReply, PlainReply
from rfc_qa.provider_text import MESSAGE_LIMIT, provider_text

ANTHROPIC_API_KEY_ENV = "ANTHROPIC_API_KEY"

# Effort levels at which Claude Haiku 5.5 accepts thinking turned off.
EFFORTS = ("low", "medium", "high")

# The SDK's own retries, after the first try. It waits longer each time, or as long as retry-after
# asks up to the longest wait.
MAX_RETRIES = 2

# The longest wait between tries, in seconds, which is also the SDK's longest wait of its own. When
# Anthropic asks for more, it isn't asked again.
MAX_RETRY_WAIT_SECONDS = 8.0


@dataclass(frozen=True)
class AnthropicSettings:
    """``[llm.anthropic]`` in ``query.toml``."""

    model: str
    effort: str
    # Each try's limit on a wait for a connection or data, which a trickling reply never reaches.
    timeout_seconds: float
    # The whole call's limit: every try, and every wait between them.
    deadline_seconds: float
    # A bound for the prompt budget, not a measurement: every character counts as a token.
    chars_per_token: float
    # The limit the prompt budget must fit in: Haiku's input price rises above it.
    max_prompt_tokens: int


def strict_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """``schema`` with no properties beyond its own allowed, as strict structured output requires."""
    return {**schema, "additionalProperties": False}


def wait_asked(headers: Mapping[str, str]) -> float:
    """The longest wait a reply's headers ask for, in seconds: 0 when they ask for none that can be
    read, and infinity for a date too large to convert, which the SDK can't handle."""
    waits = [0.0]
    with contextlib.suppress(ValueError):
        waits.append(float(headers.get("retry-after-ms", "")) / 1000)
    value = headers.get("retry-after", "")
    try:
        waits.append(float(value))
    except ValueError:
        try:
            date = email.utils.parsedate_tz(value)
            if date is not None:
                waits.append(email.utils.mktime_tz(date) - time.time())
        except (OverflowError, ValueError):
            waits.append(math.inf)
    return max(wait for wait in waits if not math.isnan(wait))


def _refuse_long_wait(response: Any) -> None:
    """The client's response hook: an error that asks for too long a wait isn't retried. The SDK
    obeys this header before anything else."""
    if response.status_code >= 400 and wait_asked(response.headers) > MAX_RETRY_WAIT_SECONDS:
        response.headers["x-should-retry"] = "false"


class Tries:
    """How many requests one call has sent, counted as each is sent."""

    def __init__(self) -> None:
        self.sent = 0


def _client(api_key: str, timeout_seconds: float, tries: Tries) -> Any:
    """The SDK's async client for one call, counting each request it sends in ``tries``. It's built
    inside the call's event loop, which it belongs to, and closing it closes its connections. This is
    the only way to Anthropic, so tests replace it."""
    import anthropic  # imported here because it is slow to load

    async def count(request: Any) -> None:
        tries.sent += 1

    async def refuse_long_wait(response: Any) -> None:
        _refuse_long_wait(response)

    connections = anthropic.DefaultAsyncHttpxClient(
        event_hooks={"request": [count], "response": [refuse_long_wait]}
    )
    return anthropic.AsyncAnthropic(
        api_key=api_key, max_retries=MAX_RETRIES, timeout=timeout_seconds, http_client=connections
    )


class _PastDeadline(Exception):
    """The call's deadline passed before it ended."""


def _after_tries(request: Any) -> str:
    """How many tries ``request`` ended, as a phrase, or nothing when the SDK didn't record it."""
    retries = request.headers.get("x-stainless-retry-count", "")
    if not retries.isdigit():
        return ""
    tries = int(retries) + 1
    return f" after {tries} {'try' if tries == 1 else 'tries'}"


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class AnthropicModel:
    """The configured Claude model. ``version`` is the model Anthropic last reported answering with."""

    def __init__(self, settings: AnthropicSettings, api_key: str) -> None:
        # No client is built here: each call builds its own, in its own event loop.
        self.settings = settings
        self._api_key = api_key
        self.version: str | None = None

    def __repr__(self) -> str:
        # Kept out of tracebacks and debug output.
        return f"AnthropicModel({self.settings.model!r})"

    @property
    def description(self) -> str:
        return f"{self.settings.model!r} at Anthropic"

    def request(
        self, messages: list[dict[str, str]], schema: Mapping[str, Any], max_tokens: int
    ) -> dict[str, Any]:
        """The keyword arguments of a query's one ``messages.create`` call for ``messages``."""
        roles = [message["role"] for message in messages]
        if roles != ["system", "user"]:
            raise ValueError(f"Expected a system and a user message, got {roles}.")
        return {
            "model": self.settings.model,
            "max_tokens": max_tokens,
            "system": messages[0]["content"],
            "messages": [{"role": "user", "content": messages[1]["content"]}],
            "thinking": {"type": "disabled"},
            "output_config": {
                "effort": self.settings.effort,
                "format": {"type": "json_schema", "schema": strict_schema(schema)},
            },
        }

    def answer(self, messages: list[dict[str, str]], schema: dict[str, Any], max_tokens: int) -> ModelReply:
        response, elapsed_ms = self._send(self.request(messages, schema, max_tokens))
        if getattr(response, "stop_reason", None) == "max_tokens":
            raise ModelResponseError(
                f"The answer reached the {max_tokens}-token limit (llm.max_answer_tokens) and was cut off."
            )
        return self._reply(response, elapsed_ms)

    def plain_request(self, question: str, max_tokens: int) -> dict[str, Any]:
        """The keyword arguments of the one ``messages.create`` call for an answer without the RFCs."""
        return {
            "model": self.settings.model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": question}],
            "thinking": {"type": "disabled"},
            "output_config": {"effort": self.settings.effort},
        }

    def answer_plain(self, question: str, max_tokens: int) -> PlainReply:
        response, elapsed_ms = self._send(self.plain_request(question, max_tokens))
        reply = self._reply(response, elapsed_ms)
        stop_reason = getattr(response, "stop_reason", None)
        if not reply.text.strip():
            raise ModelResponseError(f"Anthropic's reply has no text (stop reason {stop_reason}).")
        return PlainReply(**asdict(reply), cut_off=stop_reason == "max_tokens")

    def _send(self, request: dict[str, Any]) -> tuple[Any, int]:
        start = time.perf_counter()
        # The deadline counts from here, so building the client, the SDK's import included, is in it.
        # asyncio's clock is time.monotonic().
        deadline = time.monotonic() + self.settings.deadline_seconds
        tries = Tries()
        try:
            # Its own event loop: the worker thread a question runs in, like the CLI, has none.
            response = asyncio.run(self._call(request, tries, deadline))
        except _PastDeadline:
            raise self._past_deadline(tries) from None
        except Exception as exc:
            failure = self._failure(exc)
            if failure is None:
                raise
            # from None: the SDK's exception holds the request, so it stays out of any traceback.
            raise failure from None
        return response, round((time.perf_counter() - start) * 1000)

    async def _call(self, request: dict[str, Any], tries: Tries, deadline: float) -> Any:
        """One call, with its retries, cancelled if ``deadline``, on asyncio's clock, passes. The
        client is closed however the call ends, outside the deadline, so no cancellation cuts its
        closing short. Building it can't be cut short, but its time counts: a deadline it uses up
        ends the call at its first wait."""
        async with _client(self._api_key, self.settings.timeout_seconds, tries) as client:
            limit = asyncio.timeout_at(deadline)
            try:
                async with limit:
                    return await client.messages.create(**request)
            except TimeoutError:
                # Only the deadline's own: any other TimeoutError is the call's, and is raised as it is.
                if limit.expired():
                    raise _PastDeadline from None
                raise

    def _past_deadline(self, tries: Tries) -> ModelUnavailableError:
        after = f", after {tries.sent} {'try' if tries.sent == 1 else 'tries'}" if tries.sent else ""
        return ModelUnavailableError(
            f"Anthropic didn't answer within {self.settings.deadline_seconds:g} seconds "
            f"(llm.anthropic.deadline_seconds){after}."
        )

    def _reply(self, response: Any, elapsed_ms: int) -> ModelReply:
        stop_reason = getattr(response, "stop_reason", None)
        if stop_reason == "refusal":
            raise ModelResponseError(f"The model {self.settings.model!r} declined to answer the question.")
        texts = [block.text for block in response.content or [] if getattr(block, "type", None) == "text"]
        if not texts:
            raise ModelResponseError(f"Anthropic's reply has no text (stop reason {stop_reason}).")
        version = getattr(response, "model", None)
        self.version = version if isinstance(version, str) else None
        usage = getattr(response, "usage", None)
        return ModelReply(
            text="".join(texts),
            prompt_tokens=_count(getattr(usage, "input_tokens", None)),
            # output_tokens is the billed total, thinking included, though thinking is off.
            answer_tokens=_count(getattr(usage, "output_tokens", None)),
            generation_ms=elapsed_ms,
        )

    def clean(self, text: object) -> str:
        """``text`` fit to show, as :func:`~rfc_qa.provider_text.provider_text` makes it, and without
        the key, in case the provider repeats it."""
        return provider_text(text, self._api_key)

    def _failure(self, exc: Exception) -> ModelUnavailableError | None:
        """The failure ``exc`` means, or ``None`` when it isn't Anthropic's, which is then raised as is."""
        import anthropic  # loaded already, by the client

        if isinstance(exc, anthropic.APITimeoutError):
            return ModelUnavailableError(
                f"Anthropic didn't answer{_after_tries(exc.request)}. The last problem: no reply within "
                f"{self.settings.timeout_seconds:g} seconds (llm.anthropic.timeout_seconds)."
            )
        if isinstance(exc, anthropic.APIConnectionError):
            return ModelUnavailableError(
                f"Anthropic didn't answer{_after_tries(exc.request)}. The last problem: can't connect "
                f"({type(exc).__name__}: {self.clean(exc)})."
            )
        if not isinstance(exc, anthropic.APIStatusError):
            return None
        status = exc.status_code
        message = self.clean(exc.message)
        if status in (401, 403):
            return ModelUnavailableError(
                f"Anthropic refused the key in {ANTHROPIC_API_KEY_ENV} (HTTP {status}): {message}"
            )
        # The words as they came: a question that's replaced mustn't change what the failure is.
        said = " ".join(str(exc.message).split())[:MESSAGE_LIMIT].lower()
        if status == 404 or (status == 400 and "model" in said):
            return ModelUnavailableError(
                f"Anthropic doesn't have the model {self.settings.model!r} (HTTP {status}): {message}"
            )
        if status in (408, 409, 429) or status >= 500:
            wait, asked = wait_asked(exc.response.headers), ""
            if wait > MAX_RETRY_WAIT_SECONDS:
                shown = float(math.ceil(wait)) if math.isfinite(wait) else wait
                asked = (
                    f" It asked for a wait of {shown:g} seconds, "
                    f"more than the {MAX_RETRY_WAIT_SECONDS:g} allowed."
                )
            return ModelUnavailableError(
                f"Anthropic didn't answer{_after_tries(exc.response.request)}.{asked} "
                f"The last problem: HTTP {status}: {message}"
            )
        return ModelUnavailableError(f"Anthropic refused the request with HTTP {status}: {message}")
