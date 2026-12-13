import hashlib
import json

import pytest

from scripts.compare_answer_models import main
from scripts.score_retrieval import recorded_path

N = 40
ANSWERABLE = [f"q{number:02d}" for number in range(1, N + 1)]
OUT_OF_CORPUS = ["ooc1", "ooc2"]
FACTS = ("First fact", "Second fact")

GOLDEN = "".join(
    f"""
[[question]]
id       = "{question_id}"
kind     = "direct"
question = "Question {question_id}?"
expected = [{{ rfc = 9110, section = "15.5.5", quote = "Text." }}]
key_facts = [
    {{ fact = "{FACTS[0]}", rfc = 9110, section = "15.5.5", quote = "Text." }},
    {{ fact = "{FACTS[1]}", rfc = 9110, section = "15.5.5", quote = "Text." }},
]
"""
    for question_id in ANSWERABLE
) + "".join(
    f"""
[[question]]
id       = "{question_id}"
kind     = "out-of-corpus"
question = "Out of corpus {question_id}?"
"""
    for question_id in OUT_OF_CORPUS
)

JUDGE = {
    "judge_provider": "mistral",
    "judge_model": "mistral-large-4-0",
    "judge_model_version": "mistral-large-4-0",
}
ERROR = "error"
UNANSWERED = "unanswered"


def _sha256(path):
    with open(path, "rb") as file:
        return hashlib.sha256(file.read()).hexdigest()


class Files:
    def __init__(self, tmp_path):
        self.tmp_path = tmp_path
        self.golden = tmp_path / "golden.toml"
        self.golden.write_text(GOLDEN, encoding="utf-8")

    def run(self, name, stated, *, provider="openai", tokens=(1000, 100), ms=900, declined=1, judge=None):
        """Write a run and its judged file. ``stated`` gives each answerable question's facts stated:
        0, 1 or 2, ``ERROR`` for a judge error on its first fact, or ``UNANSWERED``."""
        assert len(stated) == N
        run_path = self.tmp_path / f"{name}.jsonl"
        header = {"type": "run", "model": name, "model_digest": None, "answer_provider": provider}
        if provider == "ollama":
            header.pop("answer_provider")
        lines = [header]
        for question_id, count in zip(ANSWERABLE, stated, strict=True):
            answered = count != UNANSWERED
            lines.append(_run_line(question_id, "direct", "correct" if answered else "abstained", tokens, ms))
        for number, question_id in enumerate(OUT_OF_CORPUS):
            lines.append(
                _run_line(
                    question_id, "out-of-corpus", "abstained" if number < declined else "answered", tokens, ms
                )
            )
        run_path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")

        judged_path = self.tmp_path / f"{name}.judged.jsonl"
        judged = [
            {
                "type": "judged",
                "run": str(run_path),
                "run_sha256": _sha256(run_path),
                "run_model": name,
                **(judge or JUDGE),
                "golden": str(self.golden),
                "golden_sha256": _sha256(self.golden),
            }
        ]
        for question_id, count in zip(ANSWERABLE, stated, strict=True):
            if count == UNANSWERED:
                facts = []
            elif count == ERROR:
                facts = [_fact(FACTS[0], "judge-error"), _fact(FACTS[1], "stated")]
            else:
                facts = [
                    _fact(fact, "stated" if position < count else "missing")
                    for position, fact in enumerate(FACTS)
                ]
            judged.append({"type": "question", "id": question_id, "kind": "direct", "facts": facts})
        judged_path.write_text("".join(json.dumps(line) + "\n" for line in judged), encoding="utf-8")
        return str(judged_path)

    def prices(self, **rates):
        """``model=(input, output)`` per million tokens."""
        path = self.tmp_path / "prices.toml"
        path.write_text(
            "".join(
                f'[models."{model.replace("_", "-")}"]\n'
                f"input_per_million = {rate[0]}\noutput_per_million = {rate[1]}\n"
                'page = "https://example.com/pricing"\ndate = "2026-12-14"\n\n'
                for model, rate in rates.items()
            ),
            encoding="utf-8",
        )
        return str(path)

    def sheet(self, name, grades):
        """A graded sheet of ``name``'s run: ``grades`` maps a question to its two verdicts."""
        run_path = self.tmp_path / f"{name}.jsonl"
        path = self.tmp_path / f"{name}.grades.toml"
        entries = [
            f'\n[[grade]]\nid = "{question_id}"\nfact = {position}\nquestion = "?"\nanswer = "An answer."\n'
            f'key_fact = "{FACTS[position - 1]}"\nverdict = "{verdict}"\n'
            for question_id, verdicts in grades.items()
            for position, verdict in enumerate(verdicts, start=1)
        ]
        path.write_text(
            f'run = "{name}.jsonl"\nrun_sha256 = "{_sha256(run_path)}"\n'
            f"questions = {json.dumps(list(grades))}\n" + "".join(entries),
            encoding="utf-8",
        )
        return str(path)

    def main(self, *candidates, prices, references=(), hand_grades=()):
        args = [arg for path in candidates for arg in ("--candidate", path)]
        args += [arg for path in references for arg in ("--reference", path)]
        args += [arg for path in hand_grades for arg in ("--hand-grades", path)]
        return main([*args, "--prices", prices, "--golden", str(self.golden)])


