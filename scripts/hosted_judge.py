"""Send judge requests to a hosted provider through its OpenAI-compatible chat API.

``scripts/judge_answers.py`` builds each request's messages and reads each reply's verdict. This
module knows the providers: where each one is, which environment variables hold its address and key,
and how it is asked for structured output. It sends each request, retrying a busy provider, and
never shows the key.
"""

import logging
import os
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import requests

logger = logging.getLogger("rfc_qa.hosted_judge")

# Reply formats. JSON_SCHEMA constrains the reply to the verdict schema. JSON_OBJECT only promises JSON,
# and the provider needs the reply's form in the prompt, which FORMAT_LINE gives.
JSON_SCHEMA = "json_schema"
JSON_OBJECT = "json_object"
JSON_OBJECT_WITH_FORMAT_LINE = "json_object+format-line"
FORMAT_LINE = 'Reply with JSON only, in this form: {"verdict": "stated", "reason": "One sentence."}'


@dataclass(frozen=True)
class Provider:
    name: str
    default_base_url: str | None
    base_url_env: str
    key_env: str
    reply_format: str


# Each provider is called at its own address, never through a service that routes a model name to
# several hosts. Qwen's address depends on the customer's workspace, so it has no default.
PROVIDERS = {
    provider.name: provider
    for provider in (
        Provider(
            "mistral", "https://api.mistral.ai/v1", "RFC_QA_MISTRAL_BASE_URL", "MISTRAL_API_KEY", JSON_SCHEMA
        ),
        Provider("qwen", None, "RFC_QA_QWEN_BASE_URL", "DASHSCOPE_API_KEY", JSON_SCHEMA),
        Provider(
            "deepseek",
            "https://api.deepseek.com",
            "RFC_QA_DEEPSEEK_BASE_URL",
            "DEEPSEEK_API_KEY",
            JSON_OBJECT,
        ),
    )
}

# Reasoning at a provider's default can take a minute for one fact.
TIMEOUT_SECONDS = 300
# Waits before the second, third and fourth tries. A shorter Retry-After replaces the wait.
RETRY_WAITS = (5, 20, 60)
RETRY_AFTER_LIMIT = 120
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


class HostedJudgeError(Exception):
    """The provider can't be used, or stopped answering. Every later request would fail too."""


@dataclass(frozen=True)
class HostedSettings:
    provider: str
    model: str
    base_url: str
    api_key: str
    reply_format: str

    def __repr__(self) -> str:
        # Kept out of tracebacks and debug output.
        return (
            f"HostedSettings(provider={self.provider!r}, model={self.model!r}, base_url={self.base_url!r}, "
            f"reply_format={self.reply_format!r})"
        )

    @property
    def recorded_reply_format(self) -> str:
        """The reply format as the judged file records it."""
        return JSON_OBJECT_WITH_FORMAT_LINE if self.reply_format == JSON_OBJECT else self.reply_format


def resolve(provider: str, model: str, environ: Mapping[str, str] | None = None) -> HostedSettings:
    """The settings for ``model`` at ``provider``, from the environment. Raises on anything missing."""
    env = os.environ if environ is None else environ
    entry = PROVIDERS.get(provider)
    if entry is None:
        offered = ", ".join(["ollama", *PROVIDERS])
        raise HostedJudgeError(f"There's no judge provider {provider!r}. The providers are {offered}.")
    base_url = env.get(entry.base_url_env) or entry.default_base_url
    if not base_url:
        raise HostedJudgeError(
            f"{entry.name} has no default address. Set {entry.base_url_env} to your account's "
            "OpenAI-compatible address."
        )
    api_key = env.get(entry.key_env)
    if not api_key:
        raise HostedJudgeError(f"Set {entry.key_env} to your {entry.name} API key.")
    return HostedSettings(entry.name, model, base_url.rstrip("/"), api_key, entry.reply_format)


def strict_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """``schema`` with no properties beyond its own allowed, as strict structured output requires."""
    return {**schema, "additionalProperties": False}


def request_body(
    settings: HostedSettings, messages: Sequence[Mapping[str, str]], schema: Mapping[str, Any]
) -> dict[str, Any]:
    """One chat request. No temperature, reasoning effort or token limit: the model runs as shipped."""
    body: dict[str, Any] = {"model": settings.model, "stream": False}
    if settings.reply_format == JSON_SCHEMA:
        body["messages"] = [dict(message) for message in messages]
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "verdict", "strict": True, "schema": strict_schema(schema)},
        }
    else:
        system, rest = messages[0], messages[1:]
        format_line = {"role": "system", "content": FORMAT_LINE}
        body["messages"] = [dict(system), format_line, *(dict(message) for message in rest)]
        body["response_format"] = {"type": "json_object"}
    return body


def _post(url: str, headers: dict[str, str], body: dict[str, Any], timeout: float) -> requests.Response:
    """Send one request. This is the hosted judge's only network call, so tests replace it."""
    return requests.post(url, headers=headers, json=body, timeout=timeout)


def _sleep(seconds: float) -> None:
    """Wait before a retry. Tests replace it."""
    time.sleep(seconds)


def _now() -> datetime:
    """The current time, which a ``Retry-After`` date is measured from. Tests replace it."""
    return datetime.now(UTC)


