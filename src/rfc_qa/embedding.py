"""Embed text through Ollama: the one place that calls its embedding API.

Ingestion embeds every chunk with :func:`embed`, and retrieval embeds each question the same way, with
the model and prefixes the index records. Vectors come back at unit length, rounded to 32-bit floats as
the index keeps them, so a cosine similarity is a dot product.
"""

import array
import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass

import requests

from rfc_qa.chunk import Chunk
from rfc_qa.errors import ModelUnavailableError
from rfc_qa.provider_text import provider_text

logger = logging.getLogger(__name__)


class EmbeddingRejectedError(ModelUnavailableError):
    """Ollama refused to embed the input whole, for example because it's longer than the model's context."""


@dataclass(frozen=True)
class EmbeddingService:
    """Where Ollama is, and how long to wait for each of its responses."""

    base_url: str
    timeout_seconds: float

    def url(self, endpoint: str) -> str:
        return self.base_url.rstrip("/") + endpoint


@dataclass(frozen=True)
class ModelDetails:
    """What Ollama reports about an installed model."""

    name: str
    digest: str
    context_length: int


def _get_json(url: str, timeout: float) -> tuple[int, object]:
    """A GET to Ollama, returning the status and the JSON body, or ``None`` for a body that isn't JSON.

    This and :func:`_post_json` are the only network calls, so tests replace them.
    """
    response = requests.get(url, timeout=timeout)
    return response.status_code, _json_or_none(response)


def _post_json(url: str, body: dict[str, object], timeout: float) -> tuple[int, object]:
    """A POST to Ollama, returning the status and the JSON body, or ``None`` for a body that isn't JSON."""
    response = requests.post(url, json=body, timeout=timeout)
    return response.status_code, _json_or_none(response)


def _json_or_none(response: requests.Response) -> object:
    try:
        return response.json()
    except ValueError:
        return None


def _call(
    service: EmbeddingService, endpoint: str, body: dict[str, object] | None = None
) -> tuple[int, object]:
    url = service.url(endpoint)
    try:
        if body is None:
            return _get_json(url, service.timeout_seconds)
        return _post_json(url, body, service.timeout_seconds)
    except requests.Timeout as exc:
        raise ModelUnavailableError(
            f"Ollama didn't respond within {service.timeout_seconds} seconds."
        ) from exc
    except requests.RequestException as exc:
        raise ModelUnavailableError(
            f"Can't reach Ollama at {service.base_url}. Start Ollama, for example with `ollama serve`."
        ) from exc


def _error_text(status: int, payload: object) -> str:
    error = payload.get("error") if isinstance(payload, dict) else None
    return error if isinstance(error, str) else f"HTTP status {status}"


def _not_installed(model: str) -> ModelUnavailableError:
    return ModelUnavailableError(f"Model {model!r} isn't installed in Ollama. Run `ollama pull {model}`.")


def _installed_entry(payload: object, model: str) -> dict[str, object] | None:
    names = {model} if ":" in model else {model, f"{model}:latest"}
    models = payload.get("models") if isinstance(payload, dict) else None
    for entry in models if isinstance(models, list) else []:
        if isinstance(entry, dict) and names & {entry.get("name"), entry.get("model")}:
            return entry
    return None


def model_digest(service: EmbeddingService, model: str) -> str:
    """Return the digest of ``model`` as Ollama has it installed.

    Raises :class:`~rfc_qa.errors.ModelUnavailableError` when Ollama can't be reached or doesn't have it.
    """
    status, payload = _call(service, "/api/tags")
    if status != 200:
        error = provider_text(_error_text(status, payload))
        raise ModelUnavailableError(f"Ollama returned {error} listing its models.")
    entry = _installed_entry(payload, model)
    if entry is None:
        raise _not_installed(model)
    digest = entry.get("digest")
    if not isinstance(digest, str) or not digest:
        raise ModelUnavailableError(f"Ollama doesn't report a digest for {model!r}.")
    return digest


