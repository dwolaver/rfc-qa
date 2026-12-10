import hashlib
import os
import textwrap

import pytest

from rfc_qa import paths
from rfc_qa.chunk import Chunk
from rfc_qa.retrieval.keyword_index import SearchResult
from scripts import compare_chunk_sizes
from scripts.candidate_test import CURRENT, INFORMATION, TESTED, Passed, Ranking, sign_test_p
from scripts.compare_chunk_sizes import (
    SIZES,
    Index,
    Scored,
    choose,
    distinct_sections,
    main,
)
from scripts.score_retrieval import Label, Question, Score, summarize
from tests.conftest import build_vector_index

LONG_TEXT = "The Content-Length header gives the body size in octets. " * 3
CHUNKS = [
    Chunk(
        "rfc9110-s15.5.5-p0", 9110, "HTTP Semantics", "http", "15.5.5", "404 Not Found", "No representation."
    ),
    Chunk("rfc9110-s8.6-p0", 9110, "HTTP Semantics", "http", "8.6", "Content-Length", LONG_TEXT),
    Chunk("rfc8446-s2.2-p0", 8446, "TLS 1.3", "tls", "2.2", "Resumption", "Session tickets resume sessions."),
    Chunk(
        "rfc9846-s2.2-p0", 9846, "TLS 1.3", "tls", "2.2", "Pre-Shared Key", "A ticket can resume a session."
    ),
]
# The same sections, with the long one in two chunks, as a smaller size would cut it.
HALF = len(LONG_TEXT) // 2
SMALL_CHUNKS = [
    CHUNKS[0],
    Chunk("rfc9110-s8.6-p0", 9110, "HTTP Semantics", "http", "8.6", "Content-Length", LONG_TEXT[:HALF]),
    Chunk("rfc9110-s8.6-p1", 9110, "HTTP Semantics", "http", "8.6", "Content-Length", LONG_TEXT[HALF:]),
    *CHUNKS[2:],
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
question = "How many octets is the body size?"
expected = [{ rfc = 9110, section = "8.6", quote = "body size in octets" }]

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
def golden(tmp_path):
    path = tmp_path / "golden.toml"
    path.write_text(textwrap.dedent(GOLDEN))
    return str(path)


@pytest.fixture
def build(tmp_path):
    """Build an index for a chunk size in its own data directory, and return the directory."""

    def make(chars, chunks=None, name=None, **metadata):
        directory = tmp_path / (name or f"size-{chars}")
        directory.mkdir()
        build_vector_index(
            chunks or (SMALL_CHUNKS if chars < 1760 else CHUNKS),
            directory / paths.INDEX_FILE,
            {"max_chunk_chars": chars, **metadata},
            obsolete={8446: [9846]},
        )
        return str(directory)

    return make


def _run(golden, *dirs):
    return main([*dirs, "--golden", golden])


def test_the_roles_are_fixed_before_the_run():
    assert [(size.chars, size.role) for size in SIZES] == [
        (1760, CURRENT),
        (880, TESTED),
        (2640, TESTED),
        (1320, INFORMATION),
        (2200, INFORMATION),
    ]


def test_five_indexes_from_the_scenario(build, golden, capsys):
    dirs = [build(chars) for chars in (880, 1320, 1760, 2200, 2640)]
    before = [_sha256(os.path.join(d, paths.INDEX_FILE)) for d in dirs]
    assert _run(golden, *dirs) == 0
    out = capsys.readouterr().out
    totals = next(block for block in out.split("\n\n") if block.startswith("size")).splitlines()
    assert totals[0].startswith("size")
    assert "sections in first 5" in totals[0]
    assert [line.split()[0] + " " + line.split()[1] for line in totals[1:]] == [
        "1,760 chars",
        "880 chars",
        "2,640 chars",
        "1,320 chars",
        "2,200 chars",
    ]
    assert "1,760 chars  current" in out
    assert "880 chars    tested" in out
    assert "1,320 chars  information" in out
    assert [_sha256(os.path.join(d, paths.INDEX_FILE)) for d in dirs] == before


def test_header_from_the_scenario(build, golden, capsys):
    current, smaller = build(1760), build(880)
    _run(golden, current, smaller)
    out = capsys.readouterr().out
    assert out.startswith("Chunk-size comparison on 3 questions (vector+status retrieval")
    assert "status-aware ranking on" in out
    assert "Embedding model nomic-embed-text, digest" in out
    sha = _sha256(golden)
    assert f"SHA-256 {sha}" in out
    assert f"  1,760 chars: current; 4 chunks; {current}" in out
    assert f"  880 chars: tested; 5 chunks; {smaller}" in out


def test_the_index_paths_name_no_home_directory(build, golden, capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    _run(golden, build(1760), build(880))
    out = capsys.readouterr().out
    assert str(tmp_path) not in out
    assert "~/size-1760" in out


def test_different_embedding_model_from_the_scenario(build, golden, capsys):
    current = build(1760)
    other = build(880, embedding_model_name="embeddinggemma")
    assert _run(golden, current, other) == 1
    err = capsys.readouterr().err
    assert "embedding_model_name" in err
    assert "size-880" in err
    assert "Compare indexes that differ only in chunk size." in err


def test_same_settings_from_the_scenario(build, golden):
    assert _run(golden, build(1760), build(880), build(2640)) == 0


def test_different_rfcs_are_refused(build, golden, capsys):
    current = build(1760)
    other = build(2640, chunks=[*CHUNKS[2:], Chunk("rfc793-s1-p0", 793, "TCP", "tcp", "1", "Intro", "x")])
    assert _run(golden, current, other) == 1
    assert "hold different RFCs" in capsys.readouterr().err


def test_size_not_in_the_table_from_the_scenario(build, golden, capsys):
    assert _run(golden, build(1760), build(1000)) == 0
    out = capsys.readouterr().out
    assert "  1,000 chars: information;" in out
    assert "For information, not tested:" in out
    assert "1. " not in out.split("== Against")[1]


def test_no_current_size_from_the_scenario(build, golden, capsys):
    assert _run(golden, build(880), build(2640)) == 1
    err = capsys.readouterr().err
    assert "The current size's index, 1,760 chars, is missing." in err


def test_two_indexes_of_one_size_from_the_scenario(build, golden, capsys):
    first, second = build(1760), build(1760, name="again")
    assert _run(golden, first, second) == 1
    err = capsys.readouterr().err
    assert "both record 1,760 chars" in err
    assert "size-1760" in err
    assert "again" in err


def test_first_tested_size_not_run_from_the_scenario(build, golden, capsys):
    assert _run(golden, build(1760), build(2640)) == 0
    out = capsys.readouterr().out
    assert "No tested size was run." in out
    assert "(an earlier tested size wasn't run)" in out
    assert out.rstrip().endswith("Outcome: nothing was tested, so 1,760 chars stays.")


def test_ollama_not_running_from_the_scenario(build, golden, capsys, fake_ollama):
    dirs = [build(1760), build(880)]
    fake_ollama.reachable = False
    assert _run(golden, *dirs) == 1
    err = capsys.readouterr().err
    assert "Can't reach Ollama at" in err
    assert "Nothing was scored." in err


# --- The test, with rankings made to order ---


def _scores(found, count):
    return [
        Score(Question(f"q{i}", "direct", "?", (Label(1, "1", "q"),), ()), 1 if i in found else None)
        for i in range(count)
    ]


def _scored(chars, found, count=10):
    scores = _scores(found, count)
    index = Index(f"/data/{chars}", chars, 10, {}, frozenset(), {})
    return Scored(index, Ranking(index.name, scores, summarize(scores)), 5.0)


def test_first_tested_size_fails_from_the_scenario():
    current = _scored(1760, {0, 1, 2})
    smaller = _scored(880, {0, 3, 4, 5, 6, 7})  # gains 5 (q3 to q7), loses 2 (q1, q2)
    larger = _scored(2640, set(range(10)))
    report = compare_chunk_sizes.format_test([current, smaller, larger])
    assert f"{sign_test_p(5, 2):.3f}" == "0.227"
    assert "1. 880 chars: gained 5 (q3, q4, q5, q6, q7); lost 2 (q1, q2); n = 7, p = 0.2266: fails" in report
    assert "2. 2,640 chars: gained 7" in report
    assert "not tested, the sequence stopped (for information)" in report
    assert report.endswith("Outcome: no tested size passes, so 1,760 chars stays.")


def test_information_size_from_the_scenario():
    current = _scored(1760, {0, 10}, count=11)
    middle = _scored(1320, set(range(10)), count=11)  # gains 9 (q1 to q9), loses 1 (q10)
    report = compare_chunk_sizes.format_test([current, middle])
    assert "For information, not tested:" in report
    assert "1,320 chars: gained 9" in report
    assert "lost 1 (q10)" in report
    assert "passes" not in report
    assert "fails" not in report


def _passed(chars, hits5, review=False):
    scores = _scores(set(range(hits5)), 80)
    return Passed(f"{chars:,} chars", Ranking(f"{chars:,} chars", scores, summarize(scores)), review)


def test_both_pass_from_the_scenario():
    outcome = choose([_passed(880, 64), _passed(2640, 66)])
    assert outcome.startswith("Outcome: 880 chars, 2,640 chars pass. 2,640 chars has the higher hit@5")
    assert "the chunk size becomes 2,640 chars" in outcome


def test_both_pass_with_equal_hit5_from_the_scenario():
    outcome = choose([_passed(880, 65), _passed(2640, 65)])
    assert "880 chars has equal hit@5 and comes first in the table" in outcome
    assert "the chunk size becomes 880 chars" in outcome


def test_one_passes():
    assert choose([_passed(2640, 66, review=True)]) == (
        "Outcome: 2,640 chars passes, review needed, so the chunk size becomes 2,640 chars."
    )


def test_pass_with_a_lower_mrr_from_the_scenario():
    """880 finds six more questions in the first 5, but every one at rank 5, so its MRR is lower."""
    current_scores = _scores({0, 1}, 8)
    smaller_scores = [Score(score.question, 5) for score in current_scores]
    current = Scored(
        _scored(1760, set()).index, Ranking("1,760 chars", current_scores, summarize(current_scores)), 5.0
    )
    smaller = Scored(
        _scored(880, set()).index, Ranking("880 chars", smaller_scores, summarize(smaller_scores)), 5.0
    )
    report = compare_chunk_sizes.format_test([current, smaller])
    assert "1. 880 chars: gained 6 (q2, q3, q4, q5, q6, q7); lost 0" in report
    assert ": passes, review needed: MRR 0.20 against 0.25" in report
    assert report.endswith("Outcome: 880 chars passes, review needed, so the chunk size becomes 880 chars.")


def test_distinct_sections_from_the_scenario():
    """Three chunks of one section and two of another count 2."""
    one = [SearchResult(Chunk(f"rfc1-s1-p{i}", 1, "t", "tcp", "1", "s", "x"), 1.0) for i in range(3)]
    other = [SearchResult(Chunk(f"rfc1-s2-p{i}", 1, "t", "tcp", "2", "s", "x"), 1.0) for i in range(2)]
    assert distinct_sections(one + other) == 2
    assert (
        distinct_sections(one + other + [SearchResult(Chunk("rfc2-s1-p0", 2, "t", "tcp", "1", "s", "x"), 1)])
        == 2
    )


def _sha256(path):
    with open(path, "rb") as file:
        return hashlib.sha256(file.read()).hexdigest()
