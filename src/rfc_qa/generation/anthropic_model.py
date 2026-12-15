"""Answer with Claude through Anthropic's API, as an :class:`~rfc_qa.generation.answer_generator.AnswerModel`.

A query's request is the one change 7 measured when it chose ``claude-haiku-5-5``: thinking off, the
configured effort, no temperature, and the answer schema as strict structured output. An answer
without the RFCs has a second request, the same settings with the question alone: no system prompt
and no schema. The key comes from ``ANTHROPIC_API_KEY`` and never appears in a message, a log record
or a ``repr``.

The SDK takes over a second to import, so it's imported only when a client is built. Choosing the
Ollama provider, or searching, never loads it.
"""

import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

from rfc_qa.errors import ModelResponseError, ModelUnavailableError
from rfc_qa.generation.answer_generator import ModelReply, PlainReply

ANTHROPIC_API_KEY_ENV = "ANTHROPIC_API_KEY"

# Effort levels at which Claude Haiku 5.5 accepts thinking turned off.
EFFORTS = ("low", "medium", "high")

# The SDK's own retries, after the first try. It waits longer each time and honours retry-after.
MAX_RETRIES = 2

# Provider messages are cut to this many characters.
_MESSAGE_LIMIT = 300


@dataclass(frozen=True)
class AnthropicSettings:
    """``[llm.anthropic]`` in ``query.toml``."""

    model: str
    effort: str
    timeout_seconds: float
    # A bound for the prompt budget, not a measurement: every character counts as a token.
    chars_per_token: float
    # The limit the prompt budget must fit in: Haiku's input price rises above it.
    max_prompt_tokens: int


def strict_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """``schema`` with no properties beyond its own allowed, as strict structured output requires."""
    return {**schema, "additionalProperties": False}


def redact(text: str, api_key: str) -> str:
    """``text`` with the key taken out, in case the provider repeats it."""
    return text.replace(api_key, "***") if api_key else text


def _client(api_key: str, timeout_seconds: float) -> Any:
    """The SDK client. This is the only way to Anthropic, so tests replace it."""
    import anthropic  # imported here because it is slow to load

    return anthropic.Anthropic(api_key=api_key, max_retries=MAX_RETRIES, timeout=timeout_seconds)


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class AnthropicModel:
    """The configured Claude model. ``version`` is the model Anthropic last reported answering with."""

    def __init__(self, settings: AnthropicSettings, api_key: str) -> None:
        self.settings = settings
        self._api_key = api_key
        self._client = _client(api_key, settings.timeout_seconds)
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
        try:
            response = self._client.messages.create(**request)
        except Exception as exc:
            failure = self._failure(exc)
            if failure is None:
                raise
            # from None: the SDK's exception holds the request, so it stays out of any traceback.
            raise failure from None
        return response, round((time.perf_counter() - start) * 1000)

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
        """``text`` fit to show: on one line, without the key and at most 300 characters."""
        return redact(" ".join(str(text).split()), self._api_key)[:_MESSAGE_LIMIT]

    def _failure(self, exc: Exception) -> ModelUnavailableError | None:
        """The failure ``exc`` means, or ``None`` when it isn't Anthropic's, which is then raised as is."""
        import anthropic  # loaded already, by the client

        tries = MAX_RETRIES + 1
        if isinstance(exc, anthropic.APITimeoutError):
            return ModelUnavailableError(
                f"Anthropic didn't answer after {tries} tries. The last problem: no reply within "
                f"{self.settings.timeout_seconds:g} seconds (llm.anthropic.timeout_seconds)."
            )
        if isinstance(exc, anthropic.APIConnectionError):
            return ModelUnavailableError(
                f"Anthropic didn't answer after {tries} tries. The last problem: can't connect "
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
        if status == 404 or (status == 400 and "model" in message.lower()):
            return ModelUnavailableError(
                f"Anthropic doesn't have the model {self.settings.model!r} (HTTP {status}): {message}"
            )
        if status in (408, 409, 429) or status >= 500:
            return ModelUnavailableError(
                f"Anthropic didn't answer after {tries} tries. The last problem: HTTP {status}: {message}"
            )
        return ModelUnavailableError(f"Anthropic refused the request with HTTP {status}: {message}")
