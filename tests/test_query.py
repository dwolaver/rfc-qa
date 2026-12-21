import json
import logging
import os
import re
import sqlite3
from typing import ClassVar

import pytest

from rfc_qa import embedding, paths, query
from rfc_qa.chunk import Chunk
from rfc_qa.errors import (
    ConfigError,
    DownloadError,
    IndexUnavailableError,
    ModelResponseError,
    ModelUnavailableError,
)
from rfc_qa.generation import answer_generator
from rfc_qa.query import QueryErrorCode, QueryResponse, Timings, load_query_config, main, passage_tokens
from rfc_qa.query import query as run_query
from rfc_qa.retrieval import retriever
from tests.conftest import build_vector_index, split_stderr, write_toml
from tests.fake_providers import AsyncFake

# Ollama answers, so that most tests need no key. The Anthropic tests set the provider themselves.
CONFIG = {
    "retrieval": {"limit": 3},
    "ollama": {"base_url": "http://localhost:11434", "timeout_seconds": 120},
    "llm": {
        "provider": "ollama",
        "max_answer_tokens": 512,
        "anthropic": {
            "model": "claude-haiku-5-5",
            "effort": "low",
            "timeout_seconds": 15,
            "deadline_seconds": 30,
            "chars_per_token": 1.0,
            "max_prompt_tokens": 100000,
        },
        "ollama": {
            "model": "llama3.2",
            "num_ctx": 8192,
            # 1,760 characters at 1.6 per token: 1,100 tokens a passage.
            "chars_per_token": 1.6,
        },
    },
}
CHUNKS = [
    Chunk(
        "rfc9110-s15.5.5-p0",
        9110,
        "HTTP Semantics",
        "http",
        "15.5.5",
        "404 Not Found",
        "The 404 status code indicates the server did not find the resource.",
    ),
    Chunk(
        "rfc9293-s3.5-p0",
        9293,
        "TCP",
        "tcp",
        "3.5",
        "Establishing a Connection",
        "The three-way handshake establishes a connection.",
    ),
]


def _write_config(tmp_path, data, monkeypatch):
    """Write ``query.toml`` to ``tmp_path`` and select it through the environment variable."""
    path = write_toml(tmp_path / "query.toml", data)
    monkeypatch.setenv(paths.CONFIG_DIR_ENV, str(tmp_path))
    return path


def _with(**changes):
    """CONFIG with each change made, named by its path with ``__`` between keys."""
    data = json.loads(json.dumps(CONFIG))
    for dotted, value in changes.items():
        *sections, key = dotted.split("__")
        target = data
        for section in sections:
            target = target[section]
        if value is _MISSING:
            target.pop(key)
        else:
            target[key] = value
    return data


_MISSING = object()


def _data_dir(path, metadata=None):
    """Build a fixture index as ``index.db`` in a new data directory at ``path``."""
    path.mkdir()
    build_vector_index(CHUNKS, path / "index.db", metadata)
    return str(path)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """A data directory holding the fixture index, selected through the environment variable."""
    directory = _data_dir(tmp_path / "data")
    monkeypatch.setenv(paths.DATA_DIR_ENV, directory)
    return directory


@pytest.fixture
def empty_index(tmp_path, monkeypatch):
    """Select a data directory whose index has no chunks, so that nothing is retrieved."""
    directory = tmp_path / "empty"
    directory.mkdir()
    build_vector_index([], directory / "index.db")
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(directory))


@pytest.fixture
def setup(tmp_path, monkeypatch, data_dir):
    """A fixture index and config, with the model replaced by ``setup.result`` or ``setup.error``."""

    class Setup:
        calls: ClassVar[list[tuple[str, list[str], object]]] = []
        # The model step each call was given.
        models: ClassVar[list[object]] = []
        error = None
        result = answer_generator.GenerationResult(
            found=True,
            answer="Not found means 404.",
            cited=[CHUNKS[0]],
            model_load_ms=2,
            generation_ms=48,
            prompt_tokens=1200,
            answer_tokens=49,
        )

    def fake_generate(question, chunks, settings, model=None):
        Setup.calls.append((question, [c.chunk_id for c in chunks], settings))
        Setup.models.append(model)
        if Setup.error is not None:
            raise Setup.error
        return Setup.result

    Setup.calls = []
    Setup.models = []
    monkeypatch.setattr(query, "generate_answer", fake_generate)
    _write_config(tmp_path, CONFIG, monkeypatch)
    return Setup


# --- Configuration (task 1.1) ---


def test_real_config_loads():
    config = load_query_config(paths.packaged_config_dir() / "query.toml")
    assert config.provider == "anthropic"
    assert config.anthropic.model == "claude-haiku-5-5"
    assert config.anthropic.effort == "low"
    assert (config.anthropic.chars_per_token, config.anthropic.max_prompt_tokens) == (1.0, 100000)
    assert config.model.model == "llama3.2"
    assert config.retrieval_limit == 5
    assert config.ollama_chars_per_token == 1.9


def _spy_on_config_path(monkeypatch):
    """Record the configuration path a query reads, stopping the query there."""
    read = []

    def fake_load(path):
        read.append(path)
        raise ConfigError("stop")

    monkeypatch.setattr(query, "load_query_config", fake_load)
    return read


def test_default_config_is_the_packaged_configuration(monkeypatch):
    read = _spy_on_config_path(monkeypatch)
    run_query("What does 404 mean?")
    assert [str(path) for path in read] == [str(paths.packaged_config_dir() / "query.toml")]


def test_config_dir_argument_over_environment(tmp_path, monkeypatch):
    (tmp_path / "argument").mkdir()
    (tmp_path / "env").mkdir()
    monkeypatch.setenv(paths.CONFIG_DIR_ENV, str(tmp_path / "env"))
    read = _spy_on_config_path(monkeypatch)
    run_query("What does 404 mean?", config_dir=str(tmp_path / "argument"))
    assert [str(path) for path in read] == [str(tmp_path / "argument" / "query.toml")]


def test_environment_over_default(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.CONFIG_DIR_ENV, str(tmp_path))
    read = _spy_on_config_path(monkeypatch)
    run_query("What does 404 mean?")
    assert [str(path) for path in read] == [str(tmp_path / "query.toml")]


