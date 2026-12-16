import json
import os
import re
import textwrap
import zlib
from dataclasses import replace

import pytest
import requests

from rfc_qa import paths
from rfc_qa.chunk import Chunk
from rfc_qa.ingestion.ingest import load_config
from rfc_qa.retrieval.keyword_index import SearchResult, build_index
from scripts import compare_embeddings
from scripts.candidate_test import (
    CURRENT,
    FAIL,
    INFORMATION,
    NOT_TESTED,
    PASS,
    TESTED,
    Ranking,
    fixed_sequence,
    gains_and_losses,
    guardrails,
    sign_test_p,
)
from scripts.compare_embeddings import (
    BATCH_SIZE,
    HEADING_LINE,
    HEADING_NONE,
    HEADING_TITLE,
    VARIANTS,
    Fusion,
    ModelInfo,
    Ollama,
    Variant,
    cache_path,
    chunk_text,
    chunk_vectors,
    demote,
    describe_roles,
    embed_questions,
    file_sha256,
    find_variant,
    format_test,
    fuse,
    in_sequence,
    main,
    normalize,
    question_text,
    rank_chunks,
    recovered,
    selected_entries,
)
from scripts.score_retrieval import Label, Question, Score, summarize
from tests.conftest import query_config, write_toml

CHUNK = Chunk("rfc9110-s15.5.5-p0", 9110, "HTTP Semantics", "http", "15.5.5", "404 Not Found", "No page.")
QUESTION = Question("not-found", "direct", "What does a 404 mean?", (Label(9110, "15.5.5", "q"),), ())


# The roles and order compare-more-embeddings tested in (#51), before the index switched: the current
# variant, then three tested candidates in order. The tests of the fixed sequence run on this table.
ROLES_IN_51 = {
    "nomic-embed-text": CURRENT,
    "embeddinggemma/title": TESTED,
    "embeddinggemma-2:270m": TESTED,
    "nomic-embed-text + embeddinggemma": TESTED,
}


@pytest.fixture
def table_in_51(monkeypatch):
    """The variant table as #51 ran it, with its current variant and its three tested candidates."""
    first = [replace(entry, role=ROLES_IN_51[entry.name]) for entry in VARIANTS if entry.name in ROLES_IN_51]
    first.sort(key=lambda entry: list(ROLES_IN_51).index(entry.name))
    rest = [entry for entry in VARIANTS if entry.name not in ROLES_IN_51]
    monkeypatch.setattr(compare_embeddings, "VARIANTS", (*first, *rest))


def _variant(name: str) -> Variant:
    """The table's variant named ``name``, which must be a variant rather than a fusion."""
    entry = find_variant(name)
    assert isinstance(entry, Variant)
    return entry


def _chunk(chunk_id, rfc=9110, section="1"):
    return Chunk(chunk_id, rfc, "Title", "http", section, "Heading", "Text.")


def _results(*chunk_ids):
    return [SearchResult(_chunk(chunk_id), 0.0) for chunk_id in chunk_ids]


def _ids(results):
    return [result.chunk.chunk_id for result in results]


# --- Variants and the text embedded (task 2.1) ---


def test_every_variant_in_the_table_has_a_unique_name():
    names = [variant.name for variant in VARIANTS]
    assert len(names) == len(set(names))
    assert names[0] == "embeddinggemma/title"


def test_the_nomic_variants_measure_the_prefixes_and_the_heading():
    full, no_prefix, no_heading, rfc_title = (
        _variant(f"nomic-embed-text{suffix}") for suffix in ("", "/no-prefix", "/no-heading", "/rfc-title")
    )
    assert (full.chunk_prefix, full.question_prefix, full.heading, full.rfc_title) == (
        "search_document: ",
        "search_query: ",
        HEADING_LINE,
        False,
    )
    assert (no_prefix.chunk_prefix, no_prefix.question_prefix, no_prefix.heading) == ("", "", HEADING_LINE)
    assert (no_heading.chunk_prefix, no_heading.heading) == ("search_document: ", HEADING_NONE)
    assert (rfc_title.chunk_prefix, rfc_title.heading, rfc_title.rfc_title) == (
        "search_document: ",
        HEADING_LINE,
        True,
    )
    assert {v.model for v in (full, no_prefix, no_heading, rfc_title)} == {"nomic-embed-text"}


def test_the_current_variant_is_the_one_the_index_is_built_with():
    """switch-embedding-model design Decision 7: embeddinggemma/title is current, and nothing is tested."""
    assert [entry.name for entry in VARIANTS if entry.role == CURRENT] == ["embeddinggemma/title"]
    assert [entry.name for entry in VARIANTS if entry.role == TESTED] == []
    assert all(entry.role in (CURRENT, INFORMATION) for entry in VARIANTS)


def test_the_current_variant_embeds_as_the_packaged_configuration_does():
    current = _variant("embeddinggemma/title")
    config = load_config(paths.packaged_config_dir() / paths.INGEST_CONFIG_FILE)
    assert current.model == config.embedding_model_name
    assert (current.chunk_prefix, current.question_prefix) == (config.document_prefix, config.query_prefix)
    assert current.heading == config.heading
    assert not current.rfc_title


def test_the_roles_and_the_order_of_the_tested_candidates_in_51(table_in_51):
    """compare-more-embeddings design Decision 1: nomic-embed-text was current, and three candidates
    were tested in this order."""
    table = compare_embeddings.VARIANTS
    assert [entry.name for entry in table if entry.role == CURRENT] == ["nomic-embed-text"]
    assert [entry.name for entry in table if entry.role == TESTED] == [
        "embeddinggemma/title",
        "embeddinggemma-2:270m",
        "nomic-embed-text + embeddinggemma",
    ]


def test_the_fusion_names_two_variants_in_the_table():
    fusion = find_variant("nomic-embed-text + embeddinggemma")
    assert fusion == Fusion("nomic-embed-text + embeddinggemma", "nomic-embed-text", "embeddinggemma")
    assert isinstance(fusion, Fusion)
    assert all(_variant(part).in_table for part in (fusion.first, fusion.second))


def test_a_selected_fusion_runs_its_two_variants_in_table_order():
    names = [entry.name for entry in selected_entries(["nomic-embed-text + embeddinggemma", "bge-m3"])]
    assert names == ["nomic-embed-text", "nomic-embed-text + embeddinggemma", "embeddinggemma", "bge-m3"]


