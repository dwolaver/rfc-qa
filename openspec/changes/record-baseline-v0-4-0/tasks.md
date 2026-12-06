# Tasks

## 1. Preconditions

- [x] 1.1 Confirm that the `v0.4.0` tag exists on `main`, and rebase this branch onto `main`. Verify
  with `git rev-parse --verify 'v0.4.0^{commit}'`, and that `git log main..HEAD` shows only this
  change's commits. If the tag doesn't exist, stop: the release comes first (design Decision 1).
- [x] 1.2 Confirm that Ollama has `llama3.2` with digest `a80c4f17acd5` and `nomic-embed-text` with
  digest `0a109f422b47`. If either is missing or different, stop and ask the owner before pulling
  anything.
- [x] 1.3 Check the index under design Decision 2: compare the commit recorded for the current index
  with the tag over `src/rfc_qa/config/`, `src/rfc_qa/ingestion/` and
  `src/rfc_qa/retrieval/keyword_index.py`, and rebuild with the tag's `rfc-ingest` if any changed.
  Verify that the index's metadata names `nomic-embed-text` with digest `0a109f422b47`, and that it
  records which RFCs are obsolete.

## 2. The baseline run

- [x] 2.1 In a `git worktree` at `v0.4.0`, with `PYTHONPATH` set to the worktree's `src`, run
  `python -m scripts.score_answers --output <this branch>/eval/baselines/v0.4.0/answers-<timestamp>.jsonl`,
  keeping the run's start time in the name. Verify the header: the tag's commit,
  `working_tree_changed: false`, digest `a80c4f17acd5`, `retrieval_method` `vector+status`, and no
  home directory in any recorded path. If any answer is an error outcome, stop and report it.
- [x] 2.2 In the same worktree, run `python -m scripts.score_retrieval` and keep its output for the
  report. Verify that it exits 0, scores 33 questions, names `vector+status` on its first line and
  reports stale exposure. Remove the worktree afterwards.

## 3. Hand grades

- [x] 3.1 Make the sheet with `python -m scripts.judge_answers sheet RUN --from
  eval/calibration/answers-20261128T144235Z.grades.toml --output
  eval/baselines/v0.4.0/<run name>.grades.toml` (design Decision 3). Verify that it lists every key
  fact of every answered, non-`out-of-corpus` question, and report how many verdicts were carried
  over.
- [x] 3.2 Pause for the repository owner to grade every fact in the sheet. Then run
  `python -m scripts.judge_answers grades SHEET RUN`. Verify that it exits 0 and says the sheet was
  written for this run, and keep its output for the report.

## 4. The baseline report

- [x] 4.1 Add a "v0.4.0" section to `docs/baselines.md`, above the v0.3.0 section, with the layout of
  design Decision 5. It records:
  - what was measured: the tag's commit and the clean working tree, the run date, `llama3.2` and its
    digest, the retrieval method `vector+status`, `nomic-embed-text` and its digest from the index's
    metadata, 5 passages per query, the index's build settings, and the golden set's 40 questions and
    its SHA-256;
  - the comparison with v0.3.0 (design Decision 4), with stale exposure "not recorded" for v0.3.0;
  - the retrieval totals with stale exposure, the citation, stale-citation, abstention and rejection
    totals, and the correctness outcomes and fact totals, each overall and by kind, saying that
    correctness comes from the owner's hand grades in the committed sheet;
  - what the scores show, and how to rerun it;
  - each script's full output in a collapsed block.

  Verify each number against the outputs from 2.1, 2.2 and 3.2, that the v0.3.0 section is
  unchanged (`git diff` touches nothing below the new section), and that `pytest tests/test_docs.py`
  passes.
- [x] 4.2 In `docs/roadmap.md`, mark step 3's change 6 complete, with the headline comparison and a
  link to the new section. In the README, show step 3 as complete in the roadmap diagram, and say
  that ingestion builds a vector index rather than a keyword index. Verify with
  `pytest tests/test_docs.py`.
- [x] 4.3 Add an entry to `CHANGELOG.md` under `[Unreleased]`, under Added: the v0.4.0 baseline in
  `docs/baselines.md`, with its run and hand grades in `eval/baselines/v0.4.0/`, compared with
  v0.3.0. Verify that it sits under the existing heading.
- [x] 4.4 `ARCHITECTURE.md`: no impact. This change adds data and documentation only, and changes no
  workflow, interface, configuration field or key decision that the file describes. Verify that
  `git diff main -- ARCHITECTURE.md` is empty.

## 5. Final checks

- [x] 5.1 Run `pytest`, `pre-commit run --all-files` with the venv on `PATH`, and `openspec validate
  record-baseline-v0-4-0 --strict`. Verify that all pass, and that no committed file names a home
  directory.

## Workflow follow-up

- Open a pull request from `record-baseline-v0-4-0` with the comparison table in its description.
  The `test`, `quality` and `secrets` checks must pass, and `archive-check` is expected to fail until
  the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are
  made in this change, before the archive.
- Archive the change on the same branch as the last step, which updates the `evaluation-baselines`
  spec and makes the change complete.
- The repository owner then merges once CI still passes, so that the baseline, the spec and the
  archive land as one commit on `main`.
