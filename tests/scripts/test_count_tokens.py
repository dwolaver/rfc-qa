import pytest
import requests

from rfc_qa import embedding, paths
from rfc_qa.chunk import Chunk
from rfc_qa.generation.answer_generator import build_messages, passage_text
from rfc_qa.retrieval.keyword_index import build_index
from scripts import compare_embeddings, count_tokens

CHUNKS = [
    Chunk(
        "rfc9110-s15.5.5-p0", 9110, "HTTP Semantics", "http", "15.5.5", "404 Not Found", "No representation."
    ),
    Chunk(
        "rfc9110-s8.6-p0", 9110, "HTTP Semantics", "http", "8.6", "Content-Length", "Body size in octets " * 5
    ),
    Chunk("rfc8446-s2.2-p0", 8446, "TLS 1.3", "tls", "2.2", "Resumption", "Session tickets resume sessions."),
]
METADATA = {
    "embedding_model_name": "embeddinggemma",
    "embedding_model_digest": "digest-embeddinggemma:latest",
    "document_prefix": "",
    "embedding_heading": "title",
    "max_chunk_chars": "1760",
}
# The fake counts a word as a token, a blank line as one more, and adds this many for the
# beginning-of-text token.
BEGINNING = 1


class FakeOllama:
    """Answers /api/tags, /api/show, /api/embed and /api/generate, counting each word as a token."""

    def __init__(self, models=("embeddinggemma:latest", "llama3.2:latest")):
        self.models = list(models)
        self.embedded = []
        self.generated = []
        self.drift = None

    def get(self, url, timeout):
        assert url.endswith("/api/tags")
        return {"models": [{"name": name, "model": name, "digest": f"digest-{name}"} for name in self.models]}

    def post(self, url, body, timeout):
        if url.endswith("/api/show"):
            return {"model_info": {"general.architecture": "x", "x.context_length": 131072}}
        if url.endswith("/api/embed"):
            assert body["truncate"] is False
            assert len(body["input"]) == 1
            self.embedded.append(body["input"][0])
            return {"embeddings": [[1.0, 0.0]], "prompt_eval_count": len(body["input"][0].split())}
        assert url.endswith("/api/generate")
        assert body["raw"] is True
        text = body["prompt"]
        self.generated.append(text)
        if not text:
            # As Ollama does: an empty prompt only loads the model, and counts nothing.
            return {"done": True, "done_reason": "load"}
        tokens = len(text.split()) + text.count("\n\n") + BEGINNING
        if self.drift is not None and text == self.drift and self.generated.count(text) > 1:
            tokens += 1
        return {"prompt_eval_count": tokens}


@pytest.fixture
def ollama(monkeypatch):
    fake = FakeOllama()
    monkeypatch.setattr(compare_embeddings, "_get_json", fake.get)
    monkeypatch.setattr(compare_embeddings, "_post_json", fake.post)
    return fake


@pytest.fixture
def data_dir(tmp_path):
    directory = tmp_path / "data"
    directory.mkdir()
    build_index(CHUNKS, METADATA, str(directory / paths.INDEX_FILE))
    return str(directory)


def test_current_index_from_the_scenario(ollama, data_dir, capsys):
    assert count_tokens.main(["--data-dir", data_dir]) == 0
    out = capsys.readouterr().out
    longest = CHUNKS[1]
    gemma = len(embedding.document_text(longest, "", "title").split())
    llama = len(passage_text(0, longest).split())
    assert "Embedding model, as ingestion embeds each chunk: embeddinggemma" in out
    assert f"longest chunk: rfc9110-s8.6-p0, {gemma} tokens, {len(longest.text)} characters" in out
    assert f"ratio: 1,760 / {gemma} = {count_tokens.ratio(1760, gemma):.2f}" in out
    assert "Ollama answer model in [llm.ollama], as the answer prompt shows each passage: llama3.2" in out
    assert f"longest chunk: rfc9110-s8.6-p0, {llama} tokens" in out
    assert "every count matched" in out


def test_every_chunk_is_counted_as_each_model_is_sent_it(ollama, data_dir):
    count_tokens.main(["--data-dir", data_dir])
    documents = {embedding.document_text(chunk, "", "title") for chunk in CHUNKS}
    passages = {count_tokens.SEPARATOR + passage_text(0, chunk) for chunk in CHUNKS}
    assert set(ollama.embedded) == documents
    assert set(ollama.generated) == passages | {count_tokens.SEPARATOR}


def test_the_passage_counted_is_the_one_the_prompt_sends():
    prompt = build_messages("Why?", CHUNKS[:1])[1]["content"]
    assert passage_text(0, CHUNKS[0]) in prompt


def test_the_separator_is_subtracted(ollama, data_dir, capsys):
    count_tokens.main(["--data-dir", data_dir])
    out = capsys.readouterr().out
    assert f"less its {BEGINNING + 1} token(s)" in out
    passage = passage_text(0, CHUNKS[1])
    assert f"{len(passage.split()) + passage.count(chr(10) * 2)} tokens" in out


def test_a_separator_that_cant_be_counted_stops_with_status_1(ollama, data_dir, monkeypatch, capsys):
    post = ollama.post

    def no_count(url, body, timeout):
        if url.endswith("/api/generate") and body["prompt"] == count_tokens.SEPARATOR:
            return {"done": True}
        return post(url, body, timeout)

    monkeypatch.setattr(compare_embeddings, "_post_json", no_count)
    assert count_tokens.main(["--data-dir", data_dir]) == 1
    assert (
        "llama3.2 can't count the separator between passages: the response doesn't count the prompt's tokens."
        in capsys.readouterr().err
    )


def test_model_not_installed_from_the_scenario(ollama, data_dir, capsys):
    ollama.models = ["embeddinggemma:latest"]
    assert count_tokens.main(["--data-dir", data_dir]) == 1
    assert (
        "Model 'llama3.2' isn't installed in Ollama. Run `ollama pull llama3.2`." in capsys.readouterr().err
    )
    assert ollama.embedded == []
    assert ollama.generated == []


def test_a_recount_that_differs_stops_with_status_1(ollama, data_dir, capsys):
    ollama.drift = count_tokens.SEPARATOR + passage_text(0, CHUNKS[1])
    assert count_tokens.main(["--data-dir", data_dir]) == 1
    err = capsys.readouterr().err
    assert "llama3.2 counted chunk rfc9110-s8.6-p0 as" in err
    assert "The counts aren't stable, so no ratio is reported." in err


def test_a_different_digest_stops_before_counting(ollama, tmp_path, capsys):
    directory = tmp_path / "other"
    directory.mkdir()
    build_index(CHUNKS, {**METADATA, "embedding_model_digest": "older"}, str(directory / paths.INDEX_FILE))
    assert count_tokens.main(["--data-dir", str(directory)]) == 1
    assert "embedded with older" in capsys.readouterr().err
    assert ollama.embedded == []


def test_ollama_not_running(monkeypatch, data_dir, capsys):
    def refuse(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(compare_embeddings, "_get_json", refuse)
    assert count_tokens.main(["--data-dir", data_dir]) == 1
    assert "Can't reach Ollama" in capsys.readouterr().err


def test_ratio_is_rounded_down():
    assert count_tokens.ratio(1760, 1166) == 1.5
    assert count_tokens.ratio(1760, 797) == 2.2
    assert count_tokens.ratio(100, 3) == 33.33
