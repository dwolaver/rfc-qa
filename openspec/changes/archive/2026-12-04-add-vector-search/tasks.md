# Tasks

## 1. Dependency, embedding client and fake Ollama

- [x] 1.1 Add `sqlite-vec` to `pyproject.toml`'s dependencies and pin it in `requirements.txt`. Verify
  that it installs on Python 3.12 and 3.14, and that `sqlite_vec.load()` succeeds on a
  `sqlite3` connection in both.
- [x] 1.2 Create `src/rfc_qa/embedding.py` (design Decision 1): `EmbeddingService`, `model_details`,
  `embed`, `heading_line` and `document_text`, with the network calls in `_get_json` and
  `_post_json`. Verify with `tests/test_embedding.py`: unreachable Ollama, timeout, model not
  installed, wrong number of vectors, a token count at the context, and the exact text of a chunk.
- [x] 1.3 Add `tests/fake_ollama.py` (design Decision 7) and a `fake_ollama` fixture in
  `tests/conftest.py` that patches the two network calls. It can be told to be unreachable, to time
  out, to reject a text as too long, or to report another digest. Verify that texts sharing words
  rank above texts that don't, in a test of the fake itself.

## 2. Vectors in the index

- [x] 2.1 Extend `keyword_index.build_index` to take the vectors and write `chunk_vectors` in the same
  file and transaction, normalized as float32 (design Decision 3). Update the module docstring.
  Verify with tests: one vector per chunk, no other file beside the index, and an existing index left
  unchanged with no temporary file when the build fails.
- [x] 2.2 Add `keyword_index.vector_search`. Verify with tests:
  - results are ordered by similarity, with ties broken by chunk ID
  - the first 5 of a 20-deep search equal a 5-deep one
  - the score is 1 minus the cosine distance
  - an index without `chunk_vectors` or `embedding_dimensions` raises `IndexUnavailableError`
    naming `rfc-ingest`
  - a missing index raises `IndexUnavailableError` without creating a file

## 3. Ingestion

- [x] 3.1 Add `base_url`, `timeout_seconds`, `document_prefix` and `query_prefix` to `[embedding_model]`
  in the packaged `ingest.toml`, with a comment for each, and validate them in `load_config`, with
  `OLLAMA_BASE_URL` over the address. Verify with tests: the environment variable replaces the
  address, an empty prefix is accepted, and a file without `base_url` fails naming it before any
  download.
- [x] 3.2 Embed in `run_ingestion` in the order of design Decision 4, and record the digest, the
  dimensions and both prefixes in the metadata. Verify with tests that use `fake_ollama`:
  - an unreachable Ollama fails with exit status 1 and leaves an existing index unchanged
  - a missing model fails before any download
  - a token limit above the model's context fails, reporting both numbers
  - a chunk too long to embed fails, naming the chunk and the model
  - an index built by ingestion reports the recorded embedding settings
- [x] 3.3 Move the existing ingestion tests onto `fake_ollama`, and verify that `pytest tests/ingestion`
  passes.

## 4. Retrieval, query and rfc-search

- [x] 4.1 Change `retriever.retrieve` to take an `EmbeddingService`, embed the question with the
  index's model and question prefix, check the model's digest, and call `vector_search`. A blank
  question returns `[]`. `METHOD` becomes `"vector"`. Verify with `tests/retrieval/test_retriever.py`
  against each scenario in the `passage-retrieval` delta.
- [x] 4.2 Pass the service from `query()`, and report a `ModelUnavailableError` from retrieval as
  `MODEL_UNAVAILABLE`. Update the comment for `llm.base_url` in the packaged `query.toml` to say the
  address is used for embedding the question too. Move `tests/test_query.py` onto `fake_ollama`, and
  verify that a query fails with `MODEL_UNAVAILABLE` when Ollama is unreachable at retrieval.
- [x] 4.3 Move `rfc-search` to `search_command:main` (design Decision 6) with `--method {vector,keyword}` and `--config-dir`,
  and remove `keyword_index.main`. Update the entry points in `pyproject.toml` and
  `tests/test_packaging.py`. Verify with tests:
  - by default it prints the same chunks, in the same order, as `retrieve` with the same limit
  - `--method keyword` works while Ollama is unreachable
  - vector search while Ollama is unreachable prints one line on standard error and exits with
    status 1
  - `--config-dir` selects the `query.toml` whose address is used

