"""The API's limits, kept apart from the application so that ``rfc-serve`` can read them without
FastAPI installed."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rfc_qa.query import QueryConfig

# The longest question the API accepts, in characters as Python's len() counts them.
QUESTION_MAX_CHARS = 500

# The largest body a POST to an /api route may have, in bytes. A 500-character question, each
# character escaped in JSON as a surrogate pair (12 bytes), fits well within it.
MAX_BODY_BYTES = 16 * 1024

# How long a visitor waits for an answer before getting TIMED_OUT, in seconds.
DEFAULT_TIMEOUT_SECONDS = 30.0

# How many questions are worked on at once. A question past the cap gets BUSY at once.
DEFAULT_MAX_IN_FLIGHT = 8

# The highest cap rfc-serve accepts. FastAPI runs blocking work in 40 worker threads by default, so
# this leaves 8 for readiness checks, whatever the cap.
MAX_IN_FLIGHT_LIMIT = 32

# How many answers without the RFCs one server run makes. 0 turns them off: there's no route and
# nothing is remembered.
DEFAULT_MEMORY_ANSWERS = 0

# With them on, how long a found answer's question is remembered, in seconds, and how many at most.
MEMORY_TTL_SECONDS = 15 * 60.0
MEMORY_MAX_REMEMBERED = 1000

# The Retry-After header sent with BUSY, in seconds.
RETRY_AFTER_SECONDS = 5

# With --visitor-limits, the questions one visitor may ask in each window, and the most visitors
# counted at once. A visitor is an IPv4 address, or the IPv6 /64 holding an address.
VISITOR_PER_MINUTE = 5
VISITOR_PER_DAY = 30
MINUTE_SECONDS = 60.0
DAY_SECONDS = 24 * 60 * 60.0
MAX_VISITORS = 10_000


def slot_bound_seconds(config: "QueryConfig") -> float:
    """The longest a question can hold its slot, in seconds, from ``config``'s timeouts and deadline.

    A question makes two Ollama calls before the answer model: one lists its models, to check the
    embedding model against the index, and one embeds the question. Then the answer model is asked:
    Anthropic within its deadline on the whole call, every try and wait included, or the Ollama answer
    model once. The bound assumes each Ollama call ends within its timeout, which limits each wait on
    a connection rather than the whole call, and it is ``config``'s: a question reads the
    configuration again, so an edit can lengthen it.
    """
    from rfc_qa.query import ANTHROPIC

    embedding = 2 * config.ollama.timeout_seconds
    if config.provider != ANTHROPIC:
        return embedding + config.model.timeout_seconds
    return embedding + config.anthropic.deadline_seconds


def bound_line(config: "QueryConfig") -> str:
    """The line rfc-serve writes at startup, stating the bound."""
    return (
        f"A question holds its slot for at most {slot_bound_seconds(config):g} s, from the timeouts and "
        "deadline configured at startup, if each Ollama call ends within its timeout. A timeout limits "
        "each wait on a connection, so a trickling reply from Ollama can take longer."
    )
