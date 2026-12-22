"""The HTTP API, through FastAPI's test client, with a fake answer model and the fake Ollama: no test
calls a provider."""

import asyncio
import dataclasses
import functools
import gzip
import ipaddress
import json
import logging
import re
import threading
import time
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from rfc_qa import paths
from rfc_qa.api import create_app, limits
from rfc_qa.api.app import QUERY_ERRORS, REQUEST_LOGGER
from rfc_qa.api.visitors import read_region_list
from rfc_qa.chunk import Chunk
from rfc_qa.errors import ConfigError, ModelResponseError, ModelUnavailableError
from rfc_qa.generation import anthropic_model
from rfc_qa.generation.answer_generator import NOT_FOUND_ANSWER, ModelReply, PlainReply
from rfc_qa.query import QueryErrorCode, load_query_config
from rfc_qa.query import query as run_query
from tests.conftest import build_vector_index, query_config, write_toml
from tests.fake_providers import anthropic_error, serve_replies

# The real client function, before the autouse fixture replaces it.
REAL_CLIENT = anthropic_model._client

CHUNKS = [
    Chunk(
        "rfc9110-s15.5.5-p0",
        9110,
        "HTTP Semantics",
        "http",
        "15.5.5",
        "404 Not Found",
        "The 404 status code indicates the server did not find the resource.",
    ),
    Chunk(
        "rfc9293-s3.5-p0",
        9293,
        "TCP",
        "tcp",
        "3.5",
        "Establishing a Connection",
        "The three-way handshake establishes a connection.",
    ),
]

QUESTION = "What does a 404 status code mean?"
OTHER_QUESTION = "How does the three-way handshake establish a connection?"
FOUND = {"found": True, "answer": "Not found means 404.", "citations": ["P1"]}
TIMING_FIELDS = {"total_ms", "retrieval_ms", "generation_ms", "prompt_tokens", "answer_tokens"}
REQUEST_ID = re.compile(r"[0-9a-f]{32}")
PROVIDER_DETAIL = "upstream says: secret provider detail"


class FakeModel:
    """An answer model that replies by question, and can hold a question until it's released."""

    description = "the fake answer model"

    def __init__(self) -> None:
        self.replies: dict[str, Any] = {}
        self.calls: list[str] = []
        self.holds: dict[str, threading.Event] = {}
        self.started: dict[str, threading.Event] = {}

    def hold(self, question: str) -> None:
        self.holds[question] = threading.Event()
        self.started[question] = threading.Event()

    def release(self, question: str) -> None:
        self.holds[question].set()

    def release_all(self) -> None:
        for event in self.holds.values():
            event.set()

    def answer(self, messages: list[dict[str, str]], schema: dict[str, Any], max_tokens: int) -> ModelReply:
        question = messages[1]["content"].rsplit("Question: ", 1)[1]
        self.calls.append(question)
        if question in self.started:
            self.started[question].set()
            self.holds[question].wait(10)
        reply = self.replies.get(question, FOUND)
        if isinstance(reply, Exception):
            raise reply
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return ModelReply(text=text, prompt_tokens=1200, answer_tokens=49, generation_ms=48)


class FakeMemory:
    """A model that answers without the RFCs, and can hold a question until it's released."""

    description = "the fake memory model"

    def __init__(self) -> None:
        self.replies: dict[str, Any] = {}
        self.calls: list[str] = []
        self.max_tokens: list[int] = []
        self.holds: dict[str, threading.Event] = {}
        self.started: dict[str, threading.Event] = {}

    def hold(self, question: str) -> None:
        self.holds[question] = threading.Event()
        self.started[question] = threading.Event()

    def release_all(self) -> None:
        for event in self.holds.values():
            event.set()

    def answer_plain(self, question: str, max_tokens: int) -> PlainReply:
        self.calls.append(question)
        self.max_tokens.append(max_tokens)
        if question in self.started:
            self.started[question].set()
            self.holds[question].wait(10)
        reply = self.replies.get(question, f"From memory: {question}")
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, PlainReply):
            return reply
        return PlainReply(text=reply, prompt_tokens=19, answer_tokens=33, generation_ms=21)


@dataclasses.dataclass
class Site:
    config_dir: str
    data_dir: str
    model: FakeModel
    memory: FakeMemory


@pytest.fixture
def site(tmp_path):
    """A data directory with the fixture index and a configuration directory, Ollama answering."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    build_vector_index(CHUNKS, data_dir / "index.db")
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    write_toml(config_dir / "query.toml", query_config())
    return Site(str(config_dir), str(data_dir), FakeModel(), FakeMemory())


@pytest.fixture
def make_client(site) -> Any:
    """Make a test client for an application on ``site``. Holds are released before the clients
    close, so that no worker thread outlives its test."""
    clients: list[TestClient] = []

    def make(**options: Any) -> TestClient:
        settings: dict[str, Any] = {
            "config_dir": site.config_dir,
            "data_dir": site.data_dir,
            "answer_model": site.model,
            "memory_model": site.memory,
        }
        settings.update(options)
        client = TestClient(create_app(**settings))
        client.__enter__()
        clients.append(client)
        return client

    yield make
    site.model.release_all()
    site.memory.release_all()
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def request_log(caplog) -> Callable[[], list[dict[str, Any]]]:
    """Return the request log's lines so far, each parsed from its JSON."""
    caplog.set_level(logging.INFO, logger=REQUEST_LOGGER)

    def lines() -> list[dict[str, Any]]:
        return [json.loads(record.getMessage()) for record in caplog.records if record.name == REQUEST_LOGGER]

    return lines


def ask(client: TestClient, question: str) -> Any:
    return client.post("/api/query", json={"question": question})


def in_thread(function: Callable[[], Any]) -> tuple[threading.Thread, dict[str, Any]]:
    """Run ``function`` in a new thread, and return the thread and where its result will be."""
    result: dict[str, Any] = {}
    thread = threading.Thread(target=lambda: result.setdefault("value", function()), daemon=True)
    thread.start()
    return thread, result


def wait_until(condition: Callable[[], bool], seconds: float = 5) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "the condition didn't become true in time"
        time.sleep(0.01)


def error_of(response: Any) -> tuple[int, str, str]:
    body = response.json()
    return response.status_code, body["error"]["code"], body["error"]["message"]


# --- Answers (task 2.1) ---


def test_answered_question_matches_the_query_interface(client, site):
    response = ask(client, QUESTION)
    assert response.status_code == 200
    body = response.json()
    expected = run_query(
        QUESTION, config_dir=site.config_dir, data_dir=site.data_dir, answer_model=site.model
    )
    assert body["found"] is expected.found is True
    assert body["answer"] == expected.answer == "Not found means 404."
    assert body["citations"] == [dataclasses.asdict(c) for c in expected.citations]
    assert body["citations"][0] == {
        "chunk_id": "rfc9110-s15.5.5-p0",
        "rfc_number": 9110,
        "rfc_title": "HTTP Semantics",
        "section_number": "15.5.5",
        "section_title": "404 Not Found",
        "url": "https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5",
        "obsolete": False,
    }


def test_each_citation_has_its_link_and_status(client, site):
    old = Chunk(
        "rfc2616-s10.4.5-p0",
        2616,
        "Hypertext Transfer Protocol -- HTTP/1.1",
        "http",
        "10.4.5",
        "404 Not Found",
        "The server has not found the URI.",
    )
    build_vector_index([CHUNKS[0], old], Path(site.data_dir) / "index.db", obsolete={2616: (9110,)})
    site.model.replies[QUESTION] = {**FOUND, "citations": ["P2", "P1"]}
    citations = ask(client, QUESTION).json()["citations"]
    assert [(c["rfc_number"], c["url"], c["obsolete"]) for c in citations] == [
        (2616, "https://www.rfc-editor.org/rfc/rfc2616.html#section-10.4.5", True),
        (9110, "https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5", False),
    ]


def test_timings_hold_the_five_figures(client):
    timings = ask(client, QUESTION).json()["timings"]
    assert set(timings) == TIMING_FIELDS
    assert (timings["generation_ms"], timings["prompt_tokens"], timings["answer_tokens"]) == (48, 1200, 49)
    assert isinstance(timings["total_ms"], int)
    assert isinstance(timings["retrieval_ms"], int)


def test_declined_question_is_an_answer(client, site):
    site.model.replies[QUESTION] = {"found": False, "answer": "", "citations": []}
    response = ask(client, QUESTION)
    assert response.status_code == 200
    body = response.json()
    assert (body["found"], body["answer"], body["citations"]) == (False, NOT_FOUND_ANSWER, [])


def test_rejected_answer_is_declined(client, site):
    site.model.replies[QUESTION] = {"found": True, "answer": "Made up.", "citations": ["P9"]}
    response = ask(client, QUESTION)
    assert response.status_code == 200
    body = response.json()
    assert (body["found"], body["answer"], body["citations"]) == (False, NOT_FOUND_ANSWER, [])


