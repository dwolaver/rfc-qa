import logging
import math
import os
import pathlib
import sqlite3

import pytest
import sqlite_vec

from rfc_qa.chunk import Chunk
from rfc_qa.errors import IndexBuildError, IndexUnavailableError
from rfc_qa.retrieval.keyword_index import (
    build_index,
    list_rfcs,
    list_sections,
    obsolete_rfcs,
    read_chunks,
    read_metadata,
    read_section_texts,
    search,
    vector_search,
)

METADATA = {"embedding_model_name": "nomic-embed-text", "max_chunk_chars": 2970}


def _chunk(number, section, title, text):
    return Chunk(
        f"rfc{number}-s{section}-p0",
        number,
        f"RFC {number}",
        "tcp",
        section,
        title,
        text,
    )


CHUNKS = [
    _chunk(793, "3.4", "Establishing a connection", "The three-way handshake uses SYN segments."),
    _chunk(9293, "3.5", "Establishing a Connection", "The handshake reduces old duplicates."),
    _chunk(9110, "8.6", "Content-Length", "A sender SHOULD NOT send this field in some cases."),
    _chunk(9110, "1", "Introduction", "ECONNRESET appears only in this chunk of the index."),
]


@pytest.fixture
def index_path(tmp_path):
    path = str(tmp_path / "index.db")
    build_index(CHUNKS, METADATA, path)
    return path


def _ids(results):
    return [result.chunk.chunk_id for result in results]


# --- Building (task 4.1) ---


def test_build_writes_a_complete_index(index_path):
    handshake = search(index_path, "handshake", 10)
    assert len(handshake) == 2
    econnreset = search(index_path, "econnreset")
    assert econnreset[0].chunk == CHUNKS[3]


def test_index_records_its_configuration(index_path):
    assert read_metadata(index_path) == {
        "embedding_model_name": "nomic-embed-text",
        "max_chunk_chars": "2970",
    }


def test_build_replaces_an_existing_index(index_path):
    build_index(CHUNKS[:1], METADATA, index_path)
    assert search(index_path, "econnreset") == []


def test_failed_build_leaves_existing_index_and_no_temporary_file(index_path, tmp_path, capsys):
    capsys.readouterr()
    before = pathlib.Path(index_path).read_bytes()
    duplicate = [CHUNKS[0], CHUNKS[0]]
    with pytest.raises(IndexBuildError, match="Failed to build index") as excinfo:
        build_index(duplicate, METADATA, index_path)
    assert index_path in str(excinfo.value)
    assert isinstance(excinfo.value.__cause__, sqlite3.Error)
    assert pathlib.Path(index_path).read_bytes() == before
    assert os.listdir(tmp_path) == ["index.db"]
    assert capsys.readouterr() == ("", "")


def test_build_in_missing_directory_is_an_index_build_error(tmp_path, capsys):
    path = str(tmp_path / "missing" / "index.db")
    with pytest.raises(IndexBuildError, match="Failed to build index") as excinfo:
        build_index(CHUNKS, METADATA, path)
    assert path in str(excinfo.value)
    assert isinstance(excinfo.value.__cause__, OSError)
    assert os.listdir(tmp_path) == []
    assert capsys.readouterr() == ("", "")


# --- Searching (task 4.2) ---


def test_exact_term_returns_its_chunk_first(index_path):
    assert _ids(search(index_path, "ECONNRESET"))[0] == "rfc9110-s1-p0"


def test_results_carry_metadata_and_scores(index_path):
    results = search(index_path, "handshake")
    result = results[0]
    assert result.chunk.rfc_title.startswith("RFC ")
    assert result.chunk.section_title
    assert result.score > 0


def test_stemming_matches_word_forms(index_path):
    assert "rfc793-s3.4-p0" in _ids(search(index_path, "establish"))


