# http-api Specification

## Purpose

Defines the HTTP interface to the query, so that a browser can ask a question and render the
answer, its citations and any failure without seeing the server's internal details.

## Requirements


### Requirement: Answer a question over HTTP

The server SHALL accept `POST /api/query` with a JSON body `{"question": <string>}` and answer it the
way the programmatic query does, with the same configuration and index. An answer SHALL return status
200 with a JSON body giving the request's ID, `found`, the answer text, the citations with the RFC
number and title, section number and title, chunk ID, `url` and `obsolete` of each, and the answer's
timings.

#### Scenario: Question the RFCs answer

- **WHEN** a client posts a question the indexed RFCs answer
- **THEN** the response has status 200, `found` is true, and the answer and citations are those the programmatic query gives for the same question, configuration and index

#### Scenario: Same answer as the query interface

- **WHEN** the same question is asked through the API and through the programmatic query, with the same answer model reply
- **THEN** the API's answer text, `found` and citations equal the programmatic query's

#### Scenario: Link and status in an answer

- **WHEN** a client posts a question whose answer cites an obsolete RFC and a current one
- **THEN** each citation has its link as a `url` string and an `obsolete` boolean, true only for the obsolete RFC

#### Scenario: Link and status in the schema

- **WHEN** `/openapi.json` is requested
- **THEN** the citation's schema requires `url` as a string and `obsolete` as a boolean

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

- **WHEN** a dependency hangs until every slot is taken, then recovers, with each call ending within its timeout and the configuration unchanged since startup
- **THEN** within the bound the server states at startup, every slot is free again and questions are answered, without a restart

#### Scenario: Liveness while full

- **WHEN** every slot is taken
- **THEN** `/health` still returns 200 at once

### Requirement: Refuse limits out of range when the application is built

The application factory SHALL refuse, with a `ValueError`, a deadline that isn't a positive finite
number of seconds or a cap that isn't a whole number from 1 to 32, as `rfc-serve`'s flags do.

#### Scenario: Factory given limits out of range

- **WHEN** the application is built in code with a cap of 0 or 33, or a deadline of 0, a negative number or infinity
- **THEN** building it raises `ValueError`

### Requirement: State how long a question can hold its slot

At startup, `rfc-serve` SHALL write on standard error, as one line, the longest time a question can
hold its slot. This is the bound worked out from the configured timeouts of the embedding model and
the answer model, and from Anthropic's deadline on the whole call when the provider is `anthropic`,
as read at startup. The line SHALL say so, that the bound holds if each Ollama call ends within its
timeout, and that a trickling reply from Ollama can take longer.

#### Scenario: Bound at startup

- **WHEN** `rfc-serve` starts with the packaged configuration
- **THEN** standard error holds one line giving the bound in seconds, 270: twice the Ollama timeout, plus Anthropic's deadline

#### Scenario: Bound follows the configuration

- **WHEN** `rfc-serve` starts with a configuration whose Anthropic deadline is halved
- **THEN** the stated bound is smaller by half the deadline

#### Scenario: Ollama answers

- **WHEN** `rfc-serve` starts with `llm.provider` set to `ollama`
- **THEN** the stated bound is twice the Ollama timeout plus the Ollama answer model's timeout

#### Scenario: Condition stated

- **WHEN** `rfc-serve` starts
- **THEN** the line says that the bound is from the configuration at startup, that it holds if each Ollama call ends within its timeout, and that a trickling reply from Ollama can take longer

#### Scenario: Trickling reply from Anthropic

- **WHEN** Anthropic's API sends a reply one byte every 20 seconds while every slot is taken
- **THEN** each question fails at Anthropic's deadline and its slot is free again within the stated bound

#### Scenario: Configuration edited after startup

- **WHEN** a timeout or the deadline is raised in the query configuration while the server runs
- **THEN** the next question uses it and can hold its slot longer than the stated bound, and a restarted server states the new bound

#### Scenario: Long retry wait asked

- **WHEN** Anthropic replies that it is rate-limited and asks for a wait of 120 seconds
- **THEN** the question fails with `MODEL_UNAVAILABLE` without waiting, and its slot is free at once

### Requirement: Identify every API request

