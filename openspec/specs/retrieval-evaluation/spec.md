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
requires or forbids, the gap that `partial` requires and every other kind forbids, a quote on every
expected section, and RFC numbers that are all in the packaged corpus manifest.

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

Retrieval scoring SHALL retrieve passages with passage retrieval, by the method it scores, for each
question that isn't `out-of-corpus`, take the first 20 results, and find the rank of the first result
from an expected section. A result SHALL match a section only when its RFC number and section number
are both the same. It SHALL name the retrieval method in the first line of its report, with the fusion
settings when the method is `hybrid`, and SHALL report, for each question, its ID, kind and rank, or
that no expected section was found.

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

- **WHEN** retrieval scoring runs while passage retrieval uses vector search
- **THEN** the first line of its report names the method as `vector`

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
`--data-dir` flag, then the `RFC_QA_DATA_DIR` environment variable, then the default. Unless it scores
the `keyword` method, it SHALL embed questions through Ollama, at the address the query configuration
gives or `OLLAMA_BASE_URL` when it's set. It SHALL NOT need the answer model. It SHALL exit with status
0 once it has scored, whatever the results, and with status 1 when the index can't be read or the
embedding model is unavailable.

#### Scenario: No index

- **WHEN** retrieval scoring runs and the data directory has no index
- **THEN** it reports that the index is missing, names `rfc-ingest` as the way to build it, and exits with status 1

#### Scenario: Low scores

- **WHEN** retrieval scoring completes and every question is not found
- **THEN** it prints the results and exits with status 0

#### Scenario: Ollama not running

- **WHEN** retrieval scoring runs with the `vector` or `hybrid` method and Ollama can't be reached
- **THEN** it reports the address it tried and says to start Ollama, scores nothing, and exits with status 1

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

### Requirement: Compare embedding models on the golden set

The embedding comparison SHALL take one or more embedding model names. For each model, it SHALL embed
every chunk in the index and every question that isn't `out-of-corpus`, rank the chunks for each
question by cosine similarity, and score the first 20 as retrieval scoring does. It SHALL report,
for each model, each question's rank and the totals that retrieval scoring reports: hit@1, hit@5,
mean reciprocal rank, trap rate, and hit@1 and hit@5 for each kind. It SHALL NOT change the index.

#### Scenario: Two models

- **WHEN** the comparison runs with two models
- **THEN** it reports each question's rank and the full set of totals separately for each model

#### Scenario: Index unchanged

- **WHEN** the comparison finishes
- **THEN** the index file is byte for byte the same as before it ran

### Requirement: Report the hybrid of each model with keyword search

For each model, the embedding comparison SHALL also score a hybrid ranking. The hybrid fuses the
model's first 20 results with keyword search's first 20 by reciprocal rank fusion with k = 60, so
that a chunk at rank r in a list adds 1 / (60 + r) to its score. It SHALL report the hybrid's ranks
and totals in the same form as the model's own. It SHALL also report keyword search's own totals, so
that each model and hybrid can be compared with it in the same output.

#### Scenario: Fused rank

- **WHEN** one chunk ranks 1 by keyword search and is missing from the model's first 20, and another ranks 2 in both
- **THEN** the second chunk ranks above the first in the hybrid, because 2 / 62 is more than 1 / 61

#### Scenario: Keyword search reported

- **WHEN** the comparison runs
- **THEN** its output includes keyword search's totals for the same questions

### Requirement: Report what each model finds that keyword search misses

For each model and its hybrid, the embedding comparison SHALL report how many of the questions that
keyword search doesn't find in its first 20 results it finds in its own first 20, and how many of
those it ranks in the first 5.

#### Scenario: Recovered question

- **WHEN** keyword search doesn't find a question's expected section in its first 20, and a model ranks it 3
- **THEN** that question counts as found in the first 20 and in the first 5 for that model

### Requirement: Embed each text whole

The embedding comparison SHALL ask the model not to truncate its input, and SHALL stop with status 1,
naming the model and the chunk or question, when a text is too long for it. It SHALL add the task
prefixes that each model expects to chunks and to questions, and SHALL record in its output which
prefixes it used.

#### Scenario: Chunk too long

