## ADDED Requirements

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
