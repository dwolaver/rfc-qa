# Spec Delta

## ADDED Requirements

### Requirement: Keep questions out of the commands' diagnostics

No log record of the library, apart from the request log when questions are logged, SHALL hold a
question's or a search's text. Unless questions are logged, `rfc-serve` SHALL also ignore
`ANTHROPIC_LOG`, so that the SDK's own log can't print a question.

#### Scenario: Verbose server

- **WHEN** `rfc-serve -vv` answers a question holding a marker
- **THEN** the marker is nowhere on standard output or standard error

#### Scenario: Verbose search

- **WHEN** `rfc-search -vv` searches by keyword
- **THEN** the search's `DEBUG` record gives the text's length and not the text

#### Scenario: SDK's log asked for

- **WHEN** `rfc-serve` runs with `ANTHROPIC_LOG=debug` and without `--log-questions`, and answers a question
- **THEN** the SDK writes no log and the question is nowhere on standard error

#### Scenario: SDK's log allowed

- **WHEN** `rfc-serve --log-questions` runs with `ANTHROPIC_LOG=debug`
- **THEN** the variable takes effect as the SDK defines it

## MODIFIED Requirements

### Requirement: Log through the standard logging module

Library code SHALL report what it is doing by emitting records through Python's `logging` module, on
loggers named after their modules under `rfc_qa`. Progress a user would want to follow SHALL be logged
at `INFO`. Detail useful for diagnosing a problem SHALL be logged at `DEBUG`. Log calls SHALL pass
their values as logging arguments rather than formatting the message first.

#### Scenario: Progress at INFO

- **WHEN** ingestion downloads an RFC, chunks the corpus or writes the index, or a query retrieves passages or receives the model's answer
- **THEN** an `INFO` record from an `rfc_qa` logger describes it, naming the RFC, path or count involved

#### Scenario: Detail at DEBUG

- **WHEN** a configuration or data directory is selected, a stored RFC is reused instead of downloaded, a search runs, or the model reports its token counts
- **THEN** a `DEBUG` record from an `rfc_qa` logger gives the value, for a directory where it was chosen, and for a search the length of its text in place of the text

#### Scenario: Records filtered by logger

- **WHEN** a program sets the level or handler of the `rfc_qa` logger or one of its children
- **THEN** that setting applies to the library's records and to no other library's
