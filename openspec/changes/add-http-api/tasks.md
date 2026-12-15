# Tasks

## 1. The extra and its dependencies

- [x] 1.1 In `pyproject.toml`:
  - add an `api` extra with FastAPI and uvicorn, each with a lower bound at the version
    `requirements-dev.txt` pins;
  - add the `rfc-serve` script, pointing at `rfc_qa.api:main`.

  In `requirements-dev.txt`:
  - install the project as `-e .[api]`;
  - pin FastAPI and uvicorn to exact versions.

  Verify:
  - `pip install -r requirements-dev.txt` succeeds;
  - `pip check` reports no conflict;
  - `python -c "import fastapi, uvicorn"` works in the venv.
- [x] 1.2 Check that a plain install still has no web framework: install the project without the
  extra into a fresh venv in the scratchpad, and verify that `import fastapi` fails there while
  `rfc-query --help` works.

## 2. The application

- [x] 2.1 Create `src/rfc_qa/api.py` with `create_app(config_dir=None, data_dir=None,
  answer_model=None, timeout_seconds=30, max_in_flight=8)` and the Pydantic models for the question,
  the answer with its five timings, and the error (design: "The answer body", "Errors").
  - `POST /api/query` is an `async def` endpoint that awaits `query()` in a worker thread with
    `run_in_threadpool`. It maps the response to the answer body, or to the status, code name and
    fixed message in the `http-api` spec.
  - The ID is `uuid4().hex`, in the body and the `X-Request-ID` header.

  Add `tests/test_api.py`, using FastAPI's test client, a fake answer model and the existing fake
  Ollama fixture, covering:
  - an answered question, compared field for field with `query()` given the same fake reply;
  - a declined question and a rejected answer, both with status 200;
  - each of the five error codes, with its status and exact fixed message;
  - the ID in the body and the header, and two IDs differing;
  - the timings: all five fields, `null` where `query()` didn't measure, and no model-loading or
    cold-start field;
  - a missing Anthropic key giving 500 `CONFIG_INVALID`, with nothing sent to the fake client.

  Verify with `pytest tests/test_api.py`.