def _sequence(*names):
    return in_sequence(selected_entries(list(names)))


def test_every_tested_candidate_enters_the_sequence_without_a_selection(table_in_51):
    table = compare_embeddings.VARIANTS
    assert in_sequence(table) == [entry.name for entry in table if entry.role == TESTED]


def test_a_selected_fusion_alone_doesnt_start_the_sequence(table_in_51):
    """The fusion is third: with the first two not run, it is for information only."""
    assert _sequence("nomic-embed-text + embeddinggemma") == []
    roles = describe_roles(selected_entries(["nomic-embed-text + embeddinggemma"]))
    assert roles["nomic-embed-text + embeddinggemma"] == "information, an earlier tested candidate wasn't run"
    assert roles["nomic-embed-text"] == CURRENT


def test_the_second_candidate_alone_doesnt_start_the_sequence(table_in_51):
    assert _sequence("nomic-embed-text", "embeddinggemma-2:270m") == []


def test_the_first_candidate_alone_is_tested_first(table_in_51):
    assert _sequence("nomic-embed-text", "embeddinggemma/title") == ["embeddinggemma/title"]
    roles = describe_roles(selected_entries(["nomic-embed-text", "embeddinggemma/title"]))
    assert roles["embeddinggemma/title"] == "tested, 1st"


def test_the_sequence_stops_at_a_candidate_that_wasnt_run(table_in_51):
    entries = selected_entries(["embeddinggemma/title", "nomic-embed-text + embeddinggemma"])
    assert in_sequence(entries) == ["embeddinggemma/title"]
    roles = describe_roles(entries)
    assert roles["embeddinggemma/title"] == "tested, 1st"
    assert roles["nomic-embed-text + embeddinggemma"] == "information, an earlier tested candidate wasn't run"


def test_every_entry_runs_without_a_selection():
    assert selected_entries(None) == list(VARIANTS)


def test_a_model_not_in_the_table_runs_with_no_prefixes():
    assert find_variant("all-minilm") == Variant("all-minilm", "all-minilm", "", "", in_table=False)
    assert find_variant("all-minilm").role == INFORMATION


def test_the_new_models_have_their_cards_prompts():
    gemma, gemma2, title = (
        _variant(n) for n in ("embeddinggemma", "embeddinggemma-2:270m", "embeddinggemma/title")
    )
    assert (gemma2.chunk_prefix, gemma2.question_prefix) == (gemma.chunk_prefix, gemma.question_prefix)
    assert (title.model, title.heading, title.question_prefix) == (
        "embeddinggemma",
        HEADING_TITLE,
        gemma.question_prefix,
    )
    assert _variant("snowflake-arctic-embed2").question_prefix == "query: "
    assert _variant("snowflake-arctic-embed2").chunk_prefix == ""
    assert _variant("qwen3-embedding:4b").question_prefix == _variant("qwen3-embedding:0.6b").question_prefix
    assert _variant("qwen3-embedding:8b").question_prefix == _variant("qwen3-embedding:0.6b").question_prefix


def test_a_chunk_is_embedded_with_its_prefix_and_heading_line():
    variant = _variant("nomic-embed-text")
    assert chunk_text(variant, CHUNK) == "search_document: RFC 9110 section 15.5.5: 404 Not Found\nNo page."


def test_a_chunk_without_the_heading_is_its_text():
    assert chunk_text(_variant("nomic-embed-text/no-heading"), CHUNK) == "search_document: No page."


STREAM_STATES = Chunk(
    "rfc9113-s5.1-p0", 9113, "HTTP/2", "http", "5.1", "Stream States", "A stream has states."
)


def test_heading_in_the_title_field_from_the_scenario():
    assert chunk_text(_variant("embeddinggemma/title"), STREAM_STATES) == (
        "title: RFC 9113 section 5.1: Stream States | text: A stream has states."
    )


def test_rfc_title_added_from_the_scenario():
    assert chunk_text(_variant("nomic-embed-text/rfc-title"), STREAM_STATES) == (
        "search_document: RFC 9113 (HTTP/2) section 5.1: Stream States\nA stream has states."
    )


def test_the_title_field_can_carry_the_rfc_title():
    variant = Variant("t", "m", heading=HEADING_TITLE, rfc_title=True)
    assert chunk_text(variant, STREAM_STATES).startswith(
        "title: RFC 9113 (HTTP/2) section 5.1: Stream States | text: "
    )


def test_headings_dont_change_the_question_text():
    for name in ("embeddinggemma", "embeddinggemma/title"):
        assert question_text(_variant(name), QUESTION) == "task: search result | query: What does a 404 mean?"
    assert question_text(_variant("nomic-embed-text/rfc-title"), QUESTION) == (
        "search_query: What does a 404 mean?"
    )


def test_a_question_is_embedded_with_its_prefix():
    assert question_text(_variant("nomic-embed-text"), QUESTION) == "search_query: What does a 404 mean?"
    assert question_text(_variant("bge-m3"), QUESTION) == "What does a 404 mean?"


# --- Ranking (task 2.1) ---


def test_normalize_gives_unit_length():
    assert normalize([3.0, 4.0]) == [0.6, 0.8]
    assert normalize([0.0, 0.0]) == [0.0, 0.0]


def test_rank_by_similarity_with_ties_broken_by_chunk_id():
    chunks = [_chunk("c"), _chunk("b"), _chunk("a")]
    vectors = [[1.0, 0.0], [0.6, 0.8], [1.0, 0.0]]
    results = rank_chunks([1.0, 0.0], chunks, vectors)
    assert _ids(results) == ["a", "c", "b"]
    assert all(isinstance(result, SearchResult) for result in results)
    assert [result.score for result in results] == pytest.approx([1.0, 1.0, 0.6])


def test_ranking_keeps_the_search_depth():
    chunks = [_chunk(f"c{i:02}") for i in range(30)]
    assert len(rank_chunks([1.0], chunks, [[1.0]] * 30)) == 20


# --- Fusion (task 2.1) ---