The server SHALL give each request to a route under `/api` a random ID of 32 lowercase hexadecimal
characters, including a request for a route or method the API doesn't have and a request that meets a
bug. It SHALL return the ID in the response body, success or failure, and in the `X-Request-ID`
response header, and SHALL record it in the request log.

#### Scenario: ID in an answer

- **WHEN** a question is answered
- **THEN** the body's `id` and the `X-Request-ID` header hold the same 32-character hexadecimal ID, and the request log's line for that request holds it too

#### Scenario: ID in an error

- **WHEN** a request fails
- **THEN** the error body's `id` and the `X-Request-ID` header hold the request's ID

#### Scenario: ID for a method the route lacks

- **WHEN** a client sends `GET /api/query`
- **THEN** the response has an error body with an ID, the same ID in `X-Request-ID`, and the request log has a line with it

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

### Requirement: Answer routing errors and bugs under /api with the error body

A request under `/api` for a route the API doesn't have SHALL get status 404 with code `NOT_FOUND`;
one with a method its route doesn't accept, status 405 with code `METHOD_NOT_ALLOWED` and the
route's `Allow` header; and one that meets a bug, status 500 with code `INTERNAL_ERROR`. Each SHALL
use the error body with a fixed message. Routes outside `/api` SHALL keep the framework's responses.

#### Scenario: Unknown API route

- **WHEN** a client requests a path under `/api` that the API doesn't have
- **THEN** the response has status 404, code `NOT_FOUND` and the message "The API has no such route."

#### Scenario: Method not allowed

- **WHEN** a client sends `GET /api/query`
- **THEN** the response has status 405, code `METHOD_NOT_ALLOWED`, the message "This route doesn't accept that method." and the header `Allow: POST`

#### Scenario: Bug in the server

- **WHEN** answering a question raises an exception that the programmatic query doesn't report in its response
- **THEN** the response has status 500, code `INTERNAL_ERROR` and the message "Something went wrong on the server."

#### Scenario: Unknown route outside the API

- **WHEN** a client requests a path outside `/api` that the server doesn't have
- **THEN** the response is the framework's own 404, with no request ID and no request log line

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

### Requirement: Reject an invalid question before any model is called

The server SHALL reject a request with status 400 and code `INVALID_QUERY`, without embedding the
question or calling the answer model, when the body isn't a JSON object with a `question` string, when
the question is empty or only whitespace, or when it is longer than 500 characters. Each reason SHALL
have its own fixed message. A body larger than 16 KiB SHALL be rejected as too long without reading
more of it than that, whether or not it declares its length.

#### Scenario: Empty question

- **WHEN** a client posts a question that is empty or only whitespace
- **THEN** the response has status 400, code `INVALID_QUERY` and the message "The question is empty."

#### Scenario: Question too long

- **WHEN** a client posts a question of 501 characters
- **THEN** the response has status 400, code `INVALID_QUERY` and the message "The question is longer than 500 characters.", and no model is called

#### Scenario: Body over the cap

- **WHEN** a client posts a body larger than 16 KiB, with a `Content-Length` header or sent in chunks
- **THEN** the response has status 400, code `INVALID_QUERY` and the message "The question is longer than 500 characters.", the body is read no further than the chunk that passes 16 KiB, and it is never parsed

#### Scenario: Longest question accepted

- **WHEN** a client posts a question of exactly 500 characters
- **THEN** the server answers it

#### Scenario: Malformed body

- **WHEN** a client posts a body that isn't JSON, lacks `question`, or gives a `question` that isn't a string
- **THEN** the response has status 400, code `INVALID_QUERY` and the message "The request must be a JSON object with a question string.", in the same body shape as every other error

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

#### Scenario: Refused question

- **WHEN** a question is refused because its visitor isn't in a place the service serves
- **THEN** the log gains one line with outcome `refused`, status 403 and code `REGION_NOT_SERVED`, and no address or country

#### Scenario: Limited question

- **WHEN** a question is turned away by a visitor's limit
- **THEN** the log gains one line with outcome `limited`, status 429 and code `RATE_LIMITED`, and no address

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

### Requirement: Explain how to get the server when its extra is missing

When the project is installed without the `api` extra, `rfc-serve` SHALL exit with status 1 and one
line on standard error naming the extra to install, rather than a traceback. `rfc-serve --help`
SHALL work without the extra. Only a missing package of the extra SHALL be reported this way; any
other import failure SHALL be raised with its traceback.

