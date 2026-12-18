"""What the API remembers while answers without the RFCs are on: recent found answers' questions.

Only the event loop touches a :class:`RecentAnswers`, so it has no lock. A caller that checks it and
then changes it mustn't await in between. Nothing here reaches a disk.
"""

import asyncio
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from rfc_qa.api import limits
from rfc_qa.memory_answer import MemoryAnswer


@dataclass(eq=False)
class RecentAnswer:
    """A found answer's question, the one answer without the RFCs saved for it, and the call in
    flight for that answer."""

    question: str
    expiry: asyncio.TimerHandle
    saved: MemoryAnswer | None = None
    # Its result is how the call ended, as the app's worker wrapper returns it.
    task: "asyncio.Task[Any] | None" = None


class RecentAnswers:
    """The found answers of the last ``limits.MEMORY_TTL_SECONDS``, at most
    ``limits.MEMORY_MAX_REMEMBERED`` of them, and how many of the ``limit`` calls this server run has
    started."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.calls = 0
        self._answers: OrderedDict[str, RecentAnswer] = OrderedDict()

    def __len__(self) -> int:
        return len(self._answers)

    @property
    def used_up(self) -> bool:
        return self.calls >= self.limit

    def remember(self, request_id: str, question: str) -> None:
        """Remember a found answer's question until it expires or is the oldest of too many."""
        while len(self._answers) >= limits.MEMORY_MAX_REMEMBERED:
            _, oldest = self._answers.popitem(last=False)
            oldest.expiry.cancel()
        # A timer, not a check on the next lookup, so that an idle server doesn't keep questions.
        expiry = asyncio.get_running_loop().call_later(limits.MEMORY_TTL_SECONDS, self._forget, request_id)
        self._answers[request_id] = RecentAnswer(question, expiry)

    def get(self, request_id: str) -> RecentAnswer | None:
        """The answer remembered under ``request_id``. Reading it doesn't make it last longer."""
        return self._answers.get(request_id)

    def _forget(self, request_id: str) -> None:
        self._answers.pop(request_id, None)
