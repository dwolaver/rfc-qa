import os

import pytest

from rfc_qa import embedding
from rfc_qa.chunk import Chunk
from rfc_qa.errors import IndexUnavailableError, ModelUnavailableError
from rfc_qa.retrieval import retriever
from rfc_qa.retrieval.keyword_index import build_index, vector_search
from tests.conftest import TEST_SERVICE, build_vector_index
from tests.fake_ollama import fake_vector


def _chunk(number, section, title, text):
    return Chunk(f"rfc{number}-s{section}-p0", number, f"RFC {number}", "http", section, title, text)


CHUNKS = [
    _chunk(9110, "15.5.5", "404 Not Found", "The origin server did not find a current representation."),
    _chunk(9110, "8.6", "Content-Length", "The Content-Length field gives the body size in octets."),
    _chunk(793, "3.4", "Establishing a connection", "The three-way handshake uses SYN segments."),
    _chunk(9293, "3.5", "Establishing a Connection", "The handshake reduces old duplicates."),
]


@pytest.fixture
def index_path(tmp_path):
    return build_vector_index(CHUNKS, tmp_path / "index.db")


def _ids(results):
    return [result.chunk.chunk_id for result in results]


def _retrieve(path, question, limit=20):
    return retriever.retrieve(path, question, limit, TEST_SERVICE)


@pytest.mark.parametrize("question", ["How is a connection established?", "What does 404 mean?", "body size"])
def test_ranked_by_similarity_to_the_question(index_path, question):
    vector = embedding.normalize(fake_vector("search_query: " + question))
    expected = vector_search(index_path, vector, 20)
    results = _retrieve(index_path, question)
    assert results == expected
    assert [result.score for result in results] == sorted((result.score for result in results), reverse=True)


def test_most_similar_chunk_comes_first(index_path):
    assert _ids(_retrieve(index_path, "three-way handshake SYN"))[0] == "rfc793-s3.4-p0"


def test_question_is_embedded_with_the_prefix_the_index_records(tmp_path, fake_ollama):
    path = build_vector_index(CHUNKS, tmp_path / "index.db", {"query_prefix": "ask: "})
    fake_ollama.embedded.clear()
    _retrieve(path, "body size")
    assert fake_ollama.embedded == ["ask: body size"]


def test_question_with_no_matching_words_still_gets_passages(index_path):
    assert len(_retrieve(index_path, "zzzzqqqq", 3)) == 3


@pytest.mark.parametrize("question", ["", "   ", "\n\t"])
def test_blank_question_is_empty_without_calling_ollama(index_path, fake_ollama, question):
    fake_ollama.requests.clear()
    assert _retrieve(index_path, question) == []
    assert fake_ollama.requests == []


def test_missing_index_raises_and_is_not_created(tmp_path, capsys, fake_ollama):
    path = str(tmp_path / "missing.db")
    with pytest.raises(IndexUnavailableError) as excinfo:
        _retrieve(path, "handshake", 5)
    assert str(excinfo.value) == f"Index not found: {path!r}. Run rfc-ingest to build it."
    assert not os.path.exists(path)
    assert capsys.readouterr() == ("", "")
    assert fake_ollama.requests == []


def test_index_without_vectors_says_to_run_ingest_again(tmp_path, fake_ollama):
    path = str(tmp_path / "index.db")
    build_index(CHUNKS, {"embedding_model_name": "nomic-embed-text"}, path)
    with pytest.raises(IndexUnavailableError, match=r"has no vectors.*Run rfc-ingest again"):
        _retrieve(path, "handshake")
    assert fake_ollama.requests == []


def test_replaced_model_names_both_digests(index_path, fake_ollama):
    fake_ollama.models["nomic-embed-text"] = "0123456789abcdef"
    with pytest.raises(IndexUnavailableError) as excinfo:
        _retrieve(index_path, "handshake")
    assert "digest fake0digest" in str(excinfo.value)
    assert "Ollama now has digest 0123456789ab" in str(excinfo.value)
    assert "Run rfc-ingest again" in str(excinfo.value)
    assert fake_ollama.embedded[-1:] != ["search_query: handshake"]


def test_unreachable_ollama_is_model_unavailable(index_path, fake_ollama):
    fake_ollama.reachable = False
    with pytest.raises(ModelUnavailableError, match=r"Can't reach Ollama at http://ollama\.test:11434"):
        _retrieve(index_path, "handshake")


def test_missing_model_is_model_unavailable(index_path, fake_ollama):
    del fake_ollama.models["nomic-embed-text"]
    with pytest.raises(ModelUnavailableError, match="ollama pull nomic-embed-text"):
        _retrieve(index_path, "handshake")


def test_question_too_long_is_model_unavailable(index_path, fake_ollama):
    fake_ollama.max_tokens = 2
    with pytest.raises(ModelUnavailableError, match="can't embed the question whole"):
        _retrieve(index_path, "a question that is far too long")


def test_the_method_is_vector():
    assert retriever.METHOD == "vector"


def test_a_shallower_retrieval_is_the_start_of_a_deeper_one(tmp_path):
    """Every chunk has the same vector, so the order among ties decides which come first."""
    ties = [_chunk(9110, f"1.{n}", "Same title", "The same handshake text.") for n in range(30, 0, -1)]
    path = build_vector_index(ties, tmp_path / "index.db")
    deep = _retrieve(path, "handshake", 20)
    shallow = _retrieve(path, "handshake", 5)
    assert len(deep) == 20
    assert _ids(shallow) == _ids(deep)[:5]
