# Tasks

## 1. Preconditions

- [x] 1.1 Confirm that the v0.4.0 rescore sheet still matches the golden set. Run
  `python -m scripts.judge_answers grades eval/baselines/v0.4.0/answers-20261209T013830Z.grades.toml eval/baselines/v0.4.0/answers-20261209T013830Z.jsonl`.
  Verify that it exits 0, and that its fact totals are 51 stated, 184 missing and 24 contradicted
  out of 259.

  If anything differs, stop and report it.
- [x] 1.2 Check the design's candidate table against each provider's docs once more, on the day
  calibration starts:
  - the model IDs;
  - the reply formats;
  - the default reasoning settings;
  - Qwen's Singapore address form;
  - that `mistral-large-4-0` is still GA.

  Record any difference in the design before writing code. If a candidate has been retired, stop and
  ask the owner.

## 2. The hosted judge client

- [x] 2.1 Add `scripts/hosted_judge.py` with the provider table: name, default address or none,
  address variable, key variable and reply format (design Decision 3). Add a function that resolves
  a provider's address and key from the environment.

  Verify with tests, in `tests/scripts/test_hosted_judge.py`, for spec scenarios:
  - "Provider not offered";
  - "Address replaced";
  - "Provider without a default address";
  - "Key not set".
- [x] 2.2 Build a hosted request from `judge_answers.build_messages` and the verdict schema with
  `additionalProperties: false` (design Decisions 1, 3 and 4).
  - Set no temperature, reasoning effort or token limit.
  - For `json_object` providers, add the format line as a second system message.
  - Send through one seam, `_post`, to `<address>/chat/completions` with a bearer key.
  - Read the reply's `choices[0].message.content` with `judge_answers.parse_verdict`.

  Verify with tests for spec scenarios "Same request as an Ollama judge" and "Provider without JSON
  Schema", and that the Ollama request body is unchanged.
- [x] 2.3 Add retries and error handling (design Decision 7): 4 tries, waits of 5, 20 and 60 seconds
  or a shorter `Retry-After`, and a timeout of 300 seconds. Raise `JudgingError` for a rejected key,
  an unknown model or another refused request. The tests replace the wait.

  Verify with tests for spec scenarios "Rate-limited once" and "Provider keeps failing", and for 401,
  404, a timeout on every try, and a 200 reply that isn't a verdict giving `judge-error`.
- [x] 2.4 Add the check request (design Decision 6). It sends the fixed example, requires a verdict,
  and returns the reply's `model` field.

  Verify with tests for spec scenarios "Key rejected", "Model unknown" and "Check reply isn't a
  verdict".
- [x] 2.5 Make sure the key is never shown (design Decision 9). Error messages come from the status
  code and the provider's error text only.

  Verify with a test for spec scenario "Key kept out of the output". It runs a hosted judge with
  `-v` and a fake key such as `sk-test-NEVER-SHOWN`, and checks captured output, log records and the
  judged file.

## 3. Judging with a hosted judge

- [x] 3.1 In `scripts/judge_answers.py`, add `--judge-provider` and the `Judge(provider, model,
  version)` type for `DEFAULT_JUDGE`, still `None` (design Decision 5). Route a hosted judge's facts
  through `hosted_judge`. Run the check request before the judged file is opened.

  Verify with tests for spec scenarios:
  - "Judge model named without a provider";
  - "Provider named without a model";
  - "Judge model not pulled";
  - "Judged run", with a fake provider.

  Every existing test in `tests/scripts/test_judge_answers.py` must pass unchanged.
- [x] 3.2 Write the judged file's first line as design Decision 8 says, and print the version where
  the digest was printed, in `judge` and `compare`. Read a first line without `judge_provider` as
  Ollama's.

  Verify with tests for spec scenarios "Hosted judge recorded" and "Judged file from before hosted
  judges". For the second, use a committed file in `eval/calibration/`.
- [x] 3.3 When the default judge is used and the check request reports a version other than
  `DEFAULT_JUDGE.version`, print the warning before the first fact. Verify with a test for spec
  scenario "Provider updated the model", with `DEFAULT_JUDGE` replaced in the test.
- [x] 3.4 Document hosted judges in `docs/evaluation.md`'s "Judging answers":
  - the providers, their variables, and that keys are never written;
  - `--judge-provider`;
  - the check request and retries;
  - the new judged-file fields;
  - that each candidate runs at its vendor's default reasoning, with DeepSeek's format line.

  Update the module docstring's usage, and the sentences that say judging needs Ollama. Verify with
  `pytest tests/test_docs.py`.
- [x] 3.5 Update ARCHITECTURE.md:
  - the scripts list entry for `judge_answers.py`, and add `hosted_judge.py`;
  - the judging flow and its diagram;
  - the CLI table row for `judge`;
  - the six new environment variables;
  - the judged-file format.

  Verify with `pytest tests/test_docs.py`, and by reading each passage against the code.

