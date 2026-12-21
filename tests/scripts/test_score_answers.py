import json
import os
import re
import subprocess
import textwrap
from typing import ClassVar

import openai
import pytest
import requests

from rfc_qa import paths
from rfc_qa import query as rfc_query
from rfc_qa.chunk import Chunk
from rfc_qa.errors import ModelResponseError, ModelUnavailableError
from rfc_qa.generation import answer_generator
from rfc_qa.query import Citation, QueryErrorCode, QueryResponse
from rfc_qa.retrieval import retriever
from rfc_qa.retrieval.keyword_index import SearchResult
from scripts import answer_models, score_answers, score_retrieval
from scripts.score_answers import (
    ABSTAINED,
    ANSWERED,
    CORRECT,
    ERROR,
    GENERATION,
    REJECTED,
    RETRIEVAL,
    WRONG_CITE,
    commit_state,
    format_report,
    main,
    score_answer,
    summarize,
)
from scripts.score_retrieval import SEARCH_DEPTH, Label, Question, Score
from tests.conftest import TEST_SERVICE, build_vector_index, query_config, write_toml
from tests.fake_providers import AsyncFake
from tests.scripts.test_answer_models import (
    GOOGLE,
    KEY,
    OPENAI,
    FakeClient,
    _anthropic_reply,
    _google_reply,
    _openai_reply,
    _status_error,
)

LIMIT = 5

DIRECT = Question(
    "status-404", "direct", "What does a 404 mean?", (Label(9110, "15.5.5", "The 404 (Not Found)"),), ()
)
MULTI = Question(
    "conditional",
    "multi-section",
    "How do the conditional headers differ?",
    (Label(9110, "13.1.1", "q"), Label(9110, "13.1.2", "q"), Label(9110, "13.1.3", "q")),
    (),
)
TRAP = Question(
    "tls13-resumption",
    "stale-trap",
    "How does a TLS 1.3 client resume a session?",
    (Label(9846, "2.2", "PSKs"),),
    (Label(8446, "2.2", replaced_by=9846),),
)
VERSION = Question(
    "tls12-hello",
    "version-specific",
    "In TLS 1.2, what does the client send first?",
    (Label(5246, "7.4.1.2", "ClientHello", replaced_by=9846),),
    (),
)
OOC = Question("quic", "out-of-corpus", "How does QUIC multiplex streams?", (), ())


def _citation(rfc, section):
    url = f"https://www.rfc-editor.org/rfc/rfc{rfc}.html#section-{section}"
    return Citation(f"rfc{rfc}-s{section}-p0", rfc, "Title", section, "Section title", url, rfc in OBSOLETE)


def _answered(*sections):
    return QueryResponse(
        success=True, answer="An answer.", found=True, citations=[_citation(r, s) for r, s in sections]
    )


NOT_FOUND = QueryResponse(success=True, answer="The indexed RFCs don't answer this question.", found=False)
REJECTED_RESPONSE = QueryResponse(
    success=True, answer="The indexed RFCs don't answer this question.", found=False, answer_rejected=True
)
FAILED = QueryResponse(
    success=False,
    error_code=QueryErrorCode.MODEL_INVALID_RESPONSE,
    error_string="The model's output isn't valid JSON.",
)


# The RFCs the index records as obsolete, in the unit tests below.
OBSOLETE = frozenset({8446, 5246})


def _score(question, response, rank=1):
    retrieval = None if question.kind == "out-of-corpus" else Score(question, rank)
    return score_answer(question, retrieval, response, LIMIT, obsolete_rfcs=OBSOLETE)


# --- Outcomes for answerable questions ---


def test_citing_an_expected_section_is_correct():
    score = _score(DIRECT, _answered((9110, "15.5.5")))
    assert (score.outcome, score.cause, score.cited_expected) == (CORRECT, None, 1)


def test_a_subsection_citation_does_not_match():
    score = _score(DIRECT, _answered((9110, "15.5")))
    assert (score.outcome, score.cited_expected) == (WRONG_CITE, 0)


def test_an_answer_citing_no_expected_section_is_a_wrong_cite():
    assert _score(DIRECT, _answered((7231, "6.5.4"))).outcome == WRONG_CITE


def test_not_found_on_an_answerable_question_is_abstained():
    assert _score(DIRECT, NOT_FOUND).outcome == ABSTAINED


def test_a_rejected_answer_is_rejected_not_abstained():
    assert _score(DIRECT, REJECTED_RESPONSE).outcome == REJECTED


def test_a_failed_query_is_an_error():
    assert _score(DIRECT, FAILED).outcome == ERROR


def test_version_specific_is_correct_when_it_cites_the_obsolete_rfc():
    assert _score(VERSION, _answered((5246, "7.4.1.2"))).outcome == CORRECT


# --- Outcomes for out-of-corpus questions ---


def test_out_of_corpus_not_found_is_a_correct_abstention():
    score = _score(OOC, NOT_FOUND)
    assert (score.outcome, score.is_correct, score.cause, score.rank) == (ABSTAINED, True, None, None)


def test_out_of_corpus_answer_is_answered():
    score = _score(OOC, _answered((9110, "15.5.5")))
    assert (score.outcome, score.is_correct) == (ANSWERED, False)


