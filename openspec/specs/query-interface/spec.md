# query-interface Specification

## Purpose

Provides the service's main entry point for submitting a natural-language query about RFCs
and receiving a structured response: a cited answer from the indexed RFCs, a result saying
they don't answer it, or a clear failure.

## Requirements

### Requirement: Accept a query through the programmatic API

The service SHALL expose a programmatic entry point that accepts a single user query and
returns a structured response object describing the outcome. The entry point SHALL return a
response rather than raising for expected failure conditions: an invalid query string, a
configuration error, an unavailable index and an unavailable or misbehaving model. It SHALL
raise only for caller bugs, such as a query that isn't a string.

#### Scenario: Query returns a structured response

- **WHEN** the entry point is called with a string
- **THEN** it returns a response object carrying a success flag and, depending on the outcome, an answer, whether an answer was found, whether the model's answer was rejected, citations, timings, an integer enumeration error code, and a human-readable error string

#### Scenario: Answered query

- **WHEN** a valid query is answered from the indexed RFCs
- **THEN** the response has `success` true, `found` true, the answer, and at least one citation

#### Scenario: Rejected answer in the response

- **WHEN** the model's answer to a valid query is rejected
- **THEN** the response has `success` true, `found` false, the standard not-found message, no citations, and `answer_rejected` true

#### Scenario: Rejected answer defaults to false

- **WHEN** a response is not a rejected answer, including a failure response
- **THEN** its `answer_rejected` is false

#### Scenario: Error codes unchanged

- **WHEN** a query fails because of the configuration, the index or the model
- **THEN** the response carries `CONFIG_INVALID`, `INDEX_UNAVAILABLE`, `MODEL_UNAVAILABLE` or `MODEL_INVALID_RESPONSE` respectively, with the error's message as its error string

### Requirement: Validate the query input

The service SHALL require the query to be a string containing at least one non-whitespace
token. A query that is not a string is a caller bug and SHALL raise `TypeError`. A string that is
empty or contains only whitespace SHALL be rejected as a failure identified by the `INVALID_QUERY`
error code. Neither SHALL attempt to answer the query.

#### Scenario: Non-string query

- **WHEN** the query is not a string (for example `None` or a number)
- **THEN** the entry point raises `TypeError` without reading the configuration or the index

#### Scenario: Empty or whitespace-only query

- **WHEN** the query is an empty string or contains only whitespace
- **THEN** the response has `success` false and the `INVALID_QUERY` error code

### Requirement: Provide a console entry point

The service SHALL provide a command-line wrapper that accepts a single query argument, invokes
the programmatic entry point, and reports the outcome to the console. On success it SHALL print
the answer to standard output, followed by its citations when there are any, and exit with a zero
status; on failure it SHALL print the error string once to standard error and exit with status 1.
With `-v` it SHALL also write the library's log records to standard error, never to standard output.

#### Scenario: Successful query from the console

- **WHEN** the console wrapper is run with a query that produces a successful response
- **THEN** it prints the answer to standard output and exits with status zero

#### Scenario: Citations printed

- **WHEN** a successful response has citations
- **THEN** each citation is printed after the answer with its RFC number, section number, section title and chunk ID, and its link alone on the indented line below

#### Scenario: Obsolete source marked

- **WHEN** a successful response cites an obsolete RFC and a current one
- **THEN** the obsolete citation's first line ends with ` [obsolete]`, and the current one's doesn't

#### Scenario: Cold start noted on the console

- **WHEN** the model had to be loaded for a successful query
- **THEN** a note giving the load time is printed after the answer, so that a slow answer is explained

#### Scenario: Not found from the console

- **WHEN** the console wrapper is run with a query the indexed RFCs don't answer
- **THEN** it prints the not-found message to standard output and exits with status zero

#### Scenario: Failed query from the console

- **WHEN** the console wrapper is run with a query that produces a failure response
- **THEN** it prints the error string once, as the only output on standard error when run without `-v`, and exits with status 1

#### Scenario: Verbose query

- **WHEN** the console wrapper is run with `-v` and the query succeeds
- **THEN** standard output is the same as without `-v`, and standard error holds the retrieval and answer progress records
