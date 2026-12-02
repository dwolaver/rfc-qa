# retrieval-evaluation Specification

## Purpose

Measures how well retrieval finds the RFC sections that answer a fixed set of questions, including
questions where an obsolete RFC competes with the one that replaced it, so that each change to
retrieval can be compared with the last.

## Requirements

### Requirement: Keep a golden question set

The repository SHALL hold a golden question set in `eval/golden.toml`, as a TOML document with one
entry per question. Each entry SHALL have an ID that is unique in the set, a kind, the question text,
and its expected sections. The kind SHALL be one of `direct`, `multi-section`, `stale-trap`,
`version-specific` or `out-of-corpus`. The set SHALL NOT be installed with the package.

#### Scenario: Entry fields

- **WHEN** the golden set is read
- **THEN** every entry has an ID, a kind, a question and its expected sections, and no two entries share an ID

#### Scenario: Not installed

- **WHEN** the project is built as a wheel
- **THEN** the wheel doesn't contain the golden set

### Requirement: Label answers by RFC section

Each expected section SHALL name an RFC number and a section number, not a chunk. A question that
isn't `out-of-corpus` SHALL have at least one expected section, and any one of them SHALL count as a
correct result. An `out-of-corpus` question SHALL have none. Each expected section SHALL carry a short
quote from that section, as evidence for review.

#### Scenario: Several correct sections

- **WHEN** a question lists RFC 9325 section 3.4 and RFC 9846 section 2.2 as expected
- **THEN** a result from either section counts as correct

#### Scenario: Labels survive a new chunk size

- **WHEN** the index is rebuilt with a different chunk size, so the chunk IDs change
- **THEN** every label still names the same section, and none needs editing

#### Scenario: Out-of-corpus question with a label

- **WHEN** an `out-of-corpus` question lists an expected section
- **THEN** the structure check fails and names the question

### Requirement: Label the obsolete sections of a trap

A `stale-trap` question SHALL list at least one obsolete section: a section of an RFC that another
RFC in the corpus obsoletes, which also matches the question. Each obsolete section SHALL name the
RFC whose `Obsoletes:` header replaces it. Questions of other kinds SHALL NOT list obsolete sections.

#### Scenario: Trap with its obsolete sections

- **WHEN** a `stale-trap` question lists RFC 7525 section 3.4 as obsolete, replaced by RFC 9325
- **THEN** the structure check accepts it

#### Scenario: Trap without obsolete sections

- **WHEN** a `stale-trap` question lists no obsolete section
- **THEN** the structure check fails and names the question

### Requirement: Label the expected sections of a version-specific question

A `version-specific` question asks about an earlier version, so its expected sections are in obsolete
RFCs. Each of its expected sections SHALL name the RFC whose `Obsoletes:` header replaces that RFC.
Expected sections of other kinds SHALL NOT name a replacing RFC, and a `version-specific` question
SHALL NOT list obsolete sections.

#### Scenario: Question about TLS 1.2

- **WHEN** a `version-specific` question expects RFC 5246 section 7.4.1.2, replaced by RFC 9846
- **THEN** the structure check accepts it

#### Scenario: Version-specific section without its replacement

- **WHEN** an expected section of a `version-specific` question doesn't name the RFC that replaced it
- **THEN** the structure check fails and names the question

#### Scenario: Replacement on another kind

- **WHEN** an expected section of a `direct` question names a replacing RFC
- **THEN** the structure check fails and names the question

### Requirement: Check the golden set's structure in the automated checks

The test suite SHALL check the golden set's structure without the RFC text or a built index: unique
IDs, known kinds, the expected and obsolete sections each kind allows, the replacing RFC each kind
requires or forbids, a quote on every expected section, and RFC numbers that are all in the packaged
corpus manifest.

#### Scenario: RFC outside the corpus

- **WHEN** a label names an RFC that isn't in the packaged corpus manifest
- **THEN** the structure check fails and names the question and the RFC

#### Scenario: Valid set

- **WHEN** the golden set has a valid structure
- **THEN** the structure check passes without network access, RFC text or an index

### Requirement: Check labels against the index before scoring

Before it scores, retrieval scoring SHALL check that every expected and obsolete section has at least
one chunk in the index. If any doesn't, it SHALL score nothing, report each missing section with its
question, and exit with status 1.

#### Scenario: Section missing from the index

- **WHEN** a label names RFC 9110 section 99.9, which has no chunk in the index
- **THEN** retrieval scoring reports the question and the section, scores nothing, and exits with status 1

### Requirement: Score retrieval for each question