def test_out_of_corpus_rejected_answer_is_not_an_abstention():
    score = _score(OOC, REJECTED_RESPONSE)
    assert (score.outcome, score.is_correct) == (REJECTED, False)


def test_out_of_corpus_failed_query_is_an_error():
    assert _score(OOC, FAILED).outcome == ERROR


def test_a_retrieval_score_is_needed_exactly_for_answerable_questions():
    with pytest.raises(ValueError, match="status-404"):
        score_answer(DIRECT, None, NOT_FOUND, LIMIT, obsolete_rfcs=OBSOLETE)
    with pytest.raises(ValueError, match="quic"):
        score_answer(OOC, Score(OOC, None), NOT_FOUND, LIMIT, obsolete_rfcs=OBSOLETE)


# --- Causes ---


@pytest.mark.parametrize("rank", [LIMIT + 1, 20, None])
def test_a_miss_whose_section_never_reached_the_model_is_retrieval(rank):
    assert _score(DIRECT, NOT_FOUND, rank=rank).cause == RETRIEVAL


@pytest.mark.parametrize("rank", [1, LIMIT])
def test_a_miss_whose_section_reached_the_model_is_generation(rank):
    assert _score(DIRECT, _answered((7231, "6.5.4")), rank=rank).cause == GENERATION


def test_the_cause_uses_the_limit_given():
    retrieval = Score(DIRECT, 4)
    assert score_answer(DIRECT, retrieval, NOT_FOUND, 3, obsolete_rfcs=OBSOLETE).cause == RETRIEVAL
    assert score_answer(DIRECT, retrieval, NOT_FOUND, 4, obsolete_rfcs=OBSOLETE).cause == GENERATION


def test_errors_and_rejections_get_a_cause_too():
    assert _score(DIRECT, FAILED, rank=None).cause == RETRIEVAL
    assert _score(DIRECT, REJECTED_RESPONSE, rank=2).cause == GENERATION


# --- Stale citations and cited counts ---


def test_a_trap_answer_citing_the_obsolete_section_is_stale():
    score = _score(TRAP, _answered((8446, "2.2")))
    assert (score.outcome, score.stale_citation) == (WRONG_CITE, True)


def test_a_trap_answer_citing_both_is_correct_and_stale():
    score = _score(TRAP, _answered((9846, "2.2"), (8446, "2.2")))
    assert (score.outcome, score.stale_citation) == (CORRECT, True)


def test_a_trap_answer_citing_only_the_current_rfc_is_not_stale():
    assert _score(TRAP, _answered((9846, "2.2"))).stale_citation is False


def test_a_trap_answer_citing_an_unlabelled_section_of_an_obsolete_rfc_is_stale():
    score = _score(TRAP, _answered((9846, "2.2"), (8446, "4.6.1")))
    assert (score.outcome, score.stale_citation) == (CORRECT, True)


def test_a_trap_answer_citing_another_current_rfc_is_not_stale():
    assert _score(TRAP, _answered((9110, "15.5.5"))).stale_citation is False


def test_only_traps_are_marked_stale():
    assert _score(VERSION, _answered((5246, "7.4.1.2"))).stale_citation is False


PARTIAL = Question(
    "partial-resume",
    "partial",
    "How does TLS 1.3 resume a session, and how does QUIC do it?",
    (Label(9846, "2.2", "PSKs can also be established"),),
    (),
    (),
    "how QUIC resumes a session",
)


def test_a_partial_question_is_scored_like_any_answerable_question():
    correct = _score(PARTIAL, _answered((9846, "2.2")))
    assert (correct.outcome, correct.cause, correct.stale_citation) == (CORRECT, None, False)
    missed = _score(PARTIAL, _answered((9110, "15.5.5")), rank=LIMIT + 1)
    assert (missed.outcome, missed.cause) == (WRONG_CITE, RETRIEVAL)
    declined = _score(PARTIAL, NOT_FOUND)
    assert (declined.outcome, declined.is_correct, declined.cause) == (ABSTAINED, False, GENERATION)
    summary = summarize([correct, declined])
    assert (summary.answerable, summary.correct, summary.abstentions_on_answerable) == (2, 1, 1)
    assert [(k.kind, k.questions, k.correct) for k in summary.by_kind] == [("partial", 2, 1)]


def test_cited_count_for_a_multi_section_question():
    score = _score(MULTI, _answered((9110, "13.1.1"), (9110, "13.1.3"), (9110, "8.6")))
    assert (score.outcome, score.cited_expected) == (CORRECT, 2)


# --- Totals and report ---


def _scores():
    return [
        _score(DIRECT, _answered((9110, "15.5.5")), rank=1),
        _score(MULTI, _answered((9110, "13.1.1"), (9110, "13.1.2")), rank=2),
        _score(TRAP, _answered((8446, "2.2")), rank=3),
        _score(VERSION, NOT_FOUND, rank=None),
        _score(OOC, NOT_FOUND),
        _score(Question("ooc-2", "out-of-corpus", "How does BGP pick routes?", (), ()), REJECTED_RESPONSE),
        _score(Question("direct-2", "direct", "q", (Label(9110, "8.6", "q"),), ()), FAILED, rank=7),
    ]


