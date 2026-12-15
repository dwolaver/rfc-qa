import json
import logging
import pathlib
from typing import ClassVar

import pytest
import requests

from rfc_qa.chunk import Chunk
from rfc_qa.errors import ModelResponseError, ModelUnavailableError
from rfc_qa.generation import answer_generator
from rfc_qa.generation.answer_generator import (
    NOT_FOUND_ANSWER,
    ModelSettings,
    OllamaModel,
    build_messages,
    generate_answer,
)

SETTINGS = ModelSettings("llama3.2", "http://localhost:11434", 8192, 512, 120)
CHUNKS = [
    Chunk("rfc9110-s15.5.5-p0", 9110, "HTTP Semantics", "http", "15.5.5", "404 Not Found", "Not found text."),
    Chunk("rfc7231-s6.5.4-p0", 7231, "HTTP/1.1 Semantics", "http", "6.5.4", "404 Not Found", "Older text."),
    Chunk("rfc2616-s10.4.5-p0", 2616, "HTTP/1.1", "http", "10.4.5", "404 Not Found", "Oldest text."),
]


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("not JSON")
        return self._payload


def _ollama(output, **extra):
    payload = {
        "message": {
            "role": "assistant",
            "content": output if isinstance(output, str) else json.dumps(output),
        },
        "load_duration": 2_000_000,
        "prompt_eval_duration": 6_000_000,
        "eval_duration": 42_000_000,
        "prompt_eval_count": 1200,
        "eval_count": 49,
    }
    payload.update(extra)
    return payload


@pytest.fixture
def model(monkeypatch):
    """Replace the network call, recording each request and returning ``model.response``."""

    class Model:
        requests: ClassVar[list[dict[str, object]]] = []
        response = FakeResponse(200, _ollama({"found": True, "answer": "Gone.", "citations": ["P1"]}))

    def fake_post(url, body, timeout):
        Model.requests.append({"url": url, "body": body, "timeout": timeout})
        if isinstance(Model.response, Exception):
            raise Model.response
        return Model.response

    Model.requests = []
    monkeypatch.setattr(answer_generator, "_post_chat", fake_post)
    return Model


def _answer_with(model, output, **extra):
    model.response = FakeResponse(200, _ollama(output, **extra))
    return generate_answer("What does 404 mean?", CHUNKS, SETTINGS)


# --- Prompt (task 2.1) ---


def test_messages_label_passages_in_order_then_ask_the_question():
    system, user = build_messages("What does 404 mean?", CHUNKS)
    assert system["role"] == "system"
    assert "only the passages" in system["content"]
    content = user["content"]
    positions = [content.index(label) for label in ("Passage P1", "Passage P2", "Passage P3")]
    assert positions == sorted(positions)
    assert "Passage P1 (RFC 9110 section 15.5.5: 404 Not Found)\nNot found text." in content
    assert content.rstrip().endswith("Question: What does 404 mean?")


def test_prompt_declines_only_when_no_part_of_the_question_is_answered():
    rules = build_messages("q", CHUNKS)[0]["content"].splitlines()
    assert (
        "- If the passages do not answer any part of the question, set found to false, and leave answer "
        "and citations empty." in rules
    )


def test_prompt_answers_the_supported_part_and_names_the_rest():
    rules = build_messages("q", CHUNKS)[0]["content"].splitlines()
    assert (
        "- If they answer only part of it, set found to true, answer that part, and say which part the "
        "passages don't answer." in rules
    )


def test_partial_answer_is_returned_as_found_with_its_text(model):
    answer = "Status 410 means Gone. The passages don't answer how a CDN caches it."
    result = _answer_with(model, {"found": True, "answer": answer, "citations": ["P1"]})
    assert result.found is True
    assert result.answer == answer
    assert result.answer_rejected is False


def test_messages_do_not_show_chunk_ids():
    assert "rfc9110-s15.5.5-p0" not in build_messages("q", CHUNKS)[1]["content"]


