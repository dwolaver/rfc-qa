# Spec Delta

## ADDED Requirements

### Requirement: Log no question text by default

Unless questions are logged, the server SHALL log no question's text: not in the request log, and
not through the web server's, the event loop's or a library's messages. A provider's message is the
one exception, under its own rule.

#### Scenario: Marker question

- **WHEN** a question holding a marker is answered, declined, rejected, turned away as invalid or busy, timed out with a late line, or fails
- **THEN** each request log line has a `null` question and the question's length, and the marker is nowhere on standard output or standard error

#### Scenario: Bug quoting the question

- **WHEN** an exception whose message holds the question is raised during a question's work, after its deadline, or while its response is made
- **THEN** the marker is nowhere on standard output or standard error, and the request log has the bug's line

#### Scenario: Comparison logged

- **WHEN** an answer without the RFCs is made, saved, limited or fails
- **THEN** its line has a `null` question and the remembered question's length

### Requirement: Log questions only when asked

`rfc-serve --log-questions`, and the same setting of the application factory, SHALL turn on logging
of questions: each question's first 500 characters, a bug's whole traceback and provider messages
without replacement. It SHALL be off by default.

#### Scenario: Turned on

- **WHEN** `rfc-serve --log-questions` answers a question
- **THEN** its request log line holds the question and its length

#### Scenario: Bug while on

- **WHEN** questions are logged and a question meets a bug
- **THEN** the line holds the whole traceback, with the exception's message

#### Scenario: Off by default

- **WHEN** the application is built, or `rfc-serve` runs, without the setting
- **THEN** no request log line holds a question

### Requirement: Keep a provider's message short and without the question

A message from Anthropic or Ollama in a failure's detail SHALL be at most 300 characters. Unless
questions are logged, the question SHALL first be replaced wherever the message quotes it exactly as
whole words: as sent, trimmed, with its whitespace collapsed or escaped as JSON. Where a quote and
Anthropic's key overlap, both SHALL be replaced whole.

#### Scenario: Question quoted

- **WHEN** a provider's error quotes the question exactly
- **THEN** the line keeps the rest of the message and a placeholder in place of the question

#### Scenario: Quote across the cut

- **WHEN** a provider's error quotes the question from before its 300th character to after it
- **THEN** no part of the quote is in the log

#### Scenario: Quote overlapping the key

- **WHEN** Anthropic's error quotes a question that holds the key, or repeats the key and the question is part of it
- **THEN** the log has no part of that quote and no part of that key

#### Scenario: Short question

- **WHEN** the question is `TCP` and the provider's message holds the word `TCPIP`
- **THEN** that word is unchanged

#### Scenario: Spent budget

- **WHEN** Anthropic refuses a question because the spend limit is reached
- **THEN** the line holds Anthropic's message saying so

### Requirement: Log only known paths and methods

The request log's `path` SHALL be a path of a route the API has, with any ID in it 32 lowercase
hexadecimal characters, and otherwise `(unknown)`. Its `method` SHALL be a standard HTTP method,
and otherwise `(other)`. This SHALL hold whether or not questions are logged.

#### Scenario: Text typed as a path

- **WHEN** a client requests `/api/` followed by 30,000 characters of text
- **THEN** the line's path is `(unknown)` and holds none of the text

#### Scenario: Text typed as a method

- **WHEN** a client sends `SOMETEXT /api/query`
- **THEN** the response has status 405 and the line's method is `(other)`

#### Scenario: Known route

- **WHEN** a client sends `GET /api/query`
- **THEN** the line has method `GET` and path `/api/query`

#### Scenario: ID of another shape

- **WHEN** answers without the RFCs are on and a client posts to their route with text in place of an ID
- **THEN** the line's path is `(unknown)`

### Requirement: Record a bug only in the request log

A bug met while serving any request SHALL be recorded by one request log line with outcome `failed`
and code `INTERNAL_ERROR`, outside `/api` too, and by no traceback from the web server or the event
loop. If the response hasn't started, it SHALL have status 500. A bug in readiness checks that
probes share SHALL have one line for all of them, that of the probe that started the checks.

#### Scenario: Bug outside the question's work

