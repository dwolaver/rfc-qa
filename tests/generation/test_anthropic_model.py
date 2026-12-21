"""The Anthropic answer step, with fake clients: no test calls Anthropic.

Most tests replace the SDK client with a fake whose ``messages.create`` returns or raises. The
retry tests use the real SDK client over a mock HTTP transport, so that the SDK's own retries are
what is tested, and the tests of the waits use the package's own client against a fake on loopback.
"""

import asyncio
import dataclasses
import email.utils
import http.server
import json
import socket
import threading
import time
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from anthropic import _base_client

from rfc_qa.errors import ModelResponseError, ModelUnavailableError
from rfc_qa.generation import anthropic_model
from rfc_qa.generation.answer_generator import _ANSWER_SCHEMA, build_messages
from rfc_qa.generation.anthropic_model import (
    MAX_RETRIES,
    AnthropicModel,
    AnthropicSettings,
    Tries,
    strict_schema,
)
from rfc_qa.provider_text import PLACEHOLDER, redacting
from scripts import answer_models
from tests.fake_providers import AsyncFake, anthropic_error, anthropic_message, serve_replies
from tests.test_fake_anthropic import get as fake_get
from tests.test_query import CHUNKS

# The real client function, before the autouse fixture replaces it.
REAL_CLIENT = anthropic_model._client

KEY = "sk-ant-test-0123456789"
SETTINGS = AnthropicSettings(
    model="claude-haiku-5-5",
    effort="low",
    timeout_seconds=15,
    deadline_seconds=30,
    chars_per_token=1.0,
    max_prompt_tokens=100000,
)
ANSWER = '{"found": true, "answer": "Not found.", "citations": ["P1"]}'
MESSAGES = build_messages("What does a 404 status code mean?", CHUNKS)


