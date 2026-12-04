# Proposal

## Why

The v0.3.0 baseline shows that keyword search misses badly. It finds an expected section in the top
5 for only 17 of 33 answerable questions, and for 9 of them there's none in the top 20. Re-ranking
can't recover a miss that big. Search that matches meaning can, and that's the reason roadmap step 3
adds embeddings. The embedding model was chosen as `nomic-embed-text` when ingestion was built, before
anything could measure it. The vector store is an open question in the ingestion design. Both choices
are hard to change once the index format depends on them, so this change measures them first.

This is the first of step 3's changes. The next one gives `query()` and both scoring scripts a shared
retrieval entry point. Embeddings at ingestion, hybrid search, status-aware ranking, and a release
with its baseline come after that.

## What Changes

- **A comparison script:** a new script, `scripts/compare_embeddings.py`, takes one or more Ollama
  embedding models.
  - It embeds every chunk in the index and every answerable golden question with each model. It
    passes `truncate: false`, so a text the model can't take whole fails loudly.
  - It ranks chunks by cosine similarity, and scores the top 20 for each question the way
    `score_retrieval.py` does: hit@1, hit@5, MRR, trap rate, and hit@1 and hit@5 for each kind.
  - It also reports a hybrid result: the vector ranking fused with keyword search by reciprocal rank
    fusion. The product will use a hybrid, so this is the score that decides.
  - It reports how many of the questions that keyword search doesn't find in the top 20 each model
    does find.
  - It caches the chunk vectors in the data directory, so a rerun doesn't embed the corpus again.
  - It never changes the index.
- **Measured candidates:**
  - `nomic-embed-text` is already installed.
  - The candidates are `embeddinggemma`, `qwen3-embedding:0.6b` and `bge-m3`, each with the task
    prefixes its model card asks for.
  - `nomic-embed-text` is also run without its prefixes, and without section headings, to show what
    each one contributes.
  - Models whose context is shorter than the longest chunk (1,074 tokens) aren't candidates.
  - The repository owner approves each model before it's pulled.
- **A vector store comparison:** `sqlite-vec`, NumPy and Chroma are compared on Python 3.14 support,
  added packages and size, build time, file size, and query time for the top 20 on this corpus.
  This happens in a scratch environment, and none of them becomes a dependency in this change.
- **The decision is recorded:**
  - The design records the results and the choice of model and store, with the rule for choosing
    written down before measuring.
  - The comparison's output is committed under `eval/experiments/`.
  - The roadmap gets the step 3 plan, and its open question on chunk size is updated.

## Capabilities

### New Capabilities

None. Comparing retrieval methods on the golden set belongs to retrieval evaluation.

### Modified Capabilities

- `retrieval-evaluation`: compares embedding models, and their hybrid with keyword search, on the
  golden set, with the same scores and totals as retrieval scoring.

## Impact

- **Code:**
  - New `scripts/compare_embeddings.py` and its tests. The tests replace the Ollama calls with fake
    vectors, so they run in CI.
  - The library (`rfc_qa`) gains one read-only index function that returns every chunk, as
    `read_section_texts` was added for key facts. Nothing else in it changes.
  - `rfc-ingest`, `rfc-search` and `rfc-query` behave exactly as they did.
- **Dependencies:** none are added. The script calls Ollama through `requests` and computes
  similarity in plain Python.
- **Running it:**
  - The script runs locally through Ollama and never in CI.
  - Pulling the three candidates takes about 2.5 GB.
  - Embedding the 5,261 chunks takes a few minutes per model on the local GPU.
- **Data:** a new `eval/experiments/` folder holds the comparison's output. The vector cache stays in
  the data directory, which isn't committed.
- **Documentation:** `docs/roadmap.md`, `docs/evaluation.md` (how to run the comparison) and
  `CHANGELOG.md`.
