"""The container's supervisor: what it gives Ollama, how it reads the CPU limit and filters Ollama's log,
and, with stand-in processes, the order it starts them in and how it stops and fails."""

import contextlib
import io
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from rfc_qa.chunk import Chunk
from scripts import container_entrypoint as entrypoint
from tests.conftest import REPO_ROOT, build_vector_index
from tests.fake_ollama import FAKE_DIGEST

STANDINS = [sys.executable, "-m", "tests.scripts.container_standins"]

# --- Ollama's environment ----------------------------------------------------------------------------


def test_ollama_gets_only_the_allowlisted_variables_and_its_settings():
    environ = {
        "PATH": "/usr/bin",
        "HOME": "/home/rfc",
        "OLLAMA_MODELS": "/models",
        "ANTHROPIC_API_KEY": "sk-secret",
        "ANTHROPIC_BASE_URL": "http://fake",
        "OLLAMA_DEBUG": "1",
    }
    env = entrypoint.ollama_environment(environ, "127.0.0.1:11434", None)
    assert env == {
        "PATH": "/usr/bin",
        "HOME": "/home/rfc",
        "OLLAMA_MODELS": "/models",
        "OLLAMA_HOST": "127.0.0.1:11434",
        "OLLAMA_KEEP_ALIVE": "-1",
        "OLLAMA_NO_CLOUD": "1",
        "OLLAMA_NOPRUNE": "1",
    }


def test_ollama_gets_the_thread_count_when_there_is_one():
    env = entrypoint.ollama_environment({}, "127.0.0.1:11434", 2)
    assert env[entrypoint.THREADS_ENV] == "2"


# --- The CPU limit -----------------------------------------------------------------------------------


def write_cgroup(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="ascii")
    return root


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"cpu.max": "150000 100000"}, 1.5),
        ({"cpu.max": "200000 100000"}, 2.0),
        ({"cpu.max": "max 100000"}, None),
        ({"cpu/cpu.cfs_quota_us": "50000", "cpu/cpu.cfs_period_us": "100000"}, 0.5),
        ({"cpu,cpuacct/cpu.cfs_quota_us": "300000", "cpu,cpuacct/cpu.cfs_period_us": "100000"}, 3.0),
        ({"cpu/cpu.cfs_quota_us": "-1", "cpu/cpu.cfs_period_us": "100000"}, None),
        ({}, None),
        ({"cpu.max": "nonsense"}, None),
    ],
    ids=["v2", "v2-whole", "v2-none", "v1", "v1-joined", "v1-none", "no-cgroup", "v2-garbled"],
)
def test_reads_the_cgroup_quota(tmp_path, files, expected):
    assert entrypoint.cgroup_quota(write_cgroup(tmp_path, files)) == expected


def test_an_unreadable_quota_counts_as_none(tmp_path):
    (tmp_path / "cpu.max").mkdir()  # reading a directory fails
    assert entrypoint.cgroup_quota(tmp_path) is None


@pytest.mark.parametrize(
    ("cpus", "quota", "expected"),
    [
        (range(32), None, 32),  # no limit
        (range(1), None, 1),  # pinned to one core
        ([3, 7], None, 2),  # pinned to two cores
        (range(32), 1.5, 2),  # a quota rounded up
        (range(32), 0.2, 1),  # never below one
        ([0, 1], 4.0, 2),  # the fewer of the two
        (range(8), 2.0, 2),
    ],
)
def test_the_cpu_limit_is_the_lower_of_affinity_and_quota(cpus, quota, expected):
    assert entrypoint.cpu_limit(affinity=lambda: cpus, quota=lambda: quota) == expected


@pytest.mark.parametrize(
    ("limit", "machine", "expected"),
    [(2, 32, 2), (1, 32, 1), (32, 32, None), (8, None, 8)],
)
def test_threads_are_set_only_below_the_machines_cpus(limit, machine, expected):
    assert entrypoint.thread_count(limit, machine) == expected