def _context_length(payload: object) -> int | None:
    info = payload.get("model_info") if isinstance(payload, dict) else None
    for key, value in info.items() if isinstance(info, dict) else []:
        if key.endswith(".context_length") and isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def model_details(service: EmbeddingService, model: str) -> ModelDetails:
    """Return the digest and context length of ``model``.

    Raises :class:`~rfc_qa.errors.ModelUnavailableError` when Ollama can't be reached, doesn't have the
    model, or doesn't report its context length.
    """
    digest = model_digest(service, model)
    status, payload = _call(service, "/api/show", {"model": model})
    context = _context_length(payload) if status == 200 else None
    if context is None:
        raise ModelUnavailableError(f"Ollama doesn't report a context length for {model!r}.")
    return ModelDetails(model, digest, context)


def normalize(vector: Sequence[float]) -> list[float]:
    """Scale ``vector`` to unit length and round it to 32-bit floats, as the index keeps it."""
    length = math.sqrt(math.sumprod(vector, vector))
    scaled = [value / length for value in vector] if length else list(vector)
    return array.array("f", scaled).tolist()


def _is_vector(value: object) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in value)
    )


def embed(service: EmbeddingService, model: str, texts: Sequence[str], num_ctx: int) -> list[list[float]]:
    """Embed ``texts`` in one call, without truncation, and return one unit-length vector for each.

    Raises :class:`EmbeddingRejectedError` when Ollama refuses the input, or counts as many tokens as the
    context for each text, which means one may have been truncated. Raises
    :class:`~rfc_qa.errors.ModelUnavailableError` when Ollama can't be reached, doesn't have the model,
    or returns something other than one vector of the same length for each text.
    """
    body: dict[str, object] = {
        "model": model,
        "input": list(texts),
        "truncate": False,
        "options": {"num_ctx": num_ctx},
    }
    status, payload = _call(service, "/api/embed", body)
    error = _error_text(status, payload)
    if status == 404 and "not found" in error:
        raise _not_installed(model)
    if status != 200:
        raise EmbeddingRejectedError(f"Ollama refused to embed it: {provider_text(error)}")
    embeddings = payload.get("embeddings") if isinstance(payload, dict) else None
    if (
        not isinstance(embeddings, list)
        or len(embeddings) != len(texts)
        or not all(map(_is_vector, embeddings))
    ):
        raise ModelUnavailableError(f"Ollama didn't return one embedding for each input from {model!r}.")
    if len({len(vector) for vector in embeddings}) > 1:
        raise ModelUnavailableError(f"Ollama returned embeddings of different lengths from {model!r}.")
    tokens = payload.get("prompt_eval_count") if isinstance(payload, dict) else None
    if not isinstance(tokens, int) or isinstance(tokens, bool):
        raise ModelUnavailableError(f"Ollama didn't count the tokens it embedded with {model!r}.")
    if tokens >= num_ctx * len(texts):
        raise EmbeddingRejectedError(
            f"Ollama counted {tokens} tokens, at least the context of {num_ctx}, "
            "so it may have been truncated"
        )
    logger.debug("Embedded %d texts, %d tokens, with %s", len(texts), tokens, model)
    return [normalize([float(x) for x in vector]) for vector in embeddings]


# How a chunk's heading is embedded: as a line before its text, or in the title field of the model's
# document prompt, as embeddinggemma's model card gives it.
HEADING_LINE = "line"
HEADING_TITLE = "title"
HEADINGS = (HEADING_LINE, HEADING_TITLE)


def heading_line(chunk: Chunk) -> str:
    """The heading that names a chunk's RFC and section."""
    return f"RFC {chunk.rfc_number} section {chunk.section_number}: {chunk.section_title}"


def document_text(chunk: Chunk, prefix: str, heading: str) -> str:
    """The text embedded for ``chunk``: the document prefix, then its heading and text as ``heading``
    says, which is one of :data:`HEADINGS`."""
    if heading == HEADING_TITLE:
        return f"{prefix}title: {heading_line(chunk)} | text: {chunk.text}"
    if heading == HEADING_LINE:
        return f"{prefix}{heading_line(chunk)}\n{chunk.text}"
    raise ValueError(f"Unknown heading setting {heading!r}: expected one of {', '.join(HEADINGS)}.")
