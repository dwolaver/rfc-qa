# rfc-ingestion Specification

## Purpose

Turns the curated RFC corpus into a searchable index of citable chunks, so that the online query
flow can retrieve passages and cite them by RFC and section.

## Requirements

### Requirement: Define the corpus in a manifest

The project SHALL define its corpus in a version-controlled manifest. Each entry SHALL record an
RFC number, its family (`http`, `tls` or `tcp`), and its title. Ingestion SHALL reject a manifest
that is malformed, contains an unknown family, or lists an RFC more than once.

#### Scenario: Valid manifest

- **WHEN** ingestion reads a manifest whose entries are all well formed and unique
- **THEN** it processes exactly the RFCs the manifest lists

#### Scenario: Duplicate RFC

- **WHEN** the manifest lists the same RFC number twice
- **THEN** ingestion fails and reports the duplicate

#### Scenario: Unknown family

- **WHEN** a manifest entry has a family other than `http`, `tls` or `tcp`
- **THEN** ingestion fails and reports the entry

### Requirement: Include obsolete RFCs in the corpus

The corpus SHALL include obsolete RFCs together with the RFCs that replaced them, so that later
retrieval work can be measured against realistic version conflicts.

#### Scenario: Obsolete pair present

- **WHEN** the manifest is inspected
- **THEN** it lists RFC 793 and RFC 9293, RFC 2616 and RFC 9110, and RFC 8446 and RFC 9846

### Requirement: Remove page furniture

Parsing SHALL remove page headers, page footers and form feeds from section text. Text that
continues across a page break SHALL read as continuous text. Documents without page breaks SHALL
parse without any change to their body text.

#### Scenario: Paginated RFC

- **WHEN** a paginated RFC is parsed
- **THEN** no section text contains a `[Page N]` footer, a running page header or a form feed

#### Scenario: Paragraph spans a page break

- **WHEN** a paragraph continues across a page break
- **THEN** its lines are adjacent in the section text, with no gap where the break was

#### Scenario: Unpaginated RFC

- **WHEN** an RFC without page breaks is parsed
- **THEN** its section text keeps the original line content

### Requirement: Identify sections across RFC layouts

Parsing SHALL identify each section's number and title in every layout used by the corpus. Section
numbers SHALL be normalized without a trailing period. Lines in tables of contents, numbered lists
that restart in body text, and wrapped body lines that begin with a number SHALL NOT be headings.

#### Scenario: Modern heading

- **WHEN** a line at the left margin reads `15.5.1.  400 Bad Request`
- **THEN** a section is identified with number `15.5.1` and title `400 Bad Request`

#### Scenario: Older heading without a trailing period

- **WHEN** a line at the left margin reads `13.1.1 Cache Correctness`
- **THEN** a section is identified with number `13.1.1` and title `Cache Correctness`

#### Scenario: Centered uppercase heading

- **WHEN** a centered line reads `1.  INTRODUCTION`
- **THEN** a section is identified with number `1` and title `INTRODUCTION`

#### Scenario: Indented heading

- **WHEN** an indented line reads `2.3.1  Trailer Protocol Negotiation` at its place in the section order
- **THEN** a section is identified with number `2.3.1`

#### Scenario: Appendix heading

- **WHEN** a line reads `Appendix B.  TCP Requirement Summary` or `A.1.  Example`
- **THEN** a section is identified with number `B` or `A.1`, and it sorts after the numbered sections

#### Scenario: Table of contents entry

- **WHEN** a table of contents lists a section
- **THEN** that line does not create a section

#### Scenario: Wrapped body line

- **WHEN** wrapped body text produces a line such as `6.1 of [RFC7231]), and those responses`
- **THEN** that line stays in the section text, and later headings are still found

#### Scenario: Numbered list in body text

- **WHEN** body text contains a list numbered `1.`, `2.`, `3.` after section 3.9 has begun
- **THEN** the list stays in the text of section 3.9

### Requirement: Keep body text with its own section

Parsing SHALL recognize unnumbered front and back matter headings, so that their content is never
attached to the preceding numbered section. The abstract SHALL be kept as a section identified by
the number `abstract`, and an unnumbered security considerations section by the number `security`.

#### Scenario: Back matter follows the last numbered section

- **WHEN** an unnumbered `Index` or `Authors' Addresses` heading follows the last numbered section
- **THEN** the text of that numbered section ends before the heading

#### Scenario: Abstract

