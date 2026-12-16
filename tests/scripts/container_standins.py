"""Stand-ins for Ollama and the server, and a runner for the supervisor, each run as its own process by
``test_container_entrypoint.py``.

Usage: python -m tests.scripts.container_standins (ollama | server | supervise) CONFIG_JSON

Each records what happened in the directory its configuration names, so that a test can read it after.

- ``ollama`` serves the fake Ollama on ``OLLAMA_HOST``, after writing its environment and some error
  lines, and appends each request's path to ``ollama-requests``. It writes ``ollama-stopped`` on SIGTERM.
- ``server`` writes its environment and the requests Ollama had when it started, then waits. On SIGTERM
  it exits as uvicorn does, re-raising the signal, after ``finish_seconds`` or never.
- ``supervise`` runs the supervisor with the settings given.
"""

import http.server
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

from tests.fake_ollama import EMBEDDING_MODEL, FakeOllama


def _write(directory: Path, name: str, data: Any) -> None:
    (directory / name).write_text(json.dumps(data), encoding="utf-8")


def ollama(config: dict[str, Any]) -> None:
    record = Path(config["record"])
    _write(record, "ollama-env.json", dict(os.environ))

    def stopped(signum: int, frame: object) -> None:
        (record / "ollama-stopped").touch()
        sys.exit(0)

    signal.signal(signal.SIGTERM, stopped)
    for line in config.get("log", []):
        print(line, file=sys.stderr, flush=True)
    print("ollama standing in", file=sys.stdout, flush=True)
    if config.get("exit_at_once") is not None:
        sys.exit(config["exit_at_once"])
    time.sleep(config.get("listen_after", 0))
    if config.get("never_listen"):
        while True:
            time.sleep(1)

    fake = FakeOllama()
    fake.models = {EMBEDDING_MODEL: config["digest"]}
    embed_delay = config.get("embed_delay", 0)
    requests_log = record / "ollama-requests"

    class Handler(http.server.BaseHTTPRequestHandler):
        def _reply(self, body: dict[str, object] | None) -> None:
            with requests_log.open("a", encoding="utf-8") as log:
                log.write(self.path + "\n")
            if self.path == "/api/embed":
                time.sleep(embed_delay)
            status, payload = fake.handle(self.path, body)
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            self._reply(None)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            self._reply(json.loads(self.rfile.read(length) or b"{}"))

        def log_message(self, format: str, *args: object) -> None:
            pass

    host, _, port = os.environ["OLLAMA_HOST"].rpartition(":")
    server = http.server.ThreadingHTTPServer((host, int(port)), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for line in config.get("log_after_listen", []):
        print(line, file=sys.stderr, flush=True)
    died = config.get("die_after")
    if died is not None:
        time.sleep(died)
        print("Error: the stand-in died", file=sys.stderr, flush=True)
        os._exit(2)
    while True:
        time.sleep(1)


def server(config: dict[str, Any]) -> None:
    record = Path(config["record"])
    requests_log = record / "ollama-requests"
    seen = requests_log.read_text(encoding="utf-8").split() if requests_log.exists() else []
    _write(record, "server-env.json", dict(os.environ))
    _write(record, "server-saw.json", seen)

    def on_term(signum: int, frame: object) -> None:
        (record / "server-term").touch()
        finish = config.get("finish_seconds", 0)
        if finish is None:
            return  # ignores the stop
        time.sleep(finish)
        (record / "server-finished").touch()
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGTERM)

    signal.signal(signal.SIGTERM, on_term)
    if config.get("orphan"):
        # A child that leaves a grandchild behind, which then outlives it: the supervisor must reap it.
        # It records its parent once orphaned, which is the supervisor if it's a subreaper.
        middle = os.fork()
        if middle == 0:
            if os.fork() == 0:
                time.sleep(0.3)
                _write(record, "orphan-parent.json", os.getppid())
                os._exit(0)
            os._exit(0)
        os.waitpid(middle, 0)
    died = config.get("die_after")
    if died is not None:
        time.sleep(died)
        os._exit(3)
    while True:
        time.sleep(1)


def supervise(config: dict[str, Any]) -> int:
    from scripts.container_entrypoint import Settings, supervise

    settings = Settings(
        index_path=config["index_path"],
        ollama_command=config["ollama_command"],
        server_command=config["server_command"],
        ollama_url=config["ollama_url"],
        startup_timeout=config["startup_timeout"],
        stop_timeout=config["stop_timeout"],
        ollama_stop_timeout=config["ollama_stop_timeout"],
        cgroup_root=Path(config["cgroup_root"]),
    )
    return supervise(settings)


if __name__ == "__main__":
    mode, raw = sys.argv[1], json.loads(sys.argv[2])
    if mode == "ollama":
        ollama(raw)
    elif mode == "server":
        server(raw)
    else:
        sys.exit(supervise(raw))