# --- Model call (task 2.2) ---


def test_request_body(model):
    generate_answer("What does 404 mean?", CHUNKS, SETTINGS)
    request = model.requests[0]
    assert request["url"] == "http://localhost:11434/api/chat"
    assert request["timeout"] == 120
    body = request["body"]
    assert body["model"] == "llama3.2"
    assert body["stream"] is False
    assert body["format"]["required"] == ["found", "answer", "citations"]
    assert body["options"] == {"temperature": 0, "num_ctx": 8192, "num_predict": 512}
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_base_url_trailing_slash(model):
    generate_answer("q", CHUNKS, ModelSettings("m", "http://host:1/", 8192, 512, 5))
    assert model.requests[0]["url"] == "http://host:1/api/chat"


def test_connection_error_says_to_start_ollama(model):
    model.response = requests.ConnectionError("refused")
    with pytest.raises(ModelUnavailableError, match="Start Ollama"):
        generate_answer("q", CHUNKS, SETTINGS)


def test_timeout(model):
    model.response = requests.Timeout("slow")
    with pytest.raises(ModelUnavailableError, match="within 120 seconds"):
        generate_answer("q", CHUNKS, SETTINGS)


def test_missing_model_says_to_pull_it(model):
    model.response = FakeResponse(404, {"error": "model 'llama3.2' not found"})
    with pytest.raises(ModelUnavailableError, match=r"ollama pull llama3\.2"):
        generate_answer("q", CHUNKS, SETTINGS)


def test_other_http_error(model):
    model.response = FakeResponse(500, {"error": "out of memory"})
    with pytest.raises(ModelUnavailableError, match="HTTP 500: out of memory"):
        generate_answer("q", CHUNKS, SETTINGS)


def test_only_the_chat_endpoint_is_called(model):
    model.response = FakeResponse(404, {"error": "model 'llama3.2' not found"})
    with pytest.raises(ModelUnavailableError):
        generate_answer("q", CHUNKS, SETTINGS)
    assert [r["url"] for r in model.requests] == ["http://localhost:11434/api/chat"]


def test_module_has_no_way_to_pull_or_start_ollama():
    source = pathlib.Path(answer_generator.__file__).read_text(encoding="utf-8")
    assert "/api/pull" not in source
    assert "subprocess" not in source


# --- Output and citations (task 2.3) ---


def test_answer_with_valid_citations(model):
    result = _answer_with(model, {"found": True, "answer": " Gone. ", "citations": ["P1", "P3"]})
    assert result.found is True
    assert result.answer == "Gone."
    assert [c.chunk_id for c in result.cited] == ["rfc9110-s15.5.5-p0", "rfc2616-s10.4.5-p0"]


@pytest.mark.parametrize("label", ["P9", "P0", "RFC4271", "rfc9110-s15.5.5-p0", "Passage P1", "p1", ""])
def test_unknown_labels_are_dropped(model, label):
    result = _answer_with(model, {"found": True, "answer": "Gone.", "citations": [label, "P2"]})
    assert [c.chunk_id for c in result.cited] == ["rfc7231-s6.5.4-p0"]


def test_surrounding_whitespace_in_a_label_is_allowed(model):
    result = _answer_with(model, {"found": True, "answer": "Gone.", "citations": [" P2 "]})
    assert [c.chunk_id for c in result.cited] == ["rfc7231-s6.5.4-p0"]


def test_repeated_citation_kept_once_in_first_order(model):
    result = _answer_with(model, {"found": True, "answer": "Gone.", "citations": ["P2", "P1", "P2"]})
    assert [c.chunk_id for c in result.cited] == ["rfc7231-s6.5.4-p0", "rfc9110-s15.5.5-p0"]