def test_reads_this_machines_limit_without_failing():
    assert entrypoint.cpu_limit() >= 1


# --- Ollama's log ------------------------------------------------------------------------------------

KEPT = [
    'time=2026-12-16T10:00:00Z level=WARN source=server.go msg="something odd"',
    'time=2026-12-16T10:00:00Z level=ERROR source=sched.go msg="runner failed"',
    "Error: listen tcp 127.0.0.1:11434: bind: address already in use",
    "panic: runtime error: index out of range",
    "fatal error: out of memory",
    "/src/ggml.c:123: GGML_ASSERT(n > 0) failed",
    "load_backend: threadpool init, n_threads = 2",
]
DROPPED = [
    'time=2026-12-16T10:00:00Z level=INFO source=routes.go msg="Listening on 127.0.0.1:11434"',
    "llama_model_loader: - kv   0: general.architecture str = gemma3",
    '[GIN] 2026/12/16 - 10:00:00 | 200 | 50ms | 127.0.0.1 | POST "/api/embed"',
    "",
]


@pytest.mark.parametrize("line", KEPT)
def test_keeps_warnings_errors_and_the_thread_count(line):
    assert entrypoint.keeps_line(line)


@pytest.mark.parametrize("line", DROPPED)
def test_drops_everything_else(line):
    assert not entrypoint.keeps_line(line)


def test_the_log_passes_on_kept_lines_and_remembers_the_last_twenty():
    lines = [f"line {n}" for n in range(30)] + KEPT[:1]
    output = io.StringIO()
    log = entrypoint.OllamaLog(io.BytesIO("".join(f"{line}\n" for line in lines).encode()), output)
    tail = log.tail()
    assert output.getvalue() == KEPT[0] + "\n"
    assert tail == lines[-20:]


def test_the_log_survives_bytes_that_arent_utf8():
    output = io.StringIO()
    log = entrypoint.OllamaLog(io.BytesIO(b"level=ERROR \xff\n"), output)
    assert log.tail() == ["level=ERROR �"]


# --- The supervisor, with stand-in processes ---------------------------------------------------------


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Run:
    """One supervisor process, with stand-ins configured as given, recording into ``record``."""

    def __init__(self, tmp_path, *, ollama=None, server=None, env=None, **settings):
        self.record = tmp_path / "record"
        self.record.mkdir()
        index = build_vector_index(
            [Chunk("c1", 793, "TCP", "tcp", "3.5", "Establishing a connection", "The three-way handshake.")],
            tmp_path / "index.db",
        )
        ollama_config = {"record": str(self.record), "digest": FAKE_DIGEST, **(ollama or {})}
        server_config = {"record": str(self.record), **(server or {})}
        config = {
            "index_path": index,
            "ollama_command": [*STANDINS, "ollama", json.dumps(ollama_config)],
            "server_command": [*STANDINS, "server", json.dumps(server_config)],
            "ollama_url": f"http://127.0.0.1:{free_port()}",
            "startup_timeout": 10.0,
            "stop_timeout": 5.0,
            "ollama_stop_timeout": 5.0,
            "cgroup_root": str(tmp_path / "no-cgroup"),
            **settings,
        }
        environ = {**os.environ, **(env or {})}
        self.process = subprocess.Popen(
            [*STANDINS, "supervise", json.dumps(config)],
            cwd=REPO_ROOT,
            env=environ,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            # Its own process group, so that a test's cleanup can kill the stand-ins with it.
            start_new_session=True,
        )

    def has(self, name):
        return (self.record / name).exists()

    def read(self, name):
        return json.loads((self.record / name).read_text(encoding="utf-8"))

    def wait_until(self, name, seconds=15.0):
        deadline = time.monotonic() + seconds
        while not self.has(name):
            if self.process.poll() is not None:
                raise AssertionError(f"exited {self.process.returncode} before {name}: {self.stderr()}")
            if time.monotonic() > deadline:
                raise AssertionError(f"no {name} after {seconds} seconds")
            time.sleep(0.05)

    def signal(self, signum=signal.SIGTERM):
        self.process.send_signal(signum)

    def finish(self, seconds=20.0):
        """Wait for the supervisor to exit, and return its status."""
        try:
            self._out, self._err = self.process.communicate(timeout=seconds)
        except subprocess.TimeoutExpired:
            os.killpg(self.process.pid, signal.SIGKILL)
            self._out, self._err = self.process.communicate(timeout=10)
            raise AssertionError(f"the supervisor didn't exit: {self._err}") from None
        return self.process.returncode

    def stderr(self):
        if self.process.poll() is not None and not hasattr(self, "_err"):
            self._out, self._err = self.process.communicate()
        return getattr(self, "_err", "")


