# Design

## Context

`query()` in `src/rfc_qa/query.py` is the only way into the system that a server needs:

- **It's synchronous.** Each call reads the query configuration and opens the index. It embeds the
  question through the configured Ollama with `requests`, then calls the answer model through the
  Anthropic SDK's synchronous client.
- **It never raises for an expected failure.** It returns a `QueryResponse` with one of five
  `QueryErrorCode` values and an `error_string`.
- **That message is written for the person running `rfc-query`.** It can name the index's full
  path, the prompt budget's figures, the provider's own reply, or the environment variable to set.
- **A declined question is a success,** with `found: false`.
- **The configured model is built before retrieval,** so a missing key fails before anything is
  retrieved or sent.

The library never configures logging and never prints (`diagnostic-logging`, `error-handling`). Only
the command entry points do, through `rfc_qa.cli`.

This change is the first of step 5's three (see proposal.md). It's the only one that adds a web
framework, so its choices bind the other two and step 6's page.

## Goals / Non-Goals

**Goals:**

- A contract a browser can rely on: one JSON shape for answers and one for errors, generated as an
  OpenAPI schema that step 6 can turn into TypeScript types.
- Nothing private in a response: no path, configuration figure, key name or provider reply.
- Every request traceable from the page to the log by one ID.
- Every request answered within a deadline, and the server recovering by itself when a dependency
  hangs.
- The API's answers are exactly `query()`'s, so the v0.5.0 baseline still describes them.

**Non-Goals:**

- Changing `query()` or any type it returns. The API adapts its output; it doesn't reach into it.
- Asynchronous model calls, streaming or a shared client across requests.
- Authentication, per-visitor rate limits or a spending cap. Those are step 8's, and must precede
  the public link.
- Cancelling a question that is already running. Python can't stop a running thread, so the design
  bounds how long one runs instead.

## Decisions

### FastAPI with uvicorn, in an optional extra

The API is `rfc_qa.api`, built on FastAPI and served by uvicorn. Both are in an `api` extra, so
`pip install rfc-qa` keeps its four dependencies and `pip install 'rfc-qa[api]'` adds the server.

- **Why FastAPI:**
  - Its request and response models are Pydantic models, and Pydantic is already installed as a
    dependency of `anthropic`.
  - It generates the OpenAPI schema from those models. Step 6 can generate the page's types from
    that schema, so the page and the API can't drift apart.
  - Its worker threads run a blocking `query()` off the event loop, and an `async` endpoint can
    await one there with a deadline.
  - Its `StaticFiles` will serve step 6's page from the same origin.
- **Alternatives:**
  - Flask needs a plugin for the schema and a separate production server.
  - Starlette alone is the same machinery without the schema or the validation.
- **The `rfc-serve` command is installed even without the extra,** because a project's scripts
  don't depend on its extras. Without the extra, it exits with status 1 and a message naming the
  extra to install, instead of an import traceback. The FastAPI import happens inside the command,
  after argument parsing, so `rfc-serve --help` works without the extra.

### An application factory, with the directories fixed at startup

`create_app(config_dir=None, data_dir=None, answer_model=None, timeout_seconds=None,
max_in_flight=None)` returns the FastAPI application.

- **The directories:** `rfc-serve` resolves the configuration and data directories once, with the
  existing `paths.resolve_config_dir` and `paths.resolve_data_dir`, and passes the resolved paths to
  every `query()` call.
  - A missing configuration directory stops the server at startup, as it stops the other commands.
  - A missing index doesn't stop it, because a container may start before its data is in place.
    Queries then fail with `INDEX_UNAVAILABLE`, and `/readyz` reports it.
- **The configuration is still read on every query,** as `query()` does today. Editing
  `query.toml` takes effect at the next question without a restart.
- **`answer_model`** is passed through to `query()`. The tests use it, with the existing fake Ollama
  fixture for the embedding, so no test calls a provider.
- **The limits are checked here too.** `create_app` raises `ValueError` for a deadline that isn't a
  positive finite number or a cap outside 1 to 32, the same ranges `rfc-serve`'s flags accept. A cap
  of 0 would make every question `BUSY`, and one above 32 would take the threads kept for readiness.
  Raised in the pull request's review.

### The routes

| Route | Purpose |
| --- | --- |
| `POST /api/query` | Answer a question |
| `GET /healthz` | Liveness: the process is up. No dependency is checked |
| `GET /readyz` | Readiness: the server can answer now |
| `GET /openapi.json`, `GET /docs` | FastAPI's schema and its browsable page |

