# Spec Delta

## MODIFIED Requirements

### Requirement: Attribute each miss to retrieval or generation

For an answerable question whose outcome isn't `correct`, answer scoring SHALL give the cause
`retrieval` when no expected section ranked within the configured retrieval limit when the question
was retrieved with passage retrieval, and `generation` when one did. It SHALL read the limit from the
query configuration rather than assume it.

#### Scenario: Correct section never reached the model

- **WHEN** an answerable question misses and its first expected section ranks below the retrieval limit, or not at all in the first 20 results
- **THEN** its cause is `retrieval`

#### Scenario: Correct section reached the model

- **WHEN** an answerable question misses and an expected section ranks within the retrieval limit
- **THEN** its cause is `generation`

### Requirement: Save each run

Answer scoring SHALL write each run to a JSON Lines file, one line at a time as each question
finishes. The first line SHALL record the model and its digest, the Ollama address, the retrieval
method and limit, the commit and whether the working tree had changes, the golden set and the start
time. Each later line SHALL record one question's ID, kind, retrieval rank, full response and scores.
A run file saved before the retrieval method was recorded SHALL still be read wherever a run file is
read.

#### Scenario: Default run file

- **WHEN** answer scoring runs without `--output`
- **THEN** it writes the run to a new timestamped file under `eval-runs` in the data directory, and prints its path

#### Scenario: Named run file

- **WHEN** answer scoring runs with `--output FILE`
- **THEN** it writes the run to `FILE`

#### Scenario: Commit unknown

- **WHEN** the commit can't be read because `git` isn't available or the directory isn't a repository
- **THEN** the run records the commit as unknown and goes on

#### Scenario: Retrieval method recorded

- **WHEN** answer scoring runs while passage retrieval uses keyword search
- **THEN** the run file's first line records the retrieval method as `keyword`

#### Scenario: Run file without a method

- **WHEN** a run file saved before this change, such as the v0.3.0 baseline's, is judged or given to the `grades` command
- **THEN** it is read as before
