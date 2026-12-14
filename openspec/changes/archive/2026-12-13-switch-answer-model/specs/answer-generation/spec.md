## MODIFIED Requirements

### Requirement: Configure the model and retrieval

The service SHALL read the retrieval limit, answer provider, answer length limit, each provider's
settings, and Ollama's address and timeout from a version-controlled configuration. The provider
SHALL be `anthropic` or `ollama`, and both providers' settings SHALL be checked whichever is in use.
The index location SHALL come from the data directory. `OLLAMA_BASE_URL`, when set and not empty,
SHALL replace the Ollama address. A missing or invalid value SHALL fail before the model is called.

#### Scenario: Different model

- **WHEN** the provider is `ollama` and the configuration names another installed Ollama model
- **THEN** answers come from that model with no code change

#### Scenario: Invalid configuration

- **WHEN** a configuration value is missing, has the wrong type, or is not positive where it must be
- **THEN** the response is a failure with the configuration error code, naming the value

#### Scenario: No characters-per-token ratio

- **WHEN** the configuration has no `llm.anthropic.chars_per_token`
- **THEN** the response is a failure with the configuration error code, naming `llm.anthropic.chars_per_token`, and the model is not called

#### Scenario: Ollama address from the environment

- **WHEN** `OLLAMA_BASE_URL` is set to `http://ollama:11434`
- **THEN** requests to Ollama go to `http://ollama:11434`, whatever the configuration's `ollama.base_url` says

#### Scenario: Ollama address from the configuration

- **WHEN** `OLLAMA_BASE_URL` is unset or empty
- **THEN** requests to Ollama go to the configuration's `ollama.base_url`

#### Scenario: Anthropic by default

- **WHEN** a query uses the packaged configuration
- **THEN** the provider is `anthropic`, and the question is still embedded through Ollama

#### Scenario: Unknown provider

- **WHEN** `llm.provider` is `openai`
- **THEN** the response is a failure with the configuration error code, naming `llm.provider` and the providers offered

#### Scenario: Unused provider's settings invalid

- **WHEN** the provider is `anthropic` and `llm.ollama.num_ctx` is 0
- **THEN** the response is a failure with the configuration error code, naming `llm.ollama.num_ctx`

### Requirement: Keep the prompt within the context window

The service SHALL check, before calling the model, that the retrieval limit times the tokens of the
longest passage, plus the prompt and answer allowances, fits the active provider's limit: Ollama's
context window, or Anthropic's prompt limit. The longest passage SHALL count as the index's maximum
chunk size in characters divided by the active provider's characters-per-token ratio, rounded up. An
Ollama response whose reported prompt size reaches the context window SHALL be treated as cut short.

#### Scenario: Budget too large

- **WHEN** the retrieval limit and the longest passage can't fit in the active provider's limit
- **THEN** the response is a failure with the configuration error code, and the model is not called

#### Scenario: Passage counted with the answer model's ratio

- **WHEN** the provider is `ollama`, the index's maximum chunk size is 2,640 characters, the ratio is 1.9, the retrieval limit is 5, the answer limit is 512 and the context window is 8,192
- **THEN** each passage counts as 1,390 tokens, the budget is 7,974 tokens, and the model is called

#### Scenario: Index from before this change

- **WHEN** the index records a token target as well as its maximum chunk size
- **THEN** the budget is counted from the maximum chunk size and the ratio, and the token target is ignored

#### Scenario: Index without a maximum chunk size

- **WHEN** the index doesn't record a usable maximum chunk size
- **THEN** the response is a failure with the index unavailable error code, saying to rebuild the index with `rfc-ingest`, and the model is not called

#### Scenario: Prompt cut short

- **WHEN** the provider is `ollama` and the model reports a prompt size equal to or above the context window
- **THEN** the response is a failure with the invalid model response error code

#### Scenario: Anthropic's prompt limit

- **WHEN** the provider is `anthropic`, the index's maximum chunk size is 1,760 characters, the ratio is 1.0, the retrieval limit is 5, the answer limit is 512 and the prompt limit is 100,000
- **THEN** each passage counts as 1,760 tokens, the budget is 9,824 tokens, and the model is called

### Requirement: Report model and index failures

The service SHALL return a failure response, rather than raising, when the index can't be read, the
model can't be reached, rejects the key, doesn't offer the model or returns an error, the request
times out, or the model's output isn't valid structured output.

#### Scenario: Index missing

- **WHEN** the configured index doesn't exist
- **THEN** the response is a failure with the index unavailable error code

#### Scenario: Ollama not running

- **WHEN** the model service can't be reached or the request times out
- **THEN** the response is a failure with the model unavailable error code, describing the problem and saying to start Ollama

#### Scenario: Model not installed

- **WHEN** the provider is `ollama` and the configured model isn't available in Ollama
- **THEN** the response is a failure with the model unavailable error code, naming the model and saying to run `ollama pull` for it

#### Scenario: No side effects on the model service

- **WHEN** the model isn't installed or Ollama isn't running
- **THEN** the service doesn't download the model or start Ollama