- **WHEN** a chunk has more tokens than a model accepts
- **THEN** the comparison names the model and the chunk, reports that nothing was scored for that model, and exits with status 1

### Requirement: Record what was compared

The embedding comparison's output SHALL begin with what it measured: each model's name and digest,
the prefixes used, how each variant embeds a chunk's heading, each variant's role, whether
status-aware ranking is on, the index's chunk count and recorded settings, and the golden set's path
and SHA-256. Paths SHALL be recorded relative to the repository, or starting with `~`, as in a run
file.

#### Scenario: Header

- **WHEN** the comparison runs with `nomic-embed-text`
- **THEN** its output names `nomic-embed-text` with its digest, its role, how it embeds the heading, whether status-aware ranking is on, the chunk count and settings recorded in the index, and the golden set's SHA-256

### Requirement: Run the comparison locally

The embedding comparison SHALL read the index in the data directory, chosen as the commands choose
it, and call Ollama at the address the query configuration gives, or `OLLAMA_BASE_URL` when it's set.
It SHALL check the golden set's labels against the index before embedding anything. It SHALL exit
with status 1 when the index can't be read, a label check fails, or a model isn't installed, and
with status 0 once it has scored every model.

#### Scenario: Model not installed

- **WHEN** the comparison is given a model that Ollama doesn't have
- **THEN** it names the model, says to pull it with `ollama pull`, and exits with status 1 before embedding anything

### Requirement: Reuse chunk vectors only while nothing has changed

The embedding comparison MAY keep each model's chunk vectors in the data directory. It SHALL reuse
them only while the index, the model's digest and the text embedded for each chunk are unchanged,
and SHALL embed the chunks again otherwise.

#### Scenario: Index rebuilt

- **WHEN** the index is rebuilt after a model's vectors were kept
- **THEN** the comparison embeds the chunks again rather than reusing the kept vectors

### Requirement: Compare embedding models with status-aware ranking on or off

The embedding comparison SHALL accept `--status-aware` and `--no-status-aware` flags. Without either,
it SHALL use passage retrieval's default setting. With status-aware ranking on, it SHALL apply it to
every ranking it reports, after any fusion, as retrieval scoring does, and each report SHALL name the
ranking with `+status`.

#### Scenario: Default setting matches retrieval scoring

- **WHEN** the comparison runs without either flag, with the model the index was built with
- **THEN** that model's ranks are the same as the ranks retrieval scoring reports for the default method and setting

#### Scenario: Turned off

- **WHEN** the comparison runs with `--no-status-aware`
- **THEN** every ranking is scored without status-aware ranking, and no report's name has `+status`

#### Scenario: Obsolete RFC named in the question

- **WHEN** status-aware ranking is on and a question names an obsolete RFC
- **THEN** that RFC's passages keep their place in every ranking, as in passage retrieval

### Requirement: Embed a chunk's heading as its variant says

Each variant of the embedding comparison SHALL say how a chunk's heading is embedded: as a line
before its text, not at all, or in the title field of the model's document prompt. A variant MAY also
add the RFC's title to the heading. The text embedded for each question SHALL NOT change with these
settings.

#### Scenario: Heading in the title field

- **WHEN** a variant puts the heading in the title field for the chunk of RFC 9113 section 5.1, "Stream States"
- **THEN** the text embedded begins `title: RFC 9113 section 5.1: Stream States | text: `, followed by the chunk's text, with no separate heading line

#### Scenario: RFC title added

- **WHEN** a variant adds the RFC's title for the same chunk, whose RFC title is "HTTP/2"
- **THEN** its heading is `RFC 9113 (HTTP/2) section 5.1: Stream States`

### Requirement: Report a fusion of two models

The embedding comparison SHALL score a fusion of two of its models when the variant table lists one:
each model's first 20 results fused by reciprocal rank fusion with k = 60 and equal weights. It SHALL
report the fusion's ranks and totals in the same form as a model's.

#### Scenario: Fused rank

- **WHEN** a chunk ranks 1 for one model and is missing from the other's first 20, and another chunk ranks 2 for both
- **THEN** the second chunk ranks above the first in the fusion

#### Scenario: Fusion of a model that failed

- **WHEN** one of the two models can't be scored
- **THEN** the fusion isn't scored either, and the comparison exits with status 1

