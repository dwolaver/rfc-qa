"""The container's entry point: start Ollama, load the model, serve, and stop both cleanly.

Usage: python -m scripts.container_entrypoint

It runs as the container's PID 1, so it reaps every child, including orphans that end up with it.

1. Read how the index was embedded, so that a bad index stops the container before anything starts.
2. Start Ollama on ``127.0.0.1`` with an environment built from an allowlist, so it never gets the
   answer model's key, with its model kept loaded, its cloud features off, and as many threads as the
   container's CPU limit when there is one. Its standard output is discarded, and of its standard
   error only warnings, errors and the thread count are passed on.
3. Wait for Ollama, check that it reports the digest the index records, and embed once with the
   index's settings, as a question is embedded.
4. Start ``rfc-serve`` on port 8000 with the page and the index, and answers without the RFCs off.
   With ``RFC_QA_PUBLIC=1`` it also turns on every visitor guard: the address from Cloud Run's entry,
   the image's list of the places served, and the limits on each visitor. Any value but ``1``, ``0``
   or empty stops the container before anything starts.
5. On SIGTERM or SIGINT, ask the server to stop, kill it if it's still running after the stop
   timeout, then stop Ollama. The exit status is 0 unless the server had to be killed.
6. If either process ends by itself, stop the other and exit 1. If Ollama fails, its last lines of
   error output are printed, since the filter may have hidden why.
"""

import collections
import contextlib
import ctypes
import math
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType
from typing import IO

from rfc_qa import embedding
from rfc_qa.embedding import EmbeddingService
from rfc_qa.errors import RfcQaError
from rfc_qa.retrieval.retriever import index_embedding

# Where the image keeps the page and the index.
WEB_DIR = "/srv/rfc-qa/web"
DATA_DIR = "/srv/rfc-qa/data"
INDEX_PATH = f"{DATA_DIR}/index.db"
SERVER_PORT = 8000
# The list of the places served, which the image copies from docker/countries/.
REGION_LIST = "/srv/rfc-qa/countries/served-ranges.txt.gz"
# The switch that turns on every visitor guard, for a service open to anyone.
PUBLIC_ENV = "RFC_QA_PUBLIC"
OLLAMA_URL = "http://127.0.0.1:11434"

# Seconds to wait for Ollama to answer, report the digest and embed once.
STARTUP_TIMEOUT = 60.0
# Seconds the server has to finish the questions in flight after a stop. A question's deadline is 30.
STOP_TIMEOUT = 35.0
# Seconds Ollama has to exit after SIGTERM before it's killed.
OLLAMA_STOP_TIMEOUT = 10.0
# Seconds between checks of the children and of a stop.
POLL_SECONDS = 0.1

# The only variables Ollama gets from the container's environment. Everything else it needs is set
# below, so a key given to the container never reaches it.
OLLAMA_PASSED_ENVIRONMENT = ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "OLLAMA_MODELS")
# llama-server's thread setting, which Ollama passes on to its runner. It isn't one of Ollama's options.
THREADS_ENV = "LLAMA_ARG_THREADS"

# Lines of Ollama's standard error kept, and printed if it fails.
LOG_TAIL_LINES = 20
# Ollama's lines that are passed on: warnings, errors, and the runner's thread count.
_KEPT_FRAGMENTS = ("level=WARN", "level=ERROR", "GGML_ASSERT", "threadpool init, n_threads")
_KEPT_PREFIXES = ("Error:", "panic:", "fatal error:")

# What the first embedding embeds after the index's question prefix.
WARM_UP_QUESTION = "How does a TCP connection start?"

CGROUP_ROOT = Path("/sys/fs/cgroup")


def is_public(environ: Mapping[str, str]) -> bool:
    """Whether ``RFC_QA_PUBLIC`` turns the visitor guards on: ``1`` does; unset, empty or ``0``
    doesn't. Raises ``ValueError`` for anything else, so that a value such as ``true`` stops the
    container rather than leave a public service unguarded."""
    value = environ.get(PUBLIC_ENV, "")
    if value in ("", "0"):
        return False
    if value == "1":
        return True
    raise ValueError(f"{PUBLIC_ENV} must be 1 to turn on the visitor guards, or 0 or empty, got {value!r}")