@pytest.fixture
def run(tmp_path):
    runs = []

    def start(**kwargs):
        runs.append(Run(tmp_path, **kwargs))
        return runs[-1]

    yield start
    for each in runs:
        # The stand-ins too, which hold its output open.
        with contextlib.suppress(ProcessLookupError):
            os.killpg(each.process.pid, signal.SIGKILL)
        if not hasattr(each, "_err"):
            each.process.communicate(timeout=10)


def test_starts_ollama_loads_the_model_then_starts_the_server(run):
    supervisor = run(env={"ANTHROPIC_API_KEY": "sk-test-key"})
    supervisor.wait_until("server-saw.json")
    assert supervisor.read("server-saw.json") == ["/api/tags", "/api/embed"]
    supervisor.signal()
    assert supervisor.finish() == 0


def test_the_key_reaches_the_server_and_not_ollama(run):
    supervisor = run(env={"ANTHROPIC_API_KEY": "sk-test-key"})
    supervisor.wait_until("server-env.json")
    ollama_env = supervisor.read("ollama-env.json")
    server_env = supervisor.read("server-env.json")
    assert "ANTHROPIC_API_KEY" not in ollama_env
    assert set(ollama_env) <= {
        *entrypoint.OLLAMA_PASSED_ENVIRONMENT,
        "OLLAMA_HOST",
        "OLLAMA_KEEP_ALIVE",
        "OLLAMA_NO_CLOUD",
        "OLLAMA_NOPRUNE",
        entrypoint.THREADS_ENV,
    }
    assert ollama_env["OLLAMA_KEEP_ALIVE"] == "-1"
    assert server_env["ANTHROPIC_API_KEY"] == "sk-test-key"
    assert server_env["OLLAMA_BASE_URL"].startswith("http://127.0.0.1:")
    supervisor.signal()
    assert supervisor.finish() == 0


def test_the_cgroup_quota_sets_ollamas_threads(run, tmp_path):
    write_cgroup(tmp_path / "cgroup", {"cpu.max": "100000 100000"})
    supervisor = run(cgroup_root=str(tmp_path / "cgroup"))
    supervisor.wait_until("server-env.json")
    expected = None if os.cpu_count() == 1 else "1"
    assert supervisor.read("ollama-env.json").get(entrypoint.THREADS_ENV) == expected
    supervisor.signal()
    assert supervisor.finish() == 0


def test_a_digest_mismatch_fails_without_serving(run):
    supervisor = run(ollama={"digest": "other0digest"})
    assert supervisor.finish() == 1
    assert "the image's weights don't match its index" in supervisor.stderr()
    assert not supervisor.has("server-env.json")
    assert supervisor.has("ollama-stopped")


def test_a_missing_index_fails_before_starting_anything(run, tmp_path):
    supervisor = run(index_path=str(tmp_path / "missing.db"))
    assert supervisor.finish() == 1
    assert "can't read the index" in supervisor.stderr()
    assert not supervisor.has("ollama-env.json")