#### Scenario: Extra not installed

- **WHEN** `rfc-serve` is run in an environment where the project is installed without the `api` extra
- **THEN** it prints one line naming `rfc-qa[api]` to standard error and exits with status 1

#### Scenario: A broken import isn't the missing extra

- **WHEN** the extra is installed but one of the package's own modules fails to import
- **THEN** `rfc-serve` raises that failure with its traceback, rather than naming the extra

### Requirement: Keep answers without the RFCs off unless enabled

Answers without the RFCs SHALL be off unless the server is started with a limit above 0. While they
are off, the server SHALL have no route for them and SHALL remember no question, every answer's
`without_rfcs_url` SHALL be `null`, and the published schema SHALL have none of their route, bodies
or error codes.

#### Scenario: Off by default

- **WHEN** `rfc-serve` runs with no `--memory-answers` and a client posts to `/api/query/<id>/without-rfcs` with a found answer's ID
- **THEN** the response has status 404, code `NOT_FOUND` and the message "The API has no such route.", and no model is called

#### Scenario: Schema while off

- **WHEN** `/openapi.json` is requested while they are off
- **THEN** it lists no route for them, no answer or error body of theirs and neither of their error codes, and the answer body is the only body that mentions them, through `without_rfcs_url`

#### Scenario: Nothing remembered while off

- **WHEN** questions are answered while they are off
- **THEN** the server keeps none of those questions or their IDs

### Requirement: Set the limit when the server starts

`rfc-serve --memory-answers N` and the application factory SHALL set the most answers without the
RFCs that one server run makes, 0 by default. Anything but a whole number of 0 or more SHALL be
refused: by the command with its usage message and status 2, and by the factory with a `ValueError`.
Editing the query configuration SHALL NOT change the limit.

#### Scenario: Turned on

- **WHEN** `rfc-serve` runs with `--memory-answers 25`
- **THEN** the route exists and the server makes at most 25 calls for answers without the RFCs

#### Scenario: Zero

- **WHEN** `rfc-serve` runs with `--memory-answers 0`
- **THEN** answers without the RFCs are off

#### Scenario: Invalid flag

- **WHEN** `rfc-serve` runs with `--memory-answers -1` or `--memory-answers many`
- **THEN** it prints the parser's usage message and exits with status 2

#### Scenario: Invalid factory argument

- **WHEN** the application is built in code with a limit of -1, 1.5, true or "25"
- **THEN** building it raises `ValueError`

### Requirement: Answer an earlier question without the RFCs

While enabled, `POST /api/query/{id}/without-rfcs` SHALL answer, without the RFCs, the question of
the found answer that the server returned with that ID. The question SHALL come only from what the
server remembered: the request's body, query string and headers SHALL NOT supply or change it.

#### Scenario: Found answer compared

- **WHEN** a client asks a question, gets `found` true with an ID, and posts to that ID's route
- **THEN** the response has status 200, and the model was sent that question alone

#### Scenario: Text in the request ignored

- **WHEN** the post carries a body or query string with another question
- **THEN** the model is sent the remembered question, and never the other text

#### Scenario: Wrong method

- **WHEN** a client sends `GET` to the route while it is enabled
- **THEN** the response has status 405, code `METHOD_NOT_ALLOWED` and `Allow: POST`

### Requirement: Return an answer without the RFCs in its own body

A successful answer without the RFCs SHALL have status 200 and a JSON body with exactly `id`, the
request's own ID; `query_id`, the earlier answer's; `answer`, the text; `cut_off`, a boolean; and
`timings`, the five timing fields of an answer.

#### Scenario: Body of an answer

- **WHEN** an answer without the RFCs is returned
- **THEN** the body has those five fields, `id` equals `X-Request-ID` and differs from `query_id`, `timings.retrieval_ms` is `null`, and there are no citations and no `found`

#### Scenario: Cut-off answer

- **WHEN** the model's text was cut off at the answer limit
- **THEN** the response has status 200, the text so far and `cut_off` true

### Requirement: Remember only found answers, for a limited time

While enabled, the server SHALL remember the ID and question of each found answer it returned, in
memory only, for 15 minutes from that answer and for at most the 1,000 newest. After either limit it
SHALL discard them and any saved answer without the RFCs. It SHALL remember no other question.

#### Scenario: Declined or rejected answer

