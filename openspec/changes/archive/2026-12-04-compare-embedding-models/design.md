# Design

## Context

The index is one SQLite file with a `chunks` table and an FTS5 table. All SQL stays in
`rfc_qa/retrieval/keyword_index.py`, behind `build_index` and `search`, and read-only helpers such as
`read_section_texts` have been added for evaluation before. It holds 5,261 chunks from 59 RFCs, each
at most 1,760 characters. The longest is 1,074 tokens by the `nomic-embed-text` tokenizer. The index
metadata already records `embedding_model.name` and `max_tokens` (2048), though nothing embeds yet.

`scripts/score_retrieval.py` owns the golden set and the scoring. `score_question` takes a list of
`SearchResult`, each holding a `Chunk`, and `summarize` and the report functions total the scores.
`scripts/score_answers.py` already calls Ollama with `requests`, reads model digests from
`/api/tags`, and records repository-relative paths with `recorded_path`.

Ollama is local, with an RTX 4090 (24 GB). `nomic-embed-text` reports a context length of 2048 and
768 dimensions. Ollama's `/api/embed` takes a list of inputs and a `truncate` flag. With
`truncate: false`, an input longer than the context is an error instead of being cut short.

## Goals / Non-Goals

**Goals:**

- Choose the embedding model and the vector store by measurement on this corpus and golden set,
  with the rule for choosing fixed before the numbers are seen.
- Score embeddings exactly as keyword search is scored, so the numbers compare with the v0.3.0
  baseline.
- Leave a script that measures a future candidate the same way.

**Non-Goals:**

- **Changing ingestion, the index format or `query()`.** That's the third change of step 3.
- **Tuning hybrid search.** The fusion here uses fixed settings, only to show how well each model
  complements keyword search. The hybrid change chooses its own settings.
- **Changing chunk size.** It stays at 1,100 tokens so that only the retrieval method changes.
- **Approximate nearest-neighbour indexes.** Exact search over 5,261 vectors is fast enough.
- **Answer scoring.** Answers don't change in this change.

## Decisions

- **One script over many models, not a new mode of `score_retrieval.py`**: The comparison needs
  Ollama, a vector cache and several result sets per run. `score_retrieval.py` stays the plain,
  model-free check its spec describes. The new script imports its golden set loading, label check,
  `score_question` and `summarize`, so a rank means the same thing in both. The report adds a
  side-by-side table of the totals: keyword search, then each model, then each hybrid.

- **Vector results as `SearchResult`**: Ranking by cosine similarity returns `SearchResult(chunk,
  similarity)`, so the scoring code takes vector, keyword and hybrid results alike. Questions and
  chunks are embedded, normalized to unit length, and ranked by dot product with a tie broken by
  chunk ID, as keyword search breaks ties.

- **Plain Python for similarity**: 33 questions × 5,261 chunks × up to 1,024 dimensions is about
  180 million multiply-adds per model, a few seconds with `sum(map(operator.mul, ...))`. NumPy would
  be faster, but it would be a dependency added only for a spike, before the store decision this
  change makes.

- **A read-only `read_chunks(path)` in `keyword_index.py`**: It returns every chunk as a `Chunk`, in
  index order. SQL stays in the one module, as for `read_section_texts`.