def test_fused_rank_from_the_scenario():
    """One chunk ranks 1 by keyword search and is missing from the model's list; another ranks 2 in both."""
    vector = _results("v1", "both")
    keyword = _results("kw1", "both")
    fused = fuse(vector, keyword)
    assert _ids(fused)[0] == "both"
    assert _ids(fused).index("both") < _ids(fused).index("kw1")
    assert fused[0].score == pytest.approx(2 / 62)


def test_fusion_ties_are_broken_by_chunk_id():
    assert _ids(fuse(_results("b"), _results("a"))) == ["a", "b"]


def test_fusion_uses_only_each_lists_first_20():
    vector = _results(*(f"v{i:02}" for i in range(20)), "late")
    keyword = _results(*(f"k{i:02}" for i in range(20)), "late")
    fused = fuse(vector, keyword)
    assert "late" not in _ids(fused)
    assert len(fused) == 20


# --- Keyword misses found (task 2.1) ---


def test_recovered_question_from_the_scenario():
    """Keyword search misses a question; a model ranks it 3."""
    other = Question("other", "direct", "?", (Label(1, "1", "q"),), ())
    keyword = [Score(QUESTION, None), Score(other, None)]
    model = [Score(QUESTION, 3), Score(other, 12)]
    counts = recovered(keyword, model)
    assert (counts.misses, counts.found, counts.near_top) == (2, 2, 1)


def test_questions_keyword_search_finds_are_not_counted():
    counts = recovered([Score(QUESTION, 4)], [Score(QUESTION, 1)])
    assert (counts.misses, counts.found, counts.near_top) == (0, 0, 0)


# --- Status-aware ranking (task 2.1) ---


def _rfc_results(*rfcs):
    return [SearchResult(_chunk(f"rfc{rfc}-{i}", rfc=rfc), 0.0) for i, rfc in enumerate(rfcs)]


def test_status_aware_ranking_moves_obsolete_rfcs_down():
    question = Question("q", "direct", "How is a session resumed?", (Label(9846, "1", "q"),), ())
    results = demote(_rfc_results(8446, 9846, 8446, 9110), question, {8446})
    assert [r.chunk.rfc_number for r in results] == [9846, 9110, 8446, 8446]


def test_an_obsolete_rfc_named_in_the_question_keeps_its_place():
    """The spec's "Obsolete RFC named in the question" scenario."""
    question = Question(
        "q", "version-specific", "How does RFC 8446 resume a session?", (Label(8446, "1", "q"),), ()
    )
    results = demote(_rfc_results(8446, 9846), question, {8446})
    assert [r.chunk.rfc_number for r in results] == [8446, 9846]


def test_status_aware_ranking_off_leaves_the_ranking():
    question = Question("q", "direct", "How is a session resumed?", (Label(9846, "1", "q"),), ())
    results = _rfc_results(8446, 9846)
    assert demote(results, question, None) == results


# --- The test (task 2.4) ---


def _scores(ranks):
    return [
        Score(Question(f"q{i}", "direct", "?", (Label(1, "1", "q"),), ()), rank)
        for i, rank in enumerate(ranks)
    ]


def test_the_sign_test_against_a_hand_count():
    assert sign_test_p(4, 0) == 0.0625
    assert sign_test_p(10, 6) == pytest.approx(0.2272, abs=1e-4)
    assert sign_test_p(12, 4) == pytest.approx(0.0384, abs=1e-4)
    assert sign_test_p(0, 3) == 1.0


def test_no_disagreements_from_the_scenario():
    result = gains_and_losses(_scores([1, None, 7]), _scores([2, None, 9]))
    assert (result.gained, result.lost, result.p_value) == ([], [], 1.0)
    assert fixed_sequence([result.p_value]) == [FAIL]


def test_gains_and_losses_count_the_first_5():
    current = _scores([1, 6, None, 3, 5])
    candidate = _scores([2, 5, 4, 7, None])
    result = gains_and_losses(current, candidate)
    assert (result.gained, result.lost) == (["q1", "q2"], ["q3", "q4"])


def test_gains_and_losses_need_the_same_questions():
    with pytest.raises(ValueError, match="same questions"):
        gains_and_losses(_scores([1]), _scores([1, 2]))


def test_four_gained_none_lost_from_the_scenario():
    """It fails, and every tested candidate after it isn't tested."""
    assert fixed_sequence([sign_test_p(4, 0), 0.001, 0.001]) == [FAIL, NOT_TESTED, NOT_TESTED]


def test_sequence_passes_then_stops_from_the_scenario():
    assert fixed_sequence([0.01, 0.07, 0.001]) == [PASS, FAIL, NOT_TESTED]


def test_every_candidate_in_the_sequence_can_pass():
    assert fixed_sequence([0.05, 0.01, 0.049]) == [PASS, PASS, PASS]
    assert fixed_sequence([]) == []


def _ranking(name, ranks, traps_caught=0):
    """A ranking of len(ranks) direct questions, plus stale-trap questions with ``traps_caught`` caught."""
    scores = _scores(ranks)
    trap = Question("trap", "stale-trap", "?", (Label(1, "1", "q"),), (Label(2, "1", "q", 1),))
    scores += [Score(trap, None, 1 if i < traps_caught else None) for i in range(4)]
    return Ranking(name, scores, summarize(scores))


def test_pass_with_a_higher_trap_rate_from_the_scenario():
    current = _ranking("current", [1] * 4, traps_caught=1)
    candidate = _ranking("candidate", [1] * 4, traps_caught=3)
    assert guardrails(current.summary, candidate.summary) == ["trap rate 3/4 against 1/4"]


def test_a_lower_mrr_is_named_with_both_values():
    current = _ranking("current", [1, 1, 1, 1])
    candidate = _ranking("candidate", [2, 2, 2, 2])
    assert guardrails(current.summary, candidate.summary) == ["MRR 0.25 against 0.50"]


def test_no_guardrail_when_neither_is_worse():
    current = _ranking("current", [2, 2], traps_caught=2)
    candidate = _ranking("candidate", [1, 1], traps_caught=1)
    assert guardrails(current.summary, candidate.summary) == []


def _section_lines(text):
    return text.strip().splitlines()


