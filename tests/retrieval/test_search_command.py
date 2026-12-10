import os

import pytest

from rfc_qa import paths
from rfc_qa.chunk import Chunk
from rfc_qa.retrieval import keyword_index, retriever
from rfc_qa.retrieval.search_command import main
from tests.conftest import TEST_SERVICE, build_vector_index, split_stderr, write_toml


def _chunk(number, section, title, text):
    return Chunk(f"rfc{number}-s{section}-p0", number, f"RFC {number}", "tcp", section, title, text)


CHUNKS = [
    _chunk(793, "3.4", "Establishing a connection", "The three-way handshake uses SYN segments."),
    _chunk(9293, "3.5", "Establishing a Connection", "The handshake reduces old duplicates."),
    _chunk(9110, "8.6", "Content-Length", "A sender SHOULD NOT send this field in some cases."),
    _chunk(9110, "1", "Introduction", "ECONNRESET appears only in this chunk of the index."),
]

QUERY_CONFIG: dict[str, dict[str, object]] = {
    "retrieval": {"limit": 5},
    "llm": {
        "model": "llama3.2",
        "base_url": "http://ollama.test:11434",
        "num_ctx": 8192,
        "max_answer_tokens": 512,
        "timeout_seconds": 30,
        "chars_per_token": 1.6,
    },
}


@pytest.fixture(autouse=True)
def config_dir(tmp_path, monkeypatch):
    """A query configuration whose Ollama is the fake one, selected through the environment."""
    directory = tmp_path / "config"
    directory.mkdir()
    write_toml(directory / "query.toml", QUERY_CONFIG)
    monkeypatch.setenv(paths.CONFIG_DIR_ENV, str(directory))
    return directory


@pytest.fixture
def index_path(tmp_path):
    return build_vector_index(CHUNKS, tmp_path / "index.db")


def _lines(output):
    return [line.split()[0] for line in output.splitlines() if not line.startswith(" ")]


# --- As a query retrieves ---


@pytest.fixture
def status_index(tmp_path):
    return build_vector_index(CHUNKS, tmp_path / "status.db", obsolete={793: [9293]})


@pytest.mark.parametrize(("text", "limit"), [("three-way handshake", 5), ("Content-Length field", 2)])
def test_default_search_prints_what_a_query_retrieves(index_path, capsys, text, limit):
    assert main([text, "--index", index_path, "--limit", str(limit)]) == 0
    expected = retriever.retrieve(index_path, text, limit, TEST_SERVICE)
    assert _lines(capsys.readouterr().out) == [result.chunk.chunk_id for result in expected]


def test_vector_method_is_the_default(index_path, capsys):
    assert main(["handshake", "--index", index_path]) == 0
    default = capsys.readouterr().out
    assert main(["handshake", "--index", index_path, "--method", "vector"]) == 0
    assert capsys.readouterr().out == default


def test_vector_search_without_ollama_prints_one_line_and_exits_1(index_path, fake_ollama, capsys):
    fake_ollama.reachable = False
    assert main(["Content-Length", "--index", index_path]) == 1
    assert capsys.readouterr() == (
        "",
        "Can't reach Ollama at http://ollama.test:11434. Start Ollama, for example with `ollama serve`.\n",
    )


def test_config_dir_selects_the_address(index_path, tmp_path, fake_ollama, capsys):
    other = tmp_path / "staging"
    other.mkdir()
    staging = {**QUERY_CONFIG, "llm": {**QUERY_CONFIG["llm"], "base_url": "http://staging:11434"}}
    write_toml(other / "query.toml", staging)
    fake_ollama.reachable = False
    assert main(["handshake", "--index", index_path, "--config-dir", str(other)]) == 1
    assert "Can't reach Ollama at http://staging:11434." in capsys.readouterr().err


