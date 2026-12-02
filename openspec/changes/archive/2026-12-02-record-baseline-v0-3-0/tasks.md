# Tasks

## 1. Correctness from hand grades

- [x] 1.1 Add a `grades SHEET RUN [--golden PATH]` command to `scripts/judge_answers.py`. It reads the sheet, the run and the golden set, and checks that the sheet covers every key fact of every answered, non-`out-of-corpus` question in the run:
  - each fact has its current wording and a valid verdict;
  - no entry is for a question the run didn't answer;
  - each graded answer is the same, word for word, as the run's answer.

  If any check fails, it reports every problem, prints no report, and exits with status 1. Otherwise it prints the per-question table and totals with the same code as `judge`, under a heading naming the run and the sheet, with a line saying whether the run is the graded run or one whose answers match it, and exits 0. It needs no Ollama, index or configuration. Verify with `pytest tests/scripts/test_judge_answers.py`
- [x] 1.2 Add tests to `tests/scripts/test_judge_answers.py` for each scenario in the `answer-evaluation` delta:
  - the graded run;
  - abstained questions reported as `not attempted`;
  - another run with the same answers;
  - a changed answer;
  - an answered question with no grades;
  - a changed fact;
  - an ungraded entry;
  - an entry for an unanswered question.

  Check that the report's table and totals match what `judge` prints for the same verdicts. Verify with `pytest tests/scripts/test_judge_answers.py`
- [x] 1.3 Run `python -m scripts.judge_answers grades eval/calibration/answers-20261128T144235Z.grades.toml eval/calibration/answers-20261128T144235Z.jsonl`. Verify that it exits 0 and reports 78 facts, 27 `stated`, 44 `missing` and 7 `contradicted`
- [x] 1.4 Document `grades` in `docs/evaluation.md`, under "Judging answers": what it's for, its arguments, that it accepts another run only when every graded answer matches, and what it refuses. Verify that the documented command runs as written, and that `pytest tests/test_docs.py` passes

## 2. The baseline run

- [x] 2.1 Make the baseline run on the `v0.3.0` tag (see design.md): run `score_answers` in a `git worktree` at the tag, with `PYTHONPATH` set to the worktree's `src`. Save it as `eval/baselines/v0.3.0/answers-<timestamp>.jsonl`, keeping its start time in the name, and remove the worktree afterwards. Verify the header: commit `7834c2a` (the tag's), `working_tree_changed: false`, digest `a80c4f17acd5`, and no home directory in any recorded path
- [x] 2.2 Run `score_retrieval` in the same worktree at the tag, and keep its output for the report. Verify that it exits 0 and scores 33 questions
- [x] 2.3 Run `grades` with the calibration sheet against the baseline run. Verify that it exits 0, says the answers match the graded run's, and gives the same totals as in 1.3

## 3. The baseline report

- [x] 3.1 Write `docs/baselines.md`: a link back to the README, a short introduction, and a "v0.3.0" section. The section records:
  - what was measured: the commit and the clean working tree, the run date, llama3.2 and its digest, 5 passages per query, the index's build settings, the golden set's 40 questions and its SHA-256;
  - the retrieval totals, overall and by kind;
  - the citation, stale-citation, abstention and rejection totals, overall and by kind;
  - the correctness outcomes and fact totals, overall and by kind. It says they come from the owner's hand grades in `eval/calibration/`, that every graded answer matches the baseline run, and that no judge scores are included because none passed calibration;
  - what the scores show;
  - each script's full output in a collapsed block, and links to the run file and the sheet.

  Verify each number against the outputs from 2.1 to 2.3, and that `pytest tests/test_docs.py` passes
- [x] 3.2 Link to `docs/baselines.md` from `docs/evaluation.md`. In the README, add a Documentation row for it and show step 2 as complete in the roadmap, and do the same in `docs/roadmap.md`. Verify with `pytest tests/test_docs.py`
- [x] 3.3 Add an entry under `[Unreleased]` in `CHANGELOG.md`, under Added:
  - the v0.3.0 baseline of retrieval, citation and correctness scores, in `docs/baselines.md`, with its run;
  - a `grades` command that reports answer correctness from hand grades.

  Verify with `pytest tests/test_docs.py`

## 4. Integration

- [x] 4.1 Run `pytest`, with and without `RFC_QA_INSTALL_TESTS=1`, and `pre-commit run --all-files`. Verify that all pass, that the built wheel contains no file from `eval/` or `scripts/`, and that no committed file names a home directory

## Workflow follow-up

- Open a pull request from `record-baseline-v0-3-0` with the baseline's headline scores in its description. The `test`, `quality` and `secrets` checks must pass, and `archive-check` is expected to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are made on this branch, in the active change, before the archive, and the checks must pass again.
- Archive the change on this branch as the last step, which creates the `evaluation-baselines` spec, updates `answer-evaluation` and makes the change complete.
- The repository owner merges once CI still passes, so that the code, spec and archive land as one commit on `main`.
