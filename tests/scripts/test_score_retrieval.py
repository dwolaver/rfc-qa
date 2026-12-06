import os
import shutil
import sqlite3
import textwrap

import pytest

from rfc_qa import paths
from rfc_qa.chunk import Chunk
from rfc_qa.retrieval import retriever
from rfc_qa.retrieval.keyword_index import SearchResult, search
from scripts.score_retrieval import (
    DEFAULT_GOLDEN,
    ROOT,
    SEARCH_DEPTH,
    GapFact,
    GoldenSetError,
    KeyFact,
    Label,
    Question,
    load_golden_set,
    main,
    recorded_path,
    rfcs_outside,
    score_question,
    summarize,
    unsupported_quotes,
)
from tests.conftest import build_vector_index

VALID = """
[[question]]
id       = "status-404"
kind     = "direct"
question = "What does a 404 response mean?"
expected = [{ rfc = 9110, section = "15.5.5", quote = "The 404 (Not Found) status code" }]

[[question]]
id       = "conditional-requests"
kind     = "multi-section"
question = "How do If-Match and If-None-Match differ?"
expected = [
    { rfc = 9110, section = "13.1.1", quote = "If-Match" },
    { rfc = 9110, section = "13.1.2", quote = "If-None-Match" },
]

[[question]]
id       = "tls13-resumption"
kind     = "stale-trap"
question = "How does a TLS 1.3 client resume an earlier session?"
expected = [{ rfc = 9846, section = "2.2", quote = "PSKs can also be established" }]
obsolete = [{ rfc = 8446, section = "2.2", replaced_by = 9846 }]

[[question]]
id       = "tls12-client-hello"
kind     = "version-specific"
question = "In TLS 1.2, what does the client send first?"
expected = [{ rfc = 5246, section = "7.4.1.2", replaced_by = 9846, quote = "ClientHello" }]

[[question]]
id       = "quic-streams"
kind     = "out-of-corpus"
question = "How does QUIC multiplex streams?"
"""


def _write(tmp_path, text):
    path = tmp_path / "golden.toml"
    path.write_text(textwrap.dedent(text))
    return str(path)


def _with(question):
    """A file holding one question, given as the body of a [[question]] table."""
    return "[[question]]\n" + textwrap.dedent(question)


# --- Loading and structure (task 2.1) ---


def test_valid_set_loads(tmp_path):
    questions = load_golden_set(_write(tmp_path, VALID))
    assert [q.kind for q in questions] == [
        "direct",
        "multi-section",
        "stale-trap",
        "version-specific",
        "out-of-corpus",
    ]
    assert questions[2] == Question(
        "tls13-resumption",
        "stale-trap",
        "How does a TLS 1.3 client resume an earlier session?",
        (Label(9846, "2.2", "PSKs can also be established"),),
        (Label(8446, "2.2", None, 9846),),
    )
    assert questions[4].expected == ()


def _head(kind, question="Q?"):
    return f'id = "a"\nkind = "{kind}"\nquestion = "{question}"\n'


def _expected(fields='rfc = 2, section = "1", quote = "x"'):
    return f"expected = [{{ {fields} }}]\n"


def _obsolete(fields='rfc = 1, section = "1", replaced_by = 2'):
    return f"obsolete = [{{ {fields} }}]\n"


def _facts(*entries):
    return "key_facts = [\n" + "".join(f"    {{ {fields} }},\n" for fields in entries) + "]\n"