def test_title_match_ranks_above_body_match(tmp_path):
    path = str(tmp_path / "index.db")
    filler = "padding words go here to keep both of these chunks the same length"
    chunks = [
        _chunk(1, "1", "Other Topic", "congestion " + filler),
        _chunk(2, "1", "Congestion", "unrelated " + filler),
    ]
    build_index(chunks, METADATA, path)
    assert _ids(search(path, "congestion"))[0] == "rfc2-s1-p0"


def test_limit(index_path):
    results = search(index_path, "the handshake field index", 2)
    assert len(results) == 2


def test_zero_limit_returns_nothing(index_path):
    assert search(index_path, "handshake", 0) == []


@pytest.mark.parametrize(
    "query",
    [
        "Content-Length",
        '"HTTP/2',
        'handshake"',
        "a AND",
        "NOT",
        "(unbalanced",
        "col:umn",
        "*",
        "^x",
        "NEAR(a b)",
        "it's",
        "--",
        "chunks_fts",
    ],
)
def test_query_text_is_never_read_as_syntax(index_path, query):
    assert isinstance(search(index_path, query), list)


def test_operator_words_are_plain_terms(index_path):
    assert _ids(search(index_path, "NOT handshake"))[:1] != []
    assert "rfc9110-s8.6-p0" in _ids(search(index_path, "NOT", 10))


def test_hyphenated_term_finds_the_title(index_path):
    assert _ids(search(index_path, "Content-Length"))[0] == "rfc9110-s8.6-p0"


def test_no_matches_is_empty(index_path):
    assert search(index_path, "zzzzqqqq") == []


def test_query_with_no_tokens_is_empty(index_path):
    assert search(index_path, "!!! ---") == []


# --- Vectors ---

# Unit vectors in two dimensions, at decreasing similarity to (1, 0).
VECTORS = [[1.0, 0.0], [0.6, 0.8], [0.0, 1.0], [0.8, 0.6]]


def _unit(x, y):
    length = math.hypot(x, y)
    return [x / length, y / length]


@pytest.fixture
def vector_index(tmp_path):
    path = str(tmp_path / "index.db")
    build_index(CHUNKS, METADATA, path, vectors=VECTORS)
    return path


def test_build_writes_one_vector_for_each_chunk_in_the_same_file(vector_index, tmp_path):
    connection = sqlite3.connect(vector_index)
    try:
        rows = connection.execute(
            "SELECT c.chunk_id, length(v.embedding) FROM chunk_vectors AS v JOIN chunks AS c ON c.id = v.id"
        ).fetchall()
    finally:
        connection.close()
    assert sorted(rows) == sorted((chunk.chunk_id, 2 * 4) for chunk in CHUNKS)
    assert os.listdir(tmp_path) == ["index.db"]


def test_build_needs_a_vector_for_each_chunk(tmp_path):
    with pytest.raises(ValueError, match="Got 3 vectors for 4 chunks"):
        build_index(CHUNKS, METADATA, str(tmp_path / "index.db"), vectors=VECTORS[:3])
    assert os.listdir(tmp_path) == []


def test_failed_vector_build_leaves_existing_index_and_no_temporary_file(vector_index, tmp_path):
    before = pathlib.Path(vector_index).read_bytes()
    with pytest.raises(IndexBuildError):
        build_index([CHUNKS[0], CHUNKS[0]], METADATA, vector_index, vectors=VECTORS[:2])
    assert pathlib.Path(vector_index).read_bytes() == before
    assert os.listdir(tmp_path) == ["index.db"]


def test_vector_search_ranks_by_similarity(vector_index):
    results = vector_search(vector_index, [1.0, 0.0], 4)
    assert _ids(results) == [CHUNKS[i].chunk_id for i in (0, 3, 1, 2)]
    assert [round(result.score, 6) for result in results] == [1.0, 0.8, 0.6, 0.0]


def test_vector_search_breaks_ties_by_chunk_id(tmp_path):
    path = str(tmp_path / "index.db")
    same = _unit(1, 1)
    build_index(CHUNKS, METADATA, path, vectors=[same, same, same, same])
    assert _ids(vector_search(path, [1.0, 0.0], 4)) == sorted(chunk.chunk_id for chunk in CHUNKS)


