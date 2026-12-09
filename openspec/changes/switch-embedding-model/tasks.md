# Tasks

## 1. Preconditions

- [x] 1.1 Confirm that the data directory's index is still the one the 2026-12-09 comparison used.
  - The index has 5,261 chunks, `nomic-embed-text` with digest `0a109f422b47`, a target of 1,100
    tokens and at most 1,760 characters per chunk.
  - `eval/golden.toml` has the SHA-256 recorded in
    `eval/experiments/compare-candidates-2026-12-09.txt`.
  - Ollama has `embeddinggemma` with digest `85462619ee72`, and `nomic-embed-text` with
    `0a109f422b47`.
  - `python -m scripts.score_retrieval` reproduces hit@1 28/80, hit@5 53/80, MRR 0.48 and trap rate
    1/16.

  If anything differs, stop and report it.

## 2. The heading setting in ingestion

- [x] 2.1 In `src/rfc_qa/embedding.py`, give the document text the heading setting (design Decision
  1). `line` keeps today's text. `title` gives `<document prefix>title: <heading> | text: <text>`.
  Verify with tests for spec scenarios "Text embedded for a chunk" and "Heading in the title field".
  Also add a test that ingestion's text matches `scripts/compare_embeddings.chunk_text` for
  `nomic-embed-text` and for `embeddinggemma/title` (design Decision 2).
- [x] 2.2 In `src/rfc_qa/ingestion/ingest.py`, read `embedding_model.heading`, require `line` or
  `title`, embed with it, and record it in the index's metadata as `embedding_heading` (design
  Decision 3). Update the test configuration in `tests/ingestion/test_ingest.py` and any other test
  `ingest.toml`.
  Verify with tests for:
  - spec scenarios "No heading setting" and "Unknown heading setting", each failing before anything
    is downloaded or embedded;
  - the setting recorded in the metadata;
  - an index without `embedding_heading` still being retrieved from.
- [x] 2.3 Update ARCHITECTURE.md where it describes this:
  - the chunk text in the ingestion flow;
  - `embedding.document_text`;
  - the `ingest.toml` configuration table, with a new `embedding_model.heading` row;
  - the metadata keys.

  Verify with `pytest tests/test_docs.py` and by reading each passage against the code.

## 3. The packaged configuration

- [x] 3.1 Set the packaged `src/rfc_qa/config/ingest.toml` to:
  - `name = "embeddinggemma"`;
  - `document_prefix = ""`;
  - `query_prefix = "task: search result | query: "`;
  - `heading = "title"`, with a comment giving both values.

  Keep `max_tokens = 2048`, `chars_per_token = 1.6` and `target_chunk_tokens = 1100` (design
  Decision 4). Next to `chars_per_token`, note that it was measured with `nomic-embed-text`'s
  tokenizer and that the chunk-size change measures it again.
  Update `test_real_config_loads` to match.
  Verify with `pytest tests/ingestion`, and with a test for spec scenario "Packaged configuration
  recorded", run against the fake Ollama.
- [x] 3.2 Change the README and `docs/usage.md` to pull and name `embeddinggemma` instead of
  `nomic-embed-text`. Say that an index built before this change keeps working until `rfc-ingest`
  runs again. Leave the usage guide's log example for task 5.2. Leave the earlier baselines' rerun
  steps in `docs/baselines.md` alone, because they run at their own tags. Verify with
  `pytest tests/test_docs.py`.
- [x] 3.3 In ARCHITECTURE.md, update the configuration table's defaults for the model name and both
  prefixes. Verify with `pytest tests/test_docs.py`.

## 4. The comparison script's roles

- [x] 4.1 In `scripts/compare_embeddings.py`, make `embeddinggemma/title` the current variant, at
  the top of the table. Make `nomic-embed-text` and the three candidates tested in #51 information
  (design Decision 7). Update the docstring.
  Verify with updated role tests in `tests/scripts/test_compare_embeddings.py`. Check that a run
  with every entry has no tested candidates and ends with "Outcome: nothing was tested, so
  embeddinggemma/title stays."
- [x] 4.2 In `docs/evaluation.md`'s "Comparing embedding models" reading guide, give the new current
  variant. Note under "Testing more candidates" that its roles table records the roles as #51 ran
  them. In ARCHITECTURE.md's script section, update the roles. Verify with
  `pytest tests/test_docs.py`.

## 5. Rebuild the index and measure it

