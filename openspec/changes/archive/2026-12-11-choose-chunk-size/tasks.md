# Tasks

## 1. Preconditions

- [x] 1.1 Confirm that the data directory's index is the one #52 built.
  - It has 5,261 chunks, `embeddinggemma` with digest `85462619ee72`, heading `title`, and
    `max_chunk_chars` 1,760.
  - Ollama has `embeddinggemma` with that digest, and `llama3.2`.
  - `python -m scripts.score_retrieval` reproduces hit@1 30/80, hit@5 60/80, MRR 0.52 and trap rate
    2/16.

  If anything differs, stop and report it.

## 2. The shared test module

- [x] 2.1 Move the role constants, `Ranking`, `sign_test_p`, `GainsAndLosses`, `gains_and_losses`,
  `fixed_sequence`, `in_sequence`, `guardrails` and `format_test` from
  `scripts/compare_embeddings.py` into `scripts/candidate_test.py` (design Decision 5).
  - `in_sequence` takes the declared order as an argument.
  - `format_test` takes the noun it reports ("variant" or "size") as an argument.
  - `compare_embeddings.py` imports them and passes `VARIANTS` and "variant", so its output doesn't
    change.

  Verify that `pytest tests/scripts/test_compare_embeddings.py` passes without changed expectations.
  Add tests in `tests/scripts/test_candidate_test.py` for `in_sequence` with an explicit order and
  for `format_test` with "size".

## 3. The longest-chunk probe

- [x] 3.1 In `scripts/compare_embeddings.py`, make `estimated_tokens` count every digit as one token
  (design Decision 8). Verify with a test that a chunk of bit strings, such as a line of RFC 7541's
  Huffman table, outranks a prose chunk of the same length. Also verify that the cache key is
  unchanged.
- [x] 3.2 Run `python -m scripts.compare_embeddings --variant embeddinggemma/title` on the current
  index with the cache cleared for that variant. Verify that spec scenario "Huffman code table"
  holds: it reports `rfc7541-sB-p9` with 1,166 tokens. Keep the output for task 7.4.

## 4. The token count

- [x] 4.1 In `src/rfc_qa/generation/answer_generator.py`, move the passage text, its header line and
  its chunk text, into a function that `build_messages` calls (design Decision 7). Verify that
  `pytest tests/generation` passes unchanged.
- [x] 4.2 Add `scripts/count_tokens.py` (design Decision 7). It:
  - takes `--data-dir`, `--config-dir` and `-v`;
  - counts every chunk, in a fixed shuffled order, with the index's embedding model and with the
    answer model;
  - recounts the 10 longest chunks for each model;
  - reports each model's longest chunk, its length in characters, and the ratio.

  Verify with tests against a fake Ollama for:
  - spec scenarios "Current index" and "Model not installed";
  - the separator subtraction, and an error when the separator can't be counted;
  - a recount that differs, which stops with status 1;
  - the text it counts matching ingestion's `document_text` and the prompt's passage text.
- [x] 4.3 In `docs/evaluation.md`, add a short section on counting tokens: what each count is of,
  how the ratio is derived, and how long a run takes. Verify with `pytest tests/test_docs.py`.

## 5. The settings' new form

- [x] 5.1 In `src/rfc_qa/ingestion/ingest.py`, replace `target_chunk_tokens` with `max_chunk_chars`
  (design Decision 1).
  - Check `max_chunk_chars / chars_per_token ≤ embedding_model.max_tokens`.
  - Record `max_chunk_chars` and `chars_per_token`, but no token target, in the index.
  - Fail on a file that sets `target_chunk_tokens`, naming `max_chunk_chars`.

  Update every test `ingest.toml`, including the install test's packaged-defaults run.
  Verify with tests for spec scenarios "Limit derived from configuration", "Target exceeds the model
  limit", "Invalid configuration", "Token target from before this change" and "Configuration read
  from the index".