def test_no_valid_citations_is_not_found_and_drops_the_answer(model):
    result = _answer_with(model, {"found": True, "answer": "BGP picks paths.", "citations": ["RFC4271"]})
    assert (result.found, result.answer, result.cited) == (False, None, [])


def test_no_citations_at_all_is_not_found(model):
    assert _answer_with(model, {"found": True, "answer": "Gone.", "citations": []}).found is False


def test_model_reports_not_found(model):
    result = _answer_with(model, {"found": False, "answer": "", "citations": []})
    assert (result.found, result.answer, result.cited) == (False, None, [])


def test_not_found_ignores_citations(model):
    assert _answer_with(model, {"found": False, "answer": "x", "citations": ["P1"]}).cited == []


def test_empty_answer_is_not_found(model):
    assert _answer_with(model, {"found": True, "answer": "  ", "citations": ["P1"]}).found is False


# --- Rejected answers ---


def test_answer_with_no_valid_citations_is_rejected(model):
    result = _answer_with(model, {"found": True, "answer": "BGP picks paths.", "citations": ["RFC4271"]})
    assert (result.found, result.answer, result.cited, result.answer_rejected) == (False, None, [], True)


def test_blank_answer_with_a_valid_citation_is_rejected(model):
    result = _answer_with(model, {"found": True, "answer": "  ", "citations": ["P1"]})
    assert (result.found, result.answer, result.cited, result.answer_rejected) == (False, None, [], True)


def test_model_reporting_no_answer_is_not_rejected(model):
    assert _answer_with(model, {"found": False, "answer": "", "citations": []}).answer_rejected is False


def test_answered_question_is_not_rejected(model):
    assert (
        _answer_with(model, {"found": True, "answer": "Gone.", "citations": ["P1"]}).answer_rejected is False
    )


@pytest.mark.parametrize(
    "output",
    [
        "not json",
        "[]",
        {"found": "yes", "answer": "a", "citations": []},
        {"found": True, "answer": 3, "citations": []},
        {"found": True, "answer": "a", "citations": "P1"},
        {"found": True, "answer": "a", "citations": [1]},
        {"found": True, "answer": "a"},
    ],
)
def test_invalid_output_is_rejected(model, output):
    with pytest.raises(ModelResponseError):
        _answer_with(model, output)


@pytest.mark.parametrize("payload", [{}, {"message": None}, {"message": {"content": None}}])
def test_missing_message_is_rejected(model, payload):
    model.response = FakeResponse(200, payload)
    with pytest.raises(ModelResponseError):
        generate_answer("q", CHUNKS, SETTINGS)


def test_response_that_is_not_json_is_rejected(model):
    model.response = FakeResponse(200, None, text="<html>")
    with pytest.raises(ModelResponseError, match="isn't JSON"):
        generate_answer("q", CHUNKS, SETTINGS)


@pytest.mark.parametrize("body", [[], ["message"], "text", 3])
def test_response_that_is_not_a_json_object_is_rejected(model, body):
    model.response = FakeResponse(200, body)
    with pytest.raises(ModelResponseError, match="isn't a JSON object"):
        generate_answer("q", CHUNKS, SETTINGS)


def test_error_body_that_is_not_an_object_is_reported(model):
    model.response = FakeResponse(500, ["oops"])
    with pytest.raises(ModelUnavailableError, match=r"^Ollama returned HTTP 500: $"):
        generate_answer("q", CHUNKS, SETTINGS)


@pytest.mark.parametrize("load_duration", ["2000000", 2.5e6, True, None])
def test_load_duration_that_is_not_an_integer_is_missing(model, load_duration):
    model.response = FakeResponse(
        200, _ollama({"found": True, "answer": "Gone.", "citations": ["P1"]}, load_duration=load_duration)
    )
    assert generate_answer("q", CHUNKS, SETTINGS).model_load_ms is None