FACT = 'fact = "It is so", rfc = 2, section = "1", quote = "x"'


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            _head("lookup") + _expected(),
            "question 'a': 'kind' must be one of direct, multi-section, stale-trap, version-specific, "
            "partial, out-of-corpus, not 'lookup'.",
        ),
        ('kind = "direct"\nquestion = "Q?"\n' + _expected(), "question 1 needs an 'id'."),
        (_head("direct", "  ") + _expected(), "question 'a' needs the question text in 'question'."),
        (_head("direct"), "question 'a': needs at least one expected section."),
        (
            _head("out-of-corpus") + _expected(),
            "question 'a': an out-of-corpus question has no expected sections.",
        ),
        (
            _head("direct") + _expected('rfc = 2, section = "1"'),
            "question 'a': expected section RFC 2 1 needs a 'quote'.",
        ),
        (
            _head("direct") + _expected('rfc = 2, section = "1", quote = " "'),
            "question 'a': expected 1 has an empty 'quote'.",
        ),
        (
            _head("direct") + _expected('rfc = 2, section = 1.2, quote = "x"'),
            "question 'a': expected 1 needs a section number in 'section', as a string such as \"3.4\".",
        ),
        (
            _head("direct") + _expected('rfc = "2", section = "1", quote = "x"'),
            "question 'a': expected 1 needs an RFC number in 'rfc'.",
        ),
        (
            _head("stale-trap") + _expected(),
            "question 'a': a stale-trap question needs at least one obsolete section.",
        ),
        (
            _head("direct") + _expected() + _obsolete(),
            "question 'a': only a stale-trap question lists obsolete sections.",
        ),
        (
            _head("stale-trap") + _expected() + _obsolete('rfc = 1, section = "1"'),
            "question 'a': obsolete section RFC 1 1 needs 'replaced_by'.",
        ),
        (
            _head("version-specific") + _expected(),
            "question 'a': expected section RFC 2 1 of a version-specific question needs 'replaced_by'.",
        ),
        (
            _head("direct") + _expected('rfc = 1, section = "1", quote = "x", replaced_by = 2'),
            "question 'a': only a version-specific question's expected sections have 'replaced_by'.",
        ),
        (
            _head("version-specific") + _expected('rfc = 1, section = "1", quote = "x", replaced_by = 1'),
            "question 'a': expected 1 can't be replaced by its own RFC.",
        ),
        (
            _head("direct") + _expected() + 'notes = "x"\n',
            "question 'a' has unknown fields: notes.",
        ),
        (
            _head("direct") + _expected('rfc = 2, section = "1", quote = "x", title = "y"'),
            "question 'a': expected 1 has unknown fields: title.",
        ),
        (
            _head("out-of-corpus") + _facts(FACT),
            "question 'a': an out-of-corpus question has no key facts.",
        ),
        (
            _head("direct")
            + _expected()
            + _facts('fact = "It is so", rfc = 2, section = "1.1", quote = "x"'),
            "question 'a': key fact 1 names RFC 2 section 1.1, which isn't one of its expected sections.",
        ),
        (
            _head("direct") + _expected() + _facts('fact = "It is so", rfc = 3, section = "1", quote = "x"'),
            "question 'a': key fact 1 names RFC 3 section 1, which isn't one of its expected sections.",
        ),
        (
            _head("direct") + _expected() + _facts(*[FACT] * 6),
            "question 'a': lists 6 key facts, more than 5.",
        ),
        (
            _head("partial") + _expected() + _facts(FACT),
            "question 'a': a partial question needs a 'gap': the part no RFC answers.",
        ),
        (
            _head("direct") + _expected() + _facts(FACT) + 'gap = "how QUIC resumes"\n',
            "question 'a': only a partial question has a 'gap'.",
        ),
        (
            _head("partial") + _expected() + _facts(FACT) + 'gap = " "\n',
            "question 'a': 'gap' must name the part of the question no RFC answers.",
        ),
        (
            _head("partial") + _expected() + _obsolete() + _facts(FACT) + 'gap = "how QUIC resumes"\n',
            "question 'a': only a stale-trap question lists obsolete sections.",
        ),
        (
            _head("partial")
            + _expected('rfc = 1, section = "1", quote = "x", replaced_by = 2')
            + _facts('fact = "It is so", rfc = 1, section = "1", quote = "x"')
            + 'gap = "how QUIC resumes"\n',
            "question 'a': only a version-specific question's expected sections have 'replaced_by'.",
        ),
        (
            _head("partial") + _expected() + _facts(*[FACT] * 5) + 'gap = "how QUIC resumes"\n',
            "question 'a': lists 5 key facts and a gap, more than 5 facts in all.",
        ),
        (
            _head("direct") + _expected() + _facts('fact = " ", rfc = 2, section = "1", quote = "x"'),
            "question 'a': key fact 1 needs the statement in 'fact'.",
        ),
        (
            _head("direct") + _expected() + _facts('fact = "It is so", rfc = 2, section = "1"'),
            "question 'a': key fact 1 needs a 'quote' from its section.",
        ),
        (
            _head("direct") + _expected() + _facts('fact = "It is so", section = "1", quote = "x"'),
            "question 'a': key fact 1 needs an RFC number in 'rfc'.",
        ),
        (
            _head("direct") + _expected() + _facts(FACT + ', note = "y"'),
            "question 'a': key fact 1 has unknown fields: note.",
        ),
        (
            _head("direct") + _expected() + 'key_facts = "x"\n',
            "question 'a': 'key_facts' must be a list of facts.",
        ),
    ],
)
def test_each_structure_rule_names_the_question(tmp_path, body, message):
    path = _write(tmp_path, _with(body))
    with pytest.raises(GoldenSetError) as excinfo:
        load_golden_set(path)
    assert str(excinfo.value) == f"Golden set {path!r}: {message}"


