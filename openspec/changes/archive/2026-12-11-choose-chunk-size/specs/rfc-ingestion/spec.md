# Spec Delta

## MODIFIED Requirements

### Requirement: Define chunk limits in configuration

Ingestion SHALL read the embedding model's name and token limit, the maximum chunk size in
characters, and the embedding model's characters-per-token ratio from a version-controlled
configuration. The chunk size SHALL NOT be fixed in code. The maximum chunk size divided by the
ratio SHALL NOT exceed the model's token limit.

#### Scenario: Limit derived from configuration

- **WHEN** the configuration sets a maximum chunk size of 2,640 characters
- **THEN** no chunk is longer than 2,640 characters

#### Scenario: Different embedding model

- **WHEN** the configuration changes to a model with a different token limit and ratio
- **THEN** ingestion uses the new limit with no code change

#### Scenario: Target exceeds the model limit

- **WHEN** the maximum chunk size is 3,000 characters, the ratio is 1.4 and the model's token limit is 2,048
- **THEN** ingestion fails before writing an index and reports the chunk size, the ratio and the limit

#### Scenario: Invalid configuration

- **WHEN** a configuration value is missing, is not a number where one is required, or is not positive
- **THEN** ingestion fails before writing an index and reports the value

#### Scenario: Token target from before this change

- **WHEN** the configuration sets `target_chunk_tokens`
- **THEN** ingestion fails with `ConfigError` before downloading or embedding anything, saying that `max_chunk_chars` replaces it

### Requirement: Record the build configuration in the index

The index SHALL record the configuration that built it: the embedding model's name and token limit,
the maximum chunk size in characters, and the characters-per-token ratio. It SHALL also record the
embedding model's digest, the vectors' number of dimensions, the document and question prefixes,
and how each chunk's heading was embedded.

#### Scenario: Configuration read from the index

- **WHEN** an index built by ingestion is inspected
- **THEN** it reports the configuration values used for that build, and no token target

#### Scenario: Embedding recorded

- **WHEN** an index built with `nomic-embed-text` is inspected
- **THEN** it reports the model's digest, 768 dimensions, and the prefixes `search_document: ` and `search_query: `

#### Scenario: Packaged configuration recorded

- **WHEN** an index built with the packaged configuration is inspected
- **THEN** it reports `embeddinggemma` with its digest, an empty document prefix, the question prefix `task: search result | query: `, and the heading setting `title`
