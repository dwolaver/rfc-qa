"""Answer with a hosted candidate model through its vendor's own SDK, for answer scoring only.

``scripts/score_answers.py --answer-model PROVIDER:MODEL`` hands one of these backends to
``rfc_qa.query.query`` as its ``answer_model``, so a candidate answers through the same retrieval,
prompt, answer schema and citation check as the configured model. The SDKs are development
requirements only: the package doesn't depend on them.

Each backend reads its key from its provider's environment variable and passes it only to the SDK
client. It retries a busy provider on one schedule for every vendor, with the SDK's own retries off,
and takes the key out of any message built from a provider's error.
"""

import json
import logging
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import anthropic
import httpx2
import openai
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from rfc_qa.errors import ModelResponseError, ModelUnavailableError
from rfc_qa.generation.answer_generator import ModelReply
from scripts.hosted_judge import RETRY_AFTER_LIMIT, RETRY_WAITS, _retry_after_seconds, redact, strict_schema

logger = logging.getLogger("rfc_qa.answer_models")


@dataclass(frozen=True)
class Provider:
    name: str
    key_env: str
    # The SDK keyword arguments a candidate's reasoning setting may use.
    reasoning_keys: frozenset[str]


PROVIDERS = {
    provider.name: provider
    for provider in (
        Provider("anthropic", "ANTHROPIC_API_KEY", frozenset({"thinking", "effort"})),
        Provider("openai", "OPENAI_API_KEY", frozenset({"reasoning_effort"})),
        Provider("google", "GEMINI_API_KEY", frozenset({"thinking_budget", "thinking_level"})),
    )
}


@dataclass(frozen=True)
class Candidate:
    """A candidate's settings, fixed before any run (design Decision 3).

    ``reasoning`` holds the SDK settings for the lowest reasoning the model allows, empty where
    reasoning is off by default. ``temperature`` is ``None`` where the model doesn't accept one at that
    setting, so the vendor's default applies. ``reasoning_allowance`` is added to the answer limit
    where the vendor counts reasoning tokens inside it and reasoning can't be turned off.
    """

    provider: str
    model: str
    reasoning: Mapping[str, Any] = field(default_factory=dict)
    temperature: float | None = None
    reasoning_allowance: int = 0
    fixed: bool = False

    def max_tokens(self, answer_tokens: int) -> int:
        """The output limit sent: the answer's limit plus any reasoning allowance."""
        return answer_tokens + self.reasoning_allowance


# Fixed on 2026-12-12 from each vendor's docs, before any candidate run. Each is the vendor's small,
# fast tier at the lowest reasoning setting it allows. A run refuses an entry that isn't fixed.
#
# anthropic: claude-haiku-5-5, $0.10 / $0.50 per million input / output tokens for prompts up to
#   100,000 tokens. Thinking is on by default and can be turned off at effort high or below, so it is
#   off, at effort low. Non-default temperatures return a 400, so none is sent. With thinking off
#   no reasoning counts against max_tokens. Pages: platform.claude.com/docs/en/about-claude/models/
#   overview, .../about-claude/pricing, .../build-with-claude/thinking (sampling parameters),
#   .../build-with-claude/effort (Claude Haiku 5.5), .../build-with-claude/structured-outputs.
# openai: gpt-5.4-mini, $0.75 / $4.50. reasoning_effort supports none (the default), low, medium,
#   high and xhigh, so none; temperature is accepted only with reasoning effort none, so 0. With no
#   reasoning nothing counts against max_completion_tokens. gpt-5.4-nano is marked deprecated, so it
#   isn't the small tier. Pages: developers.openai.com/api/docs/models/gpt-5.4-mini,
#   .../models/gpt-5.4-nano, .../guides/latest-model/gpt-5.4.
# google: gemini-3.5-flash-lite, $0.30 / $2.50, Google's smallest, fastest tier (the owner chose it
#   over gemini-3.8-flash on 2026-12-12). Thinking can't be turned off; the levels are minimal (the
#   default, near-off), low, medium and high, so minimal. Custom temperatures aren't supported, so
#   none is sent. max_output_tokens includes thought tokens, so the limit adds 1,024 tokens for them.
#   Pages: aistudio.google.com/docs/models/gemini-3.5-flash-lite, .../docs/thinking,
#   .../docs/pricing, docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/
#   3-5-flash-lite.
CANDIDATES = {
    (candidate.provider, candidate.model): candidate
    for candidate in (
        Candidate(
            "anthropic",
            "claude-haiku-5-5",
            {"thinking": {"type": "disabled"}, "effort": "low"},
            fixed=True,
        ),
        Candidate("openai", "gpt-5.4-mini", {"reasoning_effort": "none"}, temperature=0.0, fixed=True),
        Candidate(
            "google",
            "gemini-3.5-flash-lite",
            {"thinking_level": "minimal"},
            reasoning_allowance=1024,
            fixed=True,
        ),
    )
}