def server_command(web_dir: str = WEB_DIR, data_dir: str = DATA_DIR, public: bool = False) -> list[str]:
    """The server: on every address in the container, with the page, and with the API's pages and
    answers without the RFCs off, and when ``public`` with every visitor guard on. It never passes
    --log-questions, so no question's text is logged."""
    guards = ["--behind-proxy", "--region-list", REGION_LIST, "--visitor-limits"] if public else []
    return [
        "rfc-serve",
        "--host",
        "0.0.0.0",
        "--port",
        str(SERVER_PORT),
        "--web-dir",
        web_dir,
        "--data-dir",
        data_dir,
        "--memory-answers",
        "0",
        "--no-docs",
        *guards,
    ]


@dataclass(frozen=True)
class Settings:
    """What the supervisor starts and how long it waits. Tests give stand-in commands and shorter waits."""

    index_path: str = INDEX_PATH
    ollama_command: Sequence[str] = ("ollama", "serve")
    server_command: Sequence[str] = field(default_factory=server_command)
    ollama_url: str = OLLAMA_URL
    startup_timeout: float = STARTUP_TIMEOUT
    stop_timeout: float = STOP_TIMEOUT
    ollama_stop_timeout: float = OLLAMA_STOP_TIMEOUT
    cgroup_root: Path = CGROUP_ROOT


# --- The CPU limit -----------------------------------------------------------------------------------


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None


def cgroup_quota(root: Path = CGROUP_ROOT) -> float | None:
    """The cgroup's CPU quota in CPUs, from cgroup v2's ``cpu.max`` or v1's quota and period, or
    ``None`` when there's no quota or it can't be read."""
    v2 = _read(root / "cpu.max")
    if v2 is not None:
        quota, _, period = v2.partition(" ")
        return _ratio(quota, period or "100000")
    for folder in ("cpu", "cpu,cpuacct", "cpuacct,cpu"):
        quota_text = _read(root / folder / "cpu.cfs_quota_us")
        period_text = _read(root / folder / "cpu.cfs_period_us")
        if quota_text is not None and period_text is not None:
            return _ratio(quota_text, period_text)
    return None


def _ratio(quota: str, period: str) -> float | None:
    try:
        quota_value, period_value = int(quota), int(period)
    except ValueError:
        return None  # "max", or something unreadable
    if quota_value <= 0 or period_value <= 0:
        return None  # v1 writes -1 for no quota
    return quota_value / period_value


def cpu_limit(
    affinity: Callable[[], Iterable[int]] = lambda: os.sched_getaffinity(0),
    quota: Callable[[], float | None] = cgroup_quota,
) -> int:
    """The CPUs this container may use: the fewer of the CPUs it may run on and its quota rounded up."""
    cpus = len(set(affinity()))
    limit = quota()
    return cpus if limit is None else max(1, min(cpus, math.ceil(limit)))


def thread_count(limit: int, machine_cpus: int | None) -> int | None:
    """The threads Ollama is given: the CPU limit when it's below the machine's CPUs, otherwise ``None``,
    for Ollama's default."""
    return limit if machine_cpus is None or limit < machine_cpus else None


# --- Ollama's environment and log --------------------------------------------------------------------


def ollama_environment(environ: Mapping[str, str], host: str, threads: int | None) -> dict[str, str]:
    """Ollama's environment: the allowlisted variables of ``environ``, then its own settings."""
    env = {name: environ[name] for name in OLLAMA_PASSED_ENVIRONMENT if name in environ}
    env.update(
        OLLAMA_HOST=host,
        OLLAMA_KEEP_ALIVE="-1",
        OLLAMA_NO_CLOUD="1",
        OLLAMA_NOPRUNE="1",
    )
    if threads is not None:
        env[THREADS_ENV] = str(threads)
    return env


def keeps_line(line: str) -> bool:
    """Whether a line of Ollama's standard error is passed on to the container's log."""
    return line.startswith(_KEPT_PREFIXES) or any(fragment in line for fragment in _KEPT_FRAGMENTS)


class OllamaLog:
    """Reads Ollama's standard error as it comes, passes on the lines :func:`keeps_line` keeps, and
    remembers the last :data:`LOG_TAIL_LINES` of all of them."""

    def __init__(self, stream: IO[bytes], output: IO[str]) -> None:
        self._stream = stream
        self._output = output
        self._tail: collections.deque[str] = collections.deque(maxlen=LOG_TAIL_LINES)
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._read, name="ollama-log", daemon=True)
        self._thread.start()

    def _read(self) -> None:
        for raw in self._stream:
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            with self._lock:
                self._tail.append(line)
            if keeps_line(line):
                print(line, file=self._output, flush=True)

    def tail(self, wait: float = 1.0) -> list[str]:
        """The last lines, after waiting up to ``wait`` seconds for the rest of a dead Ollama's output."""
        self._thread.join(wait)
        with self._lock:
            return list(self._tail)


