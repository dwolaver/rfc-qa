# Spec Delta

## ADDED Requirements

### Requirement: Label the key facts of an answerable question

Each question that isn't `out-of-corpus` SHALL list one to three key facts: short statements that a
correct answer makes. Each key fact SHALL name one of the question's expected sections and carry a
quote from that section that supports it. An `out-of-corpus` question SHALL list none. Retrieval
scoring SHALL NOT use key facts to score.

#### Scenario: Key fact on an answerable question

- **WHEN** a `direct` question lists a key fact with its statement, an expected section and a quote from it
- **THEN** the golden set loads, and retrieval scoring gives the same result as without the fact

#### Scenario: Key fact on an out-of-corpus question

- **WHEN** an `out-of-corpus` question lists a key fact
- **THEN** the golden set is rejected with an error naming the question

#### Scenario: Key fact outside the expected sections

- **WHEN** a key fact names a section that isn't one of its question's expected sections
- **THEN** the golden set is rejected with an error naming the question and the section

### Requirement: Check key facts in the automated checks

The test suite SHALL check, without the RFC text or a built index, that every answerable question in
the golden set lists one to three key facts, and that each has a statement, a quote and a section
from its question's expected sections.

#### Scenario: Answerable question without key facts

- **WHEN** an answerable question in `eval/golden.toml` lists no key facts, or more than three
- **THEN** the automated checks fail and name the question

### Requirement: Check key-fact quotes against the index

Before it scores, every script that checks labels against the index SHALL also check that each key
fact's quote appears in the text of its section's chunks, ignoring differences in whitespace. If any
doesn't, it SHALL score nothing, report each such fact with its question, and exit with status 1.

#### Scenario: Quote found across a line break

- **WHEN** a key fact's quote appears in its section's text with a line break where the quote has a space
- **THEN** the check passes for that fact

#### Scenario: Quote not in its section

- **WHEN** a key fact's quote doesn't appear in any chunk of its section
- **THEN** scoring reports the question and the fact, scores nothing, and exits with status 1
