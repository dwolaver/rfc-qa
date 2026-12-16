## ADDED Requirements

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

## MODIFIED Requirements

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

### Requirement: Publish the enabled route's schema

While answers without the RFCs are enabled, `/openapi.json` SHALL describe their route, its answer
body and its error body with their error codes, and no request body. The descriptions of
`POST /api/query` and its bodies SHALL be the same as while they are off.

#### Scenario: Schema while on

- **WHEN** `/openapi.json` is requested while they are enabled
- **THEN** it lists the route with no request body, `cut_off` as a required boolean and the two new codes, and describes `POST /api/query` and its answer body, `without_rfcs_url` included, as it does while they are off
