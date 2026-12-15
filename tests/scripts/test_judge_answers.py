import hashlib
import json
import os
import re
import textwrap
import tomllib
from typing import ClassVar

import pytest
import requests

from rfc_qa import paths
from rfc_qa.chunk import Chunk
from rfc_qa.generation.answer_generator import ModelSettings
from rfc_qa.retrieval.keyword_index import build_index
from scripts import hosted_judge, judge_answers, score_answers, score_retrieval
from scripts.judge_answers import (
    CONTRADICTED,
    CORRECT,
    INCOMPLETE,
    JUDGE_ERROR,
    JUDGE_SYSTEM_PROMPT,
    MISSING,
    NOT_ATTEMPTED,
    PARTIAL,
    STATED,
    WRONG,
    Comparison,
    FactVerdict,
    Grade,
    JudgedQuestion,
    JudgingError,
    RunAnswer,
    default_judged_path,
    format_comparison,
    format_header,
    format_row,
    format_totals,
    is_judged,
    judge_fact,
    judge_question,
    main,
    parse_verdict,
    question_outcome,
    summarize,
)
from scripts.score_retrieval import GapFact, KeyFact, Label, Question, load_golden_set
from tests.conftest import query_config, write_toml

FACT_A = KeyFact("A 404 means the server found nothing", 9110, "15.5.5", "No representation.")
FACT_B = KeyFact("The server may not say whether it's temporary", 9110, "15.5.5", "No representation.")
DIRECT = Question(
    "not-found",
    "direct",
    "What does 404 mean?",
    (Label(9110, "15.5.5", "No representation."),),
    (),
    (FACT_A, FACT_B),
)
TRAP = Question(
    "resumption",
    "stale-trap",
    "How is a session resumed?",
    (Label(9846, "2.2", "q"),),
    (Label(8446, "2.2", replaced_by=9846),),
    (KeyFact("A ticket resumes it", 9846, "2.2", "q"),),
)
OOC = Question("quic", "out-of-corpus", "How does QUIC multiplex streams?", (), ())
SETTINGS = ModelSettings("judge:14b", "http://localhost:11434", 8192, 512, 30)
# The prompt and reply counts the fake Ollama judge reports for each fact.
OLLAMA_COUNTS = (1850, 45)


def _reply(verdict, reason="Because."):
    return json.dumps({"verdict": verdict, "reason": reason})


# --- Verdicts ---


@pytest.mark.parametrize("verdict", [STATED, MISSING, CONTRADICTED])
def test_a_verdict_with_a_reason_is_accepted(verdict):
    assert parse_verdict(_reply(verdict, "  It says so.  ")) == (verdict, "It says so.")


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (None, "The judge's reply has no content."),
        ("stated", "The judge's reply isn't JSON."),
        ('["stated", "why"]', "The judge's verdict None isn't one of stated, missing, contradicted."),
        (_reply("partly"), "The judge's verdict 'partly' isn't one of stated, missing, contradicted."),
        (
            json.dumps({"reason": "No verdict."}),
            "The judge's verdict None isn't one of stated, missing, contradicted.",
        ),
        (_reply(STATED, "   "), "The judge gave no reason."),
        (json.dumps({"verdict": STATED}), "The judge gave no reason."),
        (json.dumps({"verdict": STATED, "reason": 3}), "The judge gave no reason."),
    ],
)
def test_a_reply_that_isnt_a_verdict_is_a_judge_error(content, reason):
    assert parse_verdict(content) == (JUDGE_ERROR, reason)


# --- Which questions are judged ---


@pytest.mark.parametrize("outcome", ["correct", "wrong-cite"])
def test_a_found_answer_to_an_answerable_question_is_judged(outcome):
    assert is_judged(DIRECT, outcome)


@pytest.mark.parametrize("outcome", ["abstained", "rejected", "error"])
def test_an_unanswered_question_is_not_judged(outcome):
    assert not is_judged(DIRECT, outcome)


@pytest.mark.parametrize("outcome", ["answered", "abstained"])
def test_an_out_of_corpus_question_is_never_judged(outcome):
    assert not is_judged(OOC, outcome)


def test_an_abstained_answer_is_not_attempted_without_a_judge_call(monkeypatch):
    def no_call(*args):
        raise AssertionError("the judge was called")

    monkeypatch.setattr(judge_answers, "_post_chat", no_call)
    judged = judge_question(
        DIRECT, RunAnswer("not-found", "The indexed RFCs don't answer this.", "abstained"), SETTINGS
    )
    assert (judged.outcome, judged.verdicts) == (NOT_ATTEMPTED, ())


# --- Question outcomes ---


@pytest.mark.parametrize(
    ("verdicts", "outcome"),
    [
        ([STATED, STATED, CONTRADICTED], WRONG),
        ([STATED, MISSING], PARTIAL),
        ([JUDGE_ERROR, STATED], JUDGE_ERROR),
        ([JUDGE_ERROR, CONTRADICTED], WRONG),
        ([STATED, STATED], CORRECT),
        ([STATED], CORRECT),
        ([MISSING, MISSING], INCOMPLETE),
        ([MISSING, JUDGE_ERROR], JUDGE_ERROR),
    ],
)
def test_question_outcomes(verdicts, outcome):
    assert question_outcome(verdicts) == outcome


def test_a_question_with_no_verdicts_has_no_outcome():
    with pytest.raises(ValueError, match="at least one fact"):
        question_outcome([])


# --- The report ---


def _judged(question, outcome, *verdicts, answer_outcome="correct"):
    facts = tuple(FactVerdict(f"fact {i}", verdict, "Why.") for i, verdict in enumerate(verdicts))
    return JudgedQuestion(question, answer_outcome, outcome, facts)


def _question(id, kind):
    return Question(id, kind, "?", (Label(1, "1", "q"),), (), (KeyFact("f", 1, "1", "q"),))


def test_report_after_judging():
    judged = [
        _judged(_question("direct-1", "direct"), CORRECT, STATED, STATED),
        _judged(_question("direct-2", "direct"), PARTIAL, STATED, MISSING, answer_outcome="wrong-cite"),
        _judged(_question("multi", "multi-section"), WRONG, STATED, CONTRADICTED),
        _judged(_question("trap", "stale-trap"), JUDGE_ERROR, JUDGE_ERROR, STATED),
        _judged(_question("version", "version-specific"), INCOMPLETE, MISSING),
        _judged(_question("direct-3", "direct"), NOT_ATTEMPTED, answer_outcome="abstained"),
    ]
    width = 8
    table = "\n".join([format_header(width), *(format_row(j, width) for j in judged)])
    assert table == textwrap.dedent("""\
        id        kind              answer      outcome        stated
        direct-1  direct            correct     correct        2/2
        direct-2  direct            wrong-cite  partial        1/2
        multi     multi-section     correct     wrong          1/2
        trap      stale-trap        correct     judge-error    1/2
        version   version-specific  correct     incomplete     0/1
        direct-3  direct            abstained   not attempted  -""")
    assert format_totals(summarize(judged)) == textwrap.dedent("""\
        correct        1/5 (0.20)
        partial        1/5 (0.20)
        incomplete     1/5 (0.20)
        wrong          1/5 (0.20)
        not attempted  1/5 (0.20)
        judge-error    1, left out of the shares above

        kind              correct       partial       incomplete    wrong         not attempted
        direct            1/3 (0.33)    1/3 (0.33)    0/3 (0.00)    0/3 (0.00)    1/3 (0.33)
        multi-section     0/1 (0.00)    0/1 (0.00)    0/1 (0.00)    1/1 (1.00)    0/1 (0.00)
        stale-trap        0/0           0/0           0/0           0/0           0/0
        version-specific  0/1 (0.00)    0/1 (0.00)    1/1 (1.00)    0/1 (0.00)    0/1 (0.00)

        facts  stated 5/9 (0.56), missing 2/9 (0.22), contradicted 1/9 (0.11), judge-error 1/9 (0.11)

        Correct means every key fact is stated, unlike answer scoring's correct, which is about citations.""")


# --- The judge call ---


class FakeResponse:
    def __init__(self, status_code=200, body=None, text=""):
        self.status_code = status_code
        self._body = body
        self.text = text

    def json(self):
        if self._body is None:
            raise ValueError("not JSON")
        return self._body


def _chat(content, prompt_eval_count=None, eval_count=None):
    body = {"message": {"role": "assistant", "content": content}}
    if prompt_eval_count is not None:
        body["prompt_eval_count"] = prompt_eval_count
    if eval_count is not None:
        body["eval_count"] = eval_count
    return FakeResponse(body=body)


@pytest.fixture
def chat(monkeypatch):
    """Replace the judge's network call. Set ``chat.reply`` to a response or an exception to raise."""

    class Chat:
        reply: ClassVar[object] = _chat(_reply(STATED))
        requests: ClassVar[list[tuple[str, dict[str, object], float]]] = []

    Chat.requests = []

    def fake_post(url, body, timeout):
        Chat.requests.append((url, body, timeout))
        if isinstance(Chat.reply, Exception):
            raise Chat.reply
        return Chat.reply

    monkeypatch.setattr(judge_answers, "_post_chat", fake_post)
    return Chat


def test_the_request_body(chat):
    judge_fact("What does 404 mean?", "Nothing was found.", FACT_A, SETTINGS)
    [(url, body, timeout)] = chat.requests
    assert (url, timeout) == ("http://localhost:11434/api/chat", 30)
    assert body == {
        "model": "judge:14b",
        "messages": [
            {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "Question: What does 404 mean?\n\nAnswer: Nothing was found.\n\n"
                "Key fact: A 404 means the server found nothing\n\n"
                'RFC wording (RFC 9110 section 15.5.5): "No representation."',
            },
        ],
        "format": {
            "type": "object",
            "properties": {
                "verdict": {"type": "string", "enum": ["stated", "missing", "contradicted"]},
                "reason": {"type": "string"},
            },
            "required": ["verdict", "reason"],
        },
        "stream": False,
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 200},
    }


def test_a_valid_reply_gives_the_verdict_and_reason(chat):
    chat.reply = _chat(_reply(CONTRADICTED, "It says the opposite."))
    assert judge_fact("q", "a", FACT_A, SETTINGS) == FactVerdict(
        FACT_A.fact, CONTRADICTED, "It says the opposite."
    )


