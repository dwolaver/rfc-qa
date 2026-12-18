"""A provider's HTTP API on loopback, so that tests can run the real clients without a paid call."""

import http.server
import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

# What a provider replies to one request: the status, its headers and the JSON body.
Reply = tuple[int, dict[str, str], object]


@contextmanager
def serve_replies(respond: Callable[[str, dict[str, Any]], Reply]) -> Iterator[str]:
    """Serve ``respond(path, body)`` on a free local port, and yield its base URL."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def _reply(self, body: dict[str, Any]) -> None:
            status, headers, payload = respond(self.path, body)
            data = json.dumps(payload).encode()
            try:
                self.send_response(status)
                for name, value in {"Content-Type": "application/json", **headers}.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass  # The client stopped waiting, as a test of a timeout means it to.

        def do_GET(self) -> None:
            self._reply({})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            self._reply(json.loads(self.rfile.read(length) or b"{}"))

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def anthropic_message(text: str) -> dict[str, object]:
    """A successful reply of Anthropic's Messages API holding ``text``."""
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 2551, "output_tokens": 150},
    }


def anthropic_error(message: str, kind: str = "rate_limit_error") -> dict[str, object]:
    """An error body of Anthropic's API."""
    return {"type": "error", "error": {"type": kind, "message": message}}
