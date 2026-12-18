"""No question text in the server's output by default.

A real ``rfc-serve`` runs on loopback beside fakes of Ollama and Anthropic, its whole standard output
and standard error captured. Each scenario's request holds a marker of its own, so a failure names
the route by which text reached the output. Nothing here leaves the machine or is paid.
"""

import http.client
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from rfc_qa.chunk import Chunk
from rfc_qa.retrieval import search_command
from tests.conftest import REPO_ROOT, build_vector_index, query_config, write_toml
from tests.fake_ollama import FakeOllama, serve
from tests.fake_providers import anthropic_error, anthropic_message, serve_replies
from tests.serve_with_faults import LATE_SECONDS, READINESS_MARKER

TIMEOUT_SECONDS = 2
READY_PATH = "/ready"
SPEND_LIMIT = "You have reached your specified workspace API usage limits."

CHUNK = Chunk(
    "rfc9293-s3.5-p0",
    9293,
    "TCP",
    "tcp",
    "3.5",
    "Establishing a Connection",
    "The three-way handshake establishes a connection.",
)


class QuotingOllama(FakeOllama):
    """The fake Ollama, which quotes the text it was given when that holds ``zqollama``."""

    def handle(self, path: str, body: dict[str, object] | None) -> tuple[int, object]:
        if path == "/api/embed" and "zqollama" in str(body):
            assert body is not None
            texts: Any = body["input"]
            (text,) = texts
            return 500, {"error": f"failed to embed {text}"}
        return super().handle(path, body)


def anthropic_reply(path: str, body: dict[str, Any]) -> tuple[int, dict[str, str], object]:
    content: str = body["messages"][0]["content"]
    plain = "system" not in body
    question = content if plain else content.rsplit("Question: ", 1)[1]
    if "zqlateanswer" in question or (plain and "zqlatememory" in question):
        time.sleep(LATE_SECONDS)
    if "zqquote" in question or (plain and "zqfailmemory" in question):
        return 400, {}, anthropic_error(f"can't take {question} as input", "invalid_request_error")
    if "zqescaped" in question:
        return 400, {}, anthropic_error(f"bad input {json.dumps(question)}", "invalid_request_error")
    if "zqcut" in question:
        return 400, {}, anthropic_error("x" * 250 + " " + question, "invalid_request_error")
    if "zqbusyprovider" in question:
        return 529, {"x-should-retry": "false"}, anthropic_error(f"overloaded by {question}")
    if "zqspend" in question:
        return 400, {}, anthropic_error(SPEND_LIMIT, "invalid_request_error")
    if plain:
        return 200, {}, anthropic_message("An answer from memory.")
    answer = {"found": True, "answer": f"About {question}", "citations": ["P1"]}
    if "zqdeclined" in question:
        answer = {"found": False, "answer": "", "citations": []}
    if "zqrejected" in question:
        answer = {"found": True, "answer": f"Made up: {question}", "citations": ["P9"]}
    return 200, {}, anthropic_message(json.dumps(answer))


@dataclass
class Seen:
    """One request's outcome, as the client saw it."""

    status: int
    body: dict[str, Any]

    @property
    def id(self) -> str:
        return str(self.body.get("id", ""))


@dataclass
class Run:
    """One server's run: what it wrote, and what each scenario got."""

    output: str = ""
    seen: dict[str, Seen] = field(default_factory=dict)

    @property
    def lines(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.output.splitlines() if line.startswith("{")]

    def lines_of(self, name: str) -> list[dict[str, Any]]:
        return [line for line in self.lines if line["id"] == self.seen[name].id]


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


def send(port: int, method: str, path: str, body: bytes | None = None) -> Seen:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        connection.request(method, path, body, {"Content-Type": "application/json"})
        response = connection.getresponse()
        try:
            data = response.read()
        except http.client.HTTPException:
            data = b""  # A response that a bug ended after it started.
        try:
            parsed = json.loads(data)
        except ValueError:
            parsed = {}
        return Seen(response.status, parsed)
    finally:
        connection.close()


def wait_for(condition: Callable[[], bool], what: str, seconds: float = 30) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, what
        time.sleep(0.05)


