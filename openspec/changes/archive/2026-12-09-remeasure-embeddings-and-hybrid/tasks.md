# Tasks

## 1. Preconditions

- [x] 1.1 Confirm that Ollama has `nomic-embed-text` (`0a109f422b47`), `embeddinggemma`
  (`85462619ee72`), `qwen3-embedding:0.6b` (`ac6da0dfba84`) and `bge-m3` (`790764642607`), the
  digests the first comparison recorded. If any is missing or different, stop and ask the owner before
  pulling anything.
- [x] 1.2 Confirm the index is the one the v0.4.0 rescore used: 5,261 chunks, `nomic-embed-text` with
  digest `0a109f422b47`, a target of 1,100 tokens and at most 1,760 characters per chunk. Confirm that
  `eval/golden.toml` has SHA-256 `a776c4f7c3d85ac7e079135bad7cae779042ef49a1d62498d1097c24d3c70be9`.
  Then run `python -m scripts.score_retrieval` and verify that it reproduces the rescore's totals:
  hit@1 28/80, hit@5 53/80, MRR 0.48, trap rate 1/16. If anything differs, stop and report it.

## 2. The embedding comparison

- [x] 2.1 Run `python -m scripts.compare_embeddings` with no `--variant`, so every variant in the
  script's table runs. Verify that it exits 0, scores 80 questions, and records each model's digest as
  in 1.1. Save its output as `eval/experiments/compare-embeddings-<date>.txt`, with the home
  directory written as `~`, and verify that the file names no home directory.
- [x] 2.2 From the ranks in 2.1's reports, count the questions each variant's hybrid gains and loses
  in the first 5 against `nomic-embed-text + keyword`, and the net gain each needs,
  ⌈2·√(gained + lost)⌉ (design Decision 1). Append the section "Against nomic-embed-text + keyword,
  in the first 5" to the comparison file in the layout of design Decision 5. Verify each net against
  the difference in hit@5 in the comparison table.
- [x] 2.3 Apply the model rule in design Decision 3:
  - whether another model's hybrid passes the test with its own hit@5 no worse;
  - if more than one passes, which the smaller-model preference keeps, adding each comparison it needs
    to the file;
  - whether removing the prefixes or the heading line passes the test;
  - whether a lower MRR or a higher trap rate than `nomic-embed-text + keyword`'s marks a pass review
    needed (design Decision 2).

  Record the outcome and the deciding numbers for 4.1.

## 3. The hybrid grid

- [x] 3.1 With status-aware ranking on, run `python -m scripts.score_retrieval` for `--method vector`
  and for `--method hybrid` with `--fusion-k 60 --vector-weight 1`, `60 2`, `10 1` and `10 2`, in that
  order. Verify that each exits 0 and that the vector report matches 1.2's.
- [x] 3.2 With `--no-status-aware`, run the same five rankings and `--method keyword`. Verify that
  the vector ranks match the `nomic-embed-text` section of 2.1's output, and that k = 60, w = 1
  matches its `nomic-embed-text + keyword` section, exactly. Explain any difference before going on
  (design Decision 4).
- [x] 3.3 Save the reports as `eval/experiments/compare-fusion-<date>.txt` with the layout of design
  Decision 5: a header stating the rule and linking the design, the step-on reports, a comparison table
  (hit@1, hit@5, MRR, trap rate, stale exposure, and hit@5 by kind including `partial`), the ranks side
  by side, the questions each setting gains and loses against vector search in the first 5 with the
  net, the net gain needed and whether it passes, and then the step-off reports with their own table.
  Verify each number against the reports, and that the file names no home directory.
- [x] 3.4 Apply the hybrid rule in design Decision 4: choose the best setting, record whether it beats
  vector search under the test in design Decision 1, and whether a lower MRR or a higher trap rate
  than vector search's marks a pass review needed (design Decision 2). Record the outcome for 4.1.

## 4. Documentation

- [x] 4.1 In `docs/evaluation.md`, add the new results under the first ones (design Decision 6).
  - In "Comparing embedding models", add the measurement on 80 questions, the totals, the outcome of
    the model rule with any guardrail that marks it review needed, and a link to the new comparison
    file.
  - In "Choosing the settings, and whether hybrid is the default", add the test from design
    Decisions 1 and 2 with its table, the step-on table, the outcome, what the grid shows, and a link
    to the new grid file.
  - Keep the first results as they are.

  Verify with `pytest tests/test_docs.py`.
- [x] 4.2 In `docs/roadmap.md`, mark step 4's second change complete with the outcome of each rule. If
  either rule passes, say that a follow-up change makes the switch, after the owner's review if a
  guardrail marked it. Verify with `pytest tests/test_docs.py`.
- [x] 4.3 Add an entry to `CHANGELOG.md` under `[Unreleased]`, under Added: the embedding comparison
  and the hybrid grid measured again on the 100-question set, with their outcomes, in
  [Evaluation](docs/evaluation.md). Verify that it sits under the existing heading.
- [x] 4.4 `ARCHITECTURE.md`: no edit. This change measures and changes no workflow, interface,
  configuration field or key decision. Its two key decisions for vector and hybrid search are already
  "Review needed: the golden set grows to 80 answerable questions", and only the owner sets them back
  to Current. Verify that `git diff main -- ARCHITECTURE.md` is empty, and list the two rows with this
  change's results for the owner's review.

## 5. Final checks

- [x] 5.1 Run `pytest`, `pre-commit run --all-files` with the venv on `PATH`, and `openspec validate
  remeasure-embeddings-and-hybrid --strict`. Verify that all pass, and that no committed file names a
  home directory.

## Workflow follow-up

- Open a pull request from `remeasure-embeddings-and-hybrid` with the outcome of each rule in its
  description. The `test`, `quality` and `secrets` checks must pass, and `archive-check` is expected
  to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are
  made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete. It has no
  delta specs to sync.
- The repository owner then merges once CI still passes, so that the results and the archive land as
  one commit on `main`.