@pytest.mark.parametrize(("use_env", "source"), [(False, "config_dir argument"), (True, "RFC_QA_CONFIG_DIR")])
def test_missing_config_dir_is_a_config_error(tmp_path, monkeypatch, use_env, source):
    missing = str(tmp_path / "missing")
    if use_env:
        monkeypatch.setenv(paths.CONFIG_DIR_ENV, missing)
        response = run_query("What does 404 mean?")
    else:
        response = run_query("What does 404 mean?", config_dir=missing)
    assert (response.success, response.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert response.error_string is not None
    assert missing in response.error_string
    assert source in response.error_string


def test_selected_directory_without_query_config_does_not_use_the_packaged_copy(tmp_path):
    response = run_query("What does 404 mean?", config_dir=str(tmp_path))
    assert (response.success, response.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert response.error_string is not None
    assert str(tmp_path / "query.toml") in response.error_string


def _spy_on_index_path(monkeypatch):
    """Record the index path a query is answered from, stopping the query there."""
    used = []
    monkeypatch.setattr(
        query, "_answer", lambda user_query, config, index_path, answer_model: used.append(index_path)
    )
    return used


def test_default_data_directory(tmp_path, monkeypatch):
    _write_config(tmp_path, CONFIG, monkeypatch)
    used = _spy_on_index_path(monkeypatch)
    run_query("What does 404 mean?")
    assert used == [os.path.join(paths.default_data_dir(), "index.db")]


def test_data_directory_from_the_environment(tmp_path, monkeypatch):
    _write_config(tmp_path, CONFIG, monkeypatch)
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "env"))
    used = _spy_on_index_path(monkeypatch)
    run_query("What does 404 mean?")
    assert used == [str(tmp_path / "env" / "index.db")]


def test_data_dir_argument_over_environment(tmp_path, monkeypatch):
    _write_config(tmp_path, CONFIG, monkeypatch)
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "env"))
    used = _spy_on_index_path(monkeypatch)
    run_query("What does 404 mean?", data_dir=str(tmp_path / "argument"))
    assert used == [str(tmp_path / "argument" / "index.db")]