def test_totals():
    summary = summarize(_scores())
    assert (summary.questions, summary.answerable, summary.correct) == (7, 5, 2)
    assert (summary.retrieval_misses, summary.generation_misses) == (2, 1)
    assert (summary.traps, summary.stale_citations) == (1, 1)
    assert (summary.out_of_corpus, summary.correct_abstentions) == (2, 1)
    assert summary.abstentions_on_answerable == 1
    assert (summary.rejected, summary.errors) == (1, 1)
    assert [(t.kind, t.questions, t.correct) for t in summary.by_kind] == [
        ("direct", 2, 1),
        ("multi-section", 1, 1),
        ("stale-trap", 1, 0),
        ("version-specific", 1, 0),
        ("out-of-corpus", 2, 1),
    ]


def test_totals_of_nothing():
    summary = summarize([])
    assert (summary.questions, summary.correct, summary.by_kind) == (0, 0, ())


def test_report():
    scores = _scores()
    assert format_report(scores, summarize(scores)) == textwrap.dedent("""\
        id                kind              rank  outcome     cause       stale  cited
        status-404        direct               1  correct     -           -      1/1
        conditional       multi-section        2  correct     -           -      2/3
        tls13-resumption  stale-trap           3  wrong-cite  generation  yes    0/1
        tls12-hello       version-specific     -  abstained   retrieval   -      0/1
        quic              out-of-corpus        -  abstained   -           -      -
        ooc-2             out-of-corpus        -  rejected    -           -      -
        direct-2          direct               7  error       retrieval   -      0/1

        cited correctly  2/5 (0.40)    misses: retrieval 2, generation 1
        stale citations  1/1 (1.00)
        abstained        1/2 (0.50) of out-of-corpus, 1/5 (0.20) of answerable
        rejected         1/7 (0.14)    errors 1/7 (0.14)

        kind              correct
        direct            1/2 (0.50)
        multi-section     1/1 (1.00)
        stale-trap        0/1 (0.00)
        version-specific  0/1 (0.00)
        out-of-corpus     1/2 (0.50)

        For out-of-corpus questions, correct means the query declined to answer.""")


# --- The command (tasks 3.1 and 3.2) ---

INDEX_CHUNKS = [
    Chunk(
        "rfc9110-s15.5.5-p0", 9110, "HTTP Semantics", "http", "15.5.5", "404 Not Found", "No representation."
    ),
    Chunk("rfc9110-s8.6-p0", 9110, "HTTP Semantics", "http", "8.6", "Content-Length", "Body size in octets."),
    Chunk("rfc8446-s2.2-p0", 8446, "TLS 1.3", "tls", "2.2", "Resumption", "Session tickets resume sessions."),
    Chunk(
        "rfc9846-s2.2-p0", 9846, "TLS 1.3", "tls", "2.2", "Pre-Shared Key", "A ticket can resume a session."
    ),
]
CHUNKS_BY_ID = {chunk.chunk_id: chunk for chunk in INDEX_CHUNKS}