- **What's embedded for a chunk**: the section heading line (`RFC 9110 section 15.5.1: 404 Not
  Found`) followed by the chunk text, because keyword search gives section titles extra weight and
  a chunk in the middle of a section otherwise loses its subject. A `nomic-embed-text` variant
  without the heading measures that choice.

- **Task prefixes from each model card**:

  | Model | Chunk | Question |
  | --- | --- | --- |
  | `nomic-embed-text` | `search_document: ` | `search_query: ` |
  | `embeddinggemma` | `title: none \| text: ` | `task: search result \| query: ` |
  | `qwen3-embedding:0.6b` | none | `Instruct: Given a question, retrieve RFC passages that answer it\nQuery: ` |
  | `bge-m3` | none | none |

  A model and its prefixes form a named variant, such as `nomic-embed-text` and
  `nomic-embed-text/no-prefix`. The variants are a table in the script, not command-line options, so
  the committed output names exactly what ran. A model that isn't in the table runs with no
  prefixes, and the output says so.

- **Candidates**: models in Ollama's library with a context of at least 2,048 tokens and a size that
  fits easily beside llama3.2. `mxbai-embed-large`, `all-minilm` and `snowflake-arctic-embed` (v1)
  are left out because their 512-token context is shorter than the longest chunk. Each model's
  context is confirmed with `ollama show` after pulling, and the owner approves each pull.

- **Fusion fixed at k = 60 over the top 20 of each list**: k = 60 is the value from the original
  reciprocal rank fusion paper and the usual default. Fusing only the top 20 keeps the hybrid
  inside the depth that scoring looks at.

- **A vector cache keyed by index and model**: Each variant's chunk vectors are kept in
  `<data dir>/eval-runs/embeddings/` as a binary array of 32-bit floats with a small JSON header. The
  header holds the model digest, prefixes, heading rule, and the SHA-256 of the index file. A
  mismatch on any of them means the vectors are embedded again. Questions are always embedded
  fresh, because there are only 33.

- **Batches of 32 inputs per `/api/embed` call**, with the configured query timeout. On an error,
  the batch is retried one input at a time to name the chunk that failed.

- **The output is committed as text**: The run prints its report, and the final comparison is saved
  to `eval/experiments/compare-embeddings-<date>.txt`. It's a record of a decision, not a baseline,
  so it doesn't go under `eval/baselines/`.

- **The rule for choosing, fixed now**:
  - **Model:** the deciding score is the hybrid's hit@5. Keep `nomic-embed-text` unless another
    model's hybrid beats it by at least 3 questions (about 0.09) and its own hit@5 is no worse.
    Among models within 2 questions of the best, prefer the smaller and faster one. A gap of 1 or
    2 questions is within noise for 33 questions.
  - **Prefixes and heading:** keep them unless removing one raises the hybrid's hit@5 by at least 3
    questions.
  - **Store:** choose the one that keeps the index a single file, built atomically as it is now, and
    adds the fewest packages, provided a top-20 query takes under 100 ms. If none qualifies, take
    the fastest that adds no service to run.

- **The store comparison is manual and recorded**: In a scratch virtual environment, install each of
  `sqlite-vec`, NumPy and Chroma, load the chosen model's 5,261 vectors, and measure install size
  and package count, build time, file size, and the median time of 33 top-20 queries. It confirms
  each gives the same top 20 as the script's exact search. This is a one-off measurement for a
  decision, so it isn't a committed tool.

## Risks / Trade-offs

- [Choosing on the same 33 questions that will later judge the result fits the choice to them] →
  The 3-question margin and the default to the installed model limit that, and the golden set
  stays unchanged.
- [A model name or tag in Ollama's library differs from the plan] → The owner approves each pull by
  its exact name, and the output records the digest.
- [Ollama silently truncates despite `truncate: false`] → Each response's token count is checked
  against the model's context length, and a chunk at the limit is tested on purpose.
- [The heading and prefix choices interact with the model] → Only `nomic-embed-text` gets the
  no-heading and no-prefix variants. If the choice changes model, the same two variants are run for
  the new one.
- [Plain-Python similarity is too slow for a larger model] → bge-m3 at 1,024 dimensions is the
  largest candidate, and it's still seconds per model. If it's slower, questions can be scored in
  one pass over the chunks.
- [The cache is reused with a stale index] → The cache header holds the index file's SHA-256, so any
  rebuild invalidates it.

## Migration Plan

Nothing to migrate. The change adds a script, its tests, a read-only index function and documents.
To roll back, revert the pull request and delete `eval-runs/embeddings/` from the data directory.
The pulled models can be removed with `ollama rm`.

## Results

Measured on 2026-12-03 against the current index (5,261 chunks) and the golden set's 33 answerable
questions. The full output is in `eval/experiments/compare-embeddings-2026-12-03.txt`.
Keyword search's totals in it match the v0.3.0 baseline, and no text was rejected. The longest chunk
each model was given was at most 1,089 tokens, against a context of at least 2,048.

### Models

| Ranking | hit@1 | hit@5 | MRR | Trap rate | Keyword misses found (top 20, top 5) |
| --- | --- | --- | --- | --- | --- |
| keyword | 6/33 | 17/33 | 0.30 | 3/9 | - |
| `nomic-embed-text` | 11/33 | 22/33 | 0.47 | 1/9 | 5/9, 3/9 |
| `nomic-embed-text/no-prefix` | 10/33 | 20/33 | 0.43 | 3/9 | 5/9, 3/9 |
| `nomic-embed-text/no-heading` | 8/33 | 17/33 | 0.37 | 1/9 | 5/9, 2/9 |
| `embeddinggemma` | 11/33 | 22/33 | 0.49 | 5/9 | 7/9, 4/9 |
| `qwen3-embedding:0.6b` | 4/33 | 19/33 | 0.33 | 6/9 | 7/9, 3/9 |
| `bge-m3` | 11/33 | 20/33 | 0.47 | 4/9 | 7/9, 3/9 |
| `nomic-embed-text` + keyword | 11/33 | 20/33 | 0.50 | 2/9 | 5/9, 1/9 |
| `nomic-embed-text/no-prefix` + keyword | 9/33 | 20/33 | 0.43 | 3/9 | 4/9, 0/9 |
| `nomic-embed-text/no-heading` + keyword | 9/33 | 19/33 | 0.41 | 1/9 | 3/9, 1/9 |
| `embeddinggemma` + keyword | 13/33 | 22/33 | 0.54 | 2/9 | 6/9, 2/9 |
| `qwen3-embedding:0.6b` + keyword | 9/33 | 20/33 | 0.41 | 4/9 | 4/9, 1/9 |
| `bge-m3` + keyword | 11/33 | 20/33 | 0.46 | 5/9 | 6/9, 2/9 |

Sizes and embedding times for the 5,261 chunks on the RTX 4090: `nomic-embed-text` 274 MB, about
55 s; `embeddinggemma` 622 MB, 89 s; `qwen3-embedding:0.6b` 639 MB, 90 s; `bge-m3` 1,158 MB, 96 s.

### Stores

Each was installed in its own Python 3.14.4 virtual environment outside the repository, loaded with
the `nomic-embed-text` chunk vectors, and queried with the 33 questions.

| Store | Python 3.14 | Packages added | Installed size | Build | File size | Median top-20 query | Same top 20 as the script |
| --- | --- | --- | --- | --- | --- | --- | --- |
| NumPy | yes | 1 | 65 MB | 0.11 s | 16.2 MB, a separate `.npy` file | 0.44 ms | 33/33 |
| `sqlite-vec` 0.1.9 | yes | 1 | 0.2 MB | 0.43 s | 19.1 MB, in one SQLite file built by atomic replace | 7.1 ms | 33/33 |
| Chroma | yes | 84 | 483 MB | 1.11 s | 21.5 MB, a directory | 1.8 ms | 30/33 (its HNSW index is approximate) |

### Choice

- **Model: `nomic-embed-text`.** On the deciding score, the hybrid's hit@5, the best is
  `embeddinggemma` at 22/33. That is only 2 questions above `nomic-embed-text` at 20/33, short of the
  3-question margin, so the installed model stays. It is also the smallest and fastest of the models
  within 2 questions of the best.
- **Variant: `nomic-embed-text`, with its task prefixes and the heading line.** Removing the prefixes
  leaves the hybrid's hit@5 at 20/33, and removing the heading lowers it to 19/33. Neither raises it
  by 3, so both stay. Because the model didn't change, no further variants were run.
- **Store: `sqlite-vec`.** It keeps the vectors in the index's single SQLite file, built by the same
  atomic replace, adds one package of 0.2 MB, and answers a top-20 query in 7 ms, far under 100 ms.
  NumPy also adds one package, but as measured it needs a second file beside the index. Chroma adds
  84 packages and a directory, and it's approximate.

### Notes for the next changes

- With fusion fixed at k = 60 over each list's top 20, the hybrid's hit@5 is lower than
  `nomic-embed-text` alone (20/33 against 22/33), though its MRR is higher (0.50 against 0.47). The
  hybrid change tunes its own settings and should measure against the model alone as well as against
  keyword search.
- `embeddinggemma`'s hybrid leads on hit@1 (13/33) and MRR (0.54). With a larger golden set it may
  clear the margin, and the script can measure it again.
- `sqlite-vec` is at version 0.1.9, before 1.0. Loading it needs a Python whose `sqlite3` module
  allows extensions. NumPy with the vectors in a BLOB column of the index would also keep one file,
  and it's the fallback if either becomes a problem.
