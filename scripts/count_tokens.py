"""Count every chunk's tokens in the embedding model's tokenizer and in the answer model's.

Usage: python -m scripts.count_tokens [--data-dir DIR] [--config-dir DIR] [-v]

Run it from the repository root. It counts each chunk of the index twice: as ingestion embeds it, with
the embedding model and the document prefix and heading setting the index records, and as the answer
prompt shows it, with the Ollama answer model in query.toml's [llm.ollama], whatever llm.provider
names: Claude's tokenizer can't be reached through Ollama, and its budget uses a bound instead. Each
count is one Ollama call with one text, because Ollama counts a whole call, not each text in it. For
each model it reports the chunk with the most tokens, that chunk's length, and the index's maximum
chunk size divided by the count: the largest characters-per-token ratio for which every chunk fits. It
needs a built index and Ollama with both models, and never changes the index. docs/evaluation.md
describes how the ratios are used.
"""

import argparse
import logging
import math
import random
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import requests

from rfc_qa import embedding, paths
from rfc_qa.chunk import Chunk
from rfc_qa.cli import add_verbose_argument, configure_logging, report_error
from rfc_qa.errors import RfcQaError
from rfc_qa.generation.answer_generator import passage_text
from rfc_qa.query import load_query_config
from rfc_qa.retrieval.keyword_index import read_chunks, read_metadata
from scripts import compare_embeddings
from scripts.compare_embeddings import ComparisonError, ModelInfo, Ollama, OllamaError, embed_call, model_info
from scripts.score_retrieval import recorded_path

# Under the package's logger, so that -v shows these records as it does the commands'.
logger = logging.getLogger("rfc_qa.count_tokens")

# The order chunks are counted in is shuffled with this seed, so that consecutive calls rarely share a
# prefix Ollama could reuse from its cache, and a rerun counts in the same order.
SHUFFLE_SEED = 0
# How many of the longest chunks are counted again, for each model, to check the counts.
RECOUNTED = 10
# How often progress is logged, in chunks.
PROGRESS_EVERY = 500
# What the answer prompt puts before a passage. Each passage is counted after it, less its own count, so
# that the count leaves out the beginning-of-text token as a passage in the prompt would. An empty
# prompt can't stand in: Ollama only loads the model for one, and counts nothing.
SEPARATOR = "\n\n"


@dataclass(frozen=True)
class Longest:
    """A model's longest chunk: its ID, its tokens, and its text's length in characters."""

    chunk_id: str
    tokens: int
    chars: int


def ratio(max_chunk_chars: int, tokens: int) -> float:
    """The largest characters-per-token ratio for which a chunk of ``tokens`` fits, rounded down to two
    decimal places."""
    return math.floor(max_chunk_chars * 100 / tokens) / 100


def generate_tokens(ollama: Ollama, model: ModelInfo, text: str) -> int:
    """Return the tokens the answer model counts in ``text``, sent raw, with no template.

    Raises :class:`OllamaError` when Ollama rejects it or doesn't count the prompt.
    """
    body: dict[str, object] = {
        "model": model.name,
        "prompt": text,
        "raw": True,
        "stream": False,
        "options": {"num_predict": 1, "num_ctx": model.context, "temperature": 0},
    }
    try:
        payload = compare_embeddings._post_json(ollama.url("/api/generate"), body, ollama.timeout)
    except requests.Timeout as exc:
        raise OllamaError(f"no response within {ollama.timeout} seconds") from exc
    tokens = payload.get("prompt_eval_count") if isinstance(payload, dict) else None
    if not isinstance(tokens, int) or isinstance(tokens, bool):
        raise OllamaError("the response doesn't count the prompt's tokens")
    return tokens


@dataclass(frozen=True)
class Counter:
    """How one model counts a chunk: the text it's given and the call that counts it."""

    model: ModelInfo
    text: Callable[[Chunk], str]
    count: Callable[[str], int]

    def __call__(self, chunk: Chunk) -> int:
        try:
            return self.count(self.text(chunk))
        except OllamaError as exc:
            raise ComparisonError(f"{self.model.name} can't count chunk {chunk.chunk_id}: {exc}.") from exc


def count_all(counter: Counter, chunks: Sequence[Chunk]) -> dict[str, int]:
    """Count every chunk, in a fixed shuffled order, and return each chunk's tokens by its ID."""
    order = list(chunks)
    random.Random(SHUFFLE_SEED).shuffle(order)
    counts: dict[str, int] = {}
    for done, chunk in enumerate(order, start=1):
        counts[chunk.chunk_id] = counter(chunk)
        if done % PROGRESS_EVERY == 0:
            logger.info("Counted %d of %d chunks with %s", done, len(order), counter.model.name)
    return counts


def recount(counter: Counter, chunks: Sequence[Chunk], counts: dict[str, int]) -> list[str]:
    """Count the :data:`RECOUNTED` longest chunks again, longest last, and describe each that differs."""
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    longest = sorted(counts, key=lambda chunk_id: (-counts[chunk_id], chunk_id))[:RECOUNTED]
    return [
        f"{counter.model.name} counted chunk {chunk_id} as {counts[chunk_id]} tokens, then {again}"
        for chunk_id in reversed(longest)
        if (again := counter(by_id[chunk_id])) != counts[chunk_id]
    ]