- **WHEN** making a response raises an exception
- **THEN** the client gets status 500, the request log has one line for the bug, and the web server logs no exception

#### Scenario: Bug after the deadline

- **WHEN** a question's work raises after its 504
- **THEN** the request log has the late line, and the event loop logs no exception

#### Scenario: Bug outside the API

- **WHEN** serving `/health` or a file of the page raises an exception
- **THEN** the request log has one line for it, with path `(unknown)` and a `null` question

#### Scenario: Bug in shared readiness checks

- **WHEN** several probes share readiness checks that end in a bug
- **THEN** each probe still waiting gets status 500, and the request log has one line, with the first probe's ID, marked late with status 503 if that probe had timed out

#### Scenario: Response already started

- **WHEN** an exception is raised after the response started
- **THEN** the request log has one line for it, and the web server logs no traceback

### Requirement: Turn the API's pages off

`rfc-serve --no-docs`, and the same setting of the application factory, SHALL remove the API's
interactive pages at `/docs`, `/docs/oauth2-redirect` and `/redoc`. They SHALL be on by default.
While they are off, the page directory SHALL NOT answer at `/docs`, `/redoc` or a path under either.
`/openapi.json` SHALL be served either way.

#### Scenario: Pages off

- **WHEN** `rfc-serve --no-docs` runs, with or without a built page's directory, and those three paths are requested
- **THEN** each returns 404, and `/openapi.json` returns the schema

#### Scenario: Page files named like the API's pages

- **WHEN** the pages are off, the page directory holds files, or directories with an index, named `docs` and `redoc`, and those paths are requested, with a trailing slash, below them, or written as `//docs` or `/x/../redoc`
- **THEN** each returns 404, without a redirect and without the file

#### Scenario: Pages on

- **WHEN** `rfc-serve` runs without the flag
- **THEN** `/docs` and `/redoc` return 200

### Requirement: Keep no old health paths

The server SHALL NOT serve `/healthz`, `/readyz` or a path under either, from a route or from the
page directory, and SHALL NOT redirect them.

#### Scenario: Old path requested

- **WHEN** `/healthz` or `/readyz` is requested from a server with or without a built page
- **THEN** the response has status 404

#### Scenario: Page files named like the old paths

- **WHEN** the page directory holds files, or directories with an index, named `healthz` and `readyz`, and those paths are requested, with a trailing slash or written as `/./healthz`
- **THEN** each returns 404, without a redirect and without the file

## MODIFIED Requirements

### Requirement: Answer each question independently

The server SHALL answer questions that arrive while others are in flight without waiting for them,
and each response, failure and log line SHALL belong only to its own request. One question's
answer, citations, ID, timings, failure or log line SHALL never appear in another's, except that a
request for an answer without the RFCs uses the question and ID of the answer it names, and requests
naming the same ID share that result.

#### Scenario: Questions in flight at once

- **WHEN** two different questions are in flight at the same time
- **THEN** each response carries its own question's answer, citations, ID and timings, and each request log line carries its own request's ID, question length and outcome, and its question while questions are logged

#### Scenario: A slow question doesn't hold up others

- **WHEN** one question is waiting on its answer model and a second question arrives
- **THEN** the second question is answered without waiting for the first, and `/health` responds meanwhile

#### Scenario: A failure stays with its question

- **WHEN** one question fails with a model error while another is in flight
- **THEN** only the failing question's response is an error, and the other is answered normally

#### Scenario: Comparisons stay with their answers

- **WHEN** answers without the RFCs are requested for two different IDs at the same time
- **THEN** each response carries only its own question's answer from memory and its own `query_id`

### Requirement: Limit the questions in flight

The server SHALL work on at most the number of questions set by `--max-in-flight`, 8 by default and
at most 32. A question that arrives while every slot is taken SHALL get status 503 at once, with
code `BUSY`, the message "The server is busy. Try again in a moment." and a `Retry-After` header of 5
seconds. It SHALL NOT wait for a slot, or reach a model.

#### Scenario: Every slot taken

- **WHEN** 8 questions are in flight and a 9th arrives
- **THEN** the 9th gets status 503, code `BUSY` and `Retry-After: 5` at once, and no model is called for it

#### Scenario: Slot freed