### Requirement: Test candidates against the current model in a fixed order

Each variant SHALL have a role: current, tested or information. For each tested and information
variant, the comparison SHALL count the questions it finds in the first 5 and the current variant
doesn't (gained), and the reverse (lost), and report them with the one-sided exact sign-test p-value.
It SHALL test the tested variants in table order, each at p ≤ 0.05, stopping at the first failure.

#### Scenario: Four gained, none lost

- **WHEN** the first tested variant gains 4 questions and loses none
- **THEN** its p-value is 0.0625, it fails, and the tested variants after it are reported as not tested, each with its gained, lost and p-value marked for information

#### Scenario: Sequence passes, then stops

- **WHEN** three tested variants have p-values 0.01, 0.07 and 0.001, in table order
- **THEN** the first passes, the second fails, and the third is reported as not tested, with its gained, lost and p-value of 0.001 marked for information, and it doesn't pass

#### Scenario: No disagreements

- **WHEN** a tested variant finds exactly the same questions in the first 5 as the current variant
- **THEN** its gained and lost are 0, its p-value is 1, and it fails

#### Scenario: Information variant

- **WHEN** a variant's role is information
- **THEN** its gained, lost and p-value are reported for information, it neither passes nor fails, and it doesn't affect the sequence

### Requirement: Test only the tested candidates run without a gap

The embedding comparison SHALL enter into the sequence only the tested variants that come before the
first tested variant, in table order, that wasn't run. It SHALL report any later tested variant for
information, saying that an earlier tested variant wasn't run.

#### Scenario: An earlier tested variant wasn't run

- **WHEN** a run selects only the third tested variant, a fusion, which runs the current variant with it
- **THEN** the third tested variant isn't tested: its gained, lost and p-value are reported for information, saying an earlier tested variant wasn't run, even if its p-value is 0.05 or less

#### Scenario: First tested variant run alone

- **WHEN** a run selects the current variant and only the first tested variant
- **THEN** the first tested variant is tested, as the first in the sequence

### Requirement: Mark a passing candidate that lowers MRR or raises the trap rate

When a tested variant passes, the embedding comparison SHALL mark it review needed if its mean
reciprocal rank is lower than the current variant's or its trap rate is higher, and SHALL name each
such measure with both values.

#### Scenario: Pass with a higher trap rate

- **WHEN** a tested variant passes with a trap rate of 3/16 and the current variant's is 1/16
- **THEN** it is reported as passing, review needed, with trap rate 3/16 against 1/16

### Requirement: Report the time to embed a question

The embedding comparison SHALL report, for each model, the mean time to embed one question, measured
over every question it embeds, one question per call.

#### Scenario: Time reported

- **WHEN** the comparison scores a model
- **THEN** its report and the comparison table give the mean time to embed a question, in milliseconds

### Requirement: Score a chosen retrieval method

Retrieval scoring SHALL accept a `--method` flag naming `vector`, `keyword` or `hybrid`, and SHALL
score passage retrieval's default method without it. With `--method hybrid` it SHALL accept
`--fusion-k` and `--vector-weight` flags, which replace hybrid search's fusion constant and vector
weight for that run only, and SHALL reject them with any other method. With `--method keyword` it
SHALL NOT need Ollama.

#### Scenario: Default method scored

- **WHEN** retrieval scoring runs without `--method`
- **THEN** it scores passage retrieval's default method, as a query retrieves

#### Scenario: Hybrid with chosen settings

- **WHEN** retrieval scoring runs with `--method hybrid --fusion-k 10 --vector-weight 2`
- **THEN** it scores hybrid search with k = 10 and w = 2, and its report's first line names `hybrid`, k = 10 and w = 2

#### Scenario: Fusion settings without hybrid

- **WHEN** retrieval scoring runs with `--method vector --fusion-k 10`
- **THEN** it reports that fusion settings apply only to `hybrid`, scores nothing, and exits with status 2

#### Scenario: Keyword without Ollama

- **WHEN** retrieval scoring runs with `--method keyword` while Ollama can't be reached
- **THEN** it scores keyword search and exits with status 0

### Requirement: Score with status-aware ranking on or off

