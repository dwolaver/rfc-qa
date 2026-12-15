# Proposal

## Why

Step 4 is complete: the v0.5.0 baseline measures the answers `query()` gives, from the model the
project will run. Roadmap step 5 makes those answers reachable over HTTP, so that step 6's web page,
the API's first client, has something to call. Today the only ways to ask a question are the
`rfc-query` command and the Python function.

This is the first of step 5's three changes. It wraps `query()` without changing what it returns, so
the v0.5.0 baseline still describes the API's answers. The two changes after it build on it:

1. **This change:** the API around `query()`.
2. **Citations a page can use:** each citation gains a link and its RFC's obsolete status.
3. **An answer without the RFCs:** on a visitor's click, the configured model answers the same
   question from memory alone, so the visitor can see what retrieval adds.

## What Changes

- **An HTTP API**, `rfc_qa.api`, built on FastAPI:
  - `POST /api/query` takes `{"question": "..."}` and returns the answer, with:
    - an ID for the request;
    - whether the RFCs answer the question;
    - the citations as `query()` gives them;
    - five figures: total, retrieval and generation time, and prompt and answer tokens.
  - A declined question is a normal answer with status 200, not an error.
- **Errors for a browser:**
  - Each failure maps to an HTTP status and returns the error code by name, with a fixed message
    for that code.
  - The detailed message `query()` gives, which can name paths, configuration and the provider's
    reply, goes only to the server's log.
- **A question length cap:** a question longer than 500 characters is rejected before any model is
  called.
- **Health checks:**
  - `/healthz` reports that the process is up.
  - `/readyz` reports whether the index opens, Ollama answers and the answer model's key is set. It
    never calls a paid provider.
- **A request log:**
  - One structured line per request, with its ID, outcome, error detail, figures and the question.
  - Recording the question is an assumption to revisit before step 8's public link.
- **A command,** `rfc-serve`, with `--host`, `--port`, `--config-dir`, `--data-dir` and `-v`. It's
  installed by an optional extra, `rfc-qa[api]`, so the library and the other commands don't
  depend on a web framework.
- **Documentation:**
  - The README describes `rfc-serve` and the API.
  - The roadmap's step 5 entry lists its three changes, including the comparison with the model
    alone.
  - The roadmap's "Decisions for later" gains the question-text decision, due by step 8.

Out of scope:

- Changing `query()`, its response types, retrieval or the answer prompt.
- Citation links and obsolete status (the next change).
- The answer without the RFCs (the change after it).
- Serving the web page (step 6).
- Rate limits and a spending cap (step 8).
- Metrics and aggregates (step 9).

## Capabilities

### New Capabilities

- `http-api`: the HTTP interface to the query. It covers:
  - the endpoints and their request and response bodies;
  - the mapping from query outcomes to HTTP statuses and fixed error messages;
  - the question length cap;
  - the health and readiness checks;
  - the request log;
  - the `rfc-serve` command's behavior as a server.

### Modified Capabilities

- `project-packaging`:
  - Installing the project with the `api` extra also provides `rfc-serve`, runnable as a module.
  - `rfc-serve` chooses its configuration and data directories like the other commands.
- `diagnostic-logging`: `rfc-serve` accepts `-v` like the other commands, and writes its request log
  without it.
- `error-handling`: `rfc-serve` reports a failure at startup the way the other commands report
  theirs.
- `continuous-integration`: the regular-install check also installs the `api` extra and checks that
  `rfc-serve` starts and answers from outside the checkout.

## Impact

- **Code:**
  - a new module, `src/rfc_qa/api.py`, and its command;
  - `pyproject.toml` gains the `api` extra and the `rfc-serve` script.
  - `query()` is unchanged.
- **Dependencies:** FastAPI and uvicorn, in the `api` extra only. Pydantic is already installed as a
  dependency of `anthropic`. `requirements-dev.txt` installs the extra, so the tests and type checks
  cover the API.
- **Tests:**
  - API tests through FastAPI's test client, with a fake answer model and a fake embedder, so no
    test calls a provider.
  - The CI install test gains `rfc-serve`.
- **Docs:** `README.md`, `docs/roadmap.md`, `ARCHITECTURE.md` and `CHANGELOG.md`.
- **Cost:** none in this change. Every paid call still comes from a question someone asks.
