# Tasks

## 1. The model call as a step

- [x] 1.1 In `src/rfc_qa/generation/answer_generator.py`, add the model-call protocol and
  `ModelReply` (design Decision 1). Move the Ollama request into the protocol's one implementation,
  keeping its errors and its `num_ctx` check. `generate_answer` takes the step as an optional
  argument, defaulting to Ollama with the given settings.

  Verify that every existing generation and query test passes unchanged, and that new tests show a
  fake model receiving `build_messages`'s messages and the answer schema, and its citations checked.
- [x] 1.2 In `src/rfc_qa/query.py`, add the keyword-only `answer_model` argument and pass it to
  `generate_answer`. Verify with tests for the spec's "Answer with a model the caller supplies" and
  "Report a supplied model's failures as model failures" scenarios: a supplied model answers, its
  rejected answer is marked, its two errors map to `MODEL_UNAVAILABLE` and
  `MODEL_INVALID_RESPONSE`, and without it the Ollama call is made as before.
- [x] 1.3 Update ARCHITECTURE.md's description of `answer_generator.py`, `generate_answer` and
  `query()` for the model-call step and `answer_model`. Verify with `pytest tests/test_docs.py`.

## 2. The candidate backends

- [x] 2.1 Pin the Anthropic, OpenAI and Google GenAI SDKs in `requirements-dev.txt`, at the latest
  release on the day. Verify that `pip install -r requirements-dev.txt` succeeds in the venv, and that
  `pyproject.toml`'s dependencies are unchanged.
- [x] 2.2 Write `scripts/answer_models.py` with the provider table, one backend per provider and the
  client function the tests replace (design Decisions 2 and 6). Check each SDK's structured-output,
  token-usage and error classes against its docs first. Each backend returns a `ModelReply` with the
  input and billed output tokens, reasoning included (Decision 7).

  Verify with tests using fake clients for each provider:
  - the request carries the system and user messages, the strict answer schema, the temperature,
    reasoning setting and output limit from the table;
  - the reply's text, version and token counts are read, with reasoning tokens added where reported
    apart;
  - a rate limit, a server error, a timeout and a dropped connection are retried on the schedule, and
    `Retry-After` is used when it's under 120 seconds;
  - running out of tries, a refused key and an unknown model raise `ModelUnavailableError`, and a
    reply that isn't the answer raises `ModelResponseError`;
  - the key isn't in any message, even when the provider's error repeats it.
- [x] 2.3 Add `CANDIDATES` to `scripts/answer_models.py` with placeholder entries marked as not yet
  fixed, and make the backends refuse a model that isn't in it. Verify with a test that naming another
  model is refused.

## 3. Answer scoring with a candidate

- [x] 3.1 In `scripts/score_answers.py`, add `--answer-model PROVIDER:MODEL` (design Decision 4):
  the key check first, then the check request (Decision 5) in place of `model_digest`, then every
  question through `query(..., answer_model=...)`. Record `answer_provider` for every run and the
  candidate's version and settings, with `model_digest` null.

  Verify with tests for the spec's scenarios: hosted candidate named, provider not offered, key not
  set, key rejected, model unknown, check reply isn't an answer, hosted answer model recorded, tokens
  recorded, rate-limited once, provider keeps failing and key kept out of the output with `-v`.
- [x] 3.2 Make every reader of run files read a file without `answer_provider` as an Ollama run.
  Verify with a test that reads the committed v0.4.0 rescore run with `judge_answers grades`.
- [x] 3.3 In `docs/evaluation.md`, describe `--answer-model`, the providers and their key variables,
  the candidate table, the check request, retries and what the run file records. Update
  ARCHITECTURE.md's scripts list, the `score_answers` CLI row, the environment variables and the run
  file's fields. Verify with `pytest tests/test_docs.py`.

## 4. Sheets for named questions

- [x] 4.1 Add `--question ID` (repeatable) to `judge_answers sheet` (design Decision 9). The sheet
  holds only those questions' entries and records them in its header, and `grades` and `compare`
  refuse a limited sheet. Verify with tests for the spec's "Sheet for named questions" and "Named
  question not in the run" scenarios, and for the refusal.
- [x] 4.2 Document `--question` in `docs/evaluation.md` and in ARCHITECTURE.md's CLI table. Verify
  with `pytest tests/test_docs.py`.

## 5. The comparison

