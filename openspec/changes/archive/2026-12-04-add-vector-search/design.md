# Design

## Context

See proposal.md for why. Today:

- `rfc-ingest` parses and chunks the corpus, then `keyword_index.build_index` writes `chunks`,
  `metadata` and an FTS5 table into one SQLite file, by atomic replace. Ingestion makes no network call
  except to download RFCs.
- `retriever.retrieve(index_path, question, limit)` is the one retrieval used by `query()`,
  `scripts/score_retrieval.py` and `scripts/score_answers.py`. It calls `keyword_index.search`, and
  `retriever.METHOD` is `"keyword"`.
- `rfc-search` is `keyword_index:main`.
- `answer_generator` calls Ollama through a module-level `_post_chat`, which tests replace.
- `scripts/compare_embeddings.py` has its own Ollama client and in-memory ranking. It measured
  `nomic-embed-text` with the prefixes `search_document: ` and `search_query: ` and a heading line, as
  in `eval/experiments/compare-embeddings-2026-12-03.txt`.

## Goals / Non-Goals

**Goals:**

- Ranks the same as the measured `nomic-embed-text` variant, so the spike's vector-only scores carry
  over to the product.
- One place that knows how text is embedded through Ollama, used by ingestion and retrieval.
- No Ollama in tests or CI.

**Non-Goals:**

- Hybrid search and status-aware ranking, which are the next two changes.
- Changing `scripts/compare_embeddings.py`. It stays as it was, so the spike can be run again
  unchanged in step 4.
- Chunk size, which waits until after hybrid search.
- Renaming `keyword_index`. See Decision 3.

## Decisions

### 1. A new module, `rfc_qa.embedding`, is the only code that calls Ollama's embedding API

It holds:

- `EmbeddingService(base_url, timeout_seconds)`
- `model_details(service, model)`, which returns the digest from `/api/tags` and the context length
  from `/api/show`
- `embed(service, model, texts, num_ctx)`, which posts to `/api/embed` with `truncate: false` and
  `options.num_ctx`, and checks that each text gets a vector and that `prompt_eval_count` is under
  `num_ctx` for each text in the call
- `heading_line(chunk)` and `document_text(chunk, prefix)`

The network calls go through module-level `_get_json` and `_post_json`, as `answer_generator` does
with `_post_chat`, so tests replace them in one place.

Failures map to the existing errors:

- `ModelUnavailableError` when Ollama can't be reached, times out or doesn't have the model. Its
  message says how to fix it, in the words `answer_generator` already uses.
- `ModelUnavailableError` for a response without a valid vector. The spec groups it with the model
  being unavailable, so a query reports `MODEL_UNAVAILABLE` and answer scoring stops, rather than
  treating it as a bad answer.

*Alternatives:*

- Reuse the comparison script's client. Scripts import the package, never the other way round.
- Put the code in `answer_generator`. That module is about generation.

### 2. The index decides how questions are embedded

Ingestion records these in `metadata`:

- `embedding_model_name`, as today
- `embedding_model_digest` and `embedding_dimensions`
- `document_prefix` and `query_prefix`

Retrieval reads the model, the question prefix, the digest and the dimensions from the index, never
from `query.toml`. For each retrieval it asks `/api/tags` for the model's current digest, and raises
`IndexUnavailableError` if it differs. That local call costs a few milliseconds, and it stops a
re-pulled model from silently ranking with vectors from another one.

The Ollama address and timeout for a query come from `query.toml`'s `llm.base_url` and
`llm.timeout_seconds`, with `OLLAMA_BASE_URL` over the address as now. It's the same Ollama as the
answer model, so the file gets no new section. Its comments say the address is used for both.

*Alternative:* an `[embedding]` section in `query.toml` naming the model. Two files could then
disagree, and a mismatch would give wrong rankings rather than an error.

### 3. Vectors live in the index file, written and read by `keyword_index`

`build_index(chunks, vectors, metadata, path)` adds a `chunk_vectors(id INTEGER PRIMARY KEY
REFERENCES chunks(id), embedding BLOB NOT NULL)` table, filled in the same transaction as the chunks,
by the same atomic replace. Each vector is stored normalized, as float32, with
`sqlite_vec.serialize_float32`. That is the precision the spike ranked with.

`vector_search(path, vector, limit)` loads `sqlite-vec` on its read-only connection and runs:

```sql
SELECT c.chunk_id, ..., vec_distance_cosine(v.embedding, ?) AS distance
FROM chunk_vectors AS v JOIN chunks AS c ON c.id = v.id
ORDER BY distance, c.chunk_id
LIMIT ?
```

The score is `1 - distance`.

The SQL stays in the one module that owns the index's schema, as its docstring requires. Its
docstring becomes "the index" rather than "the keyword index". Renaming the module would touch every
import and the docs for no change in behavior. If the name grows misleading, that can be its own
change.

*Why a scan, not a `vec0` KNN table?* `vec0`'s `k` cut doesn't promise the chunk-ID tie-break, and
the spec requires the first 5 of a 20-deep retrieval to equal a 5-deep one. A scan over 5,261 vectors
of 768 floats is exact and ordered. The task that measures it requires a median under 100 ms. If it
misses that, `vec0` with `k` raised to the depth and re-sorted is the fallback.