def test_deeper_vector_search_extends_a_shallower_one(tmp_path):
    path = str(tmp_path / "index.db")
    vectors = [_unit(1, 1), _unit(1, 1), [1.0, 0.0], _unit(1, 1)]
    build_index(CHUNKS, METADATA, path, vectors=vectors)
    for depth in range(1, 5):
        assert vector_search(path, [0.0, 1.0], depth) == vector_search(path, [0.0, 1.0], 4)[:depth]


def test_vector_search_with_zero_limit_is_empty(vector_index):
    assert vector_search(vector_index, [1.0, 0.0], 0) == []


def test_index_without_vectors_says_to_run_ingest_again(index_path):
    with pytest.raises(IndexUnavailableError) as excinfo:
        vector_search(index_path, [1.0, 0.0], 5)
    assert str(excinfo.value) == (
        f"The index at {index_path!r} has no vectors, because it was built before vector search. "
        "Run rfc-ingest again to rebuild it."
    )


def test_python_without_extension_loading_is_explained(vector_index, monkeypatch):
    def refuse(connection):
        raise AttributeError("'sqlite3.Connection' object has no attribute 'enable_load_extension'")

    monkeypatch.setattr(sqlite_vec, "load", refuse)
    with pytest.raises(IndexUnavailableError, match="sqlite3 module can't load"):
        vector_search(vector_index, [1.0, 0.0], 5)


# --- Listing sections ---


def test_list_sections_gives_each_section_once(tmp_path):
    second = Chunk("rfc9110-s8.6-p1", 9110, "RFC 9110", "tcp", "8.6", "Content-Length", "More text.")
    path = str(tmp_path / "index.db")
    build_index([*CHUNKS, second], METADATA, path)
    assert list_sections(path) == {(793, "3.4"), (9293, "3.5"), (9110, "8.6"), (9110, "1")}


def test_list_rfcs_gives_each_rfc_once_in_order(tmp_path):
    second = Chunk("rfc9110-s8.6-p1", 9110, "RFC 9110", "tcp", "8.6", "Content-Length", "More text.")
    http = Chunk("rfc7230-s1-p0", 7230, "HTTP/1.1 Message Syntax", "http", "1", "Introduction", "Text.")
    path = str(tmp_path / "index.db")
    build_index([*CHUNKS, second, http], METADATA, path)
    assert list_rfcs(path) == [
        (793, "RFC 793", "tcp"),
        (7230, "HTTP/1.1 Message Syntax", "http"),
        (9110, "RFC 9110", "tcp"),
        (9293, "RFC 9293", "tcp"),
    ]


def test_list_rfcs_of_an_empty_index(tmp_path):
    path = str(tmp_path / "index.db")
    build_index([], METADATA, path)
    assert list_rfcs(path) == []


def test_list_sections_of_an_empty_index(tmp_path):
    path = str(tmp_path / "index.db")
    build_index([], METADATA, path)
    assert list_sections(path) == set()


def test_read_section_texts_joins_a_sections_chunks_in_order(tmp_path):
    first = Chunk("rfc9110-s8.6-p0", 9110, "RFC 9110", "http", "8.6", "Content-Length", "First part.")
    second = Chunk("rfc9110-s8.6-p1", 9110, "RFC 9110", "http", "8.6", "Content-Length", "Second part.")
    other = Chunk("rfc9110-s1-p0", 9110, "RFC 9110", "http", "1", "Introduction", "Intro.")
    path = str(tmp_path / "index.db")
    build_index([first, other, second], METADATA, path)
    assert read_section_texts(path) == {(9110, "8.6"): "First part.\nSecond part.", (9110, "1"): "Intro."}


def test_read_section_texts_of_an_empty_index(tmp_path):
    path = str(tmp_path / "index.db")
    build_index([], METADATA, path)
    assert read_section_texts(path) == {}


def test_read_chunks_returns_every_chunk_in_index_order(index_path):
    assert read_chunks(index_path) == CHUNKS