- [x] 5.2 In `src/rfc_qa/query.py`, read the required `llm.chars_per_token`, and count each passage
  as `ceil(max_chunk_chars / llm.chars_per_token)`, with `max_chunk_chars` from the index (design
  Decision 2). Verify with tests for spec scenarios:
  - "No characters-per-token ratio";
  - "Budget too large";
  - "Passage counted with the answer model's ratio";
  - "Index from before this change";
  - "Index without a maximum chunk size".
- [x] 5.3 Set the packaged configuration to the new form, with provisional ratios that task 7.3
  replaces:
  - in `ingest.toml`, `max_chunk_chars = 1760` and `chars_per_token = 1.4`;
  - in `query.toml`, `llm.chars_per_token = 2.1`.

  Rewrite the comments so that each ratio describes one model's tokenizer, and remove the 576-token
  claim. Update the budget arithmetic comment in `query.toml`. Verify with `test_real_config_loads`
  and the packaging tests, and with `RFC_QA_INSTALL_TESTS=1 pytest tests/test_install.py`.
- [x] 5.4 Update `docs/configuration.md` and ARCHITECTURE.md where they describe these settings:
  - the configuration tables for `ingest.toml` and `query.toml`;
  - the maximum chunk size sentence;
  - the metadata keys and `IngestConfig`;
  - the query flow's budget step and its diagram label;
  - the `INDEX_UNAVAILABLE` error row.

  Verify with `pytest tests/test_docs.py` and by reading each passage against the code.

## 6. The chunk-size comparison

- [x] 6.1 Add `scripts/compare_chunk_sizes.py` (design Decisions 3 and 4). It:
  - takes the data directories as arguments, plus `--golden`, `--config-dir` and `-v`;
  - checks that the indexes differ only in chunk size;
  - identifies each index by its `max_chunk_chars` and gives it its role from `SIZES`;
  - scores each index as `score_retrieval.py` does, with distinct sections in the first 5 and the
    time per question;
  - prints a header, each size's totals and the test, through `candidate_test`;
  - names the outcome.

  Verify with tests over small indexes built in the tests, with a fake Ollama, for every scenario
  in the spec's chunk-size requirements, including "Two indexes of one size" and "Both pass with
  equal hit@5".
- [x] 6.2 In `docs/evaluation.md`, add a reading guide for the chunk-size comparison, and the steps
  to build the five indexes in `chunk-sizes/<size>/`. Add the script to ARCHITECTURE.md's scripts
  section. Verify with `pytest tests/test_docs.py`.

## 7. Build and measure

- [x] 7.1 For each of 880, 1,320, 1,760, 2,200 and 2,640 characters:
  - copy `rfcs/` into `chunk-sizes/<size>/` in the data directory;
  - write an `ingest.toml` that differs from the packaged one only in `max_chunk_chars`;
  - run `rfc-ingest -v --config <file> --data-dir <dir>`.

  Verify the chunk counts: 9,232, 6,526, 5,261, 4,577 and 4,183. If 2,640 fails to embed a chunk
  whole, stop and report it (design, Risks).
- [x] 7.2 Run `python -m scripts.count_tokens` on each of the five indexes, in the background. Save
  the reports as `eval/experiments/chunk-tokens-<date>.txt`. Verify that every recount matched.
- [x] 7.3 Set the packaged ratios from the counts (design Decision 2): the lowest ratio across the
  five sizes, for each model, rounded down to one decimal place.
  - Check that the outcome's size still fits both limits.
  - Update the comments, `docs/configuration.md` and the configuration tables in ARCHITECTURE.md if
    the values differ from task 5.3's.

  Verify with `pytest`.
- [x] 7.4 Run `python -m scripts.compare_chunk_sizes` on the five directories. Verify that the
  1,760 index's ranks match task 1.1's. Save the output, with task 3.2's probe output, as
  `eval/experiments/compare-chunk-sizes-<date>.txt`.
- [x] 7.5 Run `python -m scripts.score_answers --data-dir` on the 1,760, 880 and 2,640 indexes
  (design Decision 6). For each, record:
  - answers citing an expected section;
  - out-of-corpus questions declined;
  - stale citations;
  - the median prompt tokens.

  Mark any guardrail a passing size trips. Save the three reports as
  `eval/experiments/answers-chunk-sizes-<date>.txt`, without the run files.