- **WHEN** one of the 8 questions finishes and another arrives
- **THEN** the new question is answered

#### Scenario: Server recovers by itself

- **WHEN** a dependency hangs until every slot is taken, then recovers, with each call ending within its timeout and the configuration unchanged since startup
- **THEN** within the bound the server states at startup, every slot is free again and questions are answered, without a restart

#### Scenario: Liveness while full

- **WHEN** every slot is taken
- **THEN** `/health` still returns 200 at once

### Requirement: State how long a question can hold its slot

At startup, `rfc-serve` SHALL write on standard error, as one line, the longest time a question can
hold its slot. This is the bound worked out from the configured timeouts and tries of the embedding
and answer models and the longest wait between tries, as read at startup. The line SHALL say so,
that the bound holds if each call ends within its timeout, and that a trickling reply can take
longer.

#### Scenario: Bound at startup

- **WHEN** `rfc-serve` starts with the packaged configuration
- **THEN** standard error holds one line giving the bound in seconds, 436: twice the Ollama timeout, plus the answer model's timeout times its three tries, plus two waits of 8 seconds

#### Scenario: Bound follows the configuration

- **WHEN** `rfc-serve` starts with a configuration whose answer model timeout is halved
- **THEN** the stated bound is smaller by that timeout's share

#### Scenario: Condition stated

- **WHEN** `rfc-serve` starts
- **THEN** the line says that the bound is from the configuration at startup, that it holds if each call ends within its timeout, and that a trickling reply can take longer

#### Scenario: Configuration edited after startup

- **WHEN** a timeout is raised in the query configuration while the server runs
- **THEN** the next question uses it and can hold its slot longer than the stated bound, and a restarted server states the new bound

#### Scenario: Long retry wait asked

- **WHEN** Anthropic replies that it is rate-limited and asks for a wait of 120 seconds
- **THEN** the question fails with `MODEL_UNAVAILABLE` without waiting, and its slot is free at once

### Requirement: Keep failure details out of responses

No response SHALL contain the detailed failure message of the programmatic query, a file path, a
configuration value, an environment variable's name or a provider's reply. The detailed message SHALL
be recorded in the request log under the request's ID, as far as the rules for question text in the
log allow.

#### Scenario: Missing index path hidden

- **WHEN** a question fails because the index doesn't exist
- **THEN** no part of the response names the index's path or `rfc-ingest`, and the request log's line for that request holds the detailed message

#### Scenario: Bug's traceback hidden

- **WHEN** answering a question meets a bug
- **THEN** the response holds only the fixed message, and the request log's line holds the exceptions' types and stack frames

#### Scenario: Provider reply hidden

- **WHEN** the answer model's provider refuses the request with its own message
- **THEN** the response holds only the fixed message, and the request log holds the provider's message, at most 300 characters of it

### Requirement: Report liveness

`GET /health` SHALL return status 200 while the server is running, without checking the index or any
model.

#### Scenario: Liveness without an index

- **WHEN** `/health` is requested and the index doesn't exist
- **THEN** the response has status 200

### Requirement: Report readiness without a paid call

`GET /ready` SHALL check that the index is usable as a question uses it, that the embedding model
is reachable and installed, that the configuration fits its prompt budget and the answer model can
be built, and, when it responds, that a slot is free. It SHALL return 200 when all pass and 503
otherwise, naming each check with `ok` or a fixed word. It SHALL respond within the question
deadline, and SHALL NOT call a paid provider, take a slot, or return a check's detailed message.

#### Scenario: Ready

- **WHEN** the index exists, Ollama has the embedding model, and the answer model's key is set
- **THEN** `/ready` returns status 200 and each check is `ok`

#### Scenario: Embedding model unreachable

- **WHEN** Ollama doesn't answer
- **THEN** `/ready` returns status 503, the embedding check isn't `ok`, and the body names no address or path

#### Scenario: Key missing

- **WHEN** the configured answer model is hosted and its key isn't set
- **THEN** `/ready` returns status 503 with the answer model check not `ok`, and no request is sent to the provider

#### Scenario: No paid call

- **WHEN** `/ready` is requested with every check passing
- **THEN** no request is sent to a hosted model provider