def test_read_chunks_of_an_empty_index(tmp_path):
    path = str(tmp_path / "index.db")
    build_index([], METADATA, path)
    assert read_chunks(path) == []


@pytest.mark.parametrize(
    "read",
    [
        lambda path: search(path, "handshake"),
        lambda path: vector_search(path, [1.0, 0.0], 5),
        read_metadata,
        list_rfcs,
        list_sections,
        read_section_texts,
        read_chunks,
    ],
)
def test_missing_index_raises_and_is_not_created(tmp_path, capsys, read):
    path = str(tmp_path / "missing.db")
    with pytest.raises(IndexUnavailableError) as excinfo:
        read(path)
    assert str(excinfo.value) == f"Index not found: {path!r}. Run rfc-ingest to build it."
    assert not os.path.exists(path)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(
    ("read", "action"),
    [
        (lambda path: search(path, "handshake"), "search"),
        (lambda path: vector_search(path, [1.0, 0.0], 5), "search"),
        (read_metadata, "read"),
        (list_rfcs, "read"),
        (list_sections, "read"),
        (read_chunks, "read"),
    ],
)
def test_unreadable_index_raises_with_the_database_error(tmp_path, capsys, read, action):
    path = tmp_path / "index.db"
    content = b"this is not a database at all, but it is long enough to be read"
    path.write_bytes(content)
    with pytest.raises(IndexUnavailableError) as excinfo:
        read(str(path))
    message = str(excinfo.value)
    assert message.startswith(f"Failed to {action} index {str(path)!r}: ")
    assert message.endswith("Rebuild it with rfc-ingest.")
    assert isinstance(excinfo.value.__cause__, sqlite3.Error)
    assert path.read_bytes() == content
    assert os.listdir(tmp_path) == ["index.db"]
    assert capsys.readouterr() == ("", "")


# --- Logging ---


def _index_records(caplog):
    return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == "rfc_qa.retrieval.keyword_index"]


def test_build_is_logged(tmp_path, caplog):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    path = str(tmp_path / "index.db")
    build_index(iter(CHUNKS), METADATA, path)
    assert _index_records(caplog) == [(logging.INFO, f"Writing 4 chunks to the index at {path!r}")]
    assert len(search(path, "handshake", 10)) == 2


@pytest.mark.parametrize(
    ("text", "limit", "count"), [("handshake", 10, 2), ("zzzzqqqq", 5, 0), ("!!!", 5, 0)]
)
def test_search_is_logged(index_path, caplog, text, limit, count):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    search(index_path, text, limit)
    assert _index_records(caplog) == [
        (
            logging.DEBUG,
            f"Searched {index_path!r} for {len(text)} characters (limit {limit}): {count} results",
        )
    ]


def test_missing_index_is_raised_not_logged(tmp_path, caplog):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    with pytest.raises(IndexUnavailableError) as excinfo:
        search(str(tmp_path / "missing.db"), "handshake")
    assert _index_records(caplog) == []
    assert all(str(excinfo.value) not in record.getMessage() for record in caplog.records)


# --- Which RFCs are obsolete ---


def test_obsolete_rfcs_round_trip(tmp_path):
    path = str(tmp_path / "index.db")
    build_index(CHUNKS, METADATA, path, obsolete={7540: [9113], 5246: [8446, 9846]})
    assert obsolete_rfcs(path) == {7540: frozenset({9113}), 5246: frozenset({8446, 9846})}


def test_index_without_obsolete_pairs_records_none(index_path):
    assert obsolete_rfcs(index_path) == {}


def test_index_without_status_says_to_run_ingest_again(index_path):
    connection = sqlite3.connect(index_path)
    connection.execute("DROP TABLE obsolete_rfcs")
    connection.commit()
    connection.close()
    with pytest.raises(IndexUnavailableError) as excinfo:
        obsolete_rfcs(index_path)
    assert str(excinfo.value) == (
        f"The index at {index_path!r} doesn't record which RFCs are obsolete, because it was built "
        "before status-aware ranking. Run rfc-ingest again to rebuild it."
    )
