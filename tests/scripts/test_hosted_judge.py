import json
from datetime import UTC, datetime
from typing import ClassVar

import pytest
import requests

from scripts import hosted_judge
from scripts.hosted_judge import (
    FORMAT_LINE,
    HostedJudgeError,
    HostedSettings,
    Reply,
    chat,
    request_body,
    resolve,
)

KEY = "sk-test-NEVER-SHOWN"
SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"type": "string", "enum": ["stated"]}, "reason": {"type": "string"}},
    "required": ["verdict", "reason"],
}
MESSAGES = [{"role": "system", "content": "Grade it."}, {"role": "user", "content": "Question: ?"}]
MISTRAL = HostedSettings("mistral", "mistral-large-4-0", "https://api.mistral.ai/v1", KEY, "json_schema")
DEEPSEEK = HostedSettings("deepseek", "deepseek-v4-pro", "https://api.deepseek.com", KEY, "json_object")


class Response:
    def __init__(self, status_code=200, body=None, text="", headers=None):
        self.status_code = status_code
        self._body = body
        self.text = text if text or body is None else json.dumps(body)
        self.headers = headers or {}

    def json(self):
        if self._body is None:
            raise ValueError("not JSON")
        return self._body


def reply(content='{"verdict": "stated", "reason": "It says so."}', model="mistral-large-4-0", usage=None):
    body = {"model": model, "choices": [{"message": {"role": "assistant", "content": content}}]}
    if usage is not None:
        body["usage"] = usage
    return Response(body=body)


@pytest.fixture
def provider(monkeypatch):
    """Replace the hosted judge's network call and its wait. Set ``provider.replies`` to a list of
    responses or exceptions, one per try."""

    class Provider:
        replies: ClassVar[list[object]] = []
        requests: ClassVar[list[tuple[str, dict[str, str], dict[str, object], float]]] = []
        waits: ClassVar[list[float]] = []

    Provider.replies, Provider.requests, Provider.waits = [], [], []

    def fake_post(url, headers, body, timeout):
        Provider.requests.append((url, headers, body, timeout))
        answer = Provider.replies.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(hosted_judge, "_post", fake_post)
    monkeypatch.setattr(hosted_judge, "_sleep", Provider.waits.append)
    return Provider


# --- Providers and settings ---


def test_a_provider_resolves_its_default_address_and_its_key():
    settings = resolve("mistral", "mistral-large-4-0", {"MISTRAL_API_KEY": KEY})
    assert (
        settings.provider,
        settings.model,
        settings.base_url,
        settings.api_key,
        settings.reply_format,
    ) == (
        "mistral",
        "mistral-large-4-0",
        "https://api.mistral.ai/v1",
        KEY,
        "json_schema",
    )


def test_provider_not_offered():
    with pytest.raises(HostedJudgeError) as error:
        resolve("openrouter", "any", {})
    assert str(error.value) == (
        "There's no judge provider 'openrouter'. The providers are ollama, mistral, qwen, deepseek."
    )


def test_address_replaced():
    env = {"DEEPSEEK_API_KEY": KEY, "RFC_QA_DEEPSEEK_BASE_URL": "https://proxy.example/v1/"}
    assert resolve("deepseek", "deepseek-v4-pro", env).base_url == "https://proxy.example/v1"


def test_provider_without_a_default_address():
    with pytest.raises(HostedJudgeError) as error:
        resolve("qwen", "qwen4-max", {"DASHSCOPE_API_KEY": KEY})
    assert "RFC_QA_QWEN_BASE_URL" in str(error.value)


def test_qwen_uses_the_address_it_is_given():
    env = {
        "DASHSCOPE_API_KEY": KEY,
        "RFC_QA_QWEN_BASE_URL": "https://ws.ap-southeast-1.example/compatible-mode/v1",
    }
    assert (
        resolve("qwen", "qwen4-max", env).base_url == "https://ws.ap-southeast-1.example/compatible-mode/v1"
    )


@pytest.mark.parametrize(
    ("provider", "variable"),
    [("mistral", "MISTRAL_API_KEY"), ("qwen", "DASHSCOPE_API_KEY"), ("deepseek", "DEEPSEEK_API_KEY")],
)
def test_key_not_set(provider, variable):
    env = {"RFC_QA_QWEN_BASE_URL": "https://ws.example/v1"}
    with pytest.raises(HostedJudgeError) as error:
        resolve(provider, "model", env)
    assert str(error.value) == f"Set {variable} to your {provider} API key."


def test_the_settings_never_show_the_key():
    assert KEY not in repr(MISTRAL)
    assert KEY not in str(MISTRAL)


