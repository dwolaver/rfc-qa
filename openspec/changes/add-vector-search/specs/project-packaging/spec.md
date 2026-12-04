# Spec Delta

## ADDED Requirements

### Requirement: Search as a query retrieves

`rfc-search` SHALL rank results with passage retrieval by default, so that it shows the passages a
query would retrieve. It SHALL take the Ollama address and timeout from the query configuration. A
`--method keyword` flag SHALL search by keyword instead, which needs no Ollama, and `--method vector`
SHALL select the default explicitly.

#### Scenario: Default search

- **WHEN** `rfc-search "three-way handshake" --limit 5` is run
- **THEN** it prints the same 5 chunks, in the same order, that a query for that text retrieves with a limit of 5

#### Scenario: Keyword search without Ollama

- **WHEN** `rfc-search "Content-Length" --method keyword` is run while Ollama isn't running
- **THEN** it prints the keyword search results and exits with status 0

#### Scenario: Vector search without Ollama

- **WHEN** `rfc-search "Content-Length"` is run while Ollama isn't running
- **THEN** it reports the address it tried and says to start Ollama, on one line on standard error, and exits with status 1

## MODIFIED Requirements

### Requirement: Provide installed commands

Installing the project, in editable mode or as a regular install, SHALL provide three commands:
`rfc-ingest` builds the index, `rfc-query` answers a question, and `rfc-search` searches the index
as a query retrieves, or by keyword. Each command SHALL accept the same arguments, print the same
output and exit with the same status as the command line it replaces.

#### Scenario: Commands available after install

- **WHEN** the project is installed from the repository in editable mode, or installed from a built wheel
- **THEN** `rfc-ingest`, `rfc-query` and `rfc-search` are available on the environment's path

#### Scenario: Behavior unchanged

- **WHEN** `rfc-query` is run with a question
- **THEN** it prints the answer, its sources and any cold-start note, and exits with the same status, as running the query module directly did before this change

### Requirement: Select the configuration directory

The configuration directory SHALL be chosen in this order: the `--config-dir` flag of `rfc-ingest`,
`rfc-query` or `rfc-search`, then the `RFC_QA_CONFIG_DIR` environment variable, then the default. A
relative directory given by the flag or the variable SHALL resolve from the working directory. An
empty variable SHALL count as unset.

#### Scenario: Environment variable

- **WHEN** `RFC_QA_CONFIG_DIR` names a directory and no flag is given
- **THEN** the command reads its configuration files from that directory

#### Scenario: Flag over environment variable

- **WHEN** both `--config-dir` and `RFC_QA_CONFIG_DIR` are given, naming different directories
- **THEN** the command reads its configuration files from the directory the flag names

#### Scenario: Relative directory

- **WHEN** `--config-dir staging` is given in a working directory that contains `staging/`
- **THEN** the command reads its configuration files from that `staging/` directory

#### Scenario: Empty variable

- **WHEN** `RFC_QA_CONFIG_DIR` is set to an empty string and no flag is given
- **THEN** the command reads its configuration files from the default directory

#### Scenario: Programmatic query

- **WHEN** the programmatic query entry point is called with a configuration directory
- **THEN** it reads the query configuration from that directory, ahead of `RFC_QA_CONFIG_DIR` and the default

#### Scenario: Search with a configuration directory

- **WHEN** `rfc-search` is run with `--config-dir staging`
- **THEN** it embeds the search text through the Ollama address in `staging/query.toml`