- **WHEN** a question gets `found` false, because it was declined or rejected
- **THEN** its ID can't be used for an answer without the RFCs

#### Scenario: Failed or timed-out question

- **WHEN** a question fails, or times out and is later answered by its abandoned work
- **THEN** its ID can't be used for an answer without the RFCs

#### Scenario: After 15 minutes

- **WHEN** 15 minutes have passed since a found answer, whether or not its ID was used meanwhile
- **THEN** the server no longer holds its question or saved answer, even if no request has arrived since

#### Scenario: More than 1,000

- **WHEN** a 1,001st found answer is remembered within 15 minutes
- **THEN** the oldest is discarded and the other 1,000 can be used

#### Scenario: Restart

- **WHEN** the server restarts
- **THEN** no earlier ID can be used

### Requirement: Refuse an ID it doesn't remember

A request naming an ID the server doesn't remember SHALL get status 404, code `ANSWER_NOT_AVAILABLE`
and the message "There's no recent answer with that ID to compare." The response SHALL be the same
whatever the reason, and no model SHALL be called.

#### Scenario: Unknown, expired or declined

- **WHEN** a request names an ID that was never issued, has expired, or belongs to a declined question
- **THEN** each gets that same status, code and message, and nothing counts toward the limit

### Requirement: Make one saved answer for each ID

The server SHALL save a successful answer without the RFCs with its ID and return it to later
requests for that ID. A request that arrives while that ID's call is running SHALL wait for that
call, within its own deadline, without taking a slot. A failed call SHALL NOT be saved.

#### Scenario: Second click

- **WHEN** an ID's answer without the RFCs is requested again after it succeeded
- **THEN** the same text, mark and timings return with the new request's own ID, and no model is called

#### Scenario: Two clicks at once

- **WHEN** two requests for one ID are in flight together
- **THEN** one model call is made, one slot is taken and both get its result

#### Scenario: Retry after a failure

- **WHEN** an ID's call failed and the ID is requested again
- **THEN** a new call is made

#### Scenario: Finished after the deadline

- **WHEN** a call times out, later succeeds, and its ID is requested again before it expires
- **THEN** the saved answer returns, and no second call is made

### Requirement: Limit answers without the RFCs per server run

The server SHALL count each call it starts for an answer without the RFCs, whether it succeeds,
fails or times out, and SHALL start none past the limit until it restarts. A request needing a call
after that SHALL get status 503 at once, code `MEMORY_LIMIT_REACHED` and the message "The server has
used up its answers without the RFCs.", with no `Retry-After`.

#### Scenario: Limit used up

- **WHEN** the limit is 2, two calls have started and a third ID is requested
- **THEN** the third gets that status, code and message, and no model is called

#### Scenario: Failures count

- **WHEN** the limit is 1, its one call fails or times out, and another ID is requested
- **THEN** the other request gets `MEMORY_LIMIT_REACHED`

#### Scenario: Calls started together

- **WHEN** the limit is 1 and two IDs are requested at once
- **THEN** exactly one call is made

#### Scenario: What doesn't count

- **WHEN** a request is refused for its ID or as busy, returns a saved answer, or waits for another's call
- **THEN** the count doesn't change

#### Scenario: Saved answers after the limit

- **WHEN** the limit is used up and an ID with a saved or running answer is requested
- **THEN** it gets that answer

#### Scenario: Questions after the limit

- **WHEN** the limit is used up and a question is posted to `/api/query`
- **THEN** it is answered as usual

#### Scenario: Restart resets the count

- **WHEN** the limit is used up and the server restarts with the same flag
- **THEN** it can again make that many calls

### Requirement: Share the deadline and the slots with questions

A call for an answer without the RFCs SHALL take one of the question slots and hold it until its
work ends. When every slot is taken, and the limit isn't used up, the request SHALL get `BUSY` as a
question does. Every such request SHALL respond within the question deadline, with `TIMED_OUT` when
it passes.

#### Scenario: Every slot taken

- **WHEN** every slot is taken and a request needs a new call
- **THEN** it gets status 503, code `BUSY` and `Retry-After: 5` at once, and no model is called

#### Scenario: Limit used up and busy

- **WHEN** the limit is used up and every slot is taken
- **THEN** a request needing a new call gets `MEMORY_LIMIT_REACHED`, which doesn't invite a retry

