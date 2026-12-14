# Tasks

## 1. Record the judge's tokens

- [x] 1.1 Make `hosted_judge.chat` return the content, the reported model and the input and output
  tokens from the reply's `usage`, null when it has none. Update `check_hosted_judge` and
  `judge_fact` for the new return value. Verify with tests in `tests/scripts/test_hosted_judge.py`
  for a reply with `usage`, one without it, and one whose counts aren't integers.
- [x] 1.2 Add `input_tokens` and `output_tokens` to `FactVerdict`, null by default. Fill them from a
  hosted reply and from Ollama's `prompt_eval_count` and `eval_count`, and have `read_judged` read
  them, leaving them null for a judged file that has none. Verify with tests in
  `tests/scripts/test_judge_answers.py` that a judged file records both counts for each fact, for a
  hosted and an Ollama judge, and that a committed judged file from before still reads.
- [x] 1.3 After the correctness totals, print the input and output token totals and how many facts
  reported none. Verify with tests for a run where every fact reports counts and one where some
  don't.
- [x] 1.4 Describe the new fields and the printed totals in `docs/evaluation.md`, where it describes
  the judged file and the judge's output. Verify with `pytest tests/test_docs.py`.

## 2. Write a hand-check sheet

- [x] 2.1 Add `sheet --contradicted JUDGED`. It writes entries only for the facts that judged file
  graded `contradicted`, gap facts included, and records `contradicted_in` and `judged_sha256` in the
  header. It refuses a judged file of another run and refuses `--question` with it. With nothing
  contradicted it writes no sheet, says so, and exits 0. Verify with tests for each scenario in the
  `answer-evaluation` delta.
- [x] 2.2 Make `limited_sheet_error` refuse a sheet with `contradicted_in` as well as one with
  `questions`. Verify with tests that `grades` and `compare` exit 1 on a hand-check sheet.
- [x] 2.3 Describe the hand-check sheet in `docs/evaluation.md`, beside the grading sheet: what it
  holds, that the owner fills it in like any sheet, and that `grades` and `compare` refuse it. Verify
  with `pytest tests/test_docs.py`.

## 3. Compare baselines

- [x] 3.1 Copy the rescore's retrieval table verbatim from the "Retrieval scores" block of the v0.4.0
  rescore section in `docs/baselines.md` into
  `eval/baselines/v0.4.0/answers-20261209T013830Z.retrieval.txt`. Add a test that the file matches
  that block. Verify that the test passes and fails when either side is changed.
- [x] 3.2 Write `scripts/compare_baselines.py` as design decision 3 describes:
  - read each judged file and the run it names, the hand-check sheets by `judged_sha256`, both
    retrieval outputs, the previous grading sheet and its run, and each golden set with `git show`
    at the commit and path its run records;
  - check the golden sets' SHA-256 where recorded, and that all runs and the retrieval output agree
    on each rank;
  - print each run's totals and the medians, from the judge and hand-checked, and the verdicts the
    hand check changed;
  - print the comparison on the common part, naming what it left out.

  Verify with tests on small fixtures, including a committed git repository in `tmp_path`:
  - medians of three runs;
  - a verdict the owner changed;
  - a contradicted fact with no hand grade, which stops the hand-checked figures;
  - a question and a fact left out of the common part, with outcomes worked out again;
  - a rank that differs between runs, which stops the script;
  - a golden set whose SHA-256 doesn't match.
- [x] 3.3 Describe `compare_baselines` in `docs/evaluation.md`: its inputs, what it prints, and that
  it makes no model call. Verify with `pytest tests/test_docs.py`.
- [x] 3.4 Update `ARCHITECTURE.md` for groups 1 to 3. This covers:
  - the judged file's fields under the evaluation data;
  - `hosted_judge.chat`'s return value;
  - `sheet --contradicted` in the commands table;
  - a new `scripts/compare_baselines.py` section in the internal interfaces;
  - the script in the overview list and the workflows.

  Name nothing that starts with an underscore, and leave the key decisions and the check line as
  they are. Verify with `pytest tests/test_docs.py` and a grep for each name it adds.
- [x] 3.5 Add the `CHANGELOG.md` entries under `[Unreleased]`, Added:
  - judged files record the judge's tokens, and judging prints their totals;
  - `sheet --contradicted` writes a sheet of the judge's contradicted facts to check by hand;
  - `compare_baselines` works out a baseline's figures and compares them with the previous one.

  Verify that they sit under one Added heading.
- [x] 3.6 Run `RFC_QA_INSTALL_TESTS=1 pytest` and `pre-commit run --all-files` with the venv on
  `PATH`. Then ask the owner to commit and push the code for review. The pushed commit is the
  judging commit. Verify that CI's `test`, `quality` and `secrets` checks pass on it.

## 4. Run the baseline

