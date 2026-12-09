# Design

## Context

- **Ingestion** builds each chunk's text in `rfc_qa.embedding.document_text`: the document prefix,
  then a heading line, then the chunk's text. Nothing in `ingest.toml` changes that shape.
- **The index** records the model, digest, dimensions, token limit and both prefixes. Retrieval
  embeds each question with the recorded model and question prefix, and checks the digest. It never
  reads the document prefix.
- **The comparison** in `scripts/compare_embeddings.py` built `embeddinggemma/title`'s chunk text
  in its own `chunk_text` as `title: <heading> | text: <text>`, with no document prefix. It used:
  - the same 5,261 chunks as the current index, in batches of 32;
  - `num_ctx` 2048, which is also `embedding_model.max_tokens`;
  - digest `85462619ee72`.

  The longest chunk was 576 tokens of 2048 for `embeddinggemma`, and 1,089 for
  `nomic-embed-text`.
- **Hybrid search** is a named method with k = 10 and vector weight 2. Those settings were chosen
  with `nomic-embed-text`. Vector search is the default.

## Goals / Non-Goals

**Goals:**

- Ingestion embeds exactly the text the comparison measured, so the rebuilt index reproduces the
  comparison's ranks.
- The heading setting is explicit in `ingest.toml` and recorded in the index.

**Non-Goals:**

- A general document template.
- Retuning hybrid search.
- Changing chunking.
- A hand-graded baseline.

## Decisions

### 1. The heading is a setting with two values, `line` and `title`

`embedding_model.heading` takes `line` or `title`.

| Setting | Text embedded for a chunk |
|---|---|
| `line` | `<document prefix><heading>\n<text>`, as today |
| `title` | `<document prefix>title: <heading> | text: <text>` |

The heading is `RFC <n> section <s>: <title>`, as today.

- **Why two values:** these are exactly the two settings the comparison measured. Each one maps
  to the script's `HEADING_LINE` and `HEADING_TITLE`.
- **Alternative: a document template** such as `document_template = "title: {heading} | text:
  {text}"`. It is more general, but it would replace `document_prefix` and break every existing
  `ingest.toml`. It would also need its placeholders validated, for shapes nobody has measured.
  If a later model needs another shape, a third value can be added then.
- **Alternative: the comparison's third value, `none`.** It's left out, because nothing chosen
  uses it.

### 2. The document prefix still comes first with `title`

With an empty prefix, the text is byte for byte what the comparison's `chunk_text` built. Keeping
the prefix in both settings means one rule, with no setting that silently drops a configured
value.

A test checks that ingestion's text for each setting matches the comparison script's text for
`nomic-embed-text` and `embeddinggemma/title`. That way the two stay in step.

### 3. The setting is required, and the index records it as `embedding_heading`

A missing `heading` raises `ConfigError`, as a missing prefix does (see the spec delta).

- **Why no default:** a default of `line` would silently embed the packaged `embeddinggemma` in a
  way nobody measured if the field were dropped. Its rankings would differ from the evaluated ones,
  with no error.
- **Retrieval doesn't read the key.** A question's text doesn't depend on the heading setting. So
  an index built before this change, without the key, keeps working, and retrieval needs no change.

### 4. Chunking stays exactly as it is

`chars_per_token = 1.6` and `target_chunk_tokens = 1100` stay, so the largest chunk stays at 1,760
characters. Every chunk is then one the comparison measured.

- **Why not re-measure now:** `chars_per_token` was measured with `nomic-embed-text`'s tokenizer.
  With `embeddinggemma` the longest chunk is 576 of 2,048 tokens, so the limit is loose but safe.
  Re-measuring it would change the chunks, and so undo the evidence for this switch.
- **Where it goes instead:** the chunk-size change after this one revisits it.
- **Key decision:** ARCHITECTURE.md's `chars_per_token` decision assumes the same embedding model,
  so it becomes Review needed.