def _run_line(question_id, kind, outcome, tokens, ms):
    return {
        "type": "question",
        "id": question_id,
        "kind": kind,
        "question": "?",
        "response": {
            "success": True,
            "answer": "An answer."
            if outcome != "abstained"
            else "The indexed RFCs don't answer this question.",
            "timings": {"prompt_tokens": tokens[0], "answer_tokens": tokens[1], "generation_ms": ms},
        },
        "outcome": outcome,
        "cited_expected": 1 if outcome == "correct" else 0,
    }


def _fact(fact, verdict):
    return {"fact": fact, "verdict": verdict, "reason": "Because."}


def _against(more, fewer, base=1):
    """A pair of per-question counts: the first states more on ``more`` questions and fewer on
    ``fewer``, and the two state ``base`` on the rest."""
    first = [2] * more + [0] * fewer + [base] * (N - more - fewer)
    second = [1] * (more + fewer) + [base] * (N - more - fewer)
    return first, second


@pytest.fixture
def files(tmp_path):
    return Files(tmp_path)


# --- The leader and the tests ---


def test_the_leader_has_the_most_facts_stated(files, capsys):
    a = files.run("model-a", [2] * 30 + [1] * 10)
    b = files.run("model-b", [2] * 25 + [1] * 15)
    c = files.run("model-c", [1] * 40)
    prices = files.prices(model_a=(1, 4), model_b=(1, 4), model_c=(1, 4))
    assert files.main(a, b, c, prices=prices) == 0
    out = capsys.readouterr().out
    assert "Leader: openai:model-a, with 70 facts stated" in out
    assert "openai:model-a  candidate  70/80 (0.88)" in out
    assert "openai:model-c  candidate  40/80 (0.50)" in out


def test_runs_judged_by_different_judges_are_refused(files, capsys):
    a = files.run("model-a", [2] * 40)
    other = {
        "judge_provider": "mistral",
        "judge_model": "mistral-large-4-0",
        "judge_model_version": "mistral-large-4-1",
    }
    b = files.run("model-b", [1] * 40, judge=other)
    assert files.main(a, b, prices=files.prices(model_a=(1, 4), model_b=(1, 4))) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "mistral mistral-large-4-0 (mistral-large-4-0)" in err
    assert "mistral mistral-large-4-0 (mistral-large-4-1)" in err
    assert err.rstrip().endswith("Nothing was compared.")


def test_runs_judged_on_another_golden_set_are_refused(files, capsys):
    a = files.run("model-a", [2] * 40)
    b = files.run("model-b", [1] * 40)
    files.golden.write_text(GOLDEN + "\n# changed\n", encoding="utf-8")
    assert files.main(a, b, prices=files.prices(model_a=(1, 4), model_b=(1, 4))) == 1
    assert "judged on a different golden set" in capsys.readouterr().err


