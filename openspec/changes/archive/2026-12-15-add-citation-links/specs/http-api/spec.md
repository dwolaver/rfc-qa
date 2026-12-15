# Spec Delta

## MODIFIED Requirements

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
