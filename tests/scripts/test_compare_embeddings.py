import json
import os
import re
import textwrap
import zlib

import pytest
import requests

from rfc_qa import paths
from rfc_qa.chunk import Chunk
from rfc_qa.retrieval.keyword_index import SearchResult, build_index
from scripts import compare_embeddings
from scripts.compare_embeddings import (
    BATCH_SIZE,
    VARIANTS,
    ModelInfo,
    Ollama,
    Variant,
    cache_path,
    chunk_text,
    chunk_vectors,
    file_sha256,
    find_variant,
    fuse,
    main,
    normalize,
    question_text,
    rank_chunks,
    recovered,
)
from scripts.score_retrieval import Label, Question, Score
from tests.conftest import write_toml

CHUNK = Chunk("rfc9110-s15.5.5-p0", 9110, "HTTP Semantics", "http", "15.5.5", "404 Not Found", "No page.")
QUESTION = Question("not-found", "direct", "What does a 404 mean?", (Label(9110, "15.5.5", "q"),), ())


def _chunk(chunk_id, rfc=9110, section="1"):
    return Chunk(chunk_id, rfc, "Title", "http", section, "Heading", "Text.")


def _results(*chunk_ids):
    return [SearchResult(_chunk(chunk_id), 0.0) for chunk_id in chunk_ids]


def _ids(results):
    return [result.chunk.chunk_id for result in results]


# --- Variants and the text embedded (task 2.1) ---


def test_every_variant_in_the_table_has_a_unique_name():
    names = [variant.name for variant in VARIANTS]
    assert len(names) == len(set(names))
    assert names[0] == "nomic-embed-text"


def test_the_nomic_variants_measure_the_prefixes_and_the_heading():
    full, no_prefix, no_heading = (
        find_variant(f"nomic-embed-text{suffix}") for suffix in ("", "/no-prefix", "/no-heading")
    )
    assert (full.chunk_prefix, full.question_prefix, full.heading) == (
        "search_document: ",
        "search_query: ",
        True,
    )
    assert (no_prefix.chunk_prefix, no_prefix.question_prefix, no_prefix.heading) == ("", "", True)
    assert (no_heading.chunk_prefix, no_heading.heading) == ("search_document: ", False)
    assert {full.model, no_prefix.model, no_heading.model} == {"nomic-embed-text"}


def test_a_model_not_in_the_table_runs_with_no_prefixes():
    assert find_variant("all-minilm") == Variant("all-minilm", "all-minilm", "", "", True, in_table=False)


def test_a_chunk_is_embedded_with_its_prefix_and_heading_line():
    variant = find_variant("nomic-embed-text")
    assert chunk_text(variant, CHUNK) == "search_document: RFC 9110 section 15.5.5: 404 Not Found\nNo page."


def test_a_chunk_without_the_heading_is_its_text():
    assert chunk_text(find_variant("nomic-embed-text/no-heading"), CHUNK) == "search_document: No page."


def test_a_question_is_embedded_with_its_prefix():
    assert question_text(find_variant("nomic-embed-text"), QUESTION) == "search_query: What does a 404 mean?"
    assert question_text(find_variant("bge-m3"), QUESTION) == "What does a 404 mean?"


# --- Ranking (task 2.1) ---


def test_normalize_gives_unit_length():
    assert normalize([3.0, 4.0]) == [0.6, 0.8]
    assert normalize([0.0, 0.0]) == [0.0, 0.0]


def test_rank_by_similarity_with_ties_broken_by_chunk_id():
    chunks = [_chunk("c"), _chunk("b"), _chunk("a")]
    vectors = [[1.0, 0.0], [0.6, 0.8], [1.0, 0.0]]
    results = rank_chunks([1.0, 0.0], chunks, vectors)
    assert _ids(results) == ["a", "c", "b"]
    assert all(isinstance(result, SearchResult) for result in results)
    assert [result.score for result in results] == pytest.approx([1.0, 1.0, 0.6])