GOLDEN = """
[[question]]
id       = "not-found"
kind     = "direct"
question = "What does 404 not found mean?"
expected = [{ rfc = 9110, section = "15.5.5", quote = "No representation." }]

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

CONFIG = query_config()
DIGEST = "a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72"
MODEL_LIST = {"models": [{"name": "llama3.2:latest", "model": "llama3.2:latest", "digest": DIGEST}]}


@pytest.fixture
def run(tmp_path, monkeypatch):
    """A data and config directory, with the model call and Ollama's model list replaced.

    ``run.answers`` maps a question to what the model returns: a chunk ID it cites, ``None`` for no
    answer, a ``GenerationResult`` to return as it is, or an exception to raise. ``run.sent`` records
    the chunk IDs sent for each question.
    """
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    build_vector_index(INDEX_CHUNKS, data_dir / paths.INDEX_FILE)
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    write_toml(config_dir / paths.QUERY_CONFIG_FILE, CONFIG)
    golden = tmp_path / "golden.toml"
    golden.write_text(GOLDEN)

    class Run:
        answers: ClassVar[dict[str, object]] = {}
        sent: ClassVar[dict[str, list[str]]] = {}
        model_list: ClassVar[object] = MODEL_LIST
        model_list_calls = 0
        output = str(tmp_path / "run.jsonl")
        data_dir = str(tmp_path / "data")
        golden = tmp_path / "golden.toml"

        @classmethod
        def main(cls, *extra):
            return main(
                [
                    "--data-dir",
                    str(data_dir),
                    "--config-dir",
                    str(config_dir),
                    "--golden",
                    str(golden),
                    *extra,
                ]
            )

        @classmethod
        def lines(cls, path=None):
            with open(path or cls.output, encoding="utf-8") as file:
                return [json.loads(line) for line in file]

    Run.answers = {
        "What does 404 not found mean?": "rfc9110-s15.5.5-p0",
        "How is a session resumption done?": "rfc8446-s2.2-p0",
        "How does QUIC multiplex streams?": None,
    }
    Run.sent = {}

    def fake_generate(question, chunks, settings, model=None):
        Run.sent[question] = [chunk.chunk_id for chunk in chunks]
        answer = Run.answers[question]
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, answer_generator.GenerationResult):
            return answer
        if answer is None:
            return answer_generator.GenerationResult(found=False, answer=None)
        assert isinstance(answer, str)
        return answer_generator.GenerationResult(
            found=True, answer="An answer.", cited=[CHUNKS_BY_ID[answer]]
        )

    def fake_model_list(base_url, timeout):
        Run.model_list_calls += 1
        if isinstance(Run.model_list, Exception):
            raise Run.model_list
        return Run.model_list

    monkeypatch.setattr(rfc_query, "generate_answer", fake_generate)
    monkeypatch.setattr(score_answers, "_get_model_list", fake_model_list)
    return Run


def test_main_prints_the_report_and_writes_the_run_file(run, capsys):
    assert run.main("--output", run.output) == 0
    out, err = capsys.readouterr()
    index = os.path.join(run.data_dir, paths.INDEX_FILE)
    first_line = (
        f"Answer scores for 3 questions, from {index}, with llama3.2 (a80c4f17acd5) and 3 passages per query "
        f"from {retriever.method_name()} retrieval"
    )
    assert out == textwrap.dedent(f"""\
        {first_line}

        id          kind              rank  outcome     cause       stale  cited
        not-found   direct               1  correct     -           -      1/1
        resumption  stale-trap           1  wrong-cite  generation  yes    0/1
        quic        out-of-corpus        -  abstained   -           -      -

        cited correctly  1/2 (0.50)    misses: retrieval 0, generation 1
        stale citations  1/1 (1.00)
        abstained        1/1 (1.00) of out-of-corpus, 0/2 (0.00) of answerable
        rejected         0/3 (0.00)    errors 0/3 (0.00)

        kind              correct
        direct            1/1 (1.00)
        stale-trap        0/1 (0.00)
        out-of-corpus     1/1 (1.00)

        For out-of-corpus questions, correct means the query declined to answer.

        Run saved to {run.output}
        """)
    assert err == ""

    header, *questions = run.lines()
    assert header["type"] == "run"
    assert (header["model"], header["model_digest"], header["retrieval_limit"]) == ("llama3.2", DIGEST, 3)
    assert header["retrieval_method"] == retriever.method_name()
    assert header["ollama_base_url"] == "http://localhost:11434"
    assert (header["golden"], header["index"]) == (str(run.golden), index)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", header["started_at"])
    assert {"commit", "working_tree_changed"} <= set(header)
    assert [(q["type"], q["id"], q["outcome"]) for q in questions] == [
        ("question", "not-found", "correct"),
        ("question", "resumption", "wrong-cite"),
        ("question", "quic", "abstained"),
    ]
    first = questions[0]
    assert (first["kind"], first["retrieval_rank"], first["cause"], first["cited_expected"]) == (
        "direct",
        1,
        None,
        1,
    )
    assert first["expected_sections"] == 1
    assert first["response"]["found"] is True
    assert first["response"]["answer_rejected"] is False
    assert first["response"]["citations"][0]["chunk_id"] == "rfc9110-s15.5.5-p0"
    assert questions[1]["stale_citation"] is True
    assert questions[2]["retrieval_rank"] is None


def test_a_citation_of_an_rfc_the_index_records_as_obsolete_is_stale(run, capsys):
    # RFC 9110 is current, but an index that records it as obsolete makes any citation of it stale.
    build_vector_index(
        INDEX_CHUNKS, os.path.join(run.data_dir, paths.INDEX_FILE), obsolete={9110: (9846,), 8446: (9846,)}
    )
    run.answers["How is a session resumption done?"] = "rfc9110-s8.6-p0"
    assert run.main("--output", run.output) == 0
    assert "resumption  stale-trap" in capsys.readouterr().out
    assert run.lines()[2]["stale_citation"] is True


def test_the_run_file_holds_each_citations_link_and_status(run, capsys):
    build_vector_index(INDEX_CHUNKS, os.path.join(run.data_dir, paths.INDEX_FILE), obsolete={8446: (9846,)})
    assert run.main("--output", run.output) == 0
    _, first, second, _ = run.lines()
    (current,), (stale,) = first["response"]["citations"], second["response"]["citations"]
    assert (current["url"], current["obsolete"]) == (
        "https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5",
        False,
    )
    assert (stale["url"], stale["obsolete"]) == (
        "https://www.rfc-editor.org/rfc/rfc8446.html#section-2.2",
        True,
    )


@pytest.mark.parametrize(("status_aware", "name"), [(False, "vector"), (True, "vector+status")])
def test_the_run_file_records_the_default_settings_name(run, monkeypatch, capsys, status_aware, name):
    monkeypatch.setattr(retriever, "STATUS_AWARE", status_aware)
    assert run.main("--output", run.output) == 0
    header = run.lines()[0]
    assert header["retrieval_method"] == name
    assert f"from {name} retrieval" in capsys.readouterr().out.splitlines()[0]


def test_the_default_run_file_is_in_the_data_directory(run, capsys):
    assert run.main() == 0
    files = os.listdir(os.path.join(run.data_dir, "eval-runs"))
    assert len(files) == 1
    assert re.fullmatch(r"answers-\d{8}T\d{6}Z\.jsonl", files[0])
    path = os.path.join(run.data_dir, "eval-runs", files[0])
    assert capsys.readouterr().out.endswith(f"Run saved to {path}\n")
    assert len(run.lines(path)) == 4


def test_the_scorers_top_results_are_the_passages_query_sent(run):
    assert run.main("--output", run.output) == 0
    index = os.path.join(run.data_dir, paths.INDEX_FILE)
    assert len(run.sent) == 3
    for question, sent in run.sent.items():
        results = retriever.retrieve(index, question, SEARCH_DEPTH, TEST_SERVICE)
        assert [result.chunk.chunk_id for result in results][:3] == sent


# A ranking unlike keyword search's, which puts the 404 section last and the obsolete RFC above its
# replacement.
FAKE_RANKING = ["rfc9110-s8.6-p0", "rfc8446-s2.2-p0", "rfc9846-s2.2-p0", "rfc9110-s15.5.5-p0"]


def test_a_query_and_both_scorers_follow_one_ranking(run, monkeypatch, capsys):
    """Replacing passage retrieval once changes what a query sends, retrieval's ranks and the causes."""

    def fake_retrieve(index_path, question, limit, service, **options):
        return [SearchResult(CHUNKS_BY_ID[chunk_id], 0.0) for chunk_id in FAKE_RANKING[:limit]]

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)
    run.answers["What does 404 not found mean?"] = None

    assert score_retrieval.main(["--data-dir", run.data_dir, "--golden", str(run.golden)]) == 0
    report = capsys.readouterr().out
    assert "not-found   direct               4  -" in report
    assert "resumption  stale-trap           3  yes" in report

    assert run.main("--output", run.output) == 0
    assert run.sent["What does 404 not found mean?"] == FAKE_RANKING[:3]
    not_found = run.lines()[1]
    assert (not_found["retrieval_rank"], not_found["outcome"], not_found["cause"]) == (
        4,
        "abstained",
        "retrieval",
    )


