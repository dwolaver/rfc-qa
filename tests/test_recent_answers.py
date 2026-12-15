"""What the API remembers for answers without the RFCs."""

import asyncio

from rfc_qa.api import limits
from rfc_qa.api.recent import RecentAnswers
from rfc_qa.memory_answer import MemoryAnswer


def test_the_packaged_limits():
    assert limits.DEFAULT_MEMORY_ANSWERS == 0
    assert limits.MEMORY_TTL_SECONDS == 900
    assert limits.MEMORY_MAX_REMEMBERED == 1000


def test_expires_with_no_later_request(monkeypatch):
    monkeypatch.setattr(limits, "MEMORY_TTL_SECONDS", 0.05)

    async def run() -> None:
        recent = RecentAnswers(1)
        recent.remember("a", "a question")
        assert len(recent) == 1
        await asyncio.sleep(0.2)
        assert len(recent) == 0

    asyncio.run(run())


def test_use_does_not_extend_it(monkeypatch):
    monkeypatch.setattr(limits, "MEMORY_TTL_SECONDS", 0.2)

    async def run() -> None:
        recent = RecentAnswers(1)
        recent.remember("a", "a question")
        loop = asyncio.get_running_loop()
        start = loop.time()
        while recent.get("a") is not None:
            assert loop.time() - start < 1.5
            await asyncio.sleep(0.01)

    asyncio.run(run())


def test_the_oldest_is_discarded_with_its_timer(monkeypatch):
    monkeypatch.setattr(limits, "MEMORY_MAX_REMEMBERED", 2)

    async def run() -> None:
        recent = RecentAnswers(1)
        recent.remember("a", "first")
        oldest = recent.get("a")
        assert oldest is not None
        recent.remember("b", "second")
        # Reading it doesn't make it the newest.
        assert recent.get("a") is oldest
        recent.remember("c", "third")
        assert len(recent) == 2
        assert recent.get("a") is None
        assert oldest.expiry.cancelled()
        second, third = recent.get("b"), recent.get("c")
        assert second is not None
        assert third is not None
        assert (second.question, third.question) == ("second", "third")
        assert not second.expiry.cancelled()

    asyncio.run(run())


def test_a_thousand_and_one():
    async def run() -> None:
        recent = RecentAnswers(1)
        for n in range(1001):
            recent.remember(str(n), "a question")
        assert len(recent) == 1000
        assert recent.get("0") is None
        assert all(recent.get(str(n)) for n in range(1, 1001))

    asyncio.run(run())


def test_the_saved_answer_goes_with_its_entry(monkeypatch):
    monkeypatch.setattr(limits, "MEMORY_TTL_SECONDS", 0.05)

    async def run() -> None:
        recent = RecentAnswers(1)
        recent.remember("a", "a question")
        entry = recent.get("a")
        assert entry is not None
        entry.saved = MemoryAnswer(success=True, answer="from memory")
        await asyncio.sleep(0.2)
        assert recent.get("a") is None
        assert len(recent) == 0

    asyncio.run(run())


def test_used_up_at_the_limit():
    recent = RecentAnswers(2)
    assert not recent.used_up
    recent.calls = 2
    assert recent.used_up