- [x] 2.2 Check that each question is independent of the others (design: "Each question independent
  of the others"). `query()` must never run on the event loop, and the ID and log fields must be
  passed as values. Add a test where a fake answer model holds question A on a `threading.Event` while
  question B is asked through the test client from another thread. Check that:
  - B's response returns while A is still held, and `/healthz` responds meanwhile;
  - each response carries its own question's answer, citations, ID and timings;
  - each request log line carries its own ID, question and outcome;
  - when A fails with a model error, B is still answered normally.

  Verify with `pytest tests/test_api.py`. Check too that the test fails when the endpoint is
  temporarily changed to call `query()` directly, on the event loop.
- [x] 2.3 Add the deadline, the cap and the bound (design: "Every request ends").
  - The endpoint waits for `query()` with `asyncio.wait_for` and `timeout_seconds`, and answers 504
    `TIMED_OUT` when it passes.
  - A slot is taken without waiting from an `asyncio.Semaphore` of `max_in_flight`. When none is
    free, the endpoint answers 503 `BUSY` with `Retry-After: 5`, before `query()` is called.
  - A slot is released only when the worker thread finishes, which may be after the deadline. A
    timed-out question's request log gets its `late` line then.
  - A function works out the bound on a question's slot from a `QueryConfig`.

  Add tests, with a fake answer model held on a `threading.Event` and deadlines of a fraction of a
  second, that:
  - a held question gets 504 at the deadline, not when it's released;
  - its slot stays taken until it's released, and is free afterwards;
  - with `max_in_flight=2`, a third question gets 503 `BUSY` and `Retry-After: 5` at once, and the
    fake model and fake Ollama receive no call for it;
  - `/healthz` returns 200 while every slot is taken;
  - the timed-out question's `late` line carries its ID and `query()`'s outcome;
  - the bound for the packaged configuration is twice the Ollama timeout, plus the answer model's
    timeout times its tries, plus the SDK's backoff, and that halving the answer model's timeout
    lowers it by that share;
  - the startup line says the bound assumes the provider asks for short retry waits.

  Verify with `pytest tests/test_api.py`.
- [x] 2.4 Reject invalid questions in the endpoint, before `query()` is called:
  - empty or only whitespace;
  - longer than 500 characters;
  - a malformed body, through a handler for FastAPI's validation error that returns status 400 and
    the error body.

  Add tests for each reason's exact message, for 500 characters accepted and 501 rejected, and that
  the fake answer model and fake Ollama receive no call for a rejected question. Verify with
  `pytest tests/test_api.py`.
- [x] 2.5 Add a test that no response body or header contains a failure's detail. Cause each code's
  failure, including a missing index and a provider refusal from the fake model, and check that:
  - the body holds only the fixed message;
  - no response names the index path, `rfc-ingest`, an environment variable or the fake provider's
    message.

  Verify with `pytest tests/test_api.py`.
- [x] 2.6 Add `GET /healthz` and `GET /readyz` (design: "Readiness without a paid call").
  - The index check uses the reads `query()` makes before retrieving.
  - The embedding check uses `embedding.model_digest`.
  - The answer model check builds the configured model the way `query()` does.
  - The capacity check reads the free slots without taking one.
  - A failed check reports a fixed word, and logs its detail at `WARNING`.

  Add tests for:
  - all checks `ok`;
  - a missing index;
  - Ollama unreachable;
  - the Anthropic key unset, with the fake Anthropic client receiving no request;
  - every slot taken, giving `busy` while the other checks still run;
  - a check that hangs past the deadline, giving 503 at the deadline with the unfinished checks
    `timed_out`;
  - `/healthz` returning 200 with no index;
  - no address or path in a `/readyz` body.

  Verify with `pytest tests/test_api.py`.
- [x] 2.7 Emit the request log: one `INFO` record on the `rfc_qa.api` logger for each `/api`
  request, whose message is one line of JSON with the fields in design "The request log", and no
  record for `/healthz` or `/readyz`. Add tests, using `caplog`, that:
  - an answered, a declined, a rejected, a failed, a timed-out and a busy question each produce one
    line of valid JSON with the right outcome and ID, and `"late": false`;
  - a failure's line holds `query()`'s detailed message;
  - the probes produce none.

  Verify with `pytest tests/test_api.py tests/test_logging.py`.
- [x] 2.8 Check the published schema: add a test that `/openapi.json` describes `POST /api/query`
  with the question body, the answer body and its five timing fields, and the error body. Verify with
  `pytest tests/test_api.py`.

## 3. The command

- [x] 3.1 Add `main()` to `rfc_qa.api`, run by `rfc-serve` and `python -m rfc_qa.api`. It needs
  these flags:
  - `--host`, default `127.0.0.1`;
  - `--port`, default `8000`;
  - `--timeout`, in seconds, default 30, a positive number;
  - `--max-in-flight`, default 8, an integer from 1 to 32;
  - `--config-dir`, `--data-dir` and `-v`, through `rfc_qa.cli`.

  At startup it:
  - resolves both directories with `paths.resolve_config_dir` and `paths.resolve_data_dir`;
  - reports an `RfcQaError` as one line with status 1;
  - attaches a handler that always writes the request log to standard error;
  - writes the bound on a question's slot to standard error as one line;
  - runs uvicorn in one process with its access log off.

  Import FastAPI and uvicorn only after the arguments are parsed. Without them, print one line
  naming `rfc-qa[api]` and exit 1.

  Add tests in `tests/test_api.py`, `tests/test_logging.py` and `tests/test_errors.py` for:
  - the defaults and the flags reaching uvicorn and `create_app`, with uvicorn's `run` replaced by a
    fake;
  - `--max-in-flight 33` and `--timeout 0` rejected with the parser's usage message and status 2;
  - the startup line stating the bound, with and without `-v`;
  - a missing configuration directory reported once, with status 1;
  - the missing-extra message, simulated by making the import fail;
  - the request log shown without `-v`, and the library's `INFO` records only with it.

  Verify with `pytest`.
- [x] 3.2 Run the server for real on the owner's index, with no paid call. Start `rfc-serve` with
  `ANTHROPIC_API_KEY` unset, then check that:
  - `/healthz` returns 200;
  - `/readyz` returns 503 with the answer model check failing and the others `ok`;
  - a question returns 500 `CONFIG_INVALID`, with the missing key's message in the request log;
  - a 501-character question returns 400;
  - the startup line states the bound, about 422 s with the packaged configuration.

  Then check a hang for real, still with no paid call:
  - point `OLLAMA_BASE_URL` at a local port that accepts connections but never replies;
  - start the server with `--timeout 2 --max-in-flight 1`;
  - check that the first question gets 504 `TIMED_OUT` after about 2 seconds;
  - check that a second question asked meanwhile gets 503 `BUSY` at once;
  - check that `/healthz` still returns 200 and `/readyz` reports `busy`.

  Report the outputs to the owner. A real answer through the server would be a paid call, so make
  one only with the owner's approval at the time.
- [x] 3.3 Extend the install test in `tests/test_install.py`, and the CI job that runs it:
  - install the built wheel with its `api` extra into the fresh environment;
  - start `rfc-serve` on a free port from outside the checkout, on the index the test already
    builds;
  - check that `/healthz` returns 200, and that a question gets 500 `CONFIG_INVALID` with the
    missing key's message in the request log;
  - stop the server.

  Check too that `rfc-serve` without the extra prints the extra's name and exits 1. Verify with
  `RFC_QA_INSTALL_TESTS=1 pytest tests/test_install.py`.

## 4. Documentation

- [x] 4.1 Write `docs/api.md`, linked to the README before its first section. It covers:
  - installing the extra and running `rfc-serve` with its flags;
  - `POST /api/query` with an answer, a declined question and an error, as examples;
  - the status and message table, including `TIMED_OUT` and `BUSY`;
  - the deadline, the cap on questions in flight, and the bound stated at startup: what a visitor
    sees when a dependency hangs, and how the server recovers;
  - the ID and `X-Request-ID`;
  - `/healthz`, `/readyz` and `/openapi.json`;
  - the request log's fields, and that it records the question.

  Add it to the README's documentation table, and mention `rfc-serve` in the README's quick start.
  In `docs/usage.md`'s sections on `-v` and on errors, say that `rfc-serve` follows them, and link
  to `docs/api.md`. Verify with `pytest tests/test_docs.py`.
- [x] 4.2 In `docs/roadmap.md`:
  - write step 5's entry as its three changes in order, as step 4's are, with this one marked
    complete: the API around `query()`, citations a page can use, and the answer without the RFCs,
    on a click, by the answer's ID;
  - add to "Decisions for later", due by step 8:
    - whether the request log keeps the visitor's question, and in what form;
    - whether to cap how long the Anthropic SDK waits when a reply's `Retry-After` asks, which
      today leaves the bound on a slot up to Anthropic.

  Verify with `pytest tests/test_docs.py` and by reading steps 5 to 8 through.
- [x] 4.3 Add the change's entry to `CHANGELOG.md` under `[Unreleased]`, Added. It should say that
  the HTTP API and `rfc-serve` are available with the `api` extra, and what a client gets: answers,
  declines as answers, errors with fixed messages, an ID, a deadline and a cap on questions in
  flight, health checks and a request log. Verify
  with `pytest tests/test_docs.py`.
- [x] 4.4 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill:
  - the overview diagram gains the API;
  - a workflow for answering a question over HTTP;
  - the public interfaces gain the routes, their bodies, `rfc-serve` and the `api` extra;
  - the internal interfaces gain `create_app` and `main`.

  Add key decisions with status `New` and Last reviewed `-`, linking this change's design:
  - the API wraps `query()` unchanged, and sends fixed error messages with the detail only in the
    log;
  - FastAPI in an optional extra;
  - every question has a deadline and a slot, and the slot is held until the work really finishes,
    because a running thread can't be cancelled;
  - the request log records the question, to revisit before step 8.

  Leave the check line unchanged. Verify every name the edits add against the code, and run
  `pytest tests/test_docs.py`.

## 5. Final checks

- [x] 5.1 Run `RFC_QA_INSTALL_TESTS=1 pytest`, pre-commit on all files, and `openspec validate
  add-http-api --strict`. Check that no changed or new file names a home directory or contains a
  key. Verify that all pass.

## 6. Review fixes

The pull request's review raised nine points; the owner chose to fix all nine, with a 400 for an
oversized body, a new `INTERNAL_ERROR` code for a bug, and the error body for routing errors.

- [x] 6.1 Turn away a POST to `/api` whose body passes 16 KiB, with `Content-Length` or in chunks,
  reading no further, as 400 `INVALID_QUERY` with the too-long message; log at most the first 500
  characters of a question, with its full length. Test both ways of sending, that the middleware
  stops reading at the cap, and the cut log line.
- [x] 6.2 Run one set of readiness checks at a time, with every probe that comes meanwhile waiting
  for it. Test that repeated probes during a hang start one set.
- [x] 6.3 Make readiness read the index as a question does, including its record of obsolete RFCs,
  and check the prompt budget through `budget_error`, now public in `rfc_qa.query`; read capacity
  after the checks. Test each against what a question gets, and a slot taken during the checks.
- [x] 6.4 Make `create_app` raise `ValueError` for a deadline that isn't positive and finite or a
  cap outside 1 to 32. Test the values on both sides of each limit.
- [x] 6.5 Answer a routing error under `/api` with the error body, an ID and a log line: 404
  `NOT_FOUND` and 405 `METHOD_NOT_ALLOWED` with `Allow`. Answer a bug with 500 `INTERNAL_ERROR` and
  log its traceback, also on the late line of a timed-out question. Test each, and that a path
  outside `/api` keeps FastAPI's response.
- [x] 6.6 Report the missing extra only when one of its packages is missing, and raise any other
  import failure. Test both.
- [x] 6.7 Update the spec, the design, `docs/api.md` and `ARCHITECTURE.md` for 6.1 to 6.6. Verify
  with `openspec validate add-http-api --strict` and `pytest tests/test_docs.py`.
- [x] 6.8 Repeat the final checks of 5.1.

## Workflow follow-up

- Work on the branch `add-http-api`. Open a pull request. The `test`, `quality` and `secrets` checks
  must pass, and `archive-check` is expected to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are
  made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete. The
  archive syncs the delta specs: the new `http-api` capability, and `project-packaging`,
  `diagnostic-logging`, `error-handling` and `continuous-integration`. In the same commit, it
  repoints ARCHITECTURE.md's links to this change's design to the archived design.
- The repository owner then merges as long as CI still passes, so the code, spec and archive land as
  one commit on `main`.
