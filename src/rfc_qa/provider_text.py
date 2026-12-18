"""A provider's error text, fit to show: on one line, at most ``MESSAGE_LIMIT`` characters and, while
a question is being redacted, without that question.

The question has to be replaced here, where the text is first handled, because the cut can split a
quote of it. ``rfc-serve`` says which question with :func:`redacting` in each question's thread.
Elsewhere none is set, and only the whitespace and the cut apply.
"""

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

MESSAGE_LIMIT = 300
PLACEHOLDER = "(question)"

# The pattern of the question being redacted in this thread, or None.
_quote: ContextVar[re.Pattern[str] | None] = ContextVar("quote", default=None)


def _quote_pattern(question: str) -> re.Pattern[str] | None:
    """A pattern for the question quoted exactly, as whole words: as sent, trimmed, with its
    whitespace collapsed, or any of those escaped as JSON."""
    forms = {question, question.strip(), " ".join(question.split())}
    forms |= {
        json.dumps(form, ensure_ascii=ascii_only)[1:-1] for form in forms for ascii_only in (True, False)
    }
    quotes = []
    # Longest first, so that a whole escaped quote is taken before a part of it.
    for form in sorted(forms, key=len, reverse=True):
        words = form.split()
        if not words:
            continue
        before = r"(?<!\w)" if re.match(r"\w", words[0]) else ""
        after = r"(?!\w)" if re.search(r"\w\Z", words[-1]) else ""
        quotes.append(before + r"\s+".join(map(re.escape, words)) + after)
    return re.compile("|".join(quotes)) if question.strip() else None


@contextmanager
def redacting(question: str | None) -> Iterator[None]:
    """Replace ``question`` in the provider text made inside the block, in this thread only."""
    token = _quote.set(None if question is None else _quote_pattern(question))
    try:
        yield
    finally:
        _quote.reset(token)


def provider_text(text: object) -> str:
    """``text`` fit to show: the question replaced, then the whitespace collapsed, then cut."""
    shown = str(text)
    quote = _quote.get()
    if quote is not None:
        shown = quote.sub(PLACEHOLDER, shown)
    return " ".join(shown.split())[:MESSAGE_LIMIT]
