## ADDED Requirements

### Requirement: Name the page

The page SHALL be titled "RFC Answer Service", in its main heading and in its document title, and
its introduction SHALL say that it answers questions from RFCs, with the sections the answer comes
from.

#### Scenario: Page opened

- **WHEN** a visitor opens the page
- **THEN** the main heading and the browser tab read "RFC Answer Service"

### Requirement: Say what the corpus covers

When the page opens, it SHALL request `GET /api/corpus` on its own origin once. When the list
arrives, the page SHALL show, before the question box, a summary naming how many RFCs there are and
their families, and a control, collapsed at first, that shows the RFCs grouped by family. Families
SHALL appear in alphabetical order, named in capital letters, and RFCs in ascending order of number
within each.

#### Scenario: Summary

- **WHEN** the corpus has 59 RFCs in the families `http`, `tcp` and `tls`
- **THEN** the page shows "Answers come from 59 RFCs on HTTP, TCP and TLS." before the question box

#### Scenario: One family

- **WHEN** the corpus has 3 RFCs, all in the family `http`
- **THEN** the summary reads "Answers come from 3 RFCs on HTTP."

#### Scenario: List collapsed at first

- **WHEN** the corpus arrives
- **THEN** a control labelled "Which RFCs?" is shown collapsed, and expanding it shows a heading for each family with that family's RFCs under it

### Requirement: Link each RFC in the corpus

Each RFC in the list SHALL show as "RFC <number>: <title>", linked to its `url` and opening in a new
tab without access to the page. An RFC with a non-empty `obsoleted_by` SHALL be marked obsolete in
words, naming the RFCs that replace it. The page SHALL show the titles as text, never as markup.

#### Scenario: Current RFC

- **WHEN** the list holds RFC 9110 "HTTP Semantics" with `obsoleted_by` `[]`
- **THEN** it shows "RFC 9110: HTTP Semantics" linked to RFC 9110's page, with no obsolete mark

#### Scenario: Obsolete RFC

- **WHEN** the list holds RFC 7230 with `obsoleted_by` `[9110, 9112]`
- **THEN** its entry says it's obsolete, replaced by RFC 9110 and RFC 9112

#### Scenario: Title with markup

- **WHEN** an RFC's title holds `<b>x</b>`
- **THEN** the page shows those characters as text, and no element is created from them

### Requirement: Leave out the corpus when it can't be fetched

When the corpus request fails, returns an error, or returns a body that isn't a corpus, the page
SHALL show neither the summary nor the list, SHALL show no error for it, and SHALL let the visitor ask
as before. It SHALL NOT retry by itself. Until the list arrives, the page SHALL show neither.

#### Scenario: Index unavailable

- **WHEN** the corpus request gets status 503 and code `INDEX_UNAVAILABLE`
- **THEN** the page shows no summary, no list and no error, and the question box and examples work

#### Scenario: Not a corpus

- **WHEN** the corpus request gets status 200 and a body without `rfcs`
- **THEN** the page shows no summary and no list

#### Scenario: Still loading

- **WHEN** the corpus request hasn't answered
- **THEN** the page shows no summary and no list, and a question can be asked
