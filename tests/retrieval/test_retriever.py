import os
import sqlite3

import pytest

from rfc_qa import embedding
from rfc_qa.chunk import Chunk
from rfc_qa.errors import IndexUnavailableError, ModelUnavailableError
from rfc_qa.retrieval import retriever
from rfc_qa.retrieval.keyword_index import SearchResult, build_index, search, vector_search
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


def test_an_index_from_before_the_heading_setting_is_still_retrieved_from(tmp_path):
    """Design Decision 3: retrieval doesn't read embedding_heading, so an older index keeps working."""
    path = build_vector_index(CHUNKS, tmp_path / "index.db", {"embedding_heading": None})
    assert _ids(_retrieve(path, "What does 404 mean?", 1)) == ["rfc9110-s15.5.5-p0"]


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


def test_the_methods():
    assert retriever.METHODS == ("vector", "keyword", "hybrid")
    assert retriever.METHOD in retriever.METHODS


def test_default_method_is_vector(index_path):
    assert _retrieve(index_path, "body size") == retriever.retrieve(
        index_path, "body size", 20, TEST_SERVICE, method="vector"
    )


def test_keyword_method_needs_no_ollama(index_path, fake_ollama):
    fake_ollama.reachable = False
    fake_ollama.requests.clear()
    results = retriever.retrieve(index_path, "Content-Length", 5, TEST_SERVICE, method="keyword")
    assert results == search(index_path, "Content-Length", 5)
    assert _ids(results) == ["rfc9110-s8.6-p0"]
    assert fake_ollama.requests == []


def test_unknown_method_is_rejected_naming_the_methods(index_path):
    with pytest.raises(ValueError, match=r"'semantic'.*vector, keyword, hybrid"):
        retriever.retrieve(index_path, "handshake", 5, TEST_SERVICE, method="semantic")


def _result(chunk_id):
    return SearchResult(Chunk(chunk_id, 1, "RFC 1", "http", "1", "Title", "Text."), 0.0)


def _ranking(*chunk_ids):
    return [_result(chunk_id) for chunk_id in chunk_ids]


def _scores(results):
    return {result.chunk.chunk_id: result.score for result in results}


def test_fused_score_of_a_chunk_found_by_both():
    settings = retriever.HybridSettings(fusion_k=60, vector_weight=1)
    fused = retriever.fuse(_ranking("a", "b"), _ranking("c", "d", "a"), settings, 10)
    assert _scores(fused)["a"] == pytest.approx(1 / 61 + 1 / 63)


def test_fused_score_of_a_chunk_found_by_one():
    settings = retriever.HybridSettings(fusion_k=60, vector_weight=2)
    fused = retriever.fuse(_ranking("a", "b"), _ranking("c"), settings, 10)
    assert _scores(fused)["b"] == pytest.approx(2 / 62)
    assert _scores(fused)["c"] == pytest.approx(1 / 61)


def test_fused_results_are_best_first_with_ties_by_chunk_id():
    settings = retriever.HybridSettings(fusion_k=60, vector_weight=1)
    fused = retriever.fuse(_ranking("z", "y"), _ranking("b", "y"), settings, 10)
    assert _ids(fused) == ["y", "b", "z"]
    assert fused[1].score == fused[2].score


def test_fused_without_keyword_results_keeps_the_vector_order():
    settings = retriever.HybridSettings(fusion_k=10, vector_weight=2)
    fused = retriever.fuse(_ranking("m", "c", "x", "a"), [], settings, 10)
    assert _ids(fused) == ["m", "c", "x", "a"]


def test_fused_results_are_at_most_the_union():
    settings = retriever.HybridSettings(fusion_k=60, vector_weight=1)
    fused = retriever.fuse(_ranking("a", "b"), _ranking("b", "c"), settings, 50)
    assert sorted(_ids(fused)) == ["a", "b", "c"]
    assert retriever.fuse(_ranking("a", "b"), _ranking("b", "c"), settings, 2) == fused[:2]


def _hybrid(path, question, limit=20, settings=retriever.HYBRID_SETTINGS):
    return retriever.retrieve(path, question, limit, TEST_SERVICE, method="hybrid", hybrid_settings=settings)