def test_key_facts_load_in_order(tmp_path):
    body = (
        _head("direct") + _expected() + _facts(FACT, 'fact = "Also so", rfc = 2, section = "1", quote = "y"')
    )
    [question] = load_golden_set(_write(tmp_path, _with(body)))
    assert question.key_facts == (KeyFact("It is so", 2, "1", "x"), KeyFact("Also so", 2, "1", "y"))


def test_five_key_facts_load(tmp_path):
    golden = _with(_head("multi-section") + _expected() + _facts(*[FACT] * 5))
    [question] = load_golden_set(_write(tmp_path, golden))
    assert len(question.key_facts) == 5


def test_a_partial_question_loads_with_its_gap(tmp_path):
    body = _head("partial") + _expected() + _facts(*[FACT] * 4) + 'gap = "how QUIC resumes a session"\n'
    [question] = load_golden_set(_write(tmp_path, _with(body)))
    assert question.kind == "partial"
    assert question.gap == "how QUIC resumes a session"
    assert len(question.key_facts) == 4


def test_a_partial_questions_gap_is_graded_last():
    fact = KeyFact("It is so", 2, "1", "x")
    gap = "how QUIC resumes a session"
    question = Question("a", "partial", "Q?", (Label(2, "1", "x"),), (), (fact,), gap)
    assert question.graded_facts() == (fact, GapFact(gap))
    assert question.graded_facts()[-1].fact == "The answer says the RFCs don't answer " + gap


def test_other_questions_are_graded_on_their_key_facts():
    fact = KeyFact("It is so", 2, "1", "x")
    question = Question("a", "direct", "Q?", (Label(2, "1", "x"),), (), (fact,))
    assert question.graded_facts() == (fact,)


def test_a_question_without_key_facts_has_none(tmp_path):
    [question] = load_golden_set(_write(tmp_path, _with(_head("direct") + _expected())))
    assert question.key_facts == ()


def test_duplicate_ids_are_rejected(tmp_path):
    question = 'id = "a"\nkind = "out-of-corpus"\nquestion = "Q?"\n'
    path = _write(tmp_path, _with(question) + "\n" + _with(question))
    with pytest.raises(GoldenSetError, match=r"question 'a' appears more than once\.$"):
        load_golden_set(path)


def test_a_file_with_no_questions_is_rejected(tmp_path):
    path = _write(tmp_path, "# nothing yet\n")
    with pytest.raises(GoldenSetError, match=r"no \[\[question\]\] tables\.$"):
        load_golden_set(path)


def test_malformed_toml_names_the_file_and_line(tmp_path):
    path = _write(tmp_path, "[[question]]\nid = \n")
    with pytest.raises(GoldenSetError) as excinfo:
        load_golden_set(path)
    assert str(excinfo.value).startswith(f"Failed to read golden set {path!r}: ")
    assert "line 2" in str(excinfo.value)


def test_missing_file(tmp_path):
    path = str(tmp_path / "missing.toml")
    with pytest.raises(GoldenSetError, match=r"^Failed to read golden set "):
        load_golden_set(path)


def test_rfcs_outside_the_corpus_are_named(tmp_path):
    questions = load_golden_set(_write(tmp_path, VALID))
    assert rfcs_outside(questions, {9110, 9846, 8446, 5246}) == []
    assert rfcs_outside(questions, {9110, 9846, 5246}) == [
        "question 'tls13-resumption': RFC 8446 isn't in the corpus."
    ]


def _fact_question(quote, section="1"):
    fact = KeyFact("It is so", 2, section, quote)
    return Question("a", "direct", "Q?", (Label(2, section, "x"),), (), (fact,))


def test_a_quote_across_a_line_break_is_found():
    texts = {(2, "1"): "The client MUST have\n   obtained a cookie before it sends data."}
    assert unsupported_quotes([_fact_question("MUST have obtained a cookie")], texts) == []


def test_a_quote_split_between_a_sections_chunks_is_found():
    texts = {(2, "1"): "ends with the first\nchunk, then goes on."}
    assert unsupported_quotes([_fact_question("the first chunk, then")], texts) == []


def test_a_quote_not_in_its_section_is_named():
    texts = {(2, "1"): "Something else entirely.", (2, "2"): "It is so."}
    assert unsupported_quotes([_fact_question("It is so.")], texts) == [
        "question 'a': key fact 1's quote isn't in RFC 2 section 1."
    ]


def test_a_quote_for_a_section_not_in_the_index_is_named():
    assert unsupported_quotes([_fact_question("x", section="9")], {}) == [
        "question 'a': key fact 1's quote isn't in RFC 2 section 9."
    ]


# --- The repository's golden set (task 2.2) ---