- [x] 7.6 If the outcome is a new size with a guardrail mark, or both tested sizes passed, stop and
  ask the owner to decide before going on. Record the decision in the experiment file. Check that
  no saved file names a home directory, with `grep`.

## 8. Apply the outcome

- [x] 8.1 Copy the data directory's `index.db` aside. Set the packaged `max_chunk_chars` to the
  outcome's size, which stays 1,760 if no size passed. Run `rfc-ingest -v` with the packaged
  configuration (design Decision 9). Verify the chunk count matches the outcome's comparison index.
- [x] 8.2 Run `python -m scripts.score_retrieval`. Verify that every question's rank matches the
  outcome's section of the comparison output. If any rank differs, stop and report it.
- [x] 8.3 Update the log example in `docs/usage.md` and any chunk counts the docs give, if the size
  changed. Verify with `pytest tests/test_docs.py`.

## 9. Documentation of the outcome

- [x] 9.1 In `docs/evaluation.md`, add a section on the chunk-size comparison:
  - each size's totals and distinct sections in the first 5;
  - the test and its outcome;
  - the answer runs' counts and median prompt tokens;
  - the token counts and the ratios set;
  - links to the files in `eval/experiments/`.

  Verify with `pytest tests/test_docs.py`.
- [x] 9.2 In `docs/roadmap.md`:
  - add this change as step 4's change 5, complete with its outcome;
  - renumber the cloud model, abstention and release to 6, 7 and 8, and update their dependencies,
    so that the cloud model depends on change 5;
  - remove chunk size from "Decisions for later", and add overlap and section merging there, for
    later investigation;
  - correct the 576-token figure.

  Verify with `pytest tests/test_docs.py` and `grep -rn 576 docs ARCHITECTURE.md src`, which finds
  nothing about chunk tokens.
- [x] 9.3 Update ARCHITECTURE.md's key decisions. Set each one below to Review needed, with Current
  and Last reviewed left alone, and the check line unchanged:
  - **Chunk size is a character limit derived from `ingest.toml`:** it is now set directly, and
    checked with the embedding model's ratio.
  - **`chars_per_token` is 1.6:** it is now the measured embedding ratio, and the answer model has
    its own.
  - **The prompt budget is checked using `target_chunk_tokens`:** it now uses `max_chunk_chars` and
    `llm.chars_per_token`.

  Add a key decision with status New for the chosen chunk size, with its evidence and assumptions,
  linking this change's design. Verify with `pytest tests/test_docs.py`.
- [x] 9.4 Add entries to `CHANGELOG.md` under `[Unreleased]`:
  - under Changed, the chunk size outcome, and the index rebuild if the size changed;
  - under Changed, marked breaking, `max_chunk_chars` replacing `target_chunk_tokens` in
    `ingest.toml`, with how to convert;
  - under Changed, marked breaking, the new required `llm.chars_per_token` in `query.toml`;
  - under Fixed, the comparison's longest-chunk report.

  Verify that they sit under the existing headings.

## 10. Final checks

- [x] 10.1 Run `RFC_QA_INSTALL_TESTS=1 pytest`, `pre-commit run --all-files` with the venv on
  `PATH`, and `openspec validate choose-chunk-size --strict`. Verify that all pass, and that no
  committed file names a home directory.

## Workflow follow-up

- Open a pull request from `choose-chunk-size` with the comparison's outcome and the answer runs'
  counts in its description. The `test`, `quality` and `secrets` checks must pass, and
  `archive-check` is expected to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are
  made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete and syncs
  its delta specs into `rfc-ingestion`, `answer-generation` and `retrieval-evaluation`. In the same
  commit, repoint ARCHITECTURE.md's links to this change's design to the archived design.
- The repository owner then merges as long as CI still passes, so that the code, spec and archive
  land as one commit on `main`.