class FakeClient:
    """An SDK client whose one call returns or raises each of ``outcomes`` in turn, recording requests.
    ``built`` holds the async clients put in front of it, one for each call, with what each was given."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.requests = []
        self.built = []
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


def _model(monkeypatch, *outcomes, settings=SETTINGS):
    client = FakeClient(*outcomes)

    def fake_client(api_key, timeout_seconds, tries):
        fake = AsyncFake(client, tries)
        client.built.append((api_key, timeout_seconds, fake))
        return fake

    monkeypatch.setattr(anthropic_model, "_client", fake_client)
    model = AnthropicModel(settings, KEY)
    # Building the model, as the readiness check does, makes no client.
    assert client.built == []
    return model, client


def _request(retries=MAX_RETRIES):
    """A request as the SDK sends it, which carries how many retries came before it."""
    headers = {} if retries is None else {"x-stainless-retry-count": str(retries)}
    return httpx2.Request("POST", "https://api.anthropic.com/v1/messages", headers=headers)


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


def test_each_call_builds_its_own_client_with_the_try_timeout_and_closes_it(monkeypatch):
    model, client = _model(monkeypatch, _reply(), _reply())
    model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    model.answer_plain("What is a SYN?", 64)
    assert [(key, timeout) for key, timeout, _ in client.built] == [(KEY, 15), (KEY, 15)]
    assert [fake.closed for _, _, fake in client.built] == [True, True]


def test_the_client_is_closed_after_an_error(monkeypatch):
    model, client = _model(monkeypatch, anthropic.APIConnectionError(request=_request()))
    with pytest.raises(ModelUnavailableError):
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert [fake.closed for _, _, fake in client.built] == [True]


def test_the_real_client_is_async_with_the_sdks_two_retries_and_the_timeout():
    client = REAL_CLIENT(KEY, 15, Tries())
    assert isinstance(client, anthropic.AsyncAnthropic)
    assert (client.max_retries, client.timeout) == (MAX_RETRIES, 15) == (2, 15)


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
            "Anthropic didn't answer after 3 tries. The last problem: no reply within 15 seconds "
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


def test_no_number_of_tries_when_the_sdk_recorded_none(monkeypatch):
    model, _ = _model(monkeypatch, anthropic.APIConnectionError(request=_request(retries=None)))
    with pytest.raises(ModelUnavailableError) as raised:
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert str(raised.value).startswith("Anthropic didn't answer. The last problem: can't connect")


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


def test_clean_takes_the_key_out(monkeypatch):
    model, _ = _model(monkeypatch)
    assert model.clean(f"bad {KEY} key") == "bad *** key"
    assert model.clean("no key here") == "no key here"


@pytest.mark.parametrize(
    ("question", "said", "shown"),
    [
        (f"visitor {KEY} text", f"bad: visitor {KEY} text.", f"bad: {PLACEHOLDER}."),
        ("ant", f"bad: {KEY}.", "bad: ***."),
        (KEY, f"bad: {KEY}.", "bad: ***."),
        ("0123456789 text", f"bad: {KEY} text.", "bad: ***."),
        ("visitor sk-ant", f"bad: visitor {KEY}.", f"bad: {PLACEHOLDER}."),
        ("ant", f"ant, {KEY}, ant", f"{PLACEHOLDER}, ***, {PLACEHOLDER}"),
    ],
    ids=["key in question", "question in key", "the same", "over its end", "over its start", "apart"],
)
def test_a_quote_that_overlaps_the_key_from_the_scenario(monkeypatch, question, said, shown):
    model, _ = _model(monkeypatch)
    with redacting(question):
        assert model.clean(said) == shown


@pytest.mark.parametrize("question", [None, "ant"])
def test_a_key_across_the_cut(monkeypatch, question):
    model, _ = _model(monkeypatch)
    with redacting(question):
        shown = model.clean("x" * 280 + " " + KEY)
    assert shown == "x" * 280 + " ***"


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

    def client(api_key, timeout_seconds, tries):
        transport = httpx2.MockTransport(handle)
        return anthropic.AsyncAnthropic(
            api_key=api_key,
            max_retries=MAX_RETRIES,
            timeout=timeout_seconds,
            http_client=httpx2.AsyncClient(transport=transport),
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


# --- The longest wait, and the tries made, with the package's client on loopback ---


@pytest.fixture
def waits(monkeypatch):
    """The waits the SDK's async client makes between tries, recorded in place of being slept through."""
    recorded: list[float] = []

    async def sleep(seconds):
        recorded.append(seconds)

    monkeypatch.setattr(_base_client, "anyio", SimpleNamespace(sleep=sleep))
    return recorded


@pytest.fixture
def loopback(monkeypatch):
    """Make a model whose real client asks a fake on loopback, which gives ``replies`` in turn."""
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(anthropic_model, "_client", REAL_CLIENT)
    servers = []

    def make(*replies, timeout_seconds=60.0, deadline_seconds=120.0, delay=0.0):
        """``delay`` is how long each reply waits, or a list of the waits in turn."""
        sent = []

        def respond(path, body):
            sent.append(body)
            waits = delay if isinstance(delay, list) else [delay]
            time.sleep(waits[min(len(sent), len(waits)) - 1])
            return replies[min(len(sent), len(replies)) - 1]

        server = serve_replies(respond)
        monkeypatch.setenv("ANTHROPIC_BASE_URL", server.__enter__())
        servers.append(server)
        settings = AnthropicSettings(
            "claude-haiku-5-5", "low", timeout_seconds, deadline_seconds, 1.0, 100000
        )
        return AnthropicModel(settings, KEY), sent

    yield make
    for server in servers:
        server.__exit__(None, None, None)


def _asked(headers, status=429):
    return status, headers, anthropic_error("rate limited")


def _answered():
    return 200, {}, anthropic_message(ANSWER)


def _failed(model):
    with pytest.raises(ModelUnavailableError) as raised:
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    return str(raised.value)