def exercise(port: int, output: Callable[[], str]) -> dict[str, Seen]:
    """Send every scenario's request, in turn, and return what each got."""
    seen: dict[str, Seen] = {}

    def ask(name: str, question: str | None = None) -> Seen:
        text = f"What is {name} in TCP?" if question is None else question
        seen[name] = send(port, "POST", "/api/query", json.dumps({"question": text}).encode())
        return seen[name]

    def compare(name: str, query_id: str) -> Seen:
        seen[name] = send(port, "POST", f"/api/query/{query_id}/without-rfcs")
        return seen[name]

    def until_free() -> None:
        # One slot: the work that outlived its request holds it until it ends.
        wait_for(
            lambda: ask("zqwarm", "What is a connection?").status != 503,
            f"the slot wasn't freed:\n{output()}",
        )

    # The first question also imports the SDK, which can take longer than the deadline.
    wait_for(lambda: ask("zqwarm", "What is a connection?").status == 200, f"no answer:\n{output()}")

    for name in ("zqanswered", "zqdeclined", "zqrejected", "zqbugnow", "zqbugvalidation", "zqbugresponse"):
        ask(name)
    for name in ("zqquote", "zqbusyprovider", "zqspend", "zqollama"):
        ask(name)
    ask("zqescaped", '  What is\n "zqescaped" in a café?  ')
    ask("zqcut", "zqcut " * 20)
    ask("zqlong", "zqlong " * 80)
    seen["zqmalformed"] = send(port, "POST", "/api/query", b'{"query": "zqmalformed"}')
    seen["zqoversized"] = send(port, "POST", "/api/query", b'{"question": "' + b"zqoversized" * 2000 + b'"}')
    seen["zqpath"] = send(port, "GET", "/api/zqpath-" + "a" * 10_000)
    seen["zqencoded"] = send(port, "POST", "/api/query%3Fzqencoded")
    seen["zqshape"] = send(port, "POST", "/api/query/zqshape/without-rfcs")
    seen["ZQMETHOD"] = send(port, "ZQMETHOD", "/api/query")
    seen["zqbrokenfile"] = send(port, "GET", "/zqbrokenfile.js")
    seen["zqstartedfile"] = send(port, "GET", "/zqstartedfile.js")
    seen[READINESS_MARKER] = send(port, "GET", READY_PATH)

    remembered = {
        name: ask(name).id
        for name in ("zqmemory", "zqfailmemory", "zqbugmemory", "zqlatememory", "zqlimitedmemory")
    }
    compare("compared", remembered["zqmemory"])
    compare("saved", remembered["zqmemory"])
    compare("failed comparison", remembered["zqfailmemory"])
    compare("bug in comparison", remembered["zqbugmemory"])
    compare("late comparison", remembered["zqlatememory"])
    until_free()
    compare("limited", remembered["zqlimitedmemory"])

    ask("zqlateanswer")
    ask("zqbusy")  # while the late answer holds the one slot
    until_free()
    ask("zqbuglate")
    until_free()
    return seen


def serve_and_exercise(
    directory: Path, ollama: str, anthropic: str, flags: tuple[str, ...], environment: dict[str, str]
) -> Run:
    directory.mkdir()
    data, config, web = directory / "data", directory / "config", directory / "web"
    for folder in (data, config, web):
        folder.mkdir()
    build_vector_index([CHUNK], data / "index.db")
    write_toml(config / "query.toml", query_config(provider="anthropic", base_url=ollama))
    (web / "index.html").write_text("<!doctype html><title>The page</title>")
    kept = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("ANTHROPIC", "RFC_QA", "OLLAMA")) and not name.lower().endswith("_proxy")
    }
    env = {
        **kept,
        "ANTHROPIC_API_KEY": "sk-ant-fake-key-for-tests",
        "ANTHROPIC_BASE_URL": anthropic,
        "PYTHONUNBUFFERED": "1",
        **environment,
    }
    port = free_port()
    arguments = [
        *("--port", str(port), "--timeout", str(TIMEOUT_SECONDS), "--max-in-flight", "1"),
        *("--memory-answers", "4", "--web-dir", str(web)),
        *("--config-dir", str(config), "--data-dir", str(data), *flags),
    ]
    log = directory / "output.txt"

    def output() -> str:
        return log.read_text(encoding="utf-8", errors="replace")

    with open(log, "w", encoding="utf-8") as sink:
        server = subprocess.Popen(
            [sys.executable, "-m", "tests.serve_with_faults", *arguments],
            cwd=REPO_ROOT,
            env=env,
            stdout=sink,
            stderr=subprocess.STDOUT,
        )
        try:

            def up() -> bool:
                assert server.poll() is None, output()
                try:
                    return send(port, "GET", "/openapi.json").status == 200
                except OSError:
                    return False

            wait_for(up, "rfc-serve didn't start", seconds=60)
            seen = exercise(port, output)
        finally:
            server.terminate()
            try:
                server.wait(timeout=30)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
    return Run(output(), seen)