@pytest.mark.parametrize(
    "reply",
    [
        _chat("not json"),
        _chat(_reply("unsure")),
        _chat(_reply(STATED, "")),
        _chat(None),
        FakeResponse(body={"done": True}),
        FakeResponse(body=["a list"]),
        FakeResponse(text="<html>"),
    ],
)
def test_a_reply_that_isnt_a_verdict_gives_a_judge_error(chat, reply):
    chat.reply = reply
    assert judge_fact("q", "a", FACT_A, SETTINGS).verdict == JUDGE_ERROR


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (requests.Timeout("slow"), "The judge didn't respond within 30 seconds."),
        (
            requests.ConnectionError("refused"),
            "Can't reach Ollama at http://localhost:11434. Start Ollama, for example with `ollama serve`.",
        ),
        (
            FakeResponse(404, {"error": "model 'judge:14b' not found"}),
            "Model 'judge:14b' isn't installed in Ollama. Run `ollama pull judge:14b`.",
        ),
        (FakeResponse(500, {"error": "out of memory"}), "Ollama returned HTTP 500: out of memory"),
        (FakeResponse(502, text="Bad Gateway"), "Ollama returned HTTP 502: Bad Gateway"),
    ],
)
def test_a_judge_that_cant_answer_stops_the_run(chat, reply, message):
    chat.reply = reply
    with pytest.raises(JudgingError) as caught:
        judge_fact("q", "a", FACT_A, SETTINGS)
    assert str(caught.value) == message


def test_an_answered_question_is_judged_fact_by_fact(chat):
    judged = judge_question(DIRECT, RunAnswer("not-found", "Nothing.", "wrong-cite"), SETTINGS)
    facts = [
        body["messages"][1]["content"].split("Key fact: ")[1].split("\n")[0] for _, body, _ in chat.requests
    ]
    assert facts == [FACT_A.fact, FACT_B.fact]
    assert (judged.answer_outcome, judged.outcome, judged.stated) == ("wrong-cite", CORRECT, 2)


# --- The judged file's path ---


@pytest.mark.parametrize(
    ("model", "name"),
    [
        ("qwen2.5:14b", "answers-1.judged-qwen2.5-14b.jsonl"),
        ("library/gemma3:12b", "answers-1.judged-library-gemma3-12b.jsonl"),
        ("judge", "answers-1.judged-judge.jsonl"),
    ],
)
def test_the_default_judged_file_is_next_to_the_run(tmp_path, model, name):
    run = tmp_path / "runs" / "answers-1.jsonl"
    assert default_judged_path(str(run), model) == str(tmp_path / "runs" / name)


# --- The judge command ---