def test_the_test_section_reports_the_sequence_and_information_variants():
    current = _ranking("nomic+status", [1, 1, None, None, None, None, None, None])
    first = _ranking("first+status", [1, 1, 1, 1, 1, 1, None, None])  # gained 4, lost 0: p = 0.0625
    second = _ranking("second+status", [1, 1, 1, 1, 1, 1, 1, 1])  # gained 6: p = 0.0156
    info = _ranking("info+status", [None, 1, 1, None, None, None, None, None])
    out = format_test(("nomic", current), [("first", first), ("second", second)], [("info", info)])
    lines = _section_lines(out)
    assert lines[0] == "== Against nomic+status, in the first 5 =="
    assert "1. first+status: gained 4 (q2, q3, q4, q5); lost 0; n = 4, p = 0.0625: fails" in lines
    assert (
        "2. second+status: gained 6 (q2, q3, q4, q5, q6, q7); lost 0; n = 6, p = 0.0156: "
        "not tested, the sequence stopped (for information)"
    ) in lines
    assert "For information, not tested:" in lines
    assert "info+status: gained 1 (q2); lost 1 (q0); n = 2, p = 0.7500" in lines
    assert lines[-1] == "Outcome: no tested candidate passes, so nomic stays."


def test_a_passing_candidate_with_a_guardrail_is_review_needed():
    current = _ranking("nomic+status", [1] * 2 + [None] * 8, traps_caught=0)
    candidate = _ranking("cand+status", [2] * 10, traps_caught=2)  # gained 8, lost 0: p = 0.0039
    out = format_test(("nomic", current), [("cand", candidate)], [])
    assert "1. cand+status: gained 8" in out
    assert ": passes, review needed: trap rate 2/4 against 0/4" in out
    assert out.strip().splitlines()[-1] == (
        "Outcome: cand passes, review needed. A follow-up change switches to it after the owner's review."
    )


def test_a_candidate_out_of_sequence_is_reported_for_information():
    """It would pass at p = 0.0039, but a candidate before it wasn't run, so it isn't tested."""
    current = _ranking("nomic+status", [1] * 2 + [None] * 8)
    fusion = _ranking("fusion+status", [1] * 10)
    out = format_test(("nomic", current), [], [], [("fusion", fusion)])
    lines = _section_lines(out)
    assert "No tested candidate was run." in lines
    assert "For information, not tested:" in lines
    assert (
        "fusion+status: gained 8 (q2, q3, q4, q5, q6, q7, q8, q9); lost 0; n = 8, p = 0.0039 "
        "(an earlier tested candidate wasn't run)"
    ) in lines
    assert PASS not in out
    assert lines[-1] == "Outcome: nothing was tested, so nomic stays."


def test_several_passing_candidates_go_to_the_cost_rule():
    current = _ranking("nomic+status", [None] * 10)
    first = _ranking("a+status", [1] * 10)
    second = _ranking("b+status", [1] * 10)
    out = format_test(("nomic", current), [("a", first), ("b", second)], [])
    assert out.strip().splitlines()[-1].startswith("Outcome: a, b pass. Prefer the cheapest per query")


# --- A fake Ollama ---

DIMENSIONS = 32


def fake_vector(text):
    """A bag of words, hashed into a few dimensions, so that texts sharing words are similar."""
    vector = [0.0] * DIMENSIONS
    for word in re.findall(r"\w+", text.lower()):
        vector[zlib.crc32(word.encode()) % DIMENSIONS] += 1.0
    return vector


class FakeOllama:
    """Answers /api/tags, /api/show and /api/embed for the installed models, and records each embed."""

    def __init__(self, models=("nomic-embed-text:latest",), context=2048):
        self.models = list(models)
        self.context = context
        self.embeds = []
        self.urls = []
        self.fail_batches = False
        self.too_long = None

    def get(self, url, timeout):
        self.urls.append(url)
        assert url.endswith("/api/tags")
        return {
            "models": [
                {"name": name, "model": name, "digest": f"digest-{name}", "size": 274_000_000}
                for name in self.models
            ]
        }

    def post(self, url, body, timeout):
        self.urls.append(url)
        if url.endswith("/api/show"):
            return {"model_info": {"general.architecture": "bert", "bert.context_length": self.context}}
        assert url.endswith("/api/embed")
        assert body["truncate"] is False
        texts = body["input"]
        self.embeds.append((body["model"], list(texts)))
        if self.fail_batches and len(texts) > 1:
            raise compare_embeddings.OllamaError("out of memory")
        if self.too_long is not None and any(self.too_long in text for text in texts):
            raise compare_embeddings.OllamaError("the input length exceeds the context length")
        tokens = sum(len(text.split()) + 2 for text in texts)
        return {"embeddings": [fake_vector(text) for text in texts], "prompt_eval_count": tokens}

    def embedded_texts(self):
        return [text for _, texts in self.embeds for text in texts]


@pytest.fixture
def ollama(monkeypatch):
    fake = FakeOllama()
    monkeypatch.setattr(compare_embeddings, "_get_json", fake.get)
    monkeypatch.setattr(compare_embeddings, "_post_json", fake.post)
    return fake


# --- Ollama calls (task 2.2) ---

OLLAMA = Ollama("http://localhost:11434", 10)


def test_model_info_reads_the_digest_size_and_context(ollama):
    info = compare_embeddings.model_info(OLLAMA, "nomic-embed-text")
    assert info == ModelInfo("nomic-embed-text", "digest-nomic-embed-text:latest", 274_000_000, 2048)


def test_a_long_context_is_capped(ollama):
    ollama.context = 32768
    assert compare_embeddings.model_info(OLLAMA, "nomic-embed-text").context == compare_embeddings.MAX_CONTEXT


def test_a_missing_model_names_ollama_pull(ollama):
    with pytest.raises(compare_embeddings.ComparisonError, match=r"Run `ollama pull bge-m3`"):
        compare_embeddings.model_info(OLLAMA, "bge-m3")


def test_an_unreachable_ollama_is_named(monkeypatch):
    def refuse(*args):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(compare_embeddings, "_get_json", refuse)
    with pytest.raises(
        compare_embeddings.ComparisonError, match=r"Can't reach Ollama at http://localhost:11434"
    ):
        compare_embeddings.model_info(OLLAMA, "nomic-embed-text")


MODEL = ModelInfo("nomic-embed-text", "digest", None, 2048)