#### Scenario: A check hangs

- **WHEN** `/ready` is requested and Ollama accepts the connection but never replies
- **THEN** `/ready` returns status 503 at the deadline, with each unfinished check `timed_out` and the capacity check still reported

#### Scenario: Every slot taken

- **WHEN** `/ready` is requested while every slot is taken
- **THEN** it returns status 503 with the capacity check `busy`, and the other checks still run

#### Scenario: Slot taken during the checks

- **WHEN** the last slot is taken while `/ready`'s checks run
- **THEN** it returns status 503 with the capacity check `busy`

#### Scenario: Index a question can't use

- **WHEN** the index has its vectors but no record of obsolete RFCs
- **THEN** `/ready` returns status 503 with the index check `unavailable`, as a question fails with `INDEX_UNAVAILABLE`

#### Scenario: Prompt budget doesn't fit

- **WHEN** the query configuration doesn't fit its prompt budget with the index
- **THEN** `/ready` returns status 503 with the answer model check `invalid_config`, as a question fails with `CONFIG_INVALID`

### Requirement: Run one readiness check at a time

At most one set of readiness checks SHALL run at a time. A `/ready` request that arrives while one
runs SHALL wait for that set, within its own deadline, rather than start another, so that probes
during a hang can't take the worker threads that questions need.

#### Scenario: Probes while a check hangs

- **WHEN** `/ready` is requested again and again while Ollama never replies
- **THEN** each request returns status 503 at the deadline, and only one set of checks runs until it ends

### Requirement: Log each API request as JSON lines

The server SHALL record each request to a route under `/api` as one log record whose message is one
line of JSON, giving the ID, method, path, status, outcome, error code and detailed message, whether
the answer was rejected, the question if questions are logged, its length, and every timing the
programmatic query measured.
A timed-out question SHALL get one more line, marked late, when its work finishes. Requests to
`/health` and `/ready` SHALL NOT be recorded, unless one meets a bug.

#### Scenario: Answered question

- **WHEN** a question is answered
- **THEN** the request log gains one line of JSON with the request's ID, status 200, outcome `answered`, a `null` question, its length in characters and the query's timings

#### Scenario: Failed question

- **WHEN** a question fails
- **THEN** the line has outcome `failed`, the error code's name and the programmatic query's detailed message

#### Scenario: Timed-out question

- **WHEN** a question times out and its work finishes later
- **THEN** the log gains a line with outcome `timed_out` at the deadline, and a second line with the same ID, marked late, giving the outcome and timings the programmatic query returned

#### Scenario: Busy question

- **WHEN** a question is turned away because every slot is taken
- **THEN** the log gains one line with outcome `busy` and status 503

#### Scenario: Probes not logged

- **WHEN** `/health` or `/ready` is requested and meets no bug
- **THEN** the request log gains no line

### Requirement: Keep the request log bounded and complete

A request log line SHALL hold a question's full length and, only when questions are logged, at most
its first 500 characters. A bug SHALL be logged with its exceptions' types and stack frames as the
detailed message, or its whole traceback when questions are logged, also when it ends a question's
work after the deadline.

#### Scenario: Long question cut

- **WHEN** questions are logged and a question of 800 characters is turned away
- **THEN** its line holds the question's first 500 characters and the length 800

#### Scenario: Bug after the deadline

- **WHEN** a question times out and its work later ends in a bug
- **THEN** the log gains a second line with the same ID, marked late, with outcome `failed`, code `INTERNAL_ERROR` and the exceptions' types and stack frames

### Requirement: Serve the API with a command

`rfc-serve` SHALL serve the API on the address given by `--host`, default `127.0.0.1`, and the port
given by `--port`, default `8000`. It SHALL resolve the configuration and data directories once at
startup and use them for every question. It SHALL start when the index doesn't exist yet.

#### Scenario: Default address

- **WHEN** `rfc-serve` is run with no flags
- **THEN** it listens on `127.0.0.1` port 8000 only

#### Scenario: Started before the index exists

- **WHEN** `rfc-serve` starts with a data directory that holds no index
- **THEN** it keeps running, `/health` returns 200, `/ready` returns 503, and a question fails with `INDEX_UNAVAILABLE`

