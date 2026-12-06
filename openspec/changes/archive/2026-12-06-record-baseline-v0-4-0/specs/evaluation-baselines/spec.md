## ADDED Requirements

### Requirement: Compare each baseline with the previous one

Each baseline after the first SHALL include a table of its overall totals beside the previous
baseline's: hit@1, hit@5, mean reciprocal rank, the trap rate, the share of answerable questions
citing an expected section, stale citations, out-of-corpus questions declined, and correct answers
and stated facts. A measure the previous baseline didn't record SHALL be shown as not recorded, not
worked out again. The section SHALL say what changed between the two releases.

#### Scenario: v0.4.0 beside v0.3.0

- **WHEN** someone reads the v0.4.0 baseline
- **THEN** it shows v0.4.0's totals beside v0.3.0's, such as hit@5 17/33 for v0.3.0, and says that step 3 of the roadmap changed retrieval between them

#### Scenario: A measure that is new

- **WHEN** a baseline reports stale exposure and the previous baseline doesn't
- **THEN** the comparison shows stale exposure as not recorded for the previous baseline

## MODIFIED Requirements

### Requirement: Record what a baseline measured

Each baseline SHALL record the commit it ran on and that the working tree was clean, the answer model
and its digest, the retrieval method as the scoring scripts name it, the embedding model and its
digest when retrieval uses one, the number of passages per query, the index's build settings, the
golden set's question count and SHA-256, and the date of the run.

#### Scenario: Reproducing a baseline

- **WHEN** someone wants to rerun a baseline
- **THEN** its section names the commit, the model digest, the index's build settings and the golden set's hash to rerun it with

#### Scenario: Retrieval by embedding

- **WHEN** a baseline's retrieval ranks by vector similarity
- **THEN** its section names the retrieval method, such as `vector+status`, and the embedding model and its digest, as the index records them