def test_texts_are_embedded_in_batches_of_32(ollama):
    labeled = [(f"chunk c{i}", f"text {i}") for i in range(BATCH_SIZE + 5)]
    vectors = compare_embeddings.embed_all(OLLAMA, MODEL, labeled, "chunks")
    assert [len(texts) for _, texts in ollama.embeds] == [BATCH_SIZE, 5]
    assert len(vectors) == BATCH_SIZE + 5
    assert sum(value * value for value in vectors[0]) == pytest.approx(1.0, abs=1e-6)


def test_a_failed_batch_is_retried_one_at_a_time(ollama):
    ollama.fail_batches = True
    labeled = [(f"chunk c{i}", f"text {i}") for i in range(3)]
    vectors = compare_embeddings.embed_all(OLLAMA, MODEL, labeled, "chunks")
    assert [len(texts) for _, texts in ollama.embeds] == [3, 1, 1, 1]
    assert len(vectors) == 3


def test_a_text_too_long_is_named_with_the_model(ollama):
    ollama.too_long = "huge"
    labeled = [("chunk c0", "short"), ("chunk c1", "huge text"), ("chunk c2", "short")]
    with pytest.raises(compare_embeddings.ComparisonError) as excinfo:
        compare_embeddings.embed_all(OLLAMA, MODEL, labeled, "chunks")
    assert str(excinfo.value) == (
        "nomic-embed-text can't embed chunk c1 whole: the input length exceeds the context length."
    )


def test_a_token_count_at_the_context_is_taken_as_truncated(ollama):
    small = ModelInfo("nomic-embed-text", "digest", None, 4)
    with pytest.raises(
        compare_embeddings.ComparisonError, match=r"can't embed chunk c0 whole: it counted 4 tokens"
    ):
        compare_embeddings.embed_all(OLLAMA, small, [("chunk c0", "two words")], "chunks")


def test_a_response_without_one_vector_per_input_is_an_error(monkeypatch):
    monkeypatch.setattr(
        compare_embeddings,
        "_post_json",
        lambda url, body, timeout: {"embeddings": [], "prompt_eval_count": 1},
    )
    with pytest.raises(compare_embeddings.ComparisonError, match=r"one embedding for each input"):
        compare_embeddings.embed_all(OLLAMA, MODEL, [("chunk c0", "text")], "chunks")


def test_the_post_reports_ollamas_error_message(monkeypatch):
    class Response:
        status_code = 400

        def json(self):
            return {"error": "the input length exceeds the context length"}

    monkeypatch.setattr(requests, "post", lambda url, json, timeout: Response())
    with pytest.raises(
        compare_embeddings.OllamaError, match=r"^the input length exceeds the context length$"
    ):
        compare_embeddings._post_json("http://x/api/embed", {}, 1)


# --- The vector cache (task 2.3) ---

CHUNKS = [
    Chunk(
        "rfc9110-s15.5.5-p0", 9110, "HTTP Semantics", "http", "15.5.5", "404 Not Found", "No representation."
    ),
    Chunk("rfc9110-s8.6-p0", 9110, "HTTP Semantics", "http", "8.6", "Content-Length", "Body size in octets."),
    Chunk("rfc8446-s2.2-p0", 8446, "TLS 1.3", "tls", "2.2", "Resumption", "Session tickets resume sessions."),
    Chunk(
        "rfc9846-s2.2-p0", 9846, "TLS 1.3", "tls", "2.2", "Pre-Shared Key", "A ticket can resume a session."
    ),
]
NOMIC = _variant("nomic-embed-text")


def _vectors(tmp_path, model=MODEL, variant=NOMIC, sha="sha"):
    return chunk_vectors(OLLAMA, model, variant, CHUNKS, sha, str(tmp_path))


def test_vectors_are_reused_while_nothing_changes(ollama, tmp_path):
    first = _vectors(tmp_path)
    calls = len(ollama.embeds)
    second = _vectors(tmp_path)
    assert len(ollama.embeds) == calls
    assert (first.cached, second.cached) == (False, True)
    assert second.vectors == first.vectors
    assert (second.longest_chunk, second.longest_tokens) == (first.longest_chunk, first.longest_tokens)


def test_a_rebuilt_index_embeds_again(ollama, tmp_path):
    _vectors(tmp_path)
    calls = len(ollama.embeds)
    assert not _vectors(tmp_path, sha="rebuilt").cached
    assert len(ollama.embeds) > calls


def test_a_changed_digest_embeds_again(ollama, tmp_path):
    _vectors(tmp_path)
    assert not _vectors(tmp_path, model=ModelInfo("nomic-embed-text", "new digest", None, 2048)).cached


def test_changed_prefixes_or_heading_embed_again(ollama, tmp_path):
    _vectors(tmp_path)
    for changed in (
        Variant(NOMIC.name, NOMIC.model, "other: ", NOMIC.question_prefix),
        Variant(NOMIC.name, NOMIC.model, NOMIC.chunk_prefix, NOMIC.question_prefix, heading=HEADING_NONE),
        Variant(NOMIC.name, NOMIC.model, NOMIC.chunk_prefix, NOMIC.question_prefix, rfc_title=True),
    ):
        assert not _vectors(tmp_path, variant=changed).cached


def test_a_cache_file_from_before_the_heading_settings_embeds_again(ollama, tmp_path):
    """Before this change the key held ``heading: true`` and no ``rfc_title``."""
    fresh = _vectors(tmp_path)
    path = cache_path(str(tmp_path), NOMIC)
    with open(path, "rb") as file:
        header = json.loads(file.readline())
        data = file.read()
    header["key"]["heading"] = True
    del header["key"]["rfc_title"]
    with open(path, "wb") as file:
        file.write(json.dumps(header).encode() + b"\n" + data)
    again = _vectors(tmp_path)
    assert not again.cached
    assert again.vectors == fresh.vectors


def test_an_unreadable_cache_embeds_again(ollama, tmp_path):
    _vectors(tmp_path)
    with open(cache_path(str(tmp_path), NOMIC), "wb") as file:
        file.write(b"not a header\n")
    assert not _vectors(tmp_path).cached


def test_each_variant_has_its_own_cache_file(tmp_path):
    variants = [entry for entry in VARIANTS if isinstance(entry, Variant)]
    names = {os.path.basename(cache_path(str(tmp_path), variant)) for variant in variants}
    assert len(names) == len(variants)
    assert "embeddinggemma_title.vectors" in names
    assert "qwen3-embedding_0.6b.vectors" in names
    assert os.path.dirname(cache_path(str(tmp_path), NOMIC)) == str(tmp_path / "eval-runs" / "embeddings")


