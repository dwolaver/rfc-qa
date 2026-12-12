# Design

## Context

See proposal.md for why. The current state that shapes the approach:

- **Chunking.** `ingest.toml` sets `target_chunk_tokens = 1100` and `chars_per_token = 1.6`.
  `IngestConfig.max_chunk_chars` is `int(1100 × 1.6)` = 1,760. The chunker packs a section's
  paragraphs, then lines, greedily up to that many characters. A section that fits stays whole.
- **What the index records.** It holds `target_chunk_tokens`, `chars_per_token` and
  `max_chunk_chars`, among other settings. Every index since v0.1.0 records `max_chunk_chars`.
- **The query budget.** `query._budget_error` requires
  `retrieval.limit × target_chunk_tokens + 512 + max_answer_tokens ≤ num_ctx`, with
  `target_chunk_tokens` read from the index. After the call, a `prompt_eval_count` at `num_ctx`
  fails the query, as a backstop.
- **Passages in the prompt.** `answer_generator.build_messages` sends each passage as
  `Passage P<n> (RFC <n> section <s>: <title>):` followed by the chunk's text.
- **The embedding comparison** (`scripts/compare_embeddings.py`):
  - It compares models on one index's chunks, ranking them in memory with its own vectors.
  - Its sign test, fixed sequence, gap rule and review triggers are module functions. `in_sequence`
    reads the module's `VARIANTS` table.
  - `longest_chunk_tokens` probes the 32 chunks with the most `estimated_tokens`, which counts
    `\w+` runs and punctuation marks.
- **Scoring.** `scripts/score_retrieval.py` scores one index as queries retrieve. A hit is any
  chunk of an expected section, so the golden set's labels hold at every chunk size.
- **Answer runs.** `scripts/score_answers.py` runs every golden question through `query()` and
  records each response, including `timings.prompt_tokens`, in a JSON Lines file. `llama3.2` runs at
  temperature 0.
- **Measured on the current index** (5,261 chunks, every chunk counted):

  | | Most tokens in one chunk | `max_chunk_chars` ÷ that |
  |---|---|---|
  | `embeddinggemma` (title prompt) | 1,166 (`rfc7541-sB-p9`) | 1.51 |
  | `llama3.2` (chunk text) | 797 (`rfc5280-sC.3-p2`) | 2.21 |

- **Re-chunking at each size** (no embedding) gives 9,232, 6,526, 5,261, 4,577 and 4,183 chunks,
  and 2,021, 1,516, 1,109, 813 and 603 split sections. Re-chunking at 1,760 reproduces the index
  exactly.

## Goals / Non-Goals

**Goals:**

- Compare the indexes that queries would actually use, retrieved by the code that serves them.
- Settle the token limits from counts of every chunk, for each model, at every size compared.
- Leave the embedding comparison's behavior unchanged, apart from the probe.

**Non-Goals:**

- Comparing chunk sizes under hybrid search, or under any other `retrieval.limit` or `num_ctx`.
- Making the budget exact per query. The check stays a ceiling counted before retrieval, with the
  `prompt_eval_count` backstop after it.
- Measuring the answer model's ratio for any model but `llama3.2`. The cloud model change does that
  for its own model.

## Decisions

### 1. The chunk size is set in characters

`ingest.toml` replaces `target_chunk_tokens` with `max_chunk_chars`. Ingestion checks that
`max_chunk_chars / chars_per_token ≤ embedding_model.max_tokens`, and the index records
`max_chunk_chars` and `chars_per_token` but no token target.

The chunker has always worked in characters. The token target only existed to derive them, and the
five sizes are named in characters.

- **Alternative: keep the token target and the ratio.** At the honestly measured ratio of about 1.4,
  1,760 characters can't be expressed: `int(1257 × 1.4)` = 1,759 and `int(1258 × 1.4)` = 1,761. So
  the current chunks couldn't be reproduced, and the baseline would move.
- **Alternative: keep 1.6 so the sizes come out exact** (550, 825, 1,100, 1,375 and 1,650 tokens).
  The ratio would then understate `embeddinggemma`'s tokens, which is the error this change corrects.

A file that still sets `target_chunk_tokens` fails with a `ConfigError` that names `max_chunk_chars`
as its replacement, so the break explains itself.

### 2. Each model has its own characters-per-token ratio

- **The embedding ratio:** `ingest.toml`'s `chars_per_token` becomes the embedding model's ratio
  only, and guards its token limit.
- **The answer ratio:** a new required `llm.chars_per_token` in `query.toml` is the answer model's
  ratio. The budget counts each passage as `ceil(max_chunk_chars / llm.chars_per_token)` tokens,
  with `max_chunk_chars` read from the index. An index without a usable `max_chunk_chars` raises
  `IndexUnavailableError`, as a missing `target_chunk_tokens` does today.