- **`/api` prefix:** API routes sit under `/api`, so that step 6's page can own `/`.
- **Probe routes at the root,** where container and cloud probes look for them.
- **No version in the path.** The page is the only client and ships with the API, in the same
  image from step 7.

### Each question independent of the others

Each visitor's question is answered on its own, and nothing from one request can appear in
another's response or log line. `query()` already allows this, because it shares nothing between
calls:

- The package holds no cache or module-level state. Its only `global`, the CLI's log handler, is set
  once at a command's startup.
- Each call reads its own configuration, opens its own SQLite connection, builds its own Anthropic
  client, makes its own Ollama requests and keeps its own timers.

The API must not undo that:

- **`query()` never runs on the event loop.** The endpoint is `async def`, so that it can hold a
  slot and wait with a deadline (see "Every request ends"). It hands `query()` to a worker thread
  explicitly, with Starlette's `run_in_threadpool`, and awaits it there. One question's wait for its
  model therefore doesn't stop the server answering others. Calling `query()` directly in the
  `async def` endpoint would run it on the event loop, and every visitor would wait in line,
  `/healthz` included.
- **The request's ID and log fields are passed as values,** never kept in a module-level variable
  or on the application object, where two threads would overwrite each other's.
- **A test holds one question open while another runs.** A fake answer model blocks question A on
  a `threading.Event` while question B is asked. The test checks that B returns first, that each
  response and log line carries its own question's values, and that a failure in one leaves the
  other untouched. A test that sends one request at a time can't catch either trap above.

Some resources are shared. They change how fast a question is answered, never what the answer is:

- **The worker threads:** 40 by default. The cap on questions in flight is well below that, so
  readiness checks always find a thread.
- **Ollama:** embeddings beyond its parallel limit queue in Ollama.
- **The Anthropic account's rate limit:** past it, a question fails with `MODEL_UNAVAILABLE` after
  the client's retries.

Limiting how many questions arrive from each visitor is step 8's rate limit. Measuring how they
queue is step 9's.

### Every request ends: a deadline, a cap and a bound

A dependency that hangs must not break the server. Without limits, the 40 worker threads would each
be held for minutes, later questions would wait in a queue with no limit, and every visitor would
wait until the backlog drained. A running thread can't be cancelled in Python, so a deadline alone
only stops the waiting: the work carries on until `query()`'s own timeouts end it. Three parts
together guarantee that every request ends and that the server recovers by itself:

1. **A deadline on every question.**
   - The endpoint awaits `query()` in the worker thread with `asyncio.wait_for`, for 30 seconds by
     default (`--timeout`). When the time passes, the visitor gets 504 `TIMED_OUT`.
   - The thread runs on. When it finishes, the request log gets a second line for the same ID,
     marked `late`, with `query()`'s outcome and timings. It shows whether the abandoned question
     still made its paid call.
   - 30 seconds is long against Haiku's median of about 1.3 s, and short against a visitor's
     patience.
2. **A cap on questions in flight, with no queue.**
   - At most 8 questions are worked on at once, by default (`--max-in-flight`).
   - The 9th gets 503 `BUSY` at once, with `Retry-After: 5`, and never waits for a slot.
   - The slot is an `asyncio.Semaphore` that is checked, not waited on.
   - **A slot is released only when the thread finishes, not when the deadline passes.**
     Otherwise the deadline would let new questions in while abandoned ones still hold threads,
     and the threads would run out again.
   - The cap also limits how fast the server can spend money, which step 8's spending cap builds
     on.
3. **A known bound on each thread.**
   - At startup, `rfc-serve` works out how long one question can hold its slot at most, from the
     configured timeouts and tries, and writes it on standard error. For example: "A question holds
     its slot for at most 422 s."
   - The bound adds two parts:
     - twice the Ollama timeout, because a question makes two Ollama calls: one lists its models, to
       check the embedding model against the index, and one embeds the question;
     - the answer model's timeout times its tries, plus the SDK's own backoff between tries, counted
       at its maximum.

     With today's settings that is 2 × 120 + 3 × 60 + 1.5, about 7 minutes.
   - The bound assumes Anthropic asks for short waits. The SDK waits as long as a 429 or 529 reply's
     `Retry-After` header asks, with no cap, so a long `Retry-After` holds a slot longer. The
     startup line says so. This is a known gap, recorded with the others under "Risks".
   - However a dependency fails, every slot is free again within the bound, without a restart.
   - `query()` and its settings stay unchanged, so the v0.5.0 baseline still holds. Tighter server
     timeouts would shrink the bound, a configuration choice for later.