def test_ranking_keeps_the_search_depth():
    chunks = [_chunk(f"c{i:02}") for i in range(30)]
    assert len(rank_chunks([1.0], chunks, [[1.0]] * 30)) == 20


# --- Fusion (task 2.1) ---


def test_fused_rank_from_the_scenario():
    """One chunk ranks 1 by keyword search and is missing from the model's list; another ranks 2 in both."""
    vector = _results("v1", "both")
    keyword = _results("kw1", "both")
    fused = fuse(vector, keyword)
    assert _ids(fused)[0] == "both"
    assert _ids(fused).index("both") < _ids(fused).index("kw1")
    assert fused[0].score == pytest.approx(2 / 62)


def test_fusion_ties_are_broken_by_chunk_id():
    assert _ids(fuse(_results("b"), _results("a"))) == ["a", "b"]


def test_fusion_uses_only_each_lists_first_20():
    vector = _results(*(f"v{i:02}" for i in range(20)), "late")
    keyword = _results(*(f"k{i:02}" for i in range(20)), "late")
    fused = fuse(vector, keyword)
    assert "late" not in _ids(fused)
    assert len(fused) == 20


# --- Keyword misses found (task 2.1) ---


def test_recovered_question_from_the_scenario():
    """Keyword search misses a question; a model ranks it 3."""
    other = Question("other", "direct", "?", (Label(1, "1", "q"),), ())
    keyword = [Score(QUESTION, None), Score(other, None)]
    model = [Score(QUESTION, 3), Score(other, 12)]
    counts = recovered(keyword, model)
    assert (counts.misses, counts.found, counts.near_top) == (2, 2, 1)


def test_questions_keyword_search_finds_are_not_counted():
    counts = recovered([Score(QUESTION, 4)], [Score(QUESTION, 1)])
    assert (counts.misses, counts.found, counts.near_top) == (0, 0, 0)


# --- A fake Ollama ---

DIMENSIONS = 32


def fake_vector(text):
    """A bag of words, hashed into a few dimensions, so that texts sharing words are similar."""
    vector = [0.0] * DIMENSIONS
    for word in re.findall(r"\w+", text.lower()):
        vector[zlib.crc32(word.encode()) % DIMENSIONS] += 1.0
    return vector


class FakeOllama:
    """Answers /api/tags, /api/show and /api/embed for the installed models, and records each embed."""

    def __init__(self, models=("nomic-embed-text:latest",), context=2048):
        self.models = list(models)
        self.context = context
        self.embeds = []
        self.urls = []
        self.fail_batches = False
        self.too_long = None

    def get(self, url, timeout):
        self.urls.append(url)
        assert url.endswith("/api/tags")
        return {
            "models": [
                {"name": name, "model": name, "digest": f"digest-{name}", "size": 274_000_000}
                for name in self.models
            ]
        }

    def post(self, url, body, timeout):
        self.urls.append(url)
        if url.endswith("/api/show"):
            return {"model_info": {"general.architecture": "bert", "bert.context_length": self.context}}
        assert url.endswith("/api/embed")
        assert body["truncate"] is False
        texts = body["input"]
        self.embeds.append((body["model"], list(texts)))
        if self.fail_batches and len(texts) > 1:
            raise compare_embeddings.OllamaError("out of memory")
        if self.too_long is not None and any(self.too_long in text for text in texts):
            raise compare_embeddings.OllamaError("the input length exceeds the context length")
        tokens = sum(len(text.split()) + 2 for text in texts)
        return {"embeddings": [fake_vector(text) for text in texts], "prompt_eval_count": tokens}

    def embedded_texts(self):
        return [text for _, texts in self.embeds for text in texts]


@pytest.fixture
def ollama(monkeypatch):
    fake = FakeOllama()
    monkeypatch.setattr(compare_embeddings, "_get_json", fake.get)
    monkeypatch.setattr(compare_embeddings, "_post_json", fake.post)
    return fake


# --- Ollama calls (task 2.2) ---

OLLAMA = Ollama("http://localhost:11434", 10)


