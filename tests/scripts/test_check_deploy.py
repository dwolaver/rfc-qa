"""The deploy's checks, against a local stand-in for the service."""

import gzip
import json
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from scripts import check_deploy

ANSWER_TEXT = "ANSWER-TEXT-THAT-MUST-NOT-BE-PRINTED"
SERVED = check_deploy.served_address()
ALL_ON = {name: True for name in check_deploy.GUARDS}
ALL_OFF = {name: False for name in check_deploy.GUARDS}


@dataclass
class Seen:
    method: str
    path: str
    forwarded: list[str]
    authorization: str | None


Response = tuple[int, dict[str, str], object]


def ready(guards: dict[str, bool], status: int = 200) -> Response:
    return status, {}, {"ready": status == 200, "checks": {}, "guards": guards}


def answer() -> Response:
    citation = {"chunk_id": "rfc6585-s4-p0", "rfc_number": 6585}
    return 200, {}, {"found": True, "answer": ANSWER_TEXT, "citations": [citation]}


def refused(code: str, status: int, retry_after: str | None = None) -> Response:
    headers = {"Retry-After": retry_after} if retry_after else {}
    return status, headers, {"error": {"code": code, "message": "no"}}


@dataclass
class StandIn:
    url: str
    seen: list[Seen] = field(default_factory=list)
    # Given each request, what the stand-in answers.
    respond: Callable[[Seen], Response] = lambda seen: (500, {}, None)

    def questions(self) -> list[Seen]:
        return [seen for seen in self.seen if seen.method == "POST"]


def public_service(seen: Seen, served: bool = True) -> Response:
    """The public service as it behaves on Cloud Run, which passes the server one header with the
    caller's own address last: whatever the caller sends, only the caller's place counts."""
    if seen.method == "GET":
        return ready(ALL_ON)
    return answer() if served else refused("REGION_NOT_SERVED", 403)