Loading the extension needs `sqlite3.Connection.enable_load_extension`. A Python without it raises
`IndexUnavailableError` (or `IndexBuildError` when building), saying that this Python's `sqlite3`
can't load extensions. Keyword search never loads the extension.

An index with no `chunk_vectors` table, or no `embedding_dimensions` in its metadata, raises
`IndexUnavailableError` telling the user to run `rfc-ingest` again. This check happens before Ollama
is called.

### 4. Ingestion checks Ollama first, then embeds after chunking

The order is:

1. Validate the configuration.
2. Get the model's details. A missing model or an unreachable Ollama fails here, before any download.
3. Fail with `ConfigError` if `embedding_model.max_tokens` is greater than the context Ollama
   reports, naming both.
4. Download and chunk.
5. Embed in batches of 32 with `num_ctx = max_tokens`.
6. Write the index.

A batch that fails is retried one text at a time, as the spike did, so that a chunk too long to embed
fails with `IngestError` naming the chunk and the model. Progress is logged at INFO every batch. A
chunk is embedded as `document_prefix + heading_line + "\n" + text`. That is exactly the spike's
`chunk_text` for the chosen variant, and a task checks that the two match on real chunks.

`ingest.toml` gains, under `[embedding_model]`:

- `base_url` and `timeout_seconds`, with `OLLAMA_BASE_URL` over the address
- `document_prefix` and `query_prefix`, either of which may be empty

`load_config` validates them as `load_query_config` does.

### 5. `retrieve` takes the embedding service

The signature becomes `retrieve(index_path, question, limit, service)`, and `METHOD` becomes
`"vector"`. A blank question returns `[]` before reading anything.

- `query()` builds the service from its `QueryConfig`.
- `score_retrieval.py` gains `--config-dir` and builds the service from `query.toml`. It reads only
  the address and timeout, so a missing answer model doesn't matter.
- `score_answers.py` already loads the configuration and passes the service on.

`retrieval_ms` in a query's timings now includes embedding the question, and the docs say so.

### 6. `rfc-search` moves to its own module, `rfc_qa.retrieval.search_command`

The `rfc-search` entry point becomes `rfc_qa.retrieval.search_command:main`, with `--method
{vector,keyword}` (default `vector`) and `--config-dir`. `--method keyword` calls
`keyword_index.search` and never reads the configuration or calls Ollama. Output and exit statuses are
as before. `keyword_index` loses its `main`, and the packaging test's entry-point table changes with
it.

*Why not `retriever:main`, as first planned?* The command reads `query.toml` with
`rfc_qa.query.load_query_config`, and `rfc_qa.query` imports `retriever`, so the command in
`retriever` would be a circular import.

### 7. Fake embeddings for tests: a hashed bag of words

`tests/fake_ollama.py` turns a text into a 64-dimension vector: each lowercased `\w+` token adds 1 at
`sha256(token) mod 64`, and the result is normalized. It answers `/api/tags` (digest `fake`),
`/api/show` (context 2048) and `/api/embed` (with `prompt_eval_count` from a word count). Texts that
share words come out similar, so ranking tests can still be written about which chunk should come
first.

- A conftest fixture, `fake_ollama`, patches `rfc_qa.embedding._get_json` and `_post_json` with it.
  It can be told to fail, to time out, or to report another digest.
- The install test runs the same fake as a small `http.server` on a free port, because it runs the
  installed commands in subprocesses, with `OLLAMA_BASE_URL` pointed at it. The server answers
  `/api/chat` with 404, so `rfc-query` still fails at the answer model. The test's assertion changes
  from "Can't reach Ollama" to Ollama's HTTP error.

## Risks / Trade-offs

- [Ingestion now needs Ollama, and embedding the corpus takes about a minute on a GPU and longer on
  a CPU] → It checks Ollama before downloading, says how to fix a problem, and logs its progress. The README's quick start pulls `nomic-embed-text` alongside `llama3.2`.
- [Vector search returns passages for every question, including out-of-corpus ones, where keyword
  search could return none] → This may lower abstention, which was 1 of 7 at v0.3.0. Answer scoring
  in this change measures it, and step 4 works on abstention.
- [Answer correctness isn't measured in this change] → Retrieval, citation and abstention scores are.
  Correctness waits for the hybrid change's carried-over hand grades, as planned for step 3.
- [`sqlite-vec` is at 0.1.x] → It's pinned. The fallback is NumPy over the same BLOB column, which
  keeps the index format.
- [float32 rounding in `vec_distance_cosine` may differ from the spike's Python dot product] → A tie
  within rounding could swap two ranks. The task that reproduces the spike's scores reports any
  question whose rank differs and why.
- [A per-query `/api/tags` call] → It's local and small. It's logged at DEBUG with its time, so it
  can be revisited if it shows up in `retrieval_ms`.

## Migration Plan

Users pull `nomic-embed-text` and run `rfc-ingest` again. An old index gives a one-line error saying
exactly that. A custom `ingest.toml` needs the four new values, and the error names the first one
missing. To roll back, revert the change and run `rfc-ingest` again. The old code ignores the
`chunk_vectors` table, but rebuilding keeps the index clean.