@pytest.mark.parametrize(
    ("changes", "name"),
    [
        ({"retrieval__limit": 0}, "retrieval.limit"),
        ({"retrieval__limit": "5"}, "retrieval.limit"),
        ({"retrieval__limit": True}, "retrieval.limit"),
        ({"llm__ollama__model": _MISSING}, "llm.ollama.model"),
        ({"ollama__base_url": 3}, "ollama.base_url"),
        ({"llm__ollama__num_ctx": -1}, "llm.ollama.num_ctx"),
        ({"llm__ollama__num_ctx": 8192.5}, "llm.ollama.num_ctx"),
        ({"llm__max_answer_tokens": None}, "llm.max_answer_tokens"),
        ({"ollama__timeout_seconds": 0}, "ollama.timeout_seconds"),
        ({"ollama__timeout_seconds": "120"}, "ollama.timeout_seconds"),
        ({"llm__ollama__chars_per_token": 0}, "llm.ollama.chars_per_token"),
        ({"llm__ollama__chars_per_token": "1.6"}, "llm.ollama.chars_per_token"),
        ({"llm__ollama__chars_per_token": float("inf")}, "llm.ollama.chars_per_token"),
        ({"llm__ollama__chars_per_token": float("nan")}, "llm.ollama.chars_per_token"),
        ({"ollama__timeout_seconds": float("inf")}, "ollama.timeout_seconds"),
        ({"llm__provider": _MISSING}, "llm.provider"),
        ({"llm__anthropic__model": ""}, "llm.anthropic.model"),
        ({"llm__anthropic__effort": "max"}, "llm.anthropic.effort"),
        ({"llm__anthropic__timeout_seconds": 0}, "llm.anthropic.timeout_seconds"),
        ({"llm__anthropic__deadline_seconds": _MISSING}, "llm.anthropic.deadline_seconds"),
        ({"llm__anthropic__deadline_seconds": 0}, "llm.anthropic.deadline_seconds"),
        ({"llm__anthropic__deadline_seconds": -30}, "llm.anthropic.deadline_seconds"),
        ({"llm__anthropic__deadline_seconds": float("inf")}, "llm.anthropic.deadline_seconds"),
        ({"llm__anthropic__deadline_seconds": "30"}, "llm.anthropic.deadline_seconds"),
        ({"llm__anthropic__chars_per_token": -1.0}, "llm.anthropic.chars_per_token"),
        ({"llm__anthropic__max_prompt_tokens": 1.5}, "llm.anthropic.max_prompt_tokens"),
        ({"llm__anthropic": _MISSING}, "llm.anthropic"),
        ({"llm__ollama": _MISSING}, "llm.ollama"),
        ({"ollama": _MISSING}, "ollama"),
        ({"llm": _MISSING}, "llm"),
        ({"retrieval": [5]}, "retrieval"),
    ],
)
def test_invalid_config_names_the_value(tmp_path, monkeypatch, changes, name):
    _write_config(tmp_path, _with(**changes), monkeypatch)
    response = run_query("What does 404 mean?")
    assert (response.success, response.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert response.error_string is not None
    assert name in response.error_string


def test_anthropic_by_default_from_the_scenario():
    """The packaged configuration answers with Anthropic, and still embeds through Ollama."""
    config = load_query_config(paths.packaged_config_dir() / "query.toml")
    assert config.provider == "anthropic"
    assert config.embedding_service == embedding.EmbeddingService("http://localhost:11434", 120)


def test_packaged_deadline_and_try_timeout():
    """The packaged configuration gives the whole call 30 seconds, and each try 15."""
    config = load_query_config(paths.packaged_config_dir() / "query.toml")
    assert (config.anthropic.deadline_seconds, config.anthropic.timeout_seconds) == (30, 15)


def test_unknown_provider_from_the_scenario(tmp_path, monkeypatch):
    _write_config(tmp_path, _with(llm__provider="openai"), monkeypatch)
    response = run_query("What does 404 mean?")
    assert (response.success, response.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert response.error_string == "Config llm.provider must be one of anthropic, ollama, got 'openai'."


def test_unused_providers_settings_invalid_from_the_scenario(tmp_path, monkeypatch):
    _write_config(tmp_path, _with(llm__provider="anthropic", llm__ollama__num_ctx=0), monkeypatch)
    response = run_query("What does 404 mean?")
    assert (response.success, response.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert response.error_string is not None
    assert "llm.ollama.num_ctx" in response.error_string


def test_ollama_section_sets_the_ollama_answer_models_address_and_timeout(tmp_path, monkeypatch):
    data = _with(ollama__base_url="http://elsewhere:11434", ollama__timeout_seconds=30)
    config = load_query_config(_write_config(tmp_path, data, monkeypatch))
    assert (config.model.base_url, config.model.timeout_seconds) == ("http://elsewhere:11434", 30)
    assert config.embedding_service == embedding.EmbeddingService("http://elsewhere:11434", 30)


def test_ollama_base_url_overrides_the_configured_address(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434")
    config = load_query_config(_write_config(tmp_path, CONFIG, monkeypatch))
    assert config.model.base_url == "http://ollama:11434"


@pytest.mark.parametrize("value", [None, ""])
def test_unset_or_empty_ollama_base_url_keeps_the_configured_address(tmp_path, monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("OLLAMA_BASE_URL", value)
    config = load_query_config(_write_config(tmp_path, CONFIG, monkeypatch))
    assert config.model.base_url == "http://localhost:11434"


def test_ollama_base_url_does_not_replace_a_missing_configured_address(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434")
    _write_config(tmp_path, _with(ollama__base_url=_MISSING), monkeypatch)
    response = run_query("What does 404 mean?")
    assert (response.success, response.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert response.error_string is not None
    assert "ollama.base_url" in response.error_string


def test_ollama_base_url_reaches_the_model(setup, monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434")
    run_query("What does a 404 status code mean?")
    assert setup.calls[0][2].base_url == "http://ollama:11434"


def test_unreadable_config(tmp_path, monkeypatch):
    (tmp_path / "query.toml").write_text("{oops", encoding="utf-8")
    monkeypatch.setenv(paths.CONFIG_DIR_ENV, str(tmp_path))
    assert run_query("What does 404 mean?").error_code is QueryErrorCode.CONFIG_INVALID


# --- Response shape (task 1.2) ---


def test_response_defaults():
    response = QueryResponse(success=True, answer="hi")
    assert (response.found, response.citations, response.timings) == (None, [], None)
    assert (response.error_string, response.error_code) == (None, None)


def test_error_code_numbers():
    assert {code.name: int(code) for code in QueryErrorCode} == {
        "INVALID_QUERY": 1,
        "INDEX_UNAVAILABLE": 2,
        "MODEL_UNAVAILABLE": 3,
        "MODEL_INVALID_RESPONSE": 4,
        "CONFIG_INVALID": 5,
    }


def test_timings_defaults():
    assert Timings(total_ms=5) == Timings(5, None, None, None, None, None, False)


# --- Input validation ---


@pytest.mark.parametrize("bad", ["", "   ", "\t\n"])
def test_empty_queries_rejected(setup, bad):
    response = run_query(bad)
    assert (response.success, response.error_code) == (False, QueryErrorCode.INVALID_QUERY)
    assert response.error_string
    assert (response.answer, response.timings) == (None, None)
    assert setup.calls == []


@pytest.mark.parametrize(("bad", "name"), [(None, "NoneType"), (123, "int"), (b"404", "bytes")])
def test_non_string_query_is_a_type_error(monkeypatch, bad, name):
    def must_not_read(*args, **kwargs):
        raise AssertionError("read before the query was checked")

    monkeypatch.setattr(paths, "resolve_config_dir", must_not_read)
    monkeypatch.setattr(query, "read_metadata", must_not_read)
    # A wrong type is the point: query() must reject it at runtime.
    with pytest.raises(TypeError, match=f"^Query must be a str, got {name}\\.$"):
        run_query(bad)


# --- Pipeline (task 3.1) ---


def test_answered_query(setup):
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.found, response.error_code) == (True, True, None)
    assert response.answer == "Not found means 404."
    assert [c.chunk_id for c in response.citations] == ["rfc9110-s15.5.5-p0"]
    citation = response.citations[0]
    assert (citation.rfc_number, citation.rfc_title) == (9110, "HTTP Semantics")
    assert (citation.section_number, citation.section_title) == ("15.5.5", "404 Not Found")


def test_retrieved_chunks_and_settings_reach_the_model(setup):
    run_query("What does a 404 status code mean?")
    question, chunk_ids, settings = setup.calls[0]
    assert question == "What does a 404 status code mean?"
    assert chunk_ids[0] == "rfc9110-s15.5.5-p0"
    assert len(chunk_ids) <= 3
    assert settings.model == "llama3.2"


def test_nothing_retrieved_is_not_found_without_a_model_call(setup, empty_index):
    response = run_query("What does 404 mean?")
    assert (response.success, response.found, response.citations) == (True, False, [])
    assert response.answer == answer_generator.NOT_FOUND_ANSWER
    assert setup.calls == []


def test_model_not_found_is_a_successful_not_found(setup):
    setup.result = answer_generator.GenerationResult(found=False, answer=None, model_load_ms=2)
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.found, response.citations) == (True, False, [])
    assert response.answer == answer_generator.NOT_FOUND_ANSWER


def test_rejected_answer_is_a_not_found_marked_rejected(setup):
    setup.result = answer_generator.GenerationResult(found=False, answer=None, answer_rejected=True)
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.found, response.citations) == (True, False, [])
    assert response.answer == answer_generator.NOT_FOUND_ANSWER
    assert response.answer_rejected is True


def test_model_not_found_is_not_marked_rejected(setup):
    setup.result = answer_generator.GenerationResult(found=False, answer=None)
    assert run_query("What does a 404 status code mean?").answer_rejected is False


def test_answered_query_is_not_marked_rejected(setup):
    assert run_query("What does a 404 status code mean?").answer_rejected is False


def test_nothing_retrieved_is_not_marked_rejected(setup, empty_index):
    assert run_query("What does 404 mean?").answer_rejected is False


def test_failure_is_not_marked_rejected(setup):
    setup.error = ModelUnavailableError("Can't reach Ollama. Start Ollama.")
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.answer_rejected) == (False, False)


def test_missing_index(tmp_path, monkeypatch, setup):
    missing = tmp_path / "missing"
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(missing))
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.error_code) == (False, QueryErrorCode.INDEX_UNAVAILABLE)
    assert response.error_string is not None
    assert str(missing / "index.db") in response.error_string
    assert "rfc-ingest" in response.error_string
    assert not missing.exists()
    assert setup.calls == []


@pytest.mark.parametrize(
    "metadata", [{"max_chunk_chars": None}, {"max_chunk_chars": "many"}, {"max_chunk_chars": 0}]
)
def test_index_without_a_maximum_chunk_size_from_the_scenario(tmp_path, monkeypatch, setup, metadata):
    data_dir = _data_dir(tmp_path / "old", metadata=metadata)
    monkeypatch.setenv(paths.DATA_DIR_ENV, data_dir)
    response = run_query("What does 404 mean?")
    assert response.error_code is QueryErrorCode.INDEX_UNAVAILABLE
    index = os.path.join(data_dir, "index.db")
    assert response.error_string == (
        f"The index at {index!r} doesn't record a usable max_chunk_chars. Rebuild it with `rfc-ingest`."
    )
    assert setup.calls == []


def test_index_from_before_this_change_from_the_scenario(tmp_path, monkeypatch, setup, caplog):
    """An older index also records a token target, which the budget ignores."""
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    data_dir = _data_dir(tmp_path / "old", metadata={"target_chunk_tokens": 99999})
    monkeypatch.setenv(paths.DATA_DIR_ENV, data_dir)
    assert run_query("What does a 404 status code mean?").success is True
    assert "Prompt budget: 4324 of 8192 tokens (llm.ollama.num_ctx)" in _query_records(caplog, logging.DEBUG)


def test_no_characters_per_token_ratio_from_the_scenario(tmp_path, monkeypatch, setup, data_dir):
    _write_config(tmp_path, _with(llm__anthropic__chars_per_token=_MISSING), monkeypatch)
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert response.error_string is not None
    assert "llm.anthropic.chars_per_token" in response.error_string
    assert setup.calls == []


def test_passage_counted_with_the_answer_models_ratio_from_the_scenario(tmp_path, monkeypatch, setup, caplog):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    data_dir = _data_dir(tmp_path / "large", metadata={"max_chunk_chars": 2640})
    monkeypatch.setenv(paths.DATA_DIR_ENV, data_dir)
    _write_config(tmp_path, _with(retrieval__limit=5, llm__ollama__chars_per_token=1.9), monkeypatch)
    assert run_query("What does a 404 status code mean?").success is True
    assert "Prompt budget: 7974 of 8192 tokens (llm.ollama.num_ctx)" in _query_records(caplog, logging.DEBUG)
    assert setup.calls != []


def test_passage_tokens_round_up():
    assert passage_tokens(2640, 1.9) == 1390
    assert passage_tokens(1760, 1.6) == 1100
    assert passage_tokens(1761, 1.6) == 1101


def test_unreadable_index(tmp_path, monkeypatch, setup):
    data_dir = tmp_path / "corrupt"
    data_dir.mkdir()
    (data_dir / "index.db").write_bytes(b"this is not a database at all, but it is long enough to be read")
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(data_dir))
    response = run_query("What does 404 mean?")
    assert (response.success, response.error_code) == (False, QueryErrorCode.INDEX_UNAVAILABLE)
    assert response.error_string is not None
    assert str(data_dir / "index.db") in response.error_string
    assert "rfc-ingest" in response.error_string
    assert setup.calls == []


def test_search_failure_is_index_unavailable_with_retrieval_timing(monkeypatch, setup):
    def broken_search(path, text, limit, service):
        raise IndexUnavailableError(f"Failed to search index {path!r}: disk I/O error.")

    monkeypatch.setattr(retriever, "retrieve", broken_search)
    response = run_query("What does 404 mean?")
    assert response.error_code is QueryErrorCode.INDEX_UNAVAILABLE
    assert response.error_string is not None
    assert "disk I/O error" in response.error_string
    assert response.timings is not None
    assert response.timings.retrieval_ms is not None


def test_unreachable_ollama_at_retrieval_is_model_unavailable(setup, fake_ollama):
    fake_ollama.reachable = False
    response = run_query("What does 404 mean?")
    assert response.error_code is QueryErrorCode.MODEL_UNAVAILABLE
    assert response.error_string == (
        "Can't reach Ollama at http://localhost:11434. Start Ollama, for example with `ollama serve`."
    )
    assert response.timings is not None
    assert response.timings.retrieval_ms is not None
    assert setup.calls == []


def test_question_is_embedded_at_the_configured_address(setup, fake_ollama, monkeypatch):
    seen = []

    def post(url, body, timeout):
        seen.append(url)
        return fake_ollama.post_json(url, body, timeout)

    monkeypatch.setattr(embedding, "_post_json", post)
    run_query("What does 404 mean?")
    assert seen == ["http://localhost:11434/api/embed"]


def _fail_with_config(tmp_path, monkeypatch):
    _write_config(tmp_path, _with(llm__ollama__num_ctx=0), monkeypatch)


def _fail_with_budget(tmp_path, monkeypatch):
    _write_config(tmp_path, _with(llm__ollama__num_ctx=4096), monkeypatch)


def _fail_with_index(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "missing"))


