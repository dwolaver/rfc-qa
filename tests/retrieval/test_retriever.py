import os

import pytest

from rfc_qa.chunk import Chunk
from rfc_qa.errors import IndexUnavailableError
from rfc_qa.retrieval import retriever
from rfc_qa.retrieval.keyword_index import build_index, search

METADATA = {"embedding_model_name": "nomic-embed-text"}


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
    path = str(tmp_path / "index.db")
    build_index(CHUNKS, METADATA, path)
    return path


def _ids(results):
    return [result.chunk.chunk_id for result in results]


@pytest.mark.parametrize("question", ["How is a connection established?", "What does 404 mean?", "body size"])
def test_same_order_as_keyword_search(index_path, question):
    assert retriever.retrieve(index_path, question, 20) == search(index_path, question, 20)


def test_no_matches(index_path):
    assert retriever.retrieve(index_path, "zzzzqqqq", 20) == []


def test_missing_index_raises_and_is_not_created(tmp_path, capsys):
    path = str(tmp_path / "missing.db")
    with pytest.raises(IndexUnavailableError) as excinfo:
        retriever.retrieve(path, "handshake", 5)
    assert str(excinfo.value) == f"Index not found: {path!r}. Run rfc-ingest to build it."
    assert not os.path.exists(path)
    assert capsys.readouterr() == ("", "")


def test_the_method_is_keyword():
    assert retriever.METHOD == "keyword"


def test_a_shallower_retrieval_is_the_start_of_a_deeper_one(tmp_path):
    """Every chunk matches equally, so the order among ties decides which come first."""
    path = str(tmp_path / "index.db")
    ties = [_chunk(9110, f"1.{n}", "Same title", "The same handshake text.") for n in range(30, 0, -1)]
    build_index(ties, METADATA, path)
    deep = retriever.retrieve(path, "handshake", 20)
    shallow = retriever.retrieve(path, "handshake", 5)
    assert len(deep) == 20
    assert _ids(shallow) == _ids(deep)[:5]
