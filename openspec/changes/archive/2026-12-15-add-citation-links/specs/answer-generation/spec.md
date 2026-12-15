# Spec Delta

## MODIFIED Requirements

### Requirement: Describe each citation

Each citation SHALL give its chunk ID, RFC number and title, section number and title, a link to the
cited text and whether its RFC is obsolete, so that a reader can find the cited text and tell when it
has been replaced.

#### Scenario: Citation fields

- **WHEN** an answer cites a chunk
- **THEN** the citation provides the chunk ID, RFC number, RFC title, section number and section title from the index, with a link and whether the RFC is obsolete

## ADDED Requirements

### Requirement: Link each citation to the RFC's text

A citation's link SHALL be `https://www.rfc-editor.org/rfc/rfc<number>.html`, followed by
`#section-<section>` when the section is dot-separated numbers, or `#appendix-<section>` when it is
one capital letter with optional dot-separated numbers. For any other section it SHALL have no
fragment. Making a link SHALL NOT use the network.

#### Scenario: Numbered section

- **WHEN** an answer cites RFC 9110 section 15.5.5
- **THEN** the citation's link is `https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5`

#### Scenario: Appendix

- **WHEN** an answer cites appendix B.2 of RFC 8446
- **THEN** the citation's link is `https://www.rfc-editor.org/rfc/rfc8446.html#appendix-B.2`

#### Scenario: Section without a number

- **WHEN** an answer cites RFC 2616's `abstract` or RFC 2818's `security` section
- **THEN** the citation's link is that RFC's page with no fragment

#### Scenario: Unexpected section value

- **WHEN** a cited section's number in the index holds a space, a quote, a `#`, a newline or a non-ASCII digit
- **THEN** the citation's link is the RFC's page with no fragment, and none of that value is in the link

#### Scenario: Several chunks of one section

- **WHEN** an answer cites two chunks of the same section
- **THEN** both citations have the same link

### Requirement: Mark citations of obsolete RFCs

A citation SHALL be marked obsolete exactly when the index records another corpus RFC that obsoletes
the cited RFC. The mark SHALL NOT depend on whether the question names that RFC. The status SHALL be
read before the answer model is called, so that an index without it fails before a paid call.

#### Scenario: Obsolete RFC cited

- **WHEN** the index records RFC 2616 as obsoleted and an answer cites it
- **THEN** that citation is marked obsolete

#### Scenario: Current RFC cited

- **WHEN** the index records nothing that obsoletes RFC 9110 and an answer cites it
- **THEN** that citation is not marked obsolete

#### Scenario: Obsolete and current cited together

- **WHEN** an answer cites RFC 2616 and RFC 9110
- **THEN** only the RFC 2616 citation is marked, and the citations keep the order first cited

#### Scenario: Named by the question

- **WHEN** the question names RFC 2616, so its passages aren't ranked down, and the answer cites it
- **THEN** that citation is still marked obsolete

#### Scenario: Status can't be read

- **WHEN** the index's record of obsolete RFCs can't be read when a question is answered
- **THEN** the response fails with `INDEX_UNAVAILABLE` and the answer model isn't called

#### Scenario: Same request to the model

- **WHEN** a question is answered
- **THEN** the messages and answer schema sent to the model hold no link and no obsolete mark
