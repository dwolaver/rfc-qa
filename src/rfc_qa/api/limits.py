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

# The Anthropic SDK's own waits between tries, when Anthropic doesn't ask for one: it doubles from
# INITIAL_RETRY_DELAY up to MAX_RETRY_DELAY, in seconds, as anthropic._constants sets them.
SDK_INITIAL_RETRY_DELAY = 0.5
SDK_MAX_RETRY_DELAY = 8.0


def slot_bound_seconds(config: "QueryConfig") -> float:
    """The longest a question can hold its slot, in seconds, from ``config``'s timeouts and tries.

    A question makes two Ollama calls before the answer model: one lists its models, to check the
    embedding model against the index, and one embeds the question. Then the answer model is asked:
    Anthropic up to its tries, with the SDK's waits between them, or the Ollama answer model once.
    The bound assumes Anthropic asks for short waits: the SDK obeys a ``Retry-After`` header however
    long it is.
    """
    from rfc_qa.generation.anthropic_model import MAX_RETRIES
    from rfc_qa.query import ANTHROPIC

    embedding = 2 * config.ollama.timeout_seconds
    if config.provider != ANTHROPIC:
        return embedding + config.model.timeout_seconds
    waits = sum(
        min(SDK_INITIAL_RETRY_DELAY * (1 << retry), SDK_MAX_RETRY_DELAY) for retry in range(MAX_RETRIES)
    )
    return embedding + (MAX_RETRIES + 1) * config.anthropic.timeout_seconds + waits


def bound_line(config: "QueryConfig") -> str:
    """The line rfc-serve writes at startup, stating the bound."""
    return (
        f"A question holds its slot for at most {slot_bound_seconds(config):g} s, from the configured "
        "timeouts and tries, if the answer model's provider asks for short retry waits."
    )