def test_a_rejected_answer_is_recorded(run):
    run.answers["What does 404 not found mean?"] = answer_generator.GenerationResult(
        found=False, answer=None, answer_rejected=True
    )
    assert run.main("--output", run.output) == 0
    first = run.lines()[1]
    assert (first["outcome"], first["response"]["answer_rejected"]) == ("rejected", True)


def test_an_out_of_corpus_question_is_sent_with_the_nearest_passages(run):
    """Vector search finds passages for every question, so the model decides whether to decline."""
    assert run.main("--output", run.output) == 0
    assert len(run.sent["How does QUIC multiplex streams?"]) == 3
    assert run.lines()[3]["outcome"] == "abstained"


def test_a_missing_label_stops_before_any_question(run, capsys):
    run.golden.write_text(GOLDEN.replace('section = "15.5.5"', 'section = "99.9"'))
    assert run.main("--output", run.output) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        "question 'not-found': RFC 9110 section 99.9 isn't in the index.",
        "Nothing was scored. Fix the labels, or rebuild the index with rfc-ingest.",
    ]
    assert (run.sent, run.model_list_calls) == ({}, 0)
    assert not os.path.exists(run.output)


def test_a_key_fact_quote_missing_from_the_index_stops_before_any_question(run, capsys):
    run.golden.write_text(
        GOLDEN.replace(
            'quote = "No representation." }]\n',
            'quote = "No representation." }]\n'
            'key_facts = [{ fact = "Nothing is there", rfc = 9110, section = "15.5.5", quote = "Gone." }]\n',
        )
    )
    assert run.main("--output", run.output) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        "question 'not-found': key fact 1's quote isn't in RFC 9110 section 15.5.5.",
        "Nothing was scored. Fix the labels, or rebuild the index with rfc-ingest.",
    ]
    assert (run.sent, run.model_list_calls) == ({}, 0)
    assert not os.path.exists(run.output)


def test_an_unreachable_ollama_stops_before_any_question(run, capsys):
    run.model_list = requests.ConnectionError("refused")
    assert run.main("--output", run.output) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        "Can't reach Ollama at http://localhost:11434. Start Ollama, for example with `ollama serve`."
    ]
    assert run.sent == {}
    assert not os.path.exists(run.output)


def test_a_missing_model_stops_before_any_question(run, capsys):
    run.model_list = {"models": [{"name": "gemma3:270m", "model": "gemma3:270m", "digest": "e7d3"}]}
    assert run.main("--output", run.output) == 1
    assert capsys.readouterr().err.splitlines() == [
        "Model 'llama3.2' isn't installed in Ollama. Run `ollama pull llama3.2`."
    ]
    assert run.sent == {}


def test_a_missing_index_stops_before_any_question(run, tmp_path, capsys):
    assert main(["--data-dir", str(tmp_path / "empty"), "--golden", str(run.golden)]) == 1
    assert "Run rfc-ingest to build it." in capsys.readouterr().err
    assert run.sent == {}


def test_an_invalid_model_response_is_an_error_and_the_run_goes_on(run, capsys):
    run.answers["What does 404 not found mean?"] = ModelResponseError("The model's output isn't valid JSON.")
    assert run.main("--output", run.output) == 0
    assert "not-found   direct               1  error       generation  -      0/1" in capsys.readouterr().out
    _, first, *rest = run.lines()
    assert first["outcome"] == "error"
    assert first["response"]["error_code"] == "MODEL_INVALID_RESPONSE"
    assert len(rest) == 2


