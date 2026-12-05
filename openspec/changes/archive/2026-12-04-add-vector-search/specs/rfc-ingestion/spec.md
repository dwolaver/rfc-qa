# Spec Delta

## ADDED Requirements

### Requirement: Embed every chunk at ingestion

Ingestion SHALL embed every chunk with the configured embedding model through Ollama, and SHALL store
each chunk's vector in the index file, beside the chunk. The text embedded for a chunk SHALL be the
document prefix, then a heading line naming the RFC number, section number and section title, then
the chunk's text. Every vector SHALL have the same number of dimensions.

#### Scenario: Vectors stored with the chunks

- **WHEN** ingestion builds an index
- **THEN** the index file holds one vector for every chunk, and no other file is written beside it

#### Scenario: Text embedded for a chunk

- **WHEN** chunk `rfc9110-s15.5.5-p0` is embedded with the document prefix `search_document: `
- **THEN** the text sent is `search_document: `, then `RFC 9110 section 15.5.5: 404 Not Found` on its own line, then the chunk's text

### Requirement: Embed each chunk whole

Ingestion SHALL ask Ollama not to truncate its input. Before embedding, it SHALL fail if the
configured token limit is greater than the context Ollama reports for the model. It SHALL fail,
naming the chunk, when a chunk can't be embedded whole.

#### Scenario: Chunk too long

- **WHEN** Ollama rejects a chunk as longer than the model's context
- **THEN** ingestion fails with exit status 1, naming the chunk and the model, and leaves any existing index unchanged

#### Scenario: Token limit above the model's context

- **WHEN** the configuration's token limit is 4,096 and Ollama reports a context of 2,048 for the model
- **THEN** ingestion fails before embedding anything, reporting both numbers

### Requirement: Configure the embedding service

Ingestion SHALL read the Ollama address, a timeout, and the prefixes the model expects for documents
and for questions from its configuration. `OLLAMA_BASE_URL`, when set and not empty, SHALL replace the
configured address, but the file SHALL still give a valid one. A prefix MAY be empty. A missing or
invalid value SHALL raise `ConfigError` naming it.

#### Scenario: Address from the environment

- **WHEN** `OLLAMA_BASE_URL` is set and ingestion runs
- **THEN** it embeds through the address that `OLLAMA_BASE_URL` names

#### Scenario: Configuration from before this change

- **WHEN** ingestion runs with an `ingest.toml` that has no Ollama address
- **THEN** it fails before downloading or embedding anything, naming the missing value

### Requirement: Require the embedding model for ingestion

When Ollama can't be reached, doesn't have the embedding model, or stops responding, ingestion SHALL
fail with exit status 1 and a message saying how to fix it, such as starting Ollama or pulling the
model. It SHALL leave any existing index unchanged and no temporary file behind.

#### Scenario: Ollama not running

- **WHEN** ingestion runs and Ollama can't be reached
- **THEN** it reports the address it tried and says to start Ollama, exits with status 1, and leaves any existing index unchanged

#### Scenario: Model not pulled

- **WHEN** ingestion runs and Ollama doesn't have the embedding model
- **THEN** it names the model and says to pull it with `ollama pull`, and exits with status 1 before embedding anything

## MODIFIED Requirements

### Requirement: Record the build configuration in the index

The index SHALL record the configuration that built it: the embedding model's name and token limit,
the target chunk size, the characters-per-token ratio, and the derived maximum chunk size. It SHALL
also record the embedding model's digest, the vectors' number of dimensions, and the document and
question prefixes.

#### Scenario: Configuration read from the index

- **WHEN** an index built by ingestion is inspected
- **THEN** it reports the configuration values used for that build

#### Scenario: Embedding recorded

- **WHEN** an index built with `nomic-embed-text` is inspected
- **THEN** it reports the model's digest, 768 dimensions, and the prefixes `search_document: ` and `search_query: `
