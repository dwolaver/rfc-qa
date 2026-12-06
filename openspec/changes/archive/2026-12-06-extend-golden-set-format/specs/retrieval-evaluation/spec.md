## ADDED Requirements

### Requirement: Label the gap of a partial question

A `partial` question SHALL name its gap: the part of the question that no RFC in the corpus answers,
as a short phrase. Its key facts and gap together SHALL be at most five. Questions of other kinds
SHALL NOT name a gap.

#### Scenario: Partial question with a gap

- **WHEN** a `partial` question has an expected section, two key facts and the gap "how QUIC resumes a session"
- **THEN** the golden set loads

#### Scenario: Partial question without a gap

- **WHEN** a `partial` question doesn't name a gap
- **THEN** the golden set is rejected with an error naming the question

#### Scenario: Gap on another kind

- **WHEN** a `direct` question names a gap
- **THEN** the golden set is rejected with an error naming the question

#### Scenario: Too many facts with the gap

- **WHEN** a `partial` question lists five key facts and a gap
- **THEN** the golden set is rejected with an error naming the question

### Requirement: Label and score the answered part of a partial question

A `partial` question SHALL have at least one expected section and one key fact, for the part of the
question that the corpus answers. It SHALL NOT list obsolete sections, and its expected sections
SHALL NOT name a replacing RFC. Retrieval scoring SHALL score a `partial` question like any other
answerable question, and SHALL NOT use its gap.

#### Scenario: Partial question scored

- **WHEN** retrieval scoring runs on a golden set with a `partial` question
- **THEN** it scores the question by its expected sections and reports it under the `partial` kind

#### Scenario: Partial question with an obsolete section

- **WHEN** a `partial` question lists an obsolete section
- **THEN** the golden set is rejected with an error naming the question

## MODIFIED Requirements

### Requirement: Keep a golden question set

The repository SHALL hold a golden question set in `eval/golden.toml`, as a TOML document with one
entry per question. Each entry SHALL have an ID that is unique in the set, a kind, the question text,
and its expected sections. The kind SHALL be one of `direct`, `multi-section`, `stale-trap`,
`version-specific`, `partial` or `out-of-corpus`. The set SHALL NOT be installed with the package.

#### Scenario: Entry fields

- **WHEN** the golden set is read
- **THEN** every entry has an ID, a kind, a question and its expected sections, and no two entries share an ID

#### Scenario: Not installed

- **WHEN** the project is built as a wheel
- **THEN** the wheel doesn't contain the golden set

#### Scenario: Partial kind

- **WHEN** an entry's kind is `partial`
- **THEN** the golden set loads, and the scoring reports give `partial` its own row among the kinds

### Requirement: Label the key facts of an answerable question

Each question that isn't `out-of-corpus` SHALL list one to five key facts: short statements that a
correct answer makes. Each key fact SHALL state one claim that a complete answer must contain, so
that a fact holding two claims is written as two facts. Each key fact SHALL name one of the
question's expected sections and carry a quote from that section that supports it. An
`out-of-corpus` question SHALL list none. Retrieval scoring SHALL NOT use key facts to score.

#### Scenario: Key fact on an answerable question

- **WHEN** a `direct` question lists a key fact with its statement, an expected section and a quote from it
- **THEN** the golden set loads, and retrieval scoring gives the same result as without the fact

#### Scenario: Key fact on an out-of-corpus question

- **WHEN** an `out-of-corpus` question lists a key fact
- **THEN** the golden set is rejected with an error naming the question

#### Scenario: Key fact outside the expected sections

- **WHEN** a key fact names a section that isn't one of its question's expected sections
- **THEN** the golden set is rejected with an error naming the question and the section

#### Scenario: Five key facts

- **WHEN** a `multi-section` question lists five key facts
- **THEN** the golden set loads

#### Scenario: Six key facts

- **WHEN** an answerable question lists six key facts
- **THEN** the golden set is rejected with an error naming the question

### Requirement: Check key facts in the automated checks

The test suite SHALL check, without the RFC text or a built index, that every answerable question in
the golden set lists one to five key facts, that each has a statement, a quote and a section from its
question's expected sections, and that each `partial` question names a gap and has at most five key
facts and gap together.

#### Scenario: Answerable question without key facts

- **WHEN** an answerable question in `eval/golden.toml` lists no key facts, or more than five
- **THEN** the automated checks fail and name the question

#### Scenario: Partial question in the golden set

- **WHEN** `eval/golden.toml` has a `partial` question with its gap, an expected section and a key fact
- **THEN** the automated checks pass

### Requirement: Check the golden set's structure in the automated checks

The test suite SHALL check the golden set's structure without the RFC text or a built index: unique
IDs, known kinds, the expected and obsolete sections each kind allows, the replacing RFC each kind
requires or forbids, the gap that `partial` requires and every other kind forbids, a quote on every
expected section, and RFC numbers that are all in the packaged corpus manifest.

#### Scenario: RFC outside the corpus

- **WHEN** a label names an RFC that isn't in the packaged corpus manifest
- **THEN** the structure check fails and names the question and the RFC

#### Scenario: Valid set

- **WHEN** the golden set has a valid structure
- **THEN** the structure check passes without network access, RFC text or an index