#### Scenario: Deadline and cap set by flags

- **WHEN** `rfc-serve` is run with `--timeout 10 --max-in-flight 2`
- **THEN** questions time out after 10 seconds, and a third question in flight gets `BUSY`

#### Scenario: Cap above the limit

- **WHEN** `rfc-serve` is run with `--max-in-flight 33`
- **THEN** it prints the parser's usage message and exits with status 2

#### Scenario: Configuration edited while running

- **WHEN** the query configuration is edited while the server runs
- **THEN** the next question uses the edited configuration without a restart

### Requirement: Report its failures like a question's

A failed answer without the RFCs SHALL get the status, code and fixed message that the same failure
gives a question, in an error body with the request's own ID, and SHALL keep the detail only in the
request log.

#### Scenario: Model unavailable

- **WHEN** the call fails because the model can't be reached
- **THEN** the response has status 503, code `MODEL_UNAVAILABLE` and that code's fixed message, and only the log holds the provider's message

#### Scenario: Key missing

- **WHEN** the configured provider's key isn't set
- **THEN** the response has status 500 and code `CONFIG_INVALID`, names no variable, and nothing is sent

#### Scenario: Bug

- **WHEN** the call raises an exception that isn't an expected failure
- **THEN** the response has status 500 and code `INTERNAL_ERROR`, and the log holds the exception's type and stack frames

### Requirement: Log each request for an answer without the RFCs

Each request for an answer without the RFCs SHALL get a request log line with the usual fields and
the remembered question's length, and the question itself only when questions are logged, with
`null` otherwise and when there is none. Its outcome SHALL be `answered` for the call
it started, `saved` for another call's answer, `limited` when the limit is used up, and otherwise
`failed`, `timed_out` or `busy`. Only a timed-out request that started a call SHALL get a late line.

#### Scenario: Call made

- **WHEN** a request starts a call that succeeds
- **THEN** its line has the request's own ID, the path naming the earlier ID, outcome `answered`, the question's length and the call's timings and tokens

#### Scenario: No call made

- **WHEN** a request returns a saved answer or waited for another request's call
- **THEN** its line has outcome `saved` and `null` timings and tokens, so that adding up the log counts each paid call once

#### Scenario: Refused

- **WHEN** one request has an unknown ID and another meets the limit
- **THEN** the first line has outcome `failed`, code `ANSWER_NOT_AVAILABLE` and a `null` question, and the second has outcome `limited` and code `MEMORY_LIMIT_REACHED`

#### Scenario: Late result

- **WHEN** the request that started a call times out and the call ends later
- **THEN** a second line with the same ID, marked late, gives the call's outcome and timings

### Requirement: Serve a built page from a directory

When started with `--web-dir DIR`, `rfc-serve` SHALL serve `DIR/index.html` at `/` and each other
file in `DIR` at its relative path, on the same address as the API, except at a removed path that
the server keeps from the page. A path outside `/api` that names
no file SHALL keep the framework's 404. Without the flag, the server SHALL serve no page.

#### Scenario: Page served

- **WHEN** `rfc-serve --web-dir web/dist` runs and a browser requests `/` and then `/assets/index-abc123.js`
- **THEN** it gets `index.html` as `text/html` and the script as JavaScript, each with status 200

#### Scenario: Missing file

- **WHEN** a client requests `/assets/missing.js` from a server with a page directory
- **THEN** the response is the framework's own 404, with no request ID and no request log line

#### Scenario: No page directory

- **WHEN** `rfc-serve` runs without `--web-dir` and a client requests `/`
- **THEN** the response is the framework's own 404, as before this change

### Requirement: Keep the API's routes ahead of the page

A file in the page directory SHALL NOT replace a route the server already has: every path under
`/api`, `/health`, `/ready`, `/openapi.json`, and `/docs` and `/redoc` while they are on, SHALL answer
as it does without a page directory.

#### Scenario: Page directory holds a file named like a route

- **WHEN** the page directory holds a file `health` and a directory `api` with a file `query`
- **THEN** `GET /health` returns `{"status": "ok"}`, and `GET /api/query` returns 405 with code `METHOD_NOT_ALLOWED`
