"""The test of candidates against the current choice, shared by the retrieval comparisons.

scripts/compare_embeddings.py tests embedding models and scripts/compare_chunk_sizes.py tests chunk
sizes, each against its current choice, with the same rule: a one-sided exact sign test on the
questions one finds in the first :data:`NEAR_TOP` and the other doesn't, run on the tested candidates
in a fixed order at :data:`ALPHA` each, stopping at the first failure. A passing candidate that lowers
the mean reciprocal rank or raises the trap rate is marked review needed. docs/evaluation.md describes
the rule and why it was chosen.
"""

import math
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Protocol

from scripts.score_retrieval import Score, Summary

# The rank within which a question counts as found.
NEAR_TOP = 5
# The significance level of each test in the fixed sequence.
ALPHA = 0.05

# A candidate's role: the current choice, a candidate tested against it in table order, or one reported
# for information only.
CURRENT = "current"
TESTED = "tested"
INFORMATION = "information"

PASS = "passes"
FAIL = "fails"
NOT_TESTED = "not tested"


class Declared(Protocol):
    """An entry in a comparison's table: its name and its role."""

    @property
    def name(self) -> str: ...

    @property
    def role(self) -> str: ...


@dataclass(frozen=True)
class Ranking:
    """One ranking's scores, under the name the report gives it.

    ``ms_per_question`` is the mean time per question of what the comparison times, such as embedding a
    question or retrieving its passages; ``None`` when it times nothing.
    """

    name: str
    scores: list[Score]
    summary: Summary
    ms_per_question: float | None = None


def sign_test_p(gained: int, lost: int) -> float:
    """The one-sided exact sign test: the chance of at least ``gained`` heads in gained + lost tosses of
    a fair coin. With no disagreements it is 1."""
    n = gained + lost
    return sum(math.comb(n, k) for k in range(gained, n + 1)) / (1 << n)


def two_sided_sign_test_p(more: int, fewer: int) -> float:
    """The two-sided exact sign test: twice the chance of the larger count or more in more + fewer
    tosses of a fair coin, at most 1. With no disagreements it is 1."""
    return min(1.0, 2 * sign_test_p(max(more, fewer), min(more, fewer)))


@dataclass(frozen=True)
class GainsAndLosses:
    """The questions a candidate finds in the first :data:`NEAR_TOP` and the current choice doesn't
    (gained), and the reverse (lost), in golden-set order."""

    gained: list[str]
    lost: list[str]

    @property
    def p_value(self) -> float:
        return sign_test_p(len(self.gained), len(self.lost))


def gains_and_losses(current: Sequence[Score], candidate: Sequence[Score]) -> GainsAndLosses:
    """Compare two rankings' scores on the same questions, in the first :data:`NEAR_TOP`."""
    if [s.question.id for s in current] != [s.question.id for s in candidate]:
        raise ValueError("the two rankings weren't scored on the same questions")
    gained, lost = [], []
    for ours, theirs in zip(current, candidate, strict=True):
        if theirs.hit(NEAR_TOP) and not ours.hit(NEAR_TOP):
            gained.append(ours.question.id)
        elif ours.hit(NEAR_TOP) and not theirs.hit(NEAR_TOP):
            lost.append(ours.question.id)
    return GainsAndLosses(gained, lost)


def in_sequence(declared: Sequence[Declared], selected: Collection[str]) -> list[str]:
    """The names of the ``selected`` entries that enter the sequence: the tested candidates in the
    ``declared`` order, up to the first one that wasn't selected. A tested candidate after a gap is for
    information only, so a run of some entries can't start the sequence over at a later candidate."""
    names: list[str] = []
    for entry in declared:
        if entry.role != TESTED:
            continue
        if entry.name not in selected:
            break
        names.append(entry.name)
    return names


def out_of_sequence_note(noun: str) -> str:
    """Why a tested ``noun`` after a gap in the sequence is reported for information."""
    return f"an earlier tested {noun} wasn't run"


