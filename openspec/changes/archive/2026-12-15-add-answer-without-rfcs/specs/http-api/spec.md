# Spec Delta

## ADDED Requirements

### Requirement: Keep answers without the RFCs off unless enabled

Answers without the RFCs SHALL be off unless the server is started with a limit above 0. While they
are off, the server SHALL have no route for them, SHALL remember no question, and SHALL publish a
schema with none of their route, bodies or error codes.

#### Scenario: Off by default

- **WHEN** `rfc-serve` runs with no `--memory-answers` and a client posts to `/api/query/<id>/without-rfcs` with a found answer's ID
- **THEN** the response has status 404, code `NOT_FOUND` and the message "The API has no such route.", and no model is called

#### Scenario: Schema while off

- **WHEN** `/openapi.json` is requested while they are off
- **THEN** it equals the schema the API published before this capability existed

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
- **THEN** the response has status 500 and code `INTERNAL_ERROR`, and the log holds the traceback

### Requirement: Log each request for an answer without the RFCs

Each request for an answer without the RFCs SHALL get a request log line with the usual fields and
the remembered question, or `null` when there is none. Its outcome SHALL be `answered` for the call
it started, `saved` for another call's answer, `limited` when the limit is used up, and otherwise
`failed`, `timed_out` or `busy`. Only a timed-out request that started a call SHALL get a late line.

#### Scenario: Call made

- **WHEN** a request starts a call that succeeds
- **THEN** its line has the request's own ID, the path naming the earlier ID, outcome `answered`, the question and the call's timings and tokens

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
`POST /api/query` and its bodies SHALL stay as they are.

#### Scenario: Schema while on

- **WHEN** `/openapi.json` is requested while they are enabled
- **THEN** it lists the route with no request body, `cut_off` as a required boolean and the two new codes, and describes `POST /api/query` as it does while they are off

## MODIFIED Requirements

### Requirement: Answer each question independently

The server SHALL answer questions that arrive while others are in flight without waiting for them,
and each response, failure and log line SHALL belong only to its own request. One question's
answer, citations, ID, timings, failure or log line SHALL never appear in another's, except that a
request for an answer without the RFCs uses the question and ID of the answer it names, and requests
naming the same ID share that result.

#### Scenario: Questions in flight at once

- **WHEN** two different questions are in flight at the same time
- **THEN** each response carries its own question's answer, citations, ID and timings, and each request log line carries its own request's ID, question and outcome

#### Scenario: A slow question doesn't hold up others

- **WHEN** one question is waiting on its answer model and a second question arrives
- **THEN** the second question is answered without waiting for the first, and `/healthz` responds meanwhile

#### Scenario: A failure stays with its question

- **WHEN** one question fails with a model error while another is in flight
- **THEN** only the failing question's response is an error, and the other is answered normally

#### Scenario: Comparisons stay with their answers

- **WHEN** answers without the RFCs are requested for two different IDs at the same time
- **THEN** each response carries only its own question's answer from memory and its own `query_id`
