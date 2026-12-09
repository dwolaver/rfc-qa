# Tasks

## 1. Preconditions

- [x] 1.1 Confirm that the index and golden set are the ones the 2026-12-09 comparison used.
  - The index has 5,261 chunks, `nomic-embed-text` with digest `0a109f422b47`, a target of 1,100
    tokens and at most 1,760 characters per chunk.
  - `eval/golden.toml` has SHA-256
    `a776c4f7c3d85ac7e079135bad7cae779042ef49a1d62498d1097c24d3c70be9`.
  - Ollama still has `embeddinggemma` (`85462619ee72`), `qwen3-embedding:0.6b` (`ac6da0dfba84`) and
    `bge-m3` (`790764642607`).
  - `python -m scripts.score_retrieval` reproduces hit@1 28/80, hit@5 53/80, MRR 0.48 and trap rate
    1/16.

  If anything differs, stop and report it.
- [x] 1.2 Read the verbatim usage section of the `snowflake-arctic-embed-l-v2.0` model card and
  confirm that queries take the prefix `query: ` and documents none (design Decision 1). If it says
  otherwise, stop and ask the owner before going on.
- [x] 1.3 Ask the owner to approve each pull: `embeddinggemma-2:270m`, `snowflake-arctic-embed2`,
  `qwen3-embedding:4b` and the optional `qwen3-embedding:8b`. Pull only those approved.
  - For each, record the digest, the size and the context `ollama show` reports, and confirm the
    context is at least 2,048 tokens.
  - A declined or ineligible model's row is left out of the variant table in 2.4. If it was a tested
    candidate, it leaves the sequence and the ones after it move up (design Decision 1).

  Record the outcome for 3.3.

## 2. The comparison script

- [x] 2.1 Add `--status-aware` / `--no-status-aware` to `scripts/compare_embeddings.py`, defaulting to
  passage retrieval's setting. Apply `demote_obsolete` with `named_rfcs` and the index's obsolete
  RFCs to every ranking after any fusion, keyword search included, and add `+status` to each name
  when it's on (design Decisions 2 and 5). Add tests for the default, for turning it off, and for a
  named obsolete RFC keeping its place, and verify that `pytest tests/scripts/test_compare_embeddings.py`
  passes.
- [x] 2.2 Replace `Variant.heading` with `line`, `none` or `title`, and add `rfc_title` and `role`.
  - Make `chunk_text` produce `title: <heading> | text: <text>` for `title`, and
    `RFC <n> (<rfc title>) section <s>: <title>` with `rfc_title`. Questions don't change.
  - Add `rfc_title` and the heading value to the cache key.
  - Add tests for both spec scenarios in "Embed a chunk's heading as its variant says" with the
    RFC 9113 section 5.1 chunk, and for a cache file from before the change not being reused.

  Verify that the tests pass.
- [x] 2.3 Add a fusion of two variants, scored from their rankings before the status step with k = 60
  and equal weights, and failing with its models (design Decision 5). Add tests for the spec's "Fused
  rank" and "Fusion of a model that failed" scenarios, and verify that they pass.
- [x] 2.4 Set the variant table to design Decision 1's, with its three tested candidates in order,
  leaving out any model 1.3 removed. Add `sign_test_p`, `fixed_sequence` and `gains_and_losses`, and
  print the test section after the comparison table (design Decision 3):
  - for each tested candidate, gained and lost with question IDs, n, p-value, and pass or fail, with
    review needed and both values for a lower MRR or higher trap rate. After a failure, each later
    one gets the same counts and p-value, marked not tested, for information;
  - for each information variant, the same counts and p-value, marked for information;
  - then the outcome.

  Add tests for every scenario in "Test candidates against the current model in a fixed order" and
  "Mark a passing candidate that lowers MRR or raises the trap rate".
  - Check `sign_test_p` against a hand count: `sign_test_p(4, 0) == 0.0625` and
    `sign_test_p(10, 6)` ≈ 0.2272.

  Verify that the tests pass.