@pytest.mark.parametrize(
    ("cause", "error", "code"),
    [
        (_fail_with_config, None, QueryErrorCode.CONFIG_INVALID),
        (_fail_with_budget, None, QueryErrorCode.CONFIG_INVALID),
        (_fail_with_index, None, QueryErrorCode.INDEX_UNAVAILABLE),
        (None, ModelUnavailableError("Start Ollama"), QueryErrorCode.MODEL_UNAVAILABLE),
        (None, ModelResponseError("bad output"), QueryErrorCode.MODEL_INVALID_RESPONSE),
    ],
)
def test_failure_response_keeps_its_code_and_prints_nothing(
    tmp_path, monkeypatch, capsys, setup, cause, error, code
):
    if cause is not None:
        cause(tmp_path, monkeypatch)
    setup.error = error
    capsys.readouterr()
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.error_code) == (False, code)
    assert response.error_string
    assert capsys.readouterr() == ("", "")


def test_unexpected_rfc_qa_error_is_not_reported_under_a_code(monkeypatch, setup):
    setup.error = DownloadError("can't happen in a query")
    with pytest.raises(DownloadError):
        run_query("What does a 404 status code mean?")


def test_budget_that_does_not_fit_fails_before_the_model(tmp_path, monkeypatch, setup):
    _write_config(tmp_path, _with(llm__ollama__num_ctx=4096), monkeypatch)
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert response.error_string is not None
    assert "4324 tokens" in response.error_string
    assert setup.calls == []


def test_budget_that_fits_exactly(tmp_path, monkeypatch, setup):
    _write_config(tmp_path, _with(llm__ollama__num_ctx=3 * 1100 + 512 + 512), monkeypatch)
    assert run_query("What does a 404 status code mean?").success is True


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ModelUnavailableError("Start Ollama"), QueryErrorCode.MODEL_UNAVAILABLE),
        (ModelResponseError("bad output"), QueryErrorCode.MODEL_INVALID_RESPONSE),
    ],
)
def test_model_failures(setup, error, code):
    setup.error = error
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.error_code, response.found) == (False, code, None)
    assert response.error_string == str(error)


def test_model_body_that_is_not_a_json_object_is_an_invalid_response(tmp_path, monkeypatch, data_dir):
    class ListResponse:
        status_code = 200

        def json(self):
            return ["not", "an", "object"]

    monkeypatch.setattr(answer_generator, "_post_chat", lambda url, body, timeout: ListResponse())
    _write_config(tmp_path, CONFIG, monkeypatch)
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.error_code) == (False, QueryErrorCode.MODEL_INVALID_RESPONSE)
    assert response.error_string is not None
    assert "isn't a JSON object" in response.error_string


# --- Timings (task 3.2) ---


def test_warm_call_timings(setup):
    timings = run_query("What does a 404 status code mean?").timings
    assert timings is not None
    assert timings.retrieval_ms is not None
    assert timings.total_ms >= timings.retrieval_ms >= 0
    assert (timings.model_load_ms, timings.generation_ms) == (2, 48)
    assert (timings.prompt_tokens, timings.answer_tokens) == (1200, 49)
    assert timings.cold_start is False


@pytest.mark.parametrize(("load_ms", "cold"), [(499, False), (500, True), (4852, True)])
def test_cold_start_threshold(setup, load_ms, cold):
    setup.result = answer_generator.GenerationResult(
        found=True, answer="a", cited=[CHUNKS[0]], model_load_ms=load_ms
    )
    timings = run_query("What does a 404 status code mean?").timings
    assert timings is not None
    assert timings.cold_start is cold


def test_no_model_call_timings(setup, empty_index):
    timings = run_query("What does 404 mean?").timings
    assert timings is not None
    assert timings.retrieval_ms is not None
    assert (timings.model_load_ms, timings.generation_ms, timings.prompt_tokens, timings.answer_tokens) == (
        None,
    ) * 4
    assert timings.cold_start is False


def test_model_failure_still_reports_timings(setup):
    setup.error = ModelUnavailableError("timed out")
    timings = run_query("What does a 404 status code mean?").timings
    assert timings is not None
    assert timings.retrieval_ms is not None
    assert timings.total_ms >= timings.retrieval_ms
    assert timings.model_load_ms is None


