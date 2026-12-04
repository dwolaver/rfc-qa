# Spec Delta

## ADDED Requirements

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
the prefixes used, the index's chunk count and recorded settings, and the golden set's path and
SHA-256. Paths SHALL be recorded relative to the repository, or starting with `~`, as in a run file.

#### Scenario: Header

- **WHEN** the comparison runs with `nomic-embed-text`
- **THEN** its output names `nomic-embed-text` with its digest, the chunk count and settings recorded in the index, and the golden set's SHA-256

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
