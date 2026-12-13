import json
import logging
from collections.abc import Callable
from types import SimpleNamespace

import anthropic
import httpx2
import openai
import pytest
from google.genai import errors as genai_errors

from rfc_qa.errors import ModelResponseError, ModelUnavailableError
from rfc_qa.generation import answer_generator
from rfc_qa.generation.answer_generator import build_messages
from scripts import answer_models
from scripts.answer_models import Candidate, CandidateError, HostedModel
from tests.generation.test_answer_generator import CHUNKS

KEY = "sk-test-secret-key-123"
MESSAGES = build_messages("What does 404 mean?", CHUNKS)
SCHEMA = answer_generator._ANSWER_SCHEMA
ANSWER = json.dumps({"found": True, "answer": "Gone.", "citations": ["P1"]})

ANTHROPIC = Candidate("anthropic", "claude-test", {"thinking": {"type": "disabled"}}, None, 0, fixed=True)
OPENAI = Candidate("openai", "gpt-test", {"reasoning_effort": "none"}, 0.0, 0, fixed=True)
GOOGLE = Candidate("google", "gemini-test", {"thinking_budget": 0}, 0.0, 0, fixed=True)
GOOGLE_THINKING = Candidate("google", "gemini-think", {"thinking_level": "minimal"}, None, 256, fixed=True)


