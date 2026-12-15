# memory-answers Specification

## Purpose

Gives the configured model's answer to a question from its memory alone, without the RFCs, so that a
reader can see, for information, what the same model says without the system.

## Requirements

### Requirement: Answer a question from the model's memory

The library SHALL offer an answer without the RFCs, separate from the query: the configured model is
sent the question exactly as given, as the only message, with no system prompt, no passages and no
answer schema. The result SHALL be the model's text, with no citations and no found or not-found
judgment.

#### Scenario: Only the question is sent

- **WHEN** an answer without the RFCs is requested for "What does a 404 status code mean?"
- **THEN** the model receives one user message holding exactly that text, and no system prompt, passage or answer schema

#### Scenario: Question sent as given

- **WHEN** the question has leading spaces, line breaks and non-ASCII characters
- **THEN** the message holds the same characters, unchanged

#### Scenario: Text returned as the model wrote it

- **WHEN** the model replies with text that isn't JSON, such as a Markdown list
- **THEN** the result succeeds with that text as the answer, less surrounding whitespace, and has no citations and no `found`

#### Scenario: Model says it doesn't know

- **WHEN** the model replies that it doesn't know the answer
- **THEN** the result succeeds with that reply as the answer, and isn't turned into the not-found message

### Requirement: Use the configured model and settings

An answer without the RFCs SHALL use the query configuration's provider, model, timeout and answer
length limit, read at each call. For Anthropic it SHALL keep thinking off, the configured effort, no
temperature and the query's retries. For Ollama it SHALL keep temperature 0 and the configured
context window.

#### Scenario: Anthropic

- **WHEN** the provider is `anthropic` with the packaged configuration
- **THEN** the request names `claude-haiku-5-5` with thinking off, effort `low`, an output limit of 512 and no temperature

#### Scenario: Ollama

- **WHEN** the provider is `ollama`
- **THEN** the configured Ollama model is asked with temperature 0, the configured context window and answer limit, and no format, and Anthropic's API isn't called

#### Scenario: Busy provider

- **WHEN** Anthropic's API replies once that it is overloaded, then answers
- **THEN** the result succeeds with that answer

#### Scenario: Configuration edited between calls

- **WHEN** the configuration's answer limit is edited between two calls
- **THEN** the second call uses the edited limit

### Requirement: Need neither the index nor retrieval

An answer without the RFCs SHALL NOT read the index, embed the question or check the query's prompt
budget.

#### Scenario: No index

- **WHEN** the index doesn't exist and an answer without the RFCs is requested
- **THEN** the model is called and the result succeeds

#### Scenario: Embedding service down

- **WHEN** the provider is `anthropic` and Ollama can't be reached
- **THEN** the result succeeds, and no request was sent to Ollama

### Requirement: Return a cut-off answer and mark it

When the provider stops an answer without the RFCs at the answer length limit, the result SHALL
succeed with the text so far and be marked as cut off. An answer the model ended itself SHALL NOT be
marked.

#### Scenario: Cut off at Anthropic

- **WHEN** Anthropic's API stops the text with stop reason `max_tokens`
- **THEN** the result succeeds with the text so far, marked as cut off

#### Scenario: Cut off at Ollama

- **WHEN** Ollama ends the text with done reason `length`
- **THEN** the result succeeds with the text so far, marked as cut off

#### Scenario: Complete answer

- **WHEN** the model ends its answer before the limit
- **THEN** the result succeeds and isn't marked as cut off

### Requirement: Report failures as the query does

An answer without the RFCs SHALL report expected failures in its result rather than raise, with the
query's error codes and no answer. A refusal, a blank text or a prompt that fills Ollama's context
window SHALL be an invalid model response. A question that isn't a string SHALL raise `TypeError`.

#### Scenario: Blank question

- **WHEN** the question is empty or only whitespace
- **THEN** the result is a failure with `INVALID_QUERY`, and the configuration isn't read

#### Scenario: Question that isn't a string

- **WHEN** the question is `None`
- **THEN** `TypeError` is raised

#### Scenario: Invalid configuration

- **WHEN** the query configuration is invalid
- **THEN** the result is a failure with `CONFIG_INVALID`, and no model is called

#### Scenario: Key not set

- **WHEN** the provider is `anthropic` and `ANTHROPIC_API_KEY` is unset or empty
- **THEN** the result is a failure with `CONFIG_INVALID`, naming the variable, and nothing is sent

#### Scenario: Model unreachable

- **WHEN** the model can't be reached after its tries
- **THEN** the result is a failure with `MODEL_UNAVAILABLE`

#### Scenario: Refusal

- **WHEN** Anthropic's API reports that the model declined to answer
- **THEN** the result is a failure with `MODEL_INVALID_RESPONSE`

#### Scenario: Blank text

- **WHEN** the model's reply holds no text, or only whitespace, whether or not it was cut off
- **THEN** the result is a failure with `MODEL_INVALID_RESPONSE`

#### Scenario: Question fills the context window

- **WHEN** Ollama reports a prompt size equal to or above the context window
- **THEN** the result is a failure with `MODEL_INVALID_RESPONSE`

#### Scenario: Key kept out of failures

- **WHEN** a provider's error message contains the key
- **THEN** the result's error message and the log show `***` in its place

### Requirement: Report the call's timings

An answer without the RFCs SHALL carry the total time and the model's time and token counts, with
the retrieval time `null`. A figure the model didn't report SHALL be `null`.

#### Scenario: Timings of an answer

- **WHEN** the model reports 18 prompt tokens and 240 answer tokens
- **THEN** the result's timings hold those counts, a total time and the model's time, and a `null` retrieval time

### Requirement: Accept a model the caller supplies

The library SHALL accept, from a program that calls it, a model to give the answer without the RFCs
in place of the configured one, which is then not called and needs no key. Supplying a model to the
query SHALL NOT require it to offer answers without the RFCs.

#### Scenario: Supplied model answers

- **WHEN** a program supplies a model for an answer without the RFCs and no Anthropic key is set
- **THEN** that model receives the question and the result holds its text

#### Scenario: A query's supplied model

- **WHEN** a program supplies to the query a model that can only answer with the prompt and schema
- **THEN** the query answers with it as before