def test_hybrid_fuses_the_first_20_of_each_method(index_path):
    question = "connection handshake"
    settings = retriever.HybridSettings(fusion_k=10, vector_weight=2)
    vector_results = _retrieve(index_path, question, retriever.FUSION_DEPTH)
    keyword_results = search(index_path, question, retriever.FUSION_DEPTH)
    assert _hybrid(index_path, question, 3, settings) == retriever.fuse(
        vector_results, keyword_results, settings, 3
    )


@pytest.mark.parametrize("question", ["", "   "])
def test_hybrid_blank_question_is_empty_without_calling_ollama(index_path, fake_ollama, question):
    fake_ollama.requests.clear()
    assert _hybrid(index_path, question) == []
    assert fake_ollama.requests == []


def test_hybrid_without_keyword_matches_is_the_vector_ranking(index_path):
    assert _ids(_hybrid(index_path, "zzzzqqqq")) == _ids(_retrieve(index_path, "zzzzqqqq"))


def test_a_shallower_hybrid_retrieval_is_the_start_of_a_deeper_one(tmp_path):
    chunks = [_chunk(9110, f"1.{n}", f"Title {n % 3}", f"Handshake text {n % 4}.") for n in range(30, 0, -1)]
    path = build_vector_index(chunks, tmp_path / "index.db")
    deep = _hybrid(path, "handshake title text", 20)
    shallow = _hybrid(path, "handshake title text", 5)
    assert len(deep) == 20
    assert _ids(shallow) == _ids(deep)[:5]


@pytest.mark.parametrize("method", ["vector", "hybrid"])
def test_a_method_that_embeds_needs_a_service(index_path, method):
    with pytest.raises(ValueError, match="needs an embedding service"):
        retriever.retrieve(index_path, "handshake", 5, None, method=method)


def test_keyword_needs_no_service(index_path):
    assert _ids(retriever.retrieve(index_path, "Content-Length", 5, None, method="keyword")) == [
        "rfc9110-s8.6-p0"
    ]


# --- The RFCs a question names ---


@pytest.mark.parametrize(
    ("question", "named"),
    [
        ("According to RFC 8446, what is the client's first message?", {8446}),
        ("Compare RFC 2616 and rfc7230", {2616, 7230}),
        ("In RFCs 7231, 7232 or 7233, how is a range requested?", {7231, 7232, 7233}),
        ("In RFC 7231, 7232, or 7233?", {7231, 7232, 7233}),
        ("What did RFC-7540 say about priority?", {7540}),
        ("Is RFC 7230/7231 & RFC 7232 current?", {7230, 7231, 7232}),
        ("Is 2616 still in use?", set()),
        ("How does TLS 1.2 start a handshake?", set()),
    ],
)
def test_named_rfcs(question, named):
    assert retriever.named_rfcs(question) == named


# --- Moving obsolete RFCs down ---


def _from(*rfc_numbers):
    """One result per RFC number, each with a distinct chunk ID in the order given."""
    return [
        SearchResult(Chunk(f"rfc{n}-s{i}-p0", n, f"RFC {n}", "http", str(i), "Title", "Text."), 0.0)
        for i, n in enumerate(rfc_numbers)
    ]


def test_obsolete_results_move_below_current_ones_in_their_own_order():
    results = _from(7540, 9113, 7540, 9113)
    demoted = retriever.demote_obsolete(results, {7540}, set())
    assert demoted == [results[1], results[3], results[0], results[2]]


def test_a_named_obsolete_rfc_keeps_its_place_among_current_ones():
    results = _from(2246, 4346, 8446, 8446, 9846)
    demoted = retriever.demote_obsolete(results, {2246, 4346, 8446}, {8446})
    assert demoted == [results[2], results[3], results[4], results[0], results[1]]


def test_fewer_than_five_current_results_are_followed_by_the_best_obsolete_ones():
    results = _from(*([793] * 17 + [9293] * 3))
    demoted = retriever.demote_obsolete(results, {793}, set())
    assert demoted[:5] == [results[17], results[18], results[19], results[0], results[1]]


