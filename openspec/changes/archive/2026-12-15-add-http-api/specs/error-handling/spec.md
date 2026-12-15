# Spec Delta

## MODIFIED Requirements

### Requirement: Report errors once from the commands

`rfc-ingest`, `rfc-search`, `rfc-query` and `rfc-serve` SHALL catch `RfcQaError`, print its message once
as one line to standard error, write nothing to standard output for that failure, and exit with status
1. A failure response from `query()` SHALL be reported the same way. When `-v` is given, the log
records written before the failure SHALL precede the message on standard error, and none of them SHALL
repeat it. The commands SHALL NOT catch other exceptions, so that a bug shows its traceback. Argument
errors from the command-line parser SHALL keep the parser's usage message and its exit status 2.

#### Scenario: Expected failure in a command

- **WHEN** a command run without `-v` fails with an `RfcQaError`, such as a missing index for `rfc-search`
- **THEN** standard error holds exactly one line, the error's message, and the exit status is 1

#### Scenario: Expected failure with -v

- **WHEN** a command run with `-v` fails with an `RfcQaError`
- **THEN** standard error ends with the error's message as its only unprefixed line, the message appears once, and the exit status is 1

#### Scenario: Missing index for a query

- **WHEN** `rfc-query` runs and the index doesn't exist
- **THEN** the message naming the index path and `rfc-ingest` is printed once, not twice

#### Scenario: Bug in a command

- **WHEN** an exception that isn't an `RfcQaError` escapes a command
- **THEN** the command doesn't catch it, so Python prints the traceback and exits non-zero

#### Scenario: Bad command-line arguments

- **WHEN** a command is run with an unknown option
- **THEN** it prints the parser's usage message and exits with status 2

#### Scenario: Server fails at startup

- **WHEN** `rfc-serve` can't start because its configuration directory doesn't exist
- **THEN** standard error holds exactly one line, the error's message, and the exit status is 1

#### Scenario: Server's question failures stay in the server

- **WHEN** `rfc-serve` is running and a question fails with an expected error
- **THEN** the server keeps running, the client gets the error response, and the failure is recorded in the request log rather than printed as a command error
