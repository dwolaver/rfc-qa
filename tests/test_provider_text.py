"""A provider's message as it's shown: short, and without the question while one is being redacted."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from rfc_qa import embedding
from rfc_qa.errors import ModelUnavailableError
from rfc_qa.generation import answer_generator
from rfc_qa.provider_text import MESSAGE_LIMIT, PLACEHOLDER, provider_text, redacting
from tests.conftest import TEST_SERVICE

QUESTION = '  What is\n a "SYN" in TCP\'s café?  '
TRIMMED = QUESTION.strip()
COLLAPSED = " ".join(QUESTION.split())


@pytest.mark.parametrize(
    "quoted",
    [
        QUESTION,
        TRIMMED,
        COLLAPSED,
        json.dumps(QUESTION),
        json.dumps(QUESTION, ensure_ascii=False),
        json.dumps(TRIMMED),
        json.dumps(COLLAPSED),
        json.dumps(COLLAPSED, ensure_ascii=False),
    ],
    ids=["as sent", "trimmed", "collapsed", "json", "json utf-8", "json trimmed", "json collapsed", "both"],
)
def test_each_form_of_a_quote_is_replaced(quoted):
    with redacting(QUESTION):
        shown = provider_text(f"can't take {quoted} as input")
    assert "SYN" not in shown
    assert "caf" not in shown
    assert PLACEHOLDER in shown
    assert shown.startswith("can't take")
    assert shown.endswith("as input")


def test_a_question_in_the_text_sent_to_embed_is_replaced():
    with redacting("What is a SYN?"):
        assert provider_text("failed: search_query: What is a SYN?") == f"failed: search_query: {PLACEHOLDER}"


def test_a_quote_across_the_cut_from_the_scenario():
    question = "secretword " * 20
    with redacting(question):
        shown = provider_text("x" * (MESSAGE_LIMIT - 20) + " " + question)
    assert "secret" not in shown
    assert len(shown) <= MESSAGE_LIMIT


def test_a_short_question_from_the_scenario():
    with redacting("TCP"):
        assert provider_text("TCP and TCPIP, not xTCP.") == f"{PLACEHOLDER} and TCPIP, not xTCP."


def test_a_question_that_is_the_placeholders_word_is_replaced_once():
    with redacting("question"):
        assert provider_text("a question") == f"a {PLACEHOLDER}"


def test_a_spent_budget_from_the_scenario():
    message = "You have reached your specified workspace API usage limits."
    with redacting("What is a SYN?"):
        assert provider_text(message) == message


def test_a_question_thats_a_pattern_is_only_text():
    with redacting("What (.*) is [a-z]+?"):
        assert provider_text("anything else") == "anything else"
        assert provider_text("said What (.*) is [a-z]+? twice") == f"said {PLACEHOLDER} twice"


def test_outside_the_server_only_the_whitespace_and_the_cut_apply():
    assert provider_text("What  is\na SYN?") == "What is a SYN?"
    assert provider_text("y" * 1000) == "y" * MESSAGE_LIMIT == "y" * 300


@pytest.mark.parametrize("question", [None, "", " \n"])
def test_nothing_to_redact(question):
    with redacting(question):
        assert provider_text("a message") == "a message"


def test_redacting_ends_with_its_block():
    with redacting("SYN"):
        pass
    assert provider_text("SYN") == "SYN"


def test_concurrent_questions_each_redact_only_their_own_text():
    both = threading.Barrier(2, timeout=5)

    def work(question: str) -> str:
        with redacting(question):
            both.wait()
            shown = provider_text("alpha question and beta question")
            both.wait()
        return shown

    with ThreadPoolExecutor(2) as pool:
        alpha, beta = pool.map(work, ["alpha question", "beta question"])
    assert alpha == f"{PLACEHOLDER} and beta question"
    assert beta == f"alpha question and {PLACEHOLDER}"


@pytest.mark.parametrize("endpoint", ["tags", "embed"])
def test_ollamas_embedding_errors(monkeypatch, endpoint):
    failure = (500, {"error": "broke on What is a SYN? " + "z" * 1000})
    monkeypatch.setattr(embedding, "_get_json", lambda url, timeout: failure)
    monkeypatch.setattr(embedding, "_post_json", lambda url, body, timeout: failure)
    calls = {
        "tags": lambda: embedding.model_digest(TEST_SERVICE, "m"),
        "embed": lambda: embedding.embed(TEST_SERVICE, "m", ["What is a SYN?"], 2048),
    }
    with redacting("What is a SYN?"), pytest.raises(ModelUnavailableError) as raised:
        calls[endpoint]()
    assert "SYN" not in str(raised.value)
    assert PLACEHOLDER in str(raised.value)
    assert str(raised.value).count("z") < MESSAGE_LIMIT


class _Response:
    status_code = 500

    def __init__(self, body: object) -> None:
        self.body = body
        self.text = body if isinstance(body, str) else json.dumps(body)

    def json(self) -> object:
        if isinstance(self.body, str):
            raise ValueError("not JSON")
        return self.body


QUOTE = 'broke on What is a "SYN"? ' + "z" * 1000


@pytest.mark.parametrize(
    "body",
    [QUOTE, {"error": QUOTE}, {"error": {"message": QUOTE}}],
    ids=["text", "error", "an object as the error"],
)
def test_ollamas_chat_errors(monkeypatch, body):
    monkeypatch.setattr(answer_generator, "_post_chat", lambda url, request, timeout: _Response(body))
    model = answer_generator.OllamaModel(
        answer_generator.ModelSettings(
            base_url="http://ollama.test",
            model="m",
            timeout_seconds=5,
            num_ctx=8192,
            max_answer_tokens=512,
        )
    )
    with redacting('What is a "SYN"?'), pytest.raises(ModelUnavailableError) as raised:
        model.answer_plain('What is a "SYN"?', 64)
    assert "SYN" not in str(raised.value)
    assert PLACEHOLDER in str(raised.value)
    assert str(raised.value).count("z") < MESSAGE_LIMIT