- [ ] 4.1 Make a clean worktree at `v0.5.0`. Check that the index's recorded build settings match the
  tag's configuration: `embeddinggemma` with digest `85462619ee72`, heading `title`, 1,760
  characters. If they don't match, rebuild the index from that worktree. Then score retrieval once,
  saving its output to `eval/baselines/v0.5.0/retrieval.txt`. Verify that the output's header names
  `vector+status` and that hit@5 is 61/80.
- [ ] 4.2 Give the owner the batch 1 estimate: three Haiku runs at about $0.034 each, and one judge
  run of about 245 calls, from counted judge prompts at Mistral's list price on the day. Wait for the
  owner's approval. Then make the three Haiku runs from the tag worktree with `ANTHROPIC_API_KEY`
  set. Verify that each header records the tag's commit, a clean working tree, `anthropic`,
  `claude-haiku-5-5` and the golden set's SHA-256.
- [ ] 4.3 Make a clean worktree at the judging commit and judge the first run with the default judge
  and `MISTRAL_API_KEY` set. Report its recorded tokens and its cost at the day's prices. Verify that
  every fact records its counts or the printed totals say how many didn't.
- [ ] 4.4 Ask the owner to approve batch 2, the other two judge runs, with batch 1's measured cost.
  After the approval, judge them from the same worktree. Verify that all three judged files record
  the judging commit, a clean working tree and the same reported judge version.
- [ ] 4.5 Copy the run files and judged files into `eval/baselines/v0.5.0/`. Verify with a grep that
  no file there names a home directory or a key, and that the hashes the judged files record match
  the copied run files.

## 5. Check the contradicted verdicts by hand

- [ ] 5.1 Write a hand-check sheet for each run with `sheet RUN --contradicted JUDGED` into
  `eval/baselines/v0.5.0/`, and tell the owner how many entries each has. Verify that the entry
  counts equal the judge's contradicted counts.
- [ ] 5.2 Pause while the owner grades every entry, with the owner's hand-grading conventions.
  Verify that `compare_baselines` reports hand-checked figures with no missing grade.

## 6. Report the baseline

- [ ] 6.1 Run `compare_baselines` on the v0.5.0 files and the v0.4.0 rescore's sheet and retrieval
  output, and save its output to `eval/baselines/v0.5.0/compare.txt`. Verify that it lists
  `cert-revocation-ocsp`, `rfc9110-login-required` and the three removed or changed facts as left
  out.
- [ ] 6.2 Write the `## v0.5.0` section in `docs/baselines.md` above the v0.4.0 rescore, with the
  subsections of design decision 7. Every figure comes from `compare.txt` or the retrieval output.
  The section names:
  - both commits, the judge's provider and reported version, and the pull request that holds the
    judging commit;
  - the keys by variable name, never by value;
  - the cost of each model's calls from the recorded tokens, at the list prices on the run day, with
    where the prices came from;
  - that Haiku's answers vary between runs.

  Update the introduction's list of baselines if it has one. Verify with `pytest tests/test_docs.py`
  and by checking each figure against `compare.txt`.
- [ ] 6.3 Mark step 4's last change complete in `docs/roadmap.md`, linking the v0.5.0 section.
  Verify with `pytest tests/test_docs.py`.
- [ ] 6.4 Add a `CHANGELOG.md` entry under `[Unreleased]`, Added: the v0.5.0 baseline, with its
  medians, the hand check and the comparison with the v0.4.0 rescore. Verify that it sits under the
  Added heading from task 3.5.
- [ ] 6.5 Update `ARCHITECTURE.md`'s evaluation data section to list `eval/baselines/v0.5.0/` and the
  v0.4.0 retrieval file. Set a key decision to Review needed only if the baseline contradicts its
  assumption, with the reason. Verify with `pytest tests/test_docs.py`.

## 7. Final checks

- [ ] 7.1 Confirm that
  `git diff <judging commit> HEAD -- scripts/judge_answers.py scripts/hosted_judge.py` is empty.
  Then run `RFC_QA_INSTALL_TESTS=1 pytest`, `pre-commit run --all-files` with the venv on `PATH`,
  and `openspec validate record-baseline-v0-5-0 --strict`. Verify that all pass and that no
  committed file names a home directory or holds a key.

## Workflow follow-up

- Work on the branch `record-baseline-v0-5-0`, with one pull request. Its first pushed commit holds
  the reviewed judging code (task 3.6). The paid runs use that commit, and the data and docs follow
  on the same branch. The `test`, `quality` and `secrets` checks must pass, and `archive-check` is
  expected to fail until the archive.
- Every paid batch needs the owner's approval at the time, with an estimate that covers the judge's
  calls. CI makes no paid call.
- After apply, the repository owner reviews the change and CI runs on the pull request. Any changes
  are made in this change, before the archive. A change to the judging code after the judge runs
  means judging again.
- Archive the change on the same branch as the last step, which makes the change complete, and sync
  the `answer-evaluation` and `evaluation-baselines` deltas into the main specs.
- The repository owner then merges as long as CI still passes, so the code, data, docs, spec and
  archive land as one commit on `main`.