Retrieval scoring SHALL accept `--status-aware` and `--no-status-aware` flags, which turn
status-aware ranking on or off for the run, with any method. Without either flag, it SHALL score
passage retrieval's default setting. Its report's first line SHALL name the method as passage
retrieval names it.

#### Scenario: Default setting scored

- **WHEN** retrieval scoring runs without either flag
- **THEN** it scores passage retrieval's default setting, as a query retrieves

#### Scenario: Turned on for hybrid

- **WHEN** retrieval scoring runs with `--method hybrid --status-aware`
- **THEN** it scores hybrid search with status-aware ranking, and its report's first line names `hybrid+status` and the fusion settings

#### Scenario: Turned off

- **WHEN** retrieval scoring runs with `--no-status-aware`
- **THEN** it scores the method alone, and its report's first line names the method without `+status`

### Requirement: Report the stale exposure

Retrieval scoring SHALL report the stale exposure: the share of `stale-trap` questions with a result
from an RFC that the index records as obsolete among their first 5 results. It SHALL show for each
`stale-trap` question whether it was exposed, and report the stale exposure beside the trap rate.

#### Scenario: Exposed to an obsolete RFC

- **WHEN** a `stale-trap` question's expected section ranks 1, and its 4th result comes from an obsolete RFC
- **THEN** that question counts towards the stale exposure, even though it doesn't count towards the trap rate

#### Scenario: Not exposed

- **WHEN** none of a `stale-trap` question's first 5 results comes from an obsolete RFC, and an obsolete result ranks 6
- **THEN** that question doesn't count towards the stale exposure

#### Scenario: Totals line

- **WHEN** 2 of 9 `stale-trap` questions are exposed
- **THEN** the totals show stale exposure 2/9 beside the trap rate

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

### Requirement: Compare chunk sizes on the golden set

A chunk-size comparison SHALL score several indexes on the golden set's answerable questions, each
retrieved as a query retrieves by default, with vector search and status-aware ranking. For each
index it SHALL report the chunk count, hit@1, hit@5, MRR, trap rate, stale exposure, the average
number of distinct sections in the first 5, and the time to retrieve a question. It SHALL need
Ollama with the indexes' embedding model, and SHALL NOT change any index.

#### Scenario: Five indexes

- **WHEN** the comparison runs on the indexes for 880, 1,320, 1,760, 2,200 and 2,640 characters
- **THEN** it reports each size's chunk count, hit@1, hit@5, MRR, trap rate, stale exposure, distinct sections in the first 5 and time per question, and every index file is unchanged

#### Scenario: One section fills the first 5

- **WHEN** a question's first 5 results are three chunks of one section and two of another
- **THEN** that question counts 2 distinct sections in the first 5

#### Scenario: Ollama not running

- **WHEN** Ollama can't be reached
- **THEN** the comparison reports that nothing was scored, naming Ollama's address, and exits with status 1

### Requirement: Compare only indexes that differ in chunk size

The chunk-size comparison SHALL check, before scoring, that every index records the same embedding
model and digest, prefixes, heading setting, RFCs and obsolete RFCs. When two differ in anything but
the chunk size, it SHALL stop with status 1, naming the indexes and the setting.

#### Scenario: Different embedding model

- **WHEN** one index was built with `nomic-embed-text` and the others with `embeddinggemma`
- **THEN** the comparison names that index and the embedding model, scores nothing, and exits with status 1

#### Scenario: Same settings

- **WHEN** the indexes differ only in their maximum chunk size
- **THEN** the comparison scores every index

### Requirement: Give each chunk size a fixed role

The chunk-size comparison SHALL identify each index by the maximum chunk size it records, and SHALL
take each size's role from a table fixed before the run: 1,760 characters current, 880 and then
2,640 tested, in that order, and 1,320 and 2,200 information. A size the table doesn't list SHALL
be reported for information. Without the current size, it SHALL stop with status 1.

#### Scenario: Size not in the table

- **WHEN** an index records a maximum chunk size of 1,000 characters
- **THEN** it is scored and reported for information, and never tested

#### Scenario: No current size

- **WHEN** no index records 1,760 characters
- **THEN** the comparison says the current size's index is missing, scores nothing, and exits with status 1

#### Scenario: Two indexes of one size