@pytest.fixture
def standin(monkeypatch: pytest.MonkeyPatch) -> Iterator[StandIn]:
    monkeypatch.setattr(check_deploy, "READY_PAUSE", 0.0)
    monkeypatch.delenv(check_deploy.TOKEN_ENV, raising=False)
    state = StandIn(url="")

    class Handler(BaseHTTPRequestHandler):
        def _handle(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(length)
            seen = Seen(
                self.command,
                self.path,
                self.headers.get_all("X-Forwarded-For") or [],
                self.headers.get("Authorization"),
            )
            state.seen.append(seen)
            status, headers, body = state.respond(seen)
            data = b"" if body is None else json.dumps(body).encode()
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = _handle
        do_POST = _handle

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    state.url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()


def run(standin: StandIn, check: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    status = check_deploy.main([standin.url, check])
    out = capsys.readouterr().out
    # The log is public: no answer, address or URL ever reaches it.
    for secret in (ANSWER_TEXT, standin.url, "127.0.0.1", SERVED, check_deploy.UNPLACEABLE):
        assert secret not in out
    return status, out


# --- smoke --------------------------------------------------------------------------------------------


def test_smoke_passes_with_guards_off_and_a_cited_answer(
    standin: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    standin.respond = lambda seen: ready(ALL_OFF) if seen.method == "GET" else answer()
    status, out = run(standin, "smoke", capsys)
    assert status == 0
    assert "ok    answer: 200, 1 citations" in out
    assert [seen.path for seen in standin.seen] == ["/ready", "/api/query"]


def test_smoke_fails_on_an_answer_without_a_citation(
    standin: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    def respond(seen: Seen) -> Response:
        if seen.method == "GET":
            return ready(ALL_OFF)
        return 200, {}, {"found": False, "answer": ANSWER_TEXT, "citations": []}

    standin.respond = respond
    status, out = run(standin, "smoke", capsys)
    assert status == 1
    assert "FAIL  answer: no cited answer (200)" in out


def test_smoke_fails_on_a_failed_question(standin: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    standin.respond = lambda seen: (
        ready(ALL_OFF) if seen.method == "GET" else refused("MODEL_UNAVAILABLE", 502)
    )
    status, out = run(standin, "smoke", capsys)
    assert status == 1
    assert "no cited answer (502 MODEL_UNAVAILABLE)" in out


def test_smoke_fails_when_a_guard_is_on(standin: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    standin.respond = lambda seen: ready({**ALL_OFF, "region_check": True})
    status, out = run(standin, "smoke", capsys)
    assert status == 1
    assert "FAIL  ready: ready, but region_check on" in out
    assert standin.questions() == []


def test_ready_is_retried_while_the_revision_starts(
    standin: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    def respond(seen: Seen) -> Response:
        if seen.method == "GET":
            return ready(ALL_OFF, 503 if len(standin.seen) < 3 else 200)
        return answer()

    standin.respond = respond
    status, _ = run(standin, "smoke", capsys)
    assert status == 0
    assert [seen.path for seen in standin.seen] == ["/ready"] * 3 + ["/api/query"]


def test_ready_that_never_comes_fails(standin: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    standin.respond = lambda seen: ready(ALL_OFF, 503)
    status, out = run(standin, "smoke", capsys)
    assert status == 1
    assert "FAIL  ready: not ready (503)" in out
    assert len(standin.seen) == check_deploy.READY_TRIES


# --- guards -------------------------------------------------------------------------------------------


def test_guards_pass_from_a_served_caller(standin: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    standin.respond = public_service
    status, out = run(standin, "guards", capsys)
    assert status == 0
    assert "ok    ready: 200, ready, guards on" in out
    assert "ok    forged entry: unplaceable leading entry, 200 both times" in out
    assert "ok    two headers: unplaceable entries in both, 200 both times" in out
    plain, forged, two = standin.questions()
    assert plain.forwarded == []
    assert forged.forwarded == [check_deploy.UNPLACEABLE]
    # Both headers reach the service as two, not joined into one.
    assert two.forwarded == [check_deploy.UNPLACEABLE, check_deploy.UNPLACEABLE]


def test_guards_pass_from_a_caller_outside_the_places_served(
    standin: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    standin.respond = lambda seen: public_service(seen, served=False)
    status, out = run(standin, "guards", capsys)
    assert status == 0
    assert "ok    forged entry: served leading entry, 403 REGION_NOT_SERVED both times" in out
    assert "ok    two headers: served entries in both, 403 REGION_NOT_SERVED both times" in out
    assert [seen.forwarded for seen in standin.questions()[1:]] == [[SERVED], [SERVED, SERVED]]


@pytest.mark.parametrize("served", [True, False])
def test_guards_fail_when_two_headers_decide(
    standin: StandIn, capsys: pytest.CaptureFixture[str], served: bool
) -> None:
    # A proxy that keeps the first of two headers whole: the caller's own entry decides.
    def respond(seen: Seen) -> Response:
        if len(seen.forwarded) > 1:
            return public_service(seen, served=seen.forwarded[0] == SERVED)
        return public_service(seen, served)

    standin.respond = respond
    status, out = run(standin, "guards", capsys)
    assert status == 1
    assert "ok    forged entry" in out
    if served:
        assert "FAIL  two headers: unplaceable entries in both changed 200 to 403 REGION_NOT_SERVED" in out
    else:
        assert "FAIL  two headers: served entries in both changed 403 REGION_NOT_SERVED to 200" in out


def test_guards_fail_when_two_headers_reach_the_server_as_two(
    standin: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    # The server's own rule, with no proxy joining them: no address, so refused.
    def respond(seen: Seen) -> Response:
        if len(seen.forwarded) > 1:
            return refused("REGION_NOT_SERVED", 403)
        return public_service(seen)

    standin.respond = respond
    status, out = run(standin, "guards", capsys)
    assert status == 1
    assert "FAIL  two headers: unplaceable entries in both changed 200 to 403 REGION_NOT_SERVED" in out


def test_guards_fail_when_a_forged_entry_is_believed(
    standin: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    # A server that takes the first entry: the forged unplaceable address gets the caller refused.
    def respond(seen: Seen) -> Response:
        if seen.forwarded == [check_deploy.UNPLACEABLE]:
            return refused("REGION_NOT_SERVED", 403)
        return public_service(seen)

    standin.respond = respond
    status, out = run(standin, "guards", capsys)
    assert status == 1
    assert "FAIL  forged entry: unplaceable leading entry changed 200 to 403 REGION_NOT_SERVED" in out


def test_guards_fail_when_the_plain_question_settles_nothing(
    standin: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    def respond(seen: Seen) -> Response:
        if seen.method == "POST" and not seen.forwarded:
            return refused("RATE_LIMITED", 429, "30")
        return public_service(seen)

    standin.respond = respond
    status, out = run(standin, "guards", capsys)
    assert status == 1
    assert "the plain question got 429 RATE_LIMITED, neither 200 nor 403" in out
    assert len(standin.questions()) == 1


def test_guards_fail_when_a_guard_is_off(standin: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    standin.respond = lambda seen: ready({**ALL_ON, "visitor_limits": False})
    status, out = run(standin, "guards", capsys)
    assert status == 1
    assert "FAIL  ready: ready, but visitor_limits off" in out
    assert standin.questions() == []


# --- limits -------------------------------------------------------------------------------------------


def limited_after(
    standin: StandIn, allowed: int, retry_after: str | None = "42"
) -> Callable[[Seen], Response]:
    """The public service, limiting every question after the first ``allowed``."""

    def respond(seen: Seen) -> Response:
        if seen.method == "GET":
            return ready(ALL_ON)
        if len(standin.questions()) > allowed:
            return refused("RATE_LIMITED", 429, retry_after)
        return answer()

    return respond


def test_limits_pass_when_the_sixth_is_limited(standin: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    standin.respond = limited_after(standin, 5)
    status, out = run(standin, "limits", capsys)
    assert status == 0
    assert "ok    limits: questions 1-5 answered, 6 got 429 RATE_LIMITED" in out
    assert len(standin.questions()) == 6


def test_limits_fail_when_already_limited(standin: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    standin.respond = limited_after(standin, 2)
    status, out = run(standin, "limits", capsys)
    assert status == 1
    assert "FAIL  limits: question 3 got 429: already limited, wait a minute" in out
    assert len(standin.questions()) == 3


def test_limits_fail_when_the_sixth_is_answered(standin: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    standin.respond = limited_after(standin, 6)
    status, out = run(standin, "limits", capsys)
    assert status == 1
    assert "FAIL  limits: question 6 got 200, not 429 RATE_LIMITED with Retry-After" in out


def test_limits_fail_without_retry_after(standin: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    standin.respond = limited_after(standin, 5, retry_after=None)
    status, out = run(standin, "limits", capsys)
    assert status == 1
    assert "question 6 got 429 RATE_LIMITED, not 429 RATE_LIMITED with Retry-After" in out


def test_limits_fail_from_an_address_not_served(standin: StandIn, capsys: pytest.CaptureFixture[str]) -> None:
    standin.respond = lambda seen: public_service(seen, served=False)
    status, out = run(standin, "limits", capsys)
    assert status == 1
    assert "question 1 got 403 REGION_NOT_SERVED: this address isn't served" in out


def test_limits_fail_when_the_first_answer_has_no_citation(
    standin: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    def respond(seen: Seen) -> Response:
        if seen.method == "GET":
            return ready(ALL_ON)
        return 200, {}, {"found": False, "answer": ANSWER_TEXT, "citations": []}

    standin.respond = respond
    status, out = run(standin, "limits", capsys)
    assert status == 1
    assert "question 1 got no cited answer (200)" in out
    assert len(standin.questions()) == 1


def test_limits_fail_when_a_later_question_fails(
    standin: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    def respond(seen: Seen) -> Response:
        if seen.method == "GET":
            return ready(ALL_ON)
        if len(standin.questions()) == 3:
            return 500, {}, {"error": {"code": "INTERNAL", "message": "failed"}}
        return answer()

    standin.respond = respond
    status, out = run(standin, "limits", capsys)
    assert status == 1
    assert "question 3 got 500" in out
    assert "not an answer" in out
    assert len(standin.questions()) == 3


# --- the token, the connection and the arguments ------------------------------------------------------


def test_the_token_is_sent_only_when_set(
    standin: StandIn, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    standin.respond = lambda seen: ready(ALL_OFF) if seen.method == "GET" else answer()
    run(standin, "smoke", capsys)
    assert {seen.authorization for seen in standin.seen} == {None}

    standin.seen.clear()
    monkeypatch.setenv(check_deploy.TOKEN_ENV, "a-token-value")
    _, out = run(standin, "smoke", capsys)
    assert {seen.authorization for seen in standin.seen} == {"Bearer a-token-value"}
    assert "a-token-value" not in out


def test_no_response_names_no_address(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(check_deploy, "READY_PAUSE", 0.0)
    with ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as closed:
        port = closed.server_address[1]
    status = check_deploy.main([f"http://127.0.0.1:{port}", "smoke"])
    out = capsys.readouterr().out
    assert status == 1
    assert "FAIL  smoke: no response (ConnectionRefusedError)" in out
    assert "127.0.0.1" not in out
    assert str(port) not in out


@pytest.mark.parametrize("url", ["ftp://example.test/", "not a url"])
def test_a_bad_base_url_is_a_usage_error(url: str) -> None:
    with pytest.raises(SystemExit) as exit_info:
        check_deploy.main([url, "smoke"])
    assert exit_info.value.code == 2


def test_the_served_address_is_the_lists_first(tmp_path: Path) -> None:
    listed = tmp_path / "list.txt.gz"
    listed.write_bytes(gzip.compress(b"# source line\n3.0.0.0-3.0.0.255\n2001:db8::-2001:db8::ff\n"))
    assert check_deploy.served_address(listed) == "3.0.0.0"
    empty = tmp_path / "empty.txt.gz"
    empty.write_bytes(gzip.compress(b"# source line\n"))
    with pytest.raises(ValueError, match="holds no range"):
        check_deploy.served_address(empty)


def test_the_committed_list_gives_an_ipv4_address() -> None:
    assert SERVED.count(".") == 3
