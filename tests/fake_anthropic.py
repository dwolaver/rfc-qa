"""A stand-in for Anthropic's Messages API, so that the image's tests make no paid call.

Usage: python fake_anthropic.py [PORT]

The image test runs it in a container beside the image, which reaches it through
``ANTHROPIC_BASE_URL``. It needs only the standard library, so it runs on the image's own Python. Each
``POST /v1/messages`` gets an answer citing passage P1, after 5 seconds when the question holds
``SLOW``, so that a test can stop the container while a question is in flight. ``GET /count`` returns
how many answers it has given and how many it's still working on, and ``GET /ready`` returns 200.
"""

import http.server
import json
import sys
import threading
import time

ANSWER = {"found": True, "answer": "A fixture answer from the fake Anthropic.", "citations": ["P1"]}
SLOW_MARKER = "SLOW"
SLOW_SECONDS = 5.0

_count = 0
_in_flight = 0
_lock = threading.Lock()


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, status: int, body: object) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path == "/ready":
            self._send(200, {"ready": True})
        elif self.path == "/count":
            with _lock:
                self._send(200, {"count": _count, "in_flight": _in_flight})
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
        question = json.dumps(request.get("messages", []))
        with _lock:
            _in_flight += 1
        if SLOW_MARKER in question:
            time.sleep(SLOW_SECONDS)
        with _lock:
            _in_flight -= 1
            _count += 1
        self._send(
            200,
            {
                "id": "msg_fake",
                "type": "message",
                "role": "assistant",
                "model": str(request.get("model", "fake")),
                "content": [{"type": "text", "text": json.dumps(ANSWER)}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 100, "output_tokens": 20},
            },
        )

    def log_message(self, format: str, *args: object) -> None:
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    http.server.ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
