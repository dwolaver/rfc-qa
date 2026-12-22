"""The container image as it runs: the scenarios of the container-image spec that need a running
container or the image's files.

Skipped unless ``RFC_QA_IMAGE`` names an image built from the Dockerfile, as CI's ``image`` job does
with a fixture index. Every container runs on an internal Docker network, with no internet and no
published port, beside a fake Anthropic (``tests/fake_anthropic.py``) and a client container, both
run on the image's own Python. No test makes a paid call or needs the real index.
"""

import hashlib
import ipaddress
import json
import os
import re
import subprocess
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from rfc_qa.api.visitors import load_region_list
from scripts import rust_notices
from tests.conftest import REPO_ROOT

IMAGE = os.environ.get("RFC_QA_IMAGE", "")
pytestmark = pytest.mark.skipif(not IMAGE, reason="set RFC_QA_IMAGE to an image built from the Dockerfile")

LICENCES = Path(REPO_ROOT) / "docker" / "licenses"
# A file the licences' README lists with the SHA-256 of the file itself.
LISTED = re.compile(r"^\| `([^`]+)` \|.*\| `([0-9a-f]{64})` \|$", re.M)
# The texts of the README's first table, whose hashes are of their sources. Every other file in the
# folder needs a row with its own hash.
TERMS_AND_LICENCES = {
    "gemma/TERMS_OF_USE.md",
    "gemma/PROHIBITED_USE_POLICY.md",
    "gemma/NOTICE",
    "ollama/LICENSE",
    "sqlite-vec/LICENSE-MIT",
    "sqlite-vec/LICENSE-APACHE",
    "dbip/NOTICE",
}
# The list of the places served that the repository commits and the image holds.
SERVED_RANGES = Path(REPO_ROOT) / "docker" / "countries" / "served-ranges.txt.gz"
FAKE_ANTHROPIC = Path(REPO_ROOT) / "tests" / "fake_anthropic.py"
# The browser test's image: built here from docker/browser/, whose Dockerfile pins it, and never pushed.
BROWSER_DIR = Path(REPO_ROOT) / "docker" / "browser"
BROWSER_IMAGE = "rfc-qa-browser:test"
BROWSER_VISIT = Path(REPO_ROOT) / "tests" / "browser_visit.py"
# A cold build pulls about 1 GB, then installs the driver from PyPI.
BROWSER_BUILD_SECONDS = 900
# The browser's whole visit: start, load the page, and the answer's 90 seconds.
BROWSER_SECONDS = 180
DIGEST = "85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1"
QUESTION = "How does TCP open a connection with a three-way handshake?"
# How long a container may take to load the model and serve, on a slow CI runner.
START_SECONDS = 120
# What the supervisor allows the server after a stop, and the documented stop timeout.
STOP_SECONDS = 40
THREADS = re.compile(r"threadpool init, n_threads = (\d+)")
# The fake Anthropic's trickle, and the packaged deadline on the whole call to Anthropic.
TRICKLE_INTERVAL = 2
TRICKLE_SECONDS = 120
DEADLINE_SECONDS = 30
# A source's link: the RFC Editor's page for the RFC, and the section or appendix when it has one.
RFC_LINK = re.compile(r"https://www\.rfc-editor\.org/rfc/rfc(\d+)\.html(#(section|appendix)-[0-9A-Z.]+)?")
# The licence files Ollama's v0.40.12 archive puts beside its libraries.
OLLAMA_LICENCES = {
    "CPP_HTTPLIB_LICENSE",
    "DLPACK_LICENSE",
    "FMT_LICENSE",
    "GO_LICENSE",
    "LLAMA_CPP_LICENSE",
    "LLAMA_CPP_VENDORS_LICENSE",
    "MLX_C_LICENSE",
    "MLX_LICENSE",
    "PICOJSON_LICENSE",
    "XGRAMMAR_LICENSE",
    "XGRAMMAR_NOTICE",
}


def docker(*args: str, check: bool = True, timeout: float = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check, timeout=timeout)


def python_in_image(code: str, *args: str) -> str:
    """Run ``code`` with the image's Python in a fresh container, with no network, and return its output."""
    result = docker("run", "--rm", "--network", "none", "--entrypoint", "python3", IMAGE, "-c", code, *args)
    return result.stdout