@pytest.mark.parametrize("count", [8192, 9000])
def test_prompt_reaching_the_context_window_is_rejected(model, count):
    with pytest.raises(ModelResponseError, match="cut short"):
        _answer_with(model, {"found": True, "answer": "a", "citations": ["P1"]}, prompt_eval_count=count)


def test_prompt_just_under_the_context_window_is_accepted(model):
    assert _answer_with(
        model, {"found": True, "answer": "a", "citations": ["P1"]}, prompt_eval_count=8191
    ).found


def test_durations_and_counts(model):
    result = _answer_with(
        model, {"found": True, "answer": "a", "citations": ["P1"]}, load_duration=4_852_400_000
    )
    assert result.model_load_ms == 4852
    assert result.generation_ms == 48
    assert (result.prompt_tokens, result.answer_tokens) == (1200, 49)


def test_missing_durations_are_none(model):
    model.response = FakeResponse(
        200, {"message": {"content": json.dumps({"found": False, "answer": "", "citations": []})}}
    )
    result = generate_answer("q", CHUNKS, SETTINGS)
    assert (result.model_load_ms, result.generation_ms, result.prompt_tokens, result.answer_tokens) == (
        None,
    ) * 4


def test_not_found_answer_text():
    assert NOT_FOUND_ANSWER == "The indexed RFCs don't answer this question."


# --- Logging ---


def test_model_call_is_logged_without_the_prompt(model, caplog):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    generate_answer("What does 404 mean?", CHUNKS, SETTINGS)
    records = [
        (r.levelno, r.getMessage()) for r in caplog.records if r.name == "rfc_qa.generation.answer_generator"
    ]
    assert records == [
        (logging.DEBUG, "Asking model 'llama3.2' at http://localhost:11434/api/chat with 3 passages"),
        (
            logging.DEBUG,
            "Model reported 1200 prompt tokens and 49 answer tokens, loaded in 2 ms, generated in 48 ms",
        ),
    ]
    prompt = model.requests[0]["body"]["messages"][1]["content"]
    assert all(prompt not in record.getMessage() for record in caplog.records)
    assert all("Not found text." not in record.getMessage() for record in caplog.records)


def test_model_failure_is_raised_not_logged(model, caplog):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    model.response = requests.ConnectionError("refused")
    with pytest.raises(ModelUnavailableError) as excinfo:
        generate_answer("What does 404 mean?", CHUNKS, SETTINGS)
    assert all(str(excinfo.value) not in record.getMessage() for record in caplog.records)


# --- A supplied model step (compare-cloud-models task 1.1) ---


class FakeStep:
    """A model step that records each call and replies with ``reply``, or raises it."""

    description = "'fake' at nowhere"

    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def answer(self, messages, schema, max_tokens):
        self.calls.append((messages, schema, max_tokens))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def _reply(output, **counts):
    return answer_generator.ModelReply(json.dumps(output), **counts)


def test_supplied_step_gets_the_messages_schema_and_limit(model):
    step = FakeStep(_reply({"found": True, "answer": "Gone.", "citations": ["P1"]}))
    generate_answer("What does 404 mean?", CHUNKS, SETTINGS, step)
    assert step.calls == [
        (build_messages("What does 404 mean?", CHUNKS), answer_generator._ANSWER_SCHEMA, 512)
    ]
    assert model.requests == []


def test_supplied_steps_citations_are_checked(model):
    step = FakeStep(_reply({"found": True, "answer": " Gone. ", "citations": ["P3", "P9", "P3"]}))
    result = generate_answer("q", CHUNKS, SETTINGS, step)
    assert (result.found, result.answer) == (True, "Gone.")
    assert [c.chunk_id for c in result.cited] == ["rfc2616-s10.4.5-p0"]


def test_supplied_steps_answer_with_no_valid_citation_is_rejected(model):
    step = FakeStep(_reply({"found": True, "answer": "BGP.", "citations": ["RFC4271"]}))
    result = generate_answer("q", CHUNKS, SETTINGS, step)
    assert (result.found, result.answer, result.cited, result.answer_rejected) == (False, None, [], True)