Each ratio is measured as `max_chunk_chars ÷` the most tokens in any chunk at that size, which is
the largest ratio for which the limit holds for every chunk. The configured value is the lowest
measured across the five sizes, rounded down to one decimal place. So it holds at whichever size is
chosen, and at a later re-chunk to any of them. The measured values are 1.4 for `embeddinggemma`
(lowest 1.46, at 1,320 characters) and 1.9 for `llama3.2` (lowest 1.96, also at 1,320). At those
values:

- 2,640 characters is 1,886 embedding tokens, within 2,048.
- The budget at 2,640 characters is 5 × 1,390 + 1,024 = 7,974 tokens, within 8,192.

The passage count includes the passage's header line, because the token count counts passages as
the prompt shows them (decision 7).

- **Alternative: ingestion records the longest chunk in answer-model tokens.** That would make
  ingestion depend on the answer model, so choosing the cloud model would mean re-ingesting.
- **Alternative: count each prompt's tokens at query time.** That would add a model call to every
  query, before the one that answers it.
- **Alternative: one ratio, the lower of the two.** That is what refuses 2,640 characters today.

### 3. The comparison scores real indexes built by `rfc-ingest`

Each size is built into its own data directory, `chunk-sizes/<size>/` under the user's data
directory:

- Its `rfcs/` folder is copied from the main data directory, so nothing is downloaded.
- It is built from a copy of the packaged `ingest.toml` that differs only in `max_chunk_chars`.

`scripts/compare_chunk_sizes.py` takes the data directories as arguments. It retrieves each
question through `retriever.retrieve`, with vector search and status-aware ranking, to
`SEARCH_DEPTH`, exactly as `score_retrieval.py` does, and scores the results with its functions.

- **Why real indexes:** what is compared is what would ship. The index's own vectors are used, and
  no chunking code is duplicated. The chosen size's comparison index is built the same way as the
  main index that replaces it, so decision 9's reproduction check is direct.
- **Alternative: re-chunk in memory inside the comparison script and embed with its own cache.** It
  would duplicate ingestion's chunking and embedding path, which is the thing being chosen.

Before scoring, the script reads each index's metadata and refuses indexes that differ in anything
but `max_chunk_chars` or `chars_per_token`. That covers the model and digest, prefixes, heading
setting, the RFCs present and the obsolete RFCs. It identifies each index by its recorded
`max_chunk_chars`.

### 4. Roles are fixed in a table in the script

`SIZES` lists 1,760 as current, 880 then 2,640 as tested, and 1,320 and 2,200 as information, in
that order, as `VARIANTS` does for models. The table is reviewed in the pull request before any
index is scored, so the roles can't follow the results.

- **The order of the tested sizes:** 880 comes first because the working hypothesis since step 1 is
  that smaller chunks sharpen matching.
- **Why the extremes are tested:** the change from 1,760 is largest at the two ends of the range. If
  the effect grows steadily with size, the extremes are the likeliest to show a difference beyond
  noise.
- **If both pass:** the outcome is the higher hit@5, with ties going to 880. That rule is fixed now,
  though the two are never tested against each other directly; the owner reviews the outcome.

### 5. The test machinery moves to a module both scripts share

These move from `compare_embeddings.py` into `scripts/candidate_test.py`:

- the role constants;
- `sign_test_p`, `GainsAndLosses`, `gains_and_losses` and `fixed_sequence`;
- the review triggers (`guardrails`);
- `format_test`;
- the `Ranking` record they take.

`in_sequence` takes the declared order as an argument instead of reading `VARIANTS`.
`compare_embeddings.py` imports them, so its output and its tests' expectations don't change. Tests
that monkeypatch `compare_embeddings.VARIANTS` still work, because it passes `VARIANTS` at call
time.

The wording in `format_test` that names "variant" or "model" becomes a parameter, so the chunk-size
report says "size".

- **Alternative: import the functions from `compare_embeddings`.** That would tie the new script to
  the embedding script's table and wording.

### 6. The answer runs are a guardrail the owner reviews

`score_answers.py` runs against the 1,760, 880 and 2,640 indexes, each with `--data-dir`, on the
same Ollama in one session. The packaged `query.toml` is used, which by then has
`llm.chars_per_token`.

A passing size is marked for the owner's review if, against 1,760, it has:

- fewer answers citing an expected section;
- fewer out-of-corpus questions declined;
- more stale citations.

Each run's median `timings.prompt_tokens` is reported for information, for the cloud model choice.

- **Why not a second test:** a sign test on answers, with 80 questions and one run each, would need
  a far larger effect than retrieval does. The answers also move with retrieval, so the two tests
  wouldn't be independent.