INDEX_CHUNKS = [
    Chunk(
        "rfc9110-s15.5.5-p0", 9110, "HTTP Semantics", "http", "15.5.5", "404 Not Found", "No representation."
    ),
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
key_facts = [
    { fact = "The server found nothing", rfc = 9110, section = "15.5.5", quote = "No representation." },
    { fact = "It may be temporary", rfc = 9110, section = "15.5.5", quote = "No representation." },
]

[[question]]
id       = "resumption"
kind     = "stale-trap"
question = "How is a session resumption done?"
expected = [{ rfc = 9846, section = "2.2", quote = "A ticket can resume a session." }]
obsolete = [{ rfc = 8446, section = "2.2", replaced_by = 9846 }]
key_facts = [
    { fact = "A ticket resumes it", rfc = 9846, section = "2.2", quote = "A ticket can resume a session." },
]

[[question]]
id       = "abstained"
kind     = "direct"
question = "What does Content-Length hold?"
expected = [{ rfc = 9110, section = "15.5.5", quote = "No representation." }]
key_facts = [{ fact = "The body size", rfc = 9110, section = "15.5.5", quote = "No representation." }]

[[question]]
id       = "quic"
kind     = "out-of-corpus"
question = "How does QUIC multiplex streams?"
"""

CONFIG = query_config()
RUN_DIGEST = "a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72"
JUDGE_DIGEST = "7cdf5a0187d5c58cc5d369b255592f7841d1c4696d45a8c8a9489440385b22f6"
MODEL_LIST = {
    "models": [
        {"name": "llama3.2:latest", "model": "llama3.2:latest", "digest": RUN_DIGEST},
        {"name": "judge:14b", "model": "judge:14b", "digest": JUDGE_DIGEST},
        {"name": "other:12b", "model": "other:12b", "digest": "0123456789abcdef"},
    ]
}


def _sha256(path):
    with open(path, "rb") as file:
        return hashlib.sha256(file.read()).hexdigest()


def _run_line(id, kind, outcome, answer):
    found = outcome in ("correct", "wrong-cite", "answered")
    return {
        "type": "question",
        "id": id,
        "kind": kind,
        "question": "?",
        "retrieval_rank": 1,
        "response": {"success": outcome != "error", "answer": answer, "found": found, "citations": []},
        "outcome": outcome,
    }


RUN_LINES = [
    {"type": "run", "model": "llama3.2", "model_digest": RUN_DIGEST, "retrieval_limit": 3},
    _run_line("not-found", "direct", "correct", 'The server has "nothing"\nfor that URL.'),
    _run_line("resumption", "stale-trap", "wrong-cite", "With a session ID."),
    _run_line("abstained", "direct", "abstained", "The indexed RFCs don't answer this question."),
    _run_line("quic", "out-of-corpus", "abstained", "The indexed RFCs don't answer this question."),
]


@pytest.fixture
def judging(tmp_path, monkeypatch):
    """An index, config, golden set and run file, with the judge call and Ollama's model list replaced.

    ``judging.verdicts`` maps a fact to the judge's verdict, a response to return, or an exception to
    raise. ``judging.asked`` records each fact the judge was asked about.
    """
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    build_index(INDEX_CHUNKS, {"target_chunk_tokens": 1100}, str(data_dir / paths.INDEX_FILE))
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    write_toml(config_dir / paths.QUERY_CONFIG_FILE, CONFIG)
    golden = tmp_path / "golden.toml"
    golden.write_text(GOLDEN)
    run = tmp_path / "runs" / "answers-20261128T144235Z.jsonl"
    run.parent.mkdir()
    run.write_text("".join(json.dumps(line) + "\n" for line in RUN_LINES), encoding="utf-8")

    class Judging:
        verdicts: ClassVar[dict[str, object]] = {}
        asked: ClassVar[list[str]] = []
        model_list: ClassVar[object] = MODEL_LIST
        model_list_calls = 0
        run_path = str(run)
        golden_path = golden
        default_output = str(tmp_path / "runs" / "answers-20261128T144235Z.judged-judge-14b.jsonl")

        @classmethod
        def main(cls, *extra, model="judge:14b"):
            model_args = ["--judge-model", model] if model else []
            return main(
                [
                    "judge",
                    str(run),
                    *model_args,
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
            with open(path or cls.default_output, encoding="utf-8") as file:
                return [json.loads(line) for line in file]

    Judging.verdicts = {
        "The server found nothing": STATED,
        "It may be temporary": MISSING,
        "A ticket resumes it": CONTRADICTED,
    }
    Judging.asked = []

    def fake_post(url, body, timeout):
        fact = body["messages"][1]["content"].split("Key fact: ")[1].split("\n")[0]
        Judging.asked.append(fact)
        verdict = Judging.verdicts[fact]
        if isinstance(verdict, Exception):
            raise verdict
        if isinstance(verdict, FakeResponse):
            return verdict
        return _chat(_reply(verdict, f"Judged {fact.lower()}."), *OLLAMA_COUNTS)

    def fake_model_list(base_url, timeout):
        Judging.model_list_calls += 1
        if isinstance(Judging.model_list, Exception):
            raise Judging.model_list
        return Judging.model_list

    monkeypatch.setattr(judge_answers, "_post_chat", fake_post)
    monkeypatch.setattr(score_answers, "_get_model_list", fake_model_list)
    return Judging


def test_judge_prints_the_report_and_writes_the_judged_file(judging, capsys):
    assert judging.main() == 0
    out, err = capsys.readouterr()
    assert out == textwrap.dedent(f"""\
        Answer correctness for {judging.run_path}, answered by llama3.2, judged by judge:14b (7cdf5a0187d5)

        id          kind              answer      outcome        stated
        not-found   direct            correct     partial        1/2
        resumption  stale-trap        wrong-cite  wrong          0/1
        abstained   direct            abstained   not attempted  -

        correct        0/3 (0.00)
        partial        1/3 (0.33)
        incomplete     0/3 (0.00)
        wrong          1/3 (0.33)
        not attempted  1/3 (0.33)
        judge-error    0, left out of the shares above

        kind              correct       partial       incomplete    wrong         not attempted
        direct            0/2 (0.00)    1/2 (0.50)    0/2 (0.00)    0/2 (0.00)    1/2 (0.50)
        stale-trap        0/1 (0.00)    0/1 (0.00)    0/1 (0.00)    1/1 (1.00)    0/1 (0.00)

        facts  stated 1/3 (0.33), missing 1/3 (0.33), contradicted 1/3 (0.33), judge-error 0/3 (0.00)

        Correct means every key fact is stated, unlike answer scoring's correct, which is about citations.

        judge tokens  input 5,550, output 135, every fact judged reported both

        Left out 1 out-of-corpus questions, which answer scoring grades.

        Judged run saved to {judging.default_output}
        """)
    assert err == ""
    assert judging.asked == ["The server found nothing", "It may be temporary", "A ticket resumes it"]

    header, *questions = judging.lines()
    started = header.pop("started_at")
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", started)
    header.pop("commit")
    header.pop("working_tree_changed")
    header.pop("golden_sha256")
    assert header.pop("run_sha256") == _sha256(judging.run_path)
    assert header == {
        "type": "judged",
        "run": judging.run_path,
        "run_model": "llama3.2",
        "run_model_digest": RUN_DIGEST,
        "run_answer_provider": "ollama",
        "run_answer_model_version": None,
        "judge_provider": "ollama",
        "judge_model": "judge:14b",
        "judge_model_digest": JUDGE_DIGEST,
        "ollama_base_url": "http://localhost:11434",
        "golden": str(judging.golden_path),
    }
    assert questions == [
        {
            "type": "question",
            "id": "not-found",
            "kind": "direct",
            "answer_outcome": "correct",
            "outcome": PARTIAL,
            "facts": [
                {
                    "fact": "The server found nothing",
                    "verdict": STATED,
                    "reason": "Judged the server found nothing.",
                    "input_tokens": 1850,
                    "output_tokens": 45,
                },
                {
                    "fact": "It may be temporary",
                    "verdict": MISSING,
                    "reason": "Judged it may be temporary.",
                    "input_tokens": 1850,
                    "output_tokens": 45,
                },
            ],
        },
        {
            "type": "question",
            "id": "resumption",
            "kind": "stale-trap",
            "answer_outcome": "wrong-cite",
            "outcome": WRONG,
            "facts": [
                {
                    "fact": "A ticket resumes it",
                    "verdict": CONTRADICTED,
                    "reason": "Judged a ticket resumes it.",
                    "input_tokens": 1850,
                    "output_tokens": 45,
                }
            ],
        },
        {
            "type": "question",
            "id": "abstained",
            "kind": "direct",
            "answer_outcome": "abstained",
            "outcome": NOT_ATTEMPTED,
            "facts": [],
        },
    ]


def test_the_golden_set_hash_names_the_facts_judged(judging):
    assert judging.main() == 0
    expected = hashlib.sha256(judging.golden_path.read_bytes()).hexdigest()
    assert judging.lines()[0]["golden_sha256"] == expected


def test_judge_writes_to_output_when_given(judging, tmp_path, capsys):
    output = tmp_path / "elsewhere" / "judged.jsonl"
    assert judging.main("--output", str(output)) == 0
    assert capsys.readouterr().out.endswith(f"Judged run saved to {output}\n")
    assert len(judging.lines(output)) == 4
    assert not os.path.exists(judging.default_output)


def test_two_judges_on_one_run_write_separate_files(judging, tmp_path):
    assert judging.main() == 0
    assert judging.main(model="other:12b") == 0
    other = tmp_path / "runs" / "answers-20261128T144235Z.judged-other-12b.jsonl"
    assert judging.lines()[0]["judge_model"] == "judge:14b"
    assert judging.lines(other)[0]["judge_model"] == "other:12b"


def test_a_judge_error_is_reported_and_judging_goes_on(judging, capsys):
    judging.verdicts["The server found nothing"] = _chat("not json")
    assert judging.main() == 0
    out = capsys.readouterr().out
    assert "not-found   direct            correct     judge-error    0/2" in out
    assert "judge-error    1, left out of the shares above" in out
    assert "partial        0/2 (0.00)" in out
    fact = judging.lines()[1]["facts"][0]
    assert fact == {
        "fact": "The server found nothing",
        "verdict": JUDGE_ERROR,
        "reason": "The judge's reply isn't JSON.",
        "input_tokens": None,
        "output_tokens": None,
    }
    assert judging.asked[-1] == "A ticket resumes it"


def test_a_reply_without_counts_is_recorded_and_judging_goes_on(judging, capsys):
    judging.verdicts["It may be temporary"] = _chat(_reply(MISSING))
    assert judging.main() == 0
    fact = judging.lines()[1]["facts"][1]
    assert (fact["verdict"], fact["input_tokens"], fact["output_tokens"]) == (MISSING, None, None)
    assert "judge tokens  input 3,700, output 90, from 2 of 3 facts: 1 didn't report both" in (
        capsys.readouterr().out
    )


def test_a_reply_with_only_one_count_is_left_out_of_the_totals(judging, capsys):
    judging.verdicts["It may be temporary"] = _chat(_reply(MISSING), 1900)
    assert judging.main() == 0
    fact = judging.lines()[1]["facts"][1]
    assert (fact["input_tokens"], fact["output_tokens"]) == (1900, None)
    assert "judge tokens  input 3,700, output 90, from 2 of 3 facts: 1 didn't report both" in (
        capsys.readouterr().out
    )


def test_the_token_counts_are_read_back_from_the_judged_file(judging):
    assert judging.main() == 0
    _, verdicts = judge_answers.read_judged(judging.default_output)
    assert {(verdict.input_tokens, verdict.output_tokens) for verdict in verdicts.values()} == {OLLAMA_COUNTS}


def test_a_judged_file_from_before_token_counts_reads_them_as_none():
    committed = os.path.join(
        score_retrieval.ROOT, "eval/baselines/v0.4.0/answers-20261209T013830Z.judged-mistral-large-4-0.jsonl"
    )
    _, verdicts = judge_answers.read_judged(committed)
    assert verdicts
    assert {(verdict.input_tokens, verdict.output_tokens) for verdict in verdicts.values()} == {(None, None)}


def test_a_question_missing_from_the_golden_set_is_reported_and_left_out(judging, capsys):
    with open(judging.run_path, "a", encoding="utf-8") as file:
        file.write(json.dumps(_run_line("retired", "direct", "correct", "Old answer.")) + "\n")
    assert judging.main() == 0
    out, err = capsys.readouterr()
    assert err == "Question 'retired' isn't in the golden set, so it was left out.\n"
    assert "retired" not in out
    assert [line["id"] for line in judging.lines()[1:]] == ["not-found", "resumption", "abstained"]


def test_an_answered_question_without_key_facts_is_reported_and_left_out(judging, capsys):
    judging.golden_path.write_text(
        GOLDEN.replace(
            'key_facts = [\n    { fact = "A ticket resumes it", rfc = 9846, section = "2.2", '
            'quote = "A ticket can resume a session." },\n]\n',
            "",
        )
    )
    assert judging.main() == 0
    assert capsys.readouterr().err == "Question 'resumption' has no key facts, so it was left out.\n"
    assert "A ticket resumes it" not in judging.asked


def test_the_calibrated_judge_is_the_default():
    default = judge_answers.DEFAULT_JUDGE
    assert default is not None
    assert (default.provider, default.model, default.version) == (
        "mistral",
        "mistral-large-4-0",
        "mistral-large-4-0",
    )


def test_the_calibrated_default_is_used_without_flags(judging, hosted, capsys):
    assert hosted.main(provider=None, model=None) == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert "judged by mistral mistral-large-4-0 (mistral-large-4-0)" in out
    assert hosted.bodies[0]["model"] == "mistral-large-4-0"


def test_without_a_judge_model_nothing_is_judged(judging, monkeypatch, capsys):
    monkeypatch.setattr(judge_answers, "DEFAULT_JUDGE", None)
    assert judging.main(model=None) == 1
    assert capsys.readouterr().err == "No judge has passed calibration yet, so name one with --judge-model.\n"
    assert (judging.asked, judging.model_list_calls) == ([], 0)
    assert not os.path.exists(judging.default_output)


def test_a_judge_model_not_pulled_stops_before_any_call(judging, capsys):
    assert judging.main(model="missing:7b") == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err == "Model 'missing:7b' isn't installed in Ollama. Run `ollama pull missing:7b`.\n"
    assert judging.asked == []


def test_an_unreachable_ollama_stops_before_any_call(judging, capsys):
    judging.model_list = requests.ConnectionError("refused")
    assert judging.main() == 1
    assert capsys.readouterr().err == (
        "Can't reach Ollama at http://localhost:11434. Start Ollama, for example with `ollama serve`.\n"
    )
    assert judging.asked == []


def test_a_judge_lost_partway_stops_and_keeps_the_questions_judged(judging, capsys):
    judging.verdicts["A ticket resumes it"] = requests.ConnectionError("refused")
    assert judging.main() == 1
    out, err = capsys.readouterr()
    assert err.splitlines() == [
        "Stopped at question 'resumption': Can't reach Ollama at http://localhost:11434. Start Ollama, for "
        "example with `ollama serve`.",
        f"The judged file keeps the 1 questions judged before it: {judging.default_output}",
    ]
    assert "Judged run saved" not in out
    assert [line["id"] for line in judging.lines()[1:]] == ["not-found"]


def test_a_key_fact_quote_missing_from_the_index_stops_before_judging(judging, capsys):
    judging.golden_path.write_text(
        GOLDEN.replace('quote = "A ticket can resume a session." },', 'quote = "Gone." },')
    )
    assert judging.main() == 1
    assert capsys.readouterr().err.splitlines() == [
        "question 'resumption': key fact 1's quote isn't in RFC 9846 section 2.2.",
        "Nothing was judged. Fix the labels, or rebuild the index with rfc-ingest.",
    ]
    assert (judging.asked, judging.model_list_calls) == ([], 0)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "isn't a run file: its first line isn't the run's metadata."),
        ('{"type": "judged"}\n', "isn't a run file: its first line isn't the run's metadata."),
        ('{"type": "run"}\n{"type": "question", "id": "x"}\n', "line 2 isn't a question's line."),
        ('{"type": "run"}\nnot json\n', "Can't read the run file"),
    ],
)
def test_a_file_that_isnt_a_run_stops_before_judging(judging, capsys, content, message):
    with open(judging.run_path, "w", encoding="utf-8") as file:
        file.write(content)
    assert judging.main() == 1
    assert message in capsys.readouterr().err
    assert judging.asked == []


def test_a_missing_run_file_stops_before_judging(judging, tmp_path, capsys):
    os.remove(judging.run_path)
    assert judging.main() == 1
    assert "Can't read the run file" in capsys.readouterr().err


# --- The grading sheet ---


def _sheet(judging, tmp_path, name="grades.toml"):
    output = tmp_path / name
    assert (
        main(["sheet", judging.run_path, "--golden", str(judging.golden_path), "--output", str(output)]) == 0
    )
    return output


def test_a_sheet_has_one_ungraded_entry_per_judged_fact(judging, tmp_path, capsys):
    output = _sheet(judging, tmp_path)
    assert capsys.readouterr().out == f"Grading sheet with 3 facts to grade saved to {output}\n"
    sheet = tomllib.loads(output.read_text(encoding="utf-8"))
    assert sheet["run"] == "answers-20261128T144235Z.jsonl"
    assert sheet["run_sha256"] == _sha256(judging.run_path)
    assert sheet["grade"] == [
        {
            "id": "not-found",
            "fact": 1,
            "question": "What does 404 not found mean?",
            "answer": 'The server has "nothing"\nfor that URL.',
            "key_fact": "The server found nothing",
            "verdict": "",
        },
        {
            "id": "not-found",
            "fact": 2,
            "question": "What does 404 not found mean?",
            "answer": 'The server has "nothing"\nfor that URL.',
            "key_fact": "It may be temporary",
            "verdict": "",
        },
        {
            "id": "resumption",
            "fact": 1,
            "question": "How is a session resumption done?",
            "answer": "With a session ID.",
            "key_fact": "A ticket resumes it",
            "verdict": "",
        },
    ]
    assert "# For each [[grade]] entry" in output.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "answer",
    [
        'Ends with a quote"',
        'Three quotes """ inside, and \\ a backslash, and \\n not a line break.',
        "Tabs\tand a carriage return\r\nand a bell \x07 and a delete \x7f.",
        "Unicode: “quoted” — ok",
        "",
    ],
)
def test_a_sheet_keeps_any_answer_text(answer):
    question = Question(
        "q", "direct", 'A "question"?', (Label(1, "1", "q"),), (), (KeyFact('A "fact"', 1, "1", "q"),)
    )
    text = judge_answers.format_sheet("run.jsonl", "abc", [(RunAnswer("q", answer, "correct"), question)])
    [entry] = tomllib.loads(text)["grade"]
    assert (entry["answer"], entry["question"], entry["key_fact"]) == (answer, 'A "question"?', 'A "fact"')


