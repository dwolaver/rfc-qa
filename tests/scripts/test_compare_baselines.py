import hashlib
import json
import subprocess
from types import SimpleNamespace

import pytest

from scripts import compare_baselines
from scripts.compare_baselines import (
    BaselineError,
    Ratio,
    Run,
    common_part,
    golden_of,
    main,
    median,
    read_retrieval,
)
from scripts.score_retrieval import ROOT, load_golden_set

QUESTIONS = {
    "a-direct": """
[[question]]
id = "a-direct"
kind = "direct"
question = "What does 404 mean?"
expected = [{ rfc = 9110, section = "15.5.5", quote = "q" }]
key_facts = [
  { fact = "Nothing found", rfc = 9110, section = "15.5.5", quote = "q" },
  { fact = "May be temporary", rfc = 9110, section = "15.5.5", quote = "q" },
]
""",
    "b-trap": """
[[question]]
id = "b-trap"
kind = "stale-trap"
question = "How is a session resumed?"
expected = [{ rfc = 9846, section = "2.2", quote = "q" }]
obsolete = [{ rfc = 8446, section = "2.2", replaced_by = 9846 }]
key_facts = [{ fact = "A ticket resumes it", rfc = 9846, section = "2.2", quote = "q" }]
""",
    "c-changed": """
[[question]]
id = "c-changed"
kind = "direct"
question = "{wording}"
expected = [{{ rfc = 9110, section = "11.4", quote = "q" }}]
key_facts = [{{ fact = "C fact", rfc = 9110, section = "11.4", quote = "q" }}]
""",
    "d-facts": """
[[question]]
id = "d-facts"
kind = "direct"
question = "What does 429 mean?"
expected = [{{ rfc = 6585, section = "4", quote = "q" }}]
key_facts = [
  {{ fact = "D one", rfc = 6585, section = "4", quote = "q" }},
  {{ fact = "{second}", rfc = 6585, section = "4", quote = "q" }},
]
""",
    "e-ooc": """
[[question]]
id = "e-ooc"
kind = "out-of-corpus"
question = "How does QUIC multiplex streams?"
""",
}


def _golden(wording, second):
    return (
        QUESTIONS["a-direct"]
        + QUESTIONS["b-trap"]
        + QUESTIONS["c-changed"].format(wording=wording)
        + QUESTIONS["d-facts"].format(second=second)
        + QUESTIONS["e-ooc"]
    )


PREVIOUS_GOLDEN = _golden("Old wording?", "D two")
CURRENT_GOLDEN = _golden("New wording?", "D two revised")

RANKS = {"a-direct": 1, "b-trap": 3, "c-changed": 2, "d-facts": None, "e-ooc": None}
KINDS = {
    "a-direct": "direct",
    "b-trap": "stale-trap",
    "c-changed": "direct",
    "d-facts": "direct",
    "e-ooc": "out-of-corpus",
}
FACTS = {
    "a-direct": ["Nothing found", "May be temporary"],
    "b-trap": ["A ticket resumes it"],
    "c-changed": ["C fact"],
    "d-facts": ["D one", "D two revised"],
}
S, M, C = "stated", "missing", "contradicted"
# Each current run's verdicts, fact by fact in FACTS order.
CURRENT_VERDICTS = [
    {"a-direct": [S, S], "b-trap": [S], "c-changed": [S], "d-facts": [S, S]},
    {"a-direct": [S, M], "b-trap": [S], "c-changed": [M], "d-facts": [S, M]},
    {"a-direct": [S, C], "b-trap": [C], "c-changed": [S], "d-facts": [M, M]},
]
PREVIOUS_GRADES = {"a-direct": [S, M], "b-trap": [C], "c-changed": [S], "d-facts": [S, S]}


def _git(repository, *args):
    command = [
        "git",
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "-c",
        "commit.gpgsign=false",
        *args,
    ]
    return subprocess.run(command, cwd=repository, check=True, capture_output=True, text=True).stdout.strip()


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _retrieval_text(rows):
    lines = [
        "Retrieval scores for 4 questions, from ~/index.db (vector+status retrieval, search depth 20)",
        "",
        "id         kind              rank  trap  exposed",
    ]
    for question_id, (rank, trap, exposed) in rows.items():
        lines.append(
            f"{question_id:<9}  {KINDS[question_id]:<16}  {rank if rank else '-':>4}  {trap:<4}  {exposed}"
        )
    return "\n".join([*lines, "", "hit@1  1/4 (0.25)", "", "Skipped 1 out-of-corpus questions.", ""])


