## MODIFIED Requirements

### Requirement: State how long a question can hold its slot

At startup, `rfc-serve` SHALL write on standard error, as one line, the longest time a question can
hold its slot. This is the bound worked out from the configured timeouts of the embedding model and
the answer model, and from Anthropic's deadline on the whole call when the provider is `anthropic`,
as read at startup. The line SHALL say so, that the bound holds if each Ollama call ends within its
timeout, and that a trickling reply from Ollama can take longer.

#### Scenario: Bound at startup

- **WHEN** `rfc-serve` starts with the packaged configuration
- **THEN** standard error holds one line giving the bound in seconds, 270: twice the Ollama timeout, plus Anthropic's deadline

#### Scenario: Bound follows the configuration

- **WHEN** `rfc-serve` starts with a configuration whose Anthropic deadline is halved
- **THEN** the stated bound is smaller by half the deadline

#### Scenario: Ollama answers

- **WHEN** `rfc-serve` starts with `llm.provider` set to `ollama`
- **THEN** the stated bound is twice the Ollama timeout plus the Ollama answer model's timeout

#### Scenario: Condition stated

- **WHEN** `rfc-serve` starts
- **THEN** the line says that the bound is from the configuration at startup, that it holds if each Ollama call ends within its timeout, and that a trickling reply from Ollama can take longer

#### Scenario: Trickling reply from Anthropic

- **WHEN** Anthropic's API sends a reply one byte every 20 seconds while every slot is taken
- **THEN** each question fails at Anthropic's deadline and its slot is free again within the stated bound

#### Scenario: Configuration edited after startup

- **WHEN** a timeout or the deadline is raised in the query configuration while the server runs
- **THEN** the next question uses it and can hold its slot longer than the stated bound, and a restarted server states the new bound

#### Scenario: Long retry wait asked

- **WHEN** Anthropic replies that it is rate-limited and asks for a wait of 120 seconds
- **THEN** the question fails with `MODEL_UNAVAILABLE` without waiting, and its slot is free at once
