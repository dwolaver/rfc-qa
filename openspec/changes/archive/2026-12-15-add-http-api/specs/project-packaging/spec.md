# Spec Delta

## MODIFIED Requirements

### Requirement: Provide installed commands

Installing the project, in editable mode or as a regular install, SHALL provide four commands:
`rfc-ingest` builds the index, `rfc-query` answers a question, `rfc-search` searches the index
as a query retrieves, or by keyword, and `rfc-serve` serves the HTTP API. `rfc-serve` SHALL need the
`api` extra to serve; the other three SHALL NOT need it. Each of the first three commands SHALL accept
the same arguments, print the same output and exit with the same status as the command line it
replaces.

#### Scenario: Commands available after install

- **WHEN** the project is installed from the repository in editable mode, or installed from a built wheel
- **THEN** `rfc-ingest`, `rfc-query`, `rfc-search` and `rfc-serve` are available on the environment's path

#### Scenario: Behavior unchanged

- **WHEN** `rfc-query` is run with a question
- **THEN** it prints the answer, its sources and any cold-start note, and exits with the same status, as running the query module directly did before this change

#### Scenario: Install without the extra

- **WHEN** the project is installed without the `api` extra
- **THEN** no web framework is installed, and `rfc-ingest`, `rfc-query` and `rfc-search` work as before

#### Scenario: Install with the extra

- **WHEN** the project is installed as `rfc-qa[api]`
- **THEN** `rfc-serve` serves the HTTP API

### Requirement: Select the configuration directory

The configuration directory SHALL be chosen in this order: the `--config-dir` flag of `rfc-ingest`,
`rfc-query`, `rfc-search` or `rfc-serve`, then the `RFC_QA_CONFIG_DIR` environment variable, then the
default. A relative directory given by the flag or the variable SHALL resolve from the working
directory. An empty variable SHALL count as unset.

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

#### Scenario: Server with a configuration directory

- **WHEN** `rfc-serve` is run with `--config-dir staging`
- **THEN** every question it answers reads its query configuration from `staging/query.toml`

#### Scenario: Server with a missing configuration directory

- **WHEN** `rfc-serve` is run with `--config-dir` naming a directory that doesn't exist
- **THEN** it exits non-zero at startup with a message naming the directory and `--config-dir`, without serving

### Requirement: Select the data directory

The data directory SHALL be chosen in this order: the `--data-dir` flag of `rfc-ingest`, `rfc-query`,
`rfc-search` or `rfc-serve`, then the `RFC_QA_DATA_DIR` environment variable, then the default. A
relative directory given by the flag or the variable SHALL resolve from the working directory. An
empty variable SHALL count as unset.

#### Scenario: Environment variable

- **WHEN** `RFC_QA_DATA_DIR` names a directory and no flag is given
- **THEN** each command uses that directory for the RFCs and the index

#### Scenario: Flag over environment variable

- **WHEN** both `--data-dir` and `RFC_QA_DATA_DIR` are given, naming different directories
- **THEN** the command uses the directory the flag names

#### Scenario: Relative directory

- **WHEN** `--data-dir scratch` is given in a working directory that contains `scratch/`
- **THEN** the command uses that `scratch/` directory

#### Scenario: Empty variable

- **WHEN** `RFC_QA_DATA_DIR` is set to an empty string and no flag is given
- **THEN** the command uses the default data directory

#### Scenario: Programmatic query

- **WHEN** the programmatic query entry point is called with a data directory
- **THEN** it reads the index from that directory, ahead of `RFC_QA_DATA_DIR` and the default

#### Scenario: Server with a data directory

- **WHEN** `rfc-serve` is run with `--data-dir scratch`
- **THEN** every question it answers reads the index in `scratch/`