# --- The request ---


def test_a_json_schema_request_sends_the_messages_and_a_strict_schema():
    body = request_body(MISTRAL, MESSAGES, SCHEMA)
    assert body == {
        "model": "mistral-large-4-0",
        "stream": False,
        "messages": MESSAGES,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "verdict",
                "strict": True,
                "schema": {**SCHEMA, "additionalProperties": False},
            },
        },
    }
    assert "additionalProperties" not in SCHEMA


def test_a_request_sets_no_temperature_reasoning_or_token_limit():
    for settings in (MISTRAL, DEEPSEEK):
        body = request_body(settings, MESSAGES, SCHEMA)
        assert not {"temperature", "reasoning_effort", "max_tokens", "thinking", "enable_thinking"} & set(
            body
        )


def test_a_json_object_request_adds_the_format_line_after_the_judge_prompt():
    body = request_body(DEEPSEEK, MESSAGES, SCHEMA)
    assert body["messages"] == [MESSAGES[0], {"role": "system", "content": FORMAT_LINE}, MESSAGES[1]]
    assert body["response_format"] == {"type": "json_object"}
    assert "json" in FORMAT_LINE.lower()
    assert DEEPSEEK.recorded_reply_format == "json_object+format-line"
    assert MISTRAL.recorded_reply_format == "json_schema"


def test_chat_posts_to_the_providers_chat_completions_with_the_key(provider):
    provider.replies = [reply()]
    assert chat(MISTRAL, MESSAGES, SCHEMA) == Reply(
        '{"verdict": "stated", "reason": "It says so."}', "mistral-large-4-0"
    )
    [(url, headers, body, timeout)] = provider.requests
    assert url == "https://api.mistral.ai/v1/chat/completions"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert body == request_body(MISTRAL, MESSAGES, SCHEMA)
    assert timeout == 300


@pytest.mark.parametrize(
    "response",
    [Response(body={"choices": []}), Response(body=["not", "an", "object"]), Response(text="<html>")],
)
def test_a_reply_without_content_gives_none(provider, response):
    provider.replies = [response]
    assert chat(MISTRAL, MESSAGES, SCHEMA) == Reply(None, None)


def test_a_reasoning_reply_in_chunks_gives_only_its_text(provider):
    content = [
        {
            "type": "thinking",
            "thinking": [{"type": "text", "text": "The answer says the server found nothing."}],
        },
        {"type": "text", "text": '{"verdict": "stated", '},
        {"type": "text", "text": '"reason": "It says so."}'},
    ]
    provider.replies = [reply(content)]
    assert chat(MISTRAL, MESSAGES, SCHEMA) == Reply(
        '{"verdict": "stated", "reason": "It says so."}', "mistral-large-4-0"
    )


def test_a_reply_with_only_thinking_has_no_content(provider):
    provider.replies = [reply([{"type": "thinking", "thinking": [{"type": "text", "text": "Hmm."}]}])]
    assert chat(MISTRAL, MESSAGES, SCHEMA) == Reply(None, "mistral-large-4-0")


def test_a_reply_with_usage_gives_its_token_counts(provider):
    provider.replies = [reply(usage={"prompt_tokens": 1900, "completion_tokens": 60, "total_tokens": 1960})]
    answer = chat(MISTRAL, MESSAGES, SCHEMA)
    assert (answer.input_tokens, answer.output_tokens) == (1900, 60)


def test_a_reply_without_usage_has_no_token_counts(provider):
    provider.replies = [reply()]
    answer = chat(MISTRAL, MESSAGES, SCHEMA)
    assert (answer.input_tokens, answer.output_tokens) == (None, None)


@pytest.mark.parametrize(
    "usage",
    [
        {"prompt_tokens": "1900", "completion_tokens": 6.5},
        {"prompt_tokens": True, "completion_tokens": -1},
        ["not", "an", "object"],
    ],
)
def test_token_counts_that_arent_whole_numbers_are_left_out(provider, usage):
    provider.replies = [reply(usage=usage)]
    answer = chat(MISTRAL, MESSAGES, SCHEMA)
    assert (answer.input_tokens, answer.output_tokens) == (None, None)
    assert answer.model == "mistral-large-4-0"


# --- Retries and errors ---


def test_rate_limited_once(provider):
    provider.replies = [Response(429, {"error": {"message": "Slow down."}}), reply()]
    content = chat(MISTRAL, MESSAGES, SCHEMA).content
    assert isinstance(content, str)
    assert json.loads(content)["verdict"] == "stated"
    assert provider.waits == [5]


