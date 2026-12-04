# Proposal

## Why

Keyword search misses 9 of the 33 answerable golden questions in its first 20 results, because those
questions use different words from the sections that answer them. The embedding comparison measured
`nomic-embed-text` alone at hit@5 22/33, against 17/33 for keyword search, and chose `sqlite-vec`
to keep the vectors in the index. This change, step 3's third, builds that into the product: the
index holds a vector for each chunk, and queries rank passages by meaning rather than by shared words.

## What Changes

- **`rfc-ingest` embeds every chunk** with `nomic-embed-text` through Ollama, and stores the vectors
  in `index.db` with `sqlite-vec`. **BREAKING:** ingestion now needs Ollama running with the embedding
  model pulled. Without Ollama it fails with a message saying how to fix it, and it leaves any
  existing index unchanged.
- **Each chunk is embedded whole.** Ingestion asks Ollama not to truncate, checks the configured token
  limit against the context Ollama reports for the model, and fails, naming the chunk, if a chunk
  doesn't fit.
- **The ingestion configuration** gains the Ollama address and timeout, and the task prefixes for
  documents and questions. `OLLAMA_BASE_URL` replaces the address when set, as it does for queries.
  **BREAKING:** a custom `ingest.toml` without these values is rejected.
- **The index records how its vectors were made:** the model's digest, the vectors' dimensions, and
  both prefixes. A query embeds its question with the model and prefix recorded in the index, so the
  two always match.
- **Passage retrieval ranks by vector similarity.** `query()`, retrieval scoring and answer scoring
  all use it, and its method name becomes `vector`. It returns the nearest chunks for any question
  that isn't blank, so a question with no matching words still gets passages. **BREAKING:** an index
  built before this change has no vectors, and a query against it fails, telling the user to run
  `rfc-ingest` again.
- **Retrieval scoring needs Ollama** to embed each question, but not the answer model.
- **`rfc-search` shows what a query would retrieve**, so it uses vector search by default. A
  `--method keyword` flag keeps the keyword search, which needs no Ollama. Keyword search itself stays
  in the index for the hybrid change.
- **Tests and CI use fake embeddings**, so they never need Ollama. The install test serves the
  embedding calls from a small fake Ollama.
- **The scores are compared with the v0.3.0 baseline**: retrieval scores, and the citation and
  abstention scores from answer scoring. Answer correctness isn't measured again until the hybrid
  change carries the hand grades over.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rfc-ingestion`: ingestion embeds every chunk whole and stores the vectors in the index. The
  configuration and the index's recorded settings include the embedding service and prefixes.
- `passage-retrieval`: retrieval ranks chunks by vector similarity to the question, and the method
  is named `vector`.
- `retrieval-evaluation`: retrieval scoring needs Ollama for the embedding model, but no answer model.
- `answer-evaluation`: a run file records the retrieval method as `vector`.
- `project-packaging`: `rfc-search` searches as a query retrieves, and can search by keyword instead.

## Impact

- **Code:**
  - `src/rfc_qa/ingestion/ingest.py` and `src/rfc_qa/retrieval/keyword_index.py`
  - `src/rfc_qa/retrieval/retriever.py`
  - a new module for embedding through Ollama
  - `src/rfc_qa/query.py`, `scripts/score_retrieval.py` and `scripts/score_answers.py`
  - the packaged `ingest.toml` and `query.toml`
- **Dependencies:** `sqlite-vec` is added, pinned in `requirements.txt`. It needs a Python whose
  `sqlite3` module can load extensions. The local Python 3.12 and 3.14 builds can, and the CI test
  runs on both versions check it.
- **Users:** after upgrading, `ollama pull nomic-embed-text` and `rfc-ingest` again. Rebuilding the
  corpus takes about a minute on a GPU.
- **Documentation:**
  - the README's quick start
  - `docs/usage.md`, `docs/configuration.md` and `docs/evaluation.md`
  - `CHANGELOG.md`
  - `ARCHITECTURE.md` is regenerated at the next release. The key decision that ingestion doesn't
    need Ollama is reversed then.