- [x] 5.1 Copy the data directory's `index.db` to `index-nomic-embed-text.db` beside it. Then run
  `rfc-ingest -v` with the packaged configuration. Verify that:
  - it reports 59 RFCs, 5,261 chunks and a largest chunk of at most 1,760 characters;
  - the index records `embeddinggemma`, digest `85462619ee72`, an empty document prefix, the
    question prefix `task: search result | query: ` and heading `title`.
- [x] 5.2 Update the log example in `docs/usage.md` from this run: the model, digest and chunk
  counts. Verify with `pytest tests/test_docs.py`.
- [x] 5.3 Run `python -m scripts.score_retrieval`. Verify that every question's rank matches the
  `embeddinggemma/title+status` section of `eval/experiments/compare-candidates-2026-12-09.txt`:
  hit@1 30/80, hit@5 60/80, MRR 0.52, trap rate 2/16 and stale exposure 0/16. If any rank differs,
  stop and follow design Decision 5 before going on. Save the output as
  `eval/experiments/retrieval-embeddinggemma-<date>.txt`.
- [x] 5.4 Run `python -m scripts.score_retrieval --method hybrid` and keep its totals for
  information (design Decision 5). Add them to the same file.
- [x] 5.5 Run `python -m scripts.score_answers` with `llama3.2`. Record three counts, against the
  v0.4.0 rescore:
  - answers citing an expected section;
  - out-of-corpus questions declined;
  - stale citations.

  Save its report as `eval/experiments/answers-embeddinggemma-<date>.txt`, without the run file.
- [x] 5.6 Check that neither saved file names a home directory. Verify with `grep`.

## 6. Documentation of the outcome

- [x] 6.1 In `docs/evaluation.md`, add a section on the switch:
  - the reproduction check;
  - the hybrid totals for information;
  - the answer run's three counts, against the v0.4.0 rescore;
  - links to both files in `eval/experiments/`.

  Say that correctness waits for the step 4 release baseline. Verify with `pytest tests/test_docs.py`.
- [x] 6.2 In `docs/roadmap.md`:
  - add this change as step 4's change 4, complete with its outcome;
  - change change 3's follow-up bullet to point to it;
  - renumber the cloud model, abstention and release to 5, 6 and 7;
  - update their dependencies, so that the cloud model depends on change 4, because the embedding
    model shares the node.

  Verify with `pytest tests/test_docs.py`.
- [x] 6.3 Update ARCHITECTURE.md's key decisions, each set to Review needed, with Current and Last
  reviewed left alone:
  - The vector search decision now names `embeddinggemma` with the heading in the title field. Its
    evidence is #51's test. Its assumptions are:
    - the 80-question set;
    - the Gemma Terms of Use, with weights pulled through Ollama and not redistributed;
    - 622 MB, and 17.0 ms per question.
  - The decision that the index records how chunks were embedded adds the heading setting.
  - The `chars_per_token` decision no longer holds its "same embedding model" assumption, until the
    chunk-size change.

  Also update the overview, the module notes and the diagram labels that name `nomic-embed-text`.
  Leave the check line unchanged. Verify with `pytest tests/test_docs.py` and with
  `grep -n nomic ARCHITECTURE.md`: what remains is only history or the comparison script.
- [x] 6.4 Add an entry to `CHANGELOG.md` under `[Unreleased]`, under Changed:
  - ingestion embeds with `embeddinggemma`, the heading in its title field;
  - `rfc-ingest` needs `ollama pull embeddinggemma`, and the index must be rebuilt;
  - **breaking:** a custom `ingest.toml` needs `embedding_model.heading`, `line` or `title`;
  - the retrieval gain, hit@5 60/80 against 53/80.

  Verify that it sits under the existing heading.

## 7. Final checks

- [x] 7.1 Run `pytest`, `pre-commit run --all-files` with the venv on `PATH`, and `openspec validate
  switch-embedding-model --strict`. Verify that all pass, and that no committed file names a home
  directory.

## Workflow follow-up

- Open a pull request from `switch-embedding-model` with the reproduction check and answer counts in
  its description. The `test`, `quality` and `secrets` checks must pass, and `archive-check` is
  expected to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are
  made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete and syncs
  its delta spec into `rfc-ingestion`. In the same commit, repoint ARCHITECTURE.md's two links to
  this change's design to the archived design.
- The repository owner then merges as long as CI still passes, so that the code, spec and archive
  land as one commit on `main`.