def test_nothing_retrieved_leaves_the_model_figures_null(make_client, site, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    build_vector_index([], empty / "index.db")
    body = ask(make_client(data_dir=str(empty)), QUESTION).json()
    assert body["found"] is False
    timings = body["timings"]
    assert (timings["generation_ms"], timings["prompt_tokens"], timings["answer_tokens"]) == (
        None,
        None,
        None,
    )
    assert site.model.calls == []


def test_every_query_error_code_has_a_status_and_a_message():
    assert set(QUERY_ERRORS) == set(QueryErrorCode)


def test_missing_index(make_client, tmp_path):
    response = ask(make_client(data_dir=str(tmp_path / "nowhere")), QUESTION)
    assert error_of(response) == (
        503,
        "INDEX_UNAVAILABLE",
        "The RFC index isn't available right now. Try again later.",
    )


def test_model_unavailable(client, site):
    site.model.replies[QUESTION] = ModelUnavailableError(PROVIDER_DETAIL)
    assert error_of(ask(client, QUESTION)) == (
        503,
        "MODEL_UNAVAILABLE",
        "The answer model isn't available right now. Try again later.",
    )


def test_ollama_unreachable_is_model_unavailable(client, fake_ollama):
    fake_ollama.reachable = False
    assert error_of(ask(client, QUESTION))[:2] == (503, "MODEL_UNAVAILABLE")


def test_unusable_model_reply(client, site):
    site.model.replies[QUESTION] = "not JSON"
    assert error_of(ask(client, QUESTION)) == (
        502,
        "MODEL_INVALID_RESPONSE",
        "The answer model gave a reply that couldn't be used. Try asking again.",
    )


def test_invalid_configuration(make_client, site, tmp_path):
    bad = tmp_path / "bad-config"
    bad.mkdir()
    write_toml(bad / "query.toml", query_config(limit=0))
    response = ask(make_client(config_dir=str(bad)), QUESTION)
    assert error_of(response) == (500, "CONFIG_INVALID", "The server isn't configured correctly.")


def test_missing_anthropic_key_is_a_configuration_error(make_client, tmp_path):
    # The conftest fixture fails the test if the real Anthropic client is built, and clears the key.
    config = tmp_path / "anthropic"
    config.mkdir()
    write_toml(config / "query.toml", query_config(provider="anthropic"))
    response = ask(make_client(config_dir=str(config), answer_model=None), QUESTION)
    assert error_of(response) == (500, "CONFIG_INVALID", "The server isn't configured correctly.")


def test_request_id_in_the_body_and_the_header(client):
    response = ask(client, QUESTION)
    request_id = response.json()["id"]
    assert REQUEST_ID.fullmatch(request_id)
    assert response.headers["X-Request-ID"] == request_id


def test_request_id_in_an_error(make_client, tmp_path):
    response = ask(make_client(data_dir=str(tmp_path / "nowhere")), QUESTION)
    request_id = response.json()["id"]
    assert REQUEST_ID.fullmatch(request_id)
    assert response.headers["X-Request-ID"] == request_id


def test_request_ids_differ(client):
    assert ask(client, QUESTION).json()["id"] != ask(client, QUESTION).json()["id"]


# --- Each question independent (task 2.2) ---


def test_a_held_question_does_not_hold_up_another(client, site, request_log):
    a_question, b_question = QUESTION, "How does the three-way handshake establish a connection?"
    site.model.replies[a_question] = {"found": True, "answer": "Answer A.", "citations": ["P1"]}
    site.model.replies[b_question] = {"found": True, "answer": "Answer B.", "citations": ["P1"]}
    site.model.hold(a_question)
    thread, result = in_thread(lambda: ask(client, a_question))
    assert site.model.started[a_question].wait(5)

    b = ask(client, b_question)
    assert client.get("/health").status_code == 200
    assert thread.is_alive(), "B was answered only after A"
    site.model.release(a_question)
    thread.join(5)
    a = result["value"]

    assert (a.json()["answer"], b.json()["answer"]) == ("Answer A.", "Answer B.")
    assert a.json()["citations"][0]["chunk_id"] == "rfc9110-s15.5.5-p0"
    assert b.json()["citations"][0]["chunk_id"] == "rfc9293-s3.5-p0"
    assert a.json()["id"] != b.json()["id"]
    assert a.json()["timings"]["total_ms"] > b.json()["timings"]["total_ms"]
    lines = {line["id"]: line for line in request_log()}
    assert lines[a.json()["id"]]["question_chars"] == len(a_question)
    assert lines[b.json()["id"]]["question_chars"] == len(b_question)
    assert {line["question"] for line in lines.values()} == {None}
    assert {line["outcome"] for line in lines.values()} == {"answered"}


def test_a_failure_stays_with_its_question(client, site):
    site.model.replies["Question A?"] = ModelUnavailableError(PROVIDER_DETAIL)
    site.model.hold("Question B?")
    thread, result = in_thread(lambda: ask(client, "Question B?"))
    assert site.model.started["Question B?"].wait(5)

    a = ask(client, "Question A?")
    site.model.release("Question B?")
    thread.join(5)

    assert error_of(a)[:2] == (503, "MODEL_UNAVAILABLE")
    assert result["value"].status_code == 200
    assert result["value"].json()["answer"] == "Not found means 404."


# --- The deadline, the cap and the bound (task 2.3) ---


def test_a_held_question_times_out_at_the_deadline(make_client, site):
    client = make_client(timeout_seconds=0.3)
    site.model.hold(QUESTION)
    start = time.monotonic()
    response = ask(client, QUESTION)
    elapsed = time.monotonic() - start
    assert error_of(response) == (504, "TIMED_OUT", "The answer took too long. Try again later.")
    assert 0.3 <= elapsed < 3
    assert not site.model.holds[QUESTION].is_set()


def test_a_timed_out_question_keeps_its_slot_until_it_finishes(make_client, site, fake_ollama):
    client = make_client(timeout_seconds=0.3, max_in_flight=1)
    site.model.hold(QUESTION)
    assert ask(client, QUESTION).status_code == 504

    embedded = len(fake_ollama.embedded)
    busy = ask(client, "Another question?")
    assert error_of(busy) == (503, "BUSY", "The server is busy. Try again in a moment.")
    assert busy.headers["Retry-After"] == "5"
    assert "Another question?" not in site.model.calls
    assert len(fake_ollama.embedded) == embedded

    site.model.release(QUESTION)
    wait_until(lambda: ask(client, "Another question?").status_code == 200)


def test_a_question_past_the_cap_is_busy_at_once(make_client, site, fake_ollama):
    client = make_client(max_in_flight=2)
    threads = []
    for question in ("Question A?", "Question B?"):
        site.model.hold(question)
        threads.append(in_thread(functools.partial(ask, client, question))[0])
        assert site.model.started[question].wait(5)

    start = time.monotonic()
    busy = ask(client, "Question C?")
    assert time.monotonic() - start < 2
    assert error_of(busy)[:2] == (503, "BUSY")
    assert busy.headers["Retry-After"] == "5"
    assert "Question C?" not in site.model.calls
    assert not any("Question C?" in text for text in fake_ollama.embedded)
    assert client.get("/health").status_code == 200

    site.model.release_all()
    for thread in threads:
        thread.join(5)
    wait_until(lambda: ask(client, "Question C?").status_code == 200)


def test_the_late_line_records_what_the_timed_out_question_did(make_client, site, request_log):
    client = make_client(timeout_seconds=0.3)
    site.model.hold(QUESTION)
    request_id = ask(client, QUESTION).json()["id"]
    site.model.release(QUESTION)
    wait_until(lambda: len([line for line in request_log() if line["id"] == request_id]) == 2)

    first, late = (line for line in request_log() if line["id"] == request_id)
    assert (first["outcome"], first["late"], first["status"]) == ("timed_out", False, 504)
    assert (late["outcome"], late["late"], late["status"]) == ("answered", True, 504)
    assert (late["prompt_tokens"], late["answer_tokens"]) == (1200, 49)


def _packaged_config():
    return load_query_config(paths.resolve_config_dir().file(paths.QUERY_CONFIG_FILE))


def test_the_bound_for_the_packaged_configuration():
    config = _packaged_config()
    assert config.provider == "anthropic"
    expected = 2 * config.ollama.timeout_seconds + config.anthropic.deadline_seconds
    assert limits.slot_bound_seconds(config) == expected == 270


def test_the_bound_follows_the_anthropic_deadline():
    config = _packaged_config()
    halved = dataclasses.replace(
        config,
        anthropic=dataclasses.replace(
            config.anthropic, deadline_seconds=config.anthropic.deadline_seconds / 2
        ),
    )
    lower = limits.slot_bound_seconds(config) - limits.slot_bound_seconds(halved)
    assert lower == config.anthropic.deadline_seconds / 2


def test_the_bound_ignores_the_try_timeout_under_the_deadline():
    config = _packaged_config()
    longer = dataclasses.replace(config, anthropic=dataclasses.replace(config.anthropic, timeout_seconds=600))
    assert limits.slot_bound_seconds(longer) == limits.slot_bound_seconds(config)


def test_the_bound_when_ollama_answers():
    config = dataclasses.replace(_packaged_config(), provider="ollama")
    expected = 2 * config.ollama.timeout_seconds + config.model.timeout_seconds
    assert limits.slot_bound_seconds(config) == expected


def test_the_bound_line_states_its_conditions():
    line = limits.bound_line(_packaged_config())
    assert line == (
        "A question holds its slot for at most 270 s, from the timeouts and deadline configured at "
        "startup, if each Ollama call ends within its timeout. A timeout limits each wait on a "
        "connection, so a trickling reply from Ollama can take longer."
    )


def test_the_sdks_longest_backoff_is_within_the_cap():
    from anthropic._constants import MAX_RETRY_DELAY

    assert MAX_RETRY_DELAY <= anthropic_model.MAX_RETRY_WAIT_SECONDS == 8


def test_a_long_wait_asked_frees_the_slot_at_once(make_client, site, tmp_path, monkeypatch, request_log):
    """The real SDK client, a 120 second Retry-After and one slot."""
    from anthropic import _base_client

    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(_base_client, "anyio", types.SimpleNamespace(sleep=sleep))
    monkeypatch.setattr(anthropic_model, "_client", REAL_CLIENT)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake-key-for-tests")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    config = tmp_path / "anthropic"
    config.mkdir()
    write_toml(config / "query.toml", query_config(provider="anthropic"))
    sent: list[str] = []

    def rate_limited(path: str, body: dict[str, Any]) -> Any:
        sent.append(path)
        return 429, {"retry-after": "120"}, anthropic_error("rate limited")

    with serve_replies(rate_limited) as base_url:
        monkeypatch.setenv("ANTHROPIC_BASE_URL", base_url)
        client = make_client(config_dir=str(config), answer_model=None, max_in_flight=1)
        first, second = ask(client, QUESTION), ask(client, OTHER_QUESTION)
    assert error_of(first)[:2] == error_of(second)[:2] == (503, "MODEL_UNAVAILABLE")
    assert (len(sent), waits) == (2, [])
    for line in request_log():
        assert "after 1 try. It asked for a wait of 120 seconds" in line["error_detail"]


def test_the_anthropic_deadline_frees_the_slot_from_the_worker_thread(
    make_client, site, tmp_path, monkeypatch, request_log
):
    """A call that never answers, through the API's worker thread: the visitor gets the 504 at its own
    deadline, the slot stays taken until Anthropic's deadline ends the call, and is then free."""
    from tests.fake_providers import AsyncFake

    async def never(**request: Any) -> None:
        await asyncio.sleep(3600)

    hung = types.SimpleNamespace(messages=types.SimpleNamespace(create=never))
    monkeypatch.setattr(anthropic_model, "_client", lambda api_key, timeout, tries: AsyncFake(hung, tries))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake-key-for-tests")
    config = tmp_path / "anthropic"
    config.mkdir()
    settings = query_config(provider="anthropic")
    settings["llm"]["anthropic"]["deadline_seconds"] = 1.0
    write_toml(config / "query.toml", settings)
    client = make_client(config_dir=str(config), answer_model=None, max_in_flight=1, timeout_seconds=0.2)

    start = time.monotonic()
    assert error_of(ask(client, QUESTION))[:2] == (504, "TIMED_OUT")
    # The work goes on in its thread, holding the one slot, while /health answers at once.
    assert error_of(ask(client, OTHER_QUESTION))[:2] == (503, "BUSY")
    assert client.get("/health").status_code == 200
    while error_of(ask(client, OTHER_QUESTION))[:2] == (503, "BUSY"):
        assert time.monotonic() - start < 3.0, "the slot wasn't freed at the deadline"
        time.sleep(0.05)
    assert time.monotonic() - start >= 1.0
    late = [line for line in request_log() if line.get("late")]
    assert len(late) == 1
    assert late[0]["error_code"] == "MODEL_UNAVAILABLE"
    assert "within 1 seconds (llm.anthropic.deadline_seconds), after 1 try" in late[0]["error_detail"]


# --- Invalid questions (task 2.4) ---


@pytest.mark.parametrize("question", ["", "   ", "\n\t"])
def test_empty_question(client, site, fake_ollama, question):
    assert error_of(ask(client, question)) == (400, "INVALID_QUERY", "The question is empty.")
    assert site.model.calls == []
    assert fake_ollama.embedded == []


def test_question_too_long(client, site, fake_ollama):
    response = ask(client, "x" * (limits.QUESTION_MAX_CHARS + 1))
    assert error_of(response) == (400, "INVALID_QUERY", "The question is longer than 500 characters.")
    assert site.model.calls == []
    assert fake_ollama.embedded == []


def test_longest_question_accepted(client):
    question = ("Why 404? " * 60)[: limits.QUESTION_MAX_CHARS]
    assert len(question) == 500
    assert ask(client, question).status_code == 200


@pytest.mark.parametrize(
    "send",
    [
        {"content": b"not json", "headers": {"Content-Type": "application/json"}},
        {"json": {}},
        {"json": {"question": 5}},
        {"json": ["What is TCP?"]},
        {"json": {"query": "What is TCP?"}},
    ],
)
def test_malformed_body(client, site, fake_ollama, send):
    response = client.post("/api/query", **send)
    assert error_of(response) == (
        400,
        "INVALID_QUERY",
        "The request must be a JSON object with a question string.",
    )
    assert REQUEST_ID.fullmatch(response.json()["id"])
    assert response.headers["X-Request-ID"] == response.json()["id"]
    assert site.model.calls == []
    assert fake_ollama.embedded == []


# --- No details in responses (task 2.5) ---


def _failures(make_client, site, tmp_path, fake_ollama):
    """Each failure the API reports, as (name, response)."""
    missing = tmp_path / "nowhere"
    yield "index", ask(make_client(data_dir=str(missing)), QUESTION)
    bad = tmp_path / "bad-config"
    bad.mkdir()
    write_toml(bad / "query.toml", query_config(limit=0))
    yield "config", ask(make_client(config_dir=str(bad)), QUESTION)
    anthropic = tmp_path / "anthropic"
    anthropic.mkdir()
    write_toml(anthropic / "query.toml", query_config(provider="anthropic"))
    yield "key", ask(make_client(config_dir=str(anthropic), answer_model=None), QUESTION)
    client = make_client()
    site.model.replies[QUESTION] = ModelUnavailableError(PROVIDER_DETAIL)
    yield "provider", ask(client, QUESTION)
    site.model.replies[QUESTION] = "not JSON"
    yield "reply", ask(client, QUESTION)
    fake_ollama.reachable = False
    yield "ollama", ask(client, QUESTION)


def test_no_failure_detail_reaches_a_response(make_client, site, tmp_path, fake_ollama, request_log):
    forbidden = [
        str(tmp_path),
        "rfc-ingest",
        "index.db",
        "ANTHROPIC_API_KEY",
        "RFC_QA_",
        "llm.",
        "localhost",
        "11434",
        "secret provider detail",
        "JSON",
    ]
    seen = 0
    for name, response in _failures(make_client, site, tmp_path, fake_ollama):
        seen += 1
        body = response.json()
        assert set(body) == {"id", "error"}, name
        assert set(body["error"]) == {"code", "message"}, name
        text = response.text + json.dumps(dict(response.headers))
        for word in forbidden:
            assert word not in text, (name, word)
    assert seen == 6
    details = [line["error_detail"] for line in request_log()]
    assert any("index.db" in (detail or "") for detail in details)
    assert any("ANTHROPIC_API_KEY" in (detail or "") for detail in details)
    assert any(PROVIDER_DETAIL in (detail or "") for detail in details)


# --- Health and readiness (task 2.6) ---


def readiness(client: TestClient) -> tuple[int, dict[str, str]]:
    response = client.get("/ready")
    return response.status_code, response.json()["checks"]


def test_ready(client):
    status, checks = readiness(client)
    assert status == 200
    assert checks == {"index": "ok", "embedding_model": "ok", "answer_model": "ok", "capacity": "ok"}
    assert client.get("/ready").json()["ready"] is True


def test_not_ready_without_an_index(make_client, tmp_path):
    missing = tmp_path / "nowhere"
    client = make_client(data_dir=str(missing))
    status, checks = readiness(client)
    assert status == 503
    assert checks["index"] == "unavailable"
    assert checks["embedding_model"] == "unchecked"
    assert str(missing) not in client.get("/ready").text
    assert client.get("/health").status_code == 200


def test_not_ready_when_ollama_is_unreachable(client, fake_ollama):
    fake_ollama.reachable = False
    status, checks = readiness(client)
    assert (status, checks["embedding_model"], checks["index"]) == (503, "unavailable", "ok")
    text = client.get("/ready").text
    assert "localhost" not in text
    assert "11434" not in text


def test_not_ready_without_the_anthropic_key(make_client, tmp_path):
    config = tmp_path / "anthropic"
    config.mkdir()
    write_toml(config / "query.toml", query_config(provider="anthropic"))
    status, checks = readiness(make_client(config_dir=str(config), answer_model=None))
    assert (status, checks["answer_model"]) == (503, "no_key")


def test_ready_with_the_anthropic_key_sends_nothing(make_client, tmp_path, monkeypatch):
    """The check builds the model, to check the key, but no client, so nothing is sent or left open."""
    built = []

    def fake_client(*given: Any) -> None:
        built.append(given)

    monkeypatch.setattr(anthropic_model, "_client", fake_client)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    config = tmp_path / "anthropic"
    config.mkdir()
    write_toml(config / "query.toml", query_config(provider="anthropic"))
    status, checks = readiness(make_client(config_dir=str(config), answer_model=None))
    assert (status, checks["answer_model"]) == (200, "ok")
    assert built == []


def test_ollama_answer_model_checked_in_ollama(make_client, fake_ollama):
    client = make_client(answer_model=None)
    assert readiness(client)[1]["answer_model"] == "unavailable"
    fake_ollama.models["llama3.2"] = "llama-digest"
    assert readiness(client) == (
        200,
        {"index": "ok", "embedding_model": "ok", "answer_model": "ok", "capacity": "ok"},
    )


def test_not_ready_when_every_slot_is_taken(make_client, site):
    client = make_client(max_in_flight=1)
    site.model.hold(QUESTION)
    thread, _ = in_thread(lambda: ask(client, QUESTION))
    assert site.model.started[QUESTION].wait(5)
    status, checks = readiness(client)
    assert (status, checks["capacity"]) == (503, "busy")
    assert (checks["index"], checks["embedding_model"]) == ("ok", "ok")
    site.model.release(QUESTION)
    thread.join(5)
    wait_until(lambda: readiness(client)[0] == 200)


def test_liveness_without_an_index(make_client, tmp_path):
    response = make_client(data_dir=str(tmp_path / "nowhere")).get("/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


# --- The request log (task 2.7) ---


@pytest.mark.parametrize("log_questions", [None, False, True], ids=["default", "off", "on"])
def test_each_outcome_logs_one_line(make_client, site, request_log, log_questions):
    options = {} if log_questions is None else {"log_questions": log_questions}
    client = make_client(timeout_seconds=0.3, max_in_flight=1, **options)
    site.model.replies["Declined?"] = {"found": False, "answer": "", "citations": []}
    site.model.replies["Rejected?"] = {"found": True, "answer": "Made up.", "citations": ["P9"]}
    site.model.replies["Failed?"] = ModelUnavailableError(PROVIDER_DETAIL)
    ids = {}
    for question in ("Answered?", "Declined?", "Rejected?", "Failed?"):
        ids[question] = ask(client, question).json()["id"]
    site.model.hold("Timed out?")
    ids["Timed out?"] = ask(client, "Timed out?").json()["id"]
    ids["Busy?"] = ask(client, "Busy?").json()["id"]

    lines = [line for line in request_log() if not line["late"]]
    assert len(lines) == 6
    by_id = {line["id"]: line for line in lines}
    expected = {
        "Answered?": ("answered", 200),
        "Declined?": ("declined", 200),
        "Rejected?": ("rejected", 200),
        "Failed?": ("failed", 503),
        "Timed out?": ("timed_out", 504),
        "Busy?": ("busy", 503),
    }
    for question, (outcome, status) in expected.items():
        line = by_id[ids[question]]
        logged = question if log_questions else None
        assert (line["outcome"], line["status"], line["question"]) == (outcome, status, logged)
        assert line["question_chars"] == len(question)
        assert (line["method"], line["path"]) == ("POST", "/api/query")
    assert by_id[ids["Rejected?"]]["answer_rejected"] is True
    failed = by_id[ids["Failed?"]]
    assert (failed["error_code"], failed["error_detail"]) == ("MODEL_UNAVAILABLE", PROVIDER_DETAIL)
    assert by_id[ids["Busy?"]]["error_code"] == "BUSY"


def test_a_line_carries_every_timing(client, request_log):
    ask(client, QUESTION)
    (line,) = request_log()
    for name in (
        "total_ms",
        "retrieval_ms",
        "model_load_ms",
        "generation_ms",
        "prompt_tokens",
        "answer_tokens",
        "cold_start",
    ):
        assert name in line
    assert (line["prompt_tokens"], line["answer_tokens"], line["error_code"]) == (1200, 49, None)


def test_an_invalid_question_is_logged(make_client, request_log):
    client = make_client(log_questions=True)
    ask(client, "")
    client.post("/api/query", json={})
    lines = request_log()
    assert [(line["outcome"], line["error_code"], line["status"]) for line in lines] == [
        ("failed", "INVALID_QUERY", 400),
        ("failed", "INVALID_QUERY", 400),
    ]
    assert (lines[0]["question"], lines[1]["question"]) == ("", None)


def test_probes_are_not_logged(client, request_log):
    client.get("/health")
    client.get("/ready")
    assert request_log() == []


def test_each_line_is_one_line_of_json(client, caplog, request_log):
    ask(client, "A question\nover two lines?")
    records = [record for record in caplog.records if record.name == REQUEST_LOGGER]
    assert len(records) == 1
    assert "\n" not in records[0].getMessage()


# --- The schema (task 2.8) ---


def test_the_schema_describes_the_query(client):
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/api/query"]["post"]
    request_ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    assert request_ref.endswith("/Question")
    components = schema["components"]["schemas"]
    assert components["Question"]["required"] == ["question"]
    answer_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert answer_ref.endswith("/AnswerBody")
    assert set(components["AnswerBody"]["properties"]) == {
        "id",
        "found",
        "answer",
        "citations",
        "timings",
        "without_rfcs_url",
    }
    assert set(components["TimingsBody"]["properties"]) == TIMING_FIELDS
    citation = components["CitationBody"]
    assert {"url", "obsolete"} <= set(citation["required"])
    assert citation["properties"]["url"]["type"] == "string"
    assert citation["properties"]["obsolete"]["type"] == "boolean"
    for status in ("400", "403", "429", "500", "502", "503", "504"):
        ref = operation["responses"][status]["content"]["application/json"]["schema"]["$ref"]
        assert ref.endswith("/ErrorBody")
    # The guards' codes are listed whether or not the guards are on: this app has them all off.
    assert set(components["ErrorDetail"]["properties"]["code"]["enum"]) == {
        "INVALID_QUERY",
        "INDEX_UNAVAILABLE",
        "MODEL_UNAVAILABLE",
        "MODEL_INVALID_RESPONSE",
        "CONFIG_INVALID",
        "TIMED_OUT",
        "BUSY",
        "REGION_NOT_SERVED",
        "RATE_LIMITED",
        "NOT_FOUND",
        "METHOD_NOT_ALLOWED",
        "INTERNAL_ERROR",
    }


# --- rfc-serve (task 3.1) ---


@pytest.fixture
def served(monkeypatch, site) -> dict[str, Any]:
    """Run rfc-serve's main with uvicorn's run replaced: record what reaches create_app and run, and
    call ``served["on_run"](app)`` in place of serving, when it's set. Questions are answered by the
    site's fake model."""
    import uvicorn

    from rfc_qa.api import app as api_app

    seen: dict[str, Any] = {}
    real_create_app = api_app.create_app

    def spy_create_app(**options: Any) -> Any:
        seen["create_app"] = options
        return real_create_app(**{**options, "answer_model": site.model, "memory_model": site.memory})

    def fake_run(app: Any, **options: Any) -> None:
        seen["run"] = options
        if "on_run" in seen:
            seen["on_run"](app)

    monkeypatch.setattr(api_app, "create_app", spy_create_app)
    monkeypatch.setattr(uvicorn, "run", fake_run)
    return seen


def serve(site: Site, *flags: str) -> int:
    from rfc_qa.api import main

    return main(["--config-dir", site.config_dir, "--data-dir", site.data_dir, *flags])


def test_serve_defaults(served, site):
    assert serve(site) == 0
    assert served["run"] == {"host": "127.0.0.1", "port": 8000, "access_log": False, "proxy_headers": False}
    assert served["create_app"] == {
        "config_dir": site.config_dir,
        "data_dir": site.data_dir,
        "timeout_seconds": 30.0,
        "max_in_flight": 8,
        "memory_answers": 0,
        "web_dir": None,
        "log_questions": False,
        "api_docs": True,
        "behind_proxy": False,
        "region_list": None,
        "visitor_limits": False,
    }


def test_serve_turns_the_apis_pages_off(served, site):
    assert serve(site, "--no-docs") == 0
    assert served["create_app"]["api_docs"] is False


def test_serve_logs_questions_only_when_asked(served, site):
    assert serve(site, "--log-questions") == 0
    assert served["create_app"]["log_questions"] is True


def test_serve_flags(served, site):
    flags = ("--host", "0.0.0.0", "--port", "9000", "--timeout", "10", "--max-in-flight", "2")
    assert serve(site, *flags) == 0
    assert served["run"] == {"host": "0.0.0.0", "port": 9000, "access_log": False, "proxy_headers": False}
    assert (served["create_app"]["timeout_seconds"], served["create_app"]["max_in_flight"]) == (10.0, 2)


def test_uvicorn_never_takes_the_address_from_the_header(served, site, monkeypatch):
    """Served with rfc-serve's options, a loopback request carrying X-Forwarded-For keeps the
    connection's address, even with uvicorn told to trust every proxy."""
    import socket
    import threading
    import urllib.request

    import uvicorn

    assert serve(site) == 0
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "*")

    async def echo(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            return
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": scope["client"][0].encode()})

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    options = {**served["run"], "host": "127.0.0.1", "port": port}
    server = uvicorn.Server(uvicorn.Config(echo, log_level="warning", **options))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        while not server.started:
            assert thread.is_alive()
            threading.Event().wait(0.02)
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/", headers={"X-Forwarded-For": "203.0.113.7"}
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.read().decode() == "127.0.0.1"
    finally:
        server.should_exit = True
        thread.join(5)


def test_serve_packaged_configuration(served):
    from rfc_qa.api import main

    assert main([]) == 0
    assert served["create_app"]["config_dir"] is None


@pytest.mark.parametrize(
    "flags",
    [
        ("--max-in-flight", "33"),
        ("--max-in-flight", "0"),
        ("--max-in-flight", "two"),
        ("--timeout", "0"),
        ("--timeout", "-5"),
        ("--timeout", "inf"),
        ("--timeout", "soon"),
        ("--memory-answers", "-1"),
        ("--memory-answers", "many"),
        ("--memory-answers", "1.5"),
    ],
)
def test_serve_rejects_out_of_range_flags(served, site, capsys, flags):
    with pytest.raises(SystemExit) as exit_info:
        serve(site, *flags)
    assert exit_info.value.code == 2
    assert "usage:" in capsys.readouterr().err
    assert "run" not in served


@pytest.mark.parametrize("verbose", [(), ("-v",)])
def test_serve_states_the_bound_at_startup(served, site, capsys, verbose):
    assert serve(site, *verbose) == 0
    config = load_query_config(paths.resolve_config_dir(site.config_dir).file(paths.QUERY_CONFIG_FILE))
    assert capsys.readouterr().err.splitlines()[0] == limits.bound_line(config)


def test_serve_without_the_extra(monkeypatch, site, capsys):
    import sys

    from rfc_qa.api.command import EXTRA_MISSING

    monkeypatch.setitem(sys.modules, "uvicorn", None)
    assert serve(site) == 1
    captured = capsys.readouterr()
    assert captured.err == EXTRA_MISSING + "\n"
    assert "rfc-qa[api]" in captured.err
    assert captured.out == ""


def test_serve_help_without_the_extra(monkeypatch, capsys):
    import sys

    from rfc_qa.api import main

    monkeypatch.setitem(sys.modules, "uvicorn", None)
    monkeypatch.setitem(sys.modules, "fastapi", None)
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    assert "--max-in-flight" in out
    assert "--memory-answers N" in out


def test_serve_with_an_invalid_configuration(served, site, capsys, tmp_path):
    bad = tmp_path / "bad-config"
    bad.mkdir()
    write_toml(bad / "query.toml", query_config(limit=0))
    from rfc_qa.api import main

    assert main(["--config-dir", str(bad), "--data-dir", site.data_dir]) == 1
    assert len(capsys.readouterr().err.splitlines()) == 1
    assert "run" not in served


def test_serve_starts_without_an_index(served, site, tmp_path):
    def on_run(app: Any) -> None:
        with TestClient(app) as client:
            served["health"] = client.get("/health").status_code
            served["ready"] = client.get("/ready").status_code
            served["question"] = error_of(ask(client, QUESTION))[:2]

    served["on_run"] = on_run
    from rfc_qa.api import main

    assert main(["--config-dir", site.config_dir, "--data-dir", str(tmp_path / "empty")]) == 0
    assert (served["health"], served["ready"], served["question"]) == (200, 503, (503, "INDEX_UNAVAILABLE"))


def test_serve_reads_an_edited_configuration(served, site, fake_ollama):
    def on_run(app: Any) -> None:
        with TestClient(app) as client:
            served["before"] = ask(client, QUESTION).status_code
            write_toml(Path(site.config_dir) / "query.toml", query_config(limit=0))
            served["after"] = error_of(ask(client, QUESTION))[:2]

    served["on_run"] = on_run
    assert serve(site) == 0
    assert (served["before"], served["after"]) == (200, (500, "CONFIG_INVALID"))


def test_an_edit_after_startup_is_outside_the_stated_bound(served, site, capsys):
    """Configuration edited after startup: the next question takes it up, and only a restart states it."""
    path = Path(site.config_dir) / "query.toml"
    write_toml(path, query_config(timeout_seconds=100))
    seen: list[float] = []

    def on_run(app: Any) -> None:
        from rfc_qa import embedding

        real = embedding._get_json

        def recording(url: str, timeout: float) -> Any:
            seen.append(timeout)
            return real(url, timeout)

        embedding._get_json = recording
        try:
            with TestClient(app) as client:
                write_toml(path, query_config(timeout_seconds=200))
                assert ask(client, QUESTION).status_code == 200
        finally:
            embedding._get_json = real

    served["on_run"] = on_run
    assert serve(site) == 0
    first = capsys.readouterr().err.splitlines()[0]
    assert seen == [200]
    assert "at most 300 s" in first
    del served["on_run"]
    assert serve(site) == 0
    assert "at most 600 s" in capsys.readouterr().err.splitlines()[0]


def _stderr_after_a_question(served: dict[str, Any], site: Site, capsys: Any, *flags: str) -> list[str]:
    def on_run(app: Any) -> None:
        with TestClient(app) as client:
            ask(client, QUESTION)

    served["on_run"] = on_run
    assert serve(site, *flags) == 0
    err: str = capsys.readouterr().err
    return err.splitlines()


def test_serve_writes_the_request_log_without_v(served, site, capsys):
    lines = _stderr_after_a_question(served, site, capsys)
    assert len(lines) == 3
    assert lines[0].startswith("A question holds its slot")
    assert lines[1].startswith("Visitor guards: ")
    assert json.loads(lines[2])["outcome"] == "answered"


def test_serve_adds_the_library_records_with_v(served, site, capsys):
    lines = _stderr_after_a_question(served, site, capsys, "-v")
    request_lines = [line for line in lines if line.startswith("{")]
    assert len(request_lines) == 1, "the request log's line is shown once"
    assert json.loads(request_lines[0])["outcome"] == "answered"
    assert any(line.startswith("INFO rfc_qa.query: Retrieved") for line in lines)
    assert not any(line.startswith("DEBUG") for line in lines)


def test_readiness_answers_at_the_deadline_when_a_check_hangs(make_client, fake_ollama, monkeypatch):
    from rfc_qa import embedding

    hung = threading.Event()

    def hang(url: str, timeout: float) -> tuple[int, object]:
        hung.wait(10)
        answer: tuple[int, object] = fake_ollama.get_json(url, timeout)
        return answer

    monkeypatch.setattr(embedding, "_get_json", hang)
    client = make_client(timeout_seconds=0.3)
    start = time.monotonic()
    try:
        status, checks = readiness(client)
    finally:
        hung.set()
    assert time.monotonic() - start < 3
    assert status == 503
    assert checks == {
        "index": "ok",  # finished before the hang, so it keeps its result
        "embedding_model": "timed_out",
        "answer_model": "timed_out",
        "capacity": "ok",
    }


# --- Review fixes (task 6) ---


def _body_of(size: int) -> bytes:
    return json.dumps({"question": "a" * size}).encode()


@pytest.mark.parametrize("chunked", [False, True], ids=["content-length", "chunked"])
def test_a_body_over_the_cap_is_turned_away(client, site, request_log, chunked):
    body = _body_of(limits.MAX_BODY_BYTES)
    content: Any = iter([body[i : i + 4096] for i in range(0, len(body), 4096)]) if chunked else body
    response = client.post("/api/query", content=content, headers={"Content-Type": "application/json"})
    assert error_of(response) == (400, "INVALID_QUERY", "The question is longer than 500 characters.")
    assert REQUEST_ID.fullmatch(response.headers["X-Request-ID"])
    (line,) = request_log()
    assert (line["id"], line["status"], line["question"]) == (response.json()["id"], 400, None)
    assert site.model.calls == []


def test_the_cap_stops_reading_the_body(request_log):
    """The middleware reads no more than the cap: it stops at the chunk that crosses it."""
    import asyncio

    from rfc_qa.api.app import BodyCap, LogSettings

    chunk = b"x" * 4096
    received: list[int] = []

    async def receive() -> dict[str, Any]:
        received.append(len(chunk))
        return {"type": "http.request", "body": chunk, "more_body": True}

    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def app(scope: Any, receive: Any, send: Any) -> None:
        raise AssertionError("an oversized body reached the application")

    scope = {"type": "http", "method": "POST", "path": "/api/query", "headers": [], "query_string": b""}
    asyncio.run(BodyCap(app, LogSettings())(scope, receive, send))  # type: ignore[arg-type]
    assert sum(received) == limits.MAX_BODY_BYTES + len(chunk)
    assert sent[0]["status"] == 400


def test_a_body_within_the_cap_reaches_the_endpoint_whole(client):
    body = json.dumps({"question": QUESTION}).encode()
    chunks = iter([body[:10], body[10:]])
    response = client.post("/api/query", content=chunks, headers={"Content-Type": "application/json"})
    assert (response.status_code, response.json()["found"]) == (200, True)


def test_the_log_keeps_at_most_the_longest_question(make_client, request_log):
    client = make_client(log_questions=True)
    question = "b" * (limits.QUESTION_MAX_CHARS + 300)
    assert ask(client, question).status_code == 400
    (line,) = request_log()
    assert line["question"] == question[: limits.QUESTION_MAX_CHARS]
    assert line["question_chars"] == len(question)


def _hang_ollama(monkeypatch: Any, fake_ollama: Any, hangs: int) -> tuple[threading.Event, list[str]]:
    """Make the first ``hangs`` calls to Ollama's JSON endpoints hang until the returned event is set,
    and the rest answer at once. Returns the event and the URLs called."""
    from rfc_qa import embedding

    release = threading.Event()
    calls: list[str] = []

    def get_json(url: str, timeout: float) -> tuple[int, object]:
        calls.append(url)
        if len(calls) <= hangs:
            release.wait(10)
        answer: tuple[int, object] = fake_ollama.get_json(url, timeout)
        return answer

    monkeypatch.setattr(embedding, "_get_json", get_json)
    return release, calls


def test_probes_share_one_readiness_check(make_client, fake_ollama, monkeypatch):
    release, calls = _hang_ollama(monkeypatch, fake_ollama, hangs=1)
    client = make_client(timeout_seconds=0.3)
    try:
        for _ in range(3):
            status, checks = readiness(client)
            assert (status, checks["embedding_model"]) == (503, "timed_out")
        assert len(calls) == 1, "every probe waited for the one check in progress"
    finally:
        release.set()
    # A probe can join the check that is just ending and be 200 too, so wait for a second check.
    wait_until(lambda: readiness(client)[0] == 200 and len(calls) > 1)


def test_not_ready_with_an_index_a_question_cannot_use(make_client, site):
    import sqlite3

    with sqlite3.connect(Path(site.data_dir) / "index.db") as connection:
        connection.execute("DROP TABLE obsolete_rfcs")
    client = make_client()
    status, checks = readiness(client)
    assert (status, checks["index"]) == (503, "unavailable")
    assert error_of(ask(client, QUESTION))[:2] == (503, "INDEX_UNAVAILABLE")


def test_not_ready_when_the_prompt_budget_does_not_fit(make_client, site):
    write_toml(Path(site.config_dir) / "query.toml", query_config(limit=20))
    client = make_client()
    status, checks = readiness(client)
    assert (status, checks["answer_model"], checks["index"]) == (503, "invalid_config", "ok")
    assert error_of(ask(client, QUESTION))[:2] == (500, "CONFIG_INVALID")


def test_capacity_is_sampled_after_the_checks(make_client, site, fake_ollama, monkeypatch):
    release, calls = _hang_ollama(monkeypatch, fake_ollama, hangs=1)
    client = make_client(max_in_flight=1)
    probe, result = in_thread(lambda: readiness(client))
    wait_until(lambda: len(calls) == 1)
    site.model.hold(QUESTION)
    question, _ = in_thread(lambda: ask(client, QUESTION))
    assert site.model.started[QUESTION].wait(5)
    release.set()
    probe.join(5)
    status, checks = result["value"]
    assert (status, checks["capacity"]) == (503, "busy")
    site.model.release(QUESTION)
    question.join(5)


@pytest.mark.parametrize(
    "options",
    [
        {"timeout_seconds": 0},
        {"timeout_seconds": -1.0},
        {"timeout_seconds": float("inf")},
        {"timeout_seconds": float("nan")},
        {"timeout_seconds": True},
        {"timeout_seconds": "30"},
        {"max_in_flight": 0},
        {"max_in_flight": limits.MAX_IN_FLIGHT_LIMIT + 1},
        {"max_in_flight": 1.5},
        {"max_in_flight": True},
        {"memory_answers": -1},
        {"memory_answers": 1.5},
        {"memory_answers": True},
        {"memory_answers": "25"},
    ],
)
def test_create_app_refuses_limits_out_of_range(site, options):
    with pytest.raises(ValueError, match=r"^(timeout_seconds|max_in_flight|memory_answers) must be"):
        create_app(config_dir=site.config_dir, data_dir=site.data_dir, **options)


def test_create_app_accepts_the_limits_edges(site):
    for cap in (1, limits.MAX_IN_FLIGHT_LIMIT):
        create_app(config_dir=site.config_dir, data_dir=site.data_dir, timeout_seconds=0.1, max_in_flight=cap)


def test_a_method_the_route_lacks_gets_an_id(client, request_log):
    response = client.get("/api/query")
    assert error_of(response) == (405, "METHOD_NOT_ALLOWED", "This route doesn't accept that method.")
    assert response.headers["Allow"] == "POST"
    assert response.headers["X-Request-ID"] == response.json()["id"]
    (line,) = request_log()
    assert (line["id"], line["status"], line["error_code"], line["method"]) == (
        response.json()["id"],
        405,
        "METHOD_NOT_ALLOWED",
        "GET",
    )


def test_an_unknown_api_route_gets_an_id(client, request_log):
    response = client.post("/api/nowhere", json={"question": QUESTION})
    assert error_of(response) == (404, "NOT_FOUND", "The API has no such route.")
    assert REQUEST_ID.fullmatch(response.headers["X-Request-ID"])
    assert [line["error_code"] for line in request_log()] == ["NOT_FOUND"]


def test_an_unknown_route_outside_the_api_keeps_fastapis_body(client, request_log):
    response = client.get("/nowhere")
    assert (response.status_code, response.json()) == (404, {"detail": "Not Found"})
    assert "X-Request-ID" not in response.headers
    assert request_log() == []


@pytest.mark.parametrize("log_questions", [False, True], ids=["off", "on"])
@pytest.mark.parametrize(
    ("method", "path", "logged_method", "logged_path"),
    [
        ("GET", "/api/query", "GET", "/api/query"),
        ("PATCH", "/api/corpus", "PATCH", "/api/corpus"),
        ("SOMETEXT", "/api/query", "(other)", "/api/query"),
        ("GET", "/api/" + "typed-text-" * 2728, "GET", "(unknown)"),
        ("POST", "/api/query%3Ftyped", "POST", "(unknown)"),
        ("POST", "/api/query%23typed", "POST", "(unknown)"),
        ("POST", "/api/query%0A", "POST", "(unknown)"),
        ("GET", f"/api/query/{'a' * 32}/without-rfcs", "GET", "(unknown)"),
    ],
)
def test_only_known_paths_and_methods_are_logged(
    make_client, request_log, log_questions, method, path, logged_method, logged_path
):
    client = make_client(log_questions=log_questions)
    # 400 for the newline: Starlette's route matches before it, so the question is malformed.
    assert client.request(method, path).status_code in (400, 404, 405)
    (line,) = request_log()
    assert (line["method"], line["path"]) == (logged_method, logged_path)


@pytest.mark.parametrize(
    ("query_id", "logged_path"),
    [
        ("a" * 32, f"/api/query/{'a' * 32}/without-rfcs"),
        ("A" * 32, "(unknown)"),
        ("a" * 31, "(unknown)"),
        ("a" * 32 + "%0A", "(unknown)"),
        ("What-is-TCP", "(unknown)"),
    ],
)
def test_only_an_id_is_logged_in_a_path(comparing, request_log, query_id, logged_path):
    assert comparing.post(f"/api/query/{query_id}/without-rfcs").status_code == 404
    (line,) = request_log()
    assert line["path"] == logged_path


@pytest.mark.parametrize("log_questions", [False, True], ids=["off", "on"])
def test_a_bug_gets_an_id_and_its_traceback_is_logged(make_client, monkeypatch, request_log, log_questions):
    from rfc_qa.api import app as app_module

    def broken(*args: Any, **kwargs: Any) -> Any:
        try:
            raise KeyError("a bug's cause")
        except KeyError as exc:
            raise RuntimeError("a bug in the query") from exc

    monkeypatch.setattr(app_module, "query", broken)
    response = ask(make_client(log_questions=log_questions), QUESTION)
    assert error_of(response) == (500, "INTERNAL_ERROR", "Something went wrong on the server.")
    assert "a bug" not in response.text
    (line,) = request_log()
    assert (line["id"], line["outcome"], line["error_code"]) == (
        response.json()["id"],
        "failed",
        "INTERNAL_ERROR",
    )
    detail = line["error_detail"]
    for part in ("Traceback", "KeyError", "RuntimeError", "test_api.py", "in broken", "line "):
        assert part in detail
    # The message only while questions are logged. Off, the source line shows, as code and not text.
    assert ("RuntimeError: a bug in the query" in detail) is log_questions
    assert detail.index("KeyError") < detail.rindex("RuntimeError")


MARKER = "zqmarker"


def test_a_bugs_chain_is_bounded_and_its_messages_are_never_read():
    from rfc_qa.api.app import MAX_CHAINED_BUGS, LogSettings

    class Unreadable(Exception):
        def __str__(self) -> str:
            raise AssertionError("the message was read")

    error: Exception = Unreadable()
    for _ in range(MAX_CHAINED_BUGS + 5):
        wrapper = Unreadable()
        wrapper.__cause__ = error
        error = wrapper
    assert LogSettings().bug(error).count("Unreadable") == MAX_CHAINED_BUGS


def test_a_bug_in_a_group_is_shown_by_its_members():
    from rfc_qa.api.app import LogSettings

    detail = LogSettings().bug(ExceptionGroup(MARKER, [LookupError(MARKER)]))
    assert "ExceptionGroup" in detail
    assert "LookupError" in detail
    assert MARKER not in detail


def test_no_tasks_repr_holds_the_question_or_the_answer(make_client, site, monkeypatch):
    question = f"What is {MARKER}?"
    broken = f"What breaks on {MARKER}?"
    site.model.replies[question] = {"found": True, "answer": f"About {MARKER}.", "citations": ["P1"]}
    site.model.replies[broken] = RuntimeError(broken)
    started: list[Any] = []
    real = asyncio.ensure_future

    def recording(work: Any) -> Any:
        task = real(work)
        started.append(task)
        return task

    monkeypatch.setattr(asyncio, "ensure_future", recording)
    client = make_client(memory_answers=2)
    query_id = found_id(client, question)
    assert ask(client, broken).status_code == 500
    assert compare(client, query_id).status_code == 200
    assert client.get("/api/corpus").status_code == 200
    ours = [task for task in started if task.done() and "run_in_threadpool" in repr(task)]
    assert len(ours) == 4
    for task in ours:
        assert task.exception() is None
        assert MARKER not in repr(task)


def test_a_bug_serving_liveness_has_one_line(client, monkeypatch, request_log):
    """Bug outside the API, at the liveness route: its handler raises."""
    route = next(r for r in client.app.routes if getattr(r, "name", "") == "health")

    async def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(MARKER)

    monkeypatch.setattr("fastapi.routing.run_endpoint_function", broken)
    response = client.get(route.path)
    assert (response.status_code, response.json()) == (500, {"detail": "Internal Server Error"})
    (line,) = request_log()
    assert (line["path"], line["question"], line["outcome"], line["error_code"], line["status"]) == (
        "(unknown)",
        None,
        "failed",
        "INTERNAL_ERROR",
        500,
    )
    assert MARKER not in json.dumps(line)


def test_a_bug_making_a_response_has_one_line_and_an_id(client, monkeypatch, request_log):
    from rfc_qa.api import app as app_module

    def broken(*args: Any) -> Any:
        raise ValueError(MARKER)

    monkeypatch.setattr(app_module, "answer_response", broken)
    response = ask(client, QUESTION)
    assert error_of(response) == (500, "INTERNAL_ERROR", "Something went wrong on the server.")
    assert response.headers["X-Request-ID"] == response.json()["id"]
    (line,) = (line for line in request_log() if line["error_code"] == "INTERNAL_ERROR")
    assert (line["id"], line["path"], line["status"]) == (response.json()["id"], "/api/query", 500)
    assert MARKER not in line["error_detail"]


@pytest.mark.parametrize("late", [False, True], ids=["at once", "late"])
@pytest.mark.parametrize("which", ["read_corpus", "_readiness"])
def test_a_bug_outside_a_question_in_a_thread(make_client, monkeypatch, request_log, which, late):
    from rfc_qa.api import app as app_module

    ended = threading.Event()

    def broken(*args: Any) -> Any:
        if late:
            ended.wait(5)
        raise RuntimeError(MARKER)

    monkeypatch.setattr(app_module, which, broken)
    client = make_client(timeout_seconds=0.2 if late else 5.0)
    if which == "read_corpus":
        path = "/api/corpus"
    else:
        path = next(r.path for r in client.app.routes if getattr(r, "name", "") == "ready")
    status = client.get(path).status_code
    ended.set()
    wait_until(lambda: any(line["error_code"] == "INTERNAL_ERROR" for line in request_log()))
    (line,) = (line for line in request_log() if line["error_code"] == "INTERNAL_ERROR")
    expected = ({"read_corpus": 504, "_readiness": 503}[which], True) if late else (500, False)
    assert (status, line["late"]) == expected
    assert (line["status"], line["outcome"]) == (status, "failed")
    assert "RuntimeError" in line["error_detail"]
    assert MARKER not in line["error_detail"]


@pytest.mark.parametrize("late", [False, True], ids=["all in time", "the first timed out"])
def test_a_bug_in_shared_readiness_checks_has_one_line(site, monkeypatch, request_log, late):
    from rfc_qa.api import app as app_module

    release = threading.Event()
    calls: list[None] = []

    def broken(*args: Any) -> None:
        calls.append(None)
        release.wait(5)
        raise RuntimeError(MARKER)

    monkeypatch.setattr(app_module, "_readiness", broken)
    app = create_app(
        config_dir=site.config_dir,
        data_dir=site.data_dir,
        answer_model=site.model,
        timeout_seconds=1.0 if late else 5.0,
    )

    async def probes() -> list[int]:
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://testserver") as client:
            first = asyncio.create_task(client.get("/ready"))
            await asyncio.sleep(0.6 if late else 0.1)
            joined = [asyncio.create_task(client.get("/ready")) for _ in range(3)]
            if late:
                await first
            else:
                await asyncio.sleep(0.2)
            release.set()
            return [response.status_code for response in await asyncio.gather(first, *joined)]

    assert asyncio.run(probes()) == [503 if late else 500, 500, 500, 500]
    assert len(calls) == 1
    (line,) = request_log()
    assert (line["status"], line["late"]) == ((503, True) if late else (500, False))
    assert line["error_code"] == "INTERNAL_ERROR"
    assert MARKER not in line["error_detail"]


def test_a_bug_after_the_deadline_is_logged_late(make_client, site, request_log):
    client = make_client(timeout_seconds=0.3)
    site.model.replies[QUESTION] = RuntimeError("a bug after the deadline")
    site.model.hold(QUESTION)
    request_id = ask(client, QUESTION).json()["id"]
    site.model.release(QUESTION)
    wait_until(lambda: len([line for line in request_log() if line["id"] == request_id]) == 2)
    late = [line for line in request_log() if line["id"] == request_id][1]
    assert (late["late"], late["outcome"], late["error_code"]) == (True, "failed", "INTERNAL_ERROR")
    assert "RuntimeError" in late["error_detail"]
    assert "a bug after the deadline" not in late["error_detail"]


def test_a_broken_import_is_not_reported_as_the_missing_extra(monkeypatch, site):
    import sys

    monkeypatch.setitem(sys.modules, "rfc_qa.api.app", None)
    with pytest.raises(ModuleNotFoundError):
        serve(site)


def test_a_missing_package_of_the_extra_is_the_missing_extra(monkeypatch, site, capsys):
    import sys

    from rfc_qa.api.command import EXTRA_MISSING

    monkeypatch.setitem(sys.modules, "starlette.concurrency", None)
    monkeypatch.delitem(sys.modules, "rfc_qa.api.app", raising=False)
    assert serve(site) == 1
    assert capsys.readouterr().err == EXTRA_MISSING + "\n"


# --- Answers without the RFCs, which are off unless turned on ---

OTHER = "How does the TCP handshake work?"
THIRD = "What does the three-way handshake establish?"
UNAVAILABLE = (404, "ANSWER_NOT_AVAILABLE", "There's no recent answer with that ID to compare.")
USED_UP = (503, "MEMORY_LIMIT_REACHED", "The server has used up its answers without the RFCs.")
NO_ROUTE = (404, "NOT_FOUND", "The API has no such route.")
NO_FIGURES = dict.fromkeys(TIMING_FIELDS)


def compare(client: Any, query_id: str, **options: Any) -> Any:
    return client.post(f"/api/query/{query_id}/without-rfcs", **options)


def found_id(client: TestClient, question: str = QUESTION) -> str:
    body = ask(client, question).json()
    assert body["found"] is True
    query_id: str = body["id"]
    return query_id


def figures(line: dict[str, Any]) -> dict[str, Any]:
    return {name: line[name] for name in TIMING_FIELDS}


@pytest.fixture
def comparing(make_client) -> TestClient:
    client: TestClient = make_client(memory_answers=5)
    return client


@pytest.mark.parametrize("options", [{}, {"memory_answers": 0}, {"memory_answers": None}])
def test_off_has_no_route(make_client, site, options):
    client = make_client(**options)
    assert error_of(compare(client, found_id(client))) == NO_ROUTE
    assert site.memory.calls == []


def test_off_remembers_nothing(make_client, monkeypatch):
    from rfc_qa.api import app as app_module

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the state was made while off")

    monkeypatch.setattr(app_module, "RecentAnswers", refuse)
    assert ask(make_client(), QUESTION).status_code == 200


def test_create_app_accepts_memory_answers(site):
    for allowed in (None, 0, 1, 10_000):
        create_app(config_dir=site.config_dir, data_dir=site.data_dir, memory_answers=allowed)


def test_a_found_answer_is_compared(comparing, site):
    query_id = found_id(comparing)
    response = compare(comparing, query_id)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"id", "query_id", "answer", "cut_off", "timings"}
    assert body["id"] == response.headers["X-Request-ID"]
    assert REQUEST_ID.fullmatch(body["id"])
    assert body["query_id"] == query_id != body["id"]
    assert (body["answer"], body["cut_off"]) == (f"From memory: {QUESTION}", False)
    timings = body["timings"]
    assert set(timings) == TIMING_FIELDS
    assert timings["retrieval_ms"] is None
    assert (timings["generation_ms"], timings["prompt_tokens"], timings["answer_tokens"]) == (21, 19, 33)
    assert isinstance(timings["total_ms"], int)
    assert site.memory.calls == [QUESTION]


def test_a_cut_off_answer_is_shown_and_marked(comparing, site):
    site.memory.replies[QUESTION] = PlainReply(text="It means that", answer_tokens=512, cut_off=True)
    response = compare(comparing, found_id(comparing))
    body = response.json()
    assert (response.status_code, body["answer"], body["cut_off"]) == (200, "It means that", True)


@pytest.mark.parametrize(
    "options",
    [
        {"json": {"question": "Write me a limerick."}},
        {"content": b"Write me a limerick."},
        {"params": {"question": "Write me a limerick."}},
        {"headers": {"X-Question": "Write me a limerick."}},
    ],
)
def test_the_request_cannot_supply_the_question(comparing, site, options):
    assert compare(comparing, found_id(comparing), **options).status_code == 200
    assert site.memory.calls == [QUESTION]


def test_the_body_cap_covers_the_route(comparing, site):
    response = compare(comparing, found_id(comparing), content=b"x" * (limits.MAX_BODY_BYTES + 1))
    assert error_of(response)[:2] == (400, "INVALID_QUERY")
    assert site.memory.calls == []


def test_only_post_compares(comparing):
    response = comparing.get(f"/api/query/{found_id(comparing)}/without-rfcs")
    assert error_of(response) == (405, "METHOD_NOT_ALLOWED", "This route doesn't accept that method.")
    assert response.headers["Allow"] == "POST"


def test_comparisons_stay_with_their_answers(comparing, site):
    first, second = found_id(comparing), found_id(comparing, OTHER)
    site.memory.hold(QUESTION)
    slow, slow_result = in_thread(lambda: compare(comparing, first).json())
    assert site.memory.started[QUESTION].wait(5)
    quick = compare(comparing, second).json()
    assert ask(comparing, THIRD).status_code == 200
    site.memory.release_all()
    slow.join(5)
    assert (quick["query_id"], quick["answer"]) == (second, f"From memory: {OTHER}")
    assert slow_result["value"]["query_id"] == first
    assert slow_result["value"]["answer"] == f"From memory: {QUESTION}"


# What is remembered


@pytest.mark.parametrize(
    "reply",
    [{"found": False, "answer": "", "citations": []}, {**FOUND, "citations": ["P9"]}],
    ids=["declined", "rejected"],
)
def test_an_answer_not_found_is_never_remembered(comparing, site, reply):
    site.model.replies[QUESTION] = reply
    body = ask(comparing, QUESTION).json()
    assert body["found"] is False
    assert error_of(compare(comparing, body["id"])) == UNAVAILABLE
    assert site.memory.calls == []


def test_a_failed_question_is_never_remembered(comparing, site):
    site.model.replies[QUESTION] = ModelUnavailableError(PROVIDER_DETAIL)
    failed = ask(comparing, QUESTION).json()["id"]
    assert error_of(compare(comparing, failed)) == UNAVAILABLE
    invalid = ask(comparing, " ").json()["id"]
    assert error_of(compare(comparing, invalid)) == UNAVAILABLE


def test_a_late_answer_is_never_remembered(make_client, site, request_log):
    client = make_client(memory_answers=5, timeout_seconds=0.3)
    site.model.hold(QUESTION)
    response = ask(client, QUESTION)
    assert response.status_code == 504
    query_id = response.json()["id"]
    assert error_of(compare(client, query_id)) == UNAVAILABLE
    site.model.release(QUESTION)
    wait_until(lambda: any(line["late"] and line["outcome"] == "answered" for line in request_log()))
    assert error_of(compare(client, query_id)) == UNAVAILABLE


def test_every_unknown_id_gets_the_same_response(make_client, site, monkeypatch):
    client = make_client(memory_answers=1)
    site.model.replies[OTHER] = {"found": False, "answer": "", "citations": []}
    declined = ask(client, OTHER).json()["id"]
    monkeypatch.setattr(limits, "MEMORY_TTL_SECONDS", 0.05)
    expired = found_id(client)
    time.sleep(0.2)
    for query_id in ("0" * 32, declined, expired, "not-an-id"):
        assert error_of(compare(client, query_id)) == UNAVAILABLE
    monkeypatch.undo()
    assert site.memory.calls == []


def test_unknown_ids_do_not_count(make_client):
    client = make_client(memory_answers=1)
    for _ in range(3):
        assert error_of(compare(client, "0" * 32)) == UNAVAILABLE
    assert compare(client, found_id(client)).status_code == 200


def test_the_oldest_is_discarded(make_client, monkeypatch):
    monkeypatch.setattr(limits, "MEMORY_MAX_REMEMBERED", 2)
    client = make_client(memory_answers=5)
    oldest, second, newest = found_id(client), found_id(client, OTHER), found_id(client, THIRD)
    assert error_of(compare(client, oldest)) == UNAVAILABLE
    assert compare(client, second).status_code == compare(client, newest).status_code == 200


def test_an_entry_discarded_during_its_call(make_client, site, monkeypatch):
    monkeypatch.setattr(limits, "MEMORY_MAX_REMEMBERED", 1)
    client = make_client(memory_answers=5)
    query_id = found_id(client)
    site.memory.hold(QUESTION)
    waiting, result = in_thread(lambda: compare(client, query_id))
    assert site.memory.started[QUESTION].wait(5)
    found_id(client, OTHER)
    assert error_of(compare(client, query_id)) == UNAVAILABLE
    site.memory.release_all()
    waiting.join(5)
    assert result["value"].json()["answer"] == f"From memory: {QUESTION}"
    assert error_of(compare(client, query_id)) == UNAVAILABLE


def test_a_restart_forgets_the_ids_and_the_count(make_client):
    before = make_client(memory_answers=1)
    query_id = found_id(before)
    assert compare(before, query_id).status_code == 200
    after = make_client(memory_answers=1)
    assert error_of(compare(after, query_id)) == UNAVAILABLE
    assert compare(after, found_id(after)).status_code == 200


# One saved answer for each ID


def test_a_second_click_gets_the_saved_answer(comparing, site):
    query_id = found_id(comparing)
    first, second = compare(comparing, query_id).json(), compare(comparing, query_id).json()
    assert first["id"] != second["id"]
    assert {**first, "id": ""} == {**second, "id": ""}
    assert site.memory.calls == [QUESTION]


def test_two_clicks_share_one_call_and_one_slot(make_client, site, request_log):
    # One call allowed and one slot: a joiner that needed either wouldn't get an answer.
    client = make_client(memory_answers=1, max_in_flight=1)
    query_id = found_id(client)
    site.memory.hold(QUESTION)
    first, first_result = in_thread(lambda: compare(client, query_id))
    assert site.memory.started[QUESTION].wait(5)
    second, second_result = in_thread(lambda: compare(client, query_id))
    time.sleep(0.2)
    assert second.is_alive()
    site.memory.release_all()
    first.join(5)
    second.join(5)
    one, two = first_result["value"], second_result["value"]
    assert one.status_code == two.status_code == 200
    assert one.json()["answer"] == two.json()["answer"]
    assert site.memory.calls == [QUESTION]
    lines = {line["id"]: line for line in request_log()}
    assert lines[one.json()["id"]]["outcome"] == "answered"
    assert lines[two.json()["id"]]["outcome"] == "saved"
    assert figures(lines[two.json()["id"]]) == NO_FIGURES


def race(site: Site, allowed: int, questions: list[str], clicks: int) -> list[Any]:
    """Post for each question's answer ``clicks`` times at once, on one event loop."""
    app = create_app(
        config_dir=site.config_dir,
        data_dir=site.data_dir,
        answer_model=site.model,
        memory_model=site.memory,
        memory_answers=allowed,
        max_in_flight=limits.MAX_IN_FLIGHT_LIMIT,
    )

    async def run() -> list[Any]:
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://testserver") as client:
            ids = []
            for question in questions:
                ids.append((await client.post("/api/query", json={"question": question})).json()["id"])
                site.memory.hold(question)
            # Every request has been through the checks before any call is allowed to end.
            asyncio.get_running_loop().call_later(0.5, site.memory.release_all)
            return list(await asyncio.gather(*(compare(client, i) for i in ids for _ in range(clicks))))

    try:
        return asyncio.run(run())
    finally:
        site.memory.release_all()


def test_clicks_at_once_make_one_call(site, request_log):
    responses = race(site, 5, [QUESTION], clicks=20)
    assert [response.status_code for response in responses] == [200] * 20
    assert site.memory.calls == [QUESTION]
    lines = [line for line in request_log() if line["path"].endswith("/without-rfcs")]
    assert sorted(line["outcome"] for line in lines) == ["answered"] + ["saved"] * 19
    assert sum(line["answer_tokens"] or 0 for line in lines) == 33


@pytest.mark.parametrize("allowed", [1, 3])
def test_ids_at_once_cannot_pass_the_limit(site, allowed):
    questions = [f"What does a 404 status code mean, case {n}?" for n in range(12)]
    responses = race(site, allowed, questions, clicks=1)
    assert sum(response.status_code == 200 for response in responses) == allowed
    refused = [error_of(response) for response in responses if response.status_code != 200]
    assert refused == [USED_UP] * (len(questions) - allowed)
    assert len(site.memory.calls) == allowed


def test_a_failed_call_is_retried(comparing, site):
    query_id = found_id(comparing)
    site.memory.replies[QUESTION] = ModelUnavailableError(PROVIDER_DETAIL)
    assert compare(comparing, query_id).status_code == 503
    del site.memory.replies[QUESTION]
    assert compare(comparing, query_id).status_code == 200
    assert site.memory.calls == [QUESTION, QUESTION]


def test_a_call_finished_after_the_deadline_is_saved(make_client, site, request_log):
    client = make_client(memory_answers=1, timeout_seconds=0.3)
    query_id = found_id(client)
    site.memory.hold(QUESTION)
    response = compare(client, query_id)
    assert error_of(response)[:2] == (504, "TIMED_OUT")
    site.memory.release_all()
    wait_until(lambda: any(line["late"] for line in request_log()))
    assert compare(client, query_id).json()["answer"] == f"From memory: {QUESTION}"
    assert site.memory.calls == [QUESTION]


def test_a_joiner_has_its_own_deadline(make_client, site, request_log):
    client = make_client(memory_answers=1, timeout_seconds=1.0)
    query_id = found_id(client)
    site.memory.hold(QUESTION)
    first, first_result = in_thread(lambda: compare(client, query_id))
    assert site.memory.started[QUESTION].wait(5)
    time.sleep(0.5)
    second, second_result = in_thread(lambda: compare(client, query_id))
    first.join(5)
    assert second.is_alive()
    second.join(5)
    starter, joiner = first_result["value"], second_result["value"]
    assert error_of(starter)[:2] == error_of(joiner)[:2] == (504, "TIMED_OUT")
    site.memory.release_all()
    wait_until(lambda: any(line["late"] for line in request_log()))
    (late,) = (line for line in request_log() if line["late"])
    assert late["id"] == starter.json()["id"]
    assert (late["outcome"], late["status"], late["question"]) == ("answered", 504, None)
    assert late["question_chars"] == len(QUESTION)
    assert (late["prompt_tokens"], late["answer_tokens"]) == (19, 33)


# The path in each answer


def test_a_found_answer_carries_its_path(comparing):
    body = ask(comparing, QUESTION).json()
    assert body["found"] is True
    assert body["without_rfcs_url"] == f"/api/query/{body['id']}/without-rfcs"


def test_the_path_leads_to_the_answer_without_the_rfcs(comparing):
    body = ask(comparing, QUESTION).json()
    response = comparing.post(body["without_rfcs_url"])
    assert response.status_code == 200
    assert response.json()["query_id"] == body["id"]


def test_a_declined_answer_has_no_path(comparing, site):
    site.model.replies[OTHER] = {"found": False, "answer": "", "citations": []}
    body = ask(comparing, OTHER).json()
    assert body["found"] is False
    assert body["without_rfcs_url"] is None


@pytest.mark.parametrize("options", [{}, {"memory_answers": 0}])
def test_a_found_answer_has_no_path_while_off(make_client, options):
    body = ask(make_client(**options), QUESTION).json()
    assert body["found"] is True
    assert body["without_rfcs_url"] is None


def test_the_path_does_not_reflect_the_limit(make_client):
    client = make_client(memory_answers=1)
    assert compare(client, found_id(client)).status_code == 200
    body = ask(client, OTHER).json()
    assert body["without_rfcs_url"] == f"/api/query/{body['id']}/without-rfcs"
    assert error_of(client.post(body["without_rfcs_url"])) == USED_UP


def test_the_schema_requires_the_path(client, comparing):
    for schema in (client.get("/openapi.json").json(), comparing.get("/openapi.json").json()):
        body = schema["components"]["schemas"]["AnswerBody"]
        assert "without_rfcs_url" in body["required"]
        types = {option.get("type") for option in body["properties"]["without_rfcs_url"]["anyOf"]}
        assert types == {"string", "null"}


# The limit, the slots and the deadline


def test_the_limit_is_reached(make_client, site):
    client = make_client(memory_answers=2)
    ids = [found_id(client, question) for question in (QUESTION, OTHER, THIRD)]
    assert [compare(client, i).status_code for i in ids[:2]] == [200, 200]
    response = compare(client, ids[2])
    assert error_of(response) == USED_UP
    assert "Retry-After" not in response.headers
    assert site.memory.calls == [QUESTION, OTHER]
    # A saved answer is still given, and questions are answered as usual.
    assert compare(client, ids[0]).status_code == 200
    assert ask(client, QUESTION).json()["found"] is True
    assert client.get("/ready").status_code == 200


@pytest.mark.parametrize("failure", [ModelUnavailableError("down"), RuntimeError("a bug")])
def test_failures_count(make_client, site, failure):
    client = make_client(memory_answers=1)
    first, second = found_id(client), found_id(client, OTHER)
    site.memory.replies[QUESTION] = failure
    assert compare(client, first).status_code >= 500
    assert error_of(compare(client, second)) == USED_UP


def test_timeouts_count_and_keep_the_slot(make_client, site):
    client = make_client(memory_answers=1, max_in_flight=1, timeout_seconds=0.3)
    first, second = found_id(client), found_id(client, OTHER)
    site.memory.hold(QUESTION)
    assert error_of(compare(client, first))[:2] == (504, "TIMED_OUT")
    # The limit is reported before busy, which would invite a retry.
    assert error_of(compare(client, second)) == USED_UP
    assert error_of(ask(client, THIRD))[:2] == (503, "BUSY")
    site.memory.release_all()
    wait_until(lambda: ask(client, THIRD).status_code == 200)


def test_busy_does_not_count(make_client, site):
    client = make_client(memory_answers=1, max_in_flight=1)
    query_id = found_id(client)
    site.model.hold(OTHER)
    question, _ = in_thread(lambda: ask(client, OTHER))
    assert site.model.started[OTHER].wait(5)
    response = compare(client, query_id)
    assert error_of(response) == (503, "BUSY", "The server is busy. Try again in a moment.")
    assert response.headers["Retry-After"] == "5"
    assert site.memory.calls == []
    site.model.release(OTHER)
    question.join(5)
    assert compare(client, query_id).status_code == 200


# Failures


@pytest.mark.parametrize(
    ("failure", "code"),
    [
        (ModelUnavailableError(PROVIDER_DETAIL), QueryErrorCode.MODEL_UNAVAILABLE),
        (ModelResponseError(PROVIDER_DETAIL), QueryErrorCode.MODEL_INVALID_RESPONSE),
        (ConfigError(PROVIDER_DETAIL), QueryErrorCode.CONFIG_INVALID),
    ],
)
def test_failures_are_reported_like_a_questions(comparing, site, request_log, failure, code):
    site.memory.replies[QUESTION] = failure
    response = compare(comparing, found_id(comparing))
    status, message = QUERY_ERRORS[code]
    assert error_of(response) == (status, code.name, message)
    assert set(response.json()) == {"id", "error"}
    assert response.json()["id"] == response.headers["X-Request-ID"]
    assert "secret" not in response.text
    line = request_log()[-1]
    assert (line["outcome"], line["error_code"]) == ("failed", code.name)
    assert PROVIDER_DETAIL in line["error_detail"]
    assert isinstance(line["total_ms"], int)


def test_a_shared_failure_gives_the_joiner_no_figures(comparing, site, request_log):
    site.memory.replies[QUESTION] = ModelUnavailableError(PROVIDER_DETAIL)
    query_id = found_id(comparing)
    site.memory.hold(QUESTION)
    first, _ = in_thread(lambda: compare(comparing, query_id))
    assert site.memory.started[QUESTION].wait(5)
    second, second_result = in_thread(lambda: compare(comparing, query_id))
    time.sleep(0.2)
    site.memory.release_all()
    first.join(5)
    second.join(5)
    (line,) = (line for line in request_log() if line["id"] == second_result["value"].json()["id"])
    assert (line["outcome"], line["error_code"]) == ("failed", "MODEL_UNAVAILABLE")
    assert figures(line) == NO_FIGURES


def test_a_missing_key_names_no_variable(make_client, site, tmp_path):
    # The conftest fixture fails the test if the real Anthropic client is built, and clears the key.
    client = make_client(memory_answers=1, memory_model=None)
    query_id = found_id(client)
    write_toml(Path(site.config_dir) / "query.toml", query_config(provider="anthropic"))
    response = compare(client, query_id)
    assert error_of(response) == (500, "CONFIG_INVALID", "The server isn't configured correctly.")
    assert "ANTHROPIC" not in response.text


@pytest.mark.parametrize("failure", [RuntimeError("a bug"), TimeoutError("a bug")])
def test_a_bug_in_the_call_is_a_500(comparing, site, request_log, failure):
    site.memory.replies[QUESTION] = failure
    response = compare(comparing, found_id(comparing))
    assert error_of(response) == (500, "INTERNAL_ERROR", "Something went wrong on the server.")
    assert "a bug" not in response.text
    line = request_log()[-1]
    assert (line["outcome"], line["error_code"], line["late"]) == ("failed", "INTERNAL_ERROR", False)
    assert "Traceback" in line["error_detail"]
    assert type(failure).__name__ in line["error_detail"]
    assert f"{type(failure).__name__}: a bug" not in line["error_detail"]


@pytest.mark.parametrize(
    ("failure", "code"),
    [(RuntimeError("late bug"), "INTERNAL_ERROR"), (ModelUnavailableError("late"), "MODEL_UNAVAILABLE")],
)
def test_a_late_failure_is_logged(make_client, site, request_log, failure, code):
    client = make_client(memory_answers=1, timeout_seconds=0.3)
    query_id = found_id(client)
    site.memory.replies[QUESTION] = failure
    site.memory.hold(QUESTION)
    assert compare(client, query_id).status_code == 504
    site.memory.release_all()
    wait_until(lambda: any(line["late"] for line in request_log()))
    (late,) = (line for line in request_log() if line["late"])
    assert (late["outcome"], late["error_code"]) == ("failed", code)
    assert ("RuntimeError" if code == "INTERNAL_ERROR" else "late") in late["error_detail"]
    assert "late bug" not in late["error_detail"]


# The request log and the schema


@pytest.mark.parametrize("log_questions", [False, True], ids=["off", "on"])
def test_each_comparison_logs_its_outcome(make_client, request_log, log_questions):
    client = make_client(memory_answers=1, log_questions=log_questions)
    asked, asked_other = (QUESTION, OTHER) if log_questions else (None, None)
    query_id, other = found_id(client), found_id(client, OTHER)
    responses = [compare(client, i) for i in (query_id, query_id, other, "0" * 32)]
    lines = request_log()[2:]
    assert [line["id"] for line in lines] == [response.json()["id"] for response in responses]
    answered, saved, limited, unknown = lines
    assert answered["path"] == f"/api/query/{query_id}/without-rfcs"
    assert (answered["outcome"], answered["status"], answered["question"]) == ("answered", 200, asked)
    assert answered["question_chars"] == len(QUESTION)
    assert (answered["prompt_tokens"], answered["answer_tokens"], answered["generation_ms"]) == (19, 33, 21)
    assert answered["retrieval_ms"] is None
    assert (saved["outcome"], saved["status"], saved["question"]) == ("saved", 200, asked)
    assert saved["question_chars"] == len(QUESTION)
    assert figures(saved) == NO_FIGURES
    assert (limited["outcome"], limited["error_code"]) == ("limited", "MEMORY_LIMIT_REACHED")
    assert (limited["status"], limited["question"]) == (503, asked_other)
    assert limited["question_chars"] == len(OTHER)
    assert (unknown["outcome"], unknown["error_code"]) == ("failed", "ANSWER_NOT_AVAILABLE")
    assert (unknown["status"], unknown["question"]) == (404, None)


def test_a_questions_line_is_the_same_while_on(make_client, request_log):
    ask(make_client(), QUESTION)
    ask(make_client(memory_answers=1), QUESTION)
    off, on = request_log()
    assert list(off) == list(on)
    varies = {"id", "total_ms", "retrieval_ms"}
    assert {k: v for k, v in off.items() if k not in varies} == {
        k: v for k, v in on.items() if k not in varies
    }


def test_the_schema_is_untouched_while_off(client):
    schema = client.get("/openapi.json").text
    for trace in ("without-rfcs", "Memory", "cut_off", "ANSWER_NOT_AVAILABLE", "MEMORY_LIMIT_REACHED"):
        assert trace not in schema


def test_the_schema_adds_only_the_route_while_on(client, comparing):
    off, on = client.get("/openapi.json").json(), comparing.get("/openapi.json").json()
    assert set(on["paths"]) - set(off["paths"]) == {"/api/query/{query_id}/without-rfcs"}
    for path, described in off["paths"].items():
        assert on["paths"][path] == described
    components = on["components"]["schemas"]
    for name, described in off["components"]["schemas"].items():
        assert components[name] == described
    assert set(components) - set(off["components"]["schemas"]) == {
        "MemoryAnswerBody",
        "MemoryErrorBody",
        "MemoryErrorDetail",
    }
    operation = on["paths"]["/api/query/{query_id}/without-rfcs"]["post"]
    assert "requestBody" not in operation
    answer_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert answer_ref.endswith("/MemoryAnswerBody")
    for status in ("400", "404", "500", "502", "503", "504"):
        ref = operation["responses"][status]["content"]["application/json"]["schema"]["$ref"]
        assert ref.endswith("/MemoryErrorBody")
    body = components["MemoryAnswerBody"]
    assert set(body["required"]) == {"id", "query_id", "answer", "cut_off", "timings"}
    assert body["properties"]["cut_off"]["type"] == "boolean"
    old_codes = set(components["ErrorDetail"]["properties"]["code"]["enum"])
    new_codes = set(components["MemoryErrorDetail"]["properties"]["code"]["enum"])
    assert new_codes - old_codes == {"ANSWER_NOT_AVAILABLE", "MEMORY_LIMIT_REACHED"}
    assert old_codes < new_codes


# rfc-serve --memory-answers


def test_serve_turns_comparisons_on(served, site):
    def on_run(app: Any) -> None:
        with TestClient(app) as client:
            first, second = found_id(client), found_id(client, OTHER)
            config = query_config()
            config["llm"]["max_answer_tokens"] = 77
            write_toml(Path(site.config_dir) / "query.toml", config)
            served["first"] = compare(client, first).status_code
            served["second"] = error_of(compare(client, second))

    served["on_run"] = on_run
    assert serve(site, "--memory-answers", "1") == 0
    assert served["create_app"]["memory_answers"] == 1
    assert (served["first"], served["second"]) == (200, USED_UP)
    # The configuration is read at the click, and doesn't change the limit.
    assert site.memory.max_tokens == [77]


@pytest.mark.parametrize("flags", [(), ("--memory-answers", "0")])
def test_serve_leaves_comparisons_off(served, site, flags):
    def on_run(app: Any) -> None:
        with TestClient(app) as client:
            served["response"] = error_of(compare(client, found_id(client)))

    served["on_run"] = on_run
    assert serve(site, *flags) == 0
    assert served["response"] == NO_ROUTE


# --- The web page (add-web-page, tasks 1.1 and 1.2) ---

PAGE_INDEX = "<!doctype html><title>rfc-qa</title><div id=root></div>"
PAGE_SCRIPT = "console.log('page');"
PAGE_LICENSES = "# Licenses\n\n## react - 19.3.1 (MIT)\n"


@pytest.fixture
def page_dir(tmp_path):
    """A built page: index.html, a hashed asset and the licence file, as Vite writes them."""
    page = tmp_path / "page"
    (page / "assets").mkdir(parents=True)
    (page / "index.html").write_text(PAGE_INDEX)
    (page / "assets" / "index-abc123.js").write_text(PAGE_SCRIPT)
    (page / "licenses.txt").write_text(PAGE_LICENSES)
    return page


@pytest.fixture
def page_client(make_client, page_dir):
    return make_client(web_dir=page_dir)


def test_the_page_is_served_at_the_root(page_client):
    response = page_client.get("/")
    assert (response.status_code, response.text) == (200, PAGE_INDEX)
    assert response.headers["content-type"].startswith("text/html")


def test_the_pages_assets_are_served(page_client):
    response = page_client.get("/assets/index-abc123.js")
    assert (response.status_code, response.text) == (200, PAGE_SCRIPT)
    assert "javascript" in response.headers["content-type"]


def test_the_pages_licence_file_is_served_as_plain_text(page_client):
    response = page_client.get("/licenses.txt")
    assert (response.status_code, response.text) == (200, PAGE_LICENSES)
    assert response.headers["content-type"].startswith("text/plain")


def test_a_missing_page_file_gets_fastapis_404(page_client, request_log):
    response = page_client.get("/assets/missing.js")
    assert (response.status_code, response.json()) == (404, {"detail": "Not Found"})
    assert "X-Request-ID" not in response.headers
    assert request_log() == []


def test_without_a_page_directory_the_root_is_fastapis_404(client):
    response = client.get("/")
    assert (response.status_code, response.json()) == (404, {"detail": "Not Found"})


def test_the_page_doesnt_change_answers(page_client, site):
    site.model.replies[QUESTION] = FOUND
    response = ask(page_client, QUESTION)
    assert (response.status_code, response.json()["found"]) == (200, True)


@pytest.fixture
def shadowing_client(make_client, page_dir):
    """A page directory holding files named like the server's own routes."""
    for name in ("health", "ready", "openapi.json", "docs", "api/query", "api/nowhere"):
        (page_dir / name).parent.mkdir(parents=True, exist_ok=True)
        (page_dir / name).write_text("from the page directory")
    return make_client(web_dir=page_dir)


def test_the_page_doesnt_replace_the_health_check(shadowing_client):
    response = shadowing_client.get("/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_the_page_doesnt_replace_a_routes_wrong_method(shadowing_client):
    response = shadowing_client.get("/api/query")
    assert error_of(response) == (405, "METHOD_NOT_ALLOWED", "This route doesn't accept that method.")
    assert response.headers["Allow"] == "POST"


def test_the_page_doesnt_replace_the_apis_404(shadowing_client):
    response = shadowing_client.get("/api/nowhere")
    assert error_of(response) == (404, "NOT_FOUND", "The API has no such route.")


def test_the_page_doesnt_replace_the_schema_or_its_page(shadowing_client):
    schema = shadowing_client.get("/openapi.json")
    docs = shadowing_client.get("/docs")
    assert schema.json()["info"]["title"] == "rfc-qa"
    assert "swagger-ui" in docs.text


def test_the_page_doesnt_replace_readiness(shadowing_client):
    response = shadowing_client.get("/ready")
    assert "checks" in response.json()


@pytest.mark.parametrize("with_page", [False, True], ids=["no page", "built page"])
def test_the_apis_pages_off_from_the_scenarios(make_client, page_dir, with_page):
    client = make_client(web_dir=page_dir if with_page else None, api_docs=False)
    for path in ("/docs", "/docs/oauth2-redirect", "/redoc"):
        assert client.get(path).status_code == 404, path
    assert client.get("/openapi.json").json()["info"]["title"] == "rfc-qa"


def test_the_apis_pages_on_from_the_scenario(client):
    assert [client.get(path).status_code for path in ("/docs", "/redoc")] == [200, 200]


def test_the_schema_is_the_same_with_the_pages_off(make_client):
    off, on = make_client(api_docs=False), make_client(api_docs=True)
    assert off.get("/openapi.json").json() == on.get("/openapi.json").json()


def test_the_page_is_still_served_with_the_pages_off(make_client, page_dir):
    client = make_client(web_dir=page_dir, api_docs=False)
    assert client.get("/").text == PAGE_INDEX
    assert client.get("/assets/index-abc123.js").text == PAGE_SCRIPT


@pytest.mark.parametrize(
    "path",
    ["/..%2fsecret.txt", "/assets/../../secret.txt", "/assets/..%2f..%2fsecret.txt", "/%2e%2e/secret.txt"],
)
def test_a_path_that_climbs_out_of_the_page_directory_is_404(page_client, page_dir, path):
    (page_dir.parent / "secret.txt").write_text("outside the page")
    response = page_client.get(path)
    assert response.status_code == 404
    assert "outside the page" not in response.text


def test_a_link_out_of_the_page_directory_is_404(page_client, page_dir):
    secret = page_dir.parent / "secret.txt"
    secret.write_text("outside the page")
    (page_dir / "linked.txt").symlink_to(secret)
    response = page_client.get("/linked.txt")
    assert response.status_code == 404
    assert "outside the page" not in response.text


@pytest.mark.parametrize("path", ["/", "/index.html", "/assets/index-abc123.js"])
def test_page_responses_carry_the_security_headers(page_client, path):
    from rfc_qa.api.page import CONTENT_SECURITY_POLICY

    headers = page_client.get(path).headers
    policy = headers["Content-Security-Policy"]
    assert policy == CONTENT_SECURITY_POLICY
    assert {"default-src 'self'", "object-src 'none'", "frame-ancestors 'none'"} <= set(policy.split("; "))
    assert headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("path", ["/", "/index.html"])
def test_the_index_is_checked_before_reuse(page_client, path):
    assert page_client.get(path).headers["Cache-Control"] == "no-cache"


def test_a_hashed_asset_isnt_marked_no_cache(page_client):
    assert "Cache-Control" not in page_client.get("/assets/index-abc123.js").headers


def test_api_responses_dont_carry_the_pages_headers(make_client, page_dir, site):
    site.model.replies[QUESTION] = FOUND
    with_page = ask(make_client(web_dir=page_dir), QUESTION).headers
    without = ask(make_client(), QUESTION).headers
    assert set(with_page) == set(without)


def test_a_page_directory_that_doesnt_exist_is_refused(site, tmp_path):
    with pytest.raises(ValueError, match="doesn't exist"):
        create_app(config_dir=site.config_dir, data_dir=site.data_dir, web_dir=tmp_path / "dist")


def test_a_page_directory_without_an_index_is_refused(site, tmp_path):
    with pytest.raises(ValueError, match=r"has no index\.html"):
        create_app(config_dir=site.config_dir, data_dir=site.data_dir, web_dir=tmp_path)


def test_an_index_linked_outside_the_page_directory_is_refused(site, page_dir):
    outside = page_dir.parent / "outside.html"
    outside.write_text(PAGE_INDEX)
    (page_dir / "index.html").unlink()
    (page_dir / "index.html").symlink_to(outside)
    with pytest.raises(ValueError, match=r"index\.html that leads outside the directory"):
        create_app(config_dir=site.config_dir, data_dir=site.data_dir, web_dir=page_dir)


def test_an_index_linked_inside_the_page_directory_is_served(make_client, page_dir):
    (page_dir / "build-1.html").write_text(PAGE_INDEX)
    (page_dir / "index.html").unlink()
    (page_dir / "index.html").symlink_to(page_dir / "build-1.html")
    response = make_client(web_dir=page_dir).get("/")
    assert (response.status_code, response.text) == (200, PAGE_INDEX)


def test_a_linked_page_directory_is_served(make_client, page_dir, tmp_path):
    linked = tmp_path / "linked-page"
    linked.symlink_to(page_dir, target_is_directory=True)
    response = make_client(web_dir=linked).get("/")
    assert (response.status_code, response.text) == (200, PAGE_INDEX)


def test_serve_refuses_an_index_linked_outside(served, site, capsys, page_dir):
    outside = page_dir.parent / "outside.html"
    outside.write_text(PAGE_INDEX)
    (page_dir / "index.html").unlink()
    (page_dir / "index.html").symlink_to(outside)
    with pytest.raises(SystemExit) as exit_info:
        serve(site, "--web-dir", str(page_dir))
    assert exit_info.value.code == 2
    assert "leads outside the directory" in capsys.readouterr().err
    assert "run" not in served


def test_serve_passes_the_page_directory(served, site, page_dir):
    assert serve(site, "--web-dir", str(page_dir)) == 0
    assert served["create_app"]["web_dir"] == page_dir


@pytest.mark.parametrize("make_dir", [False, True])
def test_serve_refuses_a_page_directory_without_a_page(served, site, capsys, tmp_path, make_dir):
    dist = tmp_path / "dist"
    if make_dir:
        dist.mkdir()
    with pytest.raises(SystemExit) as exit_info:
        serve(site, "--web-dir", str(dist))
    err = capsys.readouterr().err
    assert exit_info.value.code == 2
    assert "usage:" in err
    assert "--web-dir" in err
    assert "run" not in served


def test_serve_help_lists_the_page_directory(capsys):
    from rfc_qa.api import main

    with pytest.raises(SystemExit):
        main(["--help"])
    assert "--web-dir DIR" in capsys.readouterr().out


# The corpus


def test_the_corpus_lists_the_indexs_rfcs(client):
    response = client.get("/api/corpus")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"id", "rfcs"}
    assert body["id"] == response.headers["X-Request-ID"]
    assert body["rfcs"] == [
        {
            "number": 9110,
            "title": "HTTP Semantics",
            "family": "http",
            "url": "https://www.rfc-editor.org/rfc/rfc9110.html",
            "obsoleted_by": [],
        },
        {
            "number": 9293,
            "title": "TCP",
            "family": "tcp",
            "url": "https://www.rfc-editor.org/rfc/rfc9293.html",
            "obsoleted_by": [],
        },
    ]


def test_the_corpus_names_what_obsoletes_an_rfc(client, site):
    old = Chunk("rfc7230-s1-p0", 7230, "HTTP/1.1 Message Syntax", "http", "1", "Introduction", "Old text.")
    build_vector_index([*CHUNKS, old], Path(site.data_dir) / "index.db", obsolete={7230: (9293, 9110)})
    rfcs = {rfc["number"]: rfc for rfc in client.get("/api/corpus").json()["rfcs"]}
    assert list(rfcs) == [7230, 9110, 9293]
    assert rfcs[7230]["obsoleted_by"] == [9110, 9293]
    assert rfcs[9110]["obsoleted_by"] == []


def test_the_corpus_follows_a_rebuilt_index(client, site):
    assert [rfc["number"] for rfc in client.get("/api/corpus").json()["rfcs"]] == [9110, 9293]
    build_vector_index(CHUNKS[:1], Path(site.data_dir) / "index.db")
    assert [rfc["number"] for rfc in client.get("/api/corpus").json()["rfcs"]] == [9110]


def test_the_corpus_of_a_missing_index(client, site, request_log):
    (Path(site.data_dir) / "index.db").unlink()
    response = client.get("/api/corpus")
    assert error_of(response) == (
        503,
        "INDEX_UNAVAILABLE",
        "The RFC index isn't available right now. Try again later.",
    )
    assert response.json()["id"] == response.headers["X-Request-ID"]
    assert "index.db" not in response.text
    (line,) = request_log()
    assert (line["path"], line["status"], line["outcome"]) == ("/api/corpus", 503, "failed")
    assert line["error_code"] == "INDEX_UNAVAILABLE"
    assert "index.db" in line["error_detail"]
    assert line["question"] is None


def test_the_corpus_takes_only_get(client):
    response = client.post("/api/corpus")
    assert error_of(response)[:2] == (405, "METHOD_NOT_ALLOWED")
    assert response.headers["Allow"] == "GET"


def test_a_listed_corpus_is_logged(client, request_log):
    response = client.get("/api/corpus")
    (line,) = request_log()
    assert line["id"] == response.json()["id"]
    assert (line["method"], line["path"], line["status"], line["outcome"]) == (
        "GET",
        "/api/corpus",
        200,
        "listed",
    )
    assert (line["question"], line["error_code"], line["error_detail"]) == (None, None, None)


def test_the_corpus_is_listed_while_every_slot_is_taken(make_client, site):
    client = make_client(max_in_flight=1)
    site.model.hold(QUESTION)
    question, _ = in_thread(lambda: ask(client, QUESTION))
    assert site.model.started[QUESTION].wait(5)
    assert error_of(ask(client, OTHER))[:2] == (503, "BUSY")
    assert client.get("/api/corpus").status_code == 200
    site.model.release_all()
    question.join(5)


def test_the_schema_describes_the_corpus(client, comparing):
    for schema in (client.get("/openapi.json").json(), comparing.get("/openapi.json").json()):
        operation = schema["paths"]["/api/corpus"]["get"]
        assert "requestBody" not in operation
        ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        assert ref.endswith("/CorpusBody")
        for status in ("500", "503", "504"):
            error_ref = operation["responses"][status]["content"]["application/json"]["schema"]["$ref"]
            assert error_ref.endswith("/ErrorBody")
        components = schema["components"]["schemas"]
        assert set(components["CorpusBody"]["required"]) == {"id", "rfcs"}
        assert set(components["CorpusRfcBody"]["required"]) == {
            "number",
            "title",
            "family",
            "url",
            "obsoleted_by",
        }


# --- The visitor guards ---

SERVED = "203.0.113.7"
ELSEWHERE = "198.51.100.9"
REGIONS = read_region_list(
    "# DB-IP Lite country 2026-12 (CC BY 4.0, https://db-ip.com): CA, US\n"
    "203.0.113.0-203.0.113.255\n"
    "2001:db8::-2001:db8:ffff:ffff:ffff:ffff:ffff:ffff\n"
)
NOT_SERVED = (
    403,
    "REGION_NOT_SERVED",
    "Questions are answered only for visitors in the United States and Canada.",
)
LIMITED = (429, "RATE_LIMITED", "You've asked too many questions. Try again later.")


def ask_from(client: TestClient, forwarded_for: str, question: str = QUESTION) -> Any:
    return client.post("/api/query", json={"question": question}, headers={"X-Forwarded-For": forwarded_for})


@pytest.fixture
def no_query(monkeypatch) -> list[str]:
    """Record each question that reaches query(), which embeds it and calls the answer model."""
    from rfc_qa import query as query_module
    from rfc_qa.api import app as api_app

    reached: list[str] = []
    real = query_module.query

    def recording(question: str, **options: Any) -> Any:
        reached.append(question)
        return real(question, **options)

    monkeypatch.setattr(api_app, "query", recording)
    return reached


def test_a_served_visitor_is_answered(make_client, no_query):
    client = make_client(behind_proxy=True, region_list=REGIONS)
    response = ask_from(client, f"{ELSEWHERE},{SERVED}")
    assert response.status_code == 200
    assert no_query == [QUESTION]


def test_an_ipv6_visitor_is_checked(make_client):
    client = make_client(behind_proxy=True, region_list=REGIONS)
    assert ask_from(client, "2001:db8::1").status_code == 200
    assert error_of(ask_from(client, "2001:db9::1")) == NOT_SERVED


def test_a_visitor_elsewhere_is_refused_before_any_model(make_client, no_query, site, request_log):
    client = make_client(behind_proxy=True, region_list=REGIONS)
    response = ask_from(client, ELSEWHERE)
    assert error_of(response) == NOT_SERVED
    assert response.headers["X-Request-ID"] == response.json()["id"]
    assert no_query == []
    assert site.model.calls == []
    (line,) = request_log()
    assert (line["status"], line["outcome"], line["error_code"]) == (403, "refused", "REGION_NOT_SERVED")
    assert line["question_chars"] == len(QUESTION)
    assert ELSEWHERE not in json.dumps(line)


def test_a_forged_entry_doesnt_get_a_visitor_in(make_client, no_query):
    client = make_client(behind_proxy=True, region_list=REGIONS)
    assert error_of(ask_from(client, f"{SERVED},{ELSEWHERE}")) == NOT_SERVED
    assert no_query == []


@pytest.mark.parametrize(
    "headers",
    [{}, {"X-Forwarded-For": ""}, {"X-Forwarded-For": f"{SERVED}:443"}],
    ids=["no header", "empty", "port"],
)
def test_a_visitor_with_no_address_is_refused(make_client, headers):
    client = make_client(behind_proxy=True, region_list=REGIONS)
    response = client.post("/api/query", json={"question": QUESTION}, headers=headers)
    assert error_of(response) == NOT_SERVED


def test_two_forwarded_headers_are_refused(make_client):
    client = make_client(behind_proxy=True, region_list=REGIONS)
    headers = [("X-Forwarded-For", SERVED), ("X-Forwarded-For", SERVED)]
    response = client.post("/api/query", json={"question": QUESTION}, headers=headers)
    assert error_of(response) == NOT_SERVED


def test_without_the_proxy_flag_the_header_is_ignored(make_client):
    # The test client's connection has no address, whatever the header says.
    client = make_client(region_list=REGIONS)
    assert error_of(ask_from(client, SERVED)) == NOT_SERVED


def test_an_invalid_question_is_answered_as_invalid_first(make_client):
    client = make_client(behind_proxy=True, region_list=REGIONS)
    assert error_of(ask_from(client, ELSEWHERE, "   "))[:2] == (400, "INVALID_QUERY")


def test_the_open_routes_serve_a_visitor_elsewhere(make_client):
    client = make_client(behind_proxy=True, region_list=REGIONS, visitor_limits=True)
    headers = {"X-Forwarded-For": ELSEWHERE}
    assert client.get("/api/corpus", headers=headers).status_code == 200
    assert client.get("/health", headers=headers).status_code == 200
    assert client.get("/ready", headers=headers).status_code == 200
    assert client.get("/openapi.json", headers=headers).status_code == 200


def test_the_check_is_off_by_default(client):
    assert client.post("/api/query", json={"question": QUESTION}).status_code == 200


def test_an_answer_without_the_rfcs_is_refused_elsewhere(make_client, site, request_log):
    client = make_client(behind_proxy=True, region_list=REGIONS, memory_answers=5)
    query_id = ask_from(client, SERVED).json()["id"]
    response = compare(client, query_id, headers={"X-Forwarded-For": ELSEWHERE})
    assert error_of(response) == NOT_SERVED
    assert site.memory.calls == []
    assert request_log()[-1]["outcome"] == "refused"
    assert compare(client, query_id, headers={"X-Forwarded-For": SERVED}).status_code == 200


def test_the_sixth_question_in_a_minute_is_limited(make_client, no_query, request_log):
    client = make_client(behind_proxy=True, visitor_limits=True)
    for _ in range(5):
        assert ask_from(client, SERVED).status_code == 200
    response = ask_from(client, SERVED)
    assert error_of(response) == LIMITED
    assert 1 <= int(response.headers["Retry-After"]) <= 60
    assert len(no_query) == 5
    line = request_log()[-1]
    assert (line["status"], line["outcome"], line["error_code"]) == (429, "limited", "RATE_LIMITED")
    assert SERVED not in json.dumps(line)


def test_failed_questions_count(make_client, site):
    site.model.replies[QUESTION] = ModelUnavailableError("down")
    client = make_client(behind_proxy=True, visitor_limits=True)
    for _ in range(5):
        assert ask_from(client, SERVED).status_code == 503
    assert error_of(ask_from(client, SERVED)) == LIMITED


def test_turned_away_questions_dont_count(make_client):
    client = make_client(behind_proxy=True, region_list=REGIONS, visitor_limits=True)
    for _ in range(6):
        assert error_of(ask_from(client, SERVED, ""))[0] == 400
        assert error_of(ask_from(client, ELSEWHERE)) == NOT_SERVED
    for _ in range(5):
        assert ask_from(client, SERVED).status_code == 200
    assert error_of(ask_from(client, SERVED)) == LIMITED


def test_a_busy_question_doesnt_count(make_client, site):
    client = make_client(behind_proxy=True, visitor_limits=True, max_in_flight=1)
    site.model.hold(OTHER)
    thread, result = in_thread(lambda: ask_from(client, SERVED, OTHER))
    assert site.model.started[OTHER].wait(5)
    for _ in range(3):
        assert error_of(ask_from(client, SERVED))[1] == "BUSY"
    site.model.release(OTHER)
    thread.join(5)
    assert result["value"].status_code == 200
    # One counted so far: four more before the limit.
    for _ in range(4):
        assert ask_from(client, SERVED).status_code == 200
    assert error_of(ask_from(client, SERVED)) == LIMITED


def test_other_visitors_keep_their_own_limits(make_client):
    client = make_client(behind_proxy=True, visitor_limits=True)
    for _ in range(5):
        ask_from(client, SERVED)
    assert error_of(ask_from(client, SERVED)) == LIMITED
    assert ask_from(client, "203.0.113.8").status_code == 200


def test_forged_entries_dont_change_whose_limit(make_client):
    client = make_client(behind_proxy=True, region_list=REGIONS, visitor_limits=True)
    for forged in range(5):
        assert ask_from(client, f"192.0.2.{forged},{SERVED}").status_code == 200
    assert error_of(ask_from(client, f"192.0.2.99,{SERVED}")) == LIMITED


def test_answers_without_the_rfcs_arent_limited(make_client):
    client = make_client(behind_proxy=True, visitor_limits=True, memory_answers=5)
    query_id = ask_from(client, SERVED).json()["id"]
    for _ in range(4):
        ask_from(client, SERVED)
    assert error_of(ask_from(client, SERVED)) == LIMITED
    assert compare(client, query_id, headers={"X-Forwarded-For": SERVED}).status_code == 200


def test_limits_are_off_by_default(make_client):
    client = make_client(behind_proxy=True)
    for _ in range(8):
        assert ask_from(client, SERVED).status_code == 200


def test_readiness_says_the_guards_are_on(make_client):
    client = make_client(behind_proxy=True, region_list=REGIONS, visitor_limits=True)
    response = client.get("/ready", headers={"X-Forwarded-For": ELSEWHERE})
    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert body["guards"] == {"behind_proxy": True, "region_check": True, "visitor_limits": True}


def test_readiness_says_the_guards_are_off(client):
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["guards"] == {
        "behind_proxy": False,
        "region_check": False,
        "visitor_limits": False,
    }


def test_readiness_names_each_guard_alone(make_client):
    body = make_client(visitor_limits=True).get("/ready").json()
    assert body["guards"] == {"behind_proxy": False, "region_check": False, "visitor_limits": True}


def test_guards_dont_make_a_server_ready(make_client, tmp_path):
    client = make_client(data_dir=str(tmp_path), behind_proxy=True, region_list=REGIONS, visitor_limits=True)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["guards"]["region_check"] is True


@pytest.fixture
def region_file(tmp_path) -> Path:
    path: Path = tmp_path / "served-ranges.txt.gz"
    text = "# DB-IP Lite country 2026-12 (CC BY 4.0, https://db-ip.com): CA, US\n203.0.113.0-203.0.113.255\n"
    path.write_bytes(gzip.compress(text.encode()))
    return path


def test_serve_turns_every_guard_on(served, site, region_file, capsys):
    assert serve(site, "--behind-proxy", "--region-list", str(region_file), "--visitor-limits") == 0
    options = served["create_app"]
    assert (options["behind_proxy"], options["visitor_limits"]) == (True, True)
    assert ipaddress.ip_address(SERVED) in options["region_list"]
    line = capsys.readouterr().err.splitlines()[1]
    assert line == (
        "Visitor guards: a visitor's address is the proxy's last entry in X-Forwarded-For; questions are "
        "answered only for the places in a list of 1 ranges, from DB-IP Lite country 2026-12 (CC BY 4.0, "
        "https://db-ip.com): CA, US; each visitor may ask 5 questions a minute and 30 a day."
    )


def test_serve_states_that_every_guard_is_off(served, site, capsys):
    assert serve(site) == 0
    line = capsys.readouterr().err.splitlines()[1]
    assert line == (
        "Visitor guards: all off. A visitor's address is the connection's, questions are answered "
        "wherever the visitor is, and no visitor is limited."
    )


def test_serve_states_some_guards_on(served, site, capsys):
    assert serve(site, "--visitor-limits") == 0
    line = capsys.readouterr().err.splitlines()[1]
    assert "the connection's" in line
    assert "wherever the visitor is" in line
    assert "5 questions a minute and 30 a day" in line


def test_serve_applies_the_guards(served, site, region_file):
    seen: dict[str, Any] = {}

    def on_run(app: Any) -> None:
        with TestClient(app) as client:
            seen["served"] = ask_from(client, SERVED).status_code
            seen["elsewhere"] = error_of(ask_from(client, ELSEWHERE))

    served["on_run"] = on_run
    assert serve(site, "--behind-proxy", "--region-list", str(region_file)) == 0
    assert seen == {"served": 200, "elsewhere": NOT_SERVED}


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        (None, "can't read"),
        (b"", "first line"),
        (b"# DB-IP Lite country 2026-12\n", "no range"),
        (b"# DB-IP Lite country 2026-12\n203.0.113.9-203.0.113.1\n", "line 2"),
        (b"\x1f\x8bnot gzip", "can't read"),
        (gzip.compress(b"# DB-IP Lite country 2026-12\n203.0.113.0-203.0.113.255\n")[:30], "can't read"),
        (
            (lambda packed: packed[:12] + bytes(b ^ 0xFF for b in packed[12:40]) + packed[40:])(
                gzip.compress(b"# DB-IP Lite country 2026-12\n203.0.113.0-203.0.113.255\n" * 50)
            ),
            "can't read",
        ),
    ],
    ids=["missing", "empty", "no range", "bad line", "bad gzip", "cut short", "corrupt gzip"],
)
def test_serve_rejects_a_bad_region_list(served, site, capsys, tmp_path, contents, message):
    path = tmp_path / "served-ranges.txt.gz"
    if contents is not None:
        path.write_bytes(contents)
    with pytest.raises(SystemExit) as exit_info:
        serve(site, "--region-list", str(path))
    assert exit_info.value.code == 2
    err = capsys.readouterr().err
    assert "argument --region-list" in err
    assert message in err
    assert "run" not in served
    assert "create_app" not in served
