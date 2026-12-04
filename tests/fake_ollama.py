"""A stand-in for Ollama's embedding API, so that no test needs Ollama or a model.

A text's vector is a hashed bag of words: each lowercased word adds 1 to one of 64 dimensions, chosen
by its SHA-256. Texts that share words come out similar, so a test can still say which chunk should
rank first. The ``conftest.py`` fixture ``fake_ollama`` patches :mod:`rfc_qa.embedding` with it, and
the install test serves it over HTTP with :func:`serve`.
"""

import hashlib
import http.server
import json
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import requests

DIMENSIONS = 64
CONTEXT_LENGTH = 2048
EMBEDDING_MODEL = "nomic-embed-text"
FAKE_DIGEST = "fake0digest"


def token_count(text: str) -> int:
    """A rough token count: words and punctuation marks."""
    return len(re.findall(r"\w+|[^\w\s]", text))


def fake_vector(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    for word in re.findall(r"\w+", text.lower()):
        vector[int(hashlib.sha256(word.encode()).hexdigest(), 16) % DIMENSIONS] += 1.0
    if not any(vector):
        vector[0] = 1.0
    return vector


class FakeOllama:
    """Ollama with one embedding model installed. Change its fields to make it fail."""

    def __init__(self) -> None:
        self.models: dict[str, str] = {EMBEDDING_MODEL: FAKE_DIGEST}
        self.context_length = CONTEXT_LENGTH
        self.reachable = True
        self.times_out = False
        # Texts with more tokens than this are refused as too long, when set.
        self.max_tokens: int | None = None
        # Every text sent to /api/embed, in order.
        self.embedded: list[str] = []
        self.requests: list[str] = []

    def handle(self, path: str, body: dict[str, object] | None) -> tuple[int, object]:
        self.requests.append(path)
        if path == "/api/tags":
            return 200, {
                "models": [
                    {"name": f"{name}:latest", "model": f"{name}:latest", "digest": digest}
                    for name, digest in self.models.items()
                ]
            }
        model = str((body or {}).get("model", "")).removesuffix(":latest")
        if model not in self.models:
            return 404, {"error": f'model "{model}" not found, try pulling it first'}
        if path == "/api/show":
            return 200, {"model_info": {"nomic-bert.context_length": self.context_length}}
        if path == "/api/embed":
            return self._embed(body or {})
        return 404, {"error": "404 page not found"}

    def _embed(self, body: dict[str, object]) -> tuple[int, object]:
        texts = body.get("input")
        assert isinstance(texts, list), body
        assert body.get("truncate") is False, body
        for text in texts:
            if self.max_tokens is not None and token_count(str(text)) > self.max_tokens:
                return 400, {"error": "the input length exceeds the context length"}
        self.embedded.extend(str(text) for text in texts)
        return 200, {
            "embeddings": [fake_vector(str(text)) for text in texts],
            "prompt_eval_count": sum(token_count(str(text)) for text in texts),
        }

    def _check_connection(self) -> None:
        if not self.reachable:
            raise requests.ConnectionError("connection refused")
        if self.times_out:
            raise requests.Timeout("timed out")

    def get_json(self, url: str, timeout: float) -> tuple[int, object]:
        self._check_connection()
        return self.handle(_path(url), None)

    def post_json(self, url: str, body: dict[str, object], timeout: float) -> tuple[int, object]:
        self._check_connection()
        return self.handle(_path(url), body)


def _path(url: str) -> str:
    return "/" + url.split("://", 1)[-1].split("/", 1)[-1]


@contextmanager
def serve(fake: FakeOllama) -> Iterator[str]:
    """Serve ``fake`` over HTTP on a free local port, and yield its base URL."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def _reply(self, body: dict[str, object] | None) -> None:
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

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