- **WHEN** two indexes record the same maximum chunk size
- **THEN** the comparison names both, scores nothing, and exits with status 1

### Requirement: Test chunk sizes against the current size in a fixed order

For each other size, the chunk-size comparison SHALL count the questions it finds in the first 5
and the current size doesn't (gained), and the reverse (lost), with the one-sided exact sign-test
p-value. It SHALL test the tested sizes in table order, each at p ≤ 0.05, stopping at the first
failure, and SHALL enter into the sequence only the tested sizes before the first one not run.

#### Scenario: First tested size fails

- **WHEN** 880 characters gains 5 questions and loses 2
- **THEN** its p-value is 0.227, it fails, and 2,640 characters is reported as not tested, with its gained, lost and p-value for information

#### Scenario: First tested size not run

- **WHEN** a run has the indexes for 1,760 and 2,640 characters only
- **THEN** 2,640 characters isn't tested: its gained, lost and p-value are reported for information, saying an earlier tested size wasn't run

#### Scenario: Information size

- **WHEN** 1,320 characters gains 9 questions and loses 1
- **THEN** its gained, lost and p-value are reported for information, and it neither passes nor fails

### Requirement: Choose between two passing chunk sizes

When both tested sizes pass, the chunk-size comparison SHALL name the one with the higher hit@5 as
the outcome, and the first in table order when their hit@5 is equal. When one passes, it SHALL name
that one. When none passes, it SHALL say that the current size stays.

#### Scenario: Both pass

- **WHEN** 880 characters passes with hit@5 64/80 and 2,640 characters passes with hit@5 66/80
- **THEN** the outcome is 2,640 characters

#### Scenario: Both pass with equal hit@5

- **WHEN** both tested sizes pass with hit@5 65/80
- **THEN** the outcome is 880 characters

#### Scenario: None passes

- **WHEN** 880 characters fails
- **THEN** the outcome says that 1,760 characters stays

### Requirement: Mark a passing chunk size that lowers MRR or raises the trap rate

When a tested size passes, the chunk-size comparison SHALL mark it review needed if its mean
reciprocal rank is lower than the current size's or its trap rate is higher, and SHALL name each
such measure with both values.

#### Scenario: Pass with a lower MRR

- **WHEN** 880 characters passes with MRR 0.49 and the current size's MRR is 0.52
- **THEN** it is reported as passing, review needed, with MRR 0.49 against 0.52

### Requirement: Record what the chunk-size comparison compared

The chunk-size comparison's output SHALL begin with what it measured: each index's path, maximum
chunk size, role and chunk count, the embedding model with its digest, prefixes and heading setting,
whether status-aware ranking is on, and the golden set's path and SHA-256. Paths SHALL be recorded
relative to the repository, or starting with `~`.

#### Scenario: Header

- **WHEN** the comparison runs on indexes in the user's data directory
- **THEN** its output names each index by a path starting with `~`, with its size, role and chunk count, and names `embeddinggemma` with its digest and the golden set's SHA-256

### Requirement: Count every chunk's tokens for both models

A token count SHALL count every chunk of an index in the index's embedding model's tokens, as
ingestion embeds it, and in the answer model's tokens, as the answer prompt shows the passage. It
SHALL report, for each model, the chunk with the most tokens, its length in characters, and the
index's maximum chunk size divided by that count, rounded down to two decimal places.

#### Scenario: Current index

- **WHEN** the token count runs on an index built with 1,760 characters
- **THEN** it reports the chunk with the most `embeddinggemma` tokens and the chunk with the most `llama3.2` tokens, with each one's count, length and ratio

#### Scenario: Model not installed

- **WHEN** the answer model isn't installed in Ollama
- **THEN** the token count names the model, says to run `ollama pull` for it, and exits with status 1 before counting

### Requirement: Probe dense numeric chunks for the longest chunk

When the embedding comparison looks for the chunk with the most tokens, it SHALL estimate each
chunk's tokens counting every digit as one token, so that chunks of long numbers or bit strings are
among those it probes.

#### Scenario: Huffman code table

- **WHEN** the comparison runs `embeddinggemma/title` on the index built with 1,760 characters
- **THEN** it reports `rfc7541-sB-p9`, with 1,166 tokens, as the longest chunk
