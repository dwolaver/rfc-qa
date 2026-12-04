# Spec Delta

## MODIFIED Requirements

### Requirement: Retrieve passages for a question

The service SHALL retrieve passages for the question with passage retrieval and pass the top results,
up to the configured retrieval limit, to the model. When retrieval returns no passages, the service
SHALL report the question as not found without calling the model.

#### Scenario: Passages retrieved

- **WHEN** a question matches chunks in the index
- **THEN** up to the configured limit of the best-ranked chunks are sent to the model

#### Scenario: No passages retrieved

- **WHEN** a question matches nothing in the index
- **THEN** the response is not found, and the model is not called
