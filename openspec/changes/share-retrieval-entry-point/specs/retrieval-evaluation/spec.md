# Spec Delta

## MODIFIED Requirements

### Requirement: Score retrieval for each question

Retrieval scoring SHALL retrieve passages with passage retrieval, as a query does, for each question
that isn't `out-of-corpus`, take the first 20 results, and find the rank of the first result from an
expected section. A result SHALL match a section only when its RFC number and section number are
both the same. It SHALL name the retrieval method in the first line of its report, and SHALL report,
for each question, its ID, kind and rank, or that no expected section was found.

#### Scenario: Correct section ranked second

- **WHEN** the first result is from another section and the second is from an expected section
- **THEN** the question's rank is 2

#### Scenario: Subsection of an expected section

- **WHEN** the expected section is RFC 9110 section 15.5 and a result is from section 15.5.5
- **THEN** that result doesn't match the expected section

#### Scenario: Not found in the first 20

- **WHEN** no result among the first 20 is from an expected section
- **THEN** the question is reported as not found, with no rank

#### Scenario: Method named

- **WHEN** retrieval scoring runs while passage retrieval uses keyword search
- **THEN** the first line of its report names the method as `keyword`
