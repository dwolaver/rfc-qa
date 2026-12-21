"""The answer without the RFCs, with fake models: no test calls a provider."""

import json
import logging
from types import SimpleNamespace

import pytest

from rfc_qa.errors import ModelResponseError, ModelUnavailableError
from rfc_qa.generation import answer_generator, anthropic_model
from rfc_qa.generation.answer_generator import ModelReply, PlainReply
from rfc_qa.memory_answer import MemoryAnswer, answer_without_rfcs
from rfc_qa.query import QueryErrorCode, query
from tests.conftest import build_vector_index, query_config, write_toml
from tests.fake_providers import AsyncFake
from tests.test_query import CHUNKS

QUESTION = "What does a 404 status code mean?"
KEY = "sk-ant-test-0123456789"


class FakeModel:
    description = "the fake memory model"

    def __init__(self, outcome=None):
        self.outcome = outcome or PlainReply("It means not found.")
        self.calls = []

    def answer_plain(self, question, max_tokens):
        self.calls.append((question, max_tokens))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture
def configure(tmp_path):
    """Write a configuration with the given provider and answer limit, and return its directory."""
    directory = tmp_path / "config"
    directory.mkdir()

    def write(provider="ollama", max_answer_tokens=512):
        config = query_config(provider=provider)
        config["llm"]["max_answer_tokens"] = max_answer_tokens
        write_toml(directory / "query.toml", config)
        return str(directory)

    return write


@pytest.fixture
def ollama_chat(monkeypatch):
    """Replace Ollama's chat call, recording each body and replying with ``payload``."""
    seen = SimpleNamespace(bodies=[], payload={"message": {"content": "Not found."}, "done_reason": "stop"})

    def post(url, body, timeout):
        seen.bodies.append(body)
        return SimpleNamespace(status_code=200, json=lambda: seen.payload)

    monkeypatch.setattr(answer_generator, "_post_chat", post)
    return seen


@pytest.fixture
def claude(monkeypatch):
    """Set a key and replace the Anthropic client, recording each request and giving ``reply``."""
    seen = SimpleNamespace(requests=[], error=None, stop_reason="end_turn", text="Not found.")

    def create(**request):
        seen.requests.append(request)
        if seen.error is not None:
            raise seen.error
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=seen.text)],
            stop_reason=seen.stop_reason,
            model="claude-haiku-5-5",
            usage=SimpleNamespace(input_tokens=18, output_tokens=240),
        )

    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    monkeypatch.setattr(
        anthropic_model, "_client", lambda api_key, timeout_seconds, tries: AsyncFake(client, tries)
    )
    return seen


# --- What is sent ---


@pytest.mark.parametrize("question", [QUESTION, "  Qu'est-ce qu'un SYN ?\n\n- 说明 🙂 "])
def test_only_the_question_is_sent_as_given(configure, ollama_chat, question):
    result = answer_without_rfcs(question, config_dir=configure())
    assert result.success is True
    (body,) = ollama_chat.bodies
    assert body["messages"] == [{"role": "user", "content": question}]
    assert "format" not in body
    assert body["options"] == {"temperature": 0, "num_ctx": 8192, "num_predict": 512}


def test_anthropic_gets_the_configured_settings_and_the_question_alone(configure, claude):
    assert answer_without_rfcs(QUESTION, config_dir=configure("anthropic")).success is True
    assert claude.requests == [
        {
            "model": "claude-haiku-5-5",
            "max_tokens": 512,
            "messages": [{"role": "user", "content": QUESTION}],
            "thinking": {"type": "disabled"},
            "output_config": {"effort": "low"},
        }
    ]


def test_the_packaged_configuration_is_the_default(claude):
    assert answer_without_rfcs(QUESTION).success is True
    (request,) = claude.requests
    assert (request["model"], request["max_tokens"]) == ("claude-haiku-5-5", 512)


def test_ollama_never_calls_anthropic(configure, ollama_chat, claude):
    assert answer_without_rfcs(QUESTION, config_dir=configure("ollama")).success is True
    assert (len(ollama_chat.bodies), claude.requests) == (1, [])


