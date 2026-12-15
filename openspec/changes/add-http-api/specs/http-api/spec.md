# Spec Delta

## Purpose

Defines the HTTP interface to the query, so that a browser can ask a question and render the
answer, its citations and any failure without seeing the server's internal details.

## ADDED Requirements

### Requirement: Answer a question over HTTP

The server SHALL accept `POST /api/query` with a JSON body `{"question": <string>}` and answer it the
way the programmatic query does, with the same configuration and index. An answer SHALL return status
200 with a JSON body giving the request's ID, `found`, the answer text, the citations with the RFC
number and title, section number and title and chunk ID of each, and the answer's timings.

#### Scenario: Question the RFCs answer

- **WHEN** a client posts a question the indexed RFCs answer
- **THEN** the response has status 200, `found` is true, and the answer and citations are those the programmatic query gives for the same question, configuration and index

#### Scenario: Same answer as the query interface

- **WHEN** the same question is asked through the API and through the programmatic query, with the same answer model reply
- **THEN** the API's answer text, `found` and citations equal the programmatic query's

### Requirement: Return a declined question as an answer

When the indexed RFCs don't answer a question, including when the model's answer is rejected, the
server SHALL return status 200 with `found` false, the not-found answer and no citations. A declined
question SHALL NOT be reported as an error.

#### Scenario: Out-of-corpus question

- **WHEN** a client posts a question the indexed RFCs don't answer
- **THEN** the response has status 200, `found` is false, the answer is the not-found answer, and the citations are empty

#### Scenario: Rejected answer

- **WHEN** the model says it found an answer but cites no passage it was sent
- **THEN** the response is the same as for a declined question, with status 200

### Requirement: Answer each question independently

The server SHALL answer questions that arrive while others are in flight without waiting for them,
and each response, failure and log line SHALL belong only to its own request. One question's
answer, citations, ID, timings, failure or log line SHALL never appear in another's.

#### Scenario: Questions in flight at once

- **WHEN** two different questions are in flight at the same time
- **THEN** each response carries its own question's answer, citations, ID and timings, and each request log line carries its own request's ID, question and outcome

#### Scenario: A slow question doesn't hold up others

- **WHEN** one question is waiting on its answer model and a second question arrives
- **THEN** the second question is answered without waiting for the first, and `/healthz` responds meanwhile

#### Scenario: A failure stays with its question

- **WHEN** one question fails with a model error while another is in flight
- **THEN** only the failing question's response is an error, and the other is answered normally

### Requirement: Answer within a deadline

The server SHALL respond to every question within the deadline set by `rfc-serve`'s `--timeout`,
30 seconds by default. A question not answered by then SHALL get status 504 with code `TIMED_OUT`
and the message "The answer took too long. Try again later." The work behind it SHALL keep its slot
until it finishes.

#### Scenario: Model hangs

- **WHEN** the answer model doesn't reply and the deadline passes
- **THEN** the visitor gets status 504, code `TIMED_OUT` and the fixed message, at the deadline and not when the model's own timeout ends

#### Scenario: Answer just within the deadline

- **WHEN** the answer arrives before the deadline
- **THEN** the visitor gets the answer, with status 200

#### Scenario: Abandoned work keeps its slot

- **WHEN** a question has timed out but its work is still running
- **THEN** its slot stays taken until the work finishes, and is then freed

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

- **WHEN** a dependency hangs until every slot is taken, then recovers
- **THEN** within the bound the server states at startup, every slot is free again and questions are answered, without a restart

#### Scenario: Liveness while full

- **WHEN** every slot is taken
- **THEN** `/healthz` still returns 200 at once

### Requirement: State how long a question can hold its slot

At startup, `rfc-serve` SHALL write on standard error, as one line, the longest time a question can
hold its slot. This is the bound worked out from the configured timeouts and tries of the embedding
and answer models.

#### Scenario: Bound at startup

- **WHEN** `rfc-serve` starts with the packaged configuration
- **THEN** standard error holds one line giving the bound in seconds, at least the Ollama timeout plus the answer model's timeout times its tries

#### Scenario: Bound follows the configuration

- **WHEN** `rfc-serve` starts with a configuration whose answer model timeout is halved
- **THEN** the stated bound is smaller by that timeout's share

### Requirement: Identify every API request

The server SHALL give each request to a route under `/api` a random ID of 32 lowercase hexadecimal
characters. It SHALL return the ID in the response body, success or failure, and in the `X-Request-ID`
response header, and SHALL record it in the request log.

#### Scenario: ID in an answer