def redact(text: str, api_key: str) -> str:
    """``text`` with the key taken out, in case a provider repeats it."""
    return text.replace(api_key, "***") if api_key else text


def _error_text(response: requests.Response, api_key: str) -> str:
    """The provider's error message, with the key taken out in case the provider repeats it."""
    try:
        body = response.json()
    except ValueError:
        body = None
    text: object = response.text
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            text = error.get("message") or error
        elif error:
            text = error
        else:
            text = body.get("message") or body.get("detail") or body
    return redact(" ".join(str(text).split()), api_key)[:300]


def _retry_wait(response: requests.Response | None, tried: int) -> float:
    scheduled = RETRY_WAITS[min(tried, len(RETRY_WAITS)) - 1]
    header = response.headers.get("Retry-After") if response is not None else None
    retry_after = _retry_after_seconds(header) if header is not None else None
    if retry_after is not None and 0 <= retry_after < RETRY_AFTER_LIMIT:
        return retry_after
    return scheduled


def _retry_after_seconds(header: str) -> float | None:
    """The wait a ``Retry-After`` value asks for, in seconds or as an HTTP date, or None if it's neither.

    A date that has already passed asks for no wait.
    """
    try:
        return float(header)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(header)
    except (TypeError, ValueError, IndexError):
        return None
    if when.tzinfo is None:
        return None
    return max(0.0, (when - _now()).total_seconds())


@dataclass(frozen=True)
class Reply:
    """One judge reply: its content, the model the provider reports, and the input and output tokens
    the reply's ``usage`` reports, each ``None`` when the reply doesn't give it."""

    content: object
    model: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None


def chat(settings: HostedSettings, messages: Sequence[Mapping[str, str]], schema: Mapping[str, Any]) -> Reply:
    """Ask the judge once: the reply's content, the model the provider reports and its token counts.

    A busy provider, a timeout or a dropped connection is tried again, up to ``len(RETRY_WAITS) + 1``
    tries. Raises :class:`HostedJudgeError` when the key is rejected, the model is unknown, the request
    is refused or the tries run out. A reply that is read but has no content gives ``None`` content.
    """
    url = f"{settings.base_url}/chat/completions"
    headers = {"Authorization": f"Bearer {settings.api_key}", "Content-Type": "application/json"}
    body = request_body(settings, messages, schema)
    tries = len(RETRY_WAITS) + 1
    problem = ""
    for tried in range(1, tries + 1):
        response: requests.Response | None = None
        try:
            response = _post(url, headers, body, TIMEOUT_SECONDS)
        except requests.Timeout:
            problem = f"no reply within {TIMEOUT_SECONDS} seconds"
        except requests.RequestException as exc:
            problem = f"can't connect ({type(exc).__name__})"
        else:
            if response.status_code == 200:
                return _read_reply(response)
            if response.status_code not in RETRY_STATUSES:
                raise _refused(settings, response)
            problem = f"HTTP {response.status_code}: {_error_text(response, settings.api_key)}"
        if tried < tries:
            wait = _retry_wait(response, tried)
            logger.info("%s judge: %s. Trying again in %g seconds.", settings.provider, problem, wait)
            _sleep(wait)
    raise HostedJudgeError(
        f"{settings.provider} didn't answer after {tries} tries. The last problem: {problem}."
    )


def _read_reply(response: requests.Response) -> Reply:
    try:
        payload = response.json()
    except ValueError:
        return Reply(None, None)
    if not isinstance(payload, dict):
        return Reply(None, None)
    model = payload.get("model")
    choices = payload.get("choices")
    first = choices[0] if isinstance(choices, list) and choices else None
    message = first.get("message") if isinstance(first, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    usage = payload.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    return Reply(
        _reply_text(content),
        model if isinstance(model, str) else None,
        token_count(usage.get("prompt_tokens")),
        token_count(usage.get("completion_tokens")),
    )


def token_count(value: object) -> int | None:
    """A token count a reply reports, or ``None`` when it isn't a whole number."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _reply_text(content: object) -> object:
    """The reply's text. A reasoning model at Mistral sends a list of chunks, its reasoning in a
    ``thinking`` chunk and its reply in ``text`` chunks: only the ``text`` chunks are the reply."""
    if not isinstance(content, list):
        return content
    texts = [
        chunk["text"]
        for chunk in content
        if isinstance(chunk, dict) and chunk.get("type") == "text" and isinstance(chunk.get("text"), str)
    ]
    return "".join(texts) if texts else None


def _refused(settings: HostedSettings, response: requests.Response) -> HostedJudgeError:
    status = response.status_code
    error = _error_text(response, settings.api_key)
    if status in (401, 403):
        return HostedJudgeError(
            f"{settings.provider} refused access with the key in {PROVIDERS[settings.provider].key_env} "
            f"(HTTP {status}): {error}"
        )
    if status == 404 or (status == 400 and "model" in error.lower()):
        return HostedJudgeError(
            f"{settings.provider} doesn't have the model {settings.model!r} (HTTP {status}): {error}"
        )
    return HostedJudgeError(f"{settings.provider} refused the request with HTTP {status}: {error}")
