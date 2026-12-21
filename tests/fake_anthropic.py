"""A stand-in for Anthropic's Messages API, so that the image's tests make no paid call, and the
probe that measures how a deployed service meets a slow or failing provider.

Usage: python fake_anthropic.py [PORT]. Without a port it listens on ``$PORT``, as Cloud Run sets
it, or else on 8080.

The image test runs it in a container beside the image, which reaches it through
``ANTHROPIC_BASE_URL``. It needs only the standard library, so it runs on the image's own Python. Each
``POST /v1/messages`` gets an answer citing passage P1, unless its messages hold a marker:

- ``SLOW``: the answer comes after 5 seconds, so that a test can stop the container while a
  question is in flight.
- ``HANG``: no reply. The connection is closed without one after ``FAKE_HANG_SECONDS`` (3600).
- ``TRICKLE``: a 200 whose body comes a byte every ``FAKE_TRICKLE_INTERVAL`` seconds (20), less than
  a client's read timeout, for ``FAKE_TRICKLE_SECONDS`` (600), then the answer. The body is chunked,
  with no length, since Cloud Run's front end holds back a body of known length until it's whole.
- ``WAIT``: a 429 whose ``Retry-After`` asks for ``FAKE_WAIT_SECONDS`` (60).

The markers are checked in that order, ``HANG`` first. ``GET /count`` returns how many answers it has
given and how many requests it's still working on, ``GET /tries`` when each request to
``/v1/messages`` arrived, its marker and the SDK's retry count, ``GET /headers`` the headers of the
request it answers, and ``GET /ready`` 200.
"""

import http.server
import json
import math
import os
import sys
import threading
import time

ANSWER = {"found": True, "answer": "A fixture answer from the fake Anthropic.", "citations": ["P1"]}
SLOW_MARKER = "SLOW"
SLOW_SECONDS = 5.0
# Checked in this order; the first found decides the reply.
MARKERS = ("HANG", "TRICKLE", "WAIT", SLOW_MARKER)
# The most tries /tries keeps, newest last, so that a public probe's memory stays bounded.
MAX_TRIES_KEPT = 1000


def _seconds(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


HANG_SECONDS = _seconds("FAKE_HANG_SECONDS", 3600)
TRICKLE_SECONDS = _seconds("FAKE_TRICKLE_SECONDS", 600)
TRICKLE_INTERVAL = _seconds("FAKE_TRICKLE_INTERVAL", 20)
WAIT_SECONDS = _seconds("FAKE_WAIT_SECONDS", 60)

_count = 0
_in_flight = 0
_tries: list[dict[str, object]] = []
_lock = threading.Lock()


def _message(model: str) -> bytes:
    return json.dumps(
        {
            "id": "msg_fake",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [{"type": "text", "text": json.dumps(ANSWER)}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 100, "output_tokens": 20},
        }
    ).encode()


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, status: int, body: object, headers: dict[str, str] | None = None) -> None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path == "/ready":
            self._send(200, {"ready": True})
        elif self.path == "/count":
            with _lock:
                self._send(200, {"count": _count, "in_flight": _in_flight})
        elif self.path == "/tries":
            with _lock:
                self._send(200, {"tries": list(_tries)})
        elif self.path == "/headers":
            self._send(200, {"headers": [[name, value] for name, value in self.headers.items()]})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:
        global _count, _in_flight
        length = int(self.headers.get("Content-Length", "0"))
        request = json.loads(self.rfile.read(length) or b"{}")
        # The SDK sends the key as a bearer token; older versions sent x-api-key.
        keyed = self.headers.get("Authorization", "").startswith("Bearer ") or self.headers.get("x-api-key")
        if self.path != "/v1/messages" or not keyed:
            self._send(404 if self.path != "/v1/messages" else 401, {"type": "error"})
            return
        messages = json.dumps(request.get("messages", []))
        marker = next((m for m in MARKERS if m in messages), None)
        with _lock:
            _tries.append(
                {"at": time.time(), "marker": marker, "retry": self.headers.get("x-stainless-retry-count")}
            )
            del _tries[:-MAX_TRIES_KEPT]
            _in_flight += 1
        answered = False
        try:
            answered = self._reply(marker, _message(str(request.get("model", "fake"))))
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            with _lock:
                _in_flight -= 1
                _count += answered

    def _reply(self, marker: str | None, answer: bytes) -> bool:
        """Reply as ``marker`` asks. True when the answer was sent."""
        if marker == "HANG":
            time.sleep(HANG_SECONDS)
            self.close_connection = True
            return False
        if marker == "WAIT":
            error = {"type": "error", "error": {"type": "rate_limit_error", "message": "A fake rate limit."}}
            self._send(429, error, {"Retry-After": f"{WAIT_SECONDS:g}"})
            return False
        if marker == "TRICKLE":
            # JSON allows leading whitespace, so the body is spaces, one per interval, then the answer.
            # Each is a chunk of its own, which needs HTTP/1.1; the connection closes after.
            padding = max(1, math.ceil(TRICKLE_SECONDS / TRICKLE_INTERVAL))
            self.protocol_version = "HTTP/1.1"
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Connection", "close")
            self.end_headers()
            for _ in range(padding):
                self.wfile.write(b"1\r\n \r\n")
                self.wfile.flush()
                time.sleep(TRICKLE_INTERVAL)
            self.wfile.write(b"%x\r\n%s\r\n0\r\n\r\n" % (len(answer), answer))
            return True
        if marker == SLOW_MARKER:
            time.sleep(SLOW_SECONDS)
        self._send(200, answer)
        return True

    def log_message(self, format: str, *args: object) -> None:
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8080"))
    http.server.ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
