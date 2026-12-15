# Spec Delta

## MODIFIED Requirements

### Requirement: Retrieve passages for a question

For a query, the service SHALL retrieve passages for the question with passage retrieval and pass
the top results, up to the configured retrieval limit, to the model. When retrieval returns no
passages, the service SHALL report the question as not found without calling the model.

#### Scenario: Passages retrieved

- **WHEN** a question matches chunks in the index
- **THEN** up to the configured limit of the best-ranked chunks are sent to the model

#### Scenario: No passages retrieved

- **WHEN** a question matches nothing in the index
- **THEN** the response is not found, and the model is not called

### Requirement: Answer only from the retrieved passages

For a query, the service SHALL instruct the model to answer using only the retrieved passages, and
to report whether they answer any part of the question. When the passages answer only part of it,
the service SHALL instruct the model to answer that part and to say, in the answer, which part the
passages don't answer. The model's output SHALL be structured, giving whether an answer was found,
the answer text, and the passages used.

#### Scenario: Passages answer the question

- **WHEN** the retrieved passages answer the question
- **THEN** the response is found, with the model's answer

#### Scenario: Passages answer part of the question

- **WHEN** the model is asked a question
- **THEN** its instructions tell it to answer the part of the question the passages answer, and to
  say which part they don't answer, rather than report that no answer was found

#### Scenario: Model answers part of the question

- **WHEN** the model reports an answer, with valid citations, that says which part of the question
  the passages don't answer
- **THEN** the response is found, with the model's answer, including what it says the passages don't
  answer

#### Scenario: Model reports no answer

- **WHEN** the model reports that the passages don't answer the question
- **THEN** the response is not found

### Requirement: Answer with Claude through Anthropic's API

For a query, when the provider is `anthropic`, the service SHALL ask the configured model through
Anthropic's API with thinking off, the configured effort and no temperature. It SHALL send the
package's prompt, the answer schema as structured output, and the answer length limit as the output
limit. The packaged configuration SHALL name `claude-haiku-5-5` at effort `low`.

#### Scenario: Default answer

- **WHEN** a query is made with the packaged configuration and `ANTHROPIC_API_KEY` set
- **THEN** `claude-haiku-5-5` answers from the retrieved passages, and its citations are checked as for any model

#### Scenario: Ollama chosen

- **WHEN** `llm.provider` is `ollama`
- **THEN** the Ollama model answers, Anthropic's API is not called, and `ANTHROPIC_API_KEY` isn't needed
