"""The Anthropic answer step, with fake clients: no test calls Anthropic.

Most tests replace the SDK client with a fake whose ``messages.create`` returns or raises. The
retry tests use the real SDK client over a mock HTTP transport, so that the SDK's own retries are
what is tested.
"""

import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from rfc_qa.errors import ModelResponseError, ModelUnavailableError
from rfc_qa.generation import anthropic_model
from rfc_qa.generation.answer_generator import _ANSWER_SCHEMA, build_messages
from rfc_qa.generation.anthropic_model import (
    MAX_RETRIES,
    AnthropicModel,
    AnthropicSettings,
    redact,
    strict_schema,
)
from scripts import answer_models
from tests.test_query import CHUNKS

# The real client function, before the autouse fixture replaces it.
REAL_CLIENT = anthropic_model._client

KEY = "sk-ant-test-0123456789"
SETTINGS = AnthropicSettings(
    model="claude-haiku-5-5", effort="low", timeout_seconds=60, chars_per_token=1.0, max_prompt_tokens=100000
)
ANSWER = '{"found": true, "answer": "Not found.", "citations": ["P1"]}'
MESSAGES = build_messages("What does a 404 status code mean?", CHUNKS)


class FakeClient:
    """An SDK client whose one call returns or raises each of ``outcomes`` in turn, recording requests."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.requests = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **request):
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _reply(
    text=ANSWER, *, stop_reason="end_turn", model="claude-haiku-5-5", input_tokens=2551, output_tokens=150
):
    content = [] if text is None else [SimpleNamespace(type="text", text=text)]
    return SimpleNamespace(
        content=content,
        model=model,
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
    )


def _model(monkeypatch, *outcomes):
    client = FakeClient(*outcomes)
    built = []

    def fake_client(api_key, timeout_seconds):
        built.append((api_key, timeout_seconds))
        return client

    monkeypatch.setattr(anthropic_model, "_client", fake_client)
    model = AnthropicModel(SETTINGS, KEY)
    assert built == [(KEY, 60)]
    return model, client


def _request():
    return httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def _status_error(cls, status, message):
    response = httpx2.Response(status, request=_request())
    return getattr(anthropic, cls)(message, response=response, body=None)


# --- The request ---


def test_the_request_is_the_one_change_7_measured(monkeypatch):
    """The package sends exactly what scripts/answer_models.py sent claude-haiku-5-5 in the comparison."""
    model, _ = _model(monkeypatch)
    candidate = answer_models.candidate("anthropic", "claude-haiku-5-5")
    assert model.request(MESSAGES, _ANSWER_SCHEMA, 512) == answer_models.anthropic_request(
        candidate, MESSAGES, _ANSWER_SCHEMA, candidate.max_tokens(512)
    )


def test_the_request_has_thinking_off_the_effort_and_no_temperature(monkeypatch):
    model, client = _model(monkeypatch, _reply())
    model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    (request,) = client.requests
    assert request["model"] == "claude-haiku-5-5"
    assert request["max_tokens"] == 512
    assert request["system"] == MESSAGES[0]["content"]
    assert request["messages"] == [{"role": "user", "content": MESSAGES[1]["content"]}]
    assert request["thinking"] == {"type": "disabled"}
    assert request["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": strict_schema(_ANSWER_SCHEMA)},
    }
    assert "temperature" not in request


def test_the_strict_schema_allows_no_other_properties():
    assert strict_schema(_ANSWER_SCHEMA) == {**_ANSWER_SCHEMA, "additionalProperties": False}


def test_messages_other_than_system_then_user_are_refused(monkeypatch):
    model, _ = _model(monkeypatch)
    with pytest.raises(ValueError, match="system and a user message"):
        model.request(MESSAGES[1:], _ANSWER_SCHEMA, 512)


def test_the_real_client_has_the_sdks_two_retries_and_the_timeout():
    client = REAL_CLIENT(KEY, 60)
    assert (client.max_retries, client.timeout) == (MAX_RETRIES, 60) == (2, 60)


# --- The reply ---


def test_the_reply_is_read(monkeypatch):
    model, _ = _model(monkeypatch, _reply())
    reply = model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert (reply.text, reply.prompt_tokens, reply.answer_tokens) == (ANSWER, 2551, 150)
    assert reply.generation_ms is not None
    assert reply.model_load_ms is None
    assert model.version == "claude-haiku-5-5"


def test_text_blocks_are_joined_and_others_skipped(monkeypatch):
    reply = _reply(None)
    reply.content = [
        SimpleNamespace(type="thinking", thinking="..."),
        SimpleNamespace(type="text", text='{"found": true, '),
        SimpleNamespace(type="text", text='"answer": "x", "citations": []}'),
    ]
    model, _ = _model(monkeypatch, reply)
    assert (
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512).text == '{"found": true, "answer": "x", "citations": []}'
    )


def test_counts_that_are_not_integers_are_left_out(monkeypatch):
    model, _ = _model(monkeypatch, _reply(input_tokens=None, output_tokens=True))
    reply = model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert (reply.prompt_tokens, reply.answer_tokens) == (None, None)


# --- Cut-off and declined answers ---


def test_an_answer_cut_off_at_the_limit_from_the_scenario(monkeypatch):
    model, _ = _model(monkeypatch, _reply('{"found": true, "ans', stop_reason="max_tokens"))
    with pytest.raises(ModelResponseError) as raised:
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert str(raised.value) == (
        "The answer reached the 512-token limit (llm.max_answer_tokens) and was cut off."
    )


def test_a_declined_answer_from_the_scenario(monkeypatch):
    model, _ = _model(monkeypatch, _reply(None, stop_reason="refusal"))
    with pytest.raises(ModelResponseError) as raised:
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert str(raised.value) == "The model 'claude-haiku-5-5' declined to answer the question."


def test_a_reply_with_no_text(monkeypatch):
    model, _ = _model(monkeypatch, _reply(None))
    with pytest.raises(ModelResponseError) as raised:
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert str(raised.value) == "Anthropic's reply has no text (stop reason end_turn)."


# --- Failures ---


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (
            lambda: _status_error("AuthenticationError", 401, "invalid x-api-key"),
            "Anthropic refused the key in ANTHROPIC_API_KEY (HTTP 401): invalid x-api-key",
        ),
        (
            lambda: _status_error("PermissionDeniedError", 403, "not allowed"),
            "Anthropic refused the key in ANTHROPIC_API_KEY (HTTP 403): not allowed",
        ),
        (
            lambda: _status_error("NotFoundError", 404, "model: claude-haiku-5-5"),
            "Anthropic doesn't have the model 'claude-haiku-5-5' (HTTP 404): model: claude-haiku-5-5",
        ),
        (
            lambda: _status_error("BadRequestError", 400, "Unknown model claude-haiku-5-5"),
            "Anthropic doesn't have the model 'claude-haiku-5-5' (HTTP 400): Unknown model claude-haiku-5-5",
        ),
        (
            lambda: _status_error("RateLimitError", 429, "rate limited"),
            "Anthropic didn't answer after 3 tries. The last problem: HTTP 429: rate limited",
        ),
        (
            lambda: _status_error("InternalServerError", 529, "Overloaded"),
            "Anthropic didn't answer after 3 tries. The last problem: HTTP 529: Overloaded",
        ),
        (
            lambda: anthropic.APITimeoutError(request=_request()),
            "Anthropic didn't answer after 3 tries. The last problem: no reply within 60 seconds "
            "(llm.anthropic.timeout_seconds).",
        ),
        (
            lambda: anthropic.APIConnectionError(request=_request()),
            "Anthropic didn't answer after 3 tries. The last problem: can't connect "
            "(APIConnectionError: Connection error.).",
        ),
        (
            lambda: _status_error("BadRequestError", 400, "max_tokens: too large"),
            "Anthropic refused the request with HTTP 400: max_tokens: too large",
        ),
    ],
)
@pytest.mark.parametrize("plain", [False, True], ids=["query", "plain"])
def test_failures_are_model_unavailable(monkeypatch, error, message, plain):
    model, _ = _model(monkeypatch, error())
    call = (
        (lambda: model.answer_plain("What is a SYN?", 512))
        if plain
        else (lambda: model.answer(MESSAGES, _ANSWER_SCHEMA, 512))
    )
    with pytest.raises(ModelUnavailableError) as raised:
        call()
    assert str(raised.value) == message
    # Raised from None: the SDK's exception, which holds the request, isn't chained.
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__ is True


def test_an_error_that_repeats_the_key_from_the_scenario(monkeypatch):
    model, _ = _model(monkeypatch, _status_error("AuthenticationError", 401, f"invalid x-api-key {KEY}"))
    with pytest.raises(ModelUnavailableError) as raised:
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert KEY not in str(raised.value)
    assert str(raised.value).endswith("invalid x-api-key ***")


def test_a_long_provider_message_is_cut(monkeypatch):
    model, _ = _model(monkeypatch, _status_error("InternalServerError", 500, "x" * 1000))
    with pytest.raises(ModelUnavailableError) as raised:
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert str(raised.value).count("x") == 300


def test_an_error_that_is_not_anthropics_is_raised_as_is(monkeypatch):
    model, _ = _model(monkeypatch, KeyError("bug"))
    with pytest.raises(KeyError):
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)


def test_the_key_is_not_in_the_printed_form(monkeypatch):
    model, _ = _model(monkeypatch)
    assert KEY not in repr(model)
    assert KEY not in model.description
    assert repr(model) == "AnthropicModel('claude-haiku-5-5')"


def test_redact():
    assert redact(f"bad {KEY} key", KEY) == "bad *** key"
    assert redact("no key here", "") == "no key here"


# --- The SDK's retries, over a mock HTTP transport ---


def _message_body():
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": ANSWER}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 2551, "output_tokens": 150},
    }


def _overloaded():
    # retry-after-ms keeps the SDK's wait to a millisecond.
    return httpx2.Response(
        529,
        json={"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}},
        headers={"retry-after-ms": "1"},
    )


def _over_http(monkeypatch, *responses):
    """Answer through the real SDK client, whose transport returns ``responses`` in turn."""
    sent = []
    queue = list(responses)

    def handle(request):
        sent.append(request)
        return queue.pop(0)

    def client(api_key, timeout_seconds):
        transport = httpx2.MockTransport(handle)
        return anthropic.Anthropic(
            api_key=api_key,
            max_retries=MAX_RETRIES,
            timeout=timeout_seconds,
            http_client=httpx2.Client(transport=transport),
        )

    monkeypatch.setattr(anthropic_model, "_client", client)
    return AnthropicModel(SETTINGS, KEY), sent


def test_overloaded_once_from_the_scenario(monkeypatch):
    model, sent = _over_http(monkeypatch, _overloaded(), httpx2.Response(200, json=_message_body()))
    reply = model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert (reply.text, reply.prompt_tokens, reply.answer_tokens) == (ANSWER, 2551, 150)
    assert len(sent) == 2
    body = json.loads(sent[0].content)
    assert body["thinking"] == {"type": "disabled"}
    assert body["output_config"]["effort"] == "low"
    assert "temperature" not in body


def test_still_failing_after_the_retries_from_the_scenario(monkeypatch):
    model, sent = _over_http(monkeypatch, _overloaded(), _overloaded(), _overloaded())
    with pytest.raises(ModelUnavailableError) as raised:
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert len(sent) == 3
    message = str(raised.value)
    assert message.startswith("Anthropic didn't answer after 3 tries. The last problem: HTTP 529: ")
    assert "Overloaded" in message


def test_a_rejected_key_is_not_retried(monkeypatch):
    rejected = httpx2.Response(
        401, json={"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}
    )
    model, sent = _over_http(monkeypatch, rejected)
    with pytest.raises(ModelUnavailableError, match="refused the key"):
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert len(sent) == 1


# --- Answers without the RFCs ---


def test_the_plain_request_is_the_question_alone(monkeypatch):
    model, client = _model(monkeypatch, _reply("A SYN opens a connection."))
    model.answer_plain("  What is a SYN?\n", 64)
    assert client.requests == [
        {
            "model": "claude-haiku-5-5",
            "max_tokens": 64,
            "messages": [{"role": "user", "content": "  What is a SYN?\n"}],
            "thinking": {"type": "disabled"},
            "output_config": {"effort": "low"},
        }
    ]


@pytest.mark.parametrize(("stop_reason", "cut_off"), [("max_tokens", True), ("end_turn", False)])
def test_the_plain_reply_is_marked_when_cut_off(monkeypatch, stop_reason, cut_off):
    model, _ = _model(monkeypatch, _reply("A SYN opens", stop_reason=stop_reason))
    reply = model.answer_plain("What is a SYN?", 64)
    assert (reply.text, reply.cut_off) == ("A SYN opens", cut_off)
    assert (reply.prompt_tokens, reply.answer_tokens, reply.model_load_ms) == (2551, 150, None)
    assert reply.generation_ms is not None
    assert model.version == "claude-haiku-5-5"


@pytest.mark.parametrize("stop_reason", ["max_tokens", "end_turn"])
@pytest.mark.parametrize("text", [None, "", " \n"])
def test_a_plain_reply_with_no_text(monkeypatch, stop_reason, text):
    model, _ = _model(monkeypatch, _reply(text, stop_reason=stop_reason))
    with pytest.raises(ModelResponseError, match=f"has no text \\(stop reason {stop_reason}\\)"):
        model.answer_plain("What is a SYN?", 64)


@pytest.mark.parametrize("text", [None, "I won't"])
def test_a_plain_refusal(monkeypatch, text):
    model, _ = _model(monkeypatch, _reply(text, stop_reason="refusal"))
    with pytest.raises(ModelResponseError, match="declined to answer"):
        model.answer_plain("What is a SYN?", 64)


def test_a_plain_error_that_repeats_the_key(monkeypatch):
    model, _ = _model(monkeypatch, _status_error("AuthenticationError", 401, f"invalid x-api-key {KEY}"))
    with pytest.raises(ModelUnavailableError) as raised:
        model.answer_plain("What is a SYN?", 64)
    assert str(raised.value).endswith("invalid x-api-key ***")


def test_the_plain_call_is_retried_and_sends_no_system_prompt_or_schema(monkeypatch):
    model, sent = _over_http(monkeypatch, _overloaded(), httpx2.Response(200, json=_message_body()))
    assert model.answer_plain("What is a SYN?", 64).cut_off is False
    assert len(sent) == 2
    for request in sent:
        assert json.loads(request.content) == {
            "model": "claude-haiku-5-5",
            "max_tokens": 64,
            "messages": [{"role": "user", "content": "What is a SYN?"}],
            "thinking": {"type": "disabled"},
            "output_config": {"effort": "low"},
        }