class Container:
    """One container of the image, on the test network."""

    def __init__(self, network: str, *options: str, key: bool = True, command: tuple[str, ...] = ()) -> None:
        self.network = network
        self.name = f"rfcqa-test-{uuid.uuid4().hex[:10]}"
        env = ["-e", "ANTHROPIC_API_KEY=sk-ant-fake-key-for-tests"] if key else []
        docker(
            "run",
            "--detach",
            "--name",
            self.name,
            "--network",
            network,
            *env,
            "-e",
            "ANTHROPIC_BASE_URL=http://anthropic:8080",
            *options,
            IMAGE,
            *command,
        )

    def python(self, code: str, check: bool = True) -> str:
        """Run ``code`` inside the running container, as its user, and return its output."""
        return docker("exec", self.name, "python3", "-c", code, check=check).stdout

    def status(self) -> str:
        return docker("inspect", "-f", "{{.State.Status}}", self.name).stdout.strip()

    def exit_code(self) -> int:
        return int(docker("inspect", "-f", "{{.State.ExitCode}}", self.name).stdout)

    def logs(self) -> str:
        result = docker("logs", self.name)
        return result.stdout + result.stderr

    def wait_healthy(self, seconds: float = START_SECONDS) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.status() != "running":
                raise AssertionError(f"{self.name} exited {self.exit_code()}:\n{self.logs()}")
            probe = "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=2)"
            if docker("exec", self.name, "python3", "-c", probe, check=False).returncode == 0:
                return
            time.sleep(0.5)
        raise AssertionError(f"{self.name} wasn't healthy within {seconds} seconds:\n{self.logs()}")

    def wait_exit(self, seconds: float) -> int:
        result = docker("wait", self.name, timeout=seconds)
        return int(result.stdout.strip())

    def stop(self, timeout: int = STOP_SECONDS) -> int:
        docker("stop", "-t", str(timeout), self.name, timeout=timeout + 30)
        return self.exit_code()

    def pid_of(self, fragment: str) -> int:
        """The process ID, inside the container, of the process whose command line holds ``fragment``."""
        code = (
            "import os, sys\n"
            "for pid in filter(str.isdigit, os.listdir('/proc')):\n"
            "    try: line = open(f'/proc/{pid}/cmdline', 'rb').read().replace(b'\\0', b' ').decode()\n"
            "    except OSError: continue\n"
            "    if sys.argv[1] in line and 'python3 -c' not in line: print(pid); break\n"
        )
        output = docker("exec", self.name, "python3", "-c", code, fragment).stdout.split()
        assert output, f"no process {fragment!r} in {self.name}"
        return int(output[0])

    def kill(self, pid: int) -> None:
        self.python(f"import os, signal; os.kill({pid}, signal.SIGKILL)")

    def thread_counts(self) -> list[int]:
        return [int(n) for n in THREADS.findall(self.logs())]

    def remove(self) -> None:
        docker("rm", "--force", self.name, check=False)


@pytest.fixture(scope="module")
def network() -> Iterator[str]:
    """An internal network: its containers reach each other, and nothing else."""
    name = f"rfcqa-test-{uuid.uuid4().hex[:10]}"
    docker("network", "create", "--internal", name)
    anthropic = f"{name}-anthropic"
    docker(
        "run",
        "--detach",
        "--name",
        anthropic,
        "--network",
        name,
        "--network-alias",
        "anthropic",
        "-v",
        f"{FAKE_ANTHROPIC}:/fake_anthropic.py:ro",
        # A trickle of a byte every 2 s, well within a try's 15 s timeout, for far longer than the
        # 30 s deadline on the whole call.
        "-e",
        f"FAKE_TRICKLE_INTERVAL={TRICKLE_INTERVAL}",
        "-e",
        f"FAKE_TRICKLE_SECONDS={TRICKLE_SECONDS}",
        "--entrypoint",
        "python3",
        IMAGE,
        "/fake_anthropic.py",
    )
    try:
        deadline = time.monotonic() + 30
        probe = "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/ready', timeout=2)"
        while docker("exec", anthropic, "python3", "-c", probe, check=False).returncode != 0:
            assert time.monotonic() < deadline, docker("logs", anthropic, check=False).stderr
            time.sleep(0.3)
        yield name
    finally:
        docker("rm", "--force", anthropic, check=False)
        docker("network", "rm", name, check=False)


@pytest.fixture
def start(network: str) -> Iterator[type[Container]]:
    """Start containers of the image, each removed after the test."""
    started: list[Container] = []

    def run(*options: str, key: bool = True, command: tuple[str, ...] = ()) -> Container:
        started.append(Container(network, *options, key=key, command=command))
        return started[-1]

    yield run  # type: ignore[misc]
    for container in started:
        container.remove()


@pytest.fixture(scope="module")
def running(network: str) -> Iterator[Container]:
    """One healthy container, shared by the tests that only look at it."""
    container = Container(network)
    try:
        container.wait_healthy()
        yield container
    finally:
        container.remove()


def client(network: str, code: str, *args: str, timeout: float = 120) -> subprocess.CompletedProcess[str]:
    """Run ``code`` in another container on the network, as a visitor or a neighbour would."""
    return docker(
        "run",
        "--rm",
        "--network",
        network,
        "--entrypoint",
        "python3",
        IMAGE,
        "-c",
        code,
        *args,
        timeout=timeout,
    )


ASK = """
import json, sys, urllib.request
request = urllib.request.Request(
    f"http://{sys.argv[1]}:8000/api/query",
    data=json.dumps({"question": sys.argv[2]}).encode(),
    headers={"Content-Type": "application/json"},
)
with urllib.request.urlopen(request, timeout=90) as response:
    print(json.dumps({"status": response.status, "body": json.load(response)}))
"""


