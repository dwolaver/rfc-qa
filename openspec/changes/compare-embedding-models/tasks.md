# Tasks

## 1. Reading chunks from the index

- [x] 1.1 Add `read_chunks(path) -> list[Chunk]` to `src/rfc_qa/retrieval/keyword_index.py`, next to `read_section_texts`. It returns every chunk in index order and raises `IndexUnavailableError` when the index is missing or can't be read. Add tests beside the existing ones for `read_section_texts`. Verify with `pytest tests/retrieval/test_keyword_index.py`

## 2. The comparison script

- [x] 2.1 Write `scripts/compare_embeddings.py` with the pieces that need no Ollama, as design.md describes:
  - the table of variants, giving each one's model, chunk prefix, question prefix and whether chunks get their heading line;
  - the text embedded for a chunk and for a question;
  - unit-length normalization and ranking by dot product, with ties broken by chunk ID, returning `SearchResult`;
  - reciprocal rank fusion of two top-20 lists with k = 60;
  - the count of keyword misses that a ranking finds in its top 20 and top 5.

  Scoring and totals reuse `score_question` and `summarize` from `scripts/score_retrieval.py`. Verify with `pytest tests/scripts/test_compare_embeddings.py`
- [x] 2.2 Add the Ollama calls: model digests and context lengths, and `/api/embed` in batches of 32 with `truncate: false`. On a failed batch, retry its inputs one at a time to name the text that failed. Check each response's token count against the model's context. The address comes from `query.toml` or `OLLAMA_BASE_URL`. Verify with tests that replace the network calls: a missing model, a text too long, and a batch that fails
- [x] 2.3 Add the vector cache in `<data dir>/eval-runs/embeddings/`, with a header holding the model digest, prefixes, heading rule and the index file's SHA-256. Reuse vectors only when all of them match. Verify with tests for reuse, a rebuilt index, and a changed digest
- [x] 2.4 Add `main`: arguments for the variants to run (`--variant`, repeatable, defaulting to every variant in the table), `--data-dir`, `--golden` and `-v`. It checks labels before embedding, then prints a header (each variant's model, digest and prefixes; the index's chunk count and settings; the golden set's recorded path and SHA-256), each variant's and each hybrid's per-question ranks and totals, keyword search's totals, a side-by-side table of the totals, and the keyword misses each one finds. Exit status follows the `retrieval-evaluation` delta. Verify with tests for every scenario in the delta, including that the index is byte for byte unchanged after a run
- [x] 2.5 Run `pytest` and `pre-commit run --all-files`. Verify that both pass

## 3. Measuring

- [x] 3.1 **Pause point:** ask the repository owner to approve pulling `embeddinggemma`, `qwen3-embedding:0.6b` and `bge-m3`, giving each one's size and context length as Ollama's library lists them. Pull only the approved models, confirm each one's context with `ollama show`, and drop any candidate whose context is under 2,048 tokens
- [x] 3.2 Run the comparison with every variant against the current index. Verify that keyword search's totals in its output match the v0.3.0 baseline (hit@1 6/33, hit@5 17/33, MRR 0.30, trap rate 3/9), and that no text was truncated or rejected. Save the output to `eval/experiments/compare-embeddings-<date>.txt`, and confirm that no home directory appears in it
- [x] 3.3 Apply the model rule from design.md. If the choice isn't `nomic-embed-text`, run the no-heading and no-prefix variants for the chosen model too, and add them to the saved output
- [x] 3.4 Run the store comparison from design.md in a scratch virtual environment outside the repository, using the chosen variant's cached vectors. Record each store's Python 3.14 support, packages added and installed size, build time, file size and median top-20 query time, and confirm that each returns the same top 20 as the script. Apply the store rule
- [x] 3.5 Add a "Results" section to this change's design.md with the comparison table, the store measurements, the choice of model, variant and store, and how each rule decided it. Ask the repository owner to review the choice before the next task

## 4. Documentation

- [x] 4.1 Add a "Comparing embedding models" section to `docs/evaluation.md`: what the script measures, how to run it, what the hybrid in its output is and isn't, the cache, and a link to the saved result. Verify that the documented command runs as written, and that `pytest tests/test_docs.py` passes
- [x] 4.2 Update `docs/roadmap.md`:
  - list step 3's six changes under step 3;
  - name the chosen embedding model;
  - replace the chunk size open question with one that weighs the embedding model's context against the answer model's budget of 5 passages within `num_ctx`.

  Mirror the roadmap change in `README.md` if it shows the same text. Verify with `pytest tests/test_docs.py`
- [x] 4.3 Add an entry under `[Unreleased]` in `CHANGELOG.md`, under Added: a script that compares embedding models, and their hybrid with keyword search, on the golden set, with the result of the first comparison. Verify with `pytest tests/test_docs.py`

## 5. Integration

- [x] 5.1 Run `pytest`, with and without `RFC_QA_INSTALL_TESTS=1`, and `pre-commit run --all-files`. Verify that all pass, that the built wheel contains no file from `eval/` or `scripts/`, that `rfc-search` returns the same results as before for a sample query, and that no committed file names a home directory

## Workflow follow-up

- Open a pull request from `compare-embedding-models` with the comparison table and the chosen model and store in its description. The `test`, `quality` and `secrets` checks must pass, and `archive-check` is expected to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are made on this branch, in the active change, before the archive, and the checks must pass again.
- Archive the change on this branch as the last step, which updates the `retrieval-evaluation` spec and makes the change complete.
- The repository owner merges once CI still passes, so that the code, spec and archive land as one commit on `main`.