def test_an_edited_configuration_applies_to_the_next_call(configure):
    model = FakeModel()
    answer_without_rfcs(QUESTION, config_dir=configure(), model=model)
    answer_without_rfcs(QUESTION, config_dir=configure(max_answer_tokens=64), model=model)
    assert [limit for _, limit in model.calls] == [512, 64]


def test_no_index_retrieval_or_embedding(configure, claude, monkeypatch, tmp_path):
    from rfc_qa import embedding, paths
    from rfc_qa.retrieval import retriever

    def refuse(*args, **kwargs):
        raise AssertionError("the index or Ollama was used")

    monkeypatch.setenv("RFC_QA_DATA_DIR", str(tmp_path / "no-such-directory"))
    monkeypatch.setattr(paths, "resolve_data_dir", refuse)
    monkeypatch.setattr(retriever, "retrieve", refuse)
    monkeypatch.setattr(embedding, "_get_json", refuse)
    monkeypatch.setattr(embedding, "_post_json", refuse)
    monkeypatch.setattr(answer_generator, "_post_chat", refuse)
    assert answer_without_rfcs(QUESTION, config_dir=configure("anthropic")).success is True


def test_the_querys_prompt_budget_is_not_checked(configure, tmp_path):
    directory = configure()
    config = query_config(limit=1000)
    write_toml(tmp_path / "config" / "query.toml", config)
    assert answer_without_rfcs(QUESTION, config_dir=directory, model=FakeModel()).success is True


# --- The result ---


@pytest.mark.parametrize(
    "text", ["- **404**: the resource wasn't found\n- it may return later", "I don't know the answer."]
)
def test_the_text_is_returned_as_written(configure, text):
    result = answer_without_rfcs(QUESTION, config_dir=configure(), model=FakeModel(PlainReply(f"\n{text} ")))
    assert (result.success, result.answer, result.cut_off) == (True, text, False)
    assert not hasattr(result, "found")
    assert not hasattr(result, "citations")


@pytest.mark.parametrize(("stop_reason", "cut_off"), [("max_tokens", True), ("end_turn", False)])
def test_cut_off_at_anthropic(configure, claude, stop_reason, cut_off):
    claude.stop_reason = stop_reason
    result = answer_without_rfcs(QUESTION, config_dir=configure("anthropic"))
    assert (result.success, result.answer, result.cut_off) == (True, "Not found.", cut_off)


@pytest.mark.parametrize(("done_reason", "cut_off"), [("length", True), ("stop", False)])
def test_cut_off_at_ollama(configure, ollama_chat, done_reason, cut_off):
    ollama_chat.payload["done_reason"] = done_reason
    result = answer_without_rfcs(QUESTION, config_dir=configure())
    assert (result.success, result.answer, result.cut_off) == (True, "Not found.", cut_off)


def test_timings(configure, claude):
    timings = answer_without_rfcs(QUESTION, config_dir=configure("anthropic")).timings
    assert timings is not None
    assert (timings.prompt_tokens, timings.answer_tokens, timings.retrieval_ms) == (18, 240, None)
    assert timings.total_ms >= 0
    assert timings.generation_ms is not None
    assert timings.cold_start is False


def test_unreported_figures_are_none_and_a_load_is_a_cold_start(configure):
    directory = configure()
    bare = answer_without_rfcs(QUESTION, config_dir=directory, model=FakeModel()).timings
    assert bare is not None
    assert (bare.generation_ms, bare.prompt_tokens, bare.answer_tokens) == (None, None, None)
    loaded = FakeModel(PlainReply("Not found.", model_load_ms=2000))
    timings = answer_without_rfcs(QUESTION, config_dir=directory, model=loaded).timings
    assert timings is not None
    assert timings.cold_start is True


# --- Failures ---


@pytest.mark.parametrize("question", ["", "  \n\t"])
def test_a_blank_question_fails_before_the_configuration_is_read(question):
    result = answer_without_rfcs(question, config_dir="/nonexistent")
    assert (result.success, result.error_code) == (False, QueryErrorCode.INVALID_QUERY)
    assert result.answer is None


