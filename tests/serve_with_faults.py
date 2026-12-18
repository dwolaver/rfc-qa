"""``rfc-serve`` with bugs planted in it, for tests/test_question_privacy.py.

Run as ``python -m tests.serve_with_faults`` with rfc-serve's arguments. It is the real command and
server, except that a trigger in a question, an answer or a path raises an exception whose message
quotes that text, as a bug could.
"""

import sys
import time
from collections.abc import AsyncIterator
from typing import Any

from pydantic import BaseModel
from starlette.responses import Response, StreamingResponse

from rfc_qa.api import app, main, page
from rfc_qa.memory_answer import answer_without_rfcs as real_memory
from rfc_qa.query import query as real_query

# Longer than the test's deadline, so that the bug comes after the 504.
LATE_SECONDS = 2.8
READINESS_MARKER = "zqreadiness"


class _Strict(BaseModel):
    number: int


def _plant() -> None:
    real_answer_response = app.answer_response
    real_get_response = page.PageFiles.get_response

    def query(question: str, **options: Any) -> Any:
        if "zqbuglate" in question:
            time.sleep(LATE_SECONDS)
            raise RuntimeError(f"broke late on {question}")
        if "zqbugnow" in question:
            try:
                raise KeyError(question)
            except KeyError as exc:
                raise RuntimeError(f"broke on {question}") from exc
        if "zqbugvalidation" in question:
            _Strict(number=question)  # type: ignore[arg-type]
        return real_query(question, **options)

    def memory(question: str, **options: Any) -> Any:
        if "zqbugmemory" in question:
            raise RuntimeError(f"broke on {question}")
        return real_memory(question, **options)

    def answer_response(request_id: str, response: Any, url: str | None) -> Any:
        if "zqbugresponse" in (response.answer or ""):
            raise ValueError(f"can't send {response.answer}")
        return real_answer_response(request_id, response, url)

    def readiness(*args: Any) -> None:
        raise RuntimeError(f"broke on {READINESS_MARKER}")

    async def get_response(self: page.PageFiles, path: str, scope: Any) -> Response:
        if "zqbrokenfile" in path:
            raise RuntimeError(f"broke on {path}")
        if "zqstartedfile" in path:

            async def body() -> AsyncIterator[bytes]:
                yield b"started"
                raise RuntimeError(f"broke on {path}")

            return StreamingResponse(body())
        return await real_get_response(self, path, scope)

    planted = {
        "query": query,
        "answer_without_rfcs": memory,
        "answer_response": answer_response,
        "_readiness": readiness,
    }
    for name, broken in planted.items():
        setattr(app, name, broken)
    page.PageFiles.get_response = get_response  # type: ignore[method-assign]


if __name__ == "__main__":
    _plant()
    sys.exit(main(sys.argv[1:]))
