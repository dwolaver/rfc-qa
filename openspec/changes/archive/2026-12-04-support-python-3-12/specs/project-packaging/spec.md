# Spec Delta

## ADDED Requirements

### Requirement: Support Python 3.12 and later

The project SHALL declare the Python versions it supports as 3.12 and later, and SHALL install and
run on each of them. An installer SHALL refuse to install the project on an older version, because
the project declares the versions it supports.

#### Scenario: Install on the oldest supported version

- **WHEN** the project is installed into a fresh environment on Python 3.12
- **THEN** the installation succeeds, and `rfc-ingest`, `rfc-search` and `rfc-query` run as they do on newer versions

#### Scenario: Install on an unsupported version

- **WHEN** the project is installed with pip into an environment on Python 3.11
- **THEN** pip refuses, reporting that the project requires Python 3.12 or later