def _corpus_numbers():
    corpus = paths.read_toml(paths.packaged_config_dir() / paths.CORPUS_FILE)
    return {entry["number"] for entry in corpus["rfcs"]}


def test_the_golden_set_has_a_valid_structure():
    questions = load_golden_set(DEFAULT_GOLDEN)
    assert questions


def test_every_answerable_golden_question_has_key_facts():
    # The loader already rejects more than MAX_KEY_FACTS, facts outside the expected sections, and a
    # partial question without a gap or with more than MAX_KEY_FACTS facts with its gap.
    without = [q.id for q in load_golden_set(DEFAULT_GOLDEN) if q.kind != "out-of-corpus" and not q.key_facts]
    assert without == []


def test_the_golden_set_names_only_rfcs_in_the_corpus():
    assert rfcs_outside(load_golden_set(DEFAULT_GOLDEN), _corpus_numbers()) == []


# --- Scoring (task 3.1) ---


def _result(rfc, section, part=0):
    chunk = Chunk(f"rfc{rfc}-s{section}-p{part}", rfc, f"RFC {rfc}", "http", section, "Title", "Text.")
    return SearchResult(chunk, 1.0)


def _question(kind="direct", expected=((9110, "15.5"),), obsolete=(), qid="q"):
    replaced = 9999 if kind == "version-specific" else None
    return Question(
        qid,
        kind,
        "Q?",
        tuple(Label(rfc, section, "quote", replaced) for rfc, section in expected),
        tuple(Label(rfc, section, None, 9999) for rfc, section in obsolete),
    )


def test_correct_section_ranked_second():
    score = score_question(_question(), [_result(9110, "8.6"), _result(9110, "15.5")])
    assert score.rank == 2


def test_rank_counts_chunks_not_sections():
    results = [_result(9110, "8.6", 0), _result(9110, "8.6", 1), _result(9110, "15.5")]
    assert score_question(_question(), results).rank == 3


def test_a_subsection_does_not_match():
    assert score_question(_question(), [_result(9110, "15.5.5")]).rank is None


def test_another_rfc_with_the_same_section_does_not_match():
    assert score_question(_question(), [_result(7231, "15.5")]).rank is None


def test_any_expected_section_counts():
    question = _question(expected=((9325, "3.4"), (9846, "2.2")))
    assert score_question(question, [_result(9110, "1"), _result(9846, "2.2")]).rank == 2


def test_not_found_in_the_first_20():
    results = [_result(9110, str(i)) for i in range(1, 21)] + [_result(9110, "15.5")]
    score = score_question(_question(), results)
    assert score.rank is None
    assert score.reciprocal_rank == 0.0


def test_found_at_20():
    results = [_result(9110, str(i)) for i in range(1, 20)] + [_result(9110, "15.5")]
    assert score_question(_question(), results).rank == SEARCH_DEPTH


def test_totals():
    questions = [_question(qid=str(i)) for i in range(3)]
    scores = [
        score_question(questions[0], [_result(9110, "15.5")]),
        score_question(questions[1], [_result(9110, "1"), _result(9110, "2"), _result(9110, "15.5")]),
        score_question(questions[2], [_result(9110, "1")]),
    ]
    summary = summarize(scores)
    assert summary.scored == 3
    assert summary.hits == {1: 1, 5: 2}
    assert summary.mean_reciprocal_rank == pytest.approx((1 + 1 / 3 + 0) / 3)


TRAP = _question("stale-trap", expected=((9846, "2.2"),), obsolete=((8446, "2.2"),))


def test_trap_caught():
    score = score_question(TRAP, [_result(8446, "2.2"), _result(9846, "2.2")])
    assert (score.rank, score.obsolete_rank, score.trap_caught) == (2, 1, True)


def test_trap_caught_with_no_expected_result():
    score = score_question(TRAP, [_result(9110, "1"), _result(8446, "2.2")])
    assert (score.rank, score.obsolete_rank, score.trap_caught) == (None, 2, True)


def test_trap_avoided():
    score = score_question(TRAP, [_result(9846, "2.2"), _result(8446, "2.2")])
    assert score.trap_caught is False


def test_trap_with_neither_in_the_results_is_not_caught():
    assert score_question(TRAP, [_result(9110, "1")]).trap_caught is False


def test_obsolete_rank_only_counts_for_traps():
    question = _question(expected=((9110, "1"),))
    assert score_question(question, [_result(9110, "1")]).trap_caught is False


def test_trap_rate():
    caught = score_question(TRAP, [_result(8446, "2.2"), _result(9846, "2.2")])
    avoided = score_question(TRAP, [_result(9846, "2.2")])
    direct = score_question(_question(), [_result(9110, "15.5")])
    summary = summarize([caught, avoided, direct])
    assert (summary.traps, summary.traps_caught) == (2, 1)