def test_supplied_steps_counts_and_time_are_kept(model):
    step = FakeStep(
        _reply(
            {"found": True, "answer": "a", "citations": ["P1"]},
            prompt_tokens=2400,
            answer_tokens=180,
            generation_ms=900,
        )
    )
    result = generate_answer("q", CHUNKS, SETTINGS, step)
    assert (result.prompt_tokens, result.answer_tokens, result.generation_ms, result.model_load_ms) == (
        2400,
        180,
        900,
        None,
    )


@pytest.mark.parametrize("text", ["not json", "[]", json.dumps({"found": True, "answer": "a"})])
def test_supplied_steps_reply_that_isnt_an_answer_is_rejected(model, text):
    with pytest.raises(ModelResponseError):
        generate_answer("q", CHUNKS, SETTINGS, FakeStep(answer_generator.ModelReply(text)))


@pytest.mark.parametrize("error", [ModelUnavailableError("down"), ModelResponseError("bad")])
def test_supplied_steps_errors_are_raised(model, error):
    with pytest.raises(type(error), match=str(error)):
        generate_answer("q", CHUNKS, SETTINGS, FakeStep(error))


def test_supplied_step_is_logged_by_its_description(model, caplog):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    generate_answer("q", CHUNKS, SETTINGS, FakeStep(_reply({"found": False, "answer": "", "citations": []})))
    assert "Asking model 'fake' at nowhere with 3 passages" in caplog.messages


def test_ollama_is_the_default_step():
    assert answer_generator.OllamaModel(SETTINGS).description == (
        "'llama3.2' at http://localhost:11434/api/chat"
    )


# --- Answers without the RFCs ---


def _plain(model, text="SYN opens a connection.", **extra):
    model.response = FakeResponse(200, _ollama(text, **extra))
    return OllamaModel(SETTINGS).answer_plain("  What is a SYN?\n", 64)


def test_plain_request_body_is_the_question_alone(model):
    _plain(model)
    (request,) = model.requests
    assert request["body"] == {
        "model": "llama3.2",
        "messages": [{"role": "user", "content": "  What is a SYN?\n"}],
        "stream": False,
        "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 64},
    }
    assert request["timeout"] == 120


def test_the_querys_body_keeps_its_format_and_key_order(model):
    _answer_with(model, {"found": True, "answer": "Gone.", "citations": ["P1"]})
    (request,) = model.requests
    assert list(request["body"]) == ["model", "messages", "format", "stream", "options"]


@pytest.mark.parametrize(("done_reason", "cut_off"), [("length", True), ("stop", False), (None, False)])
def test_plain_reply_is_marked_when_cut_off(model, done_reason, cut_off):
    reply = _plain(model, done_reason=done_reason)
    assert (reply.text, reply.cut_off) == ("SYN opens a connection.", cut_off)
    assert (reply.prompt_tokens, reply.answer_tokens, reply.generation_ms, reply.model_load_ms) == (
        1200,
        49,
        48,
        2,
    )


@pytest.mark.parametrize("extra", [{}, {"done_reason": "length"}, {"message": {}}, {"message": None}])
def test_plain_reply_without_text_is_rejected(model, extra):
    with pytest.raises(ModelResponseError, match=r"^The model's reply has no text\.$"):
        _plain(model, " \n", **extra)


def test_plain_question_filling_the_context_window_is_rejected(model):
    with pytest.raises(ModelResponseError, match="context"):
        _plain(model, prompt_eval_count=8192, done_reason="length")


@pytest.mark.parametrize("error", [requests.ConnectionError(), requests.Timeout()])
def test_plain_call_with_ollama_unreachable(model, error):
    model.response = error
    with pytest.raises(ModelUnavailableError):
        OllamaModel(SETTINGS).answer_plain("What is a SYN?", 64)
