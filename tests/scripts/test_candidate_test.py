from dataclasses import dataclass

import pytest

from scripts.candidate_test import (
    CURRENT,
    INFORMATION,
    TESTED,
    Passed,
    Ranking,
    format_test,
    in_sequence,
    out_of_sequence_note,
    sign_test_p,
    two_sided_sign_test_p,
)
from scripts.score_retrieval import Label, Question, Score, summarize


@dataclass(frozen=True)
class Entry:
    name: str
    role: str


DECLARED = [
    Entry("1760", CURRENT),
    Entry("880", TESTED),
    Entry("2640", TESTED),
    Entry("1320", INFORMATION),
]


def _ranking(name, found, count=4):
    """A ranking of ``count`` questions, of which those in ``found`` are found at rank 1 and the rest not."""
    scores = [
        Score(Question(f"q{i}", "direct", "?", (Label(1, "1", "q"),), ()), 1 if i in found else None)
        for i in range(count)
    ]
    return Ranking(name, scores, summarize(scores))


def _outcome(passed):
    return "Outcome: " + ", ".join(entry.name for entry in passed)


def test_in_sequence_follows_the_declared_order():
    assert in_sequence(DECLARED, {"1760", "880", "2640", "1320"}) == ["880", "2640"]


def test_in_sequence_stops_at_the_first_tested_entry_not_selected():
    assert in_sequence(DECLARED, {"1760", "2640"}) == []
    assert in_sequence(DECLARED, {"1760", "880"}) == ["880"]


def test_in_sequence_ignores_entries_that_arent_tested():
    assert in_sequence([Entry("a", INFORMATION), Entry("b", TESTED)], {"b"}) == ["b"]


def test_format_test_names_the_noun_when_nothing_is_tested():
    current = ("1760", _ranking("1,760 chars", {0}))
    report = format_test(current, [], [], [], noun="size", outcome=_outcome)
    assert "No tested size was run." in report
    assert report.endswith("Outcome: nothing was tested, so 1760 stays.")


def test_format_test_names_the_noun_when_nothing_passes():
    current = ("1760", _ranking("1,760 chars", {0, 1}))
    tested = [("880", _ranking("880 chars", {0, 1, 2}))]
    report = format_test(current, tested, [], [], noun="size", outcome=_outcome)
    assert "1. 880 chars: gained 1 (q2); lost 0; n = 1, p = 0.5000: fails" in report
    assert report.endswith("Outcome: no tested size passes, so 1760 stays.")


def test_format_test_says_why_a_size_after_a_gap_is_for_information():
    current = ("1760", _ranking("1,760 chars", {0}))
    later = [("2640", _ranking("2,640 chars", {0, 1}))]
    report = format_test(current, [], [], later, noun="size", outcome=_outcome)
    assert f"2,640 chars: gained 1 (q1); lost 0; n = 1, p = 0.5000 ({out_of_sequence_note('size')})" in report
    assert out_of_sequence_note("size") == "an earlier tested size wasn't run"


def test_format_test_hands_the_passing_entries_to_the_outcome():
    seen = []

    def outcome(passed):
        seen.extend(passed)
        return "Outcome: chosen"

    current = ("1760", _ranking("1,760 chars", set(), count=5))
    tested = [("880", _ranking("880 chars", {0, 1, 2, 3, 4}, count=5))]
    report = format_test(current, tested, [], [], noun="size", outcome=outcome)
    assert report.endswith("Outcome: chosen")
    assert seen == [Passed("880", tested[0][1], False)]


# --- The two-sided test (compare-cloud-models task 5.1) ---


@pytest.mark.parametrize(
    ("more", "fewer", "p"),
    [(28, 8, 0.0012), (8, 28, 0.0012), (30, 7, 0.0002), (20, 14, 0.3915), (14, 20, 0.3915), (5, 5, 1.0)],
)
def test_the_two_sided_sign_test(more, fewer, p):
    assert round(two_sided_sign_test_p(more, fewer), 4) == p


def test_the_two_sided_test_with_no_disagreements_is_1():
    assert two_sided_sign_test_p(0, 0) == 1


def test_the_two_sided_test_is_twice_the_one_sided_when_below_1():
    assert two_sided_sign_test_p(28, 8) == 2 * sign_test_p(28, 8)
