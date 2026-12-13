# Spec Delta

## ADDED Requirements

### Requirement: Answer with a model the caller supplies

The query entry point SHALL accept, from a program that calls it, a model to answer with in place of
the configured one. Retrieval, the prompt, the answer schema, the citation check and the response
SHALL be the same as with the configured model. The configured model SHALL NOT be called. Without a
supplied model, queries SHALL behave exactly as before.

#### Scenario: Supplied model answers

- **WHEN** a program queries with a supplied model, and the question retrieves five passages
- **THEN** the supplied model receives the same messages and answer schema the configured model would, and its answer's citations are checked against those five passages

#### Scenario: Supplied model's answer rejected

- **WHEN** the supplied model reports an answer whose citations name no passage that was sent
- **THEN** the response is not found and marks the answer as rejected, as for the configured model

#### Scenario: No supplied model

- **WHEN** a query is made without a supplied model
- **THEN** the configured model answers, and the response is the same as before this change

### Requirement: Report a supplied model's failures as model failures

When a supplied model can't be reached or refuses the request, the query SHALL fail with the
model-unavailable error code. When its reply isn't a valid structured answer, the query SHALL fail
with the invalid-response error code, as for the configured model.

#### Scenario: Supplied model unreachable

- **WHEN** a supplied model's provider can't be reached
- **THEN** the response is a failure with `MODEL_UNAVAILABLE`

#### Scenario: Supplied model's reply isn't an answer

- **WHEN** a supplied model replies with text that isn't the structured answer
- **THEN** the response is a failure with `MODEL_INVALID_RESPONSE`
