# Proposal

## Why

Step 3 chose `nomic-embed-text`, and kept vector search as the default over hybrid search, on 33
answerable questions, where the candidates differed by about as much as the noise. The golden set
now has 80 answerable questions, and v0.4.0 has been rescored on it. This is roadmap step 4's second
change: measure both choices again on the larger set, under the same rules with a margin set by the
noise, before step 4 chooses the cloud model on top of them. The two key decisions in `ARCHITECTURE.md`
for vector and hybrid search are already marked "Review needed" for this.

## What Changes

- **The embedding comparison again:** `scripts/compare_embeddings.py` on the 100-question set, with
  the same variants as the first comparison: `nomic-embed-text` with and without its task prefixes
  and heading line, `embeddinggemma`, `qwen3-embedding:0.6b` and `bge-m3`. Its output is saved in
  `eval/experiments/`.
- **The hybrid grid again:** `scripts/score_retrieval.py` for vector search and the same four hybrid
  settings, k ∈ {10, 60} × vector weight ∈ {1, 2}, with status-aware ranking on as queries run it,
  and keyword search and the status step off for information. The reports are saved in
  `eval/experiments/`.
- **The rules, with a test set by the noise,** fixed before measuring:
  - **The test:** a challenger beats the current choice only if, of the questions they disagree on
    in the first 5, it gains at least ⌈2·√(gained + lost)⌉ more than it loses. With 6
    disagreements that's a net of 5, and with 16 it's 8.
  - **Model:** keep `nomic-embed-text` unless another model's hybrid beats its hybrid under the test,
    with its own hit@5 no worse. Among models that pass, prefer the smallest unless a larger one beats
    it under the test. The prefixes and heading line stay unless removing one passes the test.
  - **Hybrid as the default:** only if the best setting beats vector search under the test.
  - **Guardrails:** a pass with a lower MRR or a higher trap rate than the current choice isn't
    rejected. It's marked review needed, and the owner reviews it before any switch.
- **Documentation:** `docs/evaluation.md` records both results beside the first ones,
  `docs/roadmap.md` marks the change complete with the outcome, and `CHANGELOG.md` gets an entry.

This change only measures. If a rule passes, a follow-up change makes the switch. A new embedding
model means new prefixes, configuration and a full re-ingestion, and a new default method changes
`query.toml` and the baseline.

Out of scope: new candidate models or fusion settings, any change to the code, the configuration,
the index or the defaults, and any change to the golden set.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The comparison script and the retrieval scorer already do everything this change needs, so
`skip_specs` is set.

## Impact

- **Code and configuration:** none.
- **Data:** new reports in `eval/experiments/`, named for the date.
- **Docs:** `docs/evaluation.md`, `docs/roadmap.md` and `CHANGELOG.md`. `ARCHITECTURE.md` doesn't
  change: its two key decisions stay "Review needed" for the owner to review with these results.
- **Dependencies:** none new. The run needs Ollama with the five embedding models, all installed,
  and the current index. The cached chunk vectors are from an earlier index file, so each model
  embeds the chunks again, in about 8 minutes.