def test_the_leader_that_beats_both_wins_on_quality_and_asks_for_the_hand_check(files, capsys):
    leader_vs_b, b_counts = _against(28, 8)
    a = files.run("model-a", leader_vs_b)
    b = files.run("model-b", b_counts)
    # Against the leader's 2 on q01-q28, 0 on q29-q36 and 1 on q37-q40, model-c states fewer on 30
    # questions and more on 7.
    c = files.run("model-c", [1] * 28 + [1] * 7 + [0] + [0, 0, 1, 1])
    prices = files.prices(model_a=(10, 40), model_b=(1, 4), model_c=(1, 4))
    assert files.main(a, b, c, prices=prices) == 0
    out = capsys.readouterr().out
    assert "openai:model-a against openai:model-b: more facts on 28, fewer on 8, p = 0.0012, beats" in out
    assert "openai:model-a against openai:model-c: more facts on 30, fewer on 7, p = 0.0002, beats" in out
    assert "Decision: openai:model-a wins on quality: it beats every other candidate." in out
    commands = [line.strip() for line in out.splitlines() if line.strip().startswith("python -m")]
    expected = [
        ("model-a", ANSWERABLE[:38]),
        ("model-b", ANSWERABLE[:36]),
        ("model-c", ANSWERABLE[:35] + ANSWERABLE[36:38]),
    ]
    assert commands == [
        f"python -m scripts.judge_answers sheet {recorded_path(str(files.tmp_path / f'{name}.jsonl'))} "
        f"--output {recorded_path(str(files.tmp_path / f'{name}.hand-check.grades.toml'))} "
        + " ".join(f"--question {question_id}" for question_id in questions)
        for name, questions in expected
    ]
    assert "openai:model-a, 38 questions:" in out


def test_the_hand_check_leaves_out_questions_a_run_didnt_answer(files, capsys):
    # The leader declines q31-q34, where model-b states a fact; model-b declines q01-q02, and model-c
    # declines everything.
    a = files.run("model-a", [2] * 30 + [UNANSWERED] * 4 + [1] * 6)
    b = files.run("model-b", [UNANSWERED] * 2 + [1] * 38)
    c = files.run("model-c", [UNANSWERED] * 40)
    prices = files.prices(model_a=(1, 4), model_b=(1, 4), model_c=(1, 4))
    assert files.main(a, b, c, prices=prices) == 0
    out = capsys.readouterr().out
    assert "openai:model-a against openai:model-b: more facts on 30, fewer on 4" in out
    assert "Decision: openai:model-a wins on quality: it beats every other candidate." in out
    commands = [line.strip() for line in out.splitlines() if line.strip().startswith("python -m")]
    # The test against model-c adds q35-q40 to the leader's deciding questions.
    expected = [("model-a", ANSWERABLE[:30] + ANSWERABLE[34:]), ("model-b", ANSWERABLE[2:34])]
    assert commands == [
        f"python -m scripts.judge_answers sheet {recorded_path(str(files.tmp_path / f'{name}.jsonl'))} "
        f"--output {recorded_path(str(files.tmp_path / f'{name}.hand-check.grades.toml'))} "
        + " ".join(f"--question {question_id}" for question_id in questions)
        for name, questions in expected
    ]
    assert "openai:model-c," not in out


def test_the_leader_that_doesnt_beat_one_doesnt_win_on_quality(files, capsys):
    a_counts, b_counts = _against(20, 14)
    a = files.run("model-a", a_counts)
    b = files.run("model-b", b_counts)
    assert files.main(a, b, prices=files.prices(model_a=(1, 4), model_b=(1, 4))) == 0
    out = capsys.readouterr().out
    assert "more facts on 20, fewer on 14, p = 0.3915, doesn't beat" in out
    assert "wins on quality" not in out


def test_a_cheaper_candidate_the_leader_doesnt_beat_wins_on_cost(files, capsys):
    a_counts, b_counts = _against(20, 14)
    a = files.run("model-a", a_counts)
    b = files.run("model-b", b_counts)
    assert files.main(a, b, prices=files.prices(model_a=(2, 8), model_b=(1, 4))) == 0
    out = capsys.readouterr().out
    # 1,000 input and 100 output tokens a question: $0.0014 at 1 and 4 a million.
    assert (
        "Decision: openai:model-b wins on cost, at $0.00140 per question, among openai:model-a, "
        "openai:model-b" in out
    )
    assert "with no measurable difference in quality between them." in out


