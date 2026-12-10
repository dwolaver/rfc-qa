# Proposal

## Why

Chunk size has been on the roadmap's "decisions for later" list since step 1. It was kept until the
golden set was large enough to tell a change in size from noise. Changes 1 to 4 of step 4 have now
grown the set to 80 answerable questions, fixed an exact test, and moved the index to
`embeddinggemma`, so the size can be chosen. It comes before the cloud model is chosen, because the
size sets how long each prompt is. On a small CPU model that sets how long an answer takes; on a
hosted API, how much it costs. Abstention also depends on what the passages hold.

A measurement for this change found that the limits around chunk size are recorded wrongly.

- **The longest chunk is 1,166 `embeddinggemma` tokens, not the documented 576.** It is in RFC
  7541's Huffman code table (Appendix B). The comparison script only probes the chunks it estimates
  are longest, and its estimate counts a run of digits as one word, while `embeddinggemma` splits
  digits one by one. 1,166 is still well within 2,048, so nothing broke.
- **One `chars_per_token` serves two tokenizers.** It converts the chunk size to embedding tokens,
  for the model's 2,048-token limit, and the query budget reuses the resulting `target_chunk_tokens`
  as the answer model's tokens per passage. Measured honestly for `embeddinggemma`, the ratio is
  about 1.4. At that ratio, the budget would count a 2,640-character chunk as about 1,886 tokens and
  refuse it (5 × 1,886 + 1,024 = 10,454, over `num_ctx` 8,192), though `llama3.2` needs about 1,200.

## What Changes

- **Five chunk sizes are compared, each as its own index built by `rfc-ingest` with
  `embeddinggemma/title`.** Each role is fixed in advance:

  | Size (characters) | Chunks | Role |
  |---|---|---|
  | 1,760 | 5,261 | current |
  | 880 | 9,232 | tested 1st |
  | 2,640 | 4,183 | tested 2nd |
  | 1,320 | 6,526 | information |
  | 2,200 | 4,577 | information |

  - **The test:** an exact one-sided sign test on hit@5 gains and losses against 1,760 characters,
    α = 0.05. The two tested sizes are tested in the order above, stopping at the first failure. The
    rule, and the review triggers on MRR and trap rate, are the same as in
    `compare-more-embeddings` (#51).
  - **The information sizes** show the shape of the curve but can't be chosen on these questions.
  - **If both tested sizes pass,** the one with the higher hit@5 is chosen. A tie goes to the first
    in the sequence.
- **A `llama3.2` answer run for 1,760 characters and the two tested sizes, as a guardrail the owner
  reviews.**
  - **It isn't a second test.** A passing size whose answers cite an expected section for fewer
    questions, decline fewer out-of-corpus questions, or cite more stale RFCs is marked for review.
    The owner then decides whether to switch.
  - **For information,** the run also records each size's median prompt tokens, for the cloud model
    choice.
- **A new script, `scripts/compare_chunk_sizes.py`,** scores the indexes as queries retrieve, with
  vector search and status-aware ranking, and runs the test.
  - It checks that the indexes differ only in chunk size.
  - It shares the sign test, the fixed sequence and the review triggers with
    `compare_embeddings.py`, moved into a module both scripts use.
- **A new script, `scripts/count_tokens.py`,** counts every chunk of an index in the embedding
  model's tokens and in the answer model's tokens. Each chunk is counted as it's sent: the embedding
  model's document prompt, and the passage as the answer prompt shows it.
- **The comparison script's longest-chunk probe counts digits one by one.** On the current index,
  that probe finds the 1,166-token chunk.
- **The chunk size is set in characters, and each model has its own ratio.**
  - **BREAKING** for a custom `ingest.toml`: `target_chunk_tokens` is replaced by `max_chunk_chars`.
    A file that still sets `target_chunk_tokens` fails with a `ConfigError` that names the
    replacement.
  - `chars_per_token` stays in `ingest.toml`, re-measured for `embeddinggemma`. Ingestion checks that
    `max_chunk_chars / chars_per_token` fits `embedding_model.max_tokens`.
  - **BREAKING** for a custom `query.toml`: a new required `llm.chars_per_token`, measured for
    `llama3.2`. The budget check counts each passage as `ceil(max_chunk_chars / llm.chars_per_token)`
    tokens, where `max_chunk_chars` comes from the index.
  - An index built before this change keeps working, because every index records
    `max_chunk_chars`.
- **The packaged configuration switches to the chosen size,** and the index is rebuilt. If neither
  tested size passes, the size stays 1,760 characters and only the settings' form and ratios change,
  so the chunks stay the same.
- **Docs.**
  - The roadmap makes chunk size step 4's change 5, and moves the cloud model, abstention and
    release to 6, 7 and 8. It removes chunk size from "decisions for later" and adds overlap and
    section merging there.
  - The wrong 576-token figure is corrected everywhere it appears.
  - The configuration guide, evaluation guide, `CHANGELOG.md` and ARCHITECTURE.md are updated.

Not in this change:

- **Overlap between chunks.**
- **Section merging,** that is, collapsing several chunks of one section in the top 5.
- **Retuning the hybrid method,** since vector search stays the default.
- **`retrieval.limit` and `num_ctx`.** The comparison holds them at 5 and 8,192.
- **Splitting at other boundaries,** such as sentences.

Each of the first two is left for a future investigation.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rfc-ingestion`: the chunk size is set in characters, and the ratio checks it against the
  embedding model's token limit. The index records the size and the ratio, but no token target.
- `answer-generation`: the configuration includes the answer model's characters-per-token ratio. The
  budget check counts each passage from the index's maximum chunk size and that ratio.
- `retrieval-evaluation`:
  - A new comparison of chunk sizes across indexes that differ only in chunk size, with fixed roles
    and the same sequence test.
  - A token count of every chunk for both models.
  - The embedding comparison's longest-chunk probe finds dense numeric chunks.

## Impact

- **Code:**
  - `src/rfc_qa/ingestion/ingest.py`, `src/rfc_qa/query.py`, and
    `src/rfc_qa/generation/answer_generator.py` (the passage text, shared with the token count).
  - The packaged `ingest.toml` and `query.toml`.
  - `scripts/compare_embeddings.py`, plus a new shared test module and the two new scripts.
  - Tests in `tests/ingestion/`, `tests/`, `tests/scripts/`, and the install test's configuration.
- **Interfaces:**
  - A renamed `ingest.toml` field and a new `query.toml` field, both breaking for custom files.
  - New indexes no longer record `target_chunk_tokens`. Nothing reads it after this change.
- **Data:**
  - Five experiment indexes, in `chunk-sizes/<size>/` in the data directory, each with its own copy
    of the downloaded RFCs, about 32 MB per index.
  - If a size passes, a rebuild of the main index. The current index is copied aside first.
- **Dependencies:** no new packages and no new Ollama models.
- **Evaluation:** new runs in `eval/experiments/` for the comparison, the token counts and the three
  answer runs, and a section in `docs/evaluation.md`.
- **Run time:** about 2 minutes of embedding per index, plus 20 to 45 minutes to count tokens, plus
  three answer runs.