def _run(path, commit, ranks=RANKS):
    header = {
        "type": "run",
        "started_at": path.name,
        "model": "claude-haiku-5-5",
        "model_digest": None,
        "answer_provider": "anthropic",
        "answer_model_version": "claude-haiku-5-5",
        "commit": commit,
        "working_tree_changed": False,
        "golden": "eval/golden.toml",
    }
    lines = [header]
    for question_id, kind in KINDS.items():
        outcome = "abstained" if kind == "out-of-corpus" else "correct"
        timings = {"prompt_tokens": 1000, "answer_tokens": 100}
        lines.append(
            {
                "type": "question",
                "id": question_id,
                "kind": kind,
                "retrieval_rank": ranks[question_id],
                "response": {"timings": timings},
                "outcome": outcome,
                "cause": None,
                "stale_citation": False,
            }
        )
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return path


def _judged(path, run_path, verdicts, golden_sha256):
    header = {
        "type": "judged",
        "run": f"~/elsewhere/{run_path.name}",
        "run_sha256": _sha256(run_path),
        "judge_provider": "mistral",
        "judge_model": "mistral-large-4-0",
        "judge_model_version": "mistral-large-4-0",
        "commit": "abc1234def",
        "working_tree_changed": False,
        "golden_sha256": golden_sha256,
    }
    lines = [header]
    for question_id, facts in FACTS.items():
        lines.append(
            {
                "type": "question",
                "id": question_id,
                "facts": [
                    {
                        "fact": fact,
                        "verdict": verdict,
                        "reason": "R.",
                        "input_tokens": 500,
                        "output_tokens": 20,
                    }
                    for fact, verdict in zip(facts, verdicts[question_id], strict=True)
                ],
            }
        )
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return path


def _sheet(path, run_path, grades, judged=None):
    lines = [f'run = "{run_path.name}"', f'run_sha256 = "{_sha256(run_path)}"']
    if judged is not None:
        lines += [f'contradicted_in = "{judged}"', f'judged_sha256 = "{_sha256(judged)}"']
    for question_id, fact, verdict in grades:
        lines += ["", "[[grade]]", f'id = "{question_id}"', "fact = 1", 'question = "?"', 'answer = "A."']
        lines += [f'key_fact = "{fact}"', f'verdict = "{verdict}"']
    path.write_text("\n".join(lines) + "\n")
    return path


@pytest.fixture
def baselines(tmp_path, monkeypatch):
    """Two golden sets committed in a repository, three judged runs on the later one, and a hand-graded run
    on the earlier one."""
    repository = tmp_path / "repository"
    (repository / "eval").mkdir(parents=True)
    _git(repository, "init", "-q")
    golden = repository / "eval" / "golden.toml"
    golden.write_text(PREVIOUS_GOLDEN)
    _git(repository, "add", ".")
    _git(repository, "commit", "-q", "-m", "previous")
    previous_commit = _git(repository, "rev-parse", "HEAD")
    golden.write_text(CURRENT_GOLDEN)
    _git(repository, "commit", "-q", "-am", "current")
    current_commit = _git(repository, "rev-parse", "HEAD")
    golden_sha256 = _sha256(golden)
    monkeypatch.setattr(compare_baselines, "REPOSITORY", str(repository))

    current = tmp_path / "v0.5.0"
    current.mkdir()
    runs = [_run(current / f"run-{n}.jsonl", current_commit) for n in (1, 2, 3)]
    judged = [
        _judged(current / f"run-{n}.judged.jsonl", run, verdicts, golden_sha256)
        for n, (run, verdicts) in enumerate(zip(runs, CURRENT_VERDICTS, strict=True), start=1)
    ]
    retrieval = current / "retrieval.txt"
    retrieval.write_text(
        _retrieval_text(
            {
                "a-direct": (1, "-", "-"),
                "b-trap": (3, "no", "yes"),
                "c-changed": (2, "-", "-"),
                "d-facts": (None, "-", "-"),
            }
        )
    )
    hand_check = _sheet(
        current / "run-3.contradicted.grades.toml",
        runs[2],
        [("a-direct", "May be temporary", M), ("b-trap", "A ticket resumes it", C)],
        judged[2],
    )

    previous = tmp_path / "v0.4.0"
    previous.mkdir()
    previous_run = _run(previous / "previous.jsonl", previous_commit)
    old_facts = {**FACTS, "d-facts": ["D one", "D two"]}
    grades = [
        (question_id, fact, verdict)
        for question_id, facts in old_facts.items()
        for fact, verdict in zip(facts, PREVIOUS_GRADES[question_id], strict=True)
    ]
    previous_grades = _sheet(previous / "previous.grades.toml", previous_run, grades)
    previous_retrieval = previous / "retrieval.txt"
    previous_retrieval.write_text(
        _retrieval_text(
            {
                "a-direct": (1, "-", "-"),
                "b-trap": (3, "yes", "no"),
                "c-changed": (2, "-", "-"),
                "d-facts": (None, "-", "-"),
            }
        )
    )

    def run_main(*extra, hand_checks=(hand_check,), judged_files=None):
        args = [str(path) for path in (judged_files or judged)]
        args += ["--retrieval", str(retrieval)]
        for sheet in hand_checks:
            args += ["--hand-check", str(sheet)]
        args += ["--previous-grades", str(previous_grades), "--previous-retrieval", str(previous_retrieval)]
        return main([*args, *extra])

    return SimpleNamespace(
        repository=repository,
        runs=runs,
        judged=judged,
        hand_check=hand_check,
        retrieval=retrieval,
        golden_sha256=golden_sha256,
        main=run_main,
    )