class FakeClient:
    """An SDK client whose one call returns or raises each of ``outcomes`` in turn, recording requests."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []
        self.messages = SimpleNamespace(create=self._call)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._call))
        self.models = SimpleNamespace(generate_content=self._call)

    def _call(self, **request):
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture
def waits(monkeypatch):
    waited: list[float] = []
    monkeypatch.setattr(answer_models, "_sleep", waited.append)
    return waited


def _model(monkeypatch, entry, *outcomes):
    client = FakeClient(outcomes)
    built = []

    def fake_client(provider, api_key, timeout_seconds):
        built.append((provider, api_key, timeout_seconds))
        return client

    monkeypatch.setattr(answer_models, "_client", fake_client)
    model = HostedModel(entry, KEY, 120)
    assert built == [(entry.provider, KEY, 120)]
    return model, client


def _anthropic_reply(text=ANSWER, *, model="claude-test-20261201", input_tokens=2400, output_tokens=180):
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking="..."), SimpleNamespace(type="text", text=text)],
        model=model,
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
    )


def _openai_reply(content=ANSWER, *, refusal=None, finish_reason="stop", model="gpt-test-2026-12-01"):
    message = SimpleNamespace(content=content, refusal=refusal)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason=finish_reason)],
        model=model,
        usage=SimpleNamespace(prompt_tokens=2400, completion_tokens=180),
    )


def _google_reply(text=ANSWER, *, thoughts=40, model_version="gemini-test-001", parts=None):
    parts = (
        [SimpleNamespace(text="thinking", thought=True), SimpleNamespace(text=text, thought=None)]
        if parts is None
        else parts
    )
    return SimpleNamespace(
        candidates=[SimpleNamespace(content=SimpleNamespace(parts=parts), finish_reason="STOP")],
        prompt_feedback=None,
        model_version=model_version,
        usage_metadata=SimpleNamespace(
            prompt_token_count=2400, candidates_token_count=140, thoughts_token_count=thoughts
        ),
    )


def _request(url="https://api.example/v1"):
    return httpx2.Request("POST", url)


def _status_error(sdk, cls, status, message, headers=None):
    response = httpx2.Response(status, request=_request(), headers=headers or {})
    return getattr(sdk, cls)(message, response=response, body=None)


def _google_error(cls, status, message, headers=None):
    response = httpx2.Response(status, request=_request(), headers=headers or {})
    return getattr(genai_errors, cls)(status, {"error": {"code": status, "message": message}}, response)


# --- Requests ---


def test_anthropic_request(monkeypatch):
    model, client = _model(monkeypatch, ANTHROPIC, _anthropic_reply())
    model.answer(MESSAGES, SCHEMA, 512)
    assert client.requests == [
        {
            "model": "claude-test",
            "max_tokens": 512,
            "system": MESSAGES[0]["content"],
            "messages": [{"role": "user", "content": MESSAGES[1]["content"]}],
            "output_config": {
                "format": {"type": "json_schema", "schema": {**SCHEMA, "additionalProperties": False}}
            },
            "thinking": {"type": "disabled"},
        }
    ]


def test_anthropic_effort_goes_in_the_output_config(monkeypatch):
    entry = Candidate("anthropic", "claude-test", {"effort": "low"}, fixed=True)
    model, client = _model(monkeypatch, entry, _anthropic_reply())
    model.answer(MESSAGES, SCHEMA, 512)
    request = client.requests[0]
    assert request["output_config"]["effort"] == "low"
    assert "thinking" not in request
    assert "temperature" not in request


def test_openai_request(monkeypatch):
    model, client = _model(monkeypatch, OPENAI, _openai_reply())
    model.answer(MESSAGES, SCHEMA, 512)
    assert client.requests == [
        {
            "model": "gpt-test",
            "messages": MESSAGES,
            "max_completion_tokens": 512,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "answer",
                    "strict": True,
                    "schema": {**SCHEMA, "additionalProperties": False},
                },
            },
            "temperature": 0.0,
            "reasoning_effort": "none",
        }
    ]


def test_openai_request_without_temperature_or_reasoning(monkeypatch):
    model, client = _model(monkeypatch, Candidate("openai", "gpt-test", fixed=True), _openai_reply())
    model.answer(MESSAGES, SCHEMA, 512)
    assert "temperature" not in client.requests[0]
    assert "reasoning_effort" not in client.requests[0]


def test_google_request(monkeypatch):
    model, client = _model(monkeypatch, GOOGLE, _google_reply())
    model.answer(MESSAGES, SCHEMA, 512)
    request = client.requests[0]
    assert (request["model"], request["contents"]) == ("gemini-test", MESSAGES[1]["content"])
    config = request["config"]
    assert config.system_instruction == MESSAGES[0]["content"]
    assert (config.temperature, config.max_output_tokens) == (0.0, 512)
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == {**SCHEMA, "additionalProperties": False}
    assert config.thinking_config.thinking_budget == 0


def test_reasoning_allowance_is_added_to_the_limit(monkeypatch):
    model, client = _model(monkeypatch, GOOGLE_THINKING, _google_reply())
    model.answer(MESSAGES, SCHEMA, 512)
    config = client.requests[0]["config"]
    assert config.max_output_tokens == 768
    assert config.temperature is None
    assert config.thinking_config.thinking_level.value == "MINIMAL"


# --- Replies ---


def test_anthropic_reply_is_read(monkeypatch):
    model, _ = _model(monkeypatch, ANTHROPIC, _anthropic_reply())
    reply = model.answer(MESSAGES, SCHEMA, 512)
    assert (reply.text, reply.prompt_tokens, reply.answer_tokens, reply.model_load_ms) == (
        ANSWER,
        2400,
        180,
        None,
    )
    assert isinstance(reply.generation_ms, int)
    assert model.version == "claude-test-20261201"


def test_openai_reply_is_read(monkeypatch):
    model, _ = _model(monkeypatch, OPENAI, _openai_reply())
    reply = model.answer(MESSAGES, SCHEMA, 512)
    assert (reply.text, reply.prompt_tokens, reply.answer_tokens) == (ANSWER, 2400, 180)
    assert model.version == "gpt-test-2026-12-01"


def test_google_reply_adds_thinking_tokens_reported_apart(monkeypatch):
    model, _ = _model(monkeypatch, GOOGLE, _google_reply(thoughts=40))
    reply = model.answer(MESSAGES, SCHEMA, 512)
    assert (reply.text, reply.prompt_tokens, reply.answer_tokens) == (ANSWER, 2400, 180)
    assert model.version == "gemini-test-001"


def test_google_reply_without_thinking_tokens(monkeypatch):
    model, _ = _model(monkeypatch, GOOGLE, _google_reply(thoughts=None))
    assert model.answer(MESSAGES, SCHEMA, 512).answer_tokens == 140


@pytest.mark.parametrize(
    ("entry", "reply"),
    [
        (ANTHROPIC, SimpleNamespace(content=[], model="m", stop_reason="refusal", usage=None)),
        (OPENAI, _openai_reply(content=None, finish_reason="length")),
        (OPENAI, _openai_reply(content=None, refusal="I can't help with that.")),
        (GOOGLE, _google_reply(parts=[])),
        (GOOGLE, SimpleNamespace(candidates=None, prompt_feedback=SimpleNamespace(block_reason="SAFETY"))),
    ],
)
def test_reply_without_text_is_not_an_answer(monkeypatch, entry, reply):
    model, _ = _model(monkeypatch, entry, reply)
    with pytest.raises(ModelResponseError, match=entry.provider):
        model.answer(MESSAGES, SCHEMA, 512)


# --- Retries ---


RETRIED: list[tuple[Candidate, Callable[[], Exception], Callable[[], object]]] = [
    (ANTHROPIC, lambda: _status_error(anthropic, "RateLimitError", 429, "rate limited"), _anthropic_reply),
    (ANTHROPIC, lambda: _status_error(anthropic, "InternalServerError", 529, "overloaded"), _anthropic_reply),
    (ANTHROPIC, lambda: anthropic.APITimeoutError(request=_request()), _anthropic_reply),
    (ANTHROPIC, lambda: anthropic.APIConnectionError(request=_request()), _anthropic_reply),
    (OPENAI, lambda: _status_error(openai, "RateLimitError", 429, "rate limited"), _openai_reply),
    (OPENAI, lambda: _status_error(openai, "InternalServerError", 500, "server error"), _openai_reply),
    (OPENAI, lambda: openai.APITimeoutError(request=_request()), _openai_reply),
    (OPENAI, lambda: openai.APIConnectionError(request=_request()), _openai_reply),
    (GOOGLE, lambda: _google_error("ClientError", 429, "resource exhausted"), _google_reply),
    (GOOGLE, lambda: _google_error("ServerError", 503, "unavailable"), _google_reply),
    (GOOGLE, lambda: httpx2.ReadTimeout("slow"), _google_reply),
    (GOOGLE, lambda: httpx2.RemoteProtocolError("dropped"), _google_reply),
]


@pytest.mark.parametrize(("entry", "error", "reply"), RETRIED)
def test_busy_provider_is_retried_then_answers(monkeypatch, waits, entry, error, reply):
    model, client = _model(monkeypatch, entry, error(), reply())
    assert model.answer(MESSAGES, SCHEMA, 512).text == ANSWER
    assert waits == [5]
    assert len(client.requests) == 2


@pytest.mark.parametrize(("entry", "error", "reply"), RETRIED)
def test_running_out_of_tries_is_unavailable(monkeypatch, waits, entry, error, reply):
    model, client = _model(monkeypatch, entry, *(error() for _ in range(4)))
    with pytest.raises(ModelUnavailableError, match=f"^{entry.provider} didn't answer after 4 tries"):
        model.answer(MESSAGES, SCHEMA, 512)
    assert waits == [5, 20, 60]
    assert len(client.requests) == 4


@pytest.mark.parametrize(("header", "wait"), [("3", 3.0), ("119", 119.0), ("120", 5), ("soon", 5)])
def test_retry_after_under_the_limit_is_used(monkeypatch, waits, header, wait):
    error = _status_error(anthropic, "RateLimitError", 429, "slow down", {"retry-after": header})
    model, _ = _model(monkeypatch, ANTHROPIC, error, _anthropic_reply())
    model.answer(MESSAGES, SCHEMA, 512)
    assert waits == [wait]


def test_google_retry_after_is_used(monkeypatch, waits):
    error = _google_error("ClientError", 429, "slow down", {"retry-after": "7"})
    model, _ = _model(monkeypatch, GOOGLE, error, _google_reply())
    model.answer(MESSAGES, SCHEMA, 512)
    assert waits == [7.0]


def test_time_is_the_successful_calls(monkeypatch, waits):
    clock = iter([0.0, 50.0, 50.25])
    monkeypatch.setattr("scripts.answer_models.time.perf_counter", lambda: next(clock))
    error = _status_error(openai, "RateLimitError", 429, "slow down")
    model, _ = _model(monkeypatch, OPENAI, error, _openai_reply())
    assert model.answer(MESSAGES, SCHEMA, 512).generation_ms == 250


def test_retry_is_logged(monkeypatch, waits, caplog):
    caplog.set_level(logging.INFO, logger="rfc_qa")
    error = _status_error(openai, "RateLimitError", 429, "slow down")
    model, _ = _model(monkeypatch, OPENAI, error, _openai_reply())
    model.answer(MESSAGES, SCHEMA, 512)
    assert caplog.messages == ["openai: HTTP 429: slow down. Trying again in 5 seconds."]


# --- Refusals ---


@pytest.mark.parametrize(
    ("entry", "error", "message"),
    [
        (
            ANTHROPIC,
            lambda: _status_error(anthropic, "AuthenticationError", 401, "invalid x-api-key"),
            r"anthropic refused access with the key in ANTHROPIC_API_KEY \(HTTP 401\)",
        ),
        (
            OPENAI,
            lambda: _status_error(openai, "AuthenticationError", 401, "Incorrect API key provided"),
            r"openai refused access with the key in OPENAI_API_KEY \(HTTP 401\)",
        ),
        (
            GOOGLE,
            lambda: _google_error("ClientError", 400, "API key not valid. Please pass a valid API key."),
            r"google refused access with the key in GEMINI_API_KEY \(HTTP 400\)",
        ),
        (
            ANTHROPIC,
            lambda: _status_error(anthropic, "NotFoundError", 404, "model: claude-test"),
            r"anthropic doesn't have the model 'claude-test' \(HTTP 404\)",
        ),
        (
            OPENAI,
            lambda: _status_error(openai, "BadRequestError", 400, "The model `gpt-test` does not exist"),
            r"openai doesn't have the model 'gpt-test' \(HTTP 400\)",
        ),
        (
            GOOGLE,
            lambda: _google_error("ClientError", 404, "models/gemini-test is not found"),
            r"google doesn't have the model 'gemini-test' \(HTTP 404\)",
        ),
        (
            OPENAI,
            lambda: _status_error(openai, "BadRequestError", 400, "Invalid schema for response_format"),
            r"openai refused the request with HTTP 400: Invalid schema",
        ),
    ],
)
def test_refusal_is_unavailable_at_once(monkeypatch, waits, entry, error, message):
    model, client = _model(monkeypatch, entry, error())
    with pytest.raises(ModelUnavailableError, match=message):
        model.answer(MESSAGES, SCHEMA, 512)
    assert waits == []
    assert len(client.requests) == 1


def test_other_exception_is_raised_as_is(monkeypatch):
    model, _ = _model(monkeypatch, OPENAI, KeyError("bug"))
    with pytest.raises(KeyError):
        model.answer(MESSAGES, SCHEMA, 512)


# --- The key ---


@pytest.mark.parametrize(
    "error",
    [
        lambda: _status_error(anthropic, "AuthenticationError", 401, f"bad key {KEY}"),
        lambda: _google_error("ClientError", 400, f"API key not valid: {KEY}"),
        lambda: _status_error(openai, "BadRequestError", 400, f"request with {KEY} refused"),
    ],
)
def test_key_repeated_by_a_refusal_is_taken_out(monkeypatch, error):
    exc = error()
    entry = (
        ANTHROPIC
        if isinstance(exc, anthropic.APIError)
        else GOOGLE
        if isinstance(exc, genai_errors.APIError)
        else OPENAI
    )
    model, _ = _model(monkeypatch, entry, exc)
    with pytest.raises(ModelUnavailableError) as excinfo:
        model.answer(MESSAGES, SCHEMA, 512)
    assert KEY not in str(excinfo.value)
    assert "***" in str(excinfo.value)
    assert excinfo.value.__cause__ is None


def test_key_repeated_by_a_busy_provider_is_taken_out(monkeypatch, waits, caplog):
    caplog.set_level(logging.DEBUG)
    errors = [_status_error(openai, "InternalServerError", 500, f"failed for {KEY}") for _ in range(4)]
    model, _ = _model(monkeypatch, OPENAI, *errors)
    with pytest.raises(ModelUnavailableError) as excinfo:
        model.answer(MESSAGES, SCHEMA, 512)
    assert KEY not in str(excinfo.value)
    assert all(KEY not in message for message in caplog.messages)


def test_key_is_not_in_the_backends_repr(monkeypatch):
    model, _ = _model(monkeypatch, OPENAI, _openai_reply())
    assert KEY not in repr(model)
    assert KEY not in model.description


# --- Naming a candidate (task 2.3) ---


@pytest.fixture
def fixed_candidates(monkeypatch):
    table = {(entry.provider, entry.model): entry for entry in (ANTHROPIC, OPENAI, GOOGLE)}
    monkeypatch.setattr(answer_models, "CANDIDATES", table)
    monkeypatch.setattr(answer_models, "_client", lambda provider, api_key, timeout: FakeClient([]))
    return table


def test_resolve_builds_the_named_candidate(fixed_candidates):
    model = answer_models.resolve("openai:gpt-test", 120, {"OPENAI_API_KEY": KEY})
    assert model.entry is OPENAI


@pytest.mark.parametrize(
    "value", ["mistral:large", "anthropic", "anthropic:", "anthropic: ", ":gpt", "ollama:llama3.2"]
)
def test_provider_not_offered(fixed_candidates, value):
    with pytest.raises(CandidateError, match="one of the providers anthropic, openai, google"):
        answer_models.resolve(value, 120, {})


def test_model_not_in_the_table_is_refused(fixed_candidates):
    with pytest.raises(CandidateError, match=r"openai:gpt-other isn't a candidate.*openai:gpt-test"):
        answer_models.resolve("openai:gpt-other", 120, {"OPENAI_API_KEY": KEY})


def test_candidate_not_yet_fixed_is_refused(monkeypatch):
    entry = Candidate("openai", "gpt-test")
    monkeypatch.setattr(answer_models, "CANDIDATES", {("openai", "gpt-test"): entry})
    with pytest.raises(CandidateError, match="aren't fixed yet"):
        answer_models.resolve("openai:gpt-test", 120, {"OPENAI_API_KEY": KEY})


def test_the_committed_table_has_one_candidate_per_provider():
    assert sorted(provider for provider, _ in answer_models.CANDIDATES) == ["anthropic", "google", "openai"]
    for (provider, model), entry in answer_models.CANDIDATES.items():
        assert (entry.provider, entry.model) == (provider, model)
        assert set(entry.reasoning) <= answer_models.PROVIDERS[provider].reasoning_keys
        assert entry.fixed


@pytest.mark.parametrize(
    "entry",
    [
        Candidate("anthropic", "claude-test", {"reasoning_effort": "none"}, fixed=True),
        Candidate("anthropic", "claude-test", temperature=0.0, fixed=True),
    ],
)
def test_setting_a_provider_doesnt_take_is_refused(monkeypatch, entry):
    monkeypatch.setattr(answer_models, "CANDIDATES", {(entry.provider, entry.model): entry})
    with pytest.raises(CandidateError):
        answer_models.resolve("anthropic:claude-test", 120, {"ANTHROPIC_API_KEY": KEY})


@pytest.mark.parametrize(
    ("value", "variable"),
    [("anthropic:claude-test", "ANTHROPIC_API_KEY"), ("google:gemini-test", "GEMINI_API_KEY")],
)
@pytest.mark.parametrize("environ", [{}, {"ANTHROPIC_API_KEY": "", "GEMINI_API_KEY": ""}])
def test_key_not_set(fixed_candidates, value, variable, environ):
    with pytest.raises(CandidateError, match=f"Set {variable} to your"):
        answer_models.resolve(value, 120, environ)


def test_recorded_settings(monkeypatch):
    model, _ = _model(monkeypatch, GOOGLE_THINKING, _google_reply(model_version="gemini-think-002"))
    model.answer(MESSAGES, SCHEMA, 512)
    assert answer_models.recorded_settings(model, 512) == {
        "answer_provider": "google",
        "answer_model_version": "gemini-think-002",
        "answer_reasoning": {"thinking_level": "minimal"},
        "answer_temperature": None,
        "answer_max_tokens": 768,
    }