- [x] 2.5 Embed questions one per call after a warm-up call, and report each model's mean time per
  question in milliseconds in its report and the comparison table. Record each variant's role and
  heading setting, and whether status-aware ranking is on, in the header ("Record what was
  compared"). Update the tests for the header, and verify that they pass.
- [x] 2.6 Update the module docstring and the "Comparing embedding models" reading guide in
  `docs/evaluation.md` for the new options and sections, without results yet. Update
  `ARCHITECTURE.md`:
  - the `scripts/compare_embeddings.py` section, with `Variant`'s new fields, the fusion entry, the
    test functions and any new constant;
  - the flowchart in "Comparing embedding models on the golden set" and the paragraph under it;
  - the command-line table row, with the status flags.

  No key decision changes: the two for vector and hybrid search stay "Review needed" for the owner.
  Verify with `pytest tests/test_docs.py`, and that `git diff main -- ARCHITECTURE.md` touches only
  those parts.

## 3. The comparison

- [x] 3.1 Run `python -m scripts.compare_embeddings` with no `--variant`. Verify that:
  - it exits 0, scores 80 questions, and records each model's digest as in 1.1 and 1.3;
  - `nomic-embed-text+status` matches 1.1's `score_retrieval` report rank for rank;
  - `nomic-embed-text + keyword` with the step on matches
    `python -m scripts.score_retrieval --method hybrid --fusion-k 60 --vector-weight 1` rank for rank.

  Explain any difference before going on (design Decision 2).
- [x] 3.2 Check that each new model's hit@5 is above keyword search's. A model far below it is
  investigated as a broken embedding before its test line is read. One that can't be fixed is
  removed, the run repeated, and the removal and its reason recorded (design, Risks).
- [x] 3.3 Save the output as `eval/experiments/compare-candidates-<date>.txt`, with the home directory
  written as `~`, and verify that it names no home directory. Apply design Decision 4:
  - which tested candidates pass, and which weren't tested after a failure;
  - if more than one, which the cost rule keeps, appending any direct comparison it needs, computed
    with `sign_test_p`;
  - any guardrail that marks a pass review needed.

  Record the outcome, the deciding numbers and the 1.3 outcome for 4.1.

## 4. Documentation

- [x] 4.1 In `docs/evaluation.md`, add a subsection under "Comparing embedding models" with the
  candidates and why each was chosen, the comparison table, the test lines, the outcome with any
  guardrail, question times and sizes, and a link to the report. Keep the earlier results as they
  are. Verify with `pytest tests/test_docs.py`.
- [x] 4.2 In "Telling a difference from noise", describe the exact sign test and the fixed sequence
  with design Decision 3's two tables. Say that it replaces the two-standard-deviation heuristic,
  which stays described as how the 2026-12-09 rules were set. Verify with `pytest tests/test_docs.py`.
- [x] 4.3 In `docs/roadmap.md`, add this change as step 4's change 3, complete with its outcome.
  - Renumber the cloud model, abstention and release changes to 4, 5 and 6, and update their
    dependencies.
  - Change change 2's "there's no follow-up change" to say that change 3 tests the candidates it left
    out.
  - If a candidate passes, say that a follow-up change switches to it after the owner's review.
  - Under "Decisions for later", add confirming a winner on new questions, by deep evaluation, so that
    smaller gains than 80 questions can show become measurable.

  Verify with `pytest tests/test_docs.py`.
- [x] 4.4 Add an entry to `CHANGELOG.md` under `[Unreleased]`, under Added: more embedding models and
  settings measured as queries run, three tested in a fixed order with an exact test, and the
  outcome, in
  [Evaluation](docs/evaluation.md). Verify that it sits under the existing heading.

## 5. Final checks

- [x] 5.1 Run `pytest`, `pre-commit run --all-files` with the venv on `PATH`, and `openspec validate
  compare-more-embeddings --strict`. Verify that all pass, and that no committed file names a home
  directory.

## 6. Review fixes

- [x] 6.1 Enter only the tested candidates before the first one in table order that wasn't run into
  the sequence, in the header's roles and in the test. Report a later tested candidate for
  information, saying an earlier tested candidate wasn't run, so that a run of some entries can't
  start the sequence over at a later candidate. Test the fusion run alone, the second candidate
  alone, the first candidate alone, and the first and third without the second. Verify with `pytest
  tests/scripts/test_compare_embeddings.py`.
- [x] 6.2 Say so in the "Comparing embedding models" reading guide in `docs/evaluation.md`. Verify
  with `pytest tests/test_docs.py`.

## Workflow follow-up

- Open a pull request from `compare-more-embeddings` with the outcome in its description. The `test`,
  `quality` and `secrets` checks must pass, and `archive-check` is expected to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are
  made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete and syncs
  its delta spec into `retrieval-evaluation`.
- The repository owner then merges as long as CI still passes, so that the code, spec and archive
  land as one commit on `main`.