- **WHEN** an RFC has an `Abstract` heading
- **THEN** its text is available as a section numbered `abstract`

#### Scenario: Unnumbered security considerations

- **WHEN** an older RFC has an unnumbered `Security Considerations` heading
- **THEN** its text is available as a section numbered `security`, separate from the preceding section

### Requirement: Exclude sections with little retrieval value

Ingestion SHALL exclude the status memo, copyright notice, table of contents, acknowledgments,
contributors, author addresses, index and references sections. It SHALL keep security
considerations, IANA considerations and change history sections.

#### Scenario: Boilerplate excluded

- **WHEN** an RFC is ingested
- **THEN** no chunk comes from its `Status of This Memo` or `Copyright Notice` section

#### Scenario: Numbered references excluded

- **WHEN** an RFC has sections titled `References` and `Normative References`, with or without numbers
- **THEN** no chunk comes from those sections

#### Scenario: Security considerations kept

- **WHEN** an RFC has a `Security Considerations` section
- **THEN** its text appears in the index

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

### Requirement: Chunk along section boundaries

A section that fits the maximum chunk size SHALL become one chunk. A larger section SHALL split on
paragraph boundaries into chunks that fit the maximum, and a chunk SHALL NOT contain text from
more than one section. Sections with no body text SHALL produce no chunks.

#### Scenario: Section fits

- **WHEN** a section's text is within the maximum chunk size
- **THEN** it produces exactly one chunk with the complete section text

#### Scenario: Section exceeds the maximum

- **WHEN** a section's text exceeds the maximum chunk size
- **THEN** it produces several chunks, each within the maximum, split between paragraphs, which together contain all of its text in order

#### Scenario: Single paragraph exceeds the maximum

- **WHEN** one paragraph or figure exceeds the maximum chunk size
- **THEN** it is split between lines rather than within a line

#### Scenario: Heading with no body

- **WHEN** a section heading is followed directly by a subsection
- **THEN** that heading produces no chunk

### Requirement: Preserve line layout in chunks

Chunk text SHALL keep the line breaks and indentation of the source, so that figures and tables
remain readable.

#### Scenario: ASCII figure

- **WHEN** a section contains an ASCII diagram
- **THEN** the diagram's lines appear in the chunk with their relative indentation unchanged

### Requirement: Give each chunk a stable citable identity

Every chunk SHALL have an ID derived from its RFC number, section number and position in the
section. It SHALL record the RFC number, RFC title, family, section number and section title. The
same inputs SHALL produce the same IDs on every run.

#### Scenario: Chunk metadata

- **WHEN** a chunk is read from the index
- **THEN** it provides its ID, RFC number, RFC title, family, section number, section title and text

#### Scenario: Stable identity

- **WHEN** ingestion runs twice on the same manifest, configuration and RFC files
- **THEN** both runs produce the same chunk IDs with the same text

#### Scenario: Repeated section number

- **WHEN** two sections in one RFC share a number
- **THEN** their chunk IDs remain unique

### Requirement: Build the index atomically

Ingestion SHALL write the index so that the index path only ever holds a complete index. When a run
fails, an existing index SHALL remain unchanged and no temporary file SHALL remain. A failure to write
the index SHALL raise `IndexBuildError` naming the index path, with the underlying error as its cause.

#### Scenario: Successful build

- **WHEN** ingestion completes
- **THEN** the index path holds an index containing chunks from every RFC in the manifest

#### Scenario: Build fails

- **WHEN** a run fails after an earlier index exists
- **THEN** the earlier index is unchanged and no temporary file remains

#### Scenario: Index can't be written

- **WHEN** the index can't be written, for example because its directory isn't writable
- **THEN** building raises `IndexBuildError` naming the index path, without printing anything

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

### Requirement: Fail the whole run on an incomplete corpus

Ingestion SHALL fail, with exit status 1 and a message naming the RFC, when any RFC in the
manifest cannot be downloaded or produces no chunks. It SHALL NOT produce a partial index.

#### Scenario: Download fails

- **WHEN** an RFC in the manifest cannot be downloaded
- **THEN** ingestion exits with status 1 and names that RFC, printing the reason once

#### Scenario: RFC produces no chunks

- **WHEN** a downloaded RFC yields no chunks
- **THEN** ingestion exits with status 1 and names that RFC

### Requirement: Reuse downloaded RFCs

Ingestion SHALL download only the RFCs that are not already stored locally, and it SHALL create its
local storage directory when that directory does not exist.

