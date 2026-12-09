# Proposal

## Why

Step 4's second change kept `nomic-embed-text` on 80 answerable questions, but it repeated the first
comparison exactly: the same four models, decided on their hybrid with keyword search, although
vector search is the default. Several reasonable candidates were never tested. These are newer or
larger models in Ollama's library, a document title for `embeddinggemma`, the RFC's name in the
heading line, and a fusion of the two best models, which between them find 60/80 in the first 5. It
may be a while before embeddings are measured again, so this change tests every candidate worth
testing in one round.

Testing several candidates at once needs a test that allows for it. The noise cutoff used so far,
gained − lost ≥ ⌈2·√(gained + lost)⌉, is a two-standard-deviation heuristic. It isn't a calibrated
test, and it doesn't correct for picking the best of several candidates. This change replaces it with
an exact sign test. Three candidates are tested in an order fixed beforehand, and the rest are measured
for information. A correction across all seven would leave a real gain of 8 questions about a 1 in 5
chance of passing, but the first in the sequence has about 2 in 3, with the same 5% guarantee.

The change comes before the cloud model is chosen, which becomes step 4's fourth change. One Ollama
on a CPU node serves both models, so the embedding model's size and speed are part of that choice.

## What Changes

- **Tested, in this order,** each against `nomic-embed-text`:
  1. `embeddinggemma` with each chunk's heading in the title field of its prompt, which the model
     card recommends, rather than `title: none`.
  2. `embeddinggemma-2:270m`. All of its sizes share the 270M text backbone, and the larger sizes
     only add image and audio encoders.
  3. `nomic-embed-text` fused with `embeddinggemma` by reciprocal rank fusion.
- **Measured for information, not tested:**
  - `embeddinggemma` as it is, now measured as queries run;
  - `snowflake-arctic-embed2` and `qwen3-embedding:4b`;
  - `nomic-embed-text` with the RFC's name added to the heading line, for example
    `RFC 9113 (HTTP/2) section 5.1: Stream States`;
  - `qwen3-embedding:8b`, as a ceiling for a far larger model;
  - the variants of the first comparison.
  
  After a failure in the sequence, the later tested candidates are reported the same way. A strong
  result among them can't be confirmed on these 80 questions, because it was picked for doing well
  on them. It's a candidate for the confirmation on new questions that the roadmap keeps for later.
- **New models to pull,** each only with the owner's approval: `embeddinggemma-2:270m`,
  `snowflake-arctic-embed2`, `qwen3-embedding:4b` and `qwen3-embedding:8b`.
- **Decided as queries run.** Each model's vector search with status-aware ranking on is compared
  with `nomic-embed-text`'s, which reproduces the current scores (hit@5 53/80). Hybrid search with
  keyword search stays in the reports, for information.
- **The test, fixed before measuring.** For each candidate, count the questions it finds in the first
  5 and `nomic-embed-text` doesn't (gained), and the reverse (lost). Its p-value is the chance of at
  least that many gains among gained + lost fair coin flips.
  - The tested candidates are taken in order, each at p ≤ 0.05, and the first failure ends the
    sequence. With 16 disagreements, a candidate needs 12 gained to 4 lost.
  - Among candidates that pass, prefer the cheapest per query, unless a costlier one beats it with
    p ≤ 0.05.
  - A pass with a lower MRR or a higher trap rate than `nomic-embed-text` is marked review needed.
  - The time to embed a question and the model's size are reported for the owner.
- **The comparison script:**
  - status-aware ranking on by default, as in retrieval scoring;
  - the heading in the title field, and the RFC's name in the heading line;
  - a fusion of two models;
  - a role for each variant: current, tested or information;
  - the test section, worked out by the script rather than by hand;
  - the time to embed each question.
- **Documentation:**
  - `docs/evaluation.md` records the results and describes the exact test for a family of candidates.
  - `docs/roadmap.md` adds this change as step 4's third and moves the rest down one.
  - `CHANGELOG.md` gets an entry.

This change only measures. If a candidate passes, a follow-up change switches to it after the owner's
review. The switch needs new configuration, new prefixes and a full re-ingestion.

Out of scope:

- **Confirming a winner on new questions.** The roadmap keeps it as a decision for later.
- **Chunk size.** A separate change after this one, because it changes the index rather than the
  model. Smaller chunks would also bring the 512-token models (`mxbai-embed-large`,
  `nomic-embed-text-v2-moe`, `granite-embedding`) into range.
- **A reranker, and new hybrid settings.**
- **Any change to the package code, configuration, index, defaults or golden set.**

## Capabilities

### New Capabilities

None. Comparing embedding models belongs to retrieval evaluation.

### Modified Capabilities

- `retrieval-evaluation`: the embedding comparison
  - scores with status-aware ranking on or off, on by default;
  - embeds a chunk's heading in the title field or with the RFC's name, as a variant says;
  - fuses two models;
  - tests candidates against the current model with an exact sign test, in a fixed order;
  - reports the time to embed each question.

## Impact

- **Code:** `scripts/compare_embeddings.py` and `tests/scripts/test_compare_embeddings.py`. The
  package under `src/` doesn't change. The script reuses `demote_obsolete` and `named_rfcs` from
  `rfc_qa.retrieval.retriever`, and `obsolete_rfcs` from `keyword_index`.
- **Data:** a new report in `eval/experiments/`, named for the date.
- **Docs:** `docs/evaluation.md`, `docs/roadmap.md`, `CHANGELOG.md` and `ARCHITECTURE.md`, whose
  section on the comparison script and its flowchart describe the new options.
- **Dependencies:** no new packages. Ollama needs four new models, each pulled only after the owner
  approves: `embeddinggemma-2:270m`, `snowflake-arctic-embed2`, `qwen3-embedding:4b` and
  `qwen3-embedding:8b`, about 8 GB in all. The 4b and 8b models take longer to embed the 5,261 chunks
  than the first comparison's models, which took under a minute each. Question embedding times are
  measured here, on the local GPU, so they understate the time on a CPU node.
