# Tasks

## 1. The baseline run

- [x] 1.1 With the owner's approval at the time, and before changing the prompt, make a default
  `scripts.score_answers` run with `ANTHROPIC_API_KEY` set. Then judge it with the default judge.
  Save both as `eval/experiments/answer-partial-questions/baseline-3.jsonl` and its judged file
  (design Decision 3). Check that it:
  - declines all 20 out-of-corpus questions
  - has no errors
  - has the same retrieval ranks as changes 7 and 8's runs

  Report a large gap from their facts stated (131 and 147 of 274) to the owner before going on.

## 2. The candidate prompt

- [x] 2.1 Change `SYSTEM_PROMPT` in `src/rfc_qa/generation/answer_generator.py` to the wording in
  design Decision 1, exactly. Add a test that the system message `build_messages` sends:
  - tells the model to decline only when the passages answer no part of the question
  - tells it to answer the part they answer and say which part they don't

  Run `pytest tests/generation` and check that the existing tests still pass, which covers the
  spec's "Model answers part of the question" scenario. A found answer with valid citations is
  returned whatever its text says.
- [x] 2.2 With the owner's approval at the time, make three default `scripts.score_answers` runs
  with the candidate prompt and judge each with the default judge. Save them as
  `candidate-1.jsonl` to `candidate-3.jsonl` with their judged files in
  `eval/experiments/answer-partial-questions/`. Rerun the judge on any run with a judge error.
  Verify that each run has 100 questions and no errors.

## 3. The decision

- [x] 3.1 Compute the rule in design Decision 4 from the six judged files, with a program kept
  outside the repository, using `scripts.candidate_test.two_sided_sign_test_p` (design Decision 5).
  Save the report as `eval/experiments/answer-partial-questions-<date>.txt`. It gives:
  - each `partial` question's gap verdict in each run, and its result in each setting
  - the bar's gains and losses
  - each candidate run's out-of-corpus declines
  - the guard's median key facts per question in each setting, its gains, losses and p-value
  - for review in both settings: contradicted facts, `wrong` answers, and the retrieval misses
    answered rather than declined
  - judge errors, if any persist
  - the two suspect gaps, `cert-revocation-ocsp` and `problem-details-multiple-errors`

  Verify by recomputing the bar by hand from the report's verdict table.
- [x] 3.2 Write the hand-check sheets for the deciding verdicts in design Decision 6 with
  `scripts.judge_answers sheet <run> --question <id>`, saved beside the runs as
  `<run>.hand-check.grades.toml`. Hand them to the owner. When they're graded, recompute the rule
  with the hand grades in place of the judge's verdicts and add the result to the report. Verify
  that every deciding verdict has a hand grade. Where the two disagree, the hand grades decide.
- [x] 3.3 Report the result to the owner: pass or fail, with the bar, the guards and the review
  items. If the candidate fails, follow design Decision 7:
  - restore the previous `SYSTEM_PROMPT` and remove the test of task 2.1
  - delete `specs/answer-generation/spec.md` from this change
  - set `skip_specs: true` in `.openspec.yaml`

  Then reword the later tasks for a recorded result. Verify with `openspec validate
  answer-partial-questions --strict`.

## 4. The record

- [x] 4.1 Add a section to `docs/evaluation.md`, after "Choosing Claude Haiku 5.5":
  - the candidate prompt
  - the rule and why it isn't a significance test
  - the six runs and the result
  - the hand check
  - the review items, and the two suspect gaps left for the owner
  - that `llama3.2` gets the same prompt, unmeasured

  Verify with `pytest tests/test_docs.py`.
- [x] 4.2 In `docs/roadmap.md`:
  - rename change 9 to "Answering partly answered questions", mark it complete, and give its
    outcome
  - say that out-of-corpus abstention was already 20 of 20 with Haiku
  - add a note under the deep-evaluation items for the grounding check: whether each sentence of an
    answer is supported by the passages it cites

  Verify with `pytest tests/test_docs.py` and by reading step 4 through.
- [x] 4.3 If the prompt ships, update the documents that describe how answers behave:
  - `docs/usage.md`, where it says what happens when the indexed RFCs don't answer a question: a
    question they answer in part gets an answer that says what they don't cover
  - `README.md` and `docs/how-it-was-built.md`, only if their descriptions of not found become
    wrong

  If the candidate fails, check that no change is needed. Verify with `pytest tests/test_docs.py`.
- [x] 4.4 Update ARCHITECTURE.md:
  - **if the prompt ships:**
    - say, in step 7 of the query flow, that the prompt tells the model to answer the part of a
      question the passages support and say which part they don't
    - add a key decision with status New: a partly answered question is answered in part, with the
      gap said in the answer's prose and no schema or response field, chosen by a fixed bar over
      three runs per setting. Link this change's design.
    - set "Not found is a success, and an answer with no valid citations is treated as not found"
      to Review needed: not found now means the passages answer no part of the question
  - **if the candidate fails:** record that the change affects nothing the file describes

  Leave Current, Last reviewed and the check line unchanged. Verify with `pytest tests/test_docs.py`.
- [x] 4.5 If the prompt ships, add to `CHANGELOG.md` under `[Unreleased]`, Changed: "A question the
  indexed RFCs answer only in part now gets an answer to that part, saying what the RFCs don't
  cover, instead of not found." The entry isn't marked breaking, since the response's shape is
  unchanged. If the candidate fails, add no entry, since nothing changes for users. Verify that any
  entry sits under the existing headings.

## 5. Final checks

- [x] 5.1 Run `RFC_QA_INSTALL_TESTS=1 pytest`, `pre-commit run --all-files` with the venv on
  `PATH`, and `openspec validate answer-partial-questions --strict`. Verify that:
  - all three pass
  - no CI workflow sets a provider key or calls a provider
  - no committed file names a home directory or holds a key

## Workflow follow-up

- Work on the branch `answer-partial-questions`. Open a pull request with the decision's result in
  its description. The `test`, `quality` and `secrets` checks must pass, and `archive-check` is
  expected to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes
  are made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete. If the
  prompt ships, the archive syncs the delta spec into `answer-generation` and, in the same commit,
  repoints ARCHITECTURE.md's link to this change's design to the archived design.
- The repository owner then merges as long as CI still passes, so the code, spec and archive land
  as one commit on `main`.