def test_model_info_reads_the_digest_size_and_context(ollama):
    info = compare_embeddings.model_info(OLLAMA, "nomic-embed-text")
    assert info == ModelInfo("nomic-embed-text", "digest-nomic-embed-text:latest", 274_000_000, 2048)


def test_a_long_context_is_capped(ollama):
    ollama.context = 32768
    assert compare_embeddings.model_info(OLLAMA, "nomic-embed-text").context == compare_embeddings.MAX_CONTEXT


def test_a_missing_model_names_ollama_pull(ollama):
    with pytest.raises(compare_embeddings.ComparisonError, match=r"Run `ollama pull bge-m3`"):
        compare_embeddings.model_info(OLLAMA, "bge-m3")


def test_an_unreachable_ollama_is_named(monkeypatch):
    def refuse(*args):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(compare_embeddings, "_get_json", refuse)
    with pytest.raises(
        compare_embeddings.ComparisonError, match=r"Can't reach Ollama at http://localhost:11434"
    ):
        compare_embeddings.model_info(OLLAMA, "nomic-embed-text")


MODEL = ModelInfo("nomic-embed-text", "digest", None, 2048)


def test_texts_are_embedded_in_batches_of_32(ollama):
    labeled = [(f"chunk c{i}", f"text {i}") for i in range(BATCH_SIZE + 5)]
    vectors = compare_embeddings.embed_all(OLLAMA, MODEL, labeled, "chunks")
    assert [len(texts) for _, texts in ollama.embeds] == [BATCH_SIZE, 5]
    assert len(vectors) == BATCH_SIZE + 5
    assert sum(value * value for value in vectors[0]) == pytest.approx(1.0, abs=1e-6)


def test_a_failed_batch_is_retried_one_at_a_time(ollama):
    ollama.fail_batches = True
    labeled = [(f"chunk c{i}", f"text {i}") for i in range(3)]
    vectors = compare_embeddings.embed_all(OLLAMA, MODEL, labeled, "chunks")
    assert [len(texts) for _, texts in ollama.embeds] == [3, 1, 1, 1]
    assert len(vectors) == 3


def test_a_text_too_long_is_named_with_the_model(ollama):
    ollama.too_long = "huge"
    labeled = [("chunk c0", "short"), ("chunk c1", "huge text"), ("chunk c2", "short")]
    with pytest.raises(compare_embeddings.ComparisonError) as excinfo:
        compare_embeddings.embed_all(OLLAMA, MODEL, labeled, "chunks")
    assert str(excinfo.value) == (
        "nomic-embed-text can't embed chunk c1 whole: the input length exceeds the context length."
    )


def test_a_token_count_at_the_context_is_taken_as_truncated(ollama):
    small = ModelInfo("nomic-embed-text", "digest", None, 4)
    with pytest.raises(
        compare_embeddings.ComparisonError, match=r"can't embed chunk c0 whole: it counted 4 tokens"
    ):
        compare_embeddings.embed_all(OLLAMA, small, [("chunk c0", "two words")], "chunks")


def test_a_response_without_one_vector_per_input_is_an_error(monkeypatch):
    monkeypatch.setattr(
        compare_embeddings,
        "_post_json",
        lambda url, body, timeout: {"embeddings": [], "prompt_eval_count": 1},
    )
    with pytest.raises(compare_embeddings.ComparisonError, match=r"one embedding for each input"):
        compare_embeddings.embed_all(OLLAMA, MODEL, [("chunk c0", "text")], "chunks")


def test_the_post_reports_ollamas_error_message(monkeypatch):
    class Response:
        status_code = 400

        def json(self):
            return {"error": "the input length exceeds the context length"}

    monkeypatch.setattr(requests, "post", lambda url, json, timeout: Response())
    with pytest.raises(
        compare_embeddings.OllamaError, match=r"^the input length exceeds the context length$"
    ):
        compare_embeddings._post_json("http://x/api/embed", {}, 1)


# --- The vector cache (task 2.3) ---

