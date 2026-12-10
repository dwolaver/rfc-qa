# Spec Delta

## ADDED Requirements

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