def longest(chunks: Sequence[Chunk], counts: dict[str, int]) -> Longest:
    """The chunk with the most tokens, the first by ID among equals."""
    chunk = min(chunks, key=lambda chunk: (-counts[chunk.chunk_id], chunk.chunk_id))
    return Longest(chunk.chunk_id, counts[chunk.chunk_id], len(chunk.text))


def format_model(title: str, model: ModelInfo, found: Longest, max_chunk_chars: int) -> str:
    return "\n".join(
        [
            f"{title}: {model.name}, digest {model.digest}",
            f"  longest chunk: {found.chunk_id}, {found.tokens:,} tokens, {found.chars:,} characters",
            f"  ratio: {max_chunk_chars:,} / {found.tokens:,} = {ratio(max_chunk_chars, found.tokens):.2f} "
            "characters per token, rounded down",
        ]
    )


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.count_tokens",
        description="Count every chunk's tokens with the embedding model and the answer model. Needs Ollama.",
    )
    parser.add_argument(
        "--data-dir",
        help=f"Directory holding {paths.INDEX_FILE}. Defaults to ${paths.DATA_DIR_ENV}, then the user data "
        "directory.",
    )
    parser.add_argument(
        "--config-dir",
        help=f"Directory holding {paths.QUERY_CONFIG_FILE}, for the Ollama answer model and Ollama's "
        "address. "
        f"Defaults to ${paths.CONFIG_DIR_ENV}, then the packaged defaults.",
    )
    add_verbose_argument(parser)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None, clock: Callable[[], float] = time.perf_counter) -> int:
    """Count the chunks: 0 once both models have counted every one, 1 when the count can't finish."""
    args = _parse_args(argv)
    configure_logging(args.verbose)
    start = clock()
    ollama: Ollama | None = None
    try:
        index_path = paths.resolve_data_dir(args.data_dir).file(paths.INDEX_FILE)
        metadata = read_metadata(index_path)
        chunks = read_chunks(index_path)
        max_chunk_chars = int(metadata["max_chunk_chars"])
        config = load_query_config(paths.resolve_config_dir(args.config_dir).file(paths.QUERY_CONFIG_FILE))
        ollama = Ollama(config.ollama.base_url, config.ollama.timeout_seconds)
        embedder = model_info(ollama, metadata["embedding_model_name"])
        recorded_digest = metadata.get("embedding_model_digest")
        if recorded_digest is not None and recorded_digest != embedder.digest:
            raise ComparisonError(
                f"Ollama's {embedder.name} has digest {embedder.digest}, but the index was embedded with "
                f"{recorded_digest}. Count with the model the index records, or rebuild it."
            )
        answerer = model_info(ollama, config.model.model)
        prefix = metadata.get("document_prefix", "")
        heading = metadata.get("embedding_heading", embedding.HEADING_LINE)
        try:
            separator = generate_tokens(ollama, answerer, SEPARATOR)
        except OllamaError as exc:
            message = f"{answerer.name} can't count the separator between passages: {exc}."
            raise ComparisonError(message) from exc

        def embedded_tokens(text: str) -> int:
            return embed_call(ollama, embedder, [text])[1]

        def prompt_tokens(text: str) -> int:
            return generate_tokens(ollama, answerer, SEPARATOR + text) - separator

        counters = [
            Counter(embedder, lambda chunk: embedding.document_text(chunk, prefix, heading), embedded_tokens),
            Counter(answerer, lambda chunk: passage_text(0, chunk), prompt_tokens),
        ]
        found = []
        for counter in counters:
            counts = count_all(counter, chunks)
            differences = recount(counter, chunks, counts)
            if differences:
                for message in differences:
                    report_error(message)
                return report_error("The counts aren't stable, so no ratio is reported.")
            found.append(longest(chunks, counts))
    except requests.RequestException:
        if ollama is None:
            raise
        return report_error(ollama.unreachable())
    except (KeyError, ValueError) as exc:
        return report_error(f"The index doesn't record a usable {exc}. Rebuild it with rfc-ingest.")
    except (RfcQaError, ComparisonError, OSError) as exc:
        return report_error(exc)

    print(f"Token count of {recorded_path(index_path)}")
    print(f"{len(chunks):,} chunks, at most {max_chunk_chars:,} characters each")
    print()
    print(
        format_model("Embedding model, as ingestion embeds each chunk", embedder, found[0], max_chunk_chars)
    )
    print(f"  document prefix {prefix!r}, heading {heading}")
    print()
    print(
        format_model(
            "Ollama answer model in [llm.ollama], as the answer prompt shows each passage",
            answerer,
            found[1],
            max_chunk_chars,
        )
    )
    print(f"  each counted after the separator between passages, less its {separator} token(s)")
    print()
    print(f"Recounted the {RECOUNTED} longest chunks for each model: every count matched.")
    print(f"Counted in {clock() - start:.0f} s.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