#### Scenario: Call hangs

- **WHEN** the model doesn't reply by the deadline
- **THEN** each waiting request gets status 504 and `TIMED_OUT` at its own deadline, and the slot stays taken until the work ends

#### Scenario: Question during a call

- **WHEN** an answer without the RFCs is in flight and a question arrives with a slot free
- **THEN** the question is answered without waiting for it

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

### Requirement: Publish the enabled route's schema

While answers without the RFCs are enabled, `/openapi.json` SHALL describe their route, its answer
body and its error body with their error codes, and no request body. The descriptions of
`POST /api/query` and its bodies SHALL be the same as while they are off.

#### Scenario: Schema while on

- **WHEN** `/openapi.json` is requested while they are enabled
- **THEN** it lists the route with no request body, `cut_off` as a required boolean and the two new codes, and describes `POST /api/query` and its answer body, `without_rfcs_url` included, as it does while they are off

### Requirement: Say in each answer whether it can be asked without the RFCs

Every answer to `POST /api/query` SHALL carry `without_rfcs_url`. It SHALL be the path
`/api/query/<id>/without-rfcs` for the answer's own ID when the server remembered that answer for an
answer without the RFCs, and `null` otherwise: while answers without the RFCs are off, and for an
answer with `found` false. It SHALL NOT depend on how much of the limit is left.

#### Scenario: Found answer while enabled

- **WHEN** `rfc-serve --memory-answers 5` runs and a client posts a question the indexed RFCs answer
- **THEN** the answer has `found` true and `without_rfcs_url` equal to `/api/query/<id>/without-rfcs`, where `<id>` is the answer's `id`

#### Scenario: Path leads to the answer without the RFCs

- **WHEN** a client posts to the `without_rfcs_url` of a found answer within 15 minutes
- **THEN** the response is that question's answer without the RFCs, with `query_id` equal to the found answer's `id`

#### Scenario: Declined answer while enabled

- **WHEN** answers without the RFCs are enabled and a question gets `found` false
- **THEN** the answer has `without_rfcs_url` `null`

#### Scenario: Off

- **WHEN** `rfc-serve` runs with no `--memory-answers` and a question gets `found` true
- **THEN** the answer has `without_rfcs_url` `null`

#### Scenario: Limit used up

- **WHEN** the limit is 1, its one call has started, and another question gets `found` true
- **THEN** that answer still has its `without_rfcs_url`, and posting to it gets `MEMORY_LIMIT_REACHED`

#### Scenario: Field in the schema

- **WHEN** `/openapi.json` is requested, with answers without the RFCs on or off
- **THEN** the answer body's schema requires `without_rfcs_url`, as a string or `null`

### Requirement: Serve a built page from a directory

When started with `--web-dir DIR`, `rfc-serve` SHALL serve `DIR/index.html` at `/` and each other
file in `DIR` at its relative path, on the same address as the API. A path outside `/api` that names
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

### Requirement: Refuse a page directory without a page

`rfc-serve` SHALL check `--web-dir` when it starts, and SHALL exit with status 2 and a usage message
naming the flag when the directory doesn't exist, holds no `index.html`, or holds an `index.html`
that doesn't resolve to a regular file inside it, which the server wouldn't serve.

#### Scenario: Page not built

- **WHEN** `rfc-serve --web-dir web/dist` runs before the page is built, so `web/dist` doesn't exist
- **THEN** it prints a usage message naming `--web-dir` and exits with status 2 without serving

#### Scenario: Directory without an index

- **WHEN** `--web-dir` names a directory that exists but holds no `index.html`
- **THEN** it prints a usage message naming `--web-dir` and exits with status 2 without serving

#### Scenario: Index linked outside the directory

- **WHEN** the directory's `index.html` is a symbolic link to a file outside the directory
- **THEN** it prints a usage message naming `--web-dir` and exits with status 2 without serving

#### Scenario: Index linked inside the directory

- **WHEN** the directory's `index.html` is a symbolic link to another file inside the directory
- **THEN** it starts, and `/` serves that file

### Requirement: Serve nothing outside the page directory

The server SHALL serve only regular files inside the page directory. A path that leaves it, by `..`,
an encoded separator or a symbolic link that points outside it, SHALL get the framework's 404.

#### Scenario: Path that climbs out

