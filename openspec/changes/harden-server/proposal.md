# Proposal

## Why

Step 8 puts `rfc-serve` behind a public link, and it was built for its owner alone: it can wait on
Anthropic for as long as a `Retry-After` asks, it logs what visitors type, it serves pages that load
third-party scripts, and its health paths end in `z`, which Cloud Run may reserve. This is step 8's
first change because it needs no cloud account, and the first private deploy depends on it.

## What Changes

- **A capped retry wait.** When Anthropic asks for a wait of more than 8 seconds, the answer model
  isn't asked again and the question fails at once. The failure's message gives the tries really
  made. This is in the shared client, so it also covers `rfc-query` and answer scoring of the
  configured model.
- **An honest bound.** The startup line becomes 436 s with the packaged settings, counting the waits
  Anthropic may ask for, and says what it assumes: that each call ends within its timeout, which
  limits one wait on the connection and not the whole call, and that the configuration is the one
  read at startup.
- **BREAKING: no question text in the server's output by default.** The log's `question` is `null`
  and `question_chars` stays. A path the API doesn't have and an unusual method are logged as
  placeholders. A bug is logged as exception types and stack frames, by the request log only, and no
  longer by asyncio or uvicorn. A provider's message is kept to 300 characters, with the question
  replaced where it's quoted exactly. The search's `DEBUG` record gives the question's length, and
  `ANTHROPIC_LOG` is ignored by `rfc-serve`.
- **`rfc-serve --log-questions`** opts in to questions, whole tracebacks, unaltered quotes and the
  SDK's log, for local use. The image doesn't pass it.
- **`rfc-serve --no-docs`** turns off `/docs` and `/redoc`. The image passes it. `/openapi.json`
  stays.
- **The page can't serve a removed path:** the old health paths, and the API's pages while they're
  off, are 404 even if the page's directory holds files with those names.
- **BREAKING: `/healthz` becomes `/health` and `/readyz` becomes `/ready`,** with no aliases. Probes
  written for v0.7.0 must change. The page calls neither.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `http-api`: the bound and its condition, what the request log holds, how bugs are logged, the
  switch for the API's pages, the health paths and what the page's directory may serve.
- `answer-generation`: the longest retry wait, and the tries a failure reports.
- `diagnostic-logging`: the search record's content, and no question text from `rfc-serve` by
  default.
- `container-image`: the API's pages off, questions unlogged, and the health paths.
- `continuous-integration`: the install check's health path.

## Impact

- **Code:** `src/rfc_qa/generation/anthropic_model.py`, `src/rfc_qa/generation/answer_generator.py`,
  `src/rfc_qa/embedding.py`, `src/rfc_qa/retrieval/keyword_index.py`, `src/rfc_qa/api/`, a small
  module for provider text, and `scripts/container_entrypoint.py`, with their tests.
- **Generated:** `web/openapi.json` and `web/src/api/schema.d.ts`, for the health paths.
- **Docs:** `docs/api.md`, `docs/docker.md`, `docs/roadmap.md`, `ARCHITECTURE.md` and
  `CHANGELOG.md`.
- **For operators:** anyone who reads `question` from the log needs `--log-questions`, and probes
  need the new paths. A throttled scoring run of the configured model can stop where it used to
  wait.
- **Not changed:** `query.toml`, the measured request, retrieval, answers and dependencies. No score
  moves, so no new baseline.
- **Not in this change:** a deadline on a whole model call, stopping work after a 504, the visitor's
  address, per-visitor limits, the US check, and anything in a cloud. The first two are handed to
  the first private deploy, change 3.