def test_a_sheet_goes_next_to_the_run_by_default(judging, tmp_path, capsys):
    assert main(["sheet", judging.run_path, "--golden", str(judging.golden_path)]) == 0
    expected = tmp_path / "runs" / "answers-20261128T144235Z.grades.toml"
    assert capsys.readouterr().out.endswith(f"saved to {expected}\n")
    assert expected.exists()


def test_a_sheet_never_replaces_an_existing_file(judging, tmp_path, capsys):
    output = tmp_path / "grades.toml"
    output.write_text("graded by hand\n")
    assert (
        main(["sheet", judging.run_path, "--golden", str(judging.golden_path), "--output", str(output)]) == 1
    )
    assert "already exists" in capsys.readouterr().err
    assert output.read_text() == "graded by hand\n"


# --- Comparing with hand grades ---


def _grade(sheet_path, *verdicts):
    """Fill in the sheet's verdicts in order."""
    text = sheet_path.read_text(encoding="utf-8")
    for verdict in verdicts:
        text = text.replace('verdict = ""', f'verdict = "{verdict}"', 1)
    sheet_path.write_text(text, encoding="utf-8")


def _compare(judging, sheet_path, judged=None):
    return main(
        ["compare", str(sheet_path), judged or judging.default_output, "--golden", str(judging.golden_path)]
    )


def test_compare_reports_agreement_the_table_and_disagreements(judging, tmp_path, capsys):
    assert judging.main() == 0
    sheet = _sheet(judging, tmp_path)
    _grade(sheet, STATED, STATED, CONTRADICTED)
    capsys.readouterr()
    assert _compare(judging, sheet) == 0
    out, err = capsys.readouterr()
    assert out == textwrap.dedent(f"""\
        Judge judge:14b (7cdf5a0187d5) against the hand grades in {sheet}, for 3 facts

        agreement             2/3 (0.67)
        contradiction recall  1/1 (1.00)

        judge         hand:       stated       missing  contradicted
        stated                         1             0             0
        missing                        1             0             0
        contradicted                   0             0             1
        judge-error                    0             0             0

        Disagreements: 1
          not-found fact 2: hand stated, judge missing
            fact:   It may be temporary
            reason: Judged it may be temporary.

        The judge fails. It needs agreement of at least 0.85 and contradiction recall of at least 0.80.
        """)
    assert err == ""


def test_compare_passes_a_judge_that_agrees(judging, tmp_path, capsys):
    assert judging.main() == 0
    sheet = _sheet(judging, tmp_path)
    _grade(sheet, STATED, MISSING, CONTRADICTED)
    capsys.readouterr()
    assert _compare(judging, sheet) == 0
    out = capsys.readouterr().out
    assert "agreement             3/3 (1.00)" in out
    assert "Disagreements: 0" in out
    assert "The judge passes." in out


def test_a_judge_error_counts_as_a_disagreement(judging, tmp_path, capsys):
    judging.verdicts["The server found nothing"] = _chat("not json")
    assert judging.main() == 0
    sheet = _sheet(judging, tmp_path)
    _grade(sheet, STATED, MISSING, CONTRADICTED)
    capsys.readouterr()
    assert _compare(judging, sheet) == 0
    out = capsys.readouterr().out
    assert "judge-error                    1             0             0" in out
    assert "reason: The judge's reply isn't JSON." in out


def test_compare_refuses_a_sheet_for_a_different_run(judging, tmp_path, capsys):
    assert judging.main() == 0
    sheet = _sheet(judging, tmp_path)
    _grade(sheet, STATED, MISSING, CONTRADICTED)
    text = sheet.read_text(encoding="utf-8")
    sheet.write_text(re.sub(r'run_sha256 = "[0-9a-f]+"', 'run_sha256 = "0000"', text), encoding="utf-8")
    capsys.readouterr()
    assert _compare(judging, sheet) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "a different run. Nothing was compared." in err


def test_compare_refuses_ungraded_and_misspelled_entries(judging, tmp_path, capsys):
    assert judging.main() == 0
    sheet = _sheet(judging, tmp_path)
    _grade(sheet, "Stated")
    capsys.readouterr()
    assert _compare(judging, sheet) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        "grade 1 ('not-found' fact 1) has the verdict 'Stated': set it to stated, missing or contradicted.",
        "grade 2 ('not-found' fact 2) has the verdict '': set it to stated, missing or contradicted.",
        "grade 3 ('resumption' fact 1) has the verdict '': set it to stated, missing or contradicted.",
        "Nothing was compared.",
    ]


def test_compare_refuses_a_fact_changed_since_grading(judging, tmp_path, capsys):
    assert judging.main() == 0
    sheet = _sheet(judging, tmp_path)
    _grade(sheet, STATED, MISSING, CONTRADICTED)
    judging.golden_path.write_text(GOLDEN.replace('"It may be temporary"', '"It may be lasting"'))
    capsys.readouterr()
    assert _compare(judging, sheet) == 1
    assert capsys.readouterr().err.splitlines() == [
        "grade 2 ('not-found' fact 2) names a key fact the golden set no longer has, so it needs a new "
        "grade.",
        "Nothing was compared.",
    ]


def test_compare_refuses_a_judged_file_without_every_fact(judging, tmp_path, capsys):
    judging.verdicts["A ticket resumes it"] = requests.ConnectionError("refused")
    assert judging.main() == 1
    sheet = _sheet(judging, tmp_path)
    _grade(sheet, STATED, MISSING, CONTRADICTED)
    capsys.readouterr()
    assert _compare(judging, sheet) == 1
    assert capsys.readouterr().err.splitlines() == [
        "grade 3 ('resumption' fact 1) has no verdict in the judged file.",
        "Nothing was compared.",
    ]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["compare", "missing.toml", "missing.jsonl"], "Can't read the grading sheet"),
    ],
)
def test_compare_refuses_files_it_cant_read(judging, capsys, args, message):
    assert main([*args, "--golden", str(judging.golden_path)]) == 1
    assert message in capsys.readouterr().err


def test_compare_refuses_a_file_that_isnt_a_judged_file(judging, tmp_path, capsys):
    sheet = _sheet(judging, tmp_path)
    assert _compare(judging, sheet, judged=judging.run_path) == 1
    assert "isn't a judged file" in capsys.readouterr().err


# --- The bar ---


def _comparison(agreed, total, caught, contradictions):
    """Grades with ``agreed`` of ``total`` agreeing, and ``caught`` of ``contradictions`` contradictions."""
    grades = [Grade("q", i, "f", CONTRADICTED, CONTRADICTED, "r") for i in range(caught)]
    grades += [Grade("q", i, "f", CONTRADICTED, MISSING, "r") for i in range(contradictions - caught)]
    grades += [Grade("q", i, "f", STATED, STATED, "r") for i in range(agreed - caught)]
    grades += [Grade("q", i, "f", STATED, MISSING, "r") for i in range(total - len(grades))]
    comparison = Comparison(tuple(grades))
    assert (comparison.agreed, len(comparison.grades)) == (agreed, total)
    return comparison


def test_high_agreement_with_contradictions_missed_fails():
    comparison = _comparison(27, 30, 3, 6)
    report = format_comparison(comparison)
    assert "agreement             27/30 (0.90)" in report
    assert "contradiction recall  3/6 (0.50)" in report
    assert "The judge fails." in report


def test_both_measures_met_passes():
    comparison = _comparison(22, 25, 5, 6)
    assert comparison.passes
    assert "The judge passes." in format_comparison(comparison)


@pytest.mark.parametrize(
    ("agreed", "total", "caught", "contradictions", "passes"),
    [(17, 20, 4, 5, True), (16, 20, 4, 5, False), (17, 20, 3, 5, False), (20, 20, 5, 5, True)],
)
def test_the_bar_is_inclusive(agreed, total, caught, contradictions, passes):
    assert _comparison(agreed, total, caught, contradictions).passes is passes


def test_no_graded_contradictions_is_not_measurable_and_fails():
    comparison = _comparison(10, 10, 0, 0)
    report = format_comparison(comparison)
    assert "contradiction recall  not measurable: no fact is graded contradicted" in report
    assert "The judge fails." in report


# --- Correctness from hand grades ---


def _grades(judging, sheet_path, run=None):
    return main(["grades", str(sheet_path), run or judging.run_path, "--golden", str(judging.golden_path)])


def _graded_sheet(judging, tmp_path):
    sheet = _sheet(judging, tmp_path)
    _grade(sheet, STATED, MISSING, CONTRADICTED)
    return sheet


def _other_run(tmp_path, answers=None, header=None):
    """A run that isn't the graded one: a different start time, and any answers or header fields replaced."""
    lines = [dict(line) for line in RUN_LINES]
    lines[0] = lines[0] | {"started_at": "2026-12-02T15:17:36+00:00"} | (header or {})
    for line in lines[1:]:
        if line["id"] in (answers or {}):
            line["response"] = line["response"] | {"answer": answers[line["id"]]}
    path = tmp_path / "other.jsonl"
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return str(path)


def test_grades_reports_the_graded_run(judging, tmp_path, capsys):
    sheet = _graded_sheet(judging, tmp_path)
    capsys.readouterr()
    assert _grades(judging, sheet) == 0
    out, err = capsys.readouterr()
    assert out == textwrap.dedent(f"""\
        Answer correctness for {judging.run_path}, answered by llama3.2, from the hand grades in {sheet}
        The run is the one the sheet was written for.

        id          kind              answer      outcome        stated
        not-found   direct            correct     partial        1/2
        resumption  stale-trap        wrong-cite  wrong          0/1
        abstained   direct            abstained   not attempted  -

        correct        0/3 (0.00)
        partial        1/3 (0.33)
        incomplete     0/3 (0.00)
        wrong          1/3 (0.33)
        not attempted  1/3 (0.33)
        judge-error    0, left out of the shares above

        kind              correct       partial       incomplete    wrong         not attempted
        direct            0/2 (0.00)    1/2 (0.50)    0/2 (0.00)    0/2 (0.00)    1/2 (0.50)
        stale-trap        0/1 (0.00)    0/1 (0.00)    0/1 (0.00)    1/1 (1.00)    0/1 (0.00)

        facts  stated 1/3 (0.33), missing 1/3 (0.33), contradicted 1/3 (0.33), judge-error 0/3 (0.00)

        Correct means every key fact is stated, unlike answer scoring's correct, which is about citations.

        Left out 1 out-of-corpus questions, which answer scoring grades.
        """)
    assert err == ""