## 5. Scripts and the install test

- [x] 5.1 Give `scripts/score_retrieval.py` a `--config-dir` flag, build the service from `query.toml`,
  and exit with status 1 when the embedding model is unavailable. Verify with tests that the first
  line names `vector` and that an unreachable Ollama scores nothing and exits with status 1.
- [x] 5.2 Pass the service to `retrieve` in `scripts/score_answers.py`. Verify with tests that the run
  file records `retrieval_method` as `vector`, and that the v0.3.0 run file is still read.
- [x] 5.3 Serve `tests/fake_ollama.py` over `http.server` in `tests/test_install.py`, point
  `OLLAMA_BASE_URL` at it, and change the `rfc-query` assertion to Ollama's HTTP error. Verify that
  `RFC_QA_INSTALL_TESTS=1 pytest tests/test_install.py` passes on Python 3.12 and 3.14.

## 6. Documentation

- [x] 6.1 Update the README's quick start (`ollama pull nomic-embed-text`, and that `rfc-ingest` needs
  Ollama), `docs/usage.md` (`rfc-search`'s `--method` and `--config-dir`, ingestion needing Ollama,
  `retrieval_ms` including the question's embedding, and the `-v` example's module names),
  `docs/configuration.md` (the new ingestion settings and where queries take the address from),
  `docs/evaluation.md` (retrieval scoring needs Ollama, takes `--config-dir`, and names `vector`), and
  `docs/library.md` if an example no longer runs. Verify that `pytest tests/test_docs.py` passes and
  that each changed command example runs as written against the rebuilt index.
- [x] 6.2 Add `CHANGELOG.md` entries under [Unreleased]. Under Changed: retrieval ranks by meaning, and
  `rfc-ingest` needs Ollama with `nomic-embed-text`, so rebuild the index after upgrading. Under
  Added: `rfc-search --method` and `--config-dir`, and `score_retrieval.py --config-dir`. Verify that
  the entries sit under the existing headings.

## 7. Measurement against the real models

- [x] 7.1 Confirm that Ollama has `nomic-embed-text` (digest `0a109f422b47...`) and `llama3.2` (digest
  `a80c4f17acd5`). If either is missing or different, stop and ask the owner before pulling anything.
- [x] 7.2 Run `rfc-ingest` and record its time and the chunk count. Verify that `document_text`
  equals `compare_embeddings.chunk_text` for the `nomic-embed-text` variant on every chunk in the
  index.
- [x] 7.3 Run `python scripts/score_retrieval.py`. Verify that every rank matches the
  `nomic-embed-text` section of `eval/experiments/compare-embeddings-2026-12-03.txt`, or explain each
  one that differs. Compare the totals, per-kind hit@5 and the trap rate with the v0.3.0 baseline.
- [x] 7.4 Measure the median time of `vector_search` over the 33 answerable questions, excluding
  embedding the question, and verify that it is under 100 ms. Record the median `retrieval_ms` of
  real queries too.
- [x] 7.5 Run `python -m scripts.score_answers` with `llama3.2`. Compare its citation and abstention
  totals with v0.3.0 (15/33 cited correctly, 1 of 7 out-of-corpus declined), and keep the run
  uncommitted in the data directory. If any answer is an error outcome, stop and report it.
- [x] 7.6 Run the full test suite, pre-commit and `openspec validate add-vector-search --strict`, and
  verify that they pass, and that no committed file names a home directory.

## Workflow follow-up

- Open a pull request from `add-vector-search`, with the measurements from group 7 in its
  description. The `test`, `quality` and `secrets` checks must pass, and `archive-check` is expected
  to fail until the archive.
- The repository owner reviews the code, and CI runs on the pull request. Any changes are made in
  this change, before the archive.
- Archive the change on the same branch as the last step, which completes it.
- The repository owner then merges once CI still passes, so that the code, the specs and the archive
  land as one commit on `main`.