def test_a_short_wait_asked_from_the_scenario(loopback, waits):
    model, sent = loopback(_asked({"retry-after": "6"}), _answered())
    assert model.answer(MESSAGES, _ANSWER_SCHEMA, 512).text == ANSWER
    assert (len(sent), waits) == (2, [6.0])


@pytest.mark.parametrize("asked", ["8", "8.0"])
def test_a_wait_of_exactly_the_cap_is_waited(loopback, waits, asked):
    model, sent = loopback(_asked({"retry-after": asked}), _answered())
    assert model.answer(MESSAGES, _ANSWER_SCHEMA, 512).text == ANSWER
    assert (len(sent), waits) == (2, [8.0])


LONG_WAITS = {
    "seconds": lambda: {"retry-after": "60"},
    "just over": lambda: {"retry-after": "8.2"},
    "milliseconds": lambda: {"retry-after-ms": "60000"},
    "milliseconds and shorter seconds": lambda: {"retry-after-ms": "60000", "retry-after": "1"},
    "seconds and shorter milliseconds": lambda: {"retry-after-ms": "1", "retry-after": "60"},
    "a date": lambda: {"retry-after": email.utils.formatdate(time.time() + 90, usegmt=True)},
    "a date too large to convert": lambda: {"retry-after": "Fri, 01 Jan 99999999999999999999 00:00:00 GMT"},
    "inf": lambda: {"retry-after": "inf"},
    "told to retry": lambda: {"retry-after": "60", "x-should-retry": "true"},
}


@pytest.mark.parametrize("status", [429, 529])
@pytest.mark.parametrize("headers", LONG_WAITS.values(), ids=LONG_WAITS.keys())
def test_a_long_wait_asked_from_the_scenario(loopback, waits, status, headers):
    model, sent = loopback(_asked(headers(), status))
    message = _failed(model)
    assert (len(sent), waits) == (1, [])
    assert message.startswith("Anthropic didn't answer after 1 try. It asked for a wait of ")
    assert "more than the 8 allowed" in message


def test_gave_up_at_once_from_the_scenario(loopback, waits):
    model, _ = loopback(_asked({"retry-after": "60"}))
    message = _failed(model)
    assert message.startswith(
        "Anthropic didn't answer after 1 try. It asked for a wait of 60 seconds, more than the 8 allowed. "
        "The last problem: HTTP 429: "
    )
    assert "rate limited" in message


def test_a_long_wait_on_a_later_try_counts_the_tries(loopback, waits):
    model, sent = loopback(_asked({"retry-after": "2"}), _asked({"retry-after": "30"}))
    assert _failed(model).startswith("Anthropic didn't answer after 2 tries. It asked for a wait of 30 ")
    assert (len(sent), waits) == (2, [2.0])


@pytest.mark.parametrize("asked", ["soon", "nan", "", "-5", "0"])
def test_a_wait_that_cant_be_read_from_the_scenario(loopback, waits, asked):
    model, sent = loopback(_asked({"retry-after": asked}))
    assert "after 3 tries" in _failed(model)
    assert len(sent) == 3
    assert len(waits) == MAX_RETRIES
    assert all(0 < wait <= 8 for wait in waits)


def test_all_tries_used_from_the_scenario(loopback, waits):
    model, sent = loopback(_asked({}, 500))
    assert _failed(model).startswith("Anthropic didn't answer after 3 tries. The last problem: HTTP 500: ")
    assert len(sent) == 3


def test_all_tries_used_when_it_cant_connect_from_the_scenario(loopback, waits, monkeypatch):
    loopback()
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))  # bound and not listening, so connecting is refused
        monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{closed.getsockname()[1]}")
        message = _failed(AnthropicModel(SETTINGS, KEY))
    assert message.startswith("Anthropic didn't answer after 3 tries. The last problem: can't connect")
    assert len(waits) == MAX_RETRIES


def test_all_tries_timed_out(loopback, waits):
    model, sent = loopback(_answered(), timeout_seconds=0.2, delay=0.5)
    assert _failed(model).startswith("Anthropic didn't answer after 3 tries. The last problem: no reply")
    assert len(sent) == 3