- **WHEN** a question is answered
- **THEN** the body's `id` and the `X-Request-ID` header hold the same 32-character hexadecimal ID, and the request log's line for that request holds it too

#### Scenario: ID in an error

- **WHEN** a request fails
- **THEN** the error body's `id` and the `X-Request-ID` header hold the request's ID

#### Scenario: IDs differ

- **WHEN** the same question is asked twice
- **THEN** the two responses carry different IDs

### Requirement: Report the answer's timings

An answer SHALL carry a `timings` object with exactly five fields: `total_ms`, `retrieval_ms`,
`generation_ms`, `prompt_tokens` and `answer_tokens`, with the values the programmatic query
measured. A value it didn't measure SHALL be `null`.

#### Scenario: Answer from the model

- **WHEN** a question is answered by the model
- **THEN** `timings` holds the five fields with the programmatic query's values, and no model-loading or cold-start field

#### Scenario: Declined before the model is called

- **WHEN** retrieval finds no passage, so the model isn't called
- **THEN** `generation_ms`, `prompt_tokens` and `answer_tokens` are `null`

### Requirement: Report failures with a status, a code and a fixed message

A failed request SHALL return the status mapped from its error code, with a JSON body giving the
request's ID and an `error` object holding the code's name and a fixed message for that code. The
mapping SHALL be: `INVALID_QUERY` 400, `INDEX_UNAVAILABLE` 503, `MODEL_UNAVAILABLE` 503,
`MODEL_INVALID_RESPONSE` 502 and `CONFIG_INVALID` 500, and for the server's own codes, `TIMED_OUT`
504 and `BUSY` 503.

#### Scenario: Index unavailable

- **WHEN** a question is asked and the index doesn't exist
- **THEN** the response has status 503, code `INDEX_UNAVAILABLE` and the message "The RFC index isn't available right now. Try again later."

#### Scenario: Model unavailable

- **WHEN** a question is asked and the embedding model or the answer model can't be reached
- **THEN** the response has status 503, code `MODEL_UNAVAILABLE` and the message "The answer model isn't available right now. Try again later."

#### Scenario: Answer model's key missing

- **WHEN** a question is asked, the configured answer model is hosted, and its key isn't set
- **THEN** the response has status 500, code `CONFIG_INVALID` and the message "The server isn't configured correctly.", and nothing is sent to the provider

#### Scenario: Unusable model reply

- **WHEN** the answer model's reply can't be used
- **THEN** the response has status 502, code `MODEL_INVALID_RESPONSE` and the message "The answer model gave a reply that couldn't be used. Try asking again."

#### Scenario: Invalid configuration

- **WHEN** a question is asked and the query configuration is invalid
- **THEN** the response has status 500, code `CONFIG_INVALID` and the message "The server isn't configured correctly."

### Requirement: Keep failure details out of responses

No response SHALL contain the detailed failure message of the programmatic query, a file path, a
configuration value, an environment variable's name or a provider's reply. The detailed message SHALL
be recorded in the request log under the request's ID.

#### Scenario: Missing index path hidden

- **WHEN** a question fails because the index doesn't exist
- **THEN** no part of the response names the index's path or `rfc-ingest`, and the request log's line for that request holds the detailed message

#### Scenario: Provider reply hidden

- **WHEN** the answer model's provider refuses the request with its own message
- **THEN** the response holds only the fixed message, and the request log holds the provider's message

### Requirement: Reject an invalid question before any model is called

The server SHALL reject a request with status 400 and code `INVALID_QUERY`, without embedding the
question or calling the answer model, when the body isn't a JSON object with a `question` string, when
the question is empty or only whitespace, or when it is longer than 500 characters. Each reason SHALL
have its own fixed message.

#### Scenario: Empty question

- **WHEN** a client posts a question that is empty or only whitespace
- **THEN** the response has status 400, code `INVALID_QUERY` and the message "The question is empty."

#### Scenario: Question too long

- **WHEN** a client posts a question of 501 characters
- **THEN** the response has status 400, code `INVALID_QUERY` and the message "The question is longer than 500 characters.", and no model is called

#### Scenario: Longest question accepted

- **WHEN** a client posts a question of exactly 500 characters
- **THEN** the server answers it

#### Scenario: Malformed body

- **WHEN** a client posts a body that isn't JSON, lacks `question`, or gives a `question` that isn't a string
- **THEN** the response has status 400, code `INVALID_QUERY` and the message "The request must be a JSON object with a question string.", in the same body shape as every other error

### Requirement: Report liveness