With all three, a visitor always gets a response within the deadline:

- **Normally:** an answer.
- **When a dependency hangs:**
  - the first 8 questions get 504 after 30 s;
  - later ones get 503 at once;
  - within the bound, the slots free and answers resume.

Meanwhile `/healthz` always responds, because it never needs a slot or a thread.

`TIMED_OUT` and `BUSY` exist only in the API. They describe the server, not the query, so they
aren't `QueryErrorCode` values. They use the same error body as the five query codes.

### The answer body

```
200 {
  "id": "3f9c0a7e5b2d4c18a6e1f0b9d8c7a654",
  "found": true,
  "answer": "...",
  "citations": [
    {"chunk_id": "...", "rfc_number": 9110, "rfc_title": "HTTP Semantics",
     "section_number": "15.5.1", "section_title": "400 Bad Request"}
  ],
  "timings": {"total_ms": 1412, "retrieval_ms": 96, "generation_ms": 1290,
              "prompt_tokens": 2051, "answer_tokens": 87}
}
```

- **Declined:** `found: false`, the not-found answer and no citations, still with status 200.
  - A rejected answer is declined in the same way. `answer_rejected` goes to the log only; the page
    has nothing different to show for it.
- **The citations** are `query()`'s, field for field. The next change adds the link and the
  obsolete status.
- **The timings** carry the five fields the owner chose. `model_load_ms` and `cold_start` are left
  out, because only an Ollama answer model sets them, so with Haiku they would always be empty.
  - A figure `query()` didn't measure is `null`.
  - The log records every field.
  - The next change but one reuses this shape for the answer without the RFCs.

### The ID

Each request to an `/api` route gets a random 128-bit ID, written as 32 lowercase hex characters
(`uuid4().hex`).

- **Where it appears:** in the answer body, the error body, the `X-Request-ID` response header and
  the request log.
- **It's random, not sequential,** because the comparison change uses it to name an earlier
  question. A guessable ID would let anyone trigger comparisons on other visitors' questions.

### Errors: a name, a fixed message, and the detail in the log

```
503 {"id": "...", "error": {"code": "MODEL_UNAVAILABLE",
                            "message": "The answer model isn't available right now. Try again later."}}
```

| Outcome | Status | Code |
| --- | --- | --- |
| answered or declined | 200 | none |
| empty question | 400 | `INVALID_QUERY` |
| question over 500 characters | 400 | `INVALID_QUERY` |
| body that isn't `{"question": <string>}` | 400 | `INVALID_QUERY` |
| index missing or unusable | 503 | `INDEX_UNAVAILABLE` |
| embedding or answer model unreachable | 503 | `MODEL_UNAVAILABLE` |
| model reply unusable | 502 | `MODEL_INVALID_RESPONSE` |
| configuration invalid, or the answer model's key missing | 500 | `CONFIG_INVALID` |
| no answer within the deadline | 504 | `TIMED_OUT` |
| every slot taken | 503, with `Retry-After` | `BUSY` |
| body over 16 KiB | 400 | `INVALID_QUERY`, with the too-long message |
| a path under `/api` the API doesn't have | 404 | `NOT_FOUND` |
| a method the route doesn't accept | 405, with `Allow` | `METHOD_NOT_ALLOWED` |
| a bug: an exception `query()` doesn't report | 500 | `INTERNAL_ERROR` |

The fixed message for each code, and for each `INVALID_QUERY` reason, is in the `http-api` spec.

- **Why fixed messages:** `error_string` is written for the CLI's user and can name paths,
  configuration and the provider's reply. The page shows the fixed message, and the log keeps the
  detail under the same ID.
- **Codes by name:** the names are as stable as the `QueryErrorCode` values, and read better in
  TypeScript and in the log.
- **400, not FastAPI's default 422,** for a malformed body. A handler for FastAPI's validation error
  returns the same error body, so the page handles one shape. 400 is the status for a request the
  client should not repeat unchanged.
- **The length cap is checked in the endpoint, not as a Pydantic constraint.** That way the visitor
  gets the fixed sentence for that reason rather than Pydantic's description. It counts characters,
  as Python's `len` does, after nothing is stripped.
