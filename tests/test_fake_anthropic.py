"""The fake Anthropic's markers and routes, with short durations, so that the probe measures what it
says it does."""

import http.client
import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from tests import fake_anthropic
from tests.conftest import REPO_ROOT

KEY = {"Authorization": "Bearer sk-ant-fake-key-for-tests", "Content-Type": "application/json"}


@pytest.fixture
def fake(monkeypatch) -> Iterator[int]:
    """The fake on a free port in this process, with fresh counts and short durations."""
    monkeypatch.setattr(fake_anthropic, "_count", 0)
    monkeypatch.setattr(fake_anthropic, "_in_flight", 0)
    monkeypatch.setattr(fake_anthropic, "_tries", [])
    monkeypatch.setattr(fake_anthropic, "SLOW_SECONDS", 0.2)
    monkeypatch.setattr(fake_anthropic, "HANG_SECONDS", 1.0)
    monkeypatch.setattr(fake_anthropic, "TRICKLE_SECONDS", 0.6)
    monkeypatch.setattr(fake_anthropic, "TRICKLE_INTERVAL", 0.2)
    monkeypatch.setattr(fake_anthropic, "WAIT_SECONDS", 60.0)
    server = ThreadingHTTPServer(("127.0.0.1", 0), fake_anthropic.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def ask(
    port: int, text: str, timeout: float = 5, headers: dict[str, str] | None = None
) -> http.client.HTTPResponse:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    body = json.dumps({"model": "claude-test", "messages": [{"role": "user", "content": text}]})
    connection.request("POST", "/v1/messages", body, {**KEY, **(headers or {})})
    return connection.getresponse()


def get(port: int, path: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    connection.request("GET", path, headers=headers or {})
    response = connection.getresponse()
    assert response.status == 200
    body: dict[str, Any] = json.loads(response.read())
    return body


def answer_text(response: http.client.HTTPResponse) -> dict[str, Any]:
    answer: dict[str, Any] = json.loads(json.loads(response.read())["content"][0]["text"])
    return answer


def test_an_unmarked_question_is_answered_at_once(fake):
    started = time.monotonic()
    response = ask(fake, "What does a SYN do?")
    assert response.status == 200
    assert answer_text(response) == fake_anthropic.ANSWER
    assert time.monotonic() - started < 0.5
    assert get(fake, "/count") == {"count": 1, "in_flight": 0}


def test_a_request_without_a_key_is_refused(fake):
    connection = http.client.HTTPConnection("127.0.0.1", fake, timeout=5)
    connection.request("POST", "/v1/messages", "{}", {"Content-Type": "application/json"})
    assert connection.getresponse().status == 401
    assert get(fake, "/tries") == {"tries": []}


def test_slow_answers_after_its_delay(fake):
    started = time.monotonic()
    assert ask(fake, "SLOW question").status == 200
    assert time.monotonic() - started >= 0.2


def test_hang_never_replies_and_then_closes(fake):
    with pytest.raises(TimeoutError):
        ask(fake, "HANG question", timeout=0.3)
    assert get(fake, "/count")["in_flight"] == 1
    with pytest.raises(http.client.RemoteDisconnected):
        ask(fake, "HANG question", timeout=3)
    deadline = time.monotonic() + 3
    while get(fake, "/count")["in_flight"]:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert get(fake, "/count") == {"count": 0, "in_flight": 0}


def test_trickle_keeps_a_read_timeout_from_tripping_and_then_answers(fake):
    started = time.monotonic()
    # Each byte comes within 0.2 s, so a 0.5 s read timeout never trips over the 0.6 s.
    response = ask(fake, "TRICKLE question", timeout=0.5)
    assert response.status == 200
    # Chunked, with no length, so a front end like Cloud Run's passes each byte on as it comes.
    assert response.getheader("Transfer-Encoding") == "chunked"
    assert response.getheader("Content-Length") is None
    assert answer_text(response) == fake_anthropic.ANSWER
    assert time.monotonic() - started >= 0.6
    assert get(fake, "/count") == {"count": 1, "in_flight": 0}


def test_wait_asks_for_a_long_wait(fake):
    response = ask(fake, "WAIT question")
    assert response.status == 429
    assert response.getheader("Retry-After") == "60"
    assert json.loads(response.read())["error"]["type"] == "rate_limit_error"
    assert get(fake, "/count")["count"] == 0


def test_hang_comes_before_the_other_markers(fake):
    with pytest.raises(TimeoutError):
        ask(fake, "WAIT TRICKLE SLOW HANG", timeout=0.3)
    assert get(fake, "/tries")["tries"][0]["marker"] == "HANG"


def test_tries_records_each_arrival_its_marker_and_retry_count(fake):
    before = time.time()
    ask(fake, "first").read()
    ask(fake, "WAIT second", headers={"x-stainless-retry-count": "1"}).read()
    tries = get(fake, "/tries")["tries"]
    assert [(t["marker"], t["retry"]) for t in tries] == [(None, None), ("WAIT", "1")]
    assert before <= tries[0]["at"] <= tries[1]["at"] <= time.time()


def test_tries_keeps_only_the_newest(fake, monkeypatch):
    monkeypatch.setattr(fake_anthropic, "MAX_TRIES_KEPT", 2)
    for marker in ("SLOW", "WAIT", "WAIT"):
        ask(fake, marker).read()
    assert [t["marker"] for t in get(fake, "/tries")["tries"]] == ["WAIT", "WAIT"]


def test_headers_returns_what_the_request_sent(fake):
    headers = get(fake, "/headers", {"X-Forwarded-For": "203.0.113.7", "Forwarded": "for=203.0.113.7"})
    assert ["X-Forwarded-For", "203.0.113.7"] in headers["headers"]
    assert ["Forwarded", "for=203.0.113.7"] in headers["headers"]


def test_run_as_a_script_it_reads_its_port_and_durations_from_the_environment():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {**os.environ, "PORT": str(port), "FAKE_WAIT_SECONDS": "7"}
    script = Path(REPO_ROOT) / "tests" / "fake_anthropic.py"
    process = subprocess.Popen([sys.executable, str(script)], env=env)
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                get(port, "/ready")
                break
            except OSError:
                assert time.monotonic() < deadline, "the fake never listened on $PORT"
                time.sleep(0.05)
        response = ask(port, "WAIT")
        assert response.getheader("Retry-After") == "7"
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.mark.parametrize("marker", fake_anthropic.MARKERS)
def test_no_fixture_rfc_text_holds_a_marker(marker):
    """The fake looks for markers in the whole prompt, passages included."""
    fixtures = Path(REPO_ROOT) / "tests" / "ingestion" / "fixtures"
    for path in fixtures.glob("*.txt"):
        assert marker not in path.read_text(), f"{path.name} holds {marker}"


def python_bases(dockerfile: Path) -> set[str]:
    return {
        line.split()[1] for line in dockerfile.read_text().splitlines() if line.startswith("FROM python:")
    }


def test_the_probe_runs_on_the_images_python_by_the_same_digest():
    image = python_bases(Path(REPO_ROOT) / "Dockerfile")
    probe = python_bases(Path(REPO_ROOT) / "docker" / "probe" / "Dockerfile")
    assert len(image) == 1
    assert probe == image
    assert "@sha256:" in next(iter(probe))