def test_a_cheaper_candidate_the_leader_beats_is_left_out(files, capsys):
    a_counts, cheap_counts = _against(28, 8)
    a = files.run("model-a", a_counts)
    cheap = files.run("model-cheap", cheap_counts)
    # Against the leader, model-costly states fewer on 20 questions and more on 12.
    costly = files.run("model-costly", [2] * 8 + [1] * 20 + [1] * 8 + [2] * 4)
    prices = files.prices(model_a=(2, 8), model_cheap=(0.1, 0.4), model_costly=(5, 20))
    assert files.main(a, cheap, costly, prices=prices) == 0
    out = capsys.readouterr().out
    assert "against openai:model-cheap: more facts on 28, fewer on 8, p = 0.0012, beats" in out
    assert (
        "Decision: openai:model-a wins on cost, at $0.00280 per question, among openai:model-a, "
        "openai:model-costly" in out
    )


def test_a_candidate_with_no_price_is_refused(files, capsys):
    a = files.run("model-a", [2] * 40)
    b = files.run("model-b", [1] * 40)
    assert files.main(a, b, prices=files.prices(model_a=(1, 4))) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == ["The prices file has no price for model-b. Nothing was chosen."]


def test_candidates_tied_for_the_most_are_each_a_leader(files, capsys):
    a = files.run("model-a", [2] * 20 + [1] * 20)
    b = files.run("model-b", [1] * 20 + [2] * 20)
    assert files.main(a, b, prices=files.prices(model_a=(1, 4), model_b=(2, 8))) == 0
    out = capsys.readouterr().out
    assert "Leader: openai:model-a, openai:model-b, with 60 facts stated" in out
    assert "Decision: openai:model-a wins on cost" in out


# --- What the counts leave out ---


def test_a_judge_error_leaves_the_question_out_of_that_test(files, capsys):
    a_counts, b_counts = _against(28, 8)
    b_counts[0] = ERROR
    a = files.run("model-a", a_counts)
    b = files.run("model-b", b_counts)
    assert files.main(a, b, prices=files.prices(model_a=(1, 4), model_b=(1, 4))) == 0
    assert "more facts on 27, fewer on 8, 1 left out for a judge error" in capsys.readouterr().out


def test_an_unanswered_question_counts_as_none_stated(files, capsys):
    a = files.run("model-a", [1] * 40)
    b = files.run("model-b", [UNANSWERED] * 10 + [1] * 30)
    assert files.main(a, b, prices=files.prices(model_a=(1, 4), model_b=(1, 4))) == 0
    out = capsys.readouterr().out
    assert "openai:model-b  candidate  30/80 (0.38)" in out
    assert "more facts on 10, fewer on 0" in out


def test_a_run_changed_since_it_was_judged_is_refused(files, capsys):
    a = files.run("model-a", [2] * 40)
    b = files.run("model-b", [1] * 40)
    with open(files.tmp_path / "model-b.jsonl", "a", encoding="utf-8") as file:
        file.write("\n")
    assert files.main(a, b, prices=files.prices(model_a=(1, 4), model_b=(1, 4))) == 1
    assert "has changed since" in capsys.readouterr().err


def test_one_candidate_is_refused(files, capsys):
    a = files.run("model-a", [2] * 40)
    assert files.main(a, prices=files.prices(model_a=(1, 4))) == 1
    assert "Give two or more candidates" in capsys.readouterr().err


# --- The other measures, and a reference ---


def test_a_reference_is_reported_but_never_the_leader(files, capsys):
    a = files.run("model-a", [1] * 40)
    b = files.run("model-b", [1] * 30 + [0] * 10)
    reference = files.run("llama3.2", [2] * 40, provider="ollama", ms=3000, declined=2)
    assert files.main(a, b, prices=files.prices(model_a=(1, 4), model_b=(1, 4)), references=[reference]) == 0
    out = capsys.readouterr().out
    assert "llama3.2        reference  80/80 (1.00)" in out
    assert "Leader: openai:model-a, with 40 facts stated" in out
    assert "llama3.2 against" not in out
    row = next(line for line in out.splitlines() if line.startswith("llama3.2"))
    assert row.split()[-4:] == ["2/2", "(1.00)", "3000", "-"]


def test_the_measures_reported_for_information(files, capsys):
    a = files.run("model-a", [UNANSWERED] * 4 + [1] * 36, tokens=(2000, 500), ms=1200, declined=1)
    b = files.run("model-b", [1] * 40)
    assert files.main(a, b, prices=files.prices(model_a=(1, 4), model_b=(1, 4))) == 0
    row = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("openai:model-a"))
    # 36 cited of 40, 1 of 2 declined, and (2,000 x 1 + 500 x 4) / 1,000,000 a question.
    assert row.split() == [
        "openai:model-a",
        "candidate",
        "36/80",
        "(0.45)",
        "36/40",
        "(0.90)",
        "1/2",
        "(0.50)",
        "1200",
        "$0.00400",
    ]