# --- Console (task 3.3) ---


def test_main_prints_answer_and_citations(setup, capsys):
    assert main(["What does a 404 status code mean?"]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines()[0] == "Not found means 404."
    assert "Sources:" in captured.out
    assert "RFC 9110 section 15.5.5: 404 Not Found (rfc9110-s15.5.5-p0)" in captured.out
    assert "loaded" not in captured.out
    assert captured.err == ""


def test_main_prints_a_cold_start_note(setup, capsys):
    setup.result = answer_generator.GenerationResult(
        found=True, answer="a", cited=[CHUNKS[0]], model_load_ms=4852
    )
    assert main(["What does a 404 status code mean?"]) == 0
    assert "the model was loaded for this query, which took 4.9 seconds" in capsys.readouterr().out


def test_main_not_found_exits_zero(setup, empty_index, capsys):
    assert main(["What does 404 mean?"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == answer_generator.NOT_FOUND_ANSWER
    assert captured.err == ""


def test_main_prints_a_rejected_answer_as_not_found(setup, capsys):
    setup.result = answer_generator.GenerationResult(found=False, answer=None, answer_rejected=True)
    assert main(["What does a 404 status code mean?"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == answer_generator.NOT_FOUND_ANSWER
    assert captured.err == ""


def test_main_failure_routes_to_stderr_nonzero(setup, capsys):
    setup.error = ModelUnavailableError("Can't reach Ollama. Start Ollama.")
    assert main(["What does a 404 status code mean?"]) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Start Ollama" in captured.err


def test_main_invalid_query_argument(capsys):
    assert main([""]) != 0
    captured = capsys.readouterr()
    assert captured.err.strip()
    assert captured.out == ""


def test_main_success_without_timings(monkeypatch, capsys):
    monkeypatch.setattr(
        query, "query", lambda q, config_dir, data_dir: QueryResponse(success=True, answer="the answer")
    )
    assert main(["anything"]) == 0
    assert capsys.readouterr().out.strip() == "the answer"


def test_main_config_dir_flag_selects_the_directory(setup, tmp_path):
    flag_dir = tmp_path / "flag"
    flag_dir.mkdir()
    data = _with(llm__ollama__model="other")
    write_toml(flag_dir / "query.toml", data)
    assert main(["What does a 404 status code mean?", "--config-dir", str(flag_dir)]) == 0
    assert setup.calls[0][2].model == "other"


def test_main_missing_config_dir_names_the_flag(tmp_path, capsys):
    missing = str(tmp_path / "missing")
    assert main(["What does 404 mean?", "--config-dir", missing]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert missing in captured.err
    assert "(from --config-dir)" in captured.err


def test_main_data_dir_flag_selects_the_index(setup, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "missing"))
    flag_dir = _data_dir(tmp_path / "flag")
    assert main(["What does a 404 status code mean?", "--data-dir", flag_dir]) == 0
    assert "Not found means 404." in capsys.readouterr().out


def test_main_data_dir_without_an_index_prints_once(setup, tmp_path, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["What does a 404 status code mean?", "--data-dir", str(empty)]) == 1
    index = str(empty / "index.db")
    assert capsys.readouterr() == (
        "",
        f"Index not found: {index!r}. Run rfc-ingest to build it.\n",
    )


def test_main_failure_response_is_one_stderr_line(setup, capsys):
    setup.error = ModelUnavailableError("Can't reach Ollama. Start Ollama.")
    assert main(["What does a 404 status code mean?"]) == 1
    assert capsys.readouterr() == ("", "Can't reach Ollama. Start Ollama.\n")


def test_main_unknown_option_exits_2_with_usage(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["--bogus", "x"])
    assert excinfo.value.code == 2
    assert "usage:" in capsys.readouterr().err


def test_main_does_not_catch_a_bug(monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("bug")

    monkeypatch.setattr(query, "query", broken)
    with pytest.raises(KeyError):
        main(["anything"])


# --- Real model (task 4.1) ---


@pytest.mark.ollama
@pytest.mark.skipif(
    os.environ.get("OLLAMA_TESTS") != "1",
    reason="set OLLAMA_TESTS=1 to run tests against the real model and index",
)
def test_real_model_answers_a_corpus_question():
    response = run_query("What does a 404 status code mean?")
    assert response.success is True, response.error_string
    assert response.found is True
    assert {c.rfc_number for c in response.citations} & {9110, 7231, 2616}
    assert response.timings is not None
    assert response.timings.prompt_tokens is not None
    assert response.timings.prompt_tokens > 0


# --- Logging ---


def _query_records(caplog, level=None):
    return [
        r.getMessage()
        for r in caplog.records
        if r.name == "rfc_qa.query" and (level is None or r.levelno == level)
    ]


def test_answered_query_is_logged(setup, caplog):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    run_query("What does a 404 status code mean?")
    progress = _query_records(caplog, logging.INFO)
    assert len(progress) == 2
    assert re.fullmatch(r"Retrieved 2 passages in \d+ ms", progress[0])
    assert re.fullmatch(r"The model answered in \d+ ms, citing 1 of 2 passages", progress[1])


def test_not_found_by_the_model_is_logged(setup, caplog):
    caplog.set_level(logging.INFO, logger="rfc_qa")
    setup.result = answer_generator.GenerationResult(found=False, answer=None, model_load_ms=2)
    run_query("What does a 404 status code mean?")
    assert re.fullmatch(r"The model found no answer in the passages, in \d+ ms", _query_records(caplog)[-1])


def test_rejected_answer_is_logged(setup, caplog):
    caplog.set_level(logging.INFO, logger="rfc_qa")
    setup.result = answer_generator.GenerationResult(found=False, answer=None, answer_rejected=True)
    run_query("What does a 404 status code mean?")
    assert re.fullmatch(
        r"The model's answer was rejected, in \d+ ms: it cited no passage it was sent, or was blank",
        _query_records(caplog)[-1],
    )


def test_nothing_retrieved_is_logged_without_a_model_record(setup, empty_index, caplog):
    caplog.set_level(logging.INFO, logger="rfc_qa")
    run_query("What does 404 mean?")
    progress = _query_records(caplog)
    assert len(progress) == 1
    assert re.fullmatch(r"Retrieved 0 passages in \d+ ms", progress[0])


def test_query_detail_is_logged(setup, tmp_path, data_dir, caplog):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    run_query("What does a 404 status code mean?")
    detail = _query_records(caplog, logging.DEBUG)
    assert f"Query configuration {str(tmp_path / 'query.toml')!r}" in detail
    assert f"Index {os.path.join(data_dir, 'index.db')!r}" in detail
    assert "Prompt budget: 4324 of 8192 tokens (llm.ollama.num_ctx)" in detail


def test_query_failure_is_returned_not_logged(tmp_path, monkeypatch, setup, caplog):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "missing"))
    response = run_query("What does 404 mean?")
    assert response.error_string
    assert all(response.error_string not in record.getMessage() for record in caplog.records)


# --- -v ---


def test_main_is_quiet_without_v(setup, capsys):
    assert main(["What does a 404 status code mean?"]) == 0
    assert capsys.readouterr().err == ""


def test_main_v_shows_progress_on_stderr_only(setup, capsys):
    assert main(["What does a 404 status code mean?"]) == 0
    quiet_out = capsys.readouterr().out
    assert main(["What does a 404 status code mean?", "-v"]) == 0
    captured = capsys.readouterr()
    assert captured.out == quiet_out
    levels, other = split_stderr(captured.err)
    assert other == []
    assert levels == ["INFO", "INFO"]
    assert "Retrieved 2 passages" in captured.err
    assert "The model answered" in captured.err


def test_main_vv_adds_detail(setup, capsys):
    assert main(["What does a 404 status code mean?", "-vv"]) == 0
    captured = capsys.readouterr()
    levels, other = split_stderr(captured.err)
    assert other == []
    assert {"INFO", "DEBUG"} <= set(levels)
    assert "DEBUG rfc_qa.paths: Configuration directory" in captured.err


def test_main_v_failure_ends_with_the_error_once(setup, capsys):
    setup.error = ModelUnavailableError("Can't reach Ollama. Start Ollama.")
    assert main(["What does a 404 status code mean?", "-v"]) == 1
    captured = capsys.readouterr()
    levels, other = split_stderr(captured.err)
    assert levels == ["INFO"]
    assert other == ["Can't reach Ollama. Start Ollama."]
    assert captured.err.endswith("Can't reach Ollama. Start Ollama.\n")
    assert captured.out == ""


# --- A supplied answer model (compare-cloud-models task 1.2) ---


class FakeAnswerModel:
    """An answer model a program supplies, replying with ``reply`` or raising it."""

    description = "'candidate' at a provider"

    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def answer(self, messages, schema, max_tokens):
        self.calls.append((messages, schema, max_tokens))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.fixture
def no_ollama_chat(monkeypatch):
    """Fail the test if the configured Ollama model is asked."""

    def fail(url, body, timeout):
        raise AssertionError("the configured model was called")

    monkeypatch.setattr(answer_generator, "_post_chat", fail)


def _supplied(output, **counts):
    return FakeAnswerModel(answer_generator.ModelReply(json.dumps(output), **counts))


def test_supplied_model_answers_from_the_same_passages(tmp_path, monkeypatch, data_dir, no_ollama_chat):
    retrieved: list[Chunk] = []
    real_retrieve = retriever.retrieve

    def spy(*args, **kwargs):
        results = real_retrieve(*args, **kwargs)
        retrieved.extend(result.chunk for result in results)
        return results

    monkeypatch.setattr(retriever, "retrieve", spy)
    _write_config(tmp_path, CONFIG, monkeypatch)
    model = _supplied(
        {"found": True, "answer": "Not found.", "citations": ["P1"]}, prompt_tokens=2400, answer_tokens=180
    )
    question = "What does a 404 status code mean?"
    response = run_query(question, answer_model=model)
    assert len(retrieved) == 2
    assert model.calls == [
        (answer_generator.build_messages(question, retrieved), answer_generator._ANSWER_SCHEMA, 512)
    ]
    assert (response.success, response.found, response.answer) == (True, True, "Not found.")
    assert [c.chunk_id for c in response.citations] == [retrieved[0].chunk_id]
    assert response.timings is not None
    assert (response.timings.prompt_tokens, response.timings.answer_tokens) == (2400, 180)


def test_supplied_models_answer_with_no_passage_sent_is_rejected(
    tmp_path, monkeypatch, data_dir, no_ollama_chat
):
    _write_config(tmp_path, CONFIG, monkeypatch)
    model = _supplied({"found": True, "answer": "BGP.", "citations": ["P7"]})
    response = run_query("What does a 404 status code mean?", answer_model=model)
    assert (response.success, response.found, response.answer_rejected) == (True, False, True)
    assert response.citations == []


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ModelUnavailableError("provider down"), QueryErrorCode.MODEL_UNAVAILABLE),
        (ModelResponseError("not the answer"), QueryErrorCode.MODEL_INVALID_RESPONSE),
    ],
)
def test_supplied_models_failures_are_model_failures(
    tmp_path, monkeypatch, data_dir, no_ollama_chat, error, code
):
    _write_config(tmp_path, CONFIG, monkeypatch)
    response = run_query("What does a 404 status code mean?", answer_model=FakeAnswerModel(error))
    assert (response.success, response.error_code, response.error_string) == (False, code, str(error))


def test_supplied_models_reply_that_isnt_an_answer_is_an_invalid_response(
    tmp_path, monkeypatch, data_dir, no_ollama_chat
):
    _write_config(tmp_path, CONFIG, monkeypatch)
    model = FakeAnswerModel(answer_generator.ModelReply("Sure! Here is the answer."))
    response = run_query("What does a 404 status code mean?", answer_model=model)
    assert (response.success, response.error_code) == (False, QueryErrorCode.MODEL_INVALID_RESPONSE)


def test_without_a_supplied_model_ollama_answers(tmp_path, monkeypatch, data_dir):
    sent = []

    class OllamaReply:
        status_code = 200

        def json(self):
            return {
                "message": {"content": json.dumps({"found": True, "answer": "Gone.", "citations": ["P1"]})}
            }

    def fake_post(url, body, timeout):
        sent.append((url, body["model"]))
        return OllamaReply()

    monkeypatch.setattr(answer_generator, "_post_chat", fake_post)
    _write_config(tmp_path, CONFIG, monkeypatch)
    response = run_query("What does a 404 status code mean?")
    assert sent == [("http://localhost:11434/api/chat", "llama3.2")]
    assert (response.success, response.found, response.answer) == (True, True, "Gone.")


# --- Answering through Anthropic (switch-answer-model) ---

ANTHROPIC_KEY = "sk-ant-test-0123456789"


class _FakeAnthropic:
    """An Anthropic SDK client whose one call returns or raises ``outcome``, recording requests."""

    def __init__(self, outcome):
        self.outcome = outcome
        self.requests = []
        self.messages = type("Messages", (), {"create": self._create})()

    def _create(self, **request):
        self.requests.append(request)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def _anthropic_reply(text=None, *, stop_reason="end_turn", input_tokens=2551, output_tokens=180):
    text = '{"found": true, "answer": "Not found means 404.", "citations": ["P1"]}' if text is None else text
    block = type("Block", (), {"type": "text", "text": text})()
    usage = type("Usage", (), {"input_tokens": input_tokens, "output_tokens": output_tokens})()
    return type(
        "Reply",
        (),
        {"content": [block], "model": "claude-haiku-5-5", "stop_reason": stop_reason, "usage": usage},
    )()


@pytest.fixture
def anthropic_setup(tmp_path, monkeypatch, data_dir):
    """The fixture index, a configuration whose provider is Anthropic, the key set, and a fake client
    built in place of the SDK's. ``anthropic_setup.client`` is the client, once built."""
    from rfc_qa.generation import anthropic_model

    class Setup:
        outcome = _anthropic_reply()
        client = None
        built: ClassVar[list[tuple[str, float]]] = []

    def fake_client(api_key, timeout_seconds, tries):
        Setup.built.append((api_key, timeout_seconds))
        Setup.client = _FakeAnthropic(Setup.outcome)
        return AsyncFake(Setup.client, tries)

    Setup.built = []
    monkeypatch.setattr(anthropic_model, "_client", fake_client)
    monkeypatch.setenv("ANTHROPIC_API_KEY", ANTHROPIC_KEY)
    _write_config(tmp_path, _with(llm__provider="anthropic"), monkeypatch)
    return Setup


def _status_error(cls, status, message):
    import anthropic
    import httpx2

    # The SDK records on each request how many retries came before it: here, both.
    headers = {"x-stainless-retry-count": "2"}
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages", headers=headers)
    return getattr(anthropic, cls)(message, response=httpx2.Response(status, request=request), body=None)


def test_default_answer_from_the_scenario(anthropic_setup):
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.found, response.answer) == (True, True, "Not found means 404.")
    assert [citation.chunk_id for citation in response.citations] == [CHUNKS[0].chunk_id]
    assert anthropic_setup.built == [(ANTHROPIC_KEY, 15)]
    (request,) = anthropic_setup.client.requests
    assert request["model"] == "claude-haiku-5-5"
    assert request["thinking"] == {"type": "disabled"}
    assert request["output_config"]["effort"] == "low"
    assert request["max_tokens"] == 512
    assert "Passage P1 (RFC 9110 section 15.5.5: 404 Not Found)" in request["messages"][0]["content"]