def test_told_not_to_retry_from_the_scenario(loopback, waits):
    model, sent = loopback(_asked({"x-should-retry": "false"}, 500))
    assert _failed(model).startswith("Anthropic didn't answer after 1 try. The last problem: HTTP 500: ")
    assert (len(sent), waits) == (1, [])


def test_told_to_retry_with_a_short_wait(loopback, waits):
    model, sent = loopback(_asked({"retry-after": "3", "x-should-retry": "true"}), _answered())
    assert model.answer(MESSAGES, _ANSWER_SCHEMA, 512).text == ANSWER
    assert (len(sent), waits) == (2, [3.0])


def test_the_hook_leaves_the_request_as_it_was(loopback, waits):
    model, sent = loopback(_asked({"retry-after": "1"}), _answered())
    model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert sent == [json.loads(json.dumps(model.request(MESSAGES, _ANSWER_SCHEMA, 512)))] * 2


def test_the_clients_connections_close_with_it():
    async def use():
        async with REAL_CLIENT(KEY, 15, Tries()) as client:
            connections = client._client
            assert not connections.is_closed
        return connections

    assert asyncio.run(use()).is_closed


# --- The deadline on the whole call ---

# A deadline short enough for a test, and the settings that carry it.
SHORT = 0.2
SHORT_DEADLINE = dataclasses.replace(SETTINGS, deadline_seconds=SHORT)


async def _never():
    await asyncio.sleep(3600)


def test_a_call_that_never_answers_fails_at_the_deadline(monkeypatch):
    model, client = _model(monkeypatch, _never(), settings=SHORT_DEADLINE)
    start = time.perf_counter()
    with pytest.raises(ModelUnavailableError) as raised:
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert SHORT <= time.perf_counter() - start < SHORT + 1
    assert str(raised.value) == (
        "Anthropic didn't answer within 0.2 seconds (llm.anthropic.deadline_seconds), after 1 try."
    )
    assert [fake.closed for _, _, fake in client.built] == [True]


def test_an_answer_without_the_rfcs_has_the_same_deadline(monkeypatch):
    model, client = _model(monkeypatch, _never(), settings=SHORT_DEADLINE)
    with pytest.raises(ModelUnavailableError) as raised:
        model.answer_plain("What is a SYN?", 64)
    assert "within 0.2 seconds (llm.anthropic.deadline_seconds)" in str(raised.value)
    assert [fake.closed for _, _, fake in client.built] == [True]


def test_an_answer_within_the_deadline_is_unaffected(monkeypatch):
    model, _ = _model(monkeypatch, _reply(), settings=SHORT_DEADLINE)
    assert model.answer(MESSAGES, _ANSWER_SCHEMA, 512).text == ANSWER


def test_no_try_counted_gives_no_number(monkeypatch):
    model = AnthropicModel(SHORT_DEADLINE, KEY)

    class Silent:
        """A client that never sends, so no try is counted."""

        messages = SimpleNamespace(create=lambda **request: _never())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            pass

    monkeypatch.setattr(anthropic_model, "_client", lambda api_key, timeout_seconds, tries: Silent())
    with pytest.raises(ModelUnavailableError) as raised:
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert str(raised.value) == "Anthropic didn't answer within 0.2 seconds (llm.anthropic.deadline_seconds)."


def test_building_the_client_counts_toward_the_deadline(monkeypatch):
    """A build as slow as the SDK's first import uses up the deadline: a reply that would come within
    the deadline counted from the build's end doesn't, and the client is still closed."""
    model = AnthropicModel(SHORT_DEADLINE, KEY)
    client = FakeClient(asyncio.sleep(SHORT / 2, result=_reply()))
    built = []

    def slow_client(api_key, timeout_seconds, tries):
        time.sleep(SHORT * 1.5)
        built.append(AsyncFake(client, tries))
        return built[-1]

    monkeypatch.setattr(anthropic_model, "_client", slow_client)
    with pytest.raises(
        ModelUnavailableError, match=r"within 0\.2 seconds \(llm\.anthropic\.deadline_seconds\)"
    ):
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)
    assert [fake.closed for fake in built] == [True]


