# Spec Delta

## MODIFIED Requirements

### Requirement: Show log records on request from the commands

`rfc-ingest`, `rfc-search`, `rfc-query` and `rfc-serve` SHALL accept `-v`/`--verbose`, which may be
repeated. Given once, the command SHALL write the library's `INFO` and higher records to standard
error. Given twice or more, it SHALL also write `DEBUG` records. Each record SHALL be one line giving
its level, its logger and its message. Without the flag, a command SHALL write no log records, except
`rfc-serve`'s request log, its startup line stating the bound on a question's slot, and the web
server's own startup, shutdown and error messages. Log records SHALL never be written to standard
output.

#### Scenario: Default output

- **WHEN** a command runs without `-v`
- **THEN** standard error is empty when it succeeds and holds only the error's message when it fails with an expected error

#### Scenario: Progress with -v

- **WHEN** `rfc-ingest -v` runs
- **THEN** standard error shows an `INFO` line for each RFC downloaded and for the index being written, and no `DEBUG` line, and standard output holds only the summary

#### Scenario: Detail with -vv

- **WHEN** `rfc-query -vv` runs
- **THEN** standard error also shows `DEBUG` lines, such as the selected directories, and standard output holds only the answer and its sources

#### Scenario: Other libraries' records

- **WHEN** a command runs with `-vv`
- **THEN** records from loggers outside `rfc_qa`, such as the HTTP client's, aren't shown

#### Scenario: Server without -v

- **WHEN** `rfc-serve` runs without `-v` and answers a question
- **THEN** standard error holds the startup line stating the bound, the request log's line for that question, and no other record from the library

#### Scenario: Server with -v

- **WHEN** `rfc-serve -v` runs and answers a question
- **THEN** standard error shows the request log's line and the library's `INFO` records for that question, such as the retrieval summary
