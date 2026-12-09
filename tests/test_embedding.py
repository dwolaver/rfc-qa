import math

import pytest

from rfc_qa import embedding
from rfc_qa.chunk import Chunk
from rfc_qa.embedding import EmbeddingRejectedError, EmbeddingService
from rfc_qa.errors import ModelUnavailableError
from scripts.compare_embeddings import Variant, chunk_text, find_variant
from tests.fake_ollama import CONTEXT_LENGTH, DIMENSIONS, EMBEDDING_MODEL, FAKE_DIGEST, fake_vector

SERVICE = EmbeddingService("http://ollama.test:11434", 30)


def _cosine(first, second):
    return math.sumprod(embedding.normalize(first), embedding.normalize(second))


def test_fake_vectors_rank_texts_that_share_words_higher():
    question = fake_vector("three-way handshake")
    sharing = fake_vector("The three-way handshake opens a TCP connection.")
    unrelated = fake_vector("Cookies carry state between requests.")
    assert _cosine(question, sharing) > _cosine(question, unrelated)


def test_embed_returns_one_unit_vector_for_each_text(fake_ollama):
    vectors = embedding.embed(SERVICE, EMBEDDING_MODEL, ["first text", "second text"], 2048)
    assert len(vectors) == 2
    for vector in vectors:
        assert len(vector) == DIMENSIONS
        assert math.isclose(math.sumprod(vector, vector), 1.0, rel_tol=1e-6)
    assert fake_ollama.embedded == ["first text", "second text"]


def test_vectors_are_rounded_to_32_bit_floats():
    vector = embedding.normalize([1.0, 2.0, 3.0])
    assert vector == embedding.normalize(vector)


def test_unreachable_ollama_says_to_start_it(fake_ollama):
    fake_ollama.reachable = False
    with pytest.raises(
        ModelUnavailableError, match=r"Can't reach Ollama at http://ollama\.test:11434\. Start"
    ):
        embedding.embed(SERVICE, EMBEDDING_MODEL, ["text"], 2048)


def test_timeout_names_the_wait(fake_ollama):
    fake_ollama.times_out = True
    with pytest.raises(ModelUnavailableError, match="didn't respond within 30 seconds"):
        embedding.model_digest(SERVICE, EMBEDDING_MODEL)


def test_model_not_installed_says_to_pull_it(fake_ollama):
    with pytest.raises(ModelUnavailableError, match=r"Run `ollama pull other-model`"):
        embedding.model_digest(SERVICE, "other-model")
    with pytest.raises(ModelUnavailableError, match=r"Run `ollama pull other-model`"):
        embedding.embed(SERVICE, "other-model", ["text"], 2048)


def test_model_details(fake_ollama):
    details = embedding.model_details(SERVICE, EMBEDDING_MODEL)
    assert details == embedding.ModelDetails(EMBEDDING_MODEL, FAKE_DIGEST, CONTEXT_LENGTH)


def test_refused_input_is_rejected(fake_ollama):
    fake_ollama.max_tokens = 3
    with pytest.raises(EmbeddingRejectedError, match="exceeds the context length"):
        embedding.embed(SERVICE, EMBEDDING_MODEL, ["one two three four five"], 2048)


def test_a_token_count_at_the_context_is_rejected(fake_ollama):
    with pytest.raises(EmbeddingRejectedError, match="counted 4 tokens, at least the context of 4"):
        embedding.embed(SERVICE, EMBEDDING_MODEL, ["one two three four"], 4)


def test_wrong_number_of_vectors(monkeypatch):
    monkeypatch.setattr(embedding, "_post_json", lambda url, body, timeout: (200, {"embeddings": [[1.0]]}))
    with pytest.raises(ModelUnavailableError, match="one embedding for each input"):
        embedding.embed(SERVICE, EMBEDDING_MODEL, ["first", "second"], 2048)


def test_missing_token_count(monkeypatch):
    monkeypatch.setattr(embedding, "_post_json", lambda url, body, timeout: (200, {"embeddings": [[1.0]]}))
    with pytest.raises(ModelUnavailableError, match="didn't count the tokens"):
        embedding.embed(SERVICE, EMBEDDING_MODEL, ["first"], 2048)


def test_request_asks_for_no_truncation(monkeypatch):
    sent = []

    def post(url, body, timeout):
        sent.append((url, body, timeout))
        return 200, {"embeddings": [[1.0, 0.0]], "prompt_eval_count": 1}

    monkeypatch.setattr(embedding, "_post_json", post)
    embedding.embed(SERVICE, EMBEDDING_MODEL, ["text"], 2048)
    assert sent == [
        (
            "http://ollama.test:11434/api/embed",
            {"model": EMBEDDING_MODEL, "input": ["text"], "truncate": False, "options": {"num_ctx": 2048}},
            30,
        )
    ]


NOT_FOUND = Chunk("rfc9110-s15.5.5-p0", 9110, "HTTP Semantics", "http", "15.5.5", "404 Not Found", "Body.")


def test_text_embedded_for_a_chunk_from_the_scenario():
    assert embedding.document_text(NOT_FOUND, "search_document: ", embedding.HEADING_LINE) == (
        "search_document: RFC 9110 section 15.5.5: 404 Not Found\nBody."
    )


def test_heading_in_the_title_field_from_the_scenario():
    assert embedding.document_text(NOT_FOUND, "", embedding.HEADING_TITLE) == (
        "title: RFC 9110 section 15.5.5: 404 Not Found | text: Body."
    )


def test_the_document_prefix_comes_first_with_the_title_field():
    assert embedding.document_text(NOT_FOUND, "doc: ", embedding.HEADING_TITLE).startswith("doc: title: ")


def test_an_unknown_heading_setting_is_refused():
    with pytest.raises(ValueError, match="'above'"):
        embedding.document_text(NOT_FOUND, "", "above")


@pytest.mark.parametrize(
    ("name", "prefix", "heading"),
    [
        ("nomic-embed-text", "search_document: ", embedding.HEADING_LINE),
        ("embeddinggemma/title", "", embedding.HEADING_TITLE),
    ],
)
def test_ingestion_embeds_what_the_comparison_measured(name, prefix, heading):
    """Design Decision 2: the text ingestion embeds is the comparison script's, byte for byte."""
    variant = find_variant(name)
    assert isinstance(variant, Variant)
    assert embedding.document_text(NOT_FOUND, prefix, heading) == chunk_text(variant, NOT_FOUND)