#### Scenario: Unreadable model output

- **WHEN** the model's output isn't valid JSON in the expected shape
- **THEN** the response is a failure with the invalid model response error code

#### Scenario: Anthropic rejects the key

- **WHEN** the provider is `anthropic` and Anthropic's API rejects the key
- **THEN** the response is a failure with the model unavailable error code, saying that Anthropic refused the key in `ANTHROPIC_API_KEY`

#### Scenario: Anthropic doesn't offer the model

- **WHEN** the provider is `anthropic` and Anthropic's API doesn't have the configured model
- **THEN** the response is a failure with the model unavailable error code, naming the model

### Requirement: Report timings and cold starts

Every response that reaches the retrieval stage SHALL report its total time and retrieval time in
milliseconds. When the model is called, it SHALL also report the generation time and the prompt and
answer token counts the model service gives, and Ollama's model load time. It SHALL mark a cold
start when the model load time is 500 milliseconds or more. An Anthropic answer SHALL report no load
time and no cold start.

#### Scenario: Warm model

- **WHEN** the model is already loaded and answers the question
- **THEN** the timings report a model load time below 500 milliseconds and no cold start

#### Scenario: Model loaded for this query

- **WHEN** the model service has to load the model before answering
- **THEN** the query still answers, and the timings report the load time and mark a cold start

#### Scenario: No model call

- **WHEN** nothing is retrieved, so the model isn't called
- **THEN** the timings report total and retrieval time, with no model load time, generation time or token counts, and no cold start

#### Scenario: Model failure

- **WHEN** the model call fails
- **THEN** the failure response still reports total and retrieval time

#### Scenario: Anthropic answer

- **WHEN** the provider is `anthropic` and Anthropic's API reports 2,551 input tokens and 180 output tokens
- **THEN** the timings report 2,551 prompt tokens, 180 answer tokens and the call's time as the generation time, with no model load time and no cold start

## ADDED Requirements

### Requirement: Answer with Claude through Anthropic's API

When the provider is `anthropic`, the service SHALL ask the configured model through Anthropic's API
with thinking off, the configured effort and no temperature. It SHALL send the package's prompt, the
answer schema as structured output, and the answer length limit as the output limit. The packaged
configuration SHALL name `claude-haiku-5-5` at effort `low`.

#### Scenario: Default answer

- **WHEN** a query is made with the packaged configuration and `ANTHROPIC_API_KEY` set
- **THEN** `claude-haiku-5-5` answers from the retrieved passages, and its citations are checked as for any model

#### Scenario: Ollama chosen

- **WHEN** `llm.provider` is `ollama`
- **THEN** the Ollama model answers, Anthropic's API is not called, and `ANTHROPIC_API_KEY` isn't needed

### Requirement: Read Anthropic's key from the environment only

The service SHALL read Anthropic's key only from `ANTHROPIC_API_KEY`, never from a configuration
file. When the provider is `anthropic` and the variable is unset or empty, the query SHALL fail with
the configuration error code before anything is sent. The key SHALL NOT appear in a response, an
error message, a log record or an object's printed form; a message that would contain it SHALL show
`***` in its place.

#### Scenario: Key not set

- **WHEN** the provider is `anthropic` and `ANTHROPIC_API_KEY` is unset
- **THEN** the response is a failure with the configuration error code, saying to set `ANTHROPIC_API_KEY`, and nothing is sent to Anthropic or retrieved

#### Scenario: Key kept out of the output

- **WHEN** `rfc-query -v` answers with Anthropic, or fails
- **THEN** nothing it prints or logs contains the key

#### Scenario: Error message repeats the key

- **WHEN** an error message from Anthropic's API contains the key
- **THEN** the failure response's message shows `***` in place of the key

### Requirement: Retry a busy Anthropic API

When Anthropic's API replies that it is rate-limited, overloaded or has a server error, or doesn't
reply within the configured timeout, or can't be reached, the service SHALL ask again up to two more
times, waiting longer each time, and waiting as long as the API asks where it says. When the tries
run out, the query SHALL fail with the model unavailable error code.

#### Scenario: Overloaded once

- **WHEN** Anthropic's API replies once that it is overloaded, then answers
- **THEN** the query succeeds with that answer

#### Scenario: Still failing after the retries

- **WHEN** Anthropic's API returns a server error on all three tries
- **THEN** the response is a failure with the model unavailable error code, describing the last problem

### Requirement: Report a cut-off or declined answer

When Anthropic's API stops an answer at the answer length limit, or the model declines to answer,
the query SHALL fail with the invalid model response error code. The message SHALL say which: that
the answer reached the limit, naming it, or that the model declined to answer. Neither SHALL be
reported as not found.

#### Scenario: Answer cut off

- **WHEN** Anthropic's API stops the answer because it reached the 512-token limit
- **THEN** the response is a failure with the invalid model response error code, saying the answer reached the 512-token limit

#### Scenario: Model declines

- **WHEN** Anthropic's API reports that the model declined to answer
- **THEN** the response is a failure with the invalid model response error code, saying the model declined to answer, and the response isn't marked not found
