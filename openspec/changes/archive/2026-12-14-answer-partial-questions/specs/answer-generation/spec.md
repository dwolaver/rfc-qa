# Spec Delta

## MODIFIED Requirements

### Requirement: Answer only from the retrieved passages

The service SHALL instruct the model to answer using only the retrieved passages, and to report
whether they answer any part of the question. When the passages answer only part of it, the service
SHALL instruct the model to answer that part and to say, in the answer, which part the passages
don't answer. The model's output SHALL be structured, giving whether an answer was found, the answer
text, and the passages used.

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