Retrieval scoring SHALL search the index with each question that isn't `out-of-corpus`, take the
first 20 results, and find the rank of the first result from an expected section. A result SHALL
match a section only when its RFC number and section number are both the same. It SHALL report, for
each question, its ID, kind and rank, or that no expected section was found.

#### Scenario: Correct section ranked second

- **WHEN** the first result is from another section and the second is from an expected section
- **THEN** the question's rank is 2

#### Scenario: Subsection of an expected section

- **WHEN** the expected section is RFC 9110 section 15.5 and a result is from section 15.5.5
- **THEN** that result doesn't match the expected section

#### Scenario: Not found in the first 20

- **WHEN** no result among the first 20 is from an expected section
- **THEN** the question is reported as not found, with no rank

### Requirement: Report the retrieval totals

Retrieval scoring SHALL report, over the questions it scored: hit@1 and hit@5, the share whose rank
is at most 1 or at most 5; the mean reciprocal rank, the mean of one over each rank, counting a
question not found as zero; and the trap rate, the share of `stale-trap` questions where a result
from an obsolete section ranks above every result from an expected section. It SHALL also report
hit@1 and hit@5 for each kind it scored.

#### Scenario: Totals

- **WHEN** three questions are scored with ranks 1, 3 and not found
- **THEN** hit@1 is 1 of 3, hit@5 is 2 of 3, and the mean reciprocal rank is (1 + 1/3 + 0) / 3

#### Scenario: Trap caught

- **WHEN** a `stale-trap` question's first result from an obsolete section ranks 1 and its first result from an expected section ranks 2
- **THEN** that question counts towards the trap rate

#### Scenario: Totals by kind

- **WHEN** two `stale-trap` questions rank 1 and 2, and two `version-specific` questions rank 1 and not found
- **THEN** the `stale-trap` line shows hit@1 1 of 2 and hit@5 2 of 2, and the `version-specific` line shows hit@1 1 of 2 and hit@5 1 of 2

#### Scenario: Trap avoided

- **WHEN** a `stale-trap` question's first result from an expected section ranks above every result from an obsolete section
- **THEN** that question doesn't count towards the trap rate

### Requirement: Skip out-of-corpus questions in retrieval scoring

Retrieval scoring SHALL NOT search with `out-of-corpus` questions, because a search always returns
its best matches. It SHALL report how many it skipped, and leave them out of every total.

#### Scenario: Skipped questions counted

- **WHEN** the golden set has two `out-of-corpus` questions
- **THEN** retrieval scoring reports that it skipped 2 questions, and its totals don't include them

### Requirement: Run retrieval scoring against a local index

Retrieval scoring SHALL read the index in the data directory, chosen as the commands choose it: a
`--data-dir` flag, then the `RFC_QA_DATA_DIR` environment variable, then the default. It SHALL NOT
need a model, Ollama or network access. It SHALL exit with status 0 once it has scored, whatever the
results, and with status 1 when the index can't be read.

#### Scenario: No index

- **WHEN** retrieval scoring runs and the data directory has no index
- **THEN** it reports that the index is missing, names `rfc-ingest` as the way to build it, and exits with status 1

#### Scenario: Low scores

- **WHEN** retrieval scoring completes and every question is not found
- **THEN** it prints the results and exits with status 0

### Requirement: Choose the replacing RFC

The RFC that a label names as replacing an obsolete RFC SHALL be chosen from the RFCs in the corpus
whose `Obsoletes:` header names the obsolete RFC. Of those, the label SHALL name the one with the
latest publication date, as given by the month and year on its first page. When more than one share
that latest month, the label SHALL name the lowest-numbered of them. An RFC that obsoletes only a
later replacement of the obsolete RFC SHALL NOT be named.

#### Scenario: Replaced more than once

- **WHEN** RFC 5246 is named in the `Obsoletes:` headers of RFC 8446 and of RFC 9846, which is newer
- **THEN** a label on an RFC 5246 section names RFC 9846

#### Scenario: Several replacements, one newest

- **WHEN** RFC 4366 is named in the `Obsoletes:` headers of RFC 5246, published in August 2008, and
  of RFC 6066, published in January 2011
- **THEN** a label on an RFC 4366 section names RFC 6066

#### Scenario: Replaced by RFCs published together

- **WHEN** RFC 2616 is named in the `Obsoletes:` headers of RFCs 7230 to 7235, all published in June
  2014
- **THEN** a label on an RFC 2616 section names RFC 7230

#### Scenario: Obsoleted through a later replacement

- **WHEN** RFC 2616 is named only by RFCs 7230 to 7235, and RFC 9110 obsoletes RFC 7231
- **THEN** a label on an RFC 2616 section doesn't name RFC 9110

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
