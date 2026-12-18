"""Ask a model to answer a question from retrieved RFC passages, and check its citations.

Passages are labeled ``P1``, ``P2`` and so on in the prompt, and cited labels are mapped back to
chunks here. A citation check proves that a cited passage was retrieved. It can't prove that the
passage supports the answer, which the golden question set measures separately.

The model call is an :class:`AnswerModel` step. The package's one step is :class:`OllamaModel`, the
configured local model. A program that evaluates another model, such as answer scoring, can supply
its own step: it gets the same messages and answer schema, and its reply is checked the same way.

An answer without the RFCs is a separate :class:`MemoryModel` step, which :mod:`rfc_qa.memory_answer`
uses. Nothing here that a query uses calls it.
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

import requests

from rfc_qa.chunk import Chunk
from rfc_qa.errors import ModelResponseError, ModelUnavailableError
from rfc_qa.provider_text import provider_text

logger = logging.getLogger(__name__)

NOT_FOUND_ANSWER = "The indexed RFCs don't answer this question."

SYSTEM_PROMPT = """You answer questions about IETF RFCs using only the passages provided.
Rules:
- Use only facts stated in the passages. Do not use outside knowledge.
- If the passages do not answer any part of the question, set found to false, and leave answer and \
citations empty.
- If they answer only part of it, set found to true, answer that part, and say which part the \
passages don't answer.
- Otherwise set found to true, answer briefly, and list the label of every passage you used in \
citations, such as "P1"."""

_ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "answer": {"type": "string"},
        "citations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["found", "answer", "citations"],
}

_NANOSECONDS_PER_MS = 1_000_000


@dataclass(frozen=True)
class ModelSettings:
    model: str
    base_url: str
    num_ctx: int
    max_answer_tokens: int
    timeout_seconds: float


@dataclass(frozen=True)
class ModelReply:
    """What a model step returns: the reply's text, which should hold the structured answer, and what
    the model reported about the call. Each count and time is ``None`` when it wasn't reported."""

    text: str
    prompt_tokens: int | None = None
    answer_tokens: int | None = None
    generation_ms: int | None = None
    model_load_ms: int | None = None


@dataclass(frozen=True)
class PlainReply(ModelReply):
    """A reply in plain text. ``cut_off`` is whether the model was stopped at the answer limit."""

    cut_off: bool = False


class AnswerModel(Protocol):
    """One model call: send ``messages`` and get back a reply that follows ``schema``, of at most
    ``max_tokens`` answer tokens.

    A step raises :class:`ModelUnavailableError` when the model can't be reached or refuses the
    request, and :class:`ModelResponseError` when its reply can't be used. ``description`` names the
    model for the debug log.
    """

    @property
    def description(self) -> str: ...

    def answer(
        self, messages: list[dict[str, str]], schema: dict[str, Any], max_tokens: int
    ) -> ModelReply: ...


class MemoryModel(Protocol):
    """One plain-text model call: send ``question`` as the only message, with no system prompt and no
    schema, and get back at most ``max_tokens`` tokens of text, marked if they were cut off there.

    It raises as an :class:`AnswerModel` does. Reaching the limit isn't a failure.
    """

    @property
    def description(self) -> str: ...

    def answer_plain(self, question: str, max_tokens: int) -> PlainReply: ...


@dataclass(frozen=True)
class GenerationResult:
    """The checked outcome of one model call. ``cited`` holds the retrieved chunks that were cited.

    ``answer_rejected`` is true when the model said it found an answer but the result is not found,
    because no citation named a passage that was sent or the answer was blank.
    """

    found: bool
    answer: str | None
    cited: list[Chunk] = field(default_factory=list)
    answer_rejected: bool = False
    model_load_ms: int | None = None
    generation_ms: int | None = None
    prompt_tokens: int | None = None
    answer_tokens: int | None = None


def _label(position: int) -> str:
    return f"P{position + 1}"


