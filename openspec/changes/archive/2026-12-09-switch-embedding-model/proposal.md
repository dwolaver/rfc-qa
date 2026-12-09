# Proposal

## Why

Change `compare-more-embeddings` (#51) tested `embeddinggemma` against `nomic-embed-text`, with
each chunk's heading in the title field of its document prompt. The candidate passed the fixed test:
it found 8 questions in the first 5 that `nomic-embed-text` misses and lost 1 (p = 0.020). Its
hit@5 is 60/80 against 53/80, and its MRR 0.52 against 0.48. The owner accepted its one extra
stale-citation trap (2/16 against 1/16).

Ingestion can't build that index today. It always embeds the heading as a line before the chunk's
text, after a document prefix, so it can't put the heading in the title field. This change lets it,
switches the packaged configuration to the measured setting, and rebuilds the index. It comes before
the cloud model is chosen, because one Ollama serves both models.

## What Changes

- **A new `embedding_model.heading` setting in `ingest.toml`:**
  - `line` embeds the heading as a line before the chunk's text, as today.
  - `title` embeds `title: <heading> | text: <text>`, the document prompt from `embeddinggemma`'s
    model card.

  Either way the document prefix comes first. The index records the setting with the prefixes.
  **BREAKING** for a custom `ingest.toml`: a file without `heading` fails with `ConfigError`, as
  for the other required values.
- **The packaged `ingest.toml` switches to `embeddinggemma`.** It sets an empty document prefix, the
  question prefix `task: search result | query: ` and `heading = "title"`, all as compared.
  `max_tokens` stays 2048, the context Ollama reports for `embeddinggemma`. **BREAKING** for
  installs: `rfc-ingest` now needs `ollama pull embeddinggemma`. An index built with
  `nomic-embed-text` keeps working until it's rebuilt, because a query embeds with the model its
  index records.
- **Chunking doesn't change.** `chars_per_token` and `target_chunk_tokens` stay as they are, so
  every chunk is byte for byte one the comparison measured. Chunk size is a separate, later change.
- **The index is rebuilt and checked.**
  - Retrieval scoring on the rebuilt index must match the comparison's `embeddinggemma/title+status`
    ranks question for question: hit@5 60/80, MRR 0.52, trap rate 2/16, stale exposure 0/16.
  - One `llama3.2` answer run records citations and abstention for information, against the v0.4.0
    rescore.
  - Answer correctness waits for the step 4 release baseline, which is hand-graded once the cloud
    model is chosen.
- **The comparison script measures against the new choice.**
  - `embeddinggemma/title` becomes its current variant.
  - `nomic-embed-text` and the three candidates tested in #51 become information only. They can't
    be retested on the same 80 questions.
- **Docs.**
  - The README, usage guide, evaluation guide and `CHANGELOG.md` are updated.
  - In the roadmap, this becomes step 4's change 4, and the cloud model, abstention and release
    move to 5, 6 and 7.
  - In ARCHITECTURE.md, the configuration table and the three key decisions this change touches
    are updated, set to Review needed for the owner.

Not in this change:
- chunk size;
- retuning the hybrid method's settings (k = 10, vector weight 2, chosen with `nomic-embed-text`),
  since vector search stays the default;
- a hand-graded baseline;
- removing `nomic-embed-text` from Ollama, because the earlier baselines' rerun steps still need it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rfc-ingestion`: the text embedded for a chunk follows the new heading setting. Its configuration
  requires the setting, and the index records it.

## Impact

- **Code:**
  - `src/rfc_qa/embedding.py`: the document text for each heading setting.
  - `src/rfc_qa/ingestion/ingest.py`: the setting, its check and the metadata.
  - `src/rfc_qa/config/ingest.toml`.
  - `scripts/compare_embeddings.py`: roles only.
  - Tests in `tests/ingestion/`, `tests/retrieval/` and `tests/scripts/`.
- **Interfaces:** a new required `ingest.toml` field, and a new `embedding_heading` metadata key in
  the index. Retrieval reads only the model, digest, dimensions, token limit and question prefix, as
  today, so it needs no change.
- **Data:** a full re-ingestion of the 59-RFC corpus into the data directory. The current index is
  copied aside first, so it can be restored.
- **Dependencies:** no new packages. `embeddinggemma` is already installed (digest `85462619ee72`)
  from the comparison, so this change needs no new pull.
- **Evaluation:** a new retrieval run and answer run in `eval/experiments/`, and a section in
  `docs/evaluation.md`. The v0.4.0 baseline and its rescore stay as recorded.