def _row(out, measure, section):
    """The cells of a measure's row in a section of the output, the first one after the section's heading."""
    lines = out.splitlines()
    start = next(n for n, line in enumerate(lines) if line.startswith(section))
    row = next(line for line in lines[start:] if line.split("  ")[0].strip() == measure)
    return [cell.strip() for cell in row.split("  ") if cell.strip()][1:]


def test_the_figures_of_three_runs_and_their_medians(baselines, capsys):
    assert baselines.main() == 0
    out = capsys.readouterr().out
    assert _row(out, "facts stated", "From the judge") == [
        "6/6 (1.00)",
        "3/6 (0.50)",
        "2/6 (0.33)",
        "3/6 (0.50)",
    ]
    assert _row(out, "correct", "From the judge") == ["4/4 (1.00)", "1/4 (0.25)", "1/4 (0.25)", "1/4 (0.25)"]
    assert _row(out, "hit@1", "From the judge") == ["1/4 (0.25)"] * 4
    assert _row(out, "hit@5", "From the judge") == ["3/4 (0.75)"] * 4
    assert _row(out, "trap rate", "From the judge") == ["0/1 (0.00)"] * 4
    assert _row(out, "stale exposure", "From the judge") == ["1/1 (1.00)"] * 4
    assert _row(out, "out-of-corpus declined", "From the judge") == ["1/1 (1.00)"] * 4


def test_a_verdict_the_owner_changed(baselines, capsys):
    assert baselines.main() == 0
    out = capsys.readouterr().out
    assert _row(out, "facts contradicted", "From the judge") == [
        "0/6 (0.00)",
        "0/6 (0.00)",
        "2/6 (0.33)",
        "0/6 (0.00)",
    ]
    assert _row(out, "facts contradicted", "With the hand check") == [
        "0/6 (0.00)",
        "0/6 (0.00)",
        "1/6 (0.17)",
        "0/6 (0.00)",
    ]
    assert "run 3  1 of 2 contradicted verdicts" in out
    assert "a-direct: 'May be temporary': contradicted -> missing" in out
    assert "run 1  0 of 0 contradicted verdicts" in out


def test_a_contradicted_verdict_without_a_hand_grade_stops_the_hand_checked_figures(baselines, capsys):
    assert baselines.main(hand_checks=()) == 1
    out, err = capsys.readouterr()
    assert "From the judge" in out
    assert "With the hand check" not in out
    assert "median, hand-checked" not in out
    assert "Not graded by hand: " in err
    assert err.endswith(
        "2 contradicted verdicts have no hand grade, so no hand-checked figures were reported.\n"
    )


def test_the_common_part_leaves_out_a_changed_question_and_changed_facts(baselines, capsys):
    assert baselines.main() == 0
    out = capsys.readouterr().out
    assert "left out question c-changed: its wording, kind or labels changed" in out
    assert "left out fact of d-facts, only in the previous set: 'D two'" in out
    assert "left out fact of d-facts, only in the current set: 'D two revised'" in out
    section = "measure                        previous"
    assert _row(out, "facts stated", section) == ["2/4 (0.50)", "3/4 (0.75)", "3/4 (0.75)"]
    # Without its changed fact, d-facts is correct in run 2, so its outcome is worked out again.
    assert _row(out, "correct", section) == ["1/3 (0.33)", "2/3 (0.67)", "2/3 (0.67)"]
    assert _row(out, "trap rate", section) == ["1/1 (1.00)", "0/1 (0.00)", "0/1 (0.00)"]
    assert _row(out, "hit@5", section) == ["2/3 (0.67)", "2/3 (0.67)", "2/3 (0.67)"]


