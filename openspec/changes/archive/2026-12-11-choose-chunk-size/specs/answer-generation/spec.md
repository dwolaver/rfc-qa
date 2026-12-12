# Spec Delta

## MODIFIED Requirements

### Requirement: Configure the model and retrieval

The service SHALL read the model name, Ollama address, context window size, request timeout, answer
length limit, the model's characters-per-token ratio and retrieval limit from a version-controlled
configuration. The index location SHALL come from the data directory, not from this configuration.
When the `OLLAMA_BASE_URL` environment variable is set and not empty, its value SHALL replace the
Ollama address from the configuration. It SHALL fail before calling the model when a value is
missing or invalid.

#### Scenario: Different model

- **WHEN** the configuration names another installed model
- **THEN** answers come from that model with no code change

#### Scenario: Invalid configuration

- **WHEN** a configuration value is missing, has the wrong type, or is not positive where it must be
- **THEN** the response is a failure with the configuration error code, naming the value

#### Scenario: No characters-per-token ratio

- **WHEN** the configuration has no `llm.chars_per_token`
- **THEN** the response is a failure with the configuration error code, naming `llm.chars_per_token`, and the model is not called

#### Scenario: Ollama address from the environment

- **WHEN** `OLLAMA_BASE_URL` is set to `http://ollama:11434`
- **THEN** requests go to `http://ollama:11434`, whatever the configuration's `llm.base_url` says

#### Scenario: Ollama address from the configuration

- **WHEN** `OLLAMA_BASE_URL` is unset or empty
- **THEN** requests go to the configuration's `llm.base_url`

### Requirement: Keep the prompt within the context window

The service SHALL check, before calling the model, that the retrieval limit times the tokens of the
longest passage, plus the prompt and answer allowances, fits the configured context window. The
longest passage SHALL be counted as the index's maximum chunk size in characters divided by the
model's characters-per-token ratio, rounded up. It SHALL treat a response whose reported prompt size
reaches the context window as cut short.

#### Scenario: Budget too large

- **WHEN** the retrieval limit and the longest passage can't fit in the context window
- **THEN** the response is a failure with the configuration error code, and the model is not called

#### Scenario: Passage counted with the answer model's ratio

- **WHEN** the index's maximum chunk size is 2,640 characters, the ratio is 1.9, the retrieval limit is 5, the answer limit is 512 and the context window is 8,192
- **THEN** each passage counts as 1,390 tokens, the budget is 7,974 tokens, and the model is called

#### Scenario: Index from before this change

- **WHEN** the index records a token target as well as its maximum chunk size
- **THEN** the budget is counted from the maximum chunk size and the ratio, and the token target is ignored

#### Scenario: Index without a maximum chunk size

- **WHEN** the index doesn't record a usable maximum chunk size
- **THEN** the response is a failure with the index unavailable error code, saying to rebuild the index with `rfc-ingest`, and the model is not called

#### Scenario: Prompt cut short

- **WHEN** the model reports a prompt size equal to or above the context window
- **THEN** the response is a failure with the invalid model response error code