def test_the_packaged_configuration_answers_through_anthropic(anthropic_setup, monkeypatch):
    monkeypatch.delenv(paths.CONFIG_DIR_ENV)
    assert run_query("What does a 404 status code mean?").success is True
    assert anthropic_setup.built == [(ANTHROPIC_KEY, 15)]


def test_ollama_chosen_from_the_scenario(setup, monkeypatch):
    """With provider ollama, no Anthropic client is built and no key is needed. The autouse fixture
    fails the test if the real client is built."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert run_query("What does a 404 status code mean?").success is True
    assert isinstance(setup.models[0], answer_generator.OllamaModel)


def test_key_not_set_from_the_scenario(anthropic_setup, monkeypatch, fake_ollama):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert response.error_string == (
        "Set ANTHROPIC_API_KEY to your Anthropic API key: the query configuration's llm.provider is "
        '"anthropic". Set it to "ollama" to answer with a local model instead.'
    )
    # Nothing was retrieved or sent.
    assert fake_ollama.embedded == []
    assert anthropic_setup.built == []
    assert response.timings is not None
    assert response.timings.retrieval_ms is None


def test_an_empty_key_is_not_set(anthropic_setup, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    assert run_query("What does a 404 status code mean?").error_code is QueryErrorCode.CONFIG_INVALID
    assert anthropic_setup.built == []


def test_a_supplied_model_needs_no_key(anthropic_setup, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")

    class Supplied:
        description = "supplied"

        def answer(self, messages, schema, max_tokens):
            return answer_generator.ModelReply('{"found": false, "answer": "", "citations": []}')

    response = run_query("What does a 404 status code mean?", answer_model=Supplied())
    assert (response.success, response.found) == (True, False)
    assert anthropic_setup.built == []


@pytest.mark.parametrize(
    ("outcome", "code", "message"),
    [
        (
            lambda: _status_error("AuthenticationError", 401, "invalid x-api-key"),
            QueryErrorCode.MODEL_UNAVAILABLE,
            "Anthropic refused the key in ANTHROPIC_API_KEY (HTTP 401): invalid x-api-key",
        ),
        (
            lambda: _status_error("NotFoundError", 404, "model: claude-haiku-5-5"),
            QueryErrorCode.MODEL_UNAVAILABLE,
            "Anthropic doesn't have the model 'claude-haiku-5-5' (HTTP 404): model: claude-haiku-5-5",
        ),
        (
            lambda: _status_error("InternalServerError", 500, "server error"),
            QueryErrorCode.MODEL_UNAVAILABLE,
            "Anthropic didn't answer after 3 tries. The last problem: HTTP 500: server error",
        ),
        (
            lambda: _anthropic_reply('{"found": true, "ans', stop_reason="max_tokens"),
            QueryErrorCode.MODEL_INVALID_RESPONSE,
            "The answer reached the 512-token limit (llm.max_answer_tokens) and was cut off.",
        ),
        (
            lambda: _anthropic_reply("", stop_reason="refusal"),
            QueryErrorCode.MODEL_INVALID_RESPONSE,
            "The model 'claude-haiku-5-5' declined to answer the question.",
        ),
    ],
)
def test_anthropic_failures_become_their_codes(anthropic_setup, outcome, code, message):
    anthropic_setup.outcome = outcome()
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.error_code, response.error_string) == (False, code, message)
    # A declined or cut-off answer is a failure, not a not-found answer.
    assert response.found is None
    assert response.timings is not None
    assert response.timings.retrieval_ms is not None


def test_anthropics_prompt_limit_from_the_scenario(anthropic_setup, tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger="rfc_qa")
    _write_config(tmp_path, _with(llm__provider="anthropic", retrieval__limit=5), monkeypatch)
    assert run_query("What does a 404 status code mean?").success is True
    assert "Prompt budget: 9824 of 100000 tokens (llm.anthropic.max_prompt_tokens)" in _query_records(
        caplog, logging.DEBUG
    )


def test_a_retrieval_limit_past_anthropics_prompt_limit_fails(anthropic_setup, tmp_path, monkeypatch):
    _write_config(tmp_path, _with(llm__provider="anthropic", retrieval__limit=60), monkeypatch)
    response = run_query("What does a 404 status code mean?")
    assert (response.success, response.error_code) == (False, QueryErrorCode.CONFIG_INVALID)
    assert response.error_string == (
        "Config doesn't fit the prompt budget: 60 passages x 1760 tokens + 512 for the prompt + 512 for the "
        "answer is 106624 tokens, more than llm.anthropic.max_prompt_tokens (100000)."
    )
    assert anthropic_setup.built == []


def test_the_ollama_budget_is_not_used_for_anthropic(anthropic_setup, tmp_path, monkeypatch):
    """A context window too small for Ollama doesn't stop an Anthropic query."""
    _write_config(tmp_path, _with(llm__provider="anthropic", llm__ollama__num_ctx=1), monkeypatch)
    assert run_query("What does a 404 status code mean?").success is True