@pytest.mark.parametrize("question", [None, 404])
def test_a_question_that_is_not_a_string(question):
    with pytest.raises(TypeError, match="Question must be a str"):
        answer_without_rfcs(question)


def test_an_invalid_configuration(configure):
    model = FakeModel()
    result = answer_without_rfcs(QUESTION, config_dir=configure(max_answer_tokens=0), model=model)
    assert (result.success, result.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert "llm.max_answer_tokens" in (result.error_string or "")
    assert model.calls == []


def test_a_missing_configuration_directory(tmp_path):
    result = answer_without_rfcs(QUESTION, config_dir=str(tmp_path / "none"))
    assert result.error_code is QueryErrorCode.CONFIG_INVALID


@pytest.mark.parametrize("key", [None, ""])
def test_the_key_not_set(configure, monkeypatch, key):
    # conftest fails the test if a client is built.
    if key is not None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", key)
    result = answer_without_rfcs(QUESTION, config_dir=configure("anthropic"))
    assert (result.success, result.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert "ANTHROPIC_API_KEY" in (result.error_string or "")


@pytest.mark.parametrize(
    ("outcome", "code"),
    [
        (ModelUnavailableError("Can't reach it."), QueryErrorCode.MODEL_UNAVAILABLE),
        (ModelResponseError("Declined."), QueryErrorCode.MODEL_INVALID_RESPONSE),
        (PlainReply(" \n"), QueryErrorCode.MODEL_INVALID_RESPONSE),
        (PlainReply("", cut_off=True), QueryErrorCode.MODEL_INVALID_RESPONSE),
    ],
)
def test_model_failures_are_returned(configure, outcome, code):
    result = answer_without_rfcs(QUESTION, config_dir=configure(), model=FakeModel(outcome))
    assert (result.success, result.error_code, result.answer) == (False, code, None)
    assert result.error_string
    assert result.timings is not None


def test_a_refusal(configure, claude):
    claude.stop_reason = "refusal"
    result = answer_without_rfcs(QUESTION, config_dir=configure("anthropic"))
    assert result.error_code is QueryErrorCode.MODEL_INVALID_RESPONSE
    assert "declined" in (result.error_string or "")


def test_a_question_that_fills_the_context_window(configure, ollama_chat):
    ollama_chat.payload["prompt_eval_count"] = 8192
    result = answer_without_rfcs(QUESTION, config_dir=configure())
    assert result.error_code is QueryErrorCode.MODEL_INVALID_RESPONSE


def test_the_key_is_kept_out_of_failures_and_the_log(configure, claude, caplog):
    import anthropic
    import httpx2

    response = httpx2.Response(401, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    claude.error = anthropic.AuthenticationError(f"bad key {KEY}", response=response, body=None)
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    result = answer_without_rfcs(QUESTION, config_dir=configure("anthropic"))
    assert result.error_code is QueryErrorCode.MODEL_UNAVAILABLE
    assert "bad key ***" in (result.error_string or "")
    assert KEY not in caplog.text
    assert KEY not in repr(result)


def test_progress_is_logged_without_the_key_or_the_question(configure, claude, caplog):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    answer_without_rfcs(QUESTION, config_dir=configure("anthropic"))
    assert "answered without the RFCs" in caplog.text
    assert KEY not in caplog.text
    assert QUESTION not in caplog.text


# --- Supplied models ---


def test_a_supplied_model_needs_no_key(configure):
    model = FakeModel()
    result = answer_without_rfcs(QUESTION, config_dir=configure("anthropic"), model=model)
    assert result == MemoryAnswer(True, "It means not found.", timings=result.timings)
    assert model.calls == [(QUESTION, 512)]


def test_a_querys_supplied_model_need_not_answer_plainly(configure, tmp_path):
    class QueryOnly:
        description = "answers only with a schema"

        def answer(self, messages, schema, max_tokens):
            return ModelReply(json.dumps({"found": True, "answer": "Not found.", "citations": ["P1"]}))

    data = tmp_path / "data"
    data.mkdir()
    build_vector_index(CHUNKS, data / "index.db")
    response = query(QUESTION, config_dir=configure(), data_dir=str(data), answer_model=QueryOnly())
    assert (response.success, response.found) == (True, True)
