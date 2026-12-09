# Design

## Context

See proposal.md for why. Today:

- `scripts/compare_embeddings.py` runs each `Variant` in its table. A variant is an Ollama model,
  the prefixes it puts before chunks and questions, and whether the chunk's heading line
  `RFC <n> section <s>: <title>` is embedded. The script ranks the chunks by cosine similarity, 20
  deep, scores them as `score_retrieval.py` does, fuses each variant with keyword search by reciprocal
  rank fusion at k = 60, and ends with a comparison table. It doesn't apply status-aware ranking, and
  it embeds questions in batches of 32.
- Chunk vectors are cached in `eval-runs/embeddings/`. The key is the model and its digest, the
  chunk prefix, the heading setting and the index file's SHA-256.
- Status-aware ranking is `rfc_qa.retrieval.retriever.demote_obsolete`. It moves passages from
  obsolete RFCs below the rest of the first 20, except RFCs the question names (`named_rfcs`). The
  obsolete RFCs come from `keyword_index.obsolete_rfcs`. Queries run vector search with the step on.
- `Chunk` has `rfc_title`, for example `HTTP/2` for RFC 9113 and
  `Hypertext Transfer Protocol -- HTTP/1.1` for RFC 2616. The longest is 199 characters.
- On 2026-12-09, with the index and golden set unchanged since:
  - `vector+status` (`nomic-embed-text`) had hit@1 28/80, hit@5 53/80, MRR 0.48 and trap rate 1/16.
  - With the step off, the comparison's `nomic-embed-text` ranks matched `score_retrieval.py`'s
    vector ranks exactly.
  - `embeddinggemma` alone had hit@5 54/80 and trap rate 9/16.
- Embedding runs on the local RTX 4090 through the one Ollama. Every chunk vector of the first
  comparison's models took under a minute.

## Goals / Non-Goals

**Goals:**

- One run that measures every candidate in the proposal against `nomic-embed-text` as queries run,
  and tests three of them, in an order fixed beforehand, with a chance of at most 5% that any of the
  three passes by luck.
- A test that a real gain of about 8 questions in hit@5 has a fair chance of passing, rather than the
  1 in 5 that Holm's correction over 7 candidates would give it.
- The test worked out by the script, so that no gain, loss or p-value is counted by hand.

**Non-Goals:**

- Confirming a winner on new questions. The roadmap keeps it as a decision for later.
- Tuning any candidate's prompts beyond what its model card asks for.
- Changing how queries embed. If a candidate needs the heading in the title field, the follow-up
  change adds that to ingestion.

## Decisions

### 1. The candidates, their prompts and which are tested

`nomic-embed-text`, with its prefixes and heading line, is the current variant. Three candidates are
tested, in the order shown, under Decision 3. The rest are measured for information.

| Variant | Role | Chunk text | Question text |
|---|---|---|---|
| `nomic-embed-text` | current | `search_document: ` + heading line + text | `search_query: ` + question |
| `embeddinggemma/title` | tested, 1st | `title: ` + heading + ` \| text: ` + text | `task: search result \| query: ` + question |
| `embeddinggemma-2:270m` | tested, 2nd | `title: none \| text: ` + heading line + text | `task: search result \| query: ` + question |
| `nomic-embed-text + embeddinggemma` | tested, 3rd | fusion of `nomic-embed-text` and `embeddinggemma` | |
| `embeddinggemma` | information | `title: none \| text: ` + heading line + text | `task: search result \| query: ` + question |
| `snowflake-arctic-embed2` | information | heading line + text | `query: ` + question |
| `qwen3-embedding:4b` | information | heading line + text | the Qwen3 instruction + question |
| `nomic-embed-text/rfc-title` | information | as `nomic-embed-text`, with the RFC's title in the heading | as `nomic-embed-text` |
| `qwen3-embedding:8b` | information | as `qwen3-embedding:4b` | as `qwen3-embedding:4b` |
| `nomic-embed-text/no-prefix`, `/no-heading`, `qwen3-embedding:0.6b`, `bge-m3` | information | as in the first comparison | |

- **`embeddinggemma-2:270m`.** Its model card says the 270M text backbone is the same in every
  size, and the larger sizes only add image and audio encoders. The other tags would embed text the
  same way, so they aren't separate candidates. The card gives the same prompts as `embeddinggemma`,
  and an 8,192-token context.
- **`snowflake-arctic-embed2`.** The prefix comes from a summary of the model card, not from its
  verbatim text, so task 1.2 checks it before anything is scored.
- **The Qwen3 instruction** stays the one the first comparison used for `qwen3-embedding:0.6b`. The
  card's two examples differ only in a space after `Query:`.
- **The RFC's title** is added to `nomic-embed-text`, the current model, so the candidate measures the
  title and nothing else. The heading becomes `RFC 9113 (HTTP/2) section 5.1: Stream States`.
- **The fusion** uses k = 60 and equal weights, the comparison's existing setting. No grid is
  searched, because each setting tried would be one more candidate.