def test_grades_prints_the_same_table_and_totals_as_the_judge(judging, tmp_path, capsys):
    """The judge's verdicts in the fixture are the hand grades below, so the reports must agree."""
    assert judging.main() == 0
    judged = capsys.readouterr().out.splitlines()
    sheet = _graded_sheet(judging, tmp_path)
    capsys.readouterr()
    assert _grades(judging, sheet) == 0
    graded = capsys.readouterr().out.splitlines()
    tokens = next(number for number, line in enumerate(judged) if line.startswith("judge tokens"))
    del judged[tokens - 1 : tokens + 1]
    assert graded[3:] == judged[2:-2]


def test_grades_needs_no_ollama(judging, tmp_path, capsys):
    sheet = _graded_sheet(judging, tmp_path)
    judging.model_list = requests.ConnectionError("refused")
    assert _grades(judging, sheet) == 0
    assert judging.model_list_calls == 0
    assert judging.asked == []


def test_grades_accepts_another_run_with_the_same_answers(judging, tmp_path, capsys):
    sheet = _graded_sheet(judging, tmp_path)
    other = _other_run(tmp_path)
    capsys.readouterr()
    assert _grades(judging, sheet, other) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[1] == (
        "The run isn't the one the sheet was written for, but every graded answer is the same."
    )
    assert "resumption  stale-trap        wrong-cite  wrong          0/1" in out


def test_a_run_with_or_without_the_retrieval_method_is_read(judging, tmp_path, capsys):
    """A sheet graded on a run from before the method was recorded applies to a run that records it."""
    assert "retrieval_method" not in RUN_LINES[0]
    sheet = _graded_sheet(judging, tmp_path)
    newer = _other_run(tmp_path, header={"retrieval_method": "keyword"})
    capsys.readouterr()
    assert _grades(judging, sheet) == 0
    assert _grades(judging, sheet, newer) == 0
    assert judging.main() == 0
    with open(newer, encoding="utf-8") as source, open(judging.run_path, "w", encoding="utf-8") as run:
        run.write(source.read())
    assert judging.main() == 0


def test_grades_refuses_a_run_whose_answer_changed(judging, tmp_path, capsys):
    sheet = _graded_sheet(judging, tmp_path)
    other = _other_run(tmp_path, {"resumption": "With a session ticket."})
    capsys.readouterr()
    assert _grades(judging, sheet, other) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        "'resumption': the run's answer isn't the answer that was graded.",
        "No correctness was reported.",
    ]


def test_grades_refuses_an_answered_question_without_grades(judging, tmp_path, capsys):
    sheet = _graded_sheet(judging, tmp_path)
    text = sheet.read_text(encoding="utf-8")
    sheet.write_text(text[: text.rindex("[[grade]]")], encoding="utf-8")
    capsys.readouterr()
    assert _grades(judging, sheet) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        "'resumption' fact 1 has no grade in the sheet.",
        "No correctness was reported.",
    ]


def test_grades_refuses_a_fact_changed_since_grading(judging, tmp_path, capsys):
    sheet = _graded_sheet(judging, tmp_path)
    judging.golden_path.write_text(GOLDEN.replace('"It may be temporary"', '"It may be lasting"'))
    capsys.readouterr()
    assert _grades(judging, sheet) == 1
    assert capsys.readouterr().err.splitlines() == [
        "grade 2 ('not-found' fact 2) names a key fact the golden set no longer has, so it needs a new "
        "grade.",
        "No correctness was reported.",
    ]


def test_grades_refuses_ungraded_entries(judging, tmp_path, capsys):
    sheet = _sheet(judging, tmp_path)
    _grade(sheet, STATED, "Missing")
    capsys.readouterr()
    assert _grades(judging, sheet) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        "grade 2 ('not-found' fact 2) has the verdict 'Missing': set it to stated, missing or contradicted.",
        "grade 3 ('resumption' fact 1) has the verdict '': set it to stated, missing or contradicted.",
        "No correctness was reported.",
    ]


def test_grades_refuses_an_entry_for_an_unanswered_question(judging, tmp_path, capsys):
    sheet = _graded_sheet(judging, tmp_path)
    extra = '\n[[grade]]\nid = "abstained"\nfact = 1\nkey_fact = "Anything"\nverdict = "missing"\n'
    sheet.write_text(sheet.read_text(encoding="utf-8") + extra, encoding="utf-8")
    capsys.readouterr()
    assert _grades(judging, sheet) == 1
    assert capsys.readouterr().err.splitlines() == [
        "grade 4 ('abstained' fact 1) isn't a key fact of a question the run answered.",
        "No correctness was reported.",
    ]


def test_grades_refuses_a_fact_graded_twice(judging, tmp_path, capsys):
    sheet = _graded_sheet(judging, tmp_path)
    text = sheet.read_text(encoding="utf-8")
    sheet.write_text(text + text[text.rindex("[[grade]]") - 1 :], encoding="utf-8")
    capsys.readouterr()
    assert _grades(judging, sheet) == 1
    assert capsys.readouterr().err.splitlines() == [
        "grade 4 ('resumption' fact 1) grades a fact that an earlier entry already grades.",
        "No correctness was reported.",
    ]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["missing.toml", "RUN"], "Can't read the grading sheet"),
        (["SHEET", "missing.jsonl"], "Can't read the run file"),
    ],
)
def test_grades_refuses_files_it_cant_read(judging, tmp_path, capsys, args, message):
    sheet = _graded_sheet(judging, tmp_path)
    args = [{"SHEET": str(sheet), "RUN": judging.run_path}.get(arg, str(tmp_path / arg)) for arg in args]
    capsys.readouterr()
    assert main(["grades", *args, "--golden", str(judging.golden_path)]) == 1
    assert message in capsys.readouterr().err


# --- Carrying hand grades over ---


def _carry(judging, earlier, run, tmp_path, name="carried.toml", golden=None):
    output = tmp_path / name
    status = main(
        [
            "sheet",
            run,
            "--from",
            str(earlier),
            "--golden",
            str(golden or judging.golden_path),
            "--output",
            str(output),
        ]
    )
    return status, output


def _verdicts(sheet_path):
    sheet = tomllib.loads(sheet_path.read_text(encoding="utf-8"))
    return {(entry["id"], entry["fact"]): entry["verdict"] for entry in sheet["grade"]}


def test_unchanged_answers_keep_their_grades(judging, tmp_path, capsys):
    earlier = _graded_sheet(judging, tmp_path)
    status, carried = _carry(judging, earlier, _other_run(tmp_path), tmp_path)
    assert status == 0
    assert _verdicts(carried) == {
        ("not-found", 1): STATED,
        ("not-found", 2): MISSING,
        ("resumption", 1): CONTRADICTED,
    }


def test_a_changed_answer_is_left_ungraded(judging, tmp_path, capsys):
    earlier = _graded_sheet(judging, tmp_path)
    run = _other_run(tmp_path, {"resumption": "With a session ticket."})
    status, carried = _carry(judging, earlier, run, tmp_path)
    assert status == 0
    assert _verdicts(carried) == {
        ("not-found", 1): STATED,
        ("not-found", 2): MISSING,
        ("resumption", 1): "",
    }


def test_a_question_answered_for_the_first_time_is_left_ungraded(judging, tmp_path, capsys):
    earlier = _graded_sheet(judging, tmp_path)
    lines = [dict(line) for line in RUN_LINES]
    lines[3] = _run_line("abstained", "direct", "correct", "It holds the body size.")
    run = tmp_path / "answered.jsonl"
    run.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    status, carried = _carry(judging, earlier, str(run), tmp_path)
    assert status == 0
    assert _verdicts(carried)[("abstained", 1)] == ""
    assert _verdicts(carried)[("not-found", 1)] == STATED


def test_a_reworded_fact_is_left_ungraded_and_the_others_kept(judging, tmp_path, capsys):
    earlier = _graded_sheet(judging, tmp_path)
    golden = tmp_path / "reworded.toml"
    golden.write_text(GOLDEN.replace("It may be temporary", "It may or may not be temporary"))
    status, carried = _carry(judging, earlier, judging.run_path, tmp_path, golden=golden)
    assert status == 0
    assert _verdicts(carried) == {
        ("not-found", 1): STATED,
        ("not-found", 2): "",
        ("resumption", 1): CONTRADICTED,
    }


def test_carrying_over_reports_the_counts_and_names_both_sheets(judging, tmp_path, capsys):
    earlier = _graded_sheet(judging, tmp_path)
    run = _other_run(tmp_path, {"resumption": "With a session ticket."})
    capsys.readouterr()
    status, carried = _carry(judging, earlier, run, tmp_path)
    assert status == 0
    assert capsys.readouterr().out == (
        f"Grading sheet with 3 facts saved to {carried}: carried over 2 grades from {earlier}, "
        "and 1 left to grade.\n"
    )
    sheet = tomllib.loads(carried.read_text(encoding="utf-8"))
    assert sheet["run"] == "other.jsonl"
    assert sheet["carried_from"]["sha256"] == _sha256(str(earlier))
    assert sheet["carried_from"]["sheet"].endswith("grades.toml")


def test_an_earlier_sheet_not_fully_graded_is_refused(judging, tmp_path, capsys):
    earlier = _sheet(judging, tmp_path)
    _grade(earlier, STATED)
    capsys.readouterr()
    status, carried = _carry(judging, earlier, _other_run(tmp_path), tmp_path)
    assert status == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines()[:2] == [
        "grade 2 ('not-found' fact 2) has the verdict '': set it to stated, missing or contradicted.",
        "grade 3 ('resumption' fact 1) has the verdict '': set it to stated, missing or contradicted.",
    ]
    assert "fully graded sheet" in err
    assert not carried.exists()


def test_a_sheet_carried_over_from_its_own_grades_reports_the_same(judging, tmp_path, capsys):
    earlier = _graded_sheet(judging, tmp_path)
    capsys.readouterr()
    assert _grades(judging, earlier) == 0
    original = capsys.readouterr().out.splitlines()
    status, carried = _carry(judging, earlier, judging.run_path, tmp_path)
    assert status == 0
    capsys.readouterr()
    assert _grades(judging, carried) == 0
    assert capsys.readouterr().out.splitlines()[1:] == original[1:]


