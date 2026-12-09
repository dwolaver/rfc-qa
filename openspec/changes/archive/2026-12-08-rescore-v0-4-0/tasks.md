# Tasks

## 1. Preconditions

- [x] 1.1 Confirm that `git diff --quiet v0.4.0 d834f70 -- src` succeeds, and that `d834f70` is on
  `main`. If `src/` differs, stop: the run can't be recorded as a rescore (design Decision 1).
- [x] 1.2 Confirm that Ollama has `llama3.2` with digest `a80c4f17acd5` and `nomic-embed-text` with
  digest `0a109f422b47`. If either is missing or different, stop and ask the owner before pulling
  anything.
- [x] 1.3 Check the index under design Decision 2: its metadata names `nomic-embed-text` with digest
  `0a109f422b47`, a target of 1,100 tokens and at most 1,760 characters per chunk, and it holds 5,261
  chunks and records obsolete RFCs. If any check fails, rebuild it with `rfc-ingest` from a worktree
  at `d834f70` first.

## 2. The rescore run

- [x] 2.1 Create a `git worktree` at `d834f70`. Load `llama3.2` with one query, then, with
  `PYTHONPATH` set to the worktree's `src`, time
  `python -m scripts.score_answers --output <this branch>/eval/baselines/v0.4.0/answers-<timestamp>.jsonl`
  by wall clock, keeping the run's start time in the name (design Decision 5). Verify the header:
  commit `d834f70`, `working_tree_changed: false`, digest `a80c4f17acd5`, `retrieval_method`
  `vector+status`, and no home directory in any recorded path. Verify that it answered 100 questions.
  If any answer is an error outcome, stop and report it.
- [x] 2.2 In the same worktree, run `python -m scripts.score_retrieval` and keep its output for the
  report. Verify that it exits 0, scores 80 questions, skips 20 out-of-corpus questions, names
  `vector+status` on its first line, and reports a `partial` row and stale exposure. Remove the
  worktree afterwards.

## 3. Hand grades

- [x] 3.1 Make the sheet with `python -m scripts.judge_answers sheet RUN --from
  eval/baselines/v0.4.0/answers-20261206T003617Z.grades.toml --output
  eval/baselines/v0.4.0/<run name>.grades.toml` (design Decision 3). Verify that it lists every
  graded fact, gap facts included, of every answered, non-`out-of-corpus` question. Report how many
  verdicts were carried over, how many facts are left to grade, and which of the original questions'
  answers differ from the v0.4.0 run's.
- [x] 3.2 Pause for the repository owner to grade every fact in the sheet. Then run
  `python -m scripts.judge_answers grades SHEET RUN`. Verify that it exits 0 and says the sheet was
  written for this run, and keep its output for the report.

## 4. The report and documentation

- [x] 4.1 Add a "v0.4.0, rescored on 100 questions" section to `docs/baselines.md`, above the v0.4.0
  section, with the layout of design Decision 4. It records:
  - what was measured: commit `d834f70`, the `v0.4.0` tag and that `src/` is the same at both, the
    clean working tree, the run date, `llama3.2` and its digest, the retrieval method
    `vector+status`, `nomic-embed-text` and its digest from the index's metadata, 5 passages per
    query, the index's build settings, and the golden set's 100 questions, its graded facts and its
    SHA-256;
  - that its scores aren't comparable with the v0.4.0 section's, because the golden set differs, and
    how the set changed;
  - the retrieval totals with stale exposure, the citation, stale-citation, abstention and rejection
    totals, and the correctness outcomes and fact totals with gap facts, each overall and by kind,
    saying that correctness comes from the owner's hand grades in the committed sheet;
  - what the scores show, and how to rerun it, from a worktree at `d834f70`;
  - each script's full output in a collapsed block.

  Verify each number against the outputs from 2.1, 2.2 and 3.2, that the v0.4.0 and v0.3.0 sections
  are unchanged (`git diff` touches nothing below the new section), and that
  `pytest tests/test_docs.py` passes.
- [x] 4.2 In `docs/evaluation.md`, replace "two to three minutes" with the time measured in 2.1,
  naming the GPU it was measured on, and remove the sentence that estimates a judge's run length.
  Verify with `pytest tests/test_docs.py` and that `grep -n "274 facts" docs/evaluation.md` finds
  nothing.
- [x] 4.3 In `docs/roadmap.md`, mark step 4's first change complete, with the new set's size and a
  link to the rescored section, as step 3's completed changes are written. The README's roadmap
  diagram is unchanged, because step 4 isn't complete. Verify with `pytest tests/test_docs.py`.
- [x] 4.4 Add an entry to `CHANGELOG.md` under `[Unreleased]`, under Added: v0.4.0 rescored on the
  100-question golden set in `docs/baselines.md`, as the starting point for the rest of step 4, with
  its run and hand grades in `eval/baselines/v0.4.0/`. Verify that it sits under the existing
  heading, and that the existing line about the golden set's growth still holds.
- [x] 4.5 `ARCHITECTURE.md`: no impact. This change adds data and documentation only, and changes no
  workflow, interface, configuration field or key decision that the file describes. Verify that
  `git diff main -- ARCHITECTURE.md` is empty.

## 5. Final checks

- [x] 5.1 Run `pytest`, `pre-commit run --all-files` with the venv on `PATH`, and `openspec validate
  rescore-v0-4-0 --strict`. Verify that all pass, and that no committed file names a home directory.

## Workflow follow-up

- Open a pull request from `rescore-v0-4-0` with the rescore's headline totals in its description.
  The `test`, `quality` and `secrets` checks must pass, and `archive-check` is expected to fail until
  the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are
  made in this change, before the archive.
- Archive the change on the same branch as the last step, which updates the `evaluation-baselines`
  spec and makes the change complete.
- The repository owner then merges once CI still passes, so that the baseline, the spec and the
  archive land as one commit on `main`.
