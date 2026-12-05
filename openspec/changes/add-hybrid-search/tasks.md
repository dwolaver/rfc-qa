# Tasks

## 1. Retrieval methods by name, and hybrid search

- [x] 1.1 In `retriever.py`, add `METHODS = ("vector", "keyword", "hybrid")` and a `method` parameter to
  `retrieve()` that defaults to `METHOD`. Make `keyword` call `keyword_index.search` without Ollama, and
  make an unknown name raise `ValueError` naming `METHODS`. Verify with tests that the default is
  `vector`, that `keyword` returns results while the fake Ollama is unreachable, and that `semantic` is
  rejected with all three names in the message.
- [x] 1.2 Add `HybridSettings`, `HYBRID_SETTINGS` (k = 60, w = 1 until group 5 chooses), `FUSION_DEPTH =
  20` and a pure `fuse()` (design Decisions 2 and 3), and the `hybrid` method, which takes an optional
  `hybrid_settings`. Verify with tests on hand-made lists: the scores 1/61 + 1/63 and 2/62 from the spec
  scenarios, ties broken by chunk ID, vector order kept when keyword search finds nothing, at most the
  union of the two lists returned, a blank question returning `[]` without calling Ollama, and a
  hybrid retrieval with limit 5 equal to the first 5 with limit 20 against a fake-embedded index.
- [x] 1.3 Update `docs/library.md` if it shows `retrieve()`, and verify that `pytest tests/test_docs.py`
  passes.

## 2. `rfc-search --method hybrid`

- [x] 2.1 Make `search_command` choose the method only through `retrieve()`, with `--method` choices
  from `retriever.METHODS` and the default `retriever.METHOD`. Verify with tests that `--method hybrid`
  prints the same chunks as `retrieve(..., method="hybrid")`, that `--method keyword` still works with
  Ollama unreachable, and that the existing `rfc-search` tests pass unchanged.
- [x] 2.2 Document `--method hybrid` in `docs/usage.md`, and verify that the example runs as written
  against the real index.

## 3. Retrieval scoring of a chosen method

- [x] 3.1 Add `--method`, `--fusion-k` and `--vector-weight` to `scripts/score_retrieval.py`. Make the
  fusion flags an argparse error (status 2) with any method but `hybrid`, and make the report's first
  line name the method, with k and w for `hybrid`. Verify with tests for each spec scenario: default
  method, hybrid with chosen settings named in the first line, fusion flags without hybrid, and keyword
  scoring with Ollama unreachable.
- [x] 3.2 Document the flags in `docs/evaluation.md`, and verify that the documented commands run as
  written.

## 4. Carrying hand grades over

- [x] 4.1 Add `--from SHEET` to `judge_answers.py sheet` (design Decision 6): carry each verdict whose
  question ID, fact wording and answer all match, add `carried_from` to the header, report the counts on
  standard error, and reject an earlier sheet that isn't fully graded. Verify with tests for each spec
  scenario: unchanged answer, changed answer, question answered for the first time, reworded fact,
  counts reported, and an earlier sheet not fully graded.
- [x] 4.2 Verify that a sheet written for the calibration run `--from` its own graded sheet carries over
  every entry, and that `grades` gives the same report from it as from the original.
- [x] 4.3 Document `--from` in `docs/evaluation.md`, and verify that `pytest tests/test_docs.py` passes.

## 5. The fusion grid on the real index

- [x] 5.1 Confirm that Ollama has `nomic-embed-text` (digest `0a109f422b47...`) and `llama3.2` (digest
  `a80c4f17acd5`), and that the index's recorded digest matches. If anything is missing or different,
  stop and ask the owner before pulling or rebuilding.
- [x] 5.2 Run `score_retrieval.py` with `--method vector` and with `--method keyword`. Verify that every
  rank matches the `nomic-embed-text` and `keyword` sections of
  `eval/experiments/compare-embeddings-2026-12-03.txt`.