- **Information variants** are reported in full and aren't tested. They keep the first comparison's
  table, and `qwen3-embedding:8b` shows what a far larger model gains. Nothing in that role can be
  chosen.
- **The order** puts first the candidates most likely to win, because a failure ends the sequence:
  1. `embeddinggemma/title` builds on the model with the best vector hit@5 on 2026-12-09 (54/80),
     with the document title its model card recommends.
  2. `embeddinggemma-2:270m` is that model's successor, not yet measured here.
  3. The fusion, because the two models together found 60/80 in the first 5. It goes last because it
     costs two embeddings per query.
- **Information only.** `embeddinggemma` alone, `snowflake-arctic-embed2`, `qwen3-embedding:4b`,
  the RFC's title and the variants of the first comparison have less reason to win, or no record
  here. They're reported in full. A strong result among them can't be confirmed on these 80
  questions, because it was picked for doing well on them. It's a candidate for the confirmation on
  new questions that the roadmap keeps for later.
- **A candidate can't run.** If the owner declines a pull, or a model's context is under 2,048
  tokens, its row is removed from the table before anything is scored. A tested candidate removed
  this way leaves the sequence, and the ones after it move up.

*Alternatives:*

- All 7 candidates tested under Holm's correction, as first planned. A real gain of 8 questions would
  pass about 1 time in 5 (Decision 3).
- The title variant on every model, or several fusion settings. Each would be one more candidate to
  place in the sequence, or to measure for information.

### 2. Decided on vector search with status-aware ranking on

Every ranking gets status-aware ranking, on by default as in passage retrieval: each model, each
fusion, each hybrid with keyword search, and keyword search itself. The step runs after any fusion,
on the first 20, with the question's named RFCs kept, by calling `demote_obsolete` and `named_rfcs`
from the package. The scores that decide are each variant's own vector ranking with the step on.

`nomic-embed-text` with the step on must reproduce `score_retrieval.py`'s default report exactly,
rank for rank. That shows the script ranks as queries do. Its hybrid with keyword search, with the
step on, must likewise match `score_retrieval.py --method hybrid --fusion-k 60 --vector-weight 1`.

*Alternative:* the hybrid score, as in the first two comparisons. It lines up with them, but it
measures a method queries don't use.

### 3. An exact sign test, in a fixed sequence

For a tested candidate against the current variant, using the first 5:

- **gained:** questions the candidate finds and the current variant doesn't;
- **lost:** the reverse;
- **n = gained + lost**, the questions they disagree on.

If neither were better, each disagreement would be a fair coin. The one-sided p-value is
P(X ≥ gained) for X ~ Binomial(n, ½), computed exactly from binomial coefficients. With no
disagreements it is 1.

The tested candidates are taken in Decision 1's order:

1. The first is tested at p ≤ 0.05.
2. If it passes, the next is tested at p ≤ 0.05, and so on.
3. At the first failure the sequence stops. That candidate fails, and those after it aren't tested.

Each test can spend the full 5% only because the one before it passed, so across the sequence the
chance that any candidate passes by luck is at most 5%. The net gain needed at p ≤ 0.05:

| Disagreements | Gained–lost needed | Old cutoff |
|---|---|---|
| 4 | can't pass | 4 |
| 5 to 7 | every one gained, none lost | 5 to 6 |
| 8 | 7–1 | 6 |
| 10 | 9–1 | 7 |
| 12 | 10–2 | 7 |
| 16 | 12–4 | 8 |
| 20 | 15–5 | 9 |

How often a candidate that really is better passes, with 16 disagreements:

| Real gain in hit@5 | First in the sequence | Holm over 7, as first planned |
|---|---|---|
| +5 of 80 | 29% | 5% |
| +8 of 80 | 63% | 20% |
| +11 of 80 | 92% | 56% |

A candidate later in the sequence passes only if every one before it did, so its chance is lower. On
2026-12-09, `embeddinggemma` alone gained 10 and lost 6 against `nomic-embed-text`, with p = 0.23.

The script prints a line for each tested candidate: gained and lost with the question IDs, n, the
p-value, and whether it passes or fails. After a failure, each later tested candidate still gets its
gained, lost and p-value, marked "not tested: the sequence stopped, for information". It prints the
same for each information variant, marked "for information". Neither kind passes or fails. Then it
states the outcome.

Reporting these numbers doesn't change the 5% guarantee, which covers only the pass decisions, and
none is made from them.

The exact test replaces the two-standard-deviation heuristic for later comparisons too: with one
candidate it's p ≤ 0.05, and with several, an order fixed beforehand.

*Alternatives:*

- **Holm's correction over all 7 candidates,** the owner's first choice. It needs no order, but a real
  gain of 8 passes about 1 time in 5.
- **A paired test on reciprocal rank.** It uses every question, not only those that change hit@5, so
  it's usually more powerful. But it would make MRR the deciding measure instead of hit@5.