@pytest.fixture(scope="module")
def browser_image() -> str:
    """The browser test's image, built with the network; only the containers it runs lack one."""
    docker(
        "build",
        "--platform",
        "linux/amd64",
        "--tag",
        BROWSER_IMAGE,
        str(BROWSER_DIR),
        timeout=BROWSER_BUILD_SECONDS,
    )
    return BROWSER_IMAGE


def ask(network: str, container: Container, question: str = QUESTION) -> dict[str, object]:
    result = client(network, ASK, container.name, question)
    reply: dict[str, object] = json.loads(result.stdout)
    return reply


# --- Answering ----------------------------------------------------------------------------------------


def test_a_question_gets_a_cited_answer_with_no_internet(network, running):
    reply = ask(network, running)
    assert reply["status"] == 200
    body = reply["body"]
    assert isinstance(body, dict)
    assert body["found"] is True
    assert body["citations"], body
    assert body["citations"][0]["rfc_number"] in {793, 1122, 2616, 9110}
    # Answers without the RFCs are off.
    assert body["without_rfcs_url"] is None


def test_a_visitor_asks_and_sees_a_linked_source(network, running, browser_image):
    # A real browser on the same network, with no internet: the page as built and served by the image.
    name = f"{network}-browser"
    # Created first and started with the time limit, so the name exists when the cleanup runs.
    docker(
        "create",
        "--rm",
        "--name",
        name,
        "--platform",
        "linux/amd64",
        "--network",
        network,
        "-v",
        f"{BROWSER_VISIT}:/browser_visit.py:ro",
        browser_image,
        "python3",
        "/browser_visit.py",
        f"http://{running.name}:8000/",
        QUESTION,
    )
    try:
        result = docker("start", "--attach", name, check=False, timeout=BROWSER_SECONDS)
    finally:
        # A timeout stops only the docker client; --rm removes the container only once it exits.
        docker("rm", "--force", name, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["heading"] == "Answer", report
    assert report["paragraphs"] == ["A fixture answer from the fake Anthropic."], report
    assert report["sources"], report
    for source in report["sources"]:
        link = RFC_LINK.fullmatch(source["href"] or "")
        assert link, source
        assert source["text"].startswith(f"RFC {link.group(1)}, "), source
        assert source["target"] == "_blank", source
        assert "noopener" in (source["rel"] or "").split(), source
    # A Content-Security-Policy violation is a console error.
    assert report["errors"] == [], report
    assert report["foreign_requests"] == [], report


def test_the_network_has_no_internet(network, running):
    code = "import socket; socket.create_connection(('1.1.1.1', 443), timeout=3)"
    assert docker("exec", running.name, "python3", "-c", code, check=False).returncode != 0


def test_the_model_is_loaded_with_no_expiry(running):
    loaded = json.loads(
        running.python(
            "import urllib.request as u; print(u.urlopen('http://127.0.0.1:11434/api/ps').read().decode())"
        )
    )
    (model,) = loaded["models"]
    assert model["name"] == "embeddinggemma:latest"
    assert model["digest"] == DIGEST
    assert int(model["expires_at"][:4]) >= 2100, model["expires_at"]


def test_the_log_has_a_line_for_each_question_and_none_from_ollama(network, running):
    before = len(running.logs().splitlines())
    for _ in range(3):
        assert ask(network, running)["status"] == 200
    new = running.logs().splitlines()[before:]
    queries = [line for line in new if '"/api/query"' in line]
    assert len(queries) == 3, new
    # The rest are the request lines of the health checks: nothing from Ollama.
    assert all(line.startswith("{") for line in new), new


ASK_TIMED = """
import json, sys, time, urllib.error, urllib.request
request = urllib.request.Request(
    f"http://{sys.argv[1]}:8000/api/query",
    data=json.dumps({"question": sys.argv[2]}).encode(),
    headers={"Content-Type": "application/json"},
)
start = time.monotonic()
try:
    with urllib.request.urlopen(request, timeout=90) as response:
        status, body = response.status, json.load(response)
except urllib.error.HTTPError as error:
    status, body = error.code, json.load(error)
print(json.dumps({"status": status, "body": body, "seconds": time.monotonic() - start}))
"""

COUNT = (
    "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8080/count', timeout=5).read().decode())"
)


def test_a_trickling_reply_is_stopped_at_the_deadline(network, running):
    """The real SDK in the image, against the fake's chunked trickle: the visitor's own 30 s deadline
    answers first, then Anthropic's deadline ends the call, long before the trickle would."""
    before = len(running.logs().splitlines())
    started = time.monotonic()
    result = client(network, ASK_TIMED, running.name, f"{QUESTION} TRICKLE")
    reply = json.loads(result.stdout)
    assert (reply["status"], reply["body"]["error"]["code"]) == (504, "TIMED_OUT"), reply
    late: list[dict[str, object]] = []
    while not late and time.monotonic() - started < DEADLINE_SECONDS + 15:
        new = running.logs().splitlines()[before:]
        lines = [json.loads(text) for text in new if text.startswith("{")]
        late = [line for line in lines if line.get("late")]
        time.sleep(0.5)
    assert late, running.logs()
    assert (late[0]["status"], late[0]["error_code"]) == (504, "MODEL_UNAVAILABLE")
    detail = str(late[0]["error_detail"])
    assert f"within {DEADLINE_SECONDS} seconds (llm.anthropic.deadline_seconds)" in detail
    # The fake notices the closed connection at its next byte, and has nothing left in flight.
    fake = f"{network}-anthropic"
    deadline = time.monotonic() + 3 * TRICKLE_INTERVAL
    while json.loads(docker("exec", fake, "python3", "-c", COUNT).stdout)["in_flight"]:
        assert time.monotonic() < deadline, "the trickling connection wasn't closed"
        time.sleep(0.5)
    assert time.monotonic() - started < TRICKLE_SECONDS


# --- What runs, and as whom ----------------------------------------------------------------------------


def test_no_process_runs_as_root(running):
    uids = running.python(
        "import os\n"
        "for pid in filter(str.isdigit, os.listdir('/proc')):\n"
        "    try: status = open(f'/proc/{pid}/status').read()\n"
        "    except OSError: continue\n"
        "    print(status.split('Uid:')[1].split()[0])\n"
    ).split()
    assert len(uids) >= 4, uids  # the supervisor, Ollama, its runner, the server
    assert "0" not in uids


def environment_of(container: Container, pid: int) -> dict[str, str]:
    raw = container.python(f"import sys; sys.stdout.write(open('/proc/{pid}/environ').read())")
    return dict(item.split("=", 1) for item in raw.split("\0") if "=" in item)


def test_ollama_doesnt_get_the_key(running):
    ollama = environment_of(running, running.pid_of("ollama serve"))
    server = environment_of(running, running.pid_of("rfc-serve"))
    assert "ANTHROPIC_API_KEY" not in ollama
    assert not any("sk-ant-fake" in value for value in ollama.values())
    assert server["ANTHROPIC_API_KEY"] == "sk-ant-fake-key-for-tests"


def test_ollama_cant_be_reached_from_another_container(network, running):
    code = """
import socket, sys
for port in (11434, 8000):
    try:
        socket.create_connection((sys.argv[1], port), timeout=5).close()
        print(port, "open")
    except ConnectionRefusedError:
        print(port, "refused")
"""
    assert client(network, code, running.name).stdout.split() == ["11434", "refused", "8000", "open"]


def test_without_a_key_its_healthy_but_not_ready(start):
    container = start(key=False)
    container.wait_healthy()
    code = """
import urllib.request as u, urllib.error as e
for path in ("/health", "/ready"):
    try: print(u.urlopen("http://127.0.0.1:8000" + path).status)
    except e.HTTPError as error: print(error.code)
"""
    assert container.python(code).split() == ["200", "503"]


def test_the_image_names_no_key():
    history = docker("history", "--no-trunc", "--format", "{{.CreatedBy}}", IMAGE).stdout
    config = docker("inspect", "--format", "{{json .Config}}", IMAGE).stdout
    for text in (history, config):
        assert "ANTHROPIC" not in text
        assert "sk-ant" not in text


# --- The public surface -------------------------------------------------------------------------------


def test_the_apis_pages_are_off(running):
    code = """
import urllib.request as u, urllib.error as e
for path in ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json", "/ready"):
    try: print(u.urlopen("http://127.0.0.1:8000" + path).status)
    except e.HTTPError as error: print(error.code)
"""
    assert running.python(code).split() == ["404"] * 3 + ["200", "200"]


@pytest.mark.parametrize("options", [(), ("-e", "ANTHROPIC_LOG=debug")], ids=["default", "sdk debug"])
def test_the_question_isnt_in_the_log(network, start, options):
    container = start(*options)
    container.wait_healthy()
    question = f"{QUESTION} zqimagemarker"
    assert ask(network, container, question)["status"] == 200
    logs = container.logs()
    assert "zqimagemarker" not in logs.lower()
    assert "anthropic._base_client" not in logs
    (line,) = (json.loads(line) for line in logs.splitlines() if line.startswith("{"))
    assert (line["question"], line["question_chars"]) == (None, len(question))
    assert (line["path"], line["outcome"]) == ("/api/query", "answered")


# --- The visitor guards -----------------------------------------------------------------------------


def list_addresses() -> tuple[str, str]:
    """An IPv4 address the committed list serves, and one in a gap between two of its ranges."""
    regions = load_region_list(SERVED_RANGES)
    starts, ends = regions.starts[4], regions.ends[4]
    gap = next(ends[i] + 1 for i in range(len(starts) - 1) if ends[i] + 1 < starts[i + 1])
    return str(ipaddress.IPv4Address(starts[0])), str(ipaddress.IPv4Address(gap))


ASK_FROM = """
import json, sys, urllib.error, urllib.request
request = urllib.request.Request(
    f"http://{sys.argv[1]}:8000/api/query",
    data=json.dumps({"question": sys.argv[3]}).encode(),
    headers={"Content-Type": "application/json", "X-Forwarded-For": sys.argv[2]},
)
for _ in range(int(sys.argv[4])):
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            status, body, retry = response.status, json.load(response), None
    except urllib.error.HTTPError as error:
        status, body, retry = error.code, json.load(error), error.headers.get("Retry-After")
    print(json.dumps({"status": status, "body": body, "retry_after": retry}))
"""

READY = """
import json, urllib.request as u, urllib.error as e
try: response = u.urlopen("http://127.0.0.1:8000/ready")
except e.HTTPError as error: response = error
print(json.dumps(json.load(response)["guards"]))
"""


def ask_from(network: str, container: Container, forwarded_for: str, times: int = 1) -> list[dict[str, Any]]:
    result = client(
        network, ASK_FROM, container.name, forwarded_for, QUESTION, str(times), timeout=90 * times
    )
    return [json.loads(line) for line in result.stdout.splitlines()]


@pytest.fixture(scope="module")
def public(network: str) -> Iterator[Container]:
    """One healthy container with every visitor guard on."""
    container = Container(network, "-e", "RFC_QA_PUBLIC=1")
    try:
        container.wait_healthy()
        yield container
    finally:
        container.remove()


def test_public_answers_a_served_address_and_shows_the_guards_on(network, public):
    served, _ = list_addresses()
    (reply,) = ask_from(network, public, f"198.51.100.9,{served}")
    assert reply["status"] == 200, reply
    assert reply["body"]["found"] is True
    assert json.loads(public.python(READY)) == {
        "behind_proxy": True,
        "region_check": True,
        "visitor_limits": True,
    }


def test_public_refuses_an_address_between_the_lists_ranges(network, public):
    served, gap = list_addresses()
    (reply,) = ask_from(network, public, f"{served},{gap}")
    assert reply["status"] == 403, reply
    assert reply["body"]["error"]["code"] == "REGION_NOT_SERVED"
    lines = [json.loads(line) for line in public.logs().splitlines() if line.startswith("{")]
    assert any(line["outcome"] == "refused" for line in lines)
    assert gap not in public.logs()


def test_public_limits_the_sixth_question_in_a_minute(network, public):
    # Another address of the list's first range: a visitor of its own, with nothing counted yet.
    served = str(ipaddress.IPv4Address(load_region_list(SERVED_RANGES).starts[4][0]) + 1)
    replies = ask_from(network, public, served, times=6)
    assert [reply["status"] for reply in replies] == [200] * 5 + [429], replies
    assert replies[-1]["body"]["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(replies[-1]["retry_after"]) <= 60
    assert served not in public.logs()


def test_public_says_at_startup_which_guards_are_on(public):
    (line,) = (line for line in public.logs().splitlines() if line.startswith("Visitor guards:"))
    assert "the proxy's last entry in X-Forwarded-For" in line
    assert "DB-IP Lite country" in line
    assert "5 questions a minute and 30 a day" in line


def test_without_the_switch_an_unserved_address_is_answered(network, running):
    _, gap = list_addresses()
    (reply,) = ask_from(network, running, gap)
    assert reply["status"] == 200, reply
    assert json.loads(running.python(READY)) == {
        "behind_proxy": False,
        "region_check": False,
        "visitor_limits": False,
    }


def test_another_value_of_the_switch_stops_the_container(start):
    container = start("-e", "RFC_QA_PUBLIC=true")
    assert container.wait_exit(START_SECONDS) != 0
    logs = container.logs()
    assert "RFC_QA_PUBLIC" in logs
    assert "Ollama uses" not in logs
    assert "Uvicorn running" not in logs


# --- Threads ------------------------------------------------------------------------------------------


def started_threads(container: Container) -> list[int]:
    container.wait_healthy()
    return container.thread_counts()


def test_one_pinned_core_runs_one_thread(start):
    assert started_threads(start("--cpuset-cpus", "0")) == [1]


def test_two_pinned_cores_run_two_threads_and_answer_in_time(network, start):
    if (os.cpu_count() or 1) < 2:
        pytest.skip("needs two CPUs")
    container = start("--cpuset-cpus", "0,1")
    assert started_threads(container) == [2]
    began = time.monotonic()
    assert ask(network, container)["status"] == 200
    assert time.monotonic() - began < 30


def test_a_quota_rounds_up(start):
    if (os.cpu_count() or 1) <= 2:
        pytest.skip("needs more than two CPUs")
    assert started_threads(start("--cpus", "1.5")) == [2]


def test_with_no_limit_ollama_gets_no_thread_count(running):
    assert "LLAMA_ARG_THREADS" not in environment_of(running, running.pid_of("ollama serve"))
    assert "Ollama uses its default threads" in running.logs()


# --- Stopping and failing -----------------------------------------------------------------------------


def test_a_stop_during_a_question_lets_it_finish_and_exits_0(network, start):
    container = start()
    container.wait_healthy()
    visitor = subprocess.Popen(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            network,
            "--entrypoint",
            "python3",
            IMAGE,
            "-c",
            ASK,
            container.name,
            f"{QUESTION} SLOW",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    # Stopped once the question is with the fake Anthropic, which takes 5 seconds over it.
    probe = (
        "import json, urllib.request as u\n"
        "print(json.load(u.urlopen('http://127.0.0.1:8080/count'))['in_flight'])"
    )
    deadline = time.monotonic() + 60
    while docker("exec", f"{network}-anthropic", "python3", "-c", probe).stdout.strip() == "0":
        assert visitor.poll() is None, visitor.communicate()
        assert time.monotonic() < deadline, "the question never reached the fake Anthropic"
        time.sleep(0.1)
    assert container.stop() == 0
    out, err = visitor.communicate(timeout=60)
    assert visitor.returncode == 0, err
    assert json.loads(out)["status"] == 200
    assert "container: stopped" in container.logs()


def test_a_stop_during_startup_exits_0(start):
    container = start()
    time.sleep(1)
    assert container.stop() == 0
    logs = container.logs()
    assert "SIGTERM received" in logs
    assert "Uvicorn running" not in logs


def test_ollama_dying_ends_the_container_and_shows_its_last_lines(start):
    container = start()
    container.wait_healthy()
    container.kill(container.pid_of("ollama serve"))
    assert container.wait_exit(STOP_SECONDS + 20) != 0
    logs = container.logs()
    assert "Ollama exited by itself" in logs
    assert "lines of error output:" in logs
    # The tail holds lines the filter didn't pass on as they came.
    tail = logs.split("lines of error output:", 1)[1]
    assert len(tail.strip().splitlines()) > 1


def test_the_server_dying_ends_the_container(start):
    container = start()
    container.wait_healthy()
    container.kill(container.pid_of("rfc-serve"))
    assert container.wait_exit(30) != 0
    assert "the server exited by itself" in container.logs()


def test_another_digest_stops_it_before_serving(start):
    # A store whose manifest differs by one byte, so Ollama reports another digest for the same weights.
    script = (
        "set -e; s=/tmp/store; m=$OLLAMA_MODELS; "
        "mkdir -p $s/blobs $s/manifests $s/manifests-v2/ollama.com/library/embeddinggemma; "
        "for f in $m/blobs/*; do ln -s $f $s/blobs/; done; "
        f"rm $s/blobs/sha256-{DIGEST}; "
        f"{{ cat $m/blobs/sha256-{DIGEST}; printf ' '; }} > /tmp/manifest; "
        "h=$(sha256sum /tmp/manifest | cut -c1-64); mv /tmp/manifest $s/blobs/sha256-$h; "
        "ln -s ../../../../blobs/sha256-$h $s/manifests-v2/ollama.com/library/embeddinggemma/latest; "
        "OLLAMA_MODELS=$s exec python3 /usr/local/lib/rfc-qa/container_entrypoint.py"
    )
    container = start("--entrypoint", "sh", command=("-c", script))
    assert container.wait_exit(START_SECONDS) != 0
    logs = container.logs()
    assert "the image's weights don't match its index" in logs
    assert "Uvicorn running" not in logs


# --- Files --------------------------------------------------------------------------------------------


def test_the_image_holds_the_page_the_index_and_one_model_and_no_gpu_library():
    found = json.loads(
        python_in_image(
            "import json, os\n"
            "GPU = ('cuda', 'cublas', 'cudnn', 'vulkan', 'rocm', 'hipblas', 'libhip')\n"
            "gpu = []\n"
            "for top in ('/usr', '/opt', '/lib', '/srv'):\n"
            "    for root, dirs, files in os.walk(top):\n"
            "        gpu += [os.path.join(root, n) for n in dirs + files\n"
            "                if any(k in n.lower() for k in GPU) and (n in dirs or '.so' in n)]\n"
            "models = os.environ['OLLAMA_MODELS']\n"
            "print(json.dumps({\n"
            "    'page': os.path.isfile('/srv/rfc-qa/web/index.html'),\n"
            "    'licenses': os.path.isfile('/srv/rfc-qa/web/licenses.txt'),\n"
            "    'index': os.path.isfile('/srv/rfc-qa/data/index.db'),\n"
            "    'blobs': sorted(os.listdir(models + '/blobs')),\n"
            "    'manifests': [os.path.join(r, f)\n"
            "                  for r, _, fs in os.walk(models + '/manifests-v2') for f in fs],\n"
            "    'gpu': gpu,\n"
            "}))\n"
        )
    )
    assert found["page"]
    assert found["licenses"]
    assert found["index"]
    assert found["blobs"] == sorted(
        f"sha256-{h}"
        for h in (
            "0800cbac9c2064dde519420e75e512a83cb360de3ad5df176185dc69652fc515",
            "1adbfec9dcf025cbf301c072f3847527468dcfa399da7491ee4a1c9e9f1b33e9",
            "45dc10444b87e50e9c97d26ca2449f4c810ba1fc48d3d25e98d8917e0c39dad5",
            "3901c6a1d7c2a4b1a1d4acb6423a3ad6eef227810e6f4acb267a90da75fc40cc",
            DIGEST,
        )
    )
    assert [Path(m).name for m in found["manifests"]] == ["latest"]
    assert found["gpu"] == []


def test_the_licence_folder_holds_the_terms_and_licences():
    listing = json.loads(
        python_in_image(
            "import json, os\n"
            "root = '/usr/share/licenses/rfc-qa'\n"
            "files = {os.path.relpath(os.path.join(r, f), root): open(os.path.join(r, f)).read()\n"
            "         for r, _, fs in os.walk(root) for f in fs}\n"
            "print(json.dumps(files))\n"
        )
    )
    assert set(listing) >= TERMS_AND_LICENCES
    assert listing["gemma/NOTICE"].startswith(
        "Gemma is provided under and subject to the Gemma Terms of Use found at gemma.ai/resources/terms\n"
    )
    for name in ("gemma/TERMS_OF_USE.md", "gemma/PROHIBITED_USE_POLICY.md"):
        assert listing[name].startswith("> Copied word for word from <https://gemma.ai/resources/"), name
    assert "https://gemma.ai/resources/terms/" in listing["gemma/NOTICE"]
    assert listing["dbip/NOTICE"].startswith("IP Geolocation by DB-IP: https://db-ip.com\n")
    assert "https://creativecommons.org/licenses/by/4.0/" in listing["dbip/NOTICE"]


def test_the_image_holds_the_list_of_the_places_served_unchanged_and_read_only():
    found = json.loads(
        python_in_image(
            "import hashlib, json, os\n"
            "root = '/srv/rfc-qa/countries'\n"
            "files = {}\n"
            "for name in os.listdir(root):\n"
            "    path = os.path.join(root, name)\n"
            "    st = os.stat(path)\n"
            "    files[name] = {'sha256': hashlib.sha256(open(path, 'rb').read()).hexdigest(),\n"
            "                   'mode': oct(st.st_mode & 0o777), 'uid': st.st_uid}\n"
            "print(json.dumps({'files': files, 'writable': os.access(root, os.W_OK)}))\n"
        )
    )
    countries = SERVED_RANGES.parent
    assert set(found["files"]) == {"served-ranges.txt.gz", "README.md"}
    for name, file in found["files"].items():
        assert file["sha256"] == hashlib.sha256((countries / name).read_bytes()).hexdigest(), name
    assert {(f["mode"], f["uid"]) for f in found["files"].values()} == {("0o444", 0)}
    assert not found["writable"]


# The fixture image's RFC files: the test fixtures that docker/fixture-index.sh saves as rfcN.txt.
FIXTURE_RFCS = {793: "early.txt", 1122: "hierarchical.txt", 2616: "paginated.txt", 9110: "unpaginated.txt"}


def test_the_rfc_folder_holds_each_rfc_of_the_index_unchanged_and_read_only():
    found = json.loads(
        python_in_image(
            "import json, os, sqlite3\n"
            "root = '/usr/share/doc/rfc-qa/rfcs'\n"
            "db = sqlite3.connect('file:/srv/rfc-qa/data/index.db?mode=ro', uri=True)\n"
            "files = {}\n"
            "for name in os.listdir(root):\n"
            "    st = os.stat(os.path.join(root, name))\n"
            "    files[name] = {'text': open(os.path.join(root, name), 'rb').read().decode('latin-1'),\n"
            "                   'mode': oct(st.st_mode & 0o777), 'uid': st.st_uid}\n"
            "print(json.dumps({\n"
            "    'indexed': sorted(r[0] for r in db.execute('SELECT DISTINCT rfc_number FROM chunks')),\n"
            "    'files': files,\n"
            "    'writable': os.access(root, os.W_OK),\n"
            "}))\n"
        )
    )
    assert found["indexed"] == sorted(FIXTURE_RFCS)
    assert set(found["files"]) == {"README.md"} | {f"rfc{n}.txt" for n in FIXTURE_RFCS}
    fixtures = Path(REPO_ROOT) / "tests" / "ingestion" / "fixtures"
    for number, fixture in FIXTURE_RFCS.items():
        shipped = found["files"][f"rfc{number}.txt"]["text"].encode("latin-1")
        assert shipped == (fixtures / fixture).read_bytes(), number
    assert {(f["mode"], f["uid"]) for f in found["files"].values()} == {("0o444", 0)}
    assert not found["writable"]
    readme = found["files"]["README.md"]["text"]
    assert "credited to the IETF" in readme
    assert "Each RFC stays under the copyright notice it carries" in readme


def test_the_licences_that_came_with_the_parts_are_all_there():
    missing = json.loads(
        python_in_image(
            "import json, os, sys\n"
            "from importlib import metadata\n"
            "missing = []\n"
            "for dist in metadata.distributions():\n"
            "    for path in dist.files or []:\n"
            "        if any(k in path.name.lower() for k in ('licen', 'copying', 'notice', 'authors')):\n"
            "            if not os.path.isfile(path.locate()):\n"
            "                missing.append(str(path.locate()))\n"
            "ollama = set(os.listdir('/usr/local/lib/ollama'))\n"
            "missing += sorted(set(sys.argv[1].split(',')) - ollama)\n"
            "print(json.dumps(missing))\n",
            ",".join(sorted(OLLAMA_LICENCES)),
        )
    )
    assert missing == []


def test_the_base_images_copyright_files_are_kept():
    base = re.search(r"^FROM (python:\S+) AS base$", (Path(REPO_ROOT) / "Dockerfile").read_text(), re.M)
    assert base, "the Dockerfile's base stage isn't FROM the Python image"
    listing = "import glob; print('\\n'.join(sorted(glob.glob('/usr/share/doc/*/copyright'))))"
    expected = docker(
        "run", "--rm", "--network", "none", "--platform", "linux/amd64", base[1], "python3", "-c", listing
    ).stdout.split()
    assert expected
    assert set(expected) <= set(python_in_image(listing).split())


def test_ollamas_copy_of_libgomp_is_left_out_and_a_question_still_embeds(network, running):
    found = python_in_image(
        "import glob; print('\\n'.join(glob.glob('/usr/local/lib/ollama/**/*gomp*', recursive=True)))"
    ).split()
    assert found == []
    # An answer with sources needs the question embedded.
    body = ask(network, running)["body"]
    assert isinstance(body, dict)
    assert body["citations"], body


def test_each_compiled_in_notice_is_in_the_image_at_its_recorded_hash():
    readme = (LICENCES / "README.md").read_text()
    rows = LISTED.findall(readme.split("## What's compiled in", 1)[1])
    files = [str(p.relative_to(LICENCES)).removesuffix(".gz") for p in LICENCES.rglob("*") if p.is_file()]
    # From the folder and not the table, since a row that doesn't parse, or is gone, can't report itself.
    expected = sorted(name for name in files if name not in TERMS_AND_LICENCES | {"README.md"})
    assert sorted(name for name, _ in rows) == expected, "each file needs one row ending in its SHA-256"
    listed = dict(rows)
    # Read as the image's own user, so this is also that they're readable.
    found = json.loads(
        python_in_image(
            "import hashlib, json, os, sys\n"
            "paths = {n: os.path.join('/usr/share/licenses/rfc-qa', n) for n in sys.argv[1:]}\n"
            "print(json.dumps({n: hashlib.sha256(open(p, 'rb').read()).hexdigest()\n"
            "                  for n, p in paths.items() if os.path.isfile(p)}))\n",
            *listed,
        )
    )
    assert found == listed


def test_ollamas_go_modules_are_the_ones_whose_notices_were_reviewed():
    found = python_in_image(
        "data = open('/usr/local/bin/ollama', 'rb').read()\n"
        "start = data.index(b'path\\tgithub.com/ollama/ollama\\n')\n"
        "for line in data[start:data.index(b'build\\t', start)].decode().splitlines():\n"
        "    if line.startswith(('dep\\t', '=>')):\n"
        "        print(' '.join(line.split('\\t')[1:4]))\n"
    ).splitlines()
    recorded = (LICENCES / "ollama" / "go-modules.txt").read_text().splitlines()
    assert found == recorded, sorted(set(found) ^ set(recorded))


@pytest.fixture(scope="module")
def rust_in_image() -> dict[str, object]:
    return rust_notices.read_image(IMAGE)


def test_the_rust_crates_are_the_ones_whose_notices_ship(rust_in_image):
    found = {(c.name, c.version, c.sha256) for c in rust_notices.required_crates(rust_in_image["sboms"])}
    recorded = json.loads((LICENCES / "rust" / "crates.json").read_text())["crates"]
    expected = {(c["name"], c["version"], c["sha256"]) for c in recorded}
    assert found == expected, sorted(found ^ expected)


def test_the_rust_toolchains_are_the_ones_whose_notices_ship(rust_in_image):
    found = {(t.version, t.commit) for t in rust_notices.toolchains(rust_in_image["modules"])}
    recorded = json.loads((LICENCES / "rust" / "crates.json").read_text())["toolchains"]
    expected = {(t["version"], t["commit"]) for t in recorded}
    assert found == expected, sorted(found ^ expected)


# What the header review read: CPython, the packages with native code, and Ollama's binary and its Go.
PARTS = r"""
import hashlib, platform, re
from importlib import metadata

print("cpython", platform.python_version())
with open("/usr/local/bin/ollama", "rb") as file:
    data = file.read()
start = data.index(b"\xff Go buildinf:") + 32
print("go", data[start + 1 : start + 1 + data[start]].decode())
print("ollama sha256:" + hashlib.sha256(data).hexdigest())
packages = set()
for dist in metadata.distributions():
    if any(re.search(r"\.so(\.[0-9.]+)?$", path.name) for path in dist.files or []):
        packages.add(re.sub(r"[-_.]+", "-", dist.metadata["Name"]).lower() + " " + dist.version)
print("\n".join(sorted(packages)))
"""


def test_the_compiled_in_parts_are_the_ones_the_header_review_read():
    found = python_in_image(PARTS).splitlines()
    recorded = (LICENCES / "reviewed-parts.txt").read_text().splitlines()
    assert found == recorded, sorted(set(found) ^ set(recorded))