- **Query budget:** `query.toml`'s context budget uses `target_chunk_tokens` for the answer model,
  so it doesn't change.

### 5. The rebuilt index must reproduce the comparison exactly

After re-ingestion, `score_retrieval.py` with the default method and status-aware ranking must give
the same rank for every question as the `embeddinggemma/title+status` section of
`eval/experiments/compare-candidates-2026-12-09.txt`. That means hit@1 30/80, hit@5 60/80, MRR
0.52, trap rate 2/16 and stale exposure 0/16.

- **Why exact:** the inputs match. The chunks, batch size, context and digest are the same, as
  they were when `add-vector-search` reproduced `nomic-embed-text`'s ranks exactly.
- **If any rank differs,** apply stops and the difference is investigated before anything else is
  recorded. The first check is to run the comparison script again for `embeddinggemma/title`. If
  the script moves too, Ollama changed something under the same digest. The new numbers are then
  reported to the owner, not adjusted.

The hybrid method's scores on the new index (k = 10, w = 2) are recorded for information. Its
settings aren't retuned, because vector search stays the default.

### 6. One answer run, for information

A `score_answers.py` run with `llama3.2` records three counts:

- answers citing an expected section;
- out-of-corpus questions declined;
- stale citations.

They're set beside the v0.4.0 rescore: 44/80 citing an expected section, and 14/20 declined. The
run isn't a gate, because the switch was decided by the retrieval test. Its report goes in
`eval/experiments/` with the home directory removed. Correctness isn't graded: that's for the step 4
release baseline, after the cloud model is chosen.

### 7. The comparison script's current variant becomes `embeddinggemma/title`

The script's roles move with the index:

- `embeddinggemma/title` becomes current and moves to the top of the table;
- `nomic-embed-text` becomes information;
- so do the three candidates tested in #51, which leaves no tested candidates.

A later change that names new candidates has to test them on new questions. Retesting on the
same 80 would reuse the questions that chose this winner. "Decisions for later" in the roadmap
already holds that.

`docs/evaluation.md`'s table of roles for #51 stays as it was then, with a note that the roles have
since moved.

## Risks / Trade-offs

- **An install without `embeddinggemma`** → `rfc-ingest` already names the missing model and says
  to `ollama pull` it. The README and usage guide change their pull commands. An index already
  built with `nomic-embed-text` keeps answering until it's rebuilt.
- **A custom `ingest.toml` without `heading` fails** → the error names the field. The CHANGELOG
  entry marks the change as breaking and gives both values.
- **Licence** → `embeddinggemma` is under the Gemma Terms of Use, not Apache 2.0 like
  `nomic-embed-text`.
  - This repository doesn't distribute the weights, because users pull them through Ollama.
  - If step 7's Docker image bakes the model in, it would redistribute it, and the terms would
    have to go with it.
  - The ARCHITECTURE key decision names this as an assumption, so step 7 has to choose.
- **Size** → `embeddinggemma` is 622 MB against 274 MB, and a question takes 17.0 ms against
  11.1 ms on the RTX 4090. That matters for step 8's node size, not locally. The key decision
  records both.
- **One more stale-citation trap** (2/16 against 1/16) → the owner accepted it. Stale exposure
  improves from 1/16 to 0/16.
- **Hybrid settings tuned for another model** → hybrid isn't the default, and its scores are
  recorded for information. Any retuning would be a change of its own.

## Migration Plan

1. Copy the data directory's `index.db` to `index-nomic-embed-text.db` beside it. It isn't
   committed.
2. Run `rfc-ingest` with the packaged configuration. It downloads nothing new and replaces
   `index.db` atomically.
3. Check the reproduction (Decision 5), then run the answers (Decision 6).

To roll back, copy the saved file back over `index.db`. Or revert `ingest.toml` and run
`rfc-ingest` again. `nomic-embed-text` stays installed in Ollama with its digest, for the earlier
baselines' rerun steps too.
