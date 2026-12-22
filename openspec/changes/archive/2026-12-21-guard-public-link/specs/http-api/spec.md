## MODIFIED Requirements

### Requirement: Report failures with a status, a code and a fixed message

A failed request SHALL return the status mapped from its error code, with a JSON body giving the
request's ID and an `error` object holding the code's name and a fixed message for that code. The
mapping SHALL be: `INVALID_QUERY` 400, `INDEX_UNAVAILABLE` 503, `MODEL_UNAVAILABLE` 503,
`MODEL_INVALID_RESPONSE` 502 and `CONFIG_INVALID` 500, and for the server's own codes, `TIMED_OUT`
504, `BUSY` 503, `REGION_NOT_SERVED` 403 and `RATE_LIMITED` 429. The published schema SHALL list every
code, whether or not the visitor guards are on.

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

#### Scenario: Codes in the schema with the guards off

- **WHEN** `/openapi.json` is requested from a server started with every visitor guard off
- **THEN** the error body's codes include `REGION_NOT_SERVED` and `RATE_LIMITED`

### Requirement: Report readiness without a paid call

`GET /ready` SHALL check that the index is usable as a question uses it, that the embedding model
is reachable and installed, that the configuration fits its prompt budget and the answer model can
be built, and, when it responds, that a slot is free. It SHALL return 200 when all pass and 503
otherwise, naming each check with `ok` or a fixed word, and SHALL say whether the visitor guards
are on, which doesn't change whether it's ready. It SHALL respond within the question deadline, and SHALL NOT call a paid provider, take a slot, or return a check's detailed message.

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

#### Scenario: Guards reported

- **WHEN** `/ready` is requested from a server started with all three visitor guards on, and every check passes
- **THEN** it returns status 200 and says the guards are on, and from a server started with them off it returns 200 and says they're off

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

#### Scenario: Refused question

- **WHEN** a question is refused because its visitor isn't in a place the service serves
- **THEN** the log gains one line with outcome `refused`, status 403 and code `REGION_NOT_SERVED`, and no address or country

#### Scenario: Limited question

- **WHEN** a question is turned away by a visitor's limit
- **THEN** the log gains one line with outcome `limited`, status 429 and code `RATE_LIMITED`, and no address

#### Scenario: Probes not logged

- **WHEN** `/health` or `/ready` is requested and meets no bug
- **THEN** the request log gains no line