- **WHEN** a client requests `/..%2fpyproject.toml` or `/assets/../../pyproject.toml` from a server with a page directory
- **THEN** the response is a 404 and holds none of the file outside the directory

#### Scenario: Link that points outside

- **WHEN** the page directory holds a symbolic link to a file outside it
- **THEN** a request for the link's path gets a 404

### Requirement: Limit what the page can load and where it can be shown

Each response from the page directory SHALL carry a content security policy that allows scripts,
styles, connections and fonts only from the page's own origin, allows no plugins, and stops other
sites from framing the page. It SHALL also carry `X-Content-Type-Options: nosniff`.

#### Scenario: Index served

- **WHEN** a browser requests `/` from a server with a page directory
- **THEN** the response has a `Content-Security-Policy` header with `default-src 'self'`, `object-src 'none'` and `frame-ancestors 'none'`, and `X-Content-Type-Options: nosniff`

#### Scenario: API responses unchanged

- **WHEN** a client posts a question to `/api/query` on a server with a page directory
- **THEN** the response's headers are those it has without a page directory

### Requirement: Have browsers check the page's index before reusing it

The page's `index.html` SHALL be served with `Cache-Control: no-cache`, so that a browser asks the
server again before reusing it and picks up a new build.

#### Scenario: Index requested

- **WHEN** a browser requests `/` or `/index.html` from a server with a page directory
- **THEN** the response has `Cache-Control: no-cache`

### Requirement: List the RFCs in the index

The server SHALL answer `GET /api/corpus` with status 200 and a JSON body with exactly `id`, the
request's ID, and `rfcs`: one entry for each RFC with a chunk in the index the server uses, in
ascending order of number. Each entry SHALL have exactly `number`, `title`, `family`, `url`, the RFC's
page at the RFC Editor, and `obsoleted_by`, the numbers of the corpus RFCs that obsolete it in
ascending order, empty for a current RFC. The route SHALL take no body and SHALL call no model.

#### Scenario: Corpus listed

- **WHEN** a client requests `GET /api/corpus` and the index holds RFC 9110 and RFC 9293
- **THEN** the response has status 200, an `id` equal to `X-Request-ID`, and entries for 9110 and 9293 in that order, each with its title and family, and with `url` `https://www.rfc-editor.org/rfc/rfc9110.html` for RFC 9110

#### Scenario: Obsolete RFC

- **WHEN** the index records that RFC 7230 is obsoleted by RFC 9110 and RFC 9112
- **THEN** RFC 7230's entry has `obsoleted_by` `[9110, 9112]`, and RFC 9110's has `[]`

#### Scenario: Index rebuilt while running

- **WHEN** the index is rebuilt with another RFC while the server runs, and the corpus is requested again
- **THEN** the new list includes that RFC, without a restart

#### Scenario: Index unavailable

- **WHEN** the index is missing or can't be read
- **THEN** the response has status 503, code `INDEX_UNAVAILABLE` and its fixed message, and no detail of the failure

#### Scenario: Wrong method

- **WHEN** a client sends `POST /api/corpus`
- **THEN** the response has status 405, code `METHOD_NOT_ALLOWED` and `Allow: GET`

#### Scenario: Schema

- **WHEN** `/openapi.json` is requested, with answers without the RFCs on or off
- **THEN** it describes `GET /api/corpus` with no request body, its answer body with every field required, and the error body

### Requirement: Log each corpus request

The server SHALL write one request log line for each request to `GET /api/corpus`, with outcome
`listed` when the list is returned and `failed` otherwise, the error code and its detailed message,
and no question.

#### Scenario: Listed

- **WHEN** the corpus is returned
- **THEN** the request log gains one line with the request's ID, path `/api/corpus`, status 200, outcome `listed` and a null question

#### Scenario: Failed

- **WHEN** the index can't be read
- **THEN** the line has status 503, outcome `failed`, code `INDEX_UNAVAILABLE` and the detailed message of the failure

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
`/openapi.json` SHALL be served either way.

#### Scenario: Pages off

- **WHEN** `rfc-serve --no-docs` runs, with or without a built page's directory, and those three paths are requested
- **THEN** each returns 404, and `/openapi.json` returns the schema

#### Scenario: Pages on

- **WHEN** `rfc-serve` runs without the flag
- **THEN** `/docs` and `/redoc` return 200