## 4. Calibrate

Each step here sends public RFC text, `llama3.2`'s answers and golden questions to the provider. The
owner sets the keys and Qwen's address in the shell. Neither goes in a file in the repository.

- [ ] 4.1 Judge the v0.4.0 rescore run with `--judge-provider mistral --judge-model mistral-large-4-0`.
  Compare the result with the rescore sheet and save the output.
  - If it fails, record the result and go to 4.3 with Qwen.
  - If it passes, judge the run again with
    `--output eval/baselines/v0.4.0/answers-20261209T013830Z.judged-mistral-large-4-0.2.jsonl` and
    compare that too.

  Verify that both judged files report the same `judge_model_version`.
- [ ] 4.2 Count the facts whose verdicts differ between the two judged runs, with a one-off `jq` or
  Python command that is recorded in the saved output.
- [ ] 4.3 If Mistral didn't pass both runs, do 4.1 and 4.2 with `--judge-provider qwen --judge-model
  qwen4-max`. If Qwen didn't pass both either, do them with
  `--judge-provider deepseek --judge-model deepseek-v4-pro`.
  - Stop at the first judge that passes both runs with one reported version.
  - Don't run any judge after it.
- [ ] 4.4 Judge the v0.3.0 calibration run, `eval/calibration/answers-20261128T144235Z.jsonl`, once
  with each judge tried, and compare each with its sheet, for information.
- [ ] 4.5 Save every comparison's output as `eval/experiments/calibrate-hosted-judge-<date>.txt`, with
  the model versions and the changed-verdict counts. Commit the judged files beside their runs.

  Verify with `grep` that no saved file names a home directory or contains a key.

## 5. Apply the outcome

- [ ] 5.1 If a judge passed, set `DEFAULT_JUDGE` to its provider, model and the reported version.
  Update the `--judge-model` help, the docs' commands and ARCHITECTURE.md's `DEFAULT_JUDGE`
  sentences. If none passed, leave `DEFAULT_JUDGE` as `None`.

  Verify with a test that `DEFAULT_JUDGE` is used when no flag is given, and with `pytest`.
- [ ] 5.2 In `docs/evaluation.md`'s "Calibration results", add the v0.4.0 rescore results:
  - a table with each judge tried, its version, both runs' agreement and contradiction recall, the
    changed-verdict count, and the result;
  - the v0.3.0 results for each, marked for information because the prompt was tuned on them;
  - the risk that the judge was calibrated on `llama3.2`'s short answers, and that change 9's
    hand grades check it on the winner's.

  Update "Calibrate again for ..." to cover a new reported version of a hosted judge. Verify with
  `pytest tests/test_docs.py`.

## 6. Roadmap, decisions and changelog

- [ ] 6.1 In `docs/roadmap.md`, add this change as step 4's change 6, complete with its outcome.
  - Renumber the cloud model, abstention and release to 7, 8 and 9, and update their dependencies.
  - Rewrite the cloud model's entry for the owner's decisions: a hosted API only, and three
    candidates from Anthropic, OpenAI and Google, each through its own SDK.
  - Reword change 4's line, so that abstention no longer reads as coming before the cloud model.

  Verify with `pytest tests/test_docs.py` and by reading step 4 through.
- [ ] 6.2 In ARCHITECTURE.md's key decisions:
  - Set "A judge is used by default only after passing calibration ..." to Review needed, saying the
    bar is now measured on the v0.4.0 rescore sheet in two runs, and a hosted judge is recalibrated
    on a new reported version.
  - Add a decision with status New: hosted judges from a fourth family, called directly through
    `requests`, with each vendor's default reasoning. Give its evidence and assumptions, and link this
    change's design.

  Verify with `pytest tests/test_docs.py`.
- [ ] 6.3 Add entries to `CHANGELOG.md` under `[Unreleased]`:
  - under Added, hosted judges with `--judge-provider`, and the calibration results;
  - under Changed, the judged file's new fields, and `DEFAULT_JUDGE` if a judge passed.

  Verify that they sit under the existing headings.

## 7. Final checks

- [ ] 7.1 Run `RFC_QA_INSTALL_TESTS=1 pytest`, `pre-commit run --all-files` with the venv on `PATH`,
  and `openspec validate calibrate-hosted-judge --strict`. Verify that all pass, that CI makes no
  provider call, and that no committed file names a home directory or holds a key.

## Workflow follow-up

- Open a pull request from `calibrate-hosted-judge` with the calibration results in its
  description. The `test`, `quality` and `secrets` checks must pass, and `archive-check` is expected
  to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are
  made in this change, before the archive.
- Archive the change on the same branch as the last step, which syncs its delta spec into
  `answer-evaluation`. In the same commit, repoint ARCHITECTURE.md's links to this change's design to
  the archived design.
- The repository owner then merges as long as CI still passes.