class CandidateError(Exception):
    """The candidate can't be used as named: nothing has been sent to its provider."""


def offered() -> str:
    return ", ".join(PROVIDERS)


def parse_answer_model(value: str) -> tuple[str, str]:
    """``PROVIDER:MODEL`` as a provider and a model, raising :class:`CandidateError` otherwise."""
    provider, _, model = value.partition(":")
    if provider not in PROVIDERS or not model.strip():
        raise CandidateError(
            f"--answer-model must be PROVIDER:MODEL, with one of the providers {offered()}, got {value!r}."
        )
    return provider, model


def candidate(provider: str, model: str) -> Candidate:
    """The fixed settings for ``model`` at ``provider``, raising :class:`CandidateError` if it has none."""
    entry = CANDIDATES.get((provider, model))
    if entry is None:
        named = ", ".join(f"{p}:{m}" for p, m in CANDIDATES)
        raise CandidateError(
            f"{provider}:{model} isn't a candidate. The candidates, whose settings are fixed before any "
            f"run, are {named}."
        )
    if not entry.fixed:
        raise CandidateError(
            f"{provider}:{model}'s settings aren't fixed yet. Fill in its entry in CANDIDATES from the "
            "vendor's docs first."
        )
    unknown = set(entry.reasoning) - PROVIDERS[provider].reasoning_keys
    if unknown:
        raise CandidateError(
            f"{provider}:{model} has reasoning settings {provider} doesn't take: {sorted(unknown)}."
        )
    if provider == "anthropic" and entry.temperature is not None:
        raise CandidateError(
            "The Anthropic SDK takes no temperature, so an anthropic candidate can't set one."
        )
    return entry


# --- Clients ---


def _client(provider: str, api_key: str, timeout_seconds: float) -> Any:
    """The vendor's SDK client, with its own retries off. The only way to a provider: tests replace it."""
    if provider == "anthropic":
        return anthropic.Anthropic(api_key=api_key, max_retries=0, timeout=timeout_seconds)
    if provider == "openai":
        return openai.OpenAI(api_key=api_key, max_retries=0, timeout=timeout_seconds)
    return genai.Client(
        api_key=api_key,
        http_options=genai_types.HttpOptions(
            timeout=round(timeout_seconds * 1000), retry_options=genai_types.HttpRetryOptions(attempts=1)
        ),
    )


def _sleep(seconds: float) -> None:
    """Wait before a retry. Tests replace it."""
    time.sleep(seconds)


# --- What each provider is sent and replies ---


@dataclass(frozen=True)
class _Reply:
    text: str
    version: str | None
    input_tokens: int | None
    output_tokens: int | None


def _split(messages: list[dict[str, str]]) -> tuple[str, str]:
    """The system and user messages ``build_messages`` returns, as their texts."""
    roles = [message["role"] for message in messages]
    if roles != ["system", "user"]:
        raise ValueError(f"Expected a system and a user message, got {roles}.")
    return messages[0]["content"], messages[1]["content"]


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def anthropic_request(
    entry: Candidate, messages: list[dict[str, str]], schema: Mapping[str, Any], max_tokens: int
) -> dict[str, Any]:
    system, user = _split(messages)
    output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": strict_schema(schema)}}
    if "effort" in entry.reasoning:
        output_config["effort"] = entry.reasoning["effort"]
    request: dict[str, Any] = {
        "model": entry.model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "output_config": output_config,
    }
    if "thinking" in entry.reasoning:
        request["thinking"] = dict(entry.reasoning["thinking"])
    return request


def _anthropic_reply(response: Any) -> _Reply:
    texts = [block.text for block in response.content or [] if getattr(block, "type", None) == "text"]
    if not texts:
        raise ModelResponseError(f"anthropic's reply has no text (stop reason {response.stop_reason}).")
    usage = response.usage
    # output_tokens is the billed total, thinking included.
    return _Reply("".join(texts), response.model, _count(usage.input_tokens), _count(usage.output_tokens))


def openai_request(
    entry: Candidate, messages: list[dict[str, str]], schema: Mapping[str, Any], max_tokens: int
) -> dict[str, Any]:
    system, user = _split(messages)
    request: dict[str, Any] = {
        "model": entry.model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_completion_tokens": max_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "answer", "strict": True, "schema": strict_schema(schema)},
        },
    }
    if entry.temperature is not None:
        request["temperature"] = entry.temperature
    if "reasoning_effort" in entry.reasoning:
        request["reasoning_effort"] = entry.reasoning["reasoning_effort"]
    return request


