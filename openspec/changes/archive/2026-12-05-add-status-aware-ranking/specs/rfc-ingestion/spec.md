## ADDED Requirements

### Requirement: Record which RFCs are obsolete

Ingestion SHALL read the `Obsoletes:` header of each RFC in the corpus, including the lines it
continues on, and SHALL record in the index each corpus RFC that another corpus RFC obsoletes,
together with the RFCs that obsolete it. An RFC named only in an `Updates:` header SHALL NOT be
recorded as obsolete. An RFC obsoleted only by RFCs outside the corpus SHALL NOT be recorded.

#### Scenario: Obsoleted by a corpus RFC

- **WHEN** RFC 9113's header reads `Obsoletes: 7540, 8740`, and the corpus holds RFC 7540 but not RFC 8740
- **THEN** the index records RFC 7540 as obsoleted by RFC 9113, and records nothing for RFC 8740

#### Scenario: Header continued on the next line

- **WHEN** an RFC's `Obsoletes:` list ends one line with a comma and continues on the next, indented line
- **THEN** the numbers on both lines are read

#### Scenario: Obsoleted by several RFCs

- **WHEN** RFC 8446 and RFC 9846 both list RFC 5246 in their `Obsoletes:` headers
- **THEN** the index records RFC 5246 as obsoleted by both

#### Scenario: Updated, not obsoleted

- **WHEN** RFC 9293's header lists RFC 5961 under `Updates:` only
- **THEN** RFC 5961 is not recorded as obsolete

#### Scenario: Current RFC

- **WHEN** no corpus RFC lists RFC 9110 in its `Obsoletes:` header
- **THEN** RFC 9110 is not recorded as obsolete