- **Why the information sizes get no answer runs:** they can't be chosen, and each run takes a
  while.

### 7. The token count counts every chunk, one per call

`scripts/count_tokens.py --data-dir DIR` reads the index's chunks and its recorded embedding
settings, and the answer model from `query.toml`.

- **The embedding model:** for each chunk, it calls `/api/embed` with `truncate: false` on
  `embedding.document_text(chunk, prefix, heading)`, which is exactly what ingestion embeds. It
  reads `prompt_eval_count`.
- **The answer model:** it calls `/api/generate` with `raw: true` and `num_predict: 1` on the
  passage as `build_messages` shows it, after the blank line that separates passages, and
  subtracts the count for the blank line alone. That leaves out the beginning-of-text token. An
  empty prompt can't be the baseline: Ollama only loads the model for one, and counts nothing.
- **The shared passage text:** to count exactly what the prompt sends, the passage text moves into
  a function in `answer_generator`, which `build_messages` and the script both call.

Ollama's embed endpoint reports one total for a batch, so counting chunk by chunk is the only exact
way. Chunks are counted in an order shuffled with a fixed seed, so consecutive calls rarely share a
prefix that Ollama could reuse from its cache and leave uncounted. The script then recounts its 10
longest chunks for each model and stops with status 1 if any count differs.

The measured cost is about 0.09 s per chunk for both models together. That's about 45 minutes for
the five indexes' 29,779 chunks, run in the background.

- **Alternative: probe only the likeliest chunks.** That is the method that reported 576.

### 8. The probe counts digits one by one

`estimated_tokens` matches `\d|[^\W\d]+|[^\w\s]`, so every digit counts as one token. On the
current index, the chunk with the most `embeddinggemma` tokens ranks 4th by the new estimate, against
271st by the old one, and the 32-chunk probe finds it.

This is a fix to the comparison's report only. Ingestion's `truncate: false` remains the guarantee
that no chunk is cut. The comparison's cache key doesn't include the estimate, so cached vectors
stay valid. The reported longest chunk only changes on a run that embeds again.

### 9. Switching, or keeping 1,760

The packaged `ingest.toml` always moves to the new form: `max_chunk_chars` and the measured
embedding ratio. The packaged `query.toml` always gains `llm.chars_per_token`.

- **If the outcome is a new size,** and the owner accepts any guardrail marks, `max_chunk_chars`
  becomes that size. The main index is rebuilt, and `score_retrieval.py` on it must match the
  comparison's ranks for that size question for question, as #52 checked.
- **If 1,760 stays,** the main index is still rebuilt, so that its metadata matches the new form.
  It must have the same 5,261 chunks, and the same ranks as the comparison's 1,760 index.

Either way, the current main index is copied aside first.

## Risks / Trade-offs

- **[Smaller chunks crowd the first 5 with one section, and fail for that reason]** → The report
  gives each size's average number of distinct sections in the first 5. A failure with low
  distinctness points to section merging, the future investigation, rather than to chunk size
  itself.
- **[An information size scores best]** → It can't be chosen on these questions. It is recorded as
  a candidate for deep evaluation on new questions, as with #51's information-only models.
- **[Both tested sizes pass and the tie rule picks one the answers don't support]** → The guardrail
  marks it, and the owner decides.
- **[A guardrail fires on a difference of a question or two]** → It is a review trigger, not a
  block, and the owner treats small differences as noise.
- **[Prompt caching undercounts a chunk's tokens]** → The shuffled order and the recount (decision
  7) catch it, and the after-call `prompt_eval_count` check still guards every query.
- **[The densest text at 2,640 characters exceeds 2,048 embedding tokens]** → The token count
  measures the real maximum first. If it doesn't fit, ingestion's `truncate: false` already stops
  the build. 2,640 then can't be compared, and the apply pauses for the owner.
- **[Breaking configuration changes for custom files]** → Each missing or renamed value fails with
  a `ConfigError` naming it, and the changelog's breaking entries say how to update.
- **[More chunks slow the exact scan]** → 9,232 chunks is 1.75 times today's.
  Retrieval time per question is reported, and the scan stays exact.

## Migration Plan

1. **For a custom `ingest.toml`:** replace `target_chunk_tokens` with `max_chunk_chars`, set to the
   old `target_chunk_tokens × chars_per_token` (1,760 for the old defaults) to keep the same chunks.
   Set `chars_per_token` to the packaged value.
2. **For a custom `query.toml`:** add `llm.chars_per_token`, copying the packaged value for
   `llama3.2`.
3. **Existing indexes** keep working without a rebuild, because the budget reads `max_chunk_chars`.
   Rebuilding gives the packaged size.
4. **Rollback:** revert the change and restore the copied index. The comparison indexes in
   `chunk-sizes/` can be deleted at any time.