def test_ollama_not_ready_in_time_fails_and_shows_its_last_lines(run):
    lines = [f"starting step {n}" for n in range(25)]
    supervisor = run(ollama={"never_listen": True, "log": lines}, startup_timeout=1.0)
    assert supervisor.finish() == 1
    err = supervisor.stderr()
    assert "wasn't ready within 1 seconds" in err
    # The filter hid them as they came; the failure shows the last 20.
    assert "starting step 4\n" not in err
    assert "starting step 5\n" in err
    assert "starting step 24\n" in err
    assert not supervisor.has("server-env.json")
    assert supervisor.has("ollama-stopped")


def test_ollama_exiting_during_startup_fails_at_once(run):
    supervisor = run(ollama={"exit_at_once": 1, "log": ["Error: no models directory"]}, startup_timeout=30.0)
    started = time.monotonic()
    assert supervisor.finish() == 1
    assert time.monotonic() - started < 10
    assert "Ollama exited with status 1" in supervisor.stderr()


def test_only_kept_lines_of_ollama_reach_the_log(run):
    supervisor = run(
        ollama={"log": ["noise one", "load_backend: threadpool init, n_threads = 2", "noise two"]}
    )
    supervisor.wait_until("server-env.json")
    supervisor.signal()
    assert supervisor.finish() == 0
    err = supervisor.stderr()
    assert "threadpool init, n_threads = 2" in err
    assert "noise" not in err
    assert "ollama standing in" not in supervisor._out + err  # standard output is discarded


def test_stop_during_startup_stops_ollama_and_exits_0(run):
    supervisor = run(ollama={"never_listen": True}, startup_timeout=30.0)
    supervisor.wait_until("ollama-env.json")
    supervisor.signal()
    assert supervisor.finish(10) == 0
    assert supervisor.has("ollama-stopped")
    assert not supervisor.has("server-env.json")


def test_stop_during_the_first_embedding_exits_0_at_once(run):
    supervisor = run(ollama={"embed_delay": 20}, startup_timeout=30.0)
    supervisor.wait_until("ollama-requests")
    time.sleep(0.3)
    supervisor.signal(signal.SIGINT)
    assert supervisor.finish(10) == 0
    assert not supervisor.has("server-env.json")


def test_stop_lets_the_server_finish_a_question(run):
    supervisor = run(server={"finish_seconds": 1.0})
    supervisor.wait_until("server-env.json")
    supervisor.signal()
    assert supervisor.finish() == 0
    assert supervisor.has("server-finished")
    assert supervisor.has("ollama-stopped")


def test_a_server_still_running_after_the_limit_is_killed_and_exits_nonzero(run):
    supervisor = run(server={"finish_seconds": None}, stop_timeout=1.0)
    supervisor.wait_until("server-env.json")
    supervisor.signal()
    started = time.monotonic()
    assert supervisor.finish() == 1
    assert 1.0 <= time.monotonic() - started < 8
    assert "still running after 1 seconds, killing it" in supervisor.stderr()
    assert supervisor.has("server-term")
    assert supervisor.has("ollama-stopped")


def test_ollama_dying_stops_the_server_and_shows_its_last_lines(run):
    supervisor = run(ollama={"die_after": 1.5, "log_after_listen": ["level=INFO loaded"]})
    supervisor.wait_until("server-env.json")
    assert supervisor.finish() == 1
    err = supervisor.stderr()
    assert "Ollama exited by itself with status 2" in err
    assert "level=INFO loaded" in err  # from the tail, not passed on as it came
    assert supervisor.has("server-term")


def test_the_server_dying_stops_ollama(run):
    supervisor = run(server={"die_after": 0.5})
    assert supervisor.finish() == 1
    assert "the server exited by itself with status 3" in supervisor.stderr()
    assert supervisor.has("ollama-stopped")