def test_carrying_over_to_a_run_with_no_judged_answers(judging, tmp_path, capsys):
    earlier = _graded_sheet(judging, tmp_path)
    lines = [RUN_LINES[0]] + [
        _run_line(line["id"], line["kind"], "abstained", "The indexed RFCs don't answer this question.")
        for line in RUN_LINES[1:]
    ]
    run = tmp_path / "all-abstained.jsonl"
    run.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    capsys.readouterr()
    status, carried = _carry(judging, earlier, str(run), tmp_path)
    assert status == 0
    assert capsys.readouterr().out == (
        f"Grading sheet with 0 facts saved to {carried}: carried over 0 grades from {earlier}, "
        "and 0 left to grade.\n"
    )
    assert tomllib.loads(carried.read_text(encoding="utf-8"))["grade"] == []
    later = _other_run(tmp_path)
    status, next_sheet = _carry(judging, carried, later, tmp_path, name="next.toml")
    assert status == 0
    assert _verdicts(next_sheet) == {
        ("not-found", 1): "",
        ("not-found", 2): "",
        ("resumption", 1): "",
    }


def test_a_sheet_with_no_facts_to_grade_is_still_a_sheet(judging, tmp_path, capsys):
    text = judge_answers.format_sheet("run.jsonl", "abc", [])
    assert tomllib.loads(text)["grade"] == []


def test_an_earlier_sheet_grading_a_fact_twice_is_refused(judging, tmp_path, capsys):
    earlier = _graded_sheet(judging, tmp_path)
    text = earlier.read_text(encoding="utf-8")
    start = text.index("\n[[grade]]\n")
    first = text[start : text.index("\n[[grade]]\n", start + 1)]
    earlier.write_text(
        text + "\n" + first.replace('verdict = "stated"', 'verdict = "contradicted"'), encoding="utf-8"
    )
    capsys.readouterr()
    status, carried = _carry(judging, earlier, _other_run(tmp_path), tmp_path)
    assert status == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert (
        err.splitlines()[0]
        == "grade 4 ('not-found' fact 1) grades a fact that an earlier entry already grades."
    )
    assert not carried.exists()


# --- Partial questions and their gap fact ---

GAP = "how QUIC resumes a session"
GAP_FACT_TEXT = "The answer says the RFCs don't answer how QUIC resumes a session"
PARTIAL_GOLDEN = """
[[question]]
id       = "partial-resume"
kind     = "partial"
question = "How is a session resumed in TLS, and in QUIC?"
expected = [{ rfc = 9846, section = "2.2", quote = "A ticket can resume a session." }]
key_facts = [
    { fact = "A ticket resumes it", rfc = 9846, section = "2.2", quote = "A ticket can resume a session." },
]
gap = "how QUIC resumes a session"
"""
PARTIAL_ANSWER = "With a ticket. The RFCs don't say how QUIC does it."


@pytest.fixture
def partial(judging):
    """The judging fixture, with a partial question added to its golden set and its run."""
    judging.golden_path.write_text(GOLDEN + PARTIAL_GOLDEN)
    line = _run_line("partial-resume", "partial", "correct", PARTIAL_ANSWER)
    with open(judging.run_path, "a", encoding="utf-8") as file:
        file.write(json.dumps(line) + "\n")
    judging.verdicts = judging.verdicts | {"A ticket resumes it": STATED, GAP_FACT_TEXT: STATED}
    return judging


def test_a_gap_request_has_no_quote_and_says_what_the_verdicts_mean(chat):
    judge_fact("How is a session resumed?", "With a ticket.", GapFact(GAP), SETTINGS)
    [(_, body, _)] = chat.requests
    system, user = body["messages"]
    assert system == {"role": "system", "content": JUDGE_SYSTEM_PROMPT}
    assert user["content"] == (
        "Question: How is a session resumed?\n\nAnswer: With a ticket.\n\n"
        f"Key fact: {GAP_FACT_TEXT}\n\n"
        f"This fact is about a part of the question that no RFC answers: {GAP}. It has no RFC wording. "
        "For this fact, the verdicts mean:\n"
        "- stated: the answer says it can't answer that part from the RFCs or passages.\n"
        "- missing: the answer leaves that part out without saying so.\n"
        "- contradicted: the answer answers that part anyway, whether or not what it says is true."
    )
    assert "RFC wording (" not in user["content"]


def test_the_judge_is_asked_about_the_gap_fact_last(partial, capsys):
    assert partial.main() == 0
    assert partial.asked == [
        "The server found nothing",
        "It may be temporary",
        "A ticket resumes it",
        "A ticket resumes it",
        GAP_FACT_TEXT,
    ]
    record = partial.lines()[-1]
    assert record["id"] == "partial-resume"
    assert [fact["fact"] for fact in record["facts"]] == ["A ticket resumes it", GAP_FACT_TEXT]
    assert "partial-resume  partial           correct     correct        2/2" in capsys.readouterr().out


def test_a_sheet_grades_the_gap_fact_last_and_explains_it(partial, tmp_path, capsys):
    output = _sheet(partial, tmp_path)
    assert capsys.readouterr().out == f"Grading sheet with 5 facts to grade saved to {output}\n"
    text = output.read_text(encoding="utf-8")
    entries = [e for e in tomllib.loads(text)["grade"] if e["id"] == "partial-resume"]
    assert [(e["fact"], e["key_fact"], e["verdict"]) for e in entries] == [
        (1, "A ticket resumes it", ""),
        (2, GAP_FACT_TEXT, ""),
    ]
    assert "# A partial question's last fact is its gap fact, \"The answer says the RFCs don't answer" in text
    assert "the answer answers that part anyway, whether or not what it says is true." in text


def test_grades_refuses_an_ungraded_gap_fact(partial, tmp_path, capsys):
    sheet = _sheet(partial, tmp_path)
    _grade(sheet, STATED, MISSING, CONTRADICTED, STATED)
    capsys.readouterr()
    assert _grades(partial, sheet) == 1
    assert capsys.readouterr().err.splitlines() == [
        "grade 5 ('partial-resume' fact 2) has the verdict '': set it to stated, missing or contradicted.",
        "No correctness was reported.",
    ]


@pytest.mark.parametrize(
    ("gap_verdict", "outcome"),
    [(STATED, "correct"), (CONTRADICTED, "wrong"), (MISSING, "partial")],
)
def test_the_gap_fact_counts_in_the_outcome_and_the_fact_totals(
    partial, tmp_path, capsys, gap_verdict, outcome
):
    sheet = _sheet(partial, tmp_path)
    _grade(sheet, STATED, MISSING, CONTRADICTED, STATED, gap_verdict)
    capsys.readouterr()
    assert _grades(partial, sheet) == 0
    out = capsys.readouterr().out
    stated = 2 if gap_verdict == STATED else 1
    assert f"partial-resume  partial           correct     {outcome:<13}  {stated}/2" in out
    assert "partial           " in out.split("kind              correct")[1]
    assert "/5 (" in out.split("facts  stated ")[1]


def test_a_gap_facts_grade_carries_over_with_its_answer(partial, tmp_path, capsys):
    earlier = _sheet(partial, tmp_path)
    _grade(earlier, STATED, MISSING, CONTRADICTED, STATED, CONTRADICTED)
    run = _other_run(tmp_path)
    with open(run, "a", encoding="utf-8") as file:
        file.write(json.dumps(_run_line("partial-resume", "partial", "correct", PARTIAL_ANSWER)) + "\n")
    status, carried = _carry(partial, earlier, run, tmp_path)
    assert status == 0
    assert _verdicts(carried)[("partial-resume", 2)] == CONTRADICTED


# --- Hosted judges ---

HOSTED_KEY = "sk-test-NEVER-SHOWN"


class HostedResponse(FakeResponse):
    headers: ClassVar[dict[str, str]] = {}


def _hosted_reply(content, version="mistral-large-4-0", usage=None):
    body = {"model": version, "choices": [{"message": {"content": content}}]}
    if usage is not None:
        body["usage"] = usage
    return HostedResponse(body=body)


@pytest.fixture
def hosted(judging, monkeypatch):
    """``judging`` with a hosted provider in place of Ollama's chat. ``hosted.version`` is the model the
    provider reports, ``hosted.check`` the reply to the check request, and ``hosted.bodies`` each request's
    body. The facts' verdicts come from ``judging.verdicts`` as for Ollama."""
    monkeypatch.setenv("MISTRAL_API_KEY", HOSTED_KEY)
    monkeypatch.setenv("DEEPSEEK_API_KEY", HOSTED_KEY)
    monkeypatch.delenv("RFC_QA_MISTRAL_BASE_URL", raising=False)
    monkeypatch.delenv("RFC_QA_DEEPSEEK_BASE_URL", raising=False)

    class Hosted:
        version = "mistral-large-4-0"
        check: ClassVar[object] = None
        bodies: ClassVar[list[dict[str, object]]] = []
        urls: ClassVar[list[str]] = []
        default_output = judging.default_output.replace("judge-14b", "mistral-large-4-0")

        @classmethod
        def main(cls, *extra, provider="mistral", model="mistral-large-4-0"):
            args = ["--judge-provider", provider] if provider else []
            return judging.main(*args, *extra, model=model)

    Hosted.bodies, Hosted.urls = [], []

    def fake_post(url, headers, body, timeout):
        assert headers["Authorization"] == f"Bearer {HOSTED_KEY}"
        Hosted.bodies.append(body)
        Hosted.urls.append(url)
        fact = body["messages"][-1]["content"].split("Key fact: ")[1].split("\n")[0]
        if fact == judge_answers.CHECK_FACT.fact:
            return Hosted.check or _hosted_reply(_reply(STATED), Hosted.version)
        judging.asked.append(fact)
        verdict = judging.verdicts[fact]
        if isinstance(verdict, Exception):
            raise verdict
        if isinstance(verdict, FakeResponse):
            return verdict
        return _hosted_reply(_reply(verdict, f"Judged {fact.lower()}."), Hosted.version)

    monkeypatch.setattr(hosted_judge, "_post", fake_post)
    monkeypatch.setattr(hosted_judge, "_sleep", lambda seconds: None)
    return Hosted