CHUNKS = [
    Chunk(
        "rfc9110-s15.5.5-p0", 9110, "HTTP Semantics", "http", "15.5.5", "404 Not Found", "No representation."
    ),
    Chunk("rfc9110-s8.6-p0", 9110, "HTTP Semantics", "http", "8.6", "Content-Length", "Body size in octets."),
    Chunk("rfc8446-s2.2-p0", 8446, "TLS 1.3", "tls", "2.2", "Resumption", "Session tickets resume sessions."),
    Chunk(
        "rfc9846-s2.2-p0", 9846, "TLS 1.3", "tls", "2.2", "Pre-Shared Key", "A ticket can resume a session."
    ),
]
NOMIC = find_variant("nomic-embed-text")


def _vectors(tmp_path, model=MODEL, variant=NOMIC, sha="sha"):
    return chunk_vectors(OLLAMA, model, variant, CHUNKS, sha, str(tmp_path))


def test_vectors_are_reused_while_nothing_changes(ollama, tmp_path):
    first = _vectors(tmp_path)
    calls = len(ollama.embeds)
    second = _vectors(tmp_path)
    assert len(ollama.embeds) == calls
    assert (first.cached, second.cached) == (False, True)
    assert second.vectors == first.vectors
    assert (second.longest_chunk, second.longest_tokens) == (first.longest_chunk, first.longest_tokens)


def test_a_rebuilt_index_embeds_again(ollama, tmp_path):
    _vectors(tmp_path)
    calls = len(ollama.embeds)
    assert not _vectors(tmp_path, sha="rebuilt").cached
    assert len(ollama.embeds) > calls


def test_a_changed_digest_embeds_again(ollama, tmp_path):
    _vectors(tmp_path)
    assert not _vectors(tmp_path, model=ModelInfo("nomic-embed-text", "new digest", None, 2048)).cached


def test_changed_prefixes_or_heading_embed_again(ollama, tmp_path):
    _vectors(tmp_path)
    for changed in (
        Variant(NOMIC.name, NOMIC.model, "other: ", NOMIC.question_prefix),
        Variant(NOMIC.name, NOMIC.model, NOMIC.chunk_prefix, NOMIC.question_prefix, heading=False),
    ):
        assert not _vectors(tmp_path, variant=changed).cached


def test_an_unreadable_cache_embeds_again(ollama, tmp_path):
    _vectors(tmp_path)
    with open(cache_path(str(tmp_path), NOMIC), "wb") as file:
        file.write(b"not a header\n")
    assert not _vectors(tmp_path).cached


def test_each_variant_has_its_own_cache_file(tmp_path):
    names = {os.path.basename(cache_path(str(tmp_path), variant)) for variant in VARIANTS}
    assert len(names) == len(VARIANTS)
    assert "qwen3-embedding_0.6b.vectors" in names
    assert os.path.dirname(cache_path(str(tmp_path), NOMIC)) == str(tmp_path / "eval-runs" / "embeddings")


def test_the_chunks_likeliest_to_be_longest_are_embedded_alone(ollama, tmp_path, monkeypatch):
    monkeypatch.setattr(compare_embeddings, "PROBED_CHUNKS", 2)
    vectors = _vectors(tmp_path)
    by_estimate = sorted(CHUNKS, key=lambda c: -compare_embeddings.estimated_tokens(chunk_text(NOMIC, c)))
    assert ollama.embeds[:2] == [
        ("nomic-embed-text", [chunk_text(NOMIC, chunk)]) for chunk in by_estimate[:2]
    ]
    assert len(ollama.embeds[2][1]) == len(CHUNKS)
    probed = {chunk.chunk_id: len(chunk_text(NOMIC, chunk).split()) + 2 for chunk in by_estimate[:2]}
    assert (vectors.longest_chunk, vectors.longest_tokens) == max(probed.items(), key=lambda item: item[1])


def test_punctuation_counts_toward_the_estimate():
    assert compare_embeddings.estimated_tokens("a = b / c") == 5