def zombie_children(pid):
    zombies = []
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = stat.read_text().rsplit(")", 1)[1].split()
        except OSError:
            continue
        if fields[0] == "Z" and int(fields[1]) == pid:
            zombies.append(stat.parent.name)
    return zombies


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc and needs a subreaper")
def test_orphans_are_reaped(run):
    supervisor = run(server={"orphan": True})
    supervisor.wait_until("orphan-parent.json")
    assert supervisor.read("orphan-parent.json") == supervisor.process.pid
    time.sleep(0.5)  # the orphan has ended, and is a zombie unless reaped
    assert zombie_children(supervisor.process.pid) == []
    supervisor.signal()
    assert supervisor.finish() == 0


@pytest.fixture
def own_signal_handlers(monkeypatch):
    """Let a test run the supervisor in this process: no subreaper, and the handlers put back after."""
    monkeypatch.setattr(entrypoint, "become_subreaper", lambda: None)
    saved = {signum: signal.getsignal(signum) for signum in (signal.SIGTERM, signal.SIGINT)}
    yield
    for signum, handler in saved.items():
        signal.signal(signum, handler)


def test_stop_while_reading_the_index_exits_0_without_starting_anything(
    monkeypatch, tmp_path, own_signal_handlers
):
    def stopped_while_reading(path):
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(1)  # the handler runs here, as a stop during a slow read would
        raise AssertionError("the stop didn't interrupt the read")

    monkeypatch.setattr(entrypoint, "index_embedding", stopped_while_reading)
    marker = tmp_path / "started"
    settings = entrypoint.Settings(
        index_path=str(tmp_path / "index.db"),
        ollama_command=["touch", str(marker)],
        server_command=["touch", str(marker)],
    )
    assert entrypoint.supervise(settings, environ={}) == 0
    assert not marker.exists()


def test_the_server_runs_without_the_apis_pages_and_logs_no_question():
    command = entrypoint.server_command()
    assert "--no-docs" in command
    assert "--log-questions" not in command


GUARDS = ["--behind-proxy", "--region-list", "/srv/rfc-qa/countries/served-ranges.txt.gz", "--visitor-limits"]


def test_public_turns_on_every_guard_with_the_images_list():
    assert entrypoint.is_public({"RFC_QA_PUBLIC": "1"}) is True
    command = entrypoint.server_command(public=True)
    assert command[-len(GUARDS) :] == GUARDS
    assert command[: -len(GUARDS)] == entrypoint.server_command()


@pytest.mark.parametrize(
    "environ", [{}, {"RFC_QA_PUBLIC": ""}, {"RFC_QA_PUBLIC": "0"}], ids=["unset", "empty", "0"]
)
def test_no_guard_without_the_switch(environ):
    assert entrypoint.is_public(environ) is False
    command = entrypoint.server_command()
    assert not set(GUARDS) & set(command)


@pytest.mark.parametrize("value", ["true", "yes", "2", " 1", "1 ", "on"])
def test_any_other_value_stops_the_container_before_ollama(monkeypatch, capsys, value):
    def started(*args, **kwargs):
        raise AssertionError("nothing may start")

    monkeypatch.setattr(entrypoint, "supervise", started)
    monkeypatch.setattr(subprocess, "Popen", started)
    assert entrypoint.main({"RFC_QA_PUBLIC": value}) == 2
    err = capsys.readouterr().err
    assert "RFC_QA_PUBLIC" in err
    assert repr(value) in err


@pytest.mark.parametrize(("value", "guarded"), [("1", True), ("0", False)])
def test_main_passes_the_switch_on(monkeypatch, value, guarded):
    seen = {}

    def supervise(settings, environ=None):
        seen["command"] = list(settings.server_command)
        return 0

    monkeypatch.setattr(entrypoint, "supervise", supervise)
    assert entrypoint.main({"RFC_QA_PUBLIC": value}) == 0
    assert ("--visitor-limits" in seen["command"]) is guarded
