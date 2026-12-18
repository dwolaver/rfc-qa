# Tasks

In each group the tests come first: write each one, see it fail for the reason design.md measured,
then make it pass. All tests use fakes or loopback, and none makes a paid call.

## 1. Cap the retry wait

- [x] 1.1 Add tests in `tests/generation/test_anthropic_model.py` that run the real SDK against a
  fake on loopback, for every scenario of "Retry a busy Anthropic API" and "Report the tries really
  made": 6 s, 60 s, milliseconds, a date, `inf`, `x-should-retry` either way, an unreadable value and
  a connection error. Patch the SDK's sleep where only the wait's length matters. Verify that the
  long-wait and try-count tests fail before 1.2.
- [x] 1.2 Add the response hook and the true try count to `AnthropicModel`, as design.md decisions 1
  and 2 say. Verify that 1.1's tests and the existing model tests pass, and that a test finds the
  request's keyword arguments unchanged.
- [x] 1.3 Compute and state the bound as decision 3 says, with a test that the SDK's longest backoff
  is within the cap and an API test that a 120 second `Retry-After` frees the only slot at once.
  Verify that the packaged configuration states 436 and its two conditions, startup's configuration
  and each call's timeout, on one line, and test "Configuration edited after startup".
- [x] 1.4 Update `docs/api.md`'s startup line and "The deadline and the cap", and say that the cap
  also applies to `rfc-query` and to scoring the configured model, in `docs/evaluation.md` too.
  Say that an edit while the server runs isn't in the stated bound until a restart. Verify that no
  `421.5` or "short retry waits" remains in `docs/` and the docs tests pass.

## 2. Keep questions out of the output

- [x] 2.1 Add the marker test: a real `rfc-serve` or uvicorn on loopback, its whole standard output
  and error captured, with a question holding a marker sent through every scenario of "Log no
  question text by default", "Keep a provider's message short and without the question", "Log only
  known paths and methods", "Record a bug only in the request log" and "Keep questions out of the
  commands' diagnostics", at no verbosity and at `-vv`. Verify that it fails today for each leak in
  design.md's table, named one by one.
- [x] 2.2 Add `log_questions` to `create_app` and `--log-questions` to `rfc-serve`, null the
  `question` by default, and log only known paths and methods. Verify the tests for "Log questions
  only when asked" and "Log only known paths and methods", and update the existing tests that read
  `question`, `path` or `method`.
- [x] 2.3 Contain bugs as decision 5 says, in every worker-thread call and in the outermost user
  middleware, replacing the `bug` handler. Verify that the four scenarios of "Record a bug only in
  the request log" pass, that no task's `repr` holds the marker, and that each response keeps its
  status, body and `X-Request-ID`.
- [x] 2.4 Add `provider_text()` and its context variable as decision 6 says, and use it at every
  place that takes Anthropic's or Ollama's error text. Verify with a quote across the cut, each
  matched form, a one-word question, a spend-limit message and concurrent questions that each
  redact only their own text.
- [x] 2.5 Log the search text's length in `keyword_index.search`, and have `rfc-serve` remove
  `ANTHROPIC_LOG` unless questions are logged, before the SDK is imported. Verify with a subprocess
  test of both settings and a test that importing the command and the app doesn't import
  `anthropic`. Then verify that all of 2.1 passes.
- [x] 2.6 Update `docs/api.md`'s flags, request log table and example, and the notes on bugs and on
  `create_app` leaving `ANTHROPIC_LOG` alone. Verify that the docs say what stays possible, a
  provider's paraphrase and a platform's own log, and that the docs tests pass.

## 3. Turn the API's pages off

- [x] 3.1 Add `api_docs` to `create_app` and `--no-docs` to `rfc-serve`, passing `None` for both URLs
  explicitly and keeping `docs` and `redoc` from the page as decision 9 says. Verify each scenario
  of "Turn the API's pages off", with no page, a built page, and colliding files and directories,
  including the paths that only normalize to those names, and that the exported schema doesn't
  depend on it.
- [x] 3.2 Document the flag in `docs/api.md`. Verify that the docs tests pass.

## 4. Rename the health paths

- [x] 4.1 Serve `/health` and `/ready` and remove the old paths, renaming the handlers and keeping the
  old names from the page as decision 9 says. Update
  `tests/test_api.py`, `tests/test_image.py` and `tests/test_install.py`. Verify that the old paths
  return 404 with no page, a built page, and colliding files and directories, and that `RFC_QA_INSTALL_TESTS=1 pytest tests/test_install.py`
  passes.
- [x] 4.2 Run `python -m scripts.export_openapi` and `npm run gen:api`. Verify that
  `python -m scripts.export_openapi --check` and `npm run check` pass and that the generated diff is
  only the two routes.
- [x] 4.3 Update `docs/api.md` and `docs/docker.md`. Verify that `git grep -n -E "healthz|readyz"`
  finds only the changelog, archived changes, main specs not yet synced, the roadmap's history and
  tests or docs that say the old paths are gone.

## 5. The image

- [x] 5.1 Add `--no-docs` to the supervisor's server command, with a test in
  `tests/scripts/test_container_entrypoint.py` that it's there and `--log-questions` isn't.
- [x] 5.2 Add image tests for "Keep the public surface small", including a run with
  `ANTHROPIC_LOG=debug`. Verify that they pass against a fixture image built with the `image` job's
  commands, never the real index.
- [x] 5.3 Say in `docs/docker.md` that the image serves no API pages and logs no question text.
  Verify that the docs tests pass.

## 6. Project documents

- [x] 6.1 Update `docs/roadmap.md`: mark change 1 done in step 8, name the new paths there and in
  step 9's line, and add to change 3 what design.md hands it. Verify each of the four items is in
  the roadmap or is covered by words already there.
- [x] 6.2 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill:
  the workflows, diagrams, interface tables, log fields, flags and paths this change touches. In the
  key decisions, mark "The request log records each visitor's question as typed" `Superseded` with
  a link to this change, add as `New` a decision that no question text is logged unless asked,
  linking this change's design, and set the deadline row to `Review needed`, since its assumption
  about `Retry-After` and its 421.5 s changed. Verify that no other row, Last reviewed or the check
  line changed.
- [x] 6.3 Add to `CHANGELOG.md` under [Unreleased]: Changed, marked breaking, the health paths and
  the log's question, with what to do about each, and the retry cap and stated bound; Added, the
  two flags; Fixed, the long wait holding a slot and text reaching logs by other routes. Verify
  that the docs tests pass.

## 7. Integration

- [x] 7.1 Run the whole suite with the install tests, pre-commit on all files, `npm run check`, the
  `image` job's commands and `openspec validate harden-server --strict`, and confirm that
  `query.toml`, the lock and the measured request are unchanged. Verify that all pass.

## Workflow follow-up

- The plan is reviewed on this change's pull request before apply. Apply then runs on the same
  branch, so the pull request grows to hold the code.
- After apply, the owner reviews the code and CI runs on the pull request. Changes before archive
  are made in the active change.
- The archive is the last step on the same branch. Its commit repoints ARCHITECTURE.md's links to
  this change's archived design.
- The owner merges while CI still passes, so the code, specs and archive land as one commit on
  main.