def test_the_chunks_likeliest_to_be_longest_are_embedded_alone(ollama, tmp_path, monkeypatch):
    monkeypatch.setattr(compare_embeddings, "PROBED_CHUNKS", 2)
    vectors = _vectors(tmp_path)
    by_estimate = sorted(CHUNKS, key=lambda c: -compare_embeddings.estimated_tokens(chunk_text(NOMIC, c)))
    assert ollama.embeds[:2] == [
        ("nomic-embed-text", [chunk_text(NOMIC, chunk)]) for chunk in by_estimate[:2]
    ]
    assert len(ollama.embeds[2][1]) == len(CHUNKS)
    probed = {chunk.chunk_id: len(chunk_text(NOMIC, chunk).split()) + 2 for chunk in by_estimate[:2]}
    assert (vectors.longest_chunk, vectors.longest_tokens) == max(probed.items(), key=lambda item: item[1])


def test_punctuation_counts_toward_the_estimate():
    assert compare_embeddings.estimated_tokens("a = b / c") == 5


def test_each_digit_counts_toward_the_estimate():
    assert compare_embeddings.estimated_tokens("port 8080") == 5
    assert compare_embeddings.estimated_tokens("h2c") == 3


def test_a_chunk_of_bit_strings_outranks_prose_of_the_same_length():
    """A line of RFC 7541's Huffman code (Appendix B) against prose of the same length."""
    huffman = "    ( 48)  |00000                                         0  [ 5]\n" * 20
    prose = ("The server responds with a status code that tells the client what happened. " * 30)[
        : len(huffman)
    ]
    assert len(huffman) == len(prose)
    assert compare_embeddings.estimated_tokens(huffman) > compare_embeddings.estimated_tokens(prose)


def test_the_cache_key_doesnt_depend_on_the_estimate():
    """Vectors cached before the probe counted digits stay valid."""
    model = ModelInfo("nomic-embed-text", "abc", None, 2048)
    key = compare_embeddings._cache_key(NOMIC, model, "sha")
    assert set(key) == {"model", "digest", "chunk_prefix", "heading", "rfc_title", "index_sha256"}


# --- The command (task 2.4) ---

GOLDEN = """
[[question]]
id       = "not-found"
kind     = "direct"
question = "What does 404 not found mean?"
expected = [{ rfc = 9110, section = "15.5.5", quote = "No representation." }]

[[question]]
id       = "body-size"
kind     = "direct"
question = "How many octets is the body size?"
expected = [{ rfc = 9110, section = "8.6", quote = "Body size in octets." }]

[[question]]
id       = "resumption"
kind     = "stale-trap"
question = "How is a session resumption done?"
expected = [{ rfc = 9846, section = "2.2", quote = "A ticket can resume a session." }]
obsolete = [{ rfc = 8446, section = "2.2", replaced_by = 9846 }]

[[question]]
id       = "quic"
kind     = "out-of-corpus"
question = "How does QUIC multiplex streams?"
"""


@pytest.fixture
def data_dir(tmp_path):
    directory = tmp_path / "data"
    directory.mkdir()
    build_index(
        CHUNKS, {"embedding_model_name": "test"}, str(directory / paths.INDEX_FILE), obsolete={8446: [9846]}
    )
    return str(directory)


@pytest.fixture
def golden(tmp_path):
    path = tmp_path / "golden.toml"
    path.write_text(textwrap.dedent(GOLDEN))
    return str(path)


def _run(data_dir, golden, *variants):
    return main(
        ["--data-dir", data_dir, "--golden", golden, *(arg for v in variants for arg in ("--variant", v))]
    )


def _without_timings(section):
    """A comparison table with its ms/question column blanked: the only numbers with one decimal."""
    return re.sub(r"(?<= )\d+\.\d(?= |$)", "<ms>", section, flags=re.M)


def _section(out, name):
    """The lines of one ranking's section in the output."""
    return out.split(f"== {name} ==\n", 1)[1].split("\n== ", 1)[0]


def test_two_variants_are_reported_separately(ollama, data_dir, golden, capsys):
    assert _run(data_dir, golden, "nomic-embed-text", "nomic-embed-text/no-prefix") == 0
    out, err = capsys.readouterr()
    assert err == ""
    for name in ("keyword+status", "nomic-embed-text+status", "nomic-embed-text/no-prefix+status"):
        section = _section(out, name)
        for question_id in ("not-found", "body-size", "resumption"):
            assert re.search(rf"^{question_id} ", section, re.MULTILINE)
        assert "quic" not in section
        assert re.search(r"^hit@1  \d/3 \(.*MRR .* trap rate \d/1", section, re.MULTILINE)
        assert re.search(r"^direct +\d/2", section, re.MULTILINE)
    for name in ("nomic-embed-text + keyword+status", "nomic-embed-text/no-prefix + keyword+status"):
        assert "hit@5" in _section(out, name)


def test_the_comparison_table_lists_keyword_then_models_then_hybrids(ollama, data_dir, golden, capsys):
    assert _run(data_dir, golden, "nomic-embed-text", "nomic-embed-text/no-prefix") == 0
    header, *rows = _section(capsys.readouterr().out, "Comparison").strip().splitlines()
    assert "ms/question" in header
    assert [row.split("  ")[0] for row in rows] == [
        "keyword+status",
        "nomic-embed-text+status",
        "nomic-embed-text/no-prefix+status",
        "nomic-embed-text + keyword+status",
        "nomic-embed-text/no-prefix + keyword+status",
    ]
    assert rows[0].endswith("-")
    assert re.search(r"  \d+\.\d +\d/\d, \d/\d$", rows[1])
    assert re.search(r"  - +\d/\d, \d/\d$", rows[3])