# --- The command (task 2.4) ---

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
expected = [{ rfc = 9110, section = "8.6", quote = "Body size in octets." }]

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
    build_index(CHUNKS, {"embedding_model_name": "test"}, str(directory / paths.INDEX_FILE))
    return str(directory)


@pytest.fixture
def golden(tmp_path):
    path = tmp_path / "golden.toml"
    path.write_text(textwrap.dedent(GOLDEN))
    return str(path)


def _run(data_dir, golden, *variants):
    return main(
        ["--data-dir", data_dir, "--golden", golden, *(arg for v in variants for arg in ("--variant", v))]
    )


def _section(out, name):
    """The lines of one ranking's section in the output."""
    return out.split(f"== {name} ==\n", 1)[1].split("\n== ", 1)[0]


def test_two_variants_are_reported_separately(ollama, data_dir, golden, capsys):
    assert _run(data_dir, golden, "nomic-embed-text", "nomic-embed-text/no-prefix") == 0
    out, err = capsys.readouterr()
    assert err == ""
    for name in ("keyword", "nomic-embed-text", "nomic-embed-text/no-prefix"):
        section = _section(out, name)
        for question_id in ("not-found", "body-size", "resumption"):
            assert re.search(rf"^{question_id} ", section, re.MULTILINE)
        assert "quic" not in section
        assert re.search(r"^hit@1  \d/3 \(.*MRR .* trap rate \d/1", section, re.MULTILINE)
        assert re.search(r"^direct +\d/2", section, re.MULTILINE)
    for name in ("nomic-embed-text + keyword", "nomic-embed-text/no-prefix + keyword"):
        assert "hit@5" in _section(out, name)


def test_the_comparison_table_lists_keyword_then_models_then_hybrids(ollama, data_dir, golden, capsys):
    assert _run(data_dir, golden, "nomic-embed-text", "nomic-embed-text/no-prefix") == 0
    rows = _section(capsys.readouterr().out, "Comparison").strip().splitlines()[1:]
    assert [row.split("  ")[0] for row in rows] == [
        "keyword",
        "nomic-embed-text",
        "nomic-embed-text/no-prefix",
        "nomic-embed-text + keyword",
        "nomic-embed-text/no-prefix + keyword",
    ]
    assert rows[0].endswith("-")
    assert re.search(r"\d/\d, \d/\d$", rows[1])


