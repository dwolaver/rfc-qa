## ADDED Requirements

### Requirement: Turn on every visitor guard with one switch

When the container runs with `RFC_QA_PUBLIC=1`, it SHALL start the server taking visitors'
addresses from the proxy's entry, answering only visitors in the places served by the list the image holds,
and limiting each visitor. Unset, empty or `0`, it SHALL start the server with all three off. Any
other value SHALL make the container exit with a nonzero status and a message naming the variable,
before it starts Ollama.

#### Scenario: Switch on

- **WHEN** the container runs with `RFC_QA_PUBLIC=1` and is asked a question with `X-Forwarded-For` ending in an address its list holds
- **THEN** the question is answered, and `/ready` says the guards are on

#### Scenario: Forged entry with the switch on

- **WHEN** the container runs with `RFC_QA_PUBLIC=1` and is asked a question whose `X-Forwarded-For` begins with an address the list holds and ends with one it doesn't
- **THEN** the response has status 403 and code `REGION_NOT_SERVED`

#### Scenario: Limit with the switch on

- **WHEN** the container runs with `RFC_QA_PUBLIC=1` and one visitor asks a sixth question within a minute
- **THEN** the response has status 429 and code `RATE_LIMITED`

#### Scenario: Switch off

- **WHEN** the container runs without `RFC_QA_PUBLIC` and is asked a question with `X-Forwarded-For` ending in an address the list doesn't hold
- **THEN** the question is answered, and `/ready` says the guards are off

#### Scenario: Unknown value

- **WHEN** the container runs with `RFC_QA_PUBLIC=true`
- **THEN** it exits with a nonzero status and a message naming `RFC_QA_PUBLIC`, and serves nothing

### Requirement: Hold the list of the places served

The image SHALL hold, read-only, the list of the places served from the repository and its note crediting DB-IP, and
its licence files SHALL credit DB-IP and link the CC BY 4.0 licence the list is under.

#### Scenario: List in the image

- **WHEN** the image is built from the repository
- **THEN** it holds the repository's list unchanged, and the switch's guard uses it

#### Scenario: Credit in the image

- **WHEN** the image's licence files are read
- **THEN** they credit DB-IP and link CC BY 4.0