# --- The hand check ---


def test_hand_grades_that_confirm_the_win(files, capsys):
    a_counts, b_counts = _against(28, 8)
    a = files.run("model-a", a_counts)
    b = files.run("model-b", b_counts)
    deciding = ANSWERABLE[:36]
    a_sheet = files.sheet(
        "model-a",
        {q: ["stated", "stated"] if q in deciding[:28] else ["missing", "missing"] for q in deciding},
    )
    b_sheet = files.sheet("model-b", {q: ["stated", "missing"] for q in deciding})
    prices = files.prices(model_a=(1, 4), model_b=(1, 4))
    assert files.main(a, b, prices=prices, hand_grades=[a_sheet, b_sheet]) == 0
    out = capsys.readouterr().out
    assert "With the hand grades in place of the judge's verdicts on the deciding questions:" in out
    assert "Decision: openai:model-a wins on quality, and the hand grades confirmed it." in out


def test_hand_grades_that_lose_the_win(files, capsys):
    a_counts, b_counts = _against(28, 8)
    a = files.run("model-a", a_counts)
    b = files.run("model-b", b_counts)
    deciding = ANSWERABLE[:36]
    # By hand, the leader states one fact on each deciding question, as model-b does.
    a_sheet = files.sheet("model-a", {q: ["stated", "missing"] for q in deciding})
    b_sheet = files.sheet("model-b", {q: ["stated", "missing"] for q in deciding})
    prices = files.prices(model_a=(2, 8), model_b=(1, 4))
    assert files.main(a, b, prices=prices, hand_grades=[a_sheet, b_sheet]) == 0
    out = capsys.readouterr().out
    assert "more facts on 0, fewer on 0, p = 1.0000, doesn't beat" in out
    assert "Decision: the hand grades didn't confirm the quality win. openai:model-b wins on cost" in out


def test_the_hand_check_needs_every_deciding_answer_graded(files, capsys):
    a_counts, b_counts = _against(28, 8)
    a = files.run("model-a", a_counts)
    b = files.run("model-b", b_counts)
    a_sheet = files.sheet("model-a", {q: ["stated", "stated"] for q in ANSWERABLE[:35]})
    b_sheet = files.sheet("model-b", {q: ["stated", "missing"] for q in ANSWERABLE[:36]})
    assert (
        files.main(a, b, prices=files.prices(model_a=(1, 4), model_b=(1, 4)), hand_grades=[a_sheet, b_sheet])
        == 1
    )
    err = capsys.readouterr().err
    assert "openai:model-a's answer to 'q36' has no hand grades." in err
    assert err.rstrip().endswith("Nothing was chosen.")


def test_hand_grades_without_a_quality_win_arent_used(files, capsys):
    a_counts, b_counts = _against(20, 14)
    a = files.run("model-a", a_counts)
    b = files.run("model-b", b_counts)
    b_sheet = files.sheet("model-b", {"q01": ["stated", "stated"]})
    assert files.main(a, b, prices=files.prices(model_a=(1, 4), model_b=(1, 4)), hand_grades=[b_sheet]) == 0
    assert "The leader didn't win on quality, so the hand grades weren't used." in capsys.readouterr().out


# --- The prices file ---


@pytest.mark.parametrize(
    "text",
    [
        "",
        '[models."model-a"]\ninput_per_million = 1\npage = "p"\ndate = "d"\n',
        '[models."model-a"]\ninput_per_million = -1\noutput_per_million = 4\npage = "p"\ndate = "d"\n',
        '[models."model-a"]\ninput_per_million = 1\noutput_per_million = 4\ndate = "d"\n',
    ],
)
def test_a_prices_file_without_a_rate_page_or_date_is_refused(files, capsys, text):
    a = files.run("model-a", [2] * 40)
    b = files.run("model-b", [1] * 40)
    prices = files.tmp_path / "bad-prices.toml"
    prices.write_text(text, encoding="utf-8")
    assert files.main(a, b, prices=str(prices)) == 1
    assert "bad-prices.toml" in capsys.readouterr().err
