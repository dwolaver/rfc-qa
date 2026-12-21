# Tasks

## 1. The setting

- [x] 1.1 Add `deadline_seconds = 30` to `[llm.anthropic]` in `src/rfc_qa/config/query.toml`, set
  `timeout_seconds` to 15, and explain both in the file's comments: the deadline covers every try
  and wait, and each try waits 15 s. Verify that the packaged configuration loads.
- [x] 1.2 Read `llm.anthropic.deadline_seconds` into `AnthropicSettings` in `src/rfc_qa/query.py`,
  checked as a positive finite number like the other timeouts. Verify with tests that a missing,
  zero, negative, infinite or non-numeric value fails with the configuration error code naming it,
  before any model is called.
- [x] 1.3 Add the setting to every test configuration and constructor: `tests/conftest.py`'s
  `query_config`, the tests that build `AnthropicSettings` directly, such as
  `tests/generation/test_anthropic_model.py`, and any other test that writes `[llm.anthropic]`.
  Verify that the whole suite passes, Ollama's tests included, before the call changes.
- [x] 1.4 Describe the deadline and the 15 s try in `docs/configuration.md`. Verify that the docs
  tests pass.

## 2. The deadline on the call

- [x] 2.1 Make `_client()` build the SDK's async client, with its response hook as a coroutine and a
  request hook that counts the tries, and call it only inside each call's coroutine, never when the
  model is built. Make `_send` run `messages.create` with `asyncio.run()` under
  a deadline timed from the start of `_send`, with the client opened by `async with` so that it's
  closed however the call ends, as design decisions 1 and 2 describe. Update the autouse guard in
  `tests/conftest.py` that refuses a real client to the new `_client()`. Verify that the unit tests
  of requests, replies, retries and failures pass against async fakes of `_client()`, that the fake
  is closed after an answer and after an error, and that building the model, as the readiness check
  does, makes no client.
- [x] 2.2 Catch the `TimeoutError` that `asyncio.timeout_at` raises at the deadline, which isn't one
  of the SDK's exceptions, and raise `ModelUnavailableError`, naming
  `llm.anthropic.deadline_seconds` and its value, and the tries counted, or no number when none was
  sent, as design decision 4 describes. Verify with unit tests, using a deadline of a fraction of a
  second: a fake that never answers fails on time with `MODEL_UNAVAILABLE`, not a bug, and is
  closed; one that hangs once and then answers succeeds; the message gives the count; and an answer
  without the RFCs gets the same deadline.
- [x] 2.3 Add a wire test that runs the real SDK against `tests/fake_anthropic.py` on this machine,
  with a short trickle and a short deadline. Verify that the query fails at the deadline, and that
  the fake's `/count` drops to zero soon after, which shows the connection was closed.
- [x] 2.4 Add a test that the API's question path, run through its worker thread, reaches the
  deadline and frees its slot. Verify that it passes, and that `/health` answers at once meanwhile.

## 3. The bound

- [x] 3.1 Change `slot_bound_seconds` in `src/rfc_qa/api/limits.py` to twice the Ollama timeout plus
  the deadline when the provider is `anthropic`, and make the startup line's caveat name only the
  Ollama calls. Verify with tests: 270 with the packaged configuration, smaller by half the deadline
  when the deadline is halved, unchanged for `ollama`, and the line's wording.
- [x] 3.2 Update the bound and its caveat in `docs/api.md`, and in `docs/cloud-run.md` the sentence
  that waits for a hard deadline. Verify that the docs tests pass, and that no doc but the archived
  changes and the roadmap's history still gives 436 s.

## 4. The image

- [x] 4.1 Add an image test that asks a `TRICKLE` question of the image beside the fake Anthropic.
  The image's visitor deadline is also 30 s, so the visitor gets `TIMED_OUT` first: verify that, and
  that the request log's late line for the question is `MODEL_UNAVAILABLE`, naming
  `llm.anthropic.deadline_seconds`, within the deadline plus a margin, that the fake then has no
  call in flight, long before the trickle would end, and that the image tests pass with the `image`
  job's commands.

## 5. Project documents

- [x] 5.1 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill: the
  configuration field, the per-try timeout, the call path and the stated bound. Add as `New` a key
  decision that the call to Anthropic has a deadline on the whole call, enforced by cancelling an
  async call, linking this change's design. Set the deadline row, whose 436 s changes, to
  `Review needed`. Verify that no other row, Last reviewed or the check line changed.
- [x] 5.2 Add to `CHANGELOG.md` under [Unreleased]: Added, the `llm.anthropic.deadline_seconds`
  setting; Changed, each try's timeout from 60 s to 15 s and the stated bound from 436 s to 270 s,
  noting that a `query.toml` without the setting is refused; Fixed, a trickling reply from
  Anthropic holding a question's slot past the bound. Verify that the docs tests pass.
- [x] 5.3 Update `docs/roadmap.md`: mark step 8's change 4 done. Verify that the docs tests pass.

## 6. Integration

- [x] 6.1 Run the whole suite with the install tests, pre-commit on all files, `npm run check`, the
  `image` job's commands and `openspec validate bound-model-call --strict`. Confirm that the
  measured request to Anthropic, the lock and the `Dockerfile` are unchanged. Verify that all pass.

## Workflow follow-up

- The plan is reviewed on this change's pull request before apply. Apply then runs on the same
  branch, so the pull request grows to hold the code.
- After apply, the owner reviews the code and CI runs on the pull request. Changes before archive
  are made in the active change.
- The archive is the last step on the same branch. Its commit repoints ARCHITECTURE.md's link to
  this change's archived design.
- The owner merges while CI still passes, so the code, specs and archive land as one commit on
  main.