def passage_text(position: int, chunk: Chunk) -> str:
    """Return ``chunk`` as the prompt shows it at ``position``, counting from 0: a line naming its label,
    RFC and section, then its text."""
    return (
        f"Passage {_label(position)} (RFC {chunk.rfc_number} section {chunk.section_number}: "
        f"{chunk.section_title})\n{chunk.text}"
    )


def build_messages(question: str, chunks: Sequence[Chunk]) -> list[dict[str, str]]:
    """Return the chat messages for ``question``, with ``chunks`` labeled in retrieval order."""
    passages = "\n\n".join(passage_text(position, chunk) for position, chunk in enumerate(chunks))
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Passages:\n\n{passages}\n\nQuestion: {question}"},
    ]


def _post_chat(url: str, body: dict[str, Any], timeout: float) -> requests.Response:
    """Send one chat request to Ollama. This is the only network call, so tests replace it."""
    return requests.post(url, json=body, timeout=timeout)


def _ollama_error(response: requests.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text
    error = body.get("error", "") if isinstance(body, dict) else ""
    # An error that isn't text as JSON, not as Python writes it, so that a quote in it is one that
    # provider_text() recognizes.
    return error if isinstance(error, str) else json.dumps(error, ensure_ascii=False)


def _int_or_none(value: object) -> int | None:
    """Return ``value`` if it's an integer, otherwise ``None``. Ollama's counts are optional."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _to_ms(nanoseconds: int | None) -> int | None:
    return None if nanoseconds is None else round(nanoseconds / _NANOSECONDS_PER_MS)


def _content(payload: dict[str, Any]) -> str | None:
    message = payload.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, str) else None


def _reply(text: str, payload: dict[str, Any]) -> ModelReply:
    prompt_tokens = payload.get("prompt_eval_count")
    generation_ns = [payload.get("prompt_eval_duration"), payload.get("eval_duration")]
    return ModelReply(
        text=text,
        prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
        answer_tokens=payload.get("eval_count") if isinstance(payload.get("eval_count"), int) else None,
        generation_ms=_to_ms(sum(ns for ns in generation_ns if isinstance(ns, int)))
        if any(isinstance(ns, int) for ns in generation_ns)
        else None,
        model_load_ms=_to_ms(_int_or_none(payload.get("load_duration"))),
    )


@dataclass(frozen=True)
class OllamaModel:
    """The configured local model, asked through Ollama's chat API at temperature 0. It is both an
    :class:`AnswerModel` and a :class:`MemoryModel`."""

    settings: ModelSettings

    @property
    def url(self) -> str:
        return self.settings.base_url.rstrip("/") + "/api/chat"

    @property
    def description(self) -> str:
        return f"{self.settings.model!r} at {self.url}"

    def answer(self, messages: list[dict[str, str]], schema: dict[str, Any], max_tokens: int) -> ModelReply:
        payload = self._chat(messages, schema, max_tokens)
        self._check_context(payload)
        content = _content(payload)
        if content is None:
            raise ModelResponseError("The model's output isn't valid JSON.")
        return _reply(content, payload)

    def answer_plain(self, question: str, max_tokens: int) -> PlainReply:
        payload = self._chat([{"role": "user", "content": question}], None, max_tokens)
        self._check_context(payload)
        content = _content(payload)
        if content is None or not content.strip():
            raise ModelResponseError("The model's reply has no text.")
        return PlainReply(**asdict(_reply(content, payload)), cut_off=payload.get("done_reason") == "length")

    def _check_context(self, payload: dict[str, Any]) -> None:
        prompt_tokens = payload.get("prompt_eval_count")
        if isinstance(prompt_tokens, int) and prompt_tokens >= self.settings.num_ctx:
            raise ModelResponseError(
                f"The prompt used {prompt_tokens} tokens, reaching the {self.settings.num_ctx}-token context "
                "window, so it may have been cut short."
            )

    def _chat(
        self, messages: list[dict[str, str]], schema: dict[str, Any] | None, max_tokens: int
    ) -> dict[str, Any]:
        settings = self.settings
        body = {
            "model": settings.model,
            "messages": messages,
            **({} if schema is None else {"format": schema}),
            "stream": False,
            "options": {"temperature": 0, "num_ctx": settings.num_ctx, "num_predict": max_tokens},
        }
        try:
            response = _post_chat(self.url, body, settings.timeout_seconds)
        except requests.Timeout as exc:
            raise ModelUnavailableError(
                f"Ollama didn't respond within {settings.timeout_seconds} seconds."
            ) from exc
        except requests.RequestException as exc:
            raise ModelUnavailableError(
                f"Can't reach Ollama at {settings.base_url}. Start Ollama, for example with `ollama serve`."
            ) from exc

        if response.status_code == 404 and "not found" in _ollama_error(response):
            raise ModelUnavailableError(
                f"Model {settings.model!r} isn't installed in Ollama. Run `ollama pull {settings.model}`."
            )
        if response.status_code != 200:
            raise ModelUnavailableError(
                f"Ollama returned HTTP {response.status_code}: {provider_text(_ollama_error(response))}"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ModelResponseError("Ollama returned a response that isn't JSON.") from exc
        if not isinstance(payload, dict):
            raise ModelResponseError("Ollama returned a response that isn't a JSON object.")
        return payload


def parse_answer(content: str) -> tuple[bool, str, list[str]]:
    """Return (found, answer, labels) from a model's structured output, or raise
    :class:`ModelResponseError`."""
    try:
        output = json.loads(content)
    except ValueError as exc:
        raise ModelResponseError("The model's output isn't valid JSON.") from exc
    found, answer, labels = (
        (output.get("found"), output.get("answer"), output.get("citations"))
        if isinstance(output, dict)
        else (None, None, None)
    )
    if (
        not isinstance(found, bool)
        or not isinstance(answer, str)
        or not isinstance(labels, list)
        or not all(isinstance(label, str) for label in labels)
    ):
        raise ModelResponseError("The model's output doesn't have the expected fields.")
    return found, answer, labels


def _cited_chunks(labels: list[str], chunks: Sequence[Chunk]) -> list[Chunk]:
    """Map cited labels to retrieved chunks, dropping unknown labels and repeats."""
    by_label = {_label(position): chunk for position, chunk in enumerate(chunks)}
    cited: list[Chunk] = []
    for label in labels:
        chunk = by_label.get(label.strip())
        if chunk is not None and chunk not in cited:
            cited.append(chunk)
    return cited


def generate_answer(
    question: str, chunks: Sequence[Chunk], settings: ModelSettings, model: AnswerModel | None = None
) -> GenerationResult:
    """Answer ``question`` from ``chunks`` and return a :class:`GenerationResult`.

    ``model`` is the step that calls the model, by default :class:`OllamaModel` with ``settings``. It
    is asked for at most ``settings.max_answer_tokens`` answer tokens.

    Raises :class:`ModelUnavailableError` or :class:`ModelResponseError` when no usable answer comes
    back. An answer with no valid citations, or a blank one, is returned as not found, without its
    text, and marked as rejected.
    """
    step = OllamaModel(settings) if model is None else model
    logger.debug("Asking model %s with %d passages", step.description, len(chunks))
    reply = step.answer(build_messages(question, chunks), _ANSWER_SCHEMA, settings.max_answer_tokens)
    found, answer, labels = parse_answer(reply.text)
    cited = _cited_chunks(labels, chunks) if found else []
    is_answered = found and bool(cited) and bool(answer.strip())

    result = GenerationResult(
        found=is_answered,
        answer=answer.strip() if is_answered else None,
        cited=cited if is_answered else [],
        answer_rejected=found and not is_answered,
        model_load_ms=reply.model_load_ms,
        generation_ms=reply.generation_ms,
        prompt_tokens=reply.prompt_tokens,
        answer_tokens=reply.answer_tokens,
    )
    logger.debug(
        "Model reported %s prompt tokens and %s answer tokens, loaded in %s ms, generated in %s ms",
        result.prompt_tokens,
        result.answer_tokens,
        result.model_load_ms,
        result.generation_ms,
    )
    return result