def test_common_part_of_unchanged_golden_sets_leaves_nothing_out(tmp_path):
    path = tmp_path / "golden.toml"
    path.write_text(CURRENT_GOLDEN)
    questions = load_golden_set(str(path))
    previous, current = common_part(questions, questions)
    assert current.left_out == ()
    assert [q.id for q in current.questions] == [q.id for q in questions]
    assert current.facts["d-facts"] == ("D one", "D two revised")
    assert previous.questions == current.questions


def test_a_rank_that_differs_between_runs_stops_the_figures(baselines, capsys):
    commit = json.loads(baselines.runs[1].read_text().splitlines()[0])["commit"]
    _run(baselines.runs[1], commit, {**RANKS, "b-trap": 4})
    _judged(baselines.judged[1], baselines.runs[1], CURRENT_VERDICTS[1], baselines.golden_sha256)
    assert baselines.main() == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "rank these questions differently: b-trap (run 4, retrieval output 3)" in err
    assert err.endswith("No figures were reported.\n")


def test_a_golden_set_whose_hash_differs_stops_the_figures(baselines, capsys):
    _judged(baselines.judged[0], baselines.runs[0], CURRENT_VERDICTS[0], "0" * 64)
    assert baselines.main() == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "its golden SHA-256 differs" in err


def test_a_hand_check_of_no_judged_file_is_refused(baselines, tmp_path, capsys):
    other = _sheet(
        tmp_path / "other.toml",
        baselines.runs[0],
        [("b-trap", "A ticket resumes it", M)],
        baselines.retrieval,
    )
    assert baselines.main(hand_checks=(baselines.hand_check, other)) == 1
    assert "doesn't check any of the judged files" in capsys.readouterr().err


def test_the_tokens_of_each_run(baselines, capsys):
    assert baselines.main() == 0
    out = capsys.readouterr().out
    assert "run 1  5,000         500            0                3,000        120           0" in out


def test_a_golden_set_with_a_fact_listed_twice_is_refused(baselines):
    golden = baselines.repository / "eval" / "golden.toml"
    golden.write_text(CURRENT_GOLDEN.replace('fact = "May be temporary"', 'fact = "Nothing found"'))
    _git(baselines.repository, "commit", "-q", "-am", "repeated")
    commit = _git(baselines.repository, "rev-parse", "HEAD")
    run = Run("run.jsonl", "0" * 64, {"commit": commit, "golden": "eval/golden.toml"}, {})
    with pytest.raises(
        BaselineError, match="question 'a-direct' lists the fact 'Nothing found' more than once"
    ):
        golden_of(run)


@pytest.mark.parametrize("rank", ["0", "-2", "1.5"])
def test_a_rank_that_isnt_from_1_is_refused(baselines, rank):
    text = baselines.retrieval.read_text()
    baselines.retrieval.write_text(
        text.replace("a-direct   direct               1", f"a-direct   direct     {rank:>10}")
    )
    with pytest.raises(BaselineError, match="a rank is a whole number from 1, or -"):
        read_retrieval(str(baselines.retrieval))


@pytest.mark.parametrize(
    ("values", "shown"),
    [
        ([Ratio(150, 272), Ratio(156, 272), Ratio(147, 272)], "150/272 (0.55)"),
        ([Ratio(150, 270), Ratio(156, 272), Ratio(147, 268)], "150 (0.56)"),
        ([0.5, 0.6, 0.4], "0.50"),
    ],
)
def test_median(values, shown):
    assert median(values) == shown


# --- The rescore's retrieval output (record-baseline-v0-5-0 task 3.1) ---


def _rescore_block():
    """The "Retrieval scores" block of the v0.4.0 rescore section's full output in docs/baselines.md."""
    with open(f"{ROOT}/docs/baselines.md", encoding="utf-8") as file:
        text = file.read()
    start = text.index("## v0.4.0, rescored on 100 questions")
    section = text[start : text.index("\n## ", start + 1)]
    summary = section.index("<summary>Retrieval scores</summary>")
    begin = section.index("```\n", summary) + 4
    return section[begin : section.index("```", begin)]


def test_the_rescore_retrieval_file_is_the_docs_block():
    with open(
        f"{ROOT}/eval/baselines/v0.4.0/answers-20261209T013830Z.retrieval.txt", encoding="utf-8"
    ) as file:
        assert file.read() == _rescore_block()


def test_the_rescore_retrieval_file_reads_as_its_figures():
    rows = read_retrieval(f"{ROOT}/eval/baselines/v0.4.0/answers-20261209T013830Z.retrieval.txt")
    assert len(rows) == 80
    assert [question_id for question_id, row in rows.items() if row.trap] == [
        "rfc6298-retransmission-timeout"
    ]
    assert [question_id for question_id, row in rows.items() if row.exposed] == ["tls-certificate-formats"]