def test_ollama_stopping_during_a_run_keeps_the_earlier_questions(run, capsys):
    run.answers["How is a session resumption done?"] = ModelUnavailableError("Can't reach Ollama.")
    assert run.main("--output", run.output) == 1
    out, err = capsys.readouterr()
    assert "not-found   direct" in out
    assert "resumption" not in out
    assert err.splitlines() == [
        "Stopped at question 'resumption': Can't reach Ollama.",
        f"The run file keeps the 1 questions scored before it: {run.output}",
    ]
    assert [line["type"] for line in run.lines()] == ["run", "question"]
    assert "How does QUIC multiplex streams?" not in run.sent


def test_a_model_with_a_tag_must_match_exactly(run, capsys):
    run.model_list = {"models": [{"name": "llama3.2:1b", "model": "llama3.2:1b", "digest": "x"}]}
    assert run.main("--output", run.output) == 1
    assert "isn't installed in Ollama" in capsys.readouterr().err


def test_commit_state_reads_git():
    commit, changed = commit_state()
    assert commit is not None
    assert re.fullmatch(r"[0-9a-f]{40}", commit)
    assert isinstance(changed, bool)


def test_commit_is_unknown_without_git(run, monkeypatch):
    def no_git(*args, **kwargs):
        raise OSError("git not found")

    monkeypatch.setattr(subprocess, "run", no_git)
    assert commit_state() == (None, None)
    assert run.main("--output", run.output) == 0
    header = run.lines()[0]
    assert (header["commit"], header["working_tree_changed"]) == (None, None)


def test_commit_is_unknown_outside_a_repository(monkeypatch, tmp_path):
    monkeypatch.setattr(score_answers, "ROOT", str(tmp_path))
    assert commit_state() == (None, None)


# --- A hosted candidate (compare-cloud-models task 3.1) ---


GOOD = json.dumps({"found": True, "answer": "An answer.", "citations": ["P1"]})


@pytest.fixture
def hosted(run, monkeypatch):
    """``run`` with the real answer path and a fake SDK client for two fixed candidates.

    ``hosted.outcomes`` is what the client returns or raises in turn, the check request first.
    """
    monkeypatch.setattr(rfc_query, "generate_answer", answer_generator.generate_answer)

    def no_ollama_chat(url, body, timeout):
        raise AssertionError("the configured model was called")

    monkeypatch.setattr(answer_generator, "_post_chat", no_ollama_chat)
    monkeypatch.setattr(answer_models, "CANDIDATES", {(e.provider, e.model): e for e in (OPENAI, GOOGLE)})
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    waits: list[float] = []
    monkeypatch.setattr(answer_models, "_sleep", waits.append)

    class Hosted:
        outcomes: ClassVar[list[object]] = [_openai_reply(GOOD) for _ in range(4)]
        clients: ClassVar[list[FakeClient]] = []
        waited = waits
        sdk = openai

        @staticmethod
        def requests():
            return [request for client in Hosted.clients for request in client.requests]

    Hosted.outcomes = [_openai_reply(GOOD) for _ in range(4)]
    Hosted.clients = []

    def fake_client(provider, api_key, timeout_seconds):
        assert (api_key, timeout_seconds) == (KEY, 120)
        client = FakeClient(Hosted.outcomes)
        Hosted.clients.append(client)
        return client

    monkeypatch.setattr(answer_models, "_client", fake_client)
    return Hosted


def test_a_hosted_candidate_answers_every_question(run, hosted, capsys):
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-test") == 0
    out, err = capsys.readouterr()
    assert out.splitlines()[0].startswith(
        f"Answer scores for 3 questions, from {os.path.join(run.data_dir, paths.INDEX_FILE)}, with "
        "openai:gpt-test (gpt-test-2026-12-01) and 3 passages per query"
    )
    assert err == ""
    requests_sent = hosted.requests()
    assert len(requests_sent) == 4
    assert "What does a 404 status code mean?" in requests_sent[0]["messages"][1]["content"]
    assert "What does 404 not found mean?" in requests_sent[1]["messages"][1]["content"]
    assert run.model_list_calls == 0
    _, *questions = run.lines()
    assert [q["outcome"] for q in questions] == ["correct", "correct", "answered"]


def test_a_hosted_candidates_run_file_records_it(run, hosted):
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-test") == 0
    header = run.lines()[0]
    assert (header["model"], header["model_digest"]) == ("gpt-test", None)
    assert {key: header[key] for key in header if key.startswith("answer_")} == {
        "answer_provider": "openai",
        "answer_model_version": "gpt-test-2026-12-01",
        "answer_reasoning": {"reasoning_effort": "none"},
        "answer_temperature": 0.0,
        "answer_max_tokens": 512,
    }
    assert header["ollama_base_url"] == "http://localhost:11434"


def test_an_ollama_run_records_its_provider(run):
    assert run.main("--output", run.output) == 0
    header = run.lines()[0]
    assert header["answer_provider"] == "ollama"
    assert not {"answer_model_version", "answer_reasoning"} & set(header)


