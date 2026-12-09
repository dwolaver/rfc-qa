# Spec Delta

## MODIFIED Requirements

### Requirement: Record the build configuration in the index

The index SHALL record the configuration that built it: the embedding model's name and token limit,
the target chunk size, the characters-per-token ratio, and the derived maximum chunk size. It SHALL
also record the embedding model's digest, the vectors' number of dimensions, the document and
question prefixes, and how each chunk's heading was embedded.

#### Scenario: Configuration read from the index

- **WHEN** an index built by ingestion is inspected
- **THEN** it reports the configuration values used for that build

#### Scenario: Embedding recorded

- **WHEN** an index built with `nomic-embed-text` is inspected
- **THEN** it reports the model's digest, 768 dimensions, and the prefixes `search_document: ` and `search_query: `

#### Scenario: Packaged configuration recorded

- **WHEN** an index built with the packaged configuration is inspected
- **THEN** it reports `embeddinggemma` with its digest, an empty document prefix, the question prefix `task: search result | query: `, and the heading setting `title`

### Requirement: Embed every chunk at ingestion

Ingestion SHALL embed every chunk with the configured embedding model through Ollama, and SHALL store
each chunk's vector in the index file, beside the chunk. The text embedded for a chunk SHALL be the
document prefix, then the chunk's heading and text as the heading setting says. The heading SHALL
name the RFC number, section number and section title. Every vector SHALL have the same number of
dimensions.

#### Scenario: Vectors stored with the chunks

- **WHEN** ingestion builds an index
- **THEN** the index file holds one vector for every chunk, and no other file is written beside it

#### Scenario: Text embedded for a chunk

- **WHEN** chunk `rfc9110-s15.5.5-p0` is embedded with the document prefix `search_document: ` and the heading setting `line`
- **THEN** the text sent is `search_document: `, then `RFC 9110 section 15.5.5: 404 Not Found` on its own line, then the chunk's text

#### Scenario: Heading in the title field

- **WHEN** chunk `rfc9110-s15.5.5-p0` is embedded with an empty document prefix and the heading setting `title`
- **THEN** the text sent is `title: RFC 9110 section 15.5.5: 404 Not Found | text: `, then the chunk's text, with no separate heading line

### Requirement: Configure the embedding service

Ingestion SHALL read the Ollama address, a timeout, the prefixes the model expects for documents
and for questions, and the heading setting from its configuration. `OLLAMA_BASE_URL`, when set and
not empty, SHALL replace the configured address, but the file SHALL still give a valid one. A prefix
MAY be empty. The heading setting SHALL be `line` or `title`. A missing or invalid value SHALL raise
`ConfigError` naming it.

#### Scenario: Address from the environment

- **WHEN** `OLLAMA_BASE_URL` is set and ingestion runs
- **THEN** it embeds through the address that `OLLAMA_BASE_URL` names

#### Scenario: Configuration from before this change

- **WHEN** ingestion runs with an `ingest.toml` that has no Ollama address
- **THEN** it fails before downloading or embedding anything, naming the missing value

#### Scenario: No heading setting

- **WHEN** ingestion runs with an `ingest.toml` that has no `embedding_model.heading`
- **THEN** it fails with `ConfigError` before downloading or embedding anything, naming `embedding_model.heading`

#### Scenario: Unknown heading setting

- **WHEN** `embedding_model.heading` is `above`
- **THEN** ingestion fails with `ConfigError` naming `embedding_model.heading`, the value, and the two it accepts