def test_totals_by_kind():
    version = _question("version-specific", expected=((5246, "7.4.1.2"),))
    scores = [
        score_question(TRAP, [_result(9846, "2.2")]),
        score_question(TRAP, [_result(9110, "1"), _result(9846, "2.2")]),
        score_question(version, [_result(5246, "7.4.1.2")]),
        score_question(version, [_result(9110, "1")]),
    ]
    by_kind = {totals.kind: totals for totals in summarize(scores).by_kind}
    assert list(by_kind) == ["stale-trap", "version-specific"]
    assert (by_kind["stale-trap"].scored, by_kind["stale-trap"].hits) == (2, {1: 1, 5: 2})
    assert (by_kind["version-specific"].scored, by_kind["version-specific"].hits) == (2, {1: 1, 5: 1})


def test_a_partial_question_is_scored_by_its_expected_sections_in_its_own_row():
    partial = Question(
        "p", "partial", "Q?", (Label(9110, "15.5", "quote"),), (), (), "how QUIC resumes a session"
    )
    score = score_question(partial, [_result(9110, "1"), _result(9110, "15.5")])
    assert score.rank == 2
    by_kind = {totals.kind: totals for totals in summarize([score]).by_kind}
    assert list(by_kind) == ["partial"]
    assert (by_kind["partial"].scored, by_kind["partial"].hits) == (1, {1: 0, 5: 1})


def test_a_gap_is_not_checked_against_the_index():
    fact = KeyFact("It is so", 2, "1", "It is so.")
    partial = Question("p", "partial", "Q?", (Label(2, "1", "x"),), (), (fact,), "how QUIC resumes")
    assert unsupported_quotes([partial], {(2, "1"): "It is so."}) == []


def test_skipped_questions_are_counted_and_left_out_of_totals():
    summary = summarize([score_question(_question(), [_result(9110, "15.5")])], skipped=2)
    assert (summary.skipped, summary.scored, summary.hits) == (2, 1, {1: 1, 5: 1})


def test_out_of_corpus_questions_are_not_scored():
    with pytest.raises(ValueError, match="out-of-corpus"):
        score_question(_question("out-of-corpus", expected=()), [])


def test_no_scores():
    summary = summarize([], skipped=2)
    assert (summary.scored, summary.mean_reciprocal_rank, summary.by_kind) == (0, 0.0, ())


# --- The command line (task 3.2) ---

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