def _openai_reply(response: Any) -> _Reply:
    choice = response.choices[0] if response.choices else None
    message = choice.message if choice is not None else None
    if message is not None and message.refusal:
        raise ModelResponseError(f"openai refused to answer: {message.refusal}")
    if message is None or not isinstance(message.content, str):
        reason = choice.finish_reason if choice is not None else None
        raise ModelResponseError(f"openai's reply has no text (finish reason {reason}).")
    usage = response.usage
    # completion_tokens is the billed total, reasoning included.
    return _Reply(
        message.content,
        response.model,
        _count(usage.prompt_tokens) if usage else None,
        _count(usage.completion_tokens) if usage else None,
    )


def google_request(
    entry: Candidate, messages: list[dict[str, str]], schema: Mapping[str, Any], max_tokens: int
) -> dict[str, Any]:
    system, user = _split(messages)
    thinking = genai_types.ThinkingConfig(**entry.reasoning) if entry.reasoning else None
    config = genai_types.GenerateContentConfig(
        system_instruction=system,
        temperature=entry.temperature,
        max_output_tokens=max_tokens,
        response_mime_type="application/json",
        response_json_schema=strict_schema(schema),
        thinking_config=thinking,
    )
    return {"model": entry.model, "contents": user, "config": config}


def _google_reply(response: Any) -> _Reply:
    candidates = response.candidates or []
    content = candidates[0].content if candidates else None
    parts = (content.parts if content is not None else None) or []
    texts = [part.text for part in parts if isinstance(part.text, str) and not part.thought]
    if not texts:
        reason = (
            candidates[0].finish_reason
            if candidates
            else getattr(response.prompt_feedback, "block_reason", None)
        )
        raise ModelResponseError(f"google's reply has no text (finish reason {reason}).")
    usage = response.usage_metadata
    output = _count(usage.candidates_token_count) if usage else None
    thoughts = _count(usage.thoughts_token_count) if usage else None
    # Google reports thinking tokens apart from the answer's, and bills both as output.
    if output is not None and thoughts is not None:
        output += thoughts
    return _Reply(
        "".join(texts), response.model_version, _count(usage.prompt_token_count) if usage else None, output
    )


def _send(provider: str, client: Any, request: dict[str, Any]) -> Any:
    if provider == "anthropic":
        return client.messages.create(**request)
    if provider == "openai":
        return client.chat.completions.create(**request)
    return client.models.generate_content(**request)


_REQUESTS: dict[str, Callable[[Candidate, list[dict[str, str]], Mapping[str, Any], int], dict[str, Any]]] = {
    "anthropic": anthropic_request,
    "openai": openai_request,
    "google": google_request,
}
_REPLIES: dict[str, Callable[[Any], _Reply]] = {
    "anthropic": _anthropic_reply,
    "openai": _openai_reply,
    "google": _google_reply,
}


# --- Failures ---


@dataclass(frozen=True)
class _Failure:
    """A provider's failure: retried when ``retry`` is true, otherwise a refusal."""

    retry: bool
    problem: str
    status: int | None = None
    message: str = ""
    retry_after: str | None = None


def _retried_status(status: int) -> bool:
    """Rate limits, request timeouts and server errors, including Anthropic's 529 overloaded."""
    return status in (408, 429) or status >= 500


def _header(response: Any, name: str) -> str | None:
    headers = getattr(response, "headers", None)
    value = headers.get(name) if headers is not None else None
    return value if isinstance(value, str) else None


def _failure(provider: str, exc: Exception) -> _Failure | None:
    """What ``exc`` means, or ``None`` when it isn't a provider's failure, which is then raised as is."""
    if isinstance(exc, (anthropic.APITimeoutError, openai.APITimeoutError)):
        return _Failure(True, "no reply within the timeout")
    if isinstance(exc, (anthropic.APIConnectionError, openai.APIConnectionError)):
        return _Failure(True, f"can't connect ({type(exc).__name__})")
    if isinstance(exc, (anthropic.APIStatusError, openai.APIStatusError)):
        status = exc.status_code
        return _Failure(
            _retried_status(status),
            f"HTTP {status}",
            status,
            str(exc.message),
            _header(exc.response, "retry-after"),
        )
    if isinstance(exc, genai_errors.APIError):
        status = exc.code
        return _Failure(
            _retried_status(status),
            f"HTTP {status}",
            status,
            str(exc.message or exc.status or ""),
            _header(exc.response, "retry-after"),
        )
    if isinstance(exc, httpx2.TimeoutException):
        return _Failure(True, "no reply within the timeout")
    if isinstance(exc, httpx2.TransportError):
        return _Failure(True, f"can't connect ({type(exc).__name__})")
    return None