- **A key missing for the configured model** is `CONFIG_INVALID`, with status 500, because
  `configured_model()` raises `ConfigError` for it before anything is retrieved or sent. A missing
  secret is the server's misconfiguration, not an outage. The log says which key, and `/readyz`
  reports it before any visitor does.
- **A body over 16 KiB is turned away before it's read whole.** A middleware reads a POST to an
  `/api` route up to the cap, from `Content-Length` or as the chunks arrive, and answers
  `INVALID_QUERY` with the too-long message once the body passes it. A 500-character question is
  at most about 6 KiB even with every character escaped, so only an overlong question reaches the
  cap. Without it, a body of any size would be read and parsed on the event loop, then logged.
  Raised in the pull request's review, with the next three.
- **A routing error under `/api` uses the error body,** with an ID and a log line: 404 `NOT_FOUND`
  and 405 `METHOD_NOT_ALLOWED`, which keeps the `Allow` header. A client then handles one body shape
  for every `/api` response. Other paths keep FastAPI's own response.
- **A bug is answered 500 `INTERNAL_ERROR`,** with the ID, and its traceback goes to the request
  log as the detail. The endpoint catches it around `query()`, and a handler catches any other
  under `/api`; Starlette then raises it again, so uvicorn logs it as well. The error-handling
  spec's rule that bugs show their traceback holds: the traceback is in the log, not the response.

### Readiness without a paid call

`/readyz` runs four checks and returns 200 when all pass, or 503 when any fails:

```
{"ready": false, "checks": {"index": "ok", "embedding_model": "unavailable", "answer_model": "ok",
                            "capacity": "ok"}}
```

- **`capacity`:** `busy` while every slot is taken, so that step 8's load balancer can stop sending
  questions to a full server. It reads the count of free slots and takes none, after the other
  checks, which can take most of the deadline.

- **`index`:** the index exists and records the settings `query()` needs, including its record of
  obsolete RFCs, which status-aware retrieval reads. This uses the same reads `query()` makes.
- **`embedding_model`:** Ollama answers and has the configured embedding model installed. This
  uses `embedding.model_digest`, which asks Ollama for the model list and embeds nothing.
- **`answer_model`:** the configuration fits its prompt budget with the index, through the
  `budget_error` that `query()` calls, or the check is `invalid_config`; and the configured model can
  be built, which is how `query()` finds a missing key before retrieval. For Anthropic this reads the key from the environment and sends nothing.
  For an Ollama answer model it checks that the model is installed, the same way as the embedding
  model.
- **Each check reports `ok` or a fixed word,** never the detail. The detail goes to the log at
  `WARNING`, as `query()`'s failures do.
- **Never a paid call.** A probe every few seconds would otherwise cost money. The answer model's
  reachability is learned from real questions.
- **The same deadline as a question.** The checks run in a worker thread, awaited with `--timeout`.
  A hung Ollama would otherwise hold a probe for its own 120-second timeout, just when readiness
  matters most. Past the deadline, `/readyz` answers 503 with each unfinished check `timed_out`.
  The thread runs on until Ollama's timeout, like an abandoned question. Found in task 3.2's hang
  check.
- **One set of checks at a time.** A probe that arrives while a set runs waits for it, within its
  own deadline, rather than starting another. Otherwise probes every few seconds during a hang would
  each keep a worker thread for Ollama's timeout, and soon take the threads questions need, though a
  probe takes no slot. Raised in the pull request's review.

### The request log

Each request to an `/api` route produces one record on the `rfc_qa.api.requests` logger at `INFO`. Its
message is one JSON object on one line, for example:

```
{"id": "3f9c...", "method": "POST", "path": "/api/query", "status": 200, "outcome": "answered",
 "error_code": null, "error_detail": null, "answer_rejected": false, "question": "...",
 "question_chars": 41, "total_ms": 1412, "retrieval_ms": 96, "model_load_ms": null,
 "generation_ms": 1290, "prompt_tokens": 2051, "answer_tokens": 87, "cold_start": false}
```

- **`outcome`** is `answered`, `declined`, `rejected`, `failed`, `timed_out` or `busy`.
- **A timed-out question gets a second line** when its thread finishes, with the same ID,
  `"late": true`, and the outcome and timings `query()` returned. Every other line has
  `"late": false`.
- **A bug's detail is its traceback,** on the line for the request, or on the late line when it ends
  a timed-out question's work. Without `-v`, nothing else would show it.