def test_a_hosted_candidates_tokens_are_recorded(run, hosted):
    hosted.outcomes[:] = [_google_reply(GOOD, thoughts=40) for _ in range(4)]
    assert run.main("--output", run.output, "--answer-model", "google:gemini-test") == 0
    timings = run.lines()[1]["response"]["timings"]
    assert (timings["prompt_tokens"], timings["answer_tokens"], timings["model_load_ms"]) == (2400, 180, None)
    assert isinstance(timings["generation_ms"], int)


@pytest.mark.parametrize("value", ["mistral:mistral-large-4-0", "anthropic", "openai:"])
def test_a_provider_not_offered_stops_before_any_question(run, hosted, capsys, value):
    assert run.main("--output", run.output, "--answer-model", value) == 1
    assert "one of the providers anthropic, openai, google" in capsys.readouterr().err
    assert (hosted.requests(), run.model_list_calls) == ([], 0)
    assert not os.path.exists(run.output)


def test_a_model_not_in_the_table_stops_before_any_question(run, hosted, capsys):
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-other") == 1
    assert "openai:gpt-other isn't a candidate" in capsys.readouterr().err
    assert hosted.requests() == []


def test_a_key_not_set_stops_before_any_question(run, hosted, monkeypatch, capsys):
    monkeypatch.delenv("OPENAI_API_KEY")
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-test") == 1
    assert capsys.readouterr().err.splitlines() == ["Set OPENAI_API_KEY to your openai API key."]
    assert hosted.requests() == []
    assert not os.path.exists(run.output)


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (
            lambda sdk: _status_error(sdk, "AuthenticationError", 401, "Incorrect API key provided"),
            "The check request failed: openai refused access with the key in OPENAI_API_KEY (HTTP 401)",
        ),
        (
            lambda sdk: _status_error(sdk, "NotFoundError", 404, "The model `gpt-test` does not exist"),
            "The check request failed: openai doesn't have the model 'gpt-test' (HTTP 404)",
        ),
    ],
)
def test_a_refused_check_request_stops_before_the_run_file(run, hosted, capsys, error, message):
    hosted.outcomes[:] = [error(hosted.sdk)]
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-test") == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith(message)
    assert len(hosted.requests()) == 1
    assert not os.path.exists(run.output)


def test_a_check_reply_that_isnt_an_answer_stops_before_the_run_file(run, hosted, capsys):
    hosted.outcomes[:] = [_openai_reply("Sure! A 404 means not found.")]
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-test") == 1
    assert capsys.readouterr().err.splitlines() == [
        "The check request's reply isn't an answer: The model's output isn't valid JSON. "
        "The reply: 'Sure! A 404 means not found.'"
    ]
    assert not os.path.exists(run.output)


def test_a_check_reply_that_repeats_the_key_is_shown_without_it(run, hosted, capsys):
    hosted.outcomes[:] = [_openai_reply(f"Your key is {KEY}, and   a 404 means not found.")]
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-test") == 1
    err = capsys.readouterr().err
    assert KEY not in err
    assert err.endswith("The reply: 'Your key is ***, and a 404 means not found.'\n")


def test_a_check_reply_that_declines_passes(run, hosted):
    hosted.outcomes[0] = _openai_reply(json.dumps({"found": False, "answer": "", "citations": []}))
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-test") == 0


def test_a_rate_limit_once_is_retried_and_the_run_goes_on(run, hosted):
    hosted.outcomes.insert(2, _status_error(hosted.sdk, "RateLimitError", 429, "slow down"))
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-test") == 0
    assert hosted.waited == [5]
    assert [q["outcome"] for q in run.lines()[1:]] == ["correct", "correct", "answered"]


def test_a_provider_that_keeps_failing_stops_the_run_and_keeps_earlier_questions(run, hosted, capsys):
    hosted.outcomes[2:] = [
        _status_error(hosted.sdk, "InternalServerError", 500, "server error") for _ in range(4)
    ]
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-test") == 1
    assert capsys.readouterr().err.splitlines() == [
        "Stopped at question 'resumption': openai didn't answer after 4 tries. The last problem: HTTP 500: "
        "server error.",
        f"The run file keeps the 1 questions scored before it: {run.output}",
    ]
    assert [line["type"] for line in run.lines()] == ["run", "question"]
    assert hosted.waited == [5, 20, 60]


@pytest.mark.parametrize("verbose", ["-v", "-vv"])
def test_the_key_is_kept_out_of_the_output_and_the_run_file(run, hosted, capsys, verbose):
    hosted.outcomes.insert(2, _status_error(hosted.sdk, "RateLimitError", 429, f"slow down, {KEY}"))
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-test", verbose) == 0
    out, err = capsys.readouterr()
    assert "Trying again in 5 seconds" in err
    assert "***" in err
    with open(run.output, encoding="utf-8") as file:
        saved = file.read()
    for text in (out, err, saved):
        assert KEY not in text


# --- The configured Anthropic model (switch-answer-model) ---