def test_the_header_records_what_was_compared(ollama, data_dir, golden, capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    out = capsys.readouterr().out
    assert out.startswith(
        "Embedding comparison on 3 questions (search depth 20, fusion k = 60 over each list's first 20, "
        "status-aware ranking on)\n"
    )
    assert "Index   ~/data/index.db: 4 chunks; embedding_model_name = test\n" in out
    assert f"Golden  ~/golden.toml: SHA-256 {file_sha256(golden)}\n" in out
    assert (
        "  nomic-embed-text: nomic-embed-text, digest digest-nomic-embed-text:latest, 274 MB, context 2048\n"
        in out
    )
    assert (
        '    information; chunk prefix "search_document: ", question prefix "search_query: "; heading line\n'
        in out
    )
    assert str(tmp_path) not in out


def test_a_model_not_in_the_table_is_reported_without_prefixes(ollama, data_dir, golden, capsys):
    ollama.models.append("all-minilm:latest")
    assert _run(data_dir, golden, "all-minilm") == 0
    assert (
        "    information; no prefixes (not in the variant table); heading line\n" in capsys.readouterr().out
    )


def test_the_index_is_unchanged(ollama, data_dir, golden):
    index = os.path.join(data_dir, paths.INDEX_FILE)
    with open(index, "rb") as file:
        before = file.read()
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    with open(index, "rb") as file:
        assert file.read() == before


def test_only_answerable_questions_are_embedded(ollama, data_dir, golden):
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    texts = ollama.embedded_texts()
    assert "search_query: What does 404 not found mean?" in texts
    assert not any("QUIC" in text for text in texts)


def test_a_rerun_reuses_the_chunk_vectors(ollama, data_dir, golden, capsys):
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    first = capsys.readouterr().out
    ollama.embeds.clear()
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    second = capsys.readouterr().out
    assert all(texts[0].startswith("search_query: ") for _, texts in ollama.embeds)
    assert "reused from the cache" in second
    # The scores must match. The time to embed a question is measured each run, so it's left out.
    assert _without_timings(_section(second, "Comparison")) == _without_timings(_section(first, "Comparison"))


def test_a_missing_model_stops_before_embedding(ollama, data_dir, golden, capsys):
    assert _run(data_dir, golden, "nomic-embed-text", "bge-m3") == 1
    out, err = capsys.readouterr()
    assert (out, err) == ("", "Model 'bge-m3' isn't installed in Ollama. Run `ollama pull bge-m3`.\n")
    assert ollama.embeds == []


def test_a_chunk_too_long_names_the_model_and_chunk(ollama, data_dir, golden, capsys):
    ollama.too_long = "octets"
    assert _run(data_dir, golden, "nomic-embed-text") == 1
    err = capsys.readouterr().err
    assert err == (
        "nomic-embed-text can't embed chunk rfc9110-s8.6-p0 whole: "
        "the input length exceeds the context length.\n"
        "Nothing was scored for nomic-embed-text.\n"
    )


def test_a_label_problem_stops_before_calling_ollama(ollama, data_dir, golden, capsys):
    with open(golden, "a") as file:
        file.write(
            '\n[[question]]\nid = "gone"\nkind = "direct"\nquestion = "?"\n'
            'expected = [{ rfc = 9110, section = "99", quote = "x" }]\n'
        )
    assert _run(data_dir, golden, "nomic-embed-text") == 1
    err = capsys.readouterr().err
    assert "question 'gone': RFC 9110 section 99 isn't in the index." in err
    assert err.endswith("Nothing was scored. Fix the labels, or rebuild the index with rfc-ingest.\n")
    assert ollama.urls == []


def test_a_missing_index_exits_1(ollama, tmp_path, golden, capsys):
    assert _run(str(tmp_path / "empty"), golden, "nomic-embed-text") == 1
    assert "Run rfc-ingest to build it." in capsys.readouterr().err
    assert ollama.urls == []


def test_ollama_base_url_replaces_the_configured_address(ollama, data_dir, golden, monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://elsewhere:1234")
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    assert all(url.startswith("http://elsewhere:1234/api/") for url in ollama.urls)


def test_the_address_comes_from_the_query_configuration(ollama, data_dir, golden, monkeypatch, tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    write_toml(
        config_dir / paths.QUERY_CONFIG_FILE,
        query_config(limit=5, base_url="http://configured:4321", timeout_seconds=30),
    )
    monkeypatch.setenv(paths.CONFIG_DIR_ENV, str(config_dir))
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    assert all(url.startswith("http://configured:4321/api/") for url in ollama.urls)


ALL_MODELS = [
    "embeddinggemma:latest",
    "embeddinggemma-2:270m",
    "snowflake-arctic-embed2:latest",
    "qwen3-embedding:4b",
    "qwen3-embedding:8b",
    "qwen3-embedding:0.6b",
    "bge-m3:latest",
]


def test_every_variant_runs_by_default(ollama, data_dir, golden, capsys):
    ollama.models += ALL_MODELS
    assert main(["--data-dir", data_dir, "--golden", golden]) == 0
    out = capsys.readouterr().out
    for entry in VARIANTS:
        assert f"== {entry.name}+status ==" in out
        if isinstance(entry, Variant):
            assert f"== {entry.name} + keyword+status ==" in out
    test = _section(out, "Against embeddinggemma/title+status, in the first 5")
    lines = test.strip().splitlines()
    assert "No tested candidate was run." in lines
    assert any(line.startswith("nomic-embed-text+status: gained ") for line in lines)
    assert lines[-1] == "Outcome: nothing was tested, so embeddinggemma/title stays."
    assert '    current; chunk prefix "", question prefix "task: search result | query: "' in out
    assert "tested, " not in out.split("\n== ", 1)[0]
    assert "; heading in the title field\n" in out
    assert "; heading line with the RFC's title\n" in out
    assert "; no heading\n" in out


def test_every_variant_runs_in_51s_order(ollama, data_dir, golden, capsys, table_in_51):
    ollama.models += ALL_MODELS
    assert main(["--data-dir", data_dir, "--golden", golden]) == 0
    out = capsys.readouterr().out
    test = _section(out, "Against nomic-embed-text+status, in the first 5")
    lines = test.strip().splitlines()
    assert lines[2].startswith("1. embeddinggemma/title+status: gained ")
    assert lines[3].startswith("2. embeddinggemma-2:270m+status: gained ")
    assert lines[4].startswith("3. nomic-embed-text + embeddinggemma+status: gained ")
    assert "For information, not tested:" in lines
    assert any(line.startswith("bge-m3+status: gained ") for line in lines)
    assert lines[-1].startswith("Outcome: ")
    assert "    tested, 3rd\n" in out
    assert '    tested, 1st; chunk prefix "", question prefix' in out


def test_turned_off_from_the_scenario(ollama, data_dir, golden, capsys):
    """With --no-status-aware, no ranking's name has +status, and stale exposure isn't scored."""
    ollama.models += ["embeddinggemma:latest"]
    args = ["--data-dir", data_dir, "--golden", golden, "--no-status-aware"]
    assert main([*args, "--variant", "nomic-embed-text", "--variant", "embeddinggemma"]) == 0
    out = capsys.readouterr().out
    assert "status-aware ranking off)" in out.splitlines()[0]
    assert "+status" not in out
    assert "exposed" not in _section(out, "nomic-embed-text")


def test_status_aware_ranking_is_applied_to_keyword_search_as_retrieval_scoring_applies_it(
    ollama, data_dir, golden, capsys
):
    """The default matches retrieval scoring's ranks, shown here with keyword search, which needs no model."""
    from scripts import score_retrieval

    assert _run(data_dir, golden, "nomic-embed-text") == 0
    ours = _section(capsys.readouterr().out, "keyword+status")
    assert score_retrieval.main(["--data-dir", data_dir, "--golden", golden, "--method", "keyword"]) == 0
    theirs = capsys.readouterr().out

    def rows(text):
        return [
            line.split()[:4]
            for line in text.splitlines()
            if re.match(r"(not-found|body-size|resumption) ", line)
        ]

    assert rows(ours) == rows(theirs)
    assert "exposed" in ours


def test_a_fusion_is_reported_with_the_time_of_both_models(ollama, data_dir, golden, capsys):
    ollama.models += ["embeddinggemma:latest"]
    assert _run(data_dir, golden, "nomic-embed-text + embeddinggemma") == 0
    out = capsys.readouterr().out
    section = _section(out, "nomic-embed-text + embeddinggemma+status")
    assert re.search(r"^\d+\.\d ms to embed a question with both models\.$", section, re.MULTILINE)
    assert re.search(r"^hit@1  \d/3", section, re.MULTILINE)
    assert "== nomic-embed-text + embeddinggemma + keyword" not in out
    assert "== embeddinggemma+status ==" in out


def test_fusion_of_a_model_that_failed_from_the_scenario(ollama, data_dir, golden, capsys):
    """embeddinggemma isn't installed, so neither it nor the fusion is scored, and the run exits 1."""
    assert _run(data_dir, golden, "nomic-embed-text + embeddinggemma") == 1
    out, err = capsys.readouterr()
    assert "embeddinggemma" in err
    assert "nomic-embed-text + embeddinggemma+status ==" not in out


def test_questions_are_embedded_one_per_call_after_a_warm_up(ollama, data_dir, golden, capsys):
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    question_calls = [texts for _, texts in ollama.embeds if texts[0].startswith("search_query: ")]
    assert all(len(texts) == 1 for texts in question_calls)
    assert len(question_calls) == 3 + 1
    assert question_calls[0] == question_calls[1]
    section = _section(capsys.readouterr().out, "nomic-embed-text+status")
    assert re.search(r"tokens of 2048\. \d+\.\d ms to embed a question\.$", section, re.MULTILINE)


def test_the_mean_time_leaves_out_the_warm_up(ollama):
    ticks = iter([0.0, 0.010, 1.0, 1.030])
    labeled = [("question 'a'", "a"), ("question 'b'", "b")]
    vectors, ms = embed_questions(OLLAMA, MODEL, labeled, clock=lambda: next(ticks))
    assert len(vectors) == 2
    assert ms == pytest.approx(20.0)
    assert len(ollama.embeds) == 3


def test_a_question_too_long_is_named(ollama):
    ollama.too_long = "b"
    with pytest.raises(compare_embeddings.ComparisonError, match="question 'b'"):
        embed_questions(OLLAMA, MODEL, [("question 'a'", "a"), ("question 'b'", "b")])


def test_the_test_section_follows_the_comparison(ollama, data_dir, golden, capsys):
    ollama.models += ["embeddinggemma:latest"]
    assert _run(data_dir, golden, "embeddinggemma/title", "nomic-embed-text") == 0
    out = capsys.readouterr().out
    against = "Against embeddinggemma/title+status, in the first 5"
    assert out.index("== Comparison ==") < out.index(f"== {against} ==")
    test = _section(out, against)
    assert "No tested candidate was run." in test
    assert "nomic-embed-text+status: gained " in test
    assert test.strip().splitlines()[-1] == "Outcome: nothing was tested, so embeddinggemma/title stays."


def test_a_fusion_run_alone_isnt_tested_from_the_scenario(ollama, data_dir, golden, capsys, table_in_51):
    """The fusion runs the current model too, but the two candidates before it weren't run."""
    ollama.models += ["embeddinggemma:latest"]
    assert _run(data_dir, golden, "nomic-embed-text + embeddinggemma") == 0
    out = capsys.readouterr().out
    assert "    information, an earlier tested candidate wasn't run\n" in out
    test = _section(out, "Against nomic-embed-text+status, in the first 5")
    assert "No tested candidate was run." in test
    assert re.search(
        r"^nomic-embed-text \+ embeddinggemma\+status: gained .* \(an earlier tested candidate wasn't run\)$",
        test,
        re.MULTILINE,
    )
    assert test.strip().splitlines()[-1] == "Outcome: nothing was tested, so nomic-embed-text stays."


def test_no_test_section_without_the_current_variant(ollama, data_dir, golden, capsys):
    assert _run(data_dir, golden, "nomic-embed-text/no-prefix") == 0
    assert "== Against" not in capsys.readouterr().out


def test_v_logs_progress(ollama, data_dir, golden, capsys):
    assert main(["--data-dir", data_dir, "--golden", golden, "--variant", "nomic-embed-text", "-v"]) == 0
    assert "Embedded 4 of 4 chunks with nomic-embed-text" in capsys.readouterr().err


def test_the_cache_header_is_json(ollama, data_dir, golden):
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    with open(cache_path(data_dir, NOMIC), "rb") as file:
        header = json.loads(file.readline())
    assert header["key"]["model"] == "nomic-embed-text"
    assert header["key"]["index_sha256"] == file_sha256(os.path.join(data_dir, paths.INDEX_FILE))
    assert (header["count"], header["dimensions"]) == (4, DIMENSIONS)