RUNS: dict[str, tuple[tuple[str, ...], dict[str, str]]] = {
    "quiet": ((), {}),
    "verbose": (("-vv",), {}),
    "sdk debug": ((), {"ANTHROPIC_LOG": "debug"}),
    "questions logged": (("--log-questions",), {"ANTHROPIC_LOG": "debug"}),
}
PRIVATE_RUNS = ("quiet", "verbose", "sdk debug")


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Callable[[str], Run]]:
    root = tmp_path_factory.mktemp("privacy")
    with serve(QuotingOllama()) as ollama, serve_replies(anthropic_reply) as anthropic:
        with ThreadPoolExecutor(len(RUNS)) as pool:
            started = {
                name: pool.submit(serve_and_exercise, root / name.replace(" ", "-"), ollama, anthropic, *how)
                for name, how in RUNS.items()
            }
        # A run that failed fails only its own tests.
        yield lambda name: started[name].result()


# Each request: the status the client gets, and the outcome and code of its line.
EXPECTED: dict[str, tuple[int, str, str | None]] = {
    "zqanswered": (200, "answered", None),
    "zqdeclined": (200, "declined", None),
    "zqrejected": (200, "rejected", None),
    "zqbugnow": (500, "failed", "INTERNAL_ERROR"),
    "zqbugvalidation": (500, "failed", "INTERNAL_ERROR"),
    "zqquote": (503, "failed", "MODEL_UNAVAILABLE"),
    "zqbusyprovider": (503, "failed", "MODEL_UNAVAILABLE"),
    "zqspend": (503, "failed", "MODEL_UNAVAILABLE"),
    "zqollama": (503, "failed", "MODEL_UNAVAILABLE"),
    "zqescaped": (503, "failed", "MODEL_UNAVAILABLE"),
    "zqcut": (503, "failed", "MODEL_UNAVAILABLE"),
    "zqlong": (400, "failed", "INVALID_QUERY"),
    "zqmalformed": (400, "failed", "INVALID_QUERY"),
    "zqoversized": (400, "failed", "INVALID_QUERY"),
    "zqpath": (404, "failed", "NOT_FOUND"),
    "zqencoded": (404, "failed", "NOT_FOUND"),
    "zqshape": (404, "failed", "ANSWER_NOT_AVAILABLE"),
    "ZQMETHOD": (405, "failed", "METHOD_NOT_ALLOWED"),
    "zqlateanswer": (504, "timed_out", "TIMED_OUT"),
    "zqbusy": (503, "busy", "BUSY"),
    "zqbuglate": (504, "timed_out", "TIMED_OUT"),
    "compared": (200, "answered", None),
    "saved": (200, "saved", None),
    "failed comparison": (503, "failed", "MODEL_UNAVAILABLE"),
    "bug in comparison": (500, "failed", "INTERNAL_ERROR"),
    "late comparison": (504, "timed_out", "TIMED_OUT"),
    "limited": (503, "limited", "MEMORY_LIMIT_REACHED"),
}
# Where text a visitor typed could reach the output, each named by its marker.
MARKERS = [
    *(name for name in EXPECTED if name.lower().startswith("zq")),
    "zqbugresponse",
    "zqbrokenfile",
    "zqstartedfile",
    READINESS_MARKER,
    "zqmemory",
    "zqfailmemory",
    "zqbugmemory",
    "zqlatememory",
    "zqlimitedmemory",
]


@pytest.mark.parametrize("marker", MARKERS)
@pytest.mark.parametrize("run", PRIVATE_RUNS)
def test_the_marker_is_nowhere_in_the_output(runs, run, marker):
    output = runs(run).output.lower()
    where = [line[:300] for line in output.splitlines() if marker.lower() in line]
    assert not where, f"{marker} reached the output: {where[:2]}"