# --- The supervisor ----------------------------------------------------------------------------------


class StopRequested(Exception):
    """Raised by the signal handler while starting, so that a wait or a call to Ollama ends at once."""


class StartupError(Exception):
    """Ollama couldn't be started, checked or loaded, or the server couldn't be started."""


def say(message: str) -> None:
    print(f"container: {message}", file=sys.stderr, flush=True)


def become_subreaper() -> None:
    """Have orphaned descendants handed to this process, so that it reaps them even when it isn't PID 1,
    as under ``docker run --init`` or in a test. Linux only; elsewhere it does nothing."""
    if os.getpid() == 1 or not sys.platform.startswith("linux"):
        return
    pr_set_child_subreaper = 36
    with contextlib.suppress(OSError, AttributeError):
        ctypes.CDLL(None, use_errno=True).prctl(pr_set_child_subreaper, 1, 0, 0, 0)


class Supervisor:
    def __init__(self, settings: Settings, environ: Mapping[str, str]) -> None:
        self.settings = settings
        self.environ = environ
        self.stopping = False
        self.starting = True
        self.ollama: subprocess.Popen[bytes] | None = None
        self.server: subprocess.Popen[bytes] | None = None
        self.ollama_log: OllamaLog | None = None

    # Signals and reaping.

    def on_signal(self, signum: int, frame: FrameType | None) -> None:
        if not self.stopping:
            say(f"{signal.Signals(signum).name} received, stopping")
        self.stopping = True
        if self.starting:
            raise StopRequested

    def reap(self) -> None:
        """Collect every child that has ended, the two it started and any orphan."""
        while True:
            try:
                pid, status = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                return
            if pid == 0:
                return
            code = os.waitstatus_to_exitcode(status)
            for process in (self.ollama, self.server):
                if process is not None and process.pid == pid:
                    # Popen must not wait on it itself: the status has been collected.
                    process.returncode = code

    def ended(self, process: subprocess.Popen[bytes] | None) -> bool:
        return process is not None and process.returncode is not None

    def wait_for(self, process: subprocess.Popen[bytes], seconds: float) -> bool:
        """Wait up to ``seconds`` for ``process`` to end, reaping as it goes. True if it ended."""
        deadline = time.monotonic() + seconds
        while True:
            self.reap()
            if self.ended(process):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(POLL_SECONDS)

    def stop(self, process: subprocess.Popen[bytes] | None, name: str, seconds: float) -> bool:
        """Send SIGTERM, then SIGKILL after ``seconds``. True if it ended without being killed."""
        if process is None or self.ended(process):
            return True
        process.send_signal(signal.SIGTERM)
        if self.wait_for(process, seconds):
            return True
        say(f"{name} still running after {seconds:g} seconds, killing it")
        process.kill()
        self.wait_for(process, OLLAMA_STOP_TIMEOUT)
        return False

    def report_ollama_tail(self) -> None:
        if self.ollama_log is None:
            return
        lines = self.ollama_log.tail()
        say(f"Ollama's last {len(lines)} lines of error output:")
        for line in lines:
            print(line, file=sys.stderr, flush=True)

    # Starting.

    def start_ollama(self) -> None:
        threads = thread_count(
            cpu_limit(quota=lambda: cgroup_quota(self.settings.cgroup_root)), os.cpu_count()
        )
        if threads is None:
            say("Ollama uses its default threads: no CPU limit below the machine's")
        else:
            say(f"Ollama uses {threads} threads, the container's CPU limit")
        host = self.settings.ollama_url.split("://", 1)[-1].rstrip("/")
        self.ollama = subprocess.Popen(
            list(self.settings.ollama_command),
            env=ollama_environment(self.environ, host, threads),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        assert self.ollama.stderr is not None
        self.ollama_log = OllamaLog(self.ollama.stderr, sys.stderr)

    def check_ollama_alive(self) -> None:
        self.reap()
        if self.ended(self.ollama):
            raise StartupError(f"Ollama exited with status {self.ollama.returncode if self.ollama else '?'}")

    def load_model(self, model: str, digest: str, query_prefix: str, max_tokens: int) -> None:
        """Wait for Ollama, check its digest, and embed once, within the startup timeout."""
        deadline = time.monotonic() + self.settings.startup_timeout
        service = EmbeddingService(self.settings.ollama_url, 2.0)
        last_error = "no answer"
        while True:
            self.check_ollama_alive()
            try:
                reported = embedding.model_digest(service, model)
                break
            except RfcQaError as exc:
                last_error = str(exc)
            if time.monotonic() >= deadline:
                raise StartupError(
                    f"Ollama wasn't ready within {self.settings.startup_timeout:g} seconds: {last_error}"
                )
            time.sleep(0.25)
        if reported != digest:
            raise StartupError(
                f"Ollama has {model} digest {reported}, but the index records {digest}: "
                "the image's weights don't match its index"
            )
        remaining = max(1.0, deadline - time.monotonic())
        try:
            embedding.embed(
                EmbeddingService(self.settings.ollama_url, remaining),
                model,
                [query_prefix + WARM_UP_QUESTION],
                max_tokens,
            )
        except RfcQaError as exc:
            self.check_ollama_alive()
            raise StartupError(f"Ollama couldn't embed with {model}: {exc}") from exc
        say(f"Ollama has {model} loaded, digest {digest[:12]}")

    def start_server(self) -> None:
        env = dict(self.environ)
        env["OLLAMA_BASE_URL"] = self.settings.ollama_url
        try:
            self.server = subprocess.Popen(
                list(self.settings.server_command), env=env, stdin=subprocess.DEVNULL
            )
        except OSError as exc:
            raise StartupError(f"the server couldn't start: {exc}") from exc

    # Running.

    def run(self) -> int:
        become_subreaper()
        # Everything from the handlers on is in this block, so that a stop at any point of the startup,
        # reading the index included, ends in a clean exit.
        try:
            signal.signal(signal.SIGTERM, self.on_signal)
            signal.signal(signal.SIGINT, self.on_signal)
            try:
                index = index_embedding(self.settings.index_path)
            except RfcQaError as exc:
                self.starting = False
                say(f"can't read the index: {exc}")
                return 1
            self.start_ollama()
            self.load_model(index.model, index.digest, index.query_prefix, index.max_tokens)
            self.start_server()
            self.starting = False
        except StopRequested:
            self.starting = False
            # The server may have started just before the signal.
            self.stop(self.server, "The server", self.settings.stop_timeout)
            self.stop(self.ollama, "Ollama", self.settings.ollama_stop_timeout)
            say("stopped")
            return 0
        except (StartupError, OSError) as exc:
            self.starting = False
            say(f"startup failed: {exc}")
            # Stopped first, so that its log is complete when its last lines are printed.
            self.stop(self.ollama, "Ollama", self.settings.ollama_stop_timeout)
            self.report_ollama_tail()
            return 1
        return self.serve()

    def serve(self) -> int:
        while not self.stopping:
            self.reap()
            if self.ended(self.ollama):
                assert self.ollama is not None
                say(f"Ollama exited by itself with status {self.ollama.returncode}")
                self.report_ollama_tail()
                self.stop(self.server, "The server", self.settings.stop_timeout)
                return 1
            if self.ended(self.server):
                assert self.server is not None
                say(f"the server exited by itself with status {self.server.returncode}")
                self.stop(self.ollama, "Ollama", self.settings.ollama_stop_timeout)
                return 1
            time.sleep(POLL_SECONDS)
        clean = self.stop(self.server, "The server", self.settings.stop_timeout)
        self.stop(self.ollama, "Ollama", self.settings.ollama_stop_timeout)
        # uvicorn re-raises SIGTERM once it has finished, so -15 after a requested stop is clean too.
        status = self.server.returncode if self.server is not None else 0
        if clean and status in (0, -signal.SIGTERM):
            say("stopped")
            return 0
        say(f"the server ended with status {status}")
        return 1


def supervise(settings: Settings, environ: Mapping[str, str] | None = None) -> int:
    """Run the container until it's stopped or a process dies, and return its exit status."""
    return Supervisor(settings, os.environ if environ is None else environ).run()


def main(environ: Mapping[str, str] | None = None) -> int:
    try:
        public = is_public(os.environ if environ is None else environ)
    except ValueError as exc:
        say(str(exc))
        return 2
    return supervise(Settings(server_command=server_command(public=public)), environ)


if __name__ == "__main__":
    sys.exit(main())