def _wait(failure: _Failure, tried: int) -> float:
    scheduled = RETRY_WAITS[min(tried, len(RETRY_WAITS)) - 1]
    retry_after = _retry_after_seconds(failure.retry_after) if failure.retry_after is not None else None
    if retry_after is not None and 0 <= retry_after < RETRY_AFTER_LIMIT:
        return retry_after
    return scheduled


# --- The backend ---


class HostedModel:
    """A candidate as an ``AnswerModel`` for ``query()``. ``version`` is the model the provider last
    reported answering with."""

    def __init__(self, entry: Candidate, api_key: str, timeout_seconds: float) -> None:
        self.entry = entry
        self._api_key = api_key
        self._client = _client(entry.provider, api_key, timeout_seconds)
        self.version: str | None = None

    def __repr__(self) -> str:
        # Kept out of tracebacks and debug output.
        return f"HostedModel({self.entry.provider}:{self.entry.model})"

    @property
    def description(self) -> str:
        return f"{self.entry.model!r} at {self.entry.provider}"

    def clean(self, text: str) -> str:
        """``text`` fit to show: on one line, without the key and at most 300 characters."""
        return redact(" ".join(text.split()), self._api_key)[:300]

    def answer(self, messages: list[dict[str, str]], schema: dict[str, Any], max_tokens: int) -> ModelReply:
        provider = self.entry.provider
        request = _REQUESTS[provider](self.entry, messages, schema, self.entry.max_tokens(max_tokens))
        tries = len(RETRY_WAITS) + 1
        problem = ""
        for tried in range(1, tries + 1):
            start = time.perf_counter()
            try:
                response = _send(provider, self._client, request)
            except Exception as exc:
                failure = _failure(provider, exc)
                if failure is None:
                    raise
                if not failure.retry:
                    raise ModelUnavailableError(self._refused(failure)) from None
                problem = failure.problem + (f": {self.clean(failure.message)}" if failure.message else "")
                if tried < tries:
                    wait = _wait(failure, tried)
                    logger.info("%s: %s. Trying again in %g seconds.", provider, problem, wait)
                    _sleep(wait)
                continue
            elapsed_ms = round((time.perf_counter() - start) * 1000)
            reply = _REPLIES[provider](response)
            self.version = reply.version
            return ModelReply(
                text=reply.text,
                prompt_tokens=reply.input_tokens,
                answer_tokens=reply.output_tokens,
                generation_ms=elapsed_ms,
            )
        raise ModelUnavailableError(
            f"{provider} didn't answer after {tries} tries. The last problem: {problem}."
        )

    def _refused(self, failure: _Failure) -> str:
        provider = self.entry.provider
        message = self.clean(failure.message)
        status = failure.status
        if status in (401, 403) or "api key" in message.lower():
            return (
                f"{provider} refused access with the key in {PROVIDERS[provider].key_env} (HTTP {status}): "
                f"{message}"
            )
        if status == 404 or (status == 400 and "model" in message.lower()):
            return f"{provider} doesn't have the model {self.entry.model!r} (HTTP {status}): {message}"
        return f"{provider} refused the request with HTTP {status}: {message}"


def resolve(value: str, timeout_seconds: float, environ: Mapping[str, str] | None = None) -> HostedModel:
    """The backend for ``PROVIDER:MODEL``, with its key from the environment. Sends nothing.

    Raises :class:`CandidateError` when the provider isn't offered, the model isn't a fixed candidate or
    the key variable isn't set.
    """
    provider, model = parse_answer_model(value)
    entry = candidate(provider, model)
    env = os.environ if environ is None else environ
    key_env = PROVIDERS[provider].key_env
    api_key = env.get(key_env)
    if not api_key:
        raise CandidateError(f"Set {key_env} to your {provider} API key.")
    return HostedModel(entry, api_key, timeout_seconds)


def recorded_settings(model: HostedModel, answer_tokens: int) -> dict[str, Any]:
    """The candidate's settings as the run file's first line records them."""
    entry = model.entry
    return {
        "answer_provider": entry.provider,
        "answer_model_version": model.version,
        "answer_reasoning": json.loads(json.dumps(dict(entry.reasoning))),
        "answer_temperature": entry.temperature,
        "answer_max_tokens": entry.max_tokens(answer_tokens),
    }