- **Screen, then confirm on new questions.** It's the most powerful option, but it needs about 40 new
  questions written by the owner. The roadmap keeps it as a decision for later.
- **The two-standard-deviation cutoff.** It isn't calibrated: 4 gained and 0 lost passes, with
  p = 0.0625. It doesn't correct for testing several candidates.

### 4. Choosing among candidates that pass, and the guardrails

- **Cost.** If more than one tested candidate passes, prefer the cheapest per query. Cost is the model's
  size as Ollama reports it, and a fusion costs the sum of its two models. A costlier passing
  candidate is preferred only if it beats the cheaper one directly, with an exact one-sided sign test
  at p ≤ 0.05 on their own gained and lost. That comparison is made only when needed, by running the
  script's test function on the two candidates' ranks, and its line is appended to the report.
- **Guardrails.** A pass with a lower MRR or a higher trap rate than `nomic-embed-text` (Decision 2
  of the previous change) is marked review needed, naming the measure and both values.
- **Speed.** Each model's mean time to embed one question, and its size, are reported for the owner.
  They aren't a rule. They're measured on the local GPU, so they understate a CPU node, and the cloud
  model choice (step 4's next change) weighs them.

### 5. How the script changes

- **`Variant`** gains:
  - `heading`, one of `line`, `none` or `title`, replacing the boolean;
  - `rfc_title: bool`;
  - `role`, one of `current`, `tested` or `information`. Tested variants are taken in the order of
    the table.
  
  `title` writes `title: <heading> | text: ` in place of the chunk prefix. The cache key adds
  `rfc_title` and the new `heading` value. Old cache files no longer match, and each variant
  re-embeds once.
- **A `Fusion` entry** names two variants in the table. It's scored after both, from their rankings
  before the status step. If either fails, it fails.
- **Questions are embedded one per call** after one warm-up call. The time of each call is measured,
  and the mean reported in milliseconds. The warm-up keeps model loading out of the mean.
- **`--status-aware` / `--no-status-aware`** behave as in `score_retrieval.py`.
- **A test section** follows the comparison table: one line per tested candidate and per information
  variant as in Decision 3, then the outcome. The functions behind it are pure and unit-tested:
  - `sign_test_p(gained, lost)`;
  - `fixed_sequence(p_values, alpha)`, which returns pass, fail or not tested for each in order;
  - `gains_and_losses(current, candidate)`.
- **The header** records each variant's role and heading setting, and whether status-aware ranking
  is on.

### 6. Reports and write-up

- **The report.** The output is saved as `eval/experiments/compare-candidates-<date>.txt`, a new name,
  so it can't collide with the 2026-12-09 comparison. The home directory is written as `~`.
- **`docs/evaluation.md`:**
  - "Comparing embedding models" gets a new subsection: the candidates, the table, the test lines,
    the outcome, and a link to the report.
  - "Telling a difference from noise" describes the exact test and the fixed sequence with the tables
    above, and says the heuristic is kept only as the record of how the 2026-12-09 rules were set.
- **`docs/roadmap.md`** adds this change as step 4's change 3, and renumbers the cloud model,
  abstention and release changes to 4, 5 and 6, with their dependencies. Under "Decisions for later"
  it adds confirming a winner on new questions, by deep evaluation, which starts after step 4.
- **`CHANGELOG.md`** gets an entry.

## Risks / Trade-offs

- [An early candidate fails, and a better one later in the sequence is never tested] → The order
  follows the evidence, and the report still gives every variant's gains, losses and p-value, marked
  for information.
- [A strong information-only result tempts a switch, or a retest on the same questions] → Neither is
  valid: the variant was singled out by these 80 questions, so testing it on them again would count
  the same luck twice. It goes to the confirmation on new questions that the roadmap keeps for later,
  or waits for a larger golden set.
- [80 questions still can't show a small improvement] → A real gain of 5 passes about 3 times in
  10, even first in the sequence. Confirming on new questions, kept for later in the roadmap, is the
  way to see smaller gains.
- [Questions about the same RFC move together, so they aren't independent coin flips] → The p-values
  are somewhat optimistic, and a pass still goes to the owner before any switch.
- [A model card's prompt is wrong for Ollama's build] → `embeddinggemma`'s card warns that its
  activations don't support float16. Before reading the results, task 3.2 checks that each new model
  beats keyword search's hit@5. If one scores far below it, the cause is investigated before its row
  counts. A model that can't be fixed is removed, and leaves the sequence if it was tested, before
  the test lines are read.
- [Removing a candidate after seeing its numbers would bias the test] → Only the check above, a
  broken embedding, removes one after the run. The report records the removal and its reason.
- [Question timing on the GPU says little about a CPU node] → It is reported, not used in a rule.
- [The larger models need about 8 GB of new downloads] → Each pull waits for the owner's approval,
  and `qwen3-embedding:8b` is optional: declining it changes no rule.

## Migration Plan

None. The package, configuration and index don't change. Old cache files are re-embedded once.
