## MODIFIED Requirements

### Requirement: Search as a query retrieves

`rfc-search` SHALL rank results with passage retrieval's default method by default, so that it shows
the passages a query would retrieve. It SHALL take the Ollama address and timeout from the query
configuration. A `--method` flag SHALL choose `vector`, `keyword` or `hybrid` instead. The `keyword`
method SHALL need no Ollama.

#### Scenario: Default search

- **WHEN** `rfc-search "three-way handshake" --limit 5` is run
- **THEN** it prints the same 5 chunks, in the same order, that a query for that text retrieves with a limit of 5

#### Scenario: Keyword search without Ollama

- **WHEN** `rfc-search "Content-Length" --method keyword` is run while Ollama isn't running
- **THEN** it prints the keyword search results and exits with status 0

#### Scenario: Hybrid search

- **WHEN** `rfc-search "three-way handshake" --method hybrid --limit 5` is run
- **THEN** it prints the first 5 chunks of hybrid search for that text, with the fusion settings hybrid search uses

#### Scenario: Vector search without Ollama

- **WHEN** `rfc-search "Content-Length"` is run while Ollama isn't running
- **THEN** it reports the address it tried and says to start Ollama, on one line on standard error, and exits with status 1