- [x] 5.1 Add a two-sided exact sign test to `scripts/candidate_test.py`. Verify with tests that
  28 gained and 8 lost give p ≈ 0.0012, 20 and 14 give p ≈ 0.39, and 0 and 0 give 1.
- [x] 5.2 Write `scripts/compare_answer_models.py` (design Decision 8), with the prices file's format.
  Verify with tests for each of the spec's comparison scenarios: leader found, judges differ, leader
  beats both, leader doesn't beat one, cheaper candidate not beaten, beaten candidate is cheaper,
  price missing, win confirmed by hand grades, win lost on hand grades and reference run. Add tests
  that a judge error leaves the question out of that test, that an unanswered question counts as none
  stated, and that a run whose SHA-256 doesn't match its judged file is refused.
- [x] 5.3 In `docs/evaluation.md`, add "Comparing answer models": the rule, its power on 80
  questions, the prices file, the hand check and the command. Add the script to ARCHITECTURE.md's
  scripts list and CLI table. Verify with `pytest tests/test_docs.py`.

## 6. Fix the candidates

Each step from here sends golden-set questions and public RFC passages to the providers. The owner
sets the three keys in the shell. None goes in a file in the repository.

- [x] 6.1 From each vendor's docs on the day, fill in `CANDIDATES`: the small, fast model's ID, its
  lowest reasoning setting, the temperature and the output limit (design Decision 3), with the date
  and the pages checked in a comment. Commit it before any candidate run.

  Verify that the check request passes for each candidate, with `score_answers --answer-model` on a
  golden set of one question, and that each reports a version.

## 7. Run and compare

- [x] 7.1 Run `llama3.2` on the current index as the reference, then each candidate once, each with
  `--output` into `eval/experiments/compare-cloud-models/`. Verify that each run asked all 100
  questions and exited with status 0.
- [x] 7.2 Judge each run once with the default judge. Verify that each judged file names
  `mistral-large-4-0` with the calibrated version, and count any judge errors.
- [x] 7.3 Write the prices file from each vendor's price page on the day of the runs, with the pages
  and the date. Verify that every candidate's model ID has a price.
- [x] 7.4 Run the comparison and save its output as
  `eval/experiments/compare-cloud-models-<date>.txt`. If the leader won on quality, write the limited
  sheets it names, have the owner grade them, and run the comparison again with `--hand-grades`,
  saving that output too. Verify that the saved output names the winner and whether it won on quality
  or on cost.
- [x] 7.5 Commit the runs, judged files, prices file and any sheets. Verify with `grep` that no
  committed file names a home directory or contains a key.

## 8. Record the outcome

- [x] 8.1 In `docs/evaluation.md`, add the results: each candidate's and the reference's measures,
  each test, the decision and, where there was one, the hand check. Verify with
  `pytest tests/test_docs.py`.
- [x] 8.2 In `docs/roadmap.md`, mark change 7 complete with its outcome, add change 8, switching the
  package to the winner, and renumber abstention and grounding to 9 and the release to 10, with their
  dependencies. Verify with `pytest tests/test_docs.py` and by reading step 4 through.
- [x] 8.3 In ARCHITECTURE.md's key decisions, add a decision with status New: the winner, chosen by
  facts stated with cost as the tie-breaker under the two-sided sign test, with its evidence and
  assumptions, linking this change's design. Verify with `pytest tests/test_docs.py`.
- [x] 8.4 Add entries to `CHANGELOG.md` under `[Unreleased]`: under Added, `--answer-model`, the
  comparison script, `sheet --question` and the comparison's result; under Changed, the run file's
  `answer_provider`. Verify that they sit under the existing headings.

## 9. Final checks

- [x] 9.1 Run `RFC_QA_INSTALL_TESTS=1 pytest`, `pre-commit run --all-files` with the venv on `PATH`,
  and `openspec validate compare-cloud-models --strict`. Verify that all pass, that CI makes no
  provider call, and that no committed file names a home directory or holds a key.

## Workflow follow-up

- Open a pull request from `compare-cloud-models` with the comparison's result in its description.
  The `test`, `quality` and `secrets` checks must pass, and `archive-check` is expected to fail until
  the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are
  made in this change, before the archive.
- Archive the change on the same branch as the last step, which syncs its delta specs into
  `answer-generation` and `answer-evaluation`. In the same commit, repoint ARCHITECTURE.md's link to
  this change's design to the archived design.
- The repository owner then merges as long as CI still passes, so the code, spec and archive land as
  one commit on `main`.