def test_a_hosted_judge_judges_the_run(judging, hosted, capsys):
    assert hosted.main() == 0
    out, err = capsys.readouterr()
    assert out.startswith(
        f"Answer correctness for {judging.run_path}, answered by llama3.2, "
        "judged by mistral mistral-large-4-0 (mistral-large-4-0)\n"
    )
    assert "not-found   direct            correct     partial        1/2" in out
    assert err == ""
    assert judging.asked == ["The server found nothing", "It may be temporary", "A ticket resumes it"]
    assert judging.model_list_calls == 0
    assert hosted.urls[0] == "https://api.mistral.ai/v1/chat/completions"
    assert len(hosted.urls) == 4


def test_hosted_judge_recorded(judging, hosted):
    hosted.version = "mistral-large-4-0-2610"
    assert hosted.main() == 0
    header = judging.lines(hosted.default_output)[0]
    assert {key: header[key] for key in header if key.startswith("judge_")} == {
        "judge_provider": "mistral",
        "judge_model": "mistral-large-4-0",
        "judge_model_version": "mistral-large-4-0-2610",
        "judge_model_digest": None,
        "judge_base_url": "https://api.mistral.ai/v1",
        "judge_reply_format": "json_schema",
    }
    assert "ollama_base_url" not in header


def test_a_hosted_judges_token_counts_are_recorded(judging, hosted, capsys):
    usage = {"prompt_tokens": 1900, "completion_tokens": 60, "total_tokens": 1960}
    judging.verdicts["The server found nothing"] = _hosted_reply(_reply(STATED), usage=usage)
    assert hosted.main() == 0
    fact = judging.lines(hosted.default_output)[1]["facts"][0]
    assert (fact["input_tokens"], fact["output_tokens"]) == (1900, 60)
    assert "judge tokens  input 1,900, output 60, from 1 of 3 facts: 2 didn't report both" in (
        capsys.readouterr().out
    )


def test_same_request_as_an_ollama_judge(judging, hosted):
    assert hosted.main() == 0
    question = {q.id: q for q in load_golden_set(str(judging.golden_path))}["not-found"]
    answer = RUN_LINES[1]["response"]["answer"]
    assert hosted.bodies[1]["messages"] == judge_answers.build_messages(
        question.question, answer, question.graded_facts()[0]
    )


def test_provider_without_json_schema(judging, hosted):
    assert hosted.main(provider="deepseek", model="deepseek-v4-pro") == 0
    body = hosted.bodies[1]
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0]["content"] == JUDGE_SYSTEM_PROMPT
    assert body["messages"][1] == {"role": "system", "content": hosted_judge.FORMAT_LINE}
    output = judging.default_output.replace("judge-14b", "deepseek-v4-pro")
    assert judging.lines(output)[0]["judge_reply_format"] == "json_object+format-line"


def test_judge_model_named_without_a_provider(judging, hosted, monkeypatch, capsys):
    monkeypatch.setattr(judge_answers, "DEFAULT_JUDGE", judge_answers.Judge("mistral", "m", "v"))
    assert hosted.main(provider=None, model="judge:14b") == 0
    assert judging.lines()[0]["judge_provider"] == "ollama"
    assert hosted.bodies == []


def test_provider_named_without_a_model(judging, hosted, capsys):
    assert hosted.main(model=None) == 1
    assert (
        capsys.readouterr().err
        == "--judge-provider needs --judge-model to name the model. Nothing was judged.\n"
    )
    assert (hosted.bodies, judging.asked) == ([], [])


def test_a_provider_that_isnt_offered_is_refused(judging, hosted, capsys):
    assert hosted.main(provider="openrouter") == 1
    assert "The providers are ollama, mistral, qwen, deepseek." in capsys.readouterr().err
    assert hosted.bodies == []


def test_a_hosted_key_not_set_stops_before_any_call(judging, hosted, monkeypatch, capsys):
    monkeypatch.delenv("MISTRAL_API_KEY")
    assert hosted.main() == 1
    assert capsys.readouterr().err == "Set MISTRAL_API_KEY to your mistral API key.\n"
    assert hosted.bodies == []
    assert not os.path.exists(hosted.default_output)


@pytest.mark.parametrize(
    ("check", "message"),
    [
        (
            HostedResponse(401, {"message": "Unauthorized"}),
            "mistral refused access with the key in MISTRAL_API_KEY (HTTP 401): Unauthorized",
        ),
        (
            HostedResponse(404, {"error": {"message": "No such model."}}),
            "mistral doesn't have the model 'mistral-large-4-0' (HTTP 404): No such model.",
        ),
        (
            _hosted_reply("   "),
            "The mistral judge 'mistral-large-4-0' didn't reply with a verdict to the check request: "
            "The judge's reply isn't JSON. Its reply:",
        ),
    ],
    ids=["key rejected", "model unknown", "check reply isn't a verdict"],
)
def test_a_failed_check_writes_no_judged_file(judging, hosted, capsys, check, message):
    hosted.check = check
    assert hosted.main() == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith(message)
    assert judging.asked == []
    assert not os.path.exists(hosted.default_output)


def test_a_check_reply_that_repeats_the_key_has_it_taken_out(judging, hosted, capsys):
    hosted.check = _hosted_reply(f"Your key is {HOSTED_KEY}.")
    assert hosted.main() == 1
    err = capsys.readouterr().err
    assert HOSTED_KEY not in err
    assert err.endswith("Its reply: Your key is ***.\n")


@pytest.mark.parametrize(
    ("header", "other"),
    [({"judge_provider": "ollama"}, "ollama"), ({"judge_model": "mistral-large-4-0"}, "ollama")],
    ids=["another provider", "a file from before providers"],
)
def test_another_providers_default_judged_file_isnt_replaced(judging, hosted, capsys, header, other):
    os.makedirs(os.path.dirname(hosted.default_output), exist_ok=True)
    with open(hosted.default_output, "w", encoding="utf-8") as file:
        file.write(json.dumps(header) + "\n")
    assert hosted.main() == 1
    assert capsys.readouterr().err == (
        f"{hosted.default_output} holds the {other} judge's verdicts, so it isn't replaced. Name another "
        "file with --output. Nothing was judged.\n"
    )
    assert hosted.bodies == []
    assert judging.lines(hosted.default_output) == [header]


def test_the_same_providers_default_judged_file_is_replaced(judging, hosted):
    os.makedirs(os.path.dirname(hosted.default_output), exist_ok=True)
    with open(hosted.default_output, "w", encoding="utf-8") as file:
        file.write(json.dumps({"judge_provider": "mistral"}) + "\n")
    assert hosted.main() == 0
    assert judging.lines(hosted.default_output)[0]["judge_model_version"] == "mistral-large-4-0"


def test_a_judged_file_named_with_output_is_replaced(judging, hosted, tmp_path):
    output = tmp_path / "named.jsonl"
    output.write_text(json.dumps({"judge_provider": "ollama"}) + "\n")
    assert hosted.main("--output", str(output)) == 0
    assert judging.lines(str(output))[0]["judge_provider"] == "mistral"


def test_a_hosted_judge_that_stops_answering_keeps_the_questions_judged(judging, hosted, capsys):
    judging.verdicts["A ticket resumes it"] = requests.ConnectionError("reset")
    assert hosted.main() == 1
    err = capsys.readouterr().err
    assert err.startswith("Stopped at question 'resumption': mistral didn't answer after 4 tries.")
    assert [line["id"] for line in judging.lines(hosted.default_output)[1:]] == ["not-found"]


def test_key_kept_out_of_the_output(judging, hosted, capsys, caplog):
    caplog.set_level("DEBUG")
    judging.verdicts["It may be temporary"] = HostedResponse(429, {"error": f"Slow down, {HOSTED_KEY}."})
    assert hosted.main("-v", "-v") == 1
    out, err = capsys.readouterr()
    with open(hosted.default_output, encoding="utf-8") as file:
        judged = file.read()
    for text in (out, err, caplog.text, judged):
        assert HOSTED_KEY not in text
    assert "Asking mistral judge" in caplog.text
    assert "Slow down, ***." in err


def test_the_default_judge_is_used_without_flags(judging, hosted, monkeypatch, capsys):
    monkeypatch.setattr(
        judge_answers,
        "DEFAULT_JUDGE",
        judge_answers.Judge("mistral", "mistral-large-4-0", "mistral-large-4-0"),
    )
    assert hosted.main(provider=None, model=None) == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert "judged by mistral mistral-large-4-0 (mistral-large-4-0)" in out


def test_provider_updated_the_model(judging, hosted, monkeypatch, capsys):
    monkeypatch.setattr(
        judge_answers,
        "DEFAULT_JUDGE",
        judge_answers.Judge("mistral", "mistral-large-4-0", "mistral-large-4-0"),
    )
    hosted.version = "mistral-large-4-1"
    assert hosted.main(provider=None, model=None) == 0
    assert capsys.readouterr().err == (
        "The default judge's version changed from mistral-large-4-0 to mistral-large-4-1, so its verdicts "
        "aren't calibrated. Judging goes on.\n"
    )
    assert judging.lines(hosted.default_output)[0]["judge_model_version"] == "mistral-large-4-1"


def test_compare_names_a_hosted_judge_by_its_version(judging, hosted, tmp_path, capsys):
    assert hosted.main() == 0
    sheet = _sheet(judging, tmp_path)
    _grade(sheet, STATED, MISSING, CONTRADICTED)
    capsys.readouterr()
    assert _compare(judging, sheet, hosted.default_output) == 0
    assert capsys.readouterr().out.startswith(
        f"Judge mistral mistral-large-4-0 (mistral-large-4-0) against the hand grades in {sheet}, for 3 facts"
    )


def test_judged_file_from_before_hosted_judges(judging, tmp_path, capsys):
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    committed = os.path.join(root, "eval", "calibration", "answers-20261128T144235Z.judged-qwen2.5-14b.jsonl")
    header, _ = judge_answers.read_judged(committed)
    assert "judge_provider" not in header
    assert judging.main() == 0
    lines = judging.lines()
    del lines[0]["judge_provider"]
    with open(judging.default_output, "w", encoding="utf-8") as file:
        file.writelines(json.dumps(line) + "\n" for line in lines)
    sheet = _sheet(judging, tmp_path)
    _grade(sheet, STATED, MISSING, CONTRADICTED)
    capsys.readouterr()
    assert _compare(judging, sheet) == 0
    assert capsys.readouterr().out.startswith(
        f"Judge judge:14b (7cdf5a0187d5) against the hand grades in {sheet}"
    )


# --- Runs answered by a hosted candidate (compare-cloud-models task 3.2) ---

V040_RUN = os.path.join(score_retrieval.ROOT, "eval/baselines/v0.4.0/answers-20261209T013830Z.jsonl")