def fixed_sequence(p_values: Sequence[float], alpha: float = ALPHA) -> list[str]:
    """Test each p-value in order at ``alpha``, stopping at the first failure.

    Each is :data:`PASS` or :data:`FAIL` until the first failure, and :data:`NOT_TESTED` after it. A
    test spends the full ``alpha`` only because every test before it passed, so the chance that any
    passes by luck is at most ``alpha``.
    """
    outcomes: list[str] = []
    for p_value in p_values:
        if outcomes and outcomes[-1] != PASS:
            outcomes.append(NOT_TESTED)
        else:
            outcomes.append(PASS if p_value <= alpha else FAIL)
    return outcomes


def guardrails(current: Summary, candidate: Summary) -> list[str]:
    """The measures on which a passing candidate is worse than the current choice, with both values:
    a lower mean reciprocal rank or a higher trap rate."""
    notes = []
    if candidate.mean_reciprocal_rank < current.mean_reciprocal_rank:
        notes.append(f"MRR {candidate.mean_reciprocal_rank:.2f} against {current.mean_reciprocal_rank:.2f}")
    if candidate.traps and candidate.traps_caught * current.traps > current.traps_caught * candidate.traps:
        notes.append(
            f"trap rate {candidate.traps_caught}/{candidate.traps} against "
            f"{current.traps_caught}/{current.traps}"
        )
    return notes


def _counts(name: str, result: GainsAndLosses) -> str:
    def listed(ids: Sequence[str]) -> str:
        return f"{len(ids)} ({', '.join(ids)})" if ids else "0"

    n = len(result.gained) + len(result.lost)
    return (
        f"{name}: gained {listed(result.gained)}; lost {listed(result.lost)}; "
        f"n = {n}, p = {result.p_value:.4f}"
    )


@dataclass(frozen=True)
class Passed:
    """A tested candidate that passed: its entry's name, its ranking, and whether it needs review."""

    name: str
    ranking: Ranking
    review: bool


def format_test(
    current: tuple[str, Ranking],
    tested: Sequence[tuple[str, Ranking]],
    information: Sequence[tuple[str, Ranking]],
    out_of_sequence: Sequence[tuple[str, Ranking]],
    *,
    noun: str,
    outcome: Callable[[Sequence[Passed]], str],
) -> str:
    """The test against the current choice: each tested candidate in order, then each one for
    information, then the outcome.

    Each pair is an entry's name and its ranking. ``out_of_sequence`` holds tested candidates run
    without an earlier one in the sequence: they're reported for information first, saying why. ``noun``
    names a candidate in the report ("candidate", "size"), and ``outcome`` gives the outcome line when at
    least one candidate passes.
    """
    current_name, current_ranking = current
    lines = [
        f"== Against {current_ranking.name}, in the first {NEAR_TOP} ==",
        "",
        f"Tested in order, each with a one-sided exact sign test at p ≤ {ALPHA:g}. The first failure ends "
        "the sequence.",
        "",
    ]
    results = [gains_and_losses(current_ranking.scores, ranking.scores) for _, ranking in tested]
    outcomes = fixed_sequence([result.p_value for result in results])
    passed: list[Passed] = []
    for place, ((name, ranking), result, verdict) in enumerate(
        zip(tested, results, outcomes, strict=True), start=1
    ):
        line = f"{place}. {_counts(ranking.name, result)}: "
        if verdict == PASS:
            notes = guardrails(current_ranking.summary, ranking.summary)
            line += PASS + (f", review needed: {'; '.join(notes)}" if notes else "")
            passed.append(Passed(name, ranking, bool(notes)))
        elif verdict == FAIL:
            line += FAIL
        else:
            line += "not tested, the sequence stopped (for information)"
        lines.append(line)
    if not tested:
        lines.append(f"No tested {noun} was run.")
    if information or out_of_sequence:
        lines += ["", "For information, not tested:", ""]
        for _, ranking in out_of_sequence:
            result = gains_and_losses(current_ranking.scores, ranking.scores)
            lines.append(f"{_counts(ranking.name, result)} ({out_of_sequence_note(noun)})")
        for _, ranking in information:
            lines.append(_counts(ranking.name, gains_and_losses(current_ranking.scores, ranking.scores)))
    lines.append("")
    if not tested:
        lines.append(f"Outcome: nothing was tested, so {current_name} stays.")
    elif not passed:
        lines.append(f"Outcome: no tested {noun} passes, so {current_name} stays.")
    else:
        lines.append(outcome(passed))
    return "\n".join(lines)