def test_anthropic_answer_timings_from_the_scenario(anthropic_setup):
    response = run_query("What does a 404 status code mean?")
    timings = response.timings
    assert timings is not None
    assert (timings.prompt_tokens, timings.answer_tokens) == (2551, 180)
    assert timings.generation_ms is not None
    assert (timings.model_load_ms, timings.cold_start) == (None, False)


@pytest.mark.parametrize(
    "outcome",
    [
        lambda: _anthropic_reply(),
        lambda: _status_error("AuthenticationError", 401, f"invalid x-api-key {ANTHROPIC_KEY}"),
        lambda: _status_error("InternalServerError", 500, "server error"),
    ],
)
def test_key_kept_out_of_the_output_from_the_scenario(anthropic_setup, capsys, outcome):
    anthropic_setup.outcome = outcome()
    main(["What does a 404 status code mean?", "-vv"])
    captured = capsys.readouterr()
    assert captured.err
    assert ANTHROPIC_KEY not in captured.out
    assert ANTHROPIC_KEY not in captured.err


def test_error_message_repeats_the_key_from_the_scenario(anthropic_setup):
    anthropic_setup.outcome = _status_error("AuthenticationError", 401, f"invalid x-api-key {ANTHROPIC_KEY}")
    response = run_query("What does a 404 status code mean?")
    assert (
        response.error_string
        == "Anthropic refused the key in ANTHROPIC_API_KEY (HTTP 401): invalid x-api-key ***"
    )