- **At most 500 characters of a question are logged,** with `question_chars` giving its full
  length, so an overlong question can't fill the log.
- **The probe routes are not logged,** so a probe every few seconds doesn't bury the questions.
- **The library only emits the record.** `rfc-serve` attaches the handler:
  - It always writes the request records to standard error, because a server's request log is its
    output.
  - `-v` and `-vv` add the library's other `INFO` and `DEBUG` records, in the existing one-line
    format, as for the other commands.
- **uvicorn's own access log is turned off,** because it would repeat every request without the
  ID or outcome. uvicorn's startup and error messages stay.
- **The question is recorded as typed, up to 500 characters.** Until step 8 only the owner asks questions. Before the
  public link, this is revisited: a setting, a retention period, or the length only. It's recorded
  in the roadmap's "Decisions for later", due by step 8.

### `rfc-serve`

- **Flags:**
  - `--host`, default `127.0.0.1`, so the server isn't reachable from the network unless asked;
  - `--port`, default `8000`;
  - `--config-dir` and `--data-dir`, as for the other commands;
  - `--timeout`, the deadline in seconds, default 30;
  - `--max-in-flight`, the cap on questions in flight, default 8, at most 32, so that eight of the
    40 worker threads stay free for readiness checks;
  - `-v`.
- **Running it:** it runs uvicorn with a single process. `python -m rfc_qa.api` does the same.
  Questions run in FastAPI's worker threads, as "Each question independent of the others"
  describes.
- **At startup** it writes the bound on a question's slot to standard error, as one line, with or
  without `-v`.
- **Only the extra's own packages missing** (`fastapi`, `uvicorn` or `starlette`) is reported as the
  missing extra. Any other import failure is raised with its traceback, so a broken install isn't
  mistaken for a missing extra. Raised in the pull request's review.

## Risks / Trade-offs

- **The question log holds whatever is typed.**
  - Mitigation: harmless while only the owner uses it.
  - It's due for review before step 8's public link, and listed in the roadmap so it can't be
    forgotten.
- **Nothing limits how many questions one visitor sends,** only how many are in flight.
  - Mitigation: the server listens on `127.0.0.1` by default.
  - The cap of 8 limits how fast money can be spent.
  - Step 8's rate limit and spending cap must precede the public link, as the roadmap already says.
- **An abandoned question still finishes, and may still make its paid call.**
  - Mitigation: its slot stays taken until it finishes, so abandoned work can't pile up beyond the
    cap.
  - Its `late` log line records what it cost.
- **The bound is an estimate,** because each timeout limits one phase of a call, such as connecting
  or reading, not the whole call. A server that trickled out bytes could hold a thread longer.
  - Mitigation: Ollama is local and Anthropic doesn't do that, so this is recorded as a known gap
    rather than built around.
- **The bound assumes short retry waits.** The Anthropic SDK obeys a `Retry-After` header on a 429
  or 529 reply however long it is, so Anthropic decides how long a retrying question holds its slot.
  - Mitigation: Anthropic's retry waits are seconds in practice, and the startup line states the
    assumption.
  - Capping the wait means retrying in `AnthropicModel` instead of the SDK, which changes the
    library. It's listed in the roadmap's "Decisions for later", due by step 8, the public link.
- **8 in flight may be too few or too many.**
  - Mitigation: it's a flag, so step 8 can set it for the host it runs on.
  - The request log's `busy` lines show when it is reached.
- **Each question rebuilds its configuration, index connection and model client,** which a
  long-lived server could share.
  - Mitigation: the cost is milliseconds against a model call of about 1.3 s.
  - Keeping `query()` unchanged keeps the baseline valid.
  - Step 9 can measure whether sharing them is worth a change.
- **Readiness can pass while the answer model is down,** because it never calls Anthropic.
  - Mitigation: a failed question returns `MODEL_UNAVAILABLE` with status 503, or `TIMED_OUT` with
    504, and the log shows why.
- **The 500-character cap is a guess.**
  - Mitigation: the golden set's questions run from 16 to 169 characters, so the cap leaves room.
  - The cap is one constant, easy to change if real questions need more.
- **The extra's dependencies are a new surface.** FastAPI and uvicorn bring Starlette and their own
  releases.
  - Mitigation: the extra sets lower bounds from the versions tested.
  - `requirements-dev.txt` pins exact versions, so CI tests the pinned set.