def test_a_timeout_raised_inside_the_call_is_not_the_deadline(monkeypatch):
    """Only the deadline's own TimeoutError is the deadline. Another isn't Anthropic's failure either,
    so it's raised as it is, as any unknown exception is."""
    model, _ = _model(monkeypatch, TimeoutError("not the deadline"))
    with pytest.raises(TimeoutError, match="not the deadline"):
        model.answer(MESSAGES, _ANSWER_SCHEMA, 512)


def test_a_hung_try_is_retried_within_the_deadline(loopback, waits):
    """The first try gets no reply within its timeout, the second is answered: the real SDK retries."""
    model, sent = loopback(_answered(), timeout_seconds=0.3, deadline_seconds=10.0, delay=[1.0, 0.0])
    assert model.answer(MESSAGES, _ANSWER_SCHEMA, 512).text == ANSWER
    assert len(sent) == 2


def test_the_deadline_during_the_second_try_counts_two(loopback, waits):
    model, _ = loopback(_answered(), timeout_seconds=0.3, deadline_seconds=0.5, delay=2.0)
    start = time.perf_counter()
    message = _failed(model)
    assert time.perf_counter() - start < 1.5
    assert message == (
        "Anthropic didn't answer within 0.5 seconds (llm.anthropic.deadline_seconds), after 2 tries."
    )


def test_tries_past_the_deadline_are_never_started(loopback, waits):
    """Every try hangs: the deadline ends the call before the tries run out, and none starts after."""
    model, sent = loopback(_answered(), timeout_seconds=0.3, deadline_seconds=0.5, delay=2.0)
    _failed(model)
    time.sleep(1.0)
    assert len(sent) == 2


@pytest.fixture
def fake_anthropic_port(monkeypatch):
    """The fake Anthropic on a free port in this process, trickling a byte every 0.1 s for 10 s."""
    from tests import fake_anthropic

    monkeypatch.setattr(fake_anthropic, "_count", 0)
    monkeypatch.setattr(fake_anthropic, "_in_flight", 0)
    monkeypatch.setattr(fake_anthropic, "_tries", [])
    monkeypatch.setattr(fake_anthropic, "TRICKLE_SECONDS", 10.0)
    monkeypatch.setattr(fake_anthropic, "TRICKLE_INTERVAL", 0.1)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), fake_anthropic.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def test_a_trickling_reply_is_stopped_at_the_deadline_and_its_connection_closed(
    fake_anthropic_port, monkeypatch
):
    """The real SDK against the fake Anthropic on this machine. Each byte comes well within a try's
    timeout, so only the deadline can end the call. The fake then sees the connection close."""
    fake = fake_anthropic_port
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{fake}")
    monkeypatch.setattr(anthropic_model, "_client", REAL_CLIENT)
    settings = dataclasses.replace(SETTINGS, timeout_seconds=0.5, deadline_seconds=1.0)
    model = AnthropicModel(settings, KEY)
    trickling = build_messages("A TRICKLE question", CHUNKS)

    start = time.perf_counter()
    with pytest.raises(ModelUnavailableError) as raised:
        model.answer(trickling, _ANSWER_SCHEMA, 512)
    assert 1.0 <= time.perf_counter() - start < 2.0
    assert str(raised.value) == (
        "Anthropic didn't answer within 1 seconds (llm.anthropic.deadline_seconds), after 1 try."
    )
    # The fake stops trickling once a write meets the closed connection, a byte or two later.
    for _ in range(50):
        if fake_get(fake, "/count") == {"count": 0, "in_flight": 0}:
            break
        time.sleep(0.05)
    assert fake_get(fake, "/count") == {"count": 0, "in_flight": 0}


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