# --- Citation links and status (add-citation-links) ---


@pytest.mark.parametrize(
    ("section", "fragment"),
    [
        ("1", "#section-1"),
        ("15.5.5", "#section-15.5.5"),
        ("A", "#appendix-A"),
        ("B.2", "#appendix-B.2"),
    ],
)
def test_citation_url_opens_at_a_numbered_section_or_appendix(section, fragment):
    assert query.citation_url(8446, section) == f"https://www.rfc-editor.org/rfc/rfc8446.html{fragment}"


def test_rfc_url_is_the_rfcs_page():
    assert query.rfc_url(9110) == "https://www.rfc-editor.org/rfc/rfc9110.html"
    assert query.rfc_url(793) == "https://www.rfc-editor.org/rfc/rfc793.html"


@pytest.mark.parametrize(
    "section",
    [
        "abstract",
        "security",
        "",
        "1 2",
        '1"',
        "1'",
        "1#top",
        "<script>",
        "1\n",
        "A\n",
        "1.",
        "\N{ARABIC-INDIC DIGIT THREE}",
        "A.\N{ARABIC-INDIC DIGIT THREE}",
    ],
)
def test_citation_url_has_no_fragment_for_any_other_section(section):
    assert query.citation_url(2616, section) == "https://www.rfc-editor.org/rfc/rfc2616.html"


# RFC 2616 is obsolete in the index the tests below build, with one section split into two chunks.
STATUS_CHUNKS = [
    CHUNKS[0],
    *(
        Chunk(
            f"rfc2616-s10.4.5-p{part}",
            2616,
            "Hypertext Transfer Protocol -- HTTP/1.1",
            "http",
            "10.4.5",
            "404 Not Found",
            text,
        )
        for part, text in enumerate(("The server has not found the URI.", "The 410 status is preferred."))
    ),
]
RFC9110_URL = "https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5"
RFC2616_URL = "https://www.rfc-editor.org/rfc/rfc2616.html#section-10.4.5"


@pytest.fixture
def status_index(tmp_path, monkeypatch, no_ollama_chat):
    """Select an index that records RFC 2616 as obsolete, and return its path."""
    directory = tmp_path / "status"
    directory.mkdir()
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(directory))
    _write_config(tmp_path, CONFIG, monkeypatch)
    return build_vector_index(STATUS_CHUNKS, directory / "index.db", obsolete={2616: (9110,)})


def _citing(*labels):
    return _supplied({"found": True, "answer": "Not found means 404.", "citations": list(labels)})


def test_obsolete_and_current_citations_are_marked_in_the_order_cited(status_index):
    # Status-aware ranking puts RFC 9110's one passage first, as P1.
    response = run_query("What does 404 mean?", answer_model=_citing("P2", "P1"))
    assert [(c.rfc_number, c.obsolete, c.url) for c in response.citations] == [
        (2616, True, RFC2616_URL),
        (9110, False, RFC9110_URL),
    ]


def test_an_obsolete_rfc_the_question_names_is_still_marked(status_index):
    response = run_query("What does 404 mean in RFC 2616?", answer_model=_citing("P1", "P2", "P3"))
    marks = sorted((c.rfc_number, c.obsolete) for c in response.citations)
    assert marks == [(2616, True), (2616, True), (9110, False)]


def test_chunks_of_one_section_share_a_link(status_index):
    response = run_query("What does 404 mean?", answer_model=_citing("P2", "P3"))
    assert len({c.chunk_id for c in response.citations}) == 2
    assert [c.url for c in response.citations] == [RFC2616_URL, RFC2616_URL]


def test_status_doesnt_depend_on_status_aware_ranking(status_index, monkeypatch):
    monkeypatch.setattr(retriever, "STATUS_AWARE", False)
    response = run_query("What does 404 mean?", answer_model=_citing("P1", "P2", "P3"))
    marks = sorted((c.rfc_number, c.obsolete) for c in response.citations)
    assert marks == [(2616, True), (2616, True), (9110, False)]


def test_status_that_cant_be_read_fails_before_the_model_is_called(status_index, monkeypatch):
    real_retrieve = retriever.retrieve

    def retrieve_then_lose_status(*args, **kwargs):
        results = real_retrieve(*args, **kwargs)
        connection = sqlite3.connect(status_index)
        connection.execute("DROP TABLE obsolete_rfcs")
        connection.commit()
        connection.close()
        return results

    monkeypatch.setattr(retriever, "retrieve", retrieve_then_lose_status)
    model = _citing("P1")
    response = run_query("What does 404 mean?", answer_model=model)
    assert (response.success, response.error_code) == (False, QueryErrorCode.INDEX_UNAVAILABLE)
    assert response.error_string is not None
    assert "rfc-ingest" in response.error_string
    assert response.timings is not None
    assert response.timings.retrieval_ms is not None
    assert model.calls == []


def test_the_model_is_sent_no_link_or_mark(status_index):
    model = _citing("P1", "P2")
    assert run_query("What does 404 mean?", answer_model=model).found is True
    ((messages, schema, _),) = model.calls
    sent = json.dumps([messages, schema])
    for added in ("rfc-editor.org", "#section-", "obsolete", '"url"'):
        assert added not in sent


def test_main_prints_each_link_and_marks_an_obsolete_source(setup, status_index, capsys):
    setup.result = answer_generator.GenerationResult(
        found=True, answer="Not found means 404.", cited=[STATUS_CHUNKS[1], STATUS_CHUNKS[0]]
    )
    assert main(["What does 404 mean?"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Not found means 404.",
        "",
        "Sources:",
        "  RFC 2616 section 10.4.5: 404 Not Found (rfc2616-s10.4.5-p0) [obsolete]",
        f"    {RFC2616_URL}",
        "  RFC 9110 section 15.5.5: 404 Not Found (rfc9110-s15.5.5-p0)",
        f"    {RFC9110_URL}",
    ]


def test_main_prints_no_link_or_mark_for_a_not_found_answer(setup, status_index, capsys):
    setup.result = answer_generator.GenerationResult(found=False, answer=None)
    assert main(["What does 404 mean?"]) == 0
    assert capsys.readouterr().out.splitlines() == [answer_generator.NOT_FOUND_ANSWER]
