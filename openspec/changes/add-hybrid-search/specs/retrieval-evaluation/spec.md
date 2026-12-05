## ADDED Requirements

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

## MODIFIED Requirements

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