def test_a_short_retry_after_replaces_the_wait_and_a_long_one_doesnt(provider):
    provider.replies = [
        Response(429, {}, headers={"Retry-After": "2"}),
        Response(503, {}, headers={"Retry-After": "600"}),
        reply(),
    ]
    chat(MISTRAL, MESSAGES, SCHEMA)
    assert provider.waits == [2.0, 20]


def test_a_retry_after_date_is_read_as_a_wait(provider, monkeypatch):
    monkeypatch.setattr(hosted_judge, "_now", lambda: datetime(2026, 12, 12, 20, 0, 0, tzinfo=UTC))
    provider.replies = [
        Response(429, {}, headers={"Retry-After": "Sat, 12 Dec 2026 20:00:30 GMT"}),
        Response(429, {}, headers={"Retry-After": "Sat, 12 Dec 2026 19:59:00 GMT"}),
        Response(503, {}, headers={"Retry-After": "Sat, 12 Dec 2026 20:10:00 GMT"}),
        reply(),
    ]
    chat(MISTRAL, MESSAGES, SCHEMA)
    assert provider.waits == [30.0, 0.0, 60]


def test_a_retry_after_that_is_neither_seconds_nor_a_date_is_ignored(provider):
    provider.replies = [Response(429, {}, headers={"Retry-After": "soon"}), reply()]
    chat(MISTRAL, MESSAGES, SCHEMA)
    assert provider.waits == [5]


def test_provider_keeps_failing(provider):
    provider.replies = [Response(500, {"error": "Internal error."}) for _ in range(4)]
    with pytest.raises(HostedJudgeError) as error:
        chat(MISTRAL, MESSAGES, SCHEMA)
    assert (
        str(error.value)
        == "mistral didn't answer after 4 tries. The last problem: HTTP 500: Internal error.."
    )
    assert provider.waits == [5, 20, 60]
    assert len(provider.requests) == 4


def test_a_timeout_on_every_try_stops(provider):
    provider.replies = [requests.Timeout("slow") for _ in range(4)]
    with pytest.raises(HostedJudgeError) as error:
        chat(MISTRAL, MESSAGES, SCHEMA)
    assert "no reply within 300 seconds" in str(error.value)


def test_a_dropped_connection_is_tried_again(provider):
    provider.replies = [requests.ConnectionError("reset"), reply()]
    assert chat(MISTRAL, MESSAGES, SCHEMA).model == "mistral-large-4-0"


@pytest.mark.parametrize("status", [401, 403])
def test_key_rejected(provider, status):
    provider.replies = [Response(status, {"message": "Unauthorized"})]
    with pytest.raises(HostedJudgeError) as error:
        chat(MISTRAL, MESSAGES, SCHEMA)
    assert (
        str(error.value)
        == f"mistral refused access with the key in MISTRAL_API_KEY (HTTP {status}): Unauthorized"
    )
    assert provider.waits == []


@pytest.mark.parametrize(
    "response",
    [
        Response(404, {"error": {"message": "Not found."}}),
        Response(400, {"error": {"message": "Model Not Exist"}}),
        Response(400, {"message": "Invalid model: mistral-large-9"}),
    ],
)
def test_model_unknown(provider, response):
    provider.replies = [response]
    with pytest.raises(HostedJudgeError) as error:
        chat(MISTRAL, MESSAGES, SCHEMA)
    assert str(error.value).startswith("mistral doesn't have the model 'mistral-large-4-0'")


def test_another_refusal_stops_with_the_providers_message(provider):
    provider.replies = [Response(400, {"error": {"message": "response_format is not supported."}})]
    with pytest.raises(HostedJudgeError) as error:
        chat(MISTRAL, MESSAGES, SCHEMA)
    assert str(error.value) == "mistral refused the request with HTTP 400: response_format is not supported."


def test_a_provider_that_repeats_the_key_has_it_taken_out(provider):
    provider.replies = [Response(401, {"error": {"message": f"Incorrect API key provided: {KEY}"}})]
    with pytest.raises(HostedJudgeError) as error:
        chat(MISTRAL, MESSAGES, SCHEMA)
    assert KEY not in str(error.value)
    assert "Incorrect API key provided: ***" in str(error.value)


def test_a_key_at_the_end_of_a_long_error_is_taken_out_before_it_is_cut(provider):
    provider.replies = [Response(400, {"error": {"message": "x" * 290 + " " + KEY}})]
    with pytest.raises(HostedJudgeError) as error:
        chat(MISTRAL, MESSAGES, SCHEMA)
    assert KEY[:8] not in str(error.value)
    assert str(error.value).endswith("x ***")