#### Scenario: All RFCs stored locally

- **WHEN** every RFC in the manifest is already stored locally
- **THEN** ingestion builds the index without network access

### Requirement: Report the ingestion outcome

On success, ingestion SHALL report the number of RFCs, the number of chunks and the largest chunk
size.

#### Scenario: Summary printed

- **WHEN** ingestion completes
- **THEN** the console shows the RFC count, chunk count and largest chunk size

### Requirement: Search the index by keyword

The project SHALL provide a keyword search over the index that returns chunks with their metadata,
ranked by relevance and limited to a requested count. Matches in the section title SHALL rank above
equal matches in the body. Search SHALL accept any query text without raising. An index that doesn't
exist or can't be read SHALL raise `IndexUnavailableError`, naming the index path and telling the user
to run `rfc-ingest`.

#### Scenario: Exact term

- **WHEN** a search contains a term that appears in only one chunk
- **THEN** that chunk is returned first

#### Scenario: Title match

- **WHEN** a term appears in one chunk's section title and in another chunk's body with similar frequency
- **THEN** the chunk with the title match ranks higher

#### Scenario: Result limit

- **WHEN** more chunks match than the requested count
- **THEN** only the requested number of chunks is returned

#### Scenario: Query with punctuation

- **WHEN** a search contains punctuation or operators, such as `Content-Length` or `"HTTP/2`
- **THEN** it returns results normally, or no results, and does not raise

#### Scenario: No matches

- **WHEN** no chunk matches the query
- **THEN** an empty result is returned

#### Scenario: Missing index

- **WHEN** a search is run and the index does not exist
- **THEN** it raises `IndexUnavailableError` naming the index path, prints nothing, and does not create an index

#### Scenario: Unreadable index

- **WHEN** the index file exists but isn't a valid index
- **THEN** a search or a read of its build configuration raises `IndexUnavailableError` naming the index path, with the database error as its cause

### Requirement: Report invalid ingestion inputs as configuration errors

A corpus manifest or ingestion configuration that can't be read, isn't valid TOML or breaks one of its
rules SHALL raise `ConfigError`, with a message naming the file and, where there is one, the value.
A problem with the corpus content during a run, such as an RFC that yields no chunks, SHALL raise
`IngestError`, and so SHALL an RFC file that can't be read.

#### Scenario: Invalid manifest

- **WHEN** ingestion reads a manifest with a duplicate RFC or an unknown family
- **THEN** it raises `ConfigError` naming the problem, before downloading anything

#### Scenario: Unreadable RFC file

- **WHEN** a stored RFC file can't be read
- **THEN** ingestion raises `IngestError` naming the RFC, with the operating system error as its cause, and writes no index

#### Scenario: Manifest that isn't TOML

- **WHEN** ingestion reads a manifest that isn't valid TOML
- **THEN** it raises `ConfigError` naming the file and the line and column of the problem, with the parser's error as its cause, before downloading anything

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

### Requirement: Record which RFCs are obsolete

Ingestion SHALL read the `Obsoletes:` header of each RFC in the corpus, including the lines it
continues on, and SHALL record in the index each corpus RFC that another corpus RFC obsoletes,
together with the RFCs that obsolete it. An RFC named only in an `Updates:` header SHALL NOT be
recorded as obsolete. An RFC obsoleted only by RFCs outside the corpus SHALL NOT be recorded.

#### Scenario: Obsoleted by a corpus RFC

- **WHEN** RFC 9113's header reads `Obsoletes: 7540, 8740`, and the corpus holds RFC 7540 but not RFC 8740
- **THEN** the index records RFC 7540 as obsoleted by RFC 9113, and records nothing for RFC 8740

#### Scenario: Header continued on the next line

- **WHEN** an RFC's `Obsoletes:` list ends one line with a comma and continues on the next, indented line
- **THEN** the numbers on both lines are read

#### Scenario: Obsoleted by several RFCs

- **WHEN** RFC 8446 and RFC 9846 both list RFC 5246 in their `Obsoletes:` headers
- **THEN** the index records RFC 5246 as obsoleted by both

#### Scenario: Updated, not obsoleted

- **WHEN** RFC 9293's header lists RFC 5961 under `Updates:` only
- **THEN** RFC 5961 is not recorded as obsolete

#### Scenario: Current RFC

- **WHEN** no corpus RFC lists RFC 9110 in its `Obsoletes:` header
- **THEN** RFC 9110 is not recorded as obsolete