def test_vector_search_with_a_missing_config_dir_fails(index_path, tmp_path, capsys):
    assert main(["handshake", "--index", index_path, "--config-dir", str(tmp_path / "nowhere")]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.count("\n") == 1


# --- By keyword ---


def test_keyword_search_works_without_ollama_or_configuration(
    index_path, fake_ollama, tmp_path, monkeypatch, capsys
):
    fake_ollama.reachable = False
    monkeypatch.setenv(paths.CONFIG_DIR_ENV, str(tmp_path / "nowhere"))
    assert main(["Content-Length", "--index", index_path, "--method", "keyword"]) == 0
    assert _lines(capsys.readouterr().out) == ["rfc9110-s8.6-p0"]
    assert fake_ollama.requests == []


def test_hybrid_search_prints_what_hybrid_retrieval_finds(index_path, capsys):
    assert main(["three-way handshake", "--index", index_path, "--method", "hybrid", "--limit", "3"]) == 0
    expected = retriever.retrieve(index_path, "three-way handshake", 3, TEST_SERVICE, method="hybrid")
    assert _lines(capsys.readouterr().out) == [result.chunk.chunk_id for result in expected]


def test_hybrid_search_without_ollama_fails(index_path, fake_ollama, capsys):
    fake_ollama.reachable = False
    assert main(["handshake", "--index", index_path, "--method", "hybrid"]) == 1
    assert "Start Ollama" in capsys.readouterr().err


def test_unknown_method_exits_2_with_usage(index_path, capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["handshake", "--index", index_path, "--method", "fuzzy"])
    assert excinfo.value.code == 2
    assert "usage:" in capsys.readouterr().err


# --- Output and the index's location ---


def test_cli_prints_results(index_path, capsys):
    assert main(["ECONNRESET", "--index", index_path]) == 0
    output = capsys.readouterr().out
    assert "rfc9110-s1-p0" in output
    assert "RFC 9110 section 1: Introduction" in output
    assert "ECONNRESET appears" in output


def test_cli_limit(index_path, capsys):
    assert main(["handshake", "--index", index_path, "--limit", "1"]) == 0
    assert capsys.readouterr().out.count("section") == 1


def test_cli_reports_no_matches(index_path, capsys):
    assert main(["zzzzqqqq", "--index", index_path, "--method", "keyword"]) == 0
    assert "No matches." in capsys.readouterr().out


def test_cli_missing_index_prints_one_line_and_exits_1(tmp_path, capsys):
    path = str(tmp_path / "missing.db")
    assert main(["handshake", "--index", path]) == 1
    assert capsys.readouterr() == ("", f"Index not found: {path!r}. Run rfc-ingest to build it.\n")


def test_cli_unreadable_index_prints_one_line_and_exits_1(tmp_path, capsys):
    path = tmp_path / "index.db"
    path.write_bytes(b"this is not a database at all, but it is long enough to be read")
    assert main(["handshake", "--index", str(path)]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.count("\n") == 1
    # Vector search reads how the index was embedded before it searches.
    assert err.startswith(f"Failed to read index {str(path)!r}: ")


def test_cli_unknown_option_exits_2_with_usage(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["--bogus", "x"])
    assert excinfo.value.code == 2
    assert "usage:" in capsys.readouterr().err


def _data_dir_with_index(path):
    path.mkdir()
    build_vector_index(CHUNKS, path / "index.db")
    return str(path)


def test_cli_data_dir_flag_finds_its_index(tmp_path, capsys):
    data_dir = _data_dir_with_index(tmp_path / "flag")
    assert main(["ECONNRESET", "--data-dir", data_dir]) == 0
    assert "rfc9110-s1-p0" in capsys.readouterr().out


def test_cli_data_dir_from_the_environment(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(paths.DATA_DIR_ENV, _data_dir_with_index(tmp_path / "env"))
    assert main(["ECONNRESET"]) == 0
    assert "rfc9110-s1-p0" in capsys.readouterr().out


def test_cli_index_flag_wins_over_the_data_directory(index_path, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "empty"))
    assert main(["ECONNRESET", "--index", index_path]) == 0
    assert "rfc9110-s1-p0" in capsys.readouterr().out


def test_cli_data_dir_without_an_index(tmp_path, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["handshake", "--data-dir", str(empty)]) != 0
    assert "Run rfc-ingest" in capsys.readouterr().err
    assert os.listdir(empty) == []


def test_long_excerpts_are_shortened():
    assert keyword_index.excerpt("word " * 100).endswith("...")


# --- -v ---


def test_cli_is_quiet_without_v(index_path, capsys):
    assert main(["handshake", "--index", index_path]) == 0
    assert capsys.readouterr().err == ""


def test_cli_v_leaves_output_unchanged_and_shows_no_detail(index_path, capsys):
    assert main(["handshake", "--index", index_path]) == 0
    quiet_out = capsys.readouterr().out
    assert main(["handshake", "--index", index_path, "-v"]) == 0
    captured = capsys.readouterr()
    assert captured.out == quiet_out
    # A search logs only detail, so -v adds nothing.
    assert captured.err == ""


def test_cli_vv_shows_the_search(index_path, capsys):
    assert main(["handshake", "--index", index_path, "-vv"]) == 0
    captured = capsys.readouterr()
    levels, other = split_stderr(captured.err)
    assert other == []
    assert set(levels) == {"DEBUG"}
    # Status-aware ranking, on by default, reorders the method's first 20 results.
    assert f"Searched {index_path!r} by vector (limit {retriever.STATUS_WINDOW}): 4 results" in captured.err


def test_cli_vv_failure_ends_with_the_error_once(tmp_path, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["handshake", "--data-dir", str(empty), "-vv"]) == 1
    captured = capsys.readouterr()
    message = f"Index not found: {str(empty / 'index.db')!r}. Run rfc-ingest to build it."
    levels, other = split_stderr(captured.err)
    # The data directory, then the configuration directory.
    assert levels == ["DEBUG", "DEBUG"]
    assert other == [message]
    assert captured.err.endswith(message + "\n")
    assert captured.out == ""


# --- Status-aware ranking on or off ---


@pytest.mark.parametrize("flags", [[], ["--status-aware"], ["--no-status-aware"]])
def test_status_flags_print_what_retrieval_finds(status_index, capsys, flags):
    assert main(["handshake connection", "--index", status_index, *flags]) == 0
    status_aware = {"--status-aware": True, "--no-status-aware": False}.get(next(iter(flags), ""))
    expected = retriever.retrieve(
        status_index, "handshake connection", 5, TEST_SERVICE, status_aware=status_aware
    )
    assert _lines(capsys.readouterr().out) == [result.chunk.chunk_id for result in expected]


def test_turned_off_keeps_the_obsolete_rfc_where_the_method_put_it(status_index, capsys):
    question = "three-way handshake SYN segments"
    assert main([question, "--index", status_index, "--no-status-aware", "--limit", "2"]) == 0
    assert _lines(capsys.readouterr().out)[0] == "rfc793-s3.4-p0"
    # Three chunks come from current RFCs, so the obsolete one falls out of the first 2.
    assert main([question, "--index", status_index, "--status-aware", "--limit", "2"]) == 0
    assert "rfc793-s3.4-p0" not in _lines(capsys.readouterr().out)


def test_keyword_with_status_needs_no_ollama(status_index, fake_ollama, capsys):
    fake_ollama.reachable = False
    assert (
        main(["handshake connection", "--index", status_index, "--method", "keyword", "--status-aware"]) == 0
    )
    assert _lines(capsys.readouterr().out)[0] == "rfc9293-s3.5-p0"