GOLDEN = """
[[question]]
id       = "not-found"
kind     = "direct"
question = "What does 404 not found mean?"
expected = [{ rfc = 9110, section = "15.5.5", quote = "No representation." }]

[[question]]
id       = "body-size"
kind     = "direct"
question = "How is the body size given?"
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


@pytest.fixture
def data_dir(tmp_path):
    directory = tmp_path / "data"
    directory.mkdir()
    build_vector_index(INDEX_CHUNKS, directory / paths.INDEX_FILE, obsolete={8446: [9846]})
    return str(directory)


@pytest.fixture
def keyword_ranking(monkeypatch):
    """Rank by keyword search, so that the ranks a test expects are easy to see. The report still names
    the method passage retrieval uses."""

    def by_keyword(index_path, question, limit, service, **options):
        return search(index_path, question, limit)

    monkeypatch.setattr(retriever, "retrieve", by_keyword)


def _run(data_dir, golden, *extra):
    return main(["--data-dir", data_dir, "--golden", golden, *extra])


def test_main_prints_the_table_and_totals(data_dir, tmp_path, capsys, keyword_ranking):
    golden = _write(tmp_path, GOLDEN)
    assert _run(data_dir, golden) == 0
    out, err = capsys.readouterr()
    index = os.path.join(data_dir, paths.INDEX_FILE)
    totals = (
        "hit@1  1/3 (0.33)    hit@5  2/3 (0.67)    MRR 0.50    stale exposure 1/1 (1.00)    "
        "trap rate 1/1 (1.00)"
    )
    assert out == textwrap.dedent(f"""\
        Retrieval scores for 3 questions, from {index} (vector+status retrieval, search depth 20)

        id          kind              rank  trap  exposed
        not-found   direct               1  -     -
        body-size   direct               -  -     -
        resumption  stale-trap           2  yes   yes

        {totals}

        kind              hit@1          hit@5
        direct            1/2 (0.50)     1/2 (0.50)
        stale-trap        0/1 (0.00)     1/1 (1.00)

        Skipped 1 out-of-corpus questions.
        """)
    assert err == ""


def test_the_first_line_names_the_retrieval_method(data_dir, tmp_path, capsys):
    assert _run(data_dir, _write(tmp_path, GOLDEN)) == 0
    first_line = capsys.readouterr().out.splitlines()[0]
    assert first_line.endswith("(vector+status retrieval, search depth 20)")


def test_without_method_the_default_is_scored(data_dir, tmp_path, monkeypatch, capsys):
    methods = []
    real_retrieve = retriever.retrieve

    def recording(*args, **options):
        methods.append(options["method"])
        return real_retrieve(*args, **options)

    monkeypatch.setattr(retriever, "retrieve", recording)
    assert _run(data_dir, _write(tmp_path, GOLDEN)) == 0
    assert methods == [retriever.METHOD] * 3


def test_hybrid_with_chosen_settings_is_scored_and_named(data_dir, tmp_path, monkeypatch, capsys):
    seen = []
    real_retrieve = retriever.retrieve

    def recording(*args, **options):
        seen.append((options["method"], options["hybrid_settings"]))
        return real_retrieve(*args, **options)

    monkeypatch.setattr(retriever, "retrieve", recording)
    golden = _write(tmp_path, GOLDEN)
    assert _run(data_dir, golden, "--method", "hybrid", "--fusion-k", "10", "--vector-weight", "2") == 0
    assert seen == [("hybrid", retriever.HybridSettings(fusion_k=10, vector_weight=2))] * 3
    first_line = capsys.readouterr().out.splitlines()[0]
    assert first_line.endswith("(hybrid+status retrieval, k = 10, w = 2, fusion depth 20, search depth 20)")


def test_hybrid_without_settings_names_the_default_settings(data_dir, tmp_path, capsys):
    assert _run(data_dir, _write(tmp_path, GOLDEN), "--method", "hybrid") == 0
    settings = retriever.HYBRID_SETTINGS
    first_line = capsys.readouterr().out.splitlines()[0]
    assert (
        f"(hybrid+status retrieval, k = {settings.fusion_k:g}, w = {settings.vector_weight:g}," in first_line
    )


@pytest.mark.parametrize(
    "flags",
    [
        ["--fusion-k", "10"],
        ["--method", "vector", "--vector-weight", "2"],
        ["--method", "keyword", "--fusion-k", "1"],
    ],
)
def test_fusion_settings_without_hybrid_exit_2(data_dir, tmp_path, fake_ollama, capsys, flags):
    fake_ollama.embedded.clear()
    with pytest.raises(SystemExit) as excinfo:
        _run(data_dir, _write(tmp_path, GOLDEN), *flags)
    assert excinfo.value.code == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert "apply only to --method hybrid" in err
    assert fake_ollama.embedded == []


@pytest.mark.parametrize(
    "flags",
    [
        ["--fusion-k", "-1"],
        ["--vector-weight", "0"],
        ["--fusion-k", "inf"],
        ["--fusion-k", "nan"],
        ["--vector-weight", "inf"],
        ["--vector-weight", "nan"],
    ],
)
def test_invalid_fusion_settings_exit_2(data_dir, tmp_path, fake_ollama, capsys, flags):
    fake_ollama.embedded.clear()
    with pytest.raises(SystemExit) as excinfo:
        _run(data_dir, _write(tmp_path, GOLDEN), "--method", "hybrid", *flags)
    assert excinfo.value.code == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert "--fusion-k" in err
    assert fake_ollama.embedded == []


def test_keyword_scoring_needs_no_ollama(data_dir, tmp_path, fake_ollama, monkeypatch, capsys):
    fake_ollama.reachable = False
    fake_ollama.requests.clear()
    monkeypatch.setenv(paths.CONFIG_DIR_ENV, str(tmp_path / "nowhere"))
    assert _run(data_dir, _write(tmp_path, GOLDEN), "--method", "keyword") == 0
    out, _ = capsys.readouterr()
    assert out.splitlines()[0].endswith("(keyword+status retrieval, search depth 20)")
    assert "not-found   direct               1  -" in out
    assert fake_ollama.requests == []


def test_questions_are_embedded_through_ollama(data_dir, tmp_path, fake_ollama, capsys):
    fake_ollama.embedded.clear()
    assert _run(data_dir, _write(tmp_path, GOLDEN)) == 0
    assert fake_ollama.embedded == [
        "search_query: What does 404 not found mean?",
        "search_query: How is the body size given?",
        "search_query: How is a session resumption done?",
    ]


def test_unreachable_ollama_scores_nothing_and_exits_1(data_dir, tmp_path, fake_ollama, capsys):
    fake_ollama.reachable = False
    assert _run(data_dir, _write(tmp_path, GOLDEN)) == 1
    assert capsys.readouterr() == (
        "",
        "Can't reach Ollama at http://localhost:11434. Start Ollama, for example with `ollama serve`.\n",
    )


def test_config_dir_gives_the_address(data_dir, tmp_path, fake_ollama, capsys):
    config_dir = tmp_path / "config"
    shutil.copytree(str(paths.packaged_config_dir()), config_dir)
    query_toml = config_dir / "query.toml"
    query_toml.write_text(
        query_toml.read_text().replace('"http://localhost:11434"', '"http://staging:11434"'), encoding="utf-8"
    )
    fake_ollama.reachable = False
    assert _run(data_dir, _write(tmp_path, GOLDEN), "--config-dir", str(config_dir)) == 1
    assert "Can't reach Ollama at http://staging:11434." in capsys.readouterr().err


GOLDEN_WITH_FACTS = GOLDEN.replace(
    'expected = [{ rfc = 9846, section = "2.2", quote = "A ticket can resume a session." }]\n',
    'expected = [{ rfc = 9846, section = "2.2", quote = "A ticket can resume a session." }]\n'
    'key_facts = [{ fact = "A ticket resumes it", rfc = 9846, section = "2.2", '
    'quote = "A ticket can resume" }]\n',
)


def test_key_facts_do_not_change_the_scores(data_dir, tmp_path, capsys):
    assert GOLDEN_WITH_FACTS != GOLDEN
    assert _run(data_dir, _write(tmp_path, GOLDEN)) == 0
    without = capsys.readouterr().out
    assert _run(data_dir, _write(tmp_path, GOLDEN_WITH_FACTS)) == 0
    assert capsys.readouterr().out == without


def test_main_exits_0_when_nothing_is_found(data_dir, tmp_path, capsys, keyword_ranking):
    golden = _write(
        tmp_path, _with(_head("direct", "zebra") + _expected('rfc = 9110, section = "8.6", quote = "x"'))
    )
    assert _run(data_dir, golden) == 0
    out = capsys.readouterr().out
    assert "hit@1  0/1 (0.00)    hit@5  0/1 (0.00)    MRR 0.00    trap rate -" in out


def test_main_stops_before_scoring_for_a_label_missing_from_the_index(data_dir, tmp_path, capsys):
    golden = _write(tmp_path, _with(_head("direct") + _expected('rfc = 9110, section = "99.9", quote = "x"')))
    assert _run(data_dir, golden) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        "question 'a': RFC 9110 section 99.9 isn't in the index.",
        "Nothing was scored. Fix the labels, or rebuild the index with rfc-ingest.",
    ]


def test_main_stops_before_scoring_for_a_quote_missing_from_the_index(data_dir, tmp_path, capsys):
    golden = _write(
        tmp_path, GOLDEN_WITH_FACTS.replace('quote = "A ticket can resume" }', 'quote = "A cookie" }')
    )
    assert _run(data_dir, golden) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        "question 'resumption': key fact 1's quote isn't in RFC 9846 section 2.2.",
        "Nothing was scored. Fix the labels, or rebuild the index with rfc-ingest.",
    ]


def test_main_without_an_index_names_rfc_ingest(tmp_path, capsys):
    golden = _write(tmp_path, GOLDEN)
    assert _run(str(tmp_path / "empty"), golden) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        f"Index not found: {str(tmp_path / 'empty' / paths.INDEX_FILE)!r}. Run rfc-ingest to build it."
    ]


def test_main_reports_a_bad_golden_set_in_one_line(data_dir, tmp_path, capsys):
    golden = _write(tmp_path, _with(_head("lookup")))
    assert _run(data_dir, golden) == 1
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1
    assert "'kind' must be one of" in err


def test_main_reads_the_data_directory_from_the_environment(data_dir, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(paths.DATA_DIR_ENV, data_dir)
    assert main(["--golden", _write(tmp_path, GOLDEN)]) == 0
    assert f"from {os.path.join(data_dir, paths.INDEX_FILE)} " in capsys.readouterr().out


def test_v_shows_each_questions_top_results(data_dir, tmp_path, capsys, keyword_ranking):
    assert _run(data_dir, _write(tmp_path, GOLDEN), "-v") == 0
    err = capsys.readouterr().err.splitlines()
    assert "INFO rfc_qa.score_retrieval: resumption: How is a session resumption done?" in err
    assert "INFO rfc_qa.score_retrieval:   1. RFC 8446 section 2.2: Resumption" in err


def test_without_v_nothing_is_logged(data_dir, tmp_path, capsys):
    assert _run(data_dir, _write(tmp_path, GOLDEN)) == 0
    assert capsys.readouterr().err == ""


def test_a_path_in_the_repository_is_recorded_relative_to_its_root():
    assert recorded_path(DEFAULT_GOLDEN) == os.path.join("eval", "golden.toml")


def test_a_relative_path_is_recorded_relative_to_the_repository(monkeypatch):
    monkeypatch.chdir(ROOT)
    assert recorded_path(os.path.join("eval", "calibration", "run.jsonl")) == os.path.join(
        "eval", "calibration", "run.jsonl"
    )


def test_a_path_in_the_home_directory_is_recorded_without_it(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    index = tmp_path / ".local" / "share" / "rfc-qa" / "index.db"
    assert recorded_path(str(index)) == os.path.join("~", ".local", "share", "rfc-qa", "index.db")


def test_a_path_elsewhere_is_recorded_whole(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert recorded_path(str(tmp_path / "data" / "index.db")) == str(tmp_path / "data" / "index.db")


# --- Stale exposure ---


def test_exposed_by_an_obsolete_rfc_in_the_first_five():
    results = [_result(9846, "2.2"), _result(9110, "1"), _result(9110, "2"), _result(5246, "7.3")]
    score = score_question(TRAP, results, obsolete={8446, 5246})
    assert (score.rank, score.trap_caught, score.exposed) == (1, False, True)


def test_not_exposed_when_the_first_obsolete_result_ranks_6():
    results = [_result(9846, "2.2"), *(_result(9110, str(n)) for n in range(4)), _result(8446, "2.2")]
    assert score_question(TRAP, results, obsolete={8446}).exposed is False


def test_exposure_is_scored_only_for_traps_and_with_the_status():
    assert score_question(_question(), [_result(8446, "2.2")], obsolete={8446}).exposed is None
    assert score_question(TRAP, [_result(8446, "2.2")]).exposed is None


def test_stale_exposure_total():
    exposed = score_question(TRAP, [_result(8446, "2.2")], obsolete={8446})
    clear = score_question(TRAP, [_result(9846, "2.2")], obsolete={8446})
    summary = summarize([exposed, exposed, *([clear] * 7)])
    assert (summary.traps_exposed, summary.traps) == (2, 9)


def test_stale_exposure_is_left_out_when_not_scored():
    assert summarize([score_question(TRAP, [_result(8446, "2.2")])]).traps_exposed is None


def test_totals_line_shows_stale_exposure_beside_the_trap_rate(data_dir, tmp_path, capsys, keyword_ranking):
    assert _run(data_dir, _write(tmp_path, GOLDEN)) == 0
    assert "stale exposure 1/1 (1.00)    trap rate 1/1 (1.00)" in capsys.readouterr().out


# --- Status-aware ranking on or off ---


def _recording_status(monkeypatch):
    seen = []
    real_retrieve = retriever.retrieve

    def recording(*args, **options):
        seen.append(options["status_aware"])
        return real_retrieve(*args, **options)

    monkeypatch.setattr(retriever, "retrieve", recording)
    return seen


def test_without_a_flag_the_default_setting_is_scored(data_dir, tmp_path, monkeypatch, capsys):
    seen = _recording_status(monkeypatch)
    assert _run(data_dir, _write(tmp_path, GOLDEN)) == 0
    assert seen == [None] * 3
    first_line = capsys.readouterr().out.splitlines()[0]
    assert f"({retriever.method_name()} retrieval, search depth 20)" in first_line


def test_status_aware_hybrid_is_named_with_its_settings(data_dir, tmp_path, monkeypatch, capsys):
    seen = _recording_status(monkeypatch)
    assert _run(data_dir, _write(tmp_path, GOLDEN), "--method", "hybrid", "--status-aware") == 0
    assert seen == [True] * 3
    settings = retriever.HYBRID_SETTINGS
    first_line = capsys.readouterr().out.splitlines()[0]
    assert (
        f"(hybrid+status retrieval, k = {settings.fusion_k:g}, w = {settings.vector_weight:g}," in first_line
    )


def test_turned_off_names_the_method_alone(data_dir, tmp_path, monkeypatch, capsys):
    seen = _recording_status(monkeypatch)
    assert _run(data_dir, _write(tmp_path, GOLDEN), "--no-status-aware") == 0
    assert seen == [False] * 3
    first_line = capsys.readouterr().out.splitlines()[0]
    assert first_line.endswith("(vector retrieval, search depth 20)")


def test_index_without_status_is_reported(data_dir, tmp_path, capsys):
    connection = sqlite3.connect(os.path.join(data_dir, paths.INDEX_FILE))
    connection.execute("DROP TABLE obsolete_rfcs")
    connection.commit()
    connection.close()
    assert _run(data_dir, _write(tmp_path, GOLDEN)) == 1
    assert "Run rfc-ingest again" in capsys.readouterr().err