@pytest.mark.parametrize("name", EXPECTED)
@pytest.mark.parametrize("run", RUNS)
def test_each_request_has_its_line(runs, run, name):
    done = runs(run)
    status, outcome, code = EXPECTED[name]
    assert done.seen[name].status == status
    lines = [line for line in done.lines_of(name) if not line["late"]]
    assert [(line["status"], line["outcome"], line["error_code"]) for line in lines] == [
        (status, outcome, code)
    ]


@pytest.mark.parametrize("run", PRIVATE_RUNS)
def test_every_question_is_null_and_keeps_its_length(runs, run):
    done = runs(run)
    assert {line["question"] for line in done.lines} == {None}
    assert done.lines_of("zqanswered")[0]["question_chars"] == len("What is zqanswered in TCP?")
    assert done.lines_of("zqlong")[0]["question_chars"] == len("zqlong " * 80)
    assert done.lines_of("compared")[0]["question_chars"] == len("What is zqmemory in TCP?")


@pytest.mark.parametrize("run", PRIVATE_RUNS)
def test_a_providers_message_keeps_the_rest(runs, run):
    done = runs(run)
    for name, words in (("zqquote", "can't take"), ("zqollama", "failed to embed"), ("zqspend", SPEND_LIMIT)):
        assert words in done.lines_of(name)[0]["error_detail"]
    assert "(question) as input" in done.lines_of("zqquote")[0]["error_detail"]


@pytest.mark.parametrize("run", RUNS)
def test_a_path_or_method_thats_typed_is_a_placeholder(runs, run):
    done = runs(run)
    for name in ("zqpath", "zqencoded", "zqshape"):
        assert done.lines_of(name)[0]["path"] == "(unknown)"
    assert done.lines_of("ZQMETHOD")[0]["method"] == "(other)"
    assert done.lines_of("ZQMETHOD")[0]["path"] == "/api/query"


@pytest.mark.parametrize("run", RUNS)
def test_a_bug_outside_the_questions_work_has_one_line(runs, run):
    done = runs(run)
    for name in ("zqbrokenfile", READINESS_MARKER, "zqbugresponse"):
        assert done.seen[name].status == 500
    bugs = [line for line in done.lines if line["error_code"] == "INTERNAL_ERROR"]
    outside = sorted(line["status"] for line in bugs if line["path"] == "(unknown)")
    assert outside == [200, 500, 500]  # the started file, the broken file and readiness
    assert len([line for line in bugs if line["id"] == done.seen["zqbugresponse"].id]) == 1


@pytest.mark.parametrize("run", RUNS)
def test_a_bug_after_the_deadline_has_a_late_line(runs, run):
    (late,) = (line for line in runs(run).lines_of("zqbuglate") if line["late"])
    assert (late["outcome"], late["error_code"]) == ("failed", "INTERNAL_ERROR")
    assert "RuntimeError" in late["error_detail"]


@pytest.mark.parametrize("run", RUNS)
def test_no_traceback_from_the_web_server_or_the_event_loop(runs, run):
    others = "\n".join(line for line in runs(run).output.splitlines() if not line.startswith("{"))
    for sign in ("Exception in ASGI application", "shielded future", "Exception in callback", "Traceback"):
        assert sign not in others


@pytest.mark.parametrize("run", ["sdk debug"])
def test_the_sdk_writes_no_log_by_default(runs, run):
    assert "anthropic._base_client" not in runs(run).output


def test_questions_are_logged_when_asked(runs):
    done = runs("questions logged")
    assert done.lines_of("zqanswered")[0]["question"] == "What is zqanswered in TCP?"
    assert "RuntimeError: broke on What is zqbugnow" in done.lines_of("zqbugnow")[0]["error_detail"]
    assert "zqquote" in done.lines_of("zqquote")[0]["error_detail"]
    assert "anthropic._base_client" in done.output


def test_a_verbose_search_logs_the_length_and_not_the_text(tmp_path, capsys):
    build_vector_index([CHUNK], tmp_path / "index.db")
    text = "handshake zqsearch"
    assert search_command.main([text, "--method", "keyword", "--data-dir", str(tmp_path), "-vv"]) == 0
    err = capsys.readouterr().err
    assert "zqsearch" not in err
    assert f"{len(text)} characters" in err