def test_results_past_the_window_keep_their_order():
    results = _from(*([793] * 20 + [9293] * 10))
    demoted = retriever.demote_obsolete(results, {793}, set())
    assert demoted[retriever.STATUS_WINDOW :] == results[retriever.STATUS_WINDOW :]
    assert retriever.STATUS_WINDOW == 20


# --- Status-aware retrieval ---

STATUS_CHUNKS = [
    _chunk(793, "3.4", "Establishing a connection", "The three-way handshake uses SYN segments."),
    _chunk(9293, "3.5", "Establishing a Connection", "The handshake reduces old duplicates."),
]


@pytest.fixture
def status_index(tmp_path):
    return build_vector_index(STATUS_CHUNKS, tmp_path / "index.db", obsolete={793: [9293]})


def _numbers(results):
    return [result.chunk.rfc_number for result in results]


def test_status_aware_ranking_is_on_by_default():
    assert retriever.STATUS_AWARE is True


@pytest.mark.parametrize("method", retriever.METHODS)
def test_status_aware_ranking_moves_the_obsolete_rfc_down(status_index, method):
    question = "three-way handshake SYN segments"
    off = retriever.retrieve(status_index, question, 20, TEST_SERVICE, method=method, status_aware=False)
    on = retriever.retrieve(status_index, question, 20, TEST_SERVICE, method=method, status_aware=True)
    assert _numbers(off)[0] == 793
    assert _numbers(on) == [9293, 793]
    assert on == retriever.demote_obsolete(off, {793}, set())


def test_turned_off_is_exactly_the_method(status_index):
    question = "three-way handshake SYN segments"
    assert retriever.retrieve(status_index, question, 20, TEST_SERVICE, status_aware=False) == (
        retriever.retrieve(status_index, question, 20, TEST_SERVICE, method="vector", status_aware=False)
    )
    assert retriever.retrieve(status_index, question, 20, TEST_SERVICE) == (
        retriever.retrieve(status_index, question, 20, TEST_SERVICE, status_aware=True)
    )


def test_a_named_rfc_is_not_moved_down(status_index):
    results = retriever.retrieve(
        status_index,
        "In RFC 793, how does the three-way handshake use SYN segments?",
        20,
        TEST_SERVICE,
        status_aware=True,
    )
    assert _numbers(results)[0] == 793


def test_keyword_with_status_needs_no_ollama(status_index, fake_ollama):
    fake_ollama.reachable = False
    fake_ollama.requests.clear()
    question = "handshake connection"
    off = retriever.retrieve(status_index, question, 5, None, method="keyword", status_aware=False)
    on = retriever.retrieve(status_index, question, 5, None, method="keyword", status_aware=True)
    assert sorted(_numbers(off)) == [793, 9293]
    assert _numbers(on) == [9293, 793]
    assert fake_ollama.requests == []


def test_a_shallower_status_aware_retrieval_is_the_start_of_a_deeper_one(tmp_path):
    ties = [
        _chunk(793 if n % 2 else 9293, f"1.{n}", "Same title", "The same handshake text.") for n in range(30)
    ]
    path = build_vector_index(ties, tmp_path / "index.db", obsolete={793: [9293]})
    deep = retriever.retrieve(path, "handshake", 20, TEST_SERVICE, status_aware=True)
    for limit in (1, 5, 12):
        assert retriever.retrieve(path, "handshake", limit, TEST_SERVICE, status_aware=True) == deep[:limit]


def test_index_without_status_fails_before_calling_ollama(index_path, fake_ollama):
    connection = sqlite3.connect(index_path)
    connection.execute("DROP TABLE obsolete_rfcs")
    connection.commit()
    connection.close()
    fake_ollama.requests.clear()
    with pytest.raises(IndexUnavailableError, match=r"before status-aware ranking\. Run rfc-ingest again"):
        retriever.retrieve(index_path, "handshake", 5, TEST_SERVICE, status_aware=True)
    assert fake_ollama.requests == []


def test_method_names():
    assert retriever.method_name("vector", False) == "vector"
    assert retriever.method_name("vector", True) == "vector+status"
    assert retriever.method_name("hybrid", True) == "hybrid+status"
    assert retriever.method_name() == ("vector+status" if retriever.STATUS_AWARE else "vector")