- [x] 5.3 Run `--method hybrid` for the four settings in design Decision 4, in its order. Verify that
  k = 60, w = 1 matches the `nomic-embed-text + keyword` section's ranks exactly, or explain each
  difference before going on.
- [x] 5.4 Save the six reports and a comparison table (hit@1, hit@5, MRR, trap rate and per-kind hit@5
  for each) as `eval/experiments/compare-fusion-<date>.txt`, and verify that the file names no home
  directory.
- [x] 5.5 Apply the rule in design Decision 5: choose the best setting, set `HYBRID_SETTINGS` to it,
  and record whether the default switches. Write the result, the table and the questions gained and
  lost against vector search in a new section of `docs/evaluation.md`. Verify that the unit tests still
  pass with the chosen setting.

## 6. Switch the default (only if the rule passes)

- [x] 6.1 Not applied: the rule failed. The best setting, k = 10 and w = 2, reached hit@5 23/33, short of
  25/33, so `vector` stays the default and nothing here changed. If the rule passed: set `METHOD = "hybrid"`, and update this change's deltas so that "Name the
  ranking method", retrieval scoring's "Method named" and answer scoring's "Retrieval method recorded"
  name `hybrid`. Update `docs/usage.md` and `docs/configuration.md` where they say queries rank by
  vector. Verify that `openspec validate add-hybrid-search --strict` and the full test suite pass. If
  the rule failed, mark this task done with "Not applied: the rule failed", and change nothing.

## 7. Answer scores for the default method

- [x] 7.1 Run `python -m scripts.score_answers` with `llama3.2`. Compare its citation and abstention
  totals with v0.3.0 (15/33 cited, 1/7 out-of-corpus declined) and with the vector run
  `answers-20261204T231936Z.jsonl` (18/33, 5/7). If any answer is an error outcome, stop and report it.
- [x] 7.2 Write its grading sheet with `--from eval/calibration/answers-20261128T144235Z.grades.toml`,
  and report the counts carried over and left to grade to the owner.
- [x] 7.3 Defer correctness to step 3's release baseline (design Decision 7, the owner's decision on
  2026-12-05). Remove the copies of the run and its sheet from `eval/experiments/`, keeping the run in
  the data directory, and verify that nothing in the repository refers to them.
- [x] 7.4 In `docs/roadmap.md`, say that step 3's change 6 measures answer correctness, with the owner's
  grades carried over from the calibration sheet. Verify that `pytest tests/test_docs.py` passes.

## 8. Roadmap and changelog

- [x] 8.1 In `docs/roadmap.md`, mark step 3's change 3 complete, and mark change 4 complete with its
  outcome: the default method and the chosen setting. Add measuring the hybrid again to step 4's
  change 2. Verify that `pytest tests/test_docs.py` passes.
- [x] 8.2 Add `CHANGELOG.md` entries under [Unreleased]. Under Added: `rfc-search --method hybrid`,
  `score_retrieval.py --method`, `--fusion-k` and `--vector-weight`, and `judge_answers.py sheet
  --from`. Under Changed, only if group 6 applied: queries rank by hybrid search, and no rebuild is
  needed. Verify that the entries sit under the existing headings.

## 9. Final checks

- [x] 9.1 Run the full test suite, pre-commit and `openspec validate add-hybrid-search --strict`, and
  verify that they pass.

## Workflow follow-up

- Open a pull request from `add-hybrid-search`, with the grid's comparison table, the rule's outcome
  and the answer run's citation and abstention totals in its description. The `test`, `quality` and `secrets` checks must pass,
  and `archive-check` is expected to fail until the archive.
- The repository owner reviews the code, and CI runs on the pull request. Any changes are made in
  this change, before the archive.
- Archive the change on the same branch as the last step, which completes it.
- The repository owner then merges once CI still passes, so that the code, the specs and the archive
  land as one commit on `main`.