def test_the_header_records_what_was_compared(ollama, data_dir, golden, capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    out = capsys.readouterr().out
    assert out.startswith("Embedding comparison on 3 questions (search depth 20, fusion k = 60")
    assert "Index   ~/data/index.db: 4 chunks; embedding_model_name = test\n" in out
    assert f"Golden  ~/golden.toml: SHA-256 {file_sha256(golden)}\n" in out
    assert (
        "  nomic-embed-text: nomic-embed-text, digest digest-nomic-embed-text:latest, 274 MB, context 2048\n"
        in out
    )
    assert '    chunk prefix "search_document: ", question prefix "search_query: "; heading line yes\n' in out
    assert str(tmp_path) not in out


def test_a_model_not_in_the_table_is_reported_without_prefixes(ollama, data_dir, golden, capsys):
    ollama.models.append("all-minilm:latest")
    assert _run(data_dir, golden, "all-minilm") == 0
    assert "    no prefixes (not in the variant table); heading line yes\n" in capsys.readouterr().out


def test_the_index_is_unchanged(ollama, data_dir, golden):
    index = os.path.join(data_dir, paths.INDEX_FILE)
    with open(index, "rb") as file:
        before = file.read()
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    with open(index, "rb") as file:
        assert file.read() == before


def test_only_answerable_questions_are_embedded(ollama, data_dir, golden):
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    texts = ollama.embedded_texts()
    assert "search_query: What does 404 not found mean?" in texts
    assert not any("QUIC" in text for text in texts)


def test_a_rerun_reuses_the_chunk_vectors(ollama, data_dir, golden, capsys):
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    first = capsys.readouterr().out
    ollama.embeds.clear()
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    second = capsys.readouterr().out
    assert all(texts[0].startswith("search_query: ") for _, texts in ollama.embeds)
    assert "reused from the cache" in second
    assert _section(second, "Comparison") == _section(first, "Comparison")


def test_a_missing_model_stops_before_embedding(ollama, data_dir, golden, capsys):
    assert _run(data_dir, golden, "nomic-embed-text", "bge-m3") == 1
    out, err = capsys.readouterr()
    assert (out, err) == ("", "Model 'bge-m3' isn't installed in Ollama. Run `ollama pull bge-m3`.\n")
    assert ollama.embeds == []


def test_a_chunk_too_long_names_the_model_and_chunk(ollama, data_dir, golden, capsys):
    ollama.too_long = "octets"
    assert _run(data_dir, golden, "nomic-embed-text") == 1
    err = capsys.readouterr().err
    assert err == (
        "nomic-embed-text can't embed chunk rfc9110-s8.6-p0 whole: "
        "the input length exceeds the context length.\n"
        "Nothing was scored for nomic-embed-text.\n"
    )


def test_a_label_problem_stops_before_calling_ollama(ollama, data_dir, golden, capsys):
    with open(golden, "a") as file:
        file.write(
            '\n[[question]]\nid = "gone"\nkind = "direct"\nquestion = "?"\n'
            'expected = [{ rfc = 9110, section = "99", quote = "x" }]\n'
        )
    assert _run(data_dir, golden, "nomic-embed-text") == 1
    err = capsys.readouterr().err
    assert "question 'gone': RFC 9110 section 99 isn't in the index." in err
    assert err.endswith("Nothing was scored. Fix the labels, or rebuild the index with rfc-ingest.\n")
    assert ollama.urls == []


def test_a_missing_index_exits_1(ollama, tmp_path, golden, capsys):
    assert _run(str(tmp_path / "empty"), golden, "nomic-embed-text") == 1
    assert "Run rfc-ingest to build it." in capsys.readouterr().err
    assert ollama.urls == []


def test_ollama_base_url_replaces_the_configured_address(ollama, data_dir, golden, monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://elsewhere:1234")
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    assert all(url.startswith("http://elsewhere:1234/api/") for url in ollama.urls)


def test_the_address_comes_from_the_query_configuration(ollama, data_dir, golden, monkeypatch, tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    write_toml(
        config_dir / paths.QUERY_CONFIG_FILE,
        {
            "retrieval": {"limit": 5},
            "llm": {
                "model": "llama3.2",
                "base_url": "http://configured:4321",
                "num_ctx": 8192,
                "max_answer_tokens": 512,
                "timeout_seconds": 30,
            },
        },
    )
    monkeypatch.setenv(paths.CONFIG_DIR_ENV, str(config_dir))
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    assert all(url.startswith("http://configured:4321/api/") for url in ollama.urls)


def test_every_variant_runs_by_default(ollama, data_dir, golden, capsys):
    ollama.models += ["embeddinggemma:latest", "qwen3-embedding:0.6b", "bge-m3:latest"]
    assert main(["--data-dir", data_dir, "--golden", golden]) == 0
    out = capsys.readouterr().out
    for variant in VARIANTS:
        assert f"== {variant.name} ==" in out
        assert f"== {variant.name} + keyword ==" in out


def test_v_logs_progress(ollama, data_dir, golden, capsys):
    assert main(["--data-dir", data_dir, "--golden", golden, "--variant", "nomic-embed-text", "-v"]) == 0
    assert "Embedded 4 of 4 chunks with nomic-embed-text" in capsys.readouterr().err


def test_the_cache_header_is_json(ollama, data_dir, golden):
    assert _run(data_dir, golden, "nomic-embed-text") == 0
    with open(cache_path(data_dir, NOMIC), "rb") as file:
        header = json.loads(file.readline())
    assert header["key"]["model"] == "nomic-embed-text"
    assert header["key"]["index_sha256"] == file_sha256(os.path.join(data_dir, paths.INDEX_FILE))
    assert (header["count"], header["dimensions"]) == (4, DIMENSIONS)