`GET /healthz` SHALL return status 200 while the server is running, without checking the index or any
model.

#### Scenario: Liveness without an index

- **WHEN** `/healthz` is requested and the index doesn't exist
- **THEN** the response has status 200

### Requirement: Report readiness without a paid call

`GET /readyz` SHALL check that the index is usable, that the embedding model is reachable and
installed, that the configured answer model can be built, and that a slot is free. It SHALL return
200 when all pass and 503 otherwise, naming each check with `ok` or a fixed word. It SHALL respond
within the question deadline, and SHALL NOT call a paid provider, take a slot, or return a check's
detailed message.

#### Scenario: Ready

- **WHEN** the index exists, Ollama has the embedding model, and the answer model's key is set
- **THEN** `/readyz` returns status 200 and each check is `ok`

#### Scenario: Embedding model unreachable

- **WHEN** Ollama doesn't answer
- **THEN** `/readyz` returns status 503, the embedding check isn't `ok`, and the body names no address or path

#### Scenario: Key missing

- **WHEN** the configured answer model is hosted and its key isn't set
- **THEN** `/readyz` returns status 503 with the answer model check not `ok`, and no request is sent to the provider

#### Scenario: No paid call

- **WHEN** `/readyz` is requested with every check passing
- **THEN** no request is sent to a hosted model provider

#### Scenario: A check hangs

- **WHEN** `/readyz` is requested and Ollama accepts the connection but never replies
- **THEN** `/readyz` returns status 503 at the deadline, with each unfinished check `timed_out` and the capacity check still reported

#### Scenario: Every slot taken

- **WHEN** `/readyz` is requested while every slot is taken
- **THEN** it returns status 503 with the capacity check `busy`, and the other checks still run

### Requirement: Log each API request as JSON lines

The server SHALL record each request to a route under `/api` as one log record whose message is one
line of JSON, giving the ID, method, path, status, outcome, error code and detailed message, whether
the answer was rejected, the question, its length, and every timing the programmatic query measured.
A timed-out question SHALL get one more line, marked late, when its work finishes. Requests to
`/healthz` and `/readyz` SHALL NOT be recorded.

#### Scenario: Answered question

- **WHEN** a question is answered
- **THEN** the request log gains one line of JSON with the request's ID, status 200, outcome `answered`, the question, its length in characters and the query's timings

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

- **WHEN** `/healthz` or `/readyz` is requested
- **THEN** the request log gains no line

### Requirement: Publish the API's schema

The server SHALL publish an OpenAPI schema of its routes at `/openapi.json`, describing the question
body, the answer body and the error body, so that a client's types can be generated from it.

#### Scenario: Schema describes the answer

- **WHEN** `/openapi.json` is requested
- **THEN** it describes `POST /api/query` with the question body, the answer body with its `timings` fields, and the error body

### Requirement: Serve the API with a command

`rfc-serve` SHALL serve the API on the address given by `--host`, default `127.0.0.1`, and the port
given by `--port`, default `8000`. It SHALL resolve the configuration and data directories once at
startup and use them for every question. It SHALL start when the index doesn't exist yet.

#### Scenario: Default address

- **WHEN** `rfc-serve` is run with no flags
- **THEN** it listens on `127.0.0.1` port 8000 only

#### Scenario: Started before the index exists

- **WHEN** `rfc-serve` starts with a data directory that holds no index
- **THEN** it keeps running, `/healthz` returns 200, `/readyz` returns 503, and a question fails with `INDEX_UNAVAILABLE`

#### Scenario: Deadline and cap set by flags

- **WHEN** `rfc-serve` is run with `--timeout 10 --max-in-flight 2`
- **THEN** questions time out after 10 seconds, and a third question in flight gets `BUSY`

#### Scenario: Cap above the limit

- **WHEN** `rfc-serve` is run with `--max-in-flight 33`
- **THEN** it prints the parser's usage message and exits with status 2

#### Scenario: Configuration edited while running

- **WHEN** the query configuration is edited while the server runs
- **THEN** the next question uses the edited configuration without a restart

### Requirement: Explain how to get the server when its extra is missing

When the project is installed without the `api` extra, `rfc-serve` SHALL exit with status 1 and one
line on standard error naming the extra to install, rather than a traceback. `rfc-serve --help`
SHALL work without the extra.

#### Scenario: Extra not installed

- **WHEN** `rfc-serve` is run in an environment where the project is installed without the `api` extra
- **THEN** it prints one line naming `rfc-qa[api]` to standard error and exits with status 1