@pytest.fixture
def configured(run, monkeypatch, tmp_path):
    """``run`` with the configured provider set to Anthropic, the real answer path, and a fake SDK
    client built in place of the package's. ``configured.outcomes`` is what it returns or raises in
    turn, the check request first."""
    from rfc_qa.generation import anthropic_model

    write_toml(tmp_path / "config" / paths.QUERY_CONFIG_FILE, query_config(provider="anthropic"))
    monkeypatch.setattr(rfc_query, "generate_answer", answer_generator.generate_answer)

    def no_ollama_chat(url, body, timeout):
        raise AssertionError("the Ollama answer model was called")

    monkeypatch.setattr(answer_generator, "_post_chat", no_ollama_chat)
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)

    class Configured:
        outcomes: ClassVar[list[object]] = []
        clients: ClassVar[list[FakeClient]] = []

        @staticmethod
        def requests():
            return [request for client in Configured.clients for request in client.requests]

    Configured.outcomes = [_anthropic_reply(GOOD, model="claude-haiku-5-5") for _ in range(4)]
    Configured.clients = []

    def fake_client(api_key, timeout_seconds, tries):
        assert (api_key, timeout_seconds) == (KEY, 15)
        client = FakeClient(Configured.outcomes)
        Configured.clients.append(client)
        return AsyncFake(client, tries)

    monkeypatch.setattr(anthropic_model, "_client", fake_client)
    return Configured


def test_configured_anthropic_model_from_the_scenario(run, configured, capsys):
    """The check request goes first, then every question, each through a client of its own."""
    assert run.main("--output", run.output) == 0
    out, _ = capsys.readouterr()
    assert out.splitlines()[0].startswith(
        f"Answer scores for 3 questions, from {os.path.join(run.data_dir, paths.INDEX_FILE)}, with "
        "anthropic:claude-haiku-5-5 (claude-haiku-5-5) and 3 passages per query"
    )
    assert len(configured.clients) == 4
    requests_sent = configured.requests()
    assert len(requests_sent) == 4
    assert "What does a 404 status code mean?" in requests_sent[0]["messages"][0]["content"]
    assert all(request["thinking"] == {"type": "disabled"} for request in requests_sent)
    assert run.model_list_calls == 0
    _, *questions = run.lines()
    assert [q["outcome"] for q in questions] == ["correct", "correct", "answered"]


def test_configured_anthropic_model_recorded_from_the_scenario(run, configured):
    assert run.main("--output", run.output) == 0
    header = run.lines()[0]
    assert (header["model"], header["model_digest"]) == ("claude-haiku-5-5", None)
    assert {key: header[key] for key in header if key.startswith("answer_")} == {
        "answer_provider": "anthropic",
        "answer_model_version": "claude-haiku-5-5",
        "answer_reasoning": {"thinking": {"type": "disabled"}, "effort": "low"},
        "answer_temperature": None,
        "answer_max_tokens": 512,
    }
    assert header["ollama_base_url"] == "http://localhost:11434"


def test_configured_settings_match_the_candidates(run, configured):
    """The configured model records what change 7's run of the same model recorded."""
    assert run.main("--output", run.output) == 0
    header = run.lines()[0]
    candidate = answer_models.candidate("anthropic", "claude-haiku-5-5")
    assert header["answer_reasoning"] == dict(candidate.reasoning)
    assert header["answer_max_tokens"] == candidate.max_tokens(512)


def test_configured_models_key_rejected_from_the_scenario(run, configured, capsys):
    import anthropic

    configured.outcomes[:] = [_status_error(anthropic, "AuthenticationError", 401, "invalid x-api-key")]
    assert run.main("--output", run.output) == 1
    err = capsys.readouterr().err
    assert "The check request failed: Anthropic refused the key in ANTHROPIC_API_KEY (HTTP 401)" in err
    assert not os.path.exists(run.output)


def test_configured_models_key_not_set_from_the_scenario(run, configured, monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert run.main("--output", run.output) == 1
    assert "Set ANTHROPIC_API_KEY to your Anthropic API key" in capsys.readouterr().err
    assert configured.clients == []
    assert not os.path.exists(run.output)
    assert run.sent == {}


def test_configured_models_tokens_recorded_from_the_scenario(run, configured):
    configured.outcomes[:] = [
        _anthropic_reply(GOOD, model="claude-haiku-5-5", input_tokens=2551, output_tokens=150)
        for _ in range(4)
    ]
    assert run.main("--output", run.output) == 0
    timings = run.lines()[1]["response"]["timings"]
    assert (timings["prompt_tokens"], timings["answer_tokens"], timings["model_load_ms"]) == (2551, 150, None)
    assert isinstance(timings["generation_ms"], int)


def test_a_named_candidate_still_answers_when_anthropic_is_configured(run, configured, hosted):
    assert run.main("--output", run.output, "--answer-model", "openai:gpt-test") == 0
    assert configured.clients == []
    assert run.lines()[0]["answer_provider"] == "openai"


def test_configured_models_check_reply_is_shown_without_the_key(run, configured, capsys):
    configured.outcomes[:] = [_anthropic_reply(f"Not JSON, and the key is {KEY}", model="claude-haiku-5-5")]
    assert run.main("--output", run.output) == 1
    err = capsys.readouterr().err
    assert KEY not in err
    assert "The check request's reply isn't an answer: " in err
    assert err.endswith("The reply: 'Not JSON, and the key is ***'\n")
    assert not os.path.exists(run.output)