@pytest.mark.parametrize(
    ("header", "provider", "label"),
    [
        ({"model": "llama3.2"}, "ollama", "llama3.2"),
        ({"model": "llama3.2", "answer_provider": "ollama"}, "ollama", "llama3.2"),
        ({"model": "gpt-test", "answer_provider": "openai"}, "openai", "openai:gpt-test"),
    ],
)
def test_a_run_without_a_provider_is_an_ollama_run(header, provider, label):
    assert score_answers.answer_provider(header) == provider
    assert score_answers.answer_model_label(header) == label


def test_the_committed_v040_rescore_run_is_read_as_an_ollama_run():
    with open(V040_RUN, encoding="utf-8") as file:
        header = json.loads(file.readline())
    assert "answer_provider" not in header
    assert score_answers.answer_provider(header) == "ollama"
    assert score_answers.answer_model_label(header) == "llama3.2"


def test_a_hosted_run_is_named_by_its_provider(judging, tmp_path, capsys):
    sheet = _graded_sheet(judging, tmp_path)
    hosted = {"model": "gpt-test", "model_digest": None, "answer_provider": "openai"}
    run = _other_run(tmp_path, header=hosted)
    capsys.readouterr()
    assert _grades(judging, sheet, run) == 0
    assert "answered by openai:gpt-test," in capsys.readouterr().out.splitlines()[0]


def test_a_hosted_runs_provider_and_version_are_in_the_judged_file(judging, capsys):
    with open(judging.run_path, encoding="utf-8") as file:
        header, *rest = file.readlines()
    hosted = {
        **json.loads(header),
        "model": "gpt-test",
        "model_digest": None,
        "answer_provider": "openai",
        "answer_model_version": "gpt-test-2026-12-01",
    }
    with open(judging.run_path, "w", encoding="utf-8") as file:
        file.write(json.dumps(hosted) + "\n" + "".join(rest))
    assert judging.main() == 0
    assert "answered by openai:gpt-test," in capsys.readouterr().out.splitlines()[0]
    judged = judging.lines()[0]
    assert (judged["run_model"], judged["run_model_digest"]) == ("gpt-test", None)
    assert (judged["run_answer_provider"], judged["run_answer_model_version"]) == (
        "openai",
        "gpt-test-2026-12-01",
    )


# --- Sheets for named questions (compare-cloud-models task 4.1) ---


def _limited_sheet(judging, tmp_path, *ids, name="limited.toml"):
    output = tmp_path / name
    named = [arg for question_id in ids for arg in ("--question", question_id)]
    code = main(
        ["sheet", judging.run_path, "--golden", str(judging.golden_path), "--output", str(output), *named]
    )
    return code, output


def test_a_sheet_for_named_questions_holds_only_their_entries(judging, tmp_path, capsys):
    code, output = _limited_sheet(judging, tmp_path, "resumption")
    assert code == 0
    assert capsys.readouterr().out == f"Grading sheet with 1 facts to grade saved to {output}\n"
    sheet = tomllib.loads(output.read_text(encoding="utf-8"))
    assert sheet["questions"] == ["resumption"]
    assert sheet["run_sha256"] == _sha256(judging.run_path)
    assert [(entry["id"], entry["fact"]) for entry in sheet["grade"]] == [("resumption", 1)]


def test_a_sheet_for_two_named_questions_keeps_the_runs_order(judging, tmp_path, capsys):
    code, output = _limited_sheet(judging, tmp_path, "resumption", "not-found", "resumption")
    assert code == 0
    sheet = tomllib.loads(output.read_text(encoding="utf-8"))
    assert sheet["questions"] == ["resumption", "not-found"]
    assert [(entry["id"], entry["fact"]) for entry in sheet["grade"]] == [
        ("not-found", 1),
        ("not-found", 2),
        ("resumption", 1),
    ]


@pytest.mark.parametrize(
    ("question_id", "message"),
    [
        ("no-such-question", "Question 'no-such-question' isn't in the golden set."),
        ("abstained", "Question 'abstained' wasn't answered in the run, so it has no facts to grade."),
        ("quic", "Question 'quic' wasn't answered in the run, so it has no facts to grade."),
    ],
)
def test_a_named_question_with_no_facts_to_grade_writes_no_sheet(
    judging, tmp_path, capsys, question_id, message
):
    code, output = _limited_sheet(judging, tmp_path, "not-found", question_id)
    assert code == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [message, "No sheet was written."]
    assert not output.exists()


def test_a_named_question_not_in_the_run_writes_no_sheet(judging, tmp_path, capsys):
    lines = [line for line in RUN_LINES if line.get("id") != "resumption"]
    with open(judging.run_path, "w", encoding="utf-8") as file:
        file.write("".join(json.dumps(line) + "\n" for line in lines))
    code, output = _limited_sheet(judging, tmp_path, "resumption")
    assert code == 1
    assert capsys.readouterr().err.splitlines() == [
        "Question 'resumption' isn't in the run.",
        "No sheet was written.",
    ]
    assert not output.exists()


def test_grades_and_compare_refuse_a_limited_sheet(judging, tmp_path, capsys):
    assert judging.main() == 0
    _, sheet = _limited_sheet(judging, tmp_path, "resumption")
    _grade(sheet, CONTRADICTED)
    capsys.readouterr()
    assert _grades(judging, sheet) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        f"{str(sheet)!r} grades only the questions ['resumption'], but every fact of the run needs a grade "
        "here. No correctness was reported."
    ]
    assert _compare(judging, sheet) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.endswith("Nothing was compared.\n")


# --- A hand-check sheet of a judged file's contradicted facts (record-baseline-v0-5-0 task 2.1) ---


def _contradicted_sheet(judging, tmp_path, *extra):
    output = tmp_path / "contradicted.grades.toml"
    code = main(
        [
            "sheet",
            judging.run_path,
            "--golden",
            str(judging.golden_path),
            "--output",
            str(output),
            "--contradicted",
            judging.default_output,
            *extra,
        ]
    )
    return code, output


def test_a_contradicted_sheet_holds_only_the_judges_contradicted_facts(judging, tmp_path, capsys):
    judging.verdicts["It may be temporary"] = CONTRADICTED
    assert judging.main() == 0
    capsys.readouterr()
    code, output = _contradicted_sheet(judging, tmp_path)
    assert code == 0
    assert capsys.readouterr().out == f"Grading sheet with 2 facts to grade saved to {output}\n"
    sheet = tomllib.loads(output.read_text(encoding="utf-8"))
    assert sheet["run_sha256"] == _sha256(judging.run_path)
    assert sheet["contradicted_in"] == judging.default_output
    assert sheet["judged_sha256"] == _sha256(judging.default_output)
    assert "questions" not in sheet
    entries = [(entry["id"], entry["fact"], entry["key_fact"], entry["verdict"]) for entry in sheet["grade"]]
    assert entries == [
        ("not-found", 2, "It may be temporary", ""),
        ("resumption", 1, "A ticket resumes it", ""),
    ]


def test_a_contradicted_gap_fact_is_on_the_sheet(partial, tmp_path, capsys):
    partial.verdicts = partial.verdicts | {"A ticket resumes it": STATED, GAP_FACT_TEXT: CONTRADICTED}
    assert partial.main() == 0
    capsys.readouterr()
    code, output = _contradicted_sheet(partial, tmp_path)
    assert code == 0
    sheet = tomllib.loads(output.read_text(encoding="utf-8"))
    assert [(entry["id"], entry["fact"], entry["key_fact"]) for entry in sheet["grade"]] == [
        ("partial-resume", 2, GAP_FACT_TEXT)
    ]


def test_a_contradicted_sheet_defaults_next_to_the_run(judging, capsys):
    assert judging.main() == 0
    capsys.readouterr()
    args = ["sheet", judging.run_path, "--golden", str(judging.golden_path)]
    assert main([*args, "--contradicted", judging.default_output]) == 0
    expected = os.path.abspath(judging.run_path).removesuffix(".jsonl") + ".contradicted.grades.toml"
    assert capsys.readouterr().out == f"Grading sheet with 1 facts to grade saved to {expected}\n"


def test_a_judged_file_of_another_run_writes_no_contradicted_sheet(judging, tmp_path, capsys):
    assert judging.main() == 0
    with open(judging.run_path, "a", encoding="utf-8") as file:
        file.write("\n")
    capsys.readouterr()
    code, output = _contradicted_sheet(judging, tmp_path)
    assert code == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        f"{judging.default_output!r} judged another run: its run SHA-256 isn't this run file's.",
        "No sheet was written.",
    ]
    assert not output.exists()


def test_a_contradicted_fact_the_golden_set_changed_writes_no_sheet(judging, tmp_path, capsys):
    assert judging.main() == 0
    golden = judging.golden_path.read_text(encoding="utf-8")
    judging.golden_path.write_text(golden.replace("A ticket resumes it", "A PSK resumes it"))
    capsys.readouterr()
    code, output = _contradicted_sheet(judging, tmp_path)
    assert code == 1
    assert capsys.readouterr().err.splitlines() == [
        "'resumption' fact 1, 'A ticket resumes it', isn't that fact in the golden set any longer.",
        "No sheet was written.",
    ]
    assert not output.exists()


def test_nothing_contradicted_writes_no_sheet(judging, tmp_path, capsys):
    judging.verdicts["A ticket resumes it"] = MISSING
    assert judging.main() == 0
    capsys.readouterr()
    code, output = _contradicted_sheet(judging, tmp_path)
    assert code == 0
    out, err = capsys.readouterr()
    assert out == (
        f"{judging.default_output} graded no fact contradicted, so there is nothing to check. "
        "No sheet was written.\n"
    )
    assert err == ""
    assert not output.exists()


def test_contradicted_and_question_cant_be_combined(judging, tmp_path, capsys):
    assert judging.main() == 0
    capsys.readouterr()
    code, output = _contradicted_sheet(judging, tmp_path, "--question", "resumption")
    assert code == 1
    err = capsys.readouterr().err
    assert err == "--contradicted and --question can't be combined. No sheet was written.\n"
    assert not output.exists()


def test_grades_and_compare_refuse_a_contradicted_sheet(judging, tmp_path, capsys):
    assert judging.main() == 0
    _, sheet = _contradicted_sheet(judging, tmp_path)
    _grade(sheet, MISSING)
    capsys.readouterr()
    assert _grades(judging, sheet) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == [
        f"{str(sheet)!r} grades only the facts that {judging.default_output!r} graded contradicted, but "
        "every fact of the run needs a grade here. No correctness was reported."
    ]
    assert _compare(judging, sheet) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.endswith("Nothing was compared.\n")
