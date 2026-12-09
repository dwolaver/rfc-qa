# Design

## Context

See proposal.md for why. Today:

- `scripts/compare_embeddings.py` ranks each variant's chunks by cosine similarity and scores the
  first 20 as `score_retrieval.py` does. It also fuses each variant with keyword search by
  reciprocal rank fusion with k = 60 and equal weights, and ends with a side-by-side table. It doesn't
  apply status-aware ranking. Its golden-set loading is `score_retrieval.py`'s, so it reads the
  100-question format.
- Each variant's chunk vectors are cached in `eval-runs/embeddings/` in the data directory, keyed by
  the index file's SHA-256, the model digest, the chunk prefix and the heading rule. The five models'
  digests match the ones the first comparison recorded. The index file was rebuilt on 2026-12-05,
  after the first comparison, so the cached vectors don't match it, and every variant embeds its
  chunks again, which takes about 8 minutes.
- `scripts/score_retrieval.py` scores any method: `--method vector|keyword|hybrid`, `--fusion-k`
  and `--vector-weight` for hybrid, and `--status-aware` or `--no-status-aware`. Queries run
  `vector` with status-aware ranking on.
- The first comparison is `eval/experiments/compare-embeddings-2026-12-03.txt`, and the first grid is
  `eval/experiments/compare-fusion-2026-12-05.txt`: six reports, a comparison table, the ranks side
  by side, and the questions each setting gains and loses against vector search in the first 5.
- On the 100-question set today: `vector+status` has hit@1 28/80, hit@5 53/80, MRR 0.48 and trap rate
  1/16, as the v0.4.0 rescore records.

## Goals / Non-Goals

**Goals:**

- Measure both step 3 choices on 80 answerable questions, under rules fixed before the numbers are
  seen, and record which way each goes.
- Reports that line up with the first ones, so the two sizes of set can be read side by side.

**Non-Goals:**

- Making a switch. A rule that passes leads to a follow-up change.
- New candidates, new fusion settings, or a status-aware embedding comparison. Each would be a new
  experiment rather than the same one on a larger set.

## Decisions

### 1. A lead must be larger than the noise of the questions the two rankings disagree on

Retrieval is deterministic, so the same index and questions give the same ranks on every run. The
noise is in which questions the set happens to hold. Two rankings are scored on the same questions,
so only the questions they disagree on carry information. For a challenger against the current
choice, count on hit@5:

- **gained**: questions the challenger finds in the first 5 and the current choice doesn't;
- **lost**: questions the current choice finds in the first 5 and the challenger doesn't.

The net, gained − lost, is the difference in hit@5. If the two rankings were equally good, each
disagreement would be a coin flip, and the net would vary by about √(gained + lost). **The challenger
beats the current choice only if gained − lost ≥ ⌈2·√(gained + lost)⌉.**

| Questions they disagree on | Net gain needed |
|---|---|
| 1 to 3 | not reachable |
| 4 | 4 (4 gained, 0 lost) |
| 6 | 5 |
| 9 | 6 |
| 12 | 7 |
| 16 | 8 |
| 25 | 10 |

The cutoff is a two-standard-deviation heuristic, not a calibrated 95% test. With few disagreements
the normal approximation is loose: 4 gained and 0 lost passes, but under the fair-coin null that has
probability 6.25% one-sided, or 12.5% two-sided. The cutoff also doesn't correct for choosing the best
of several candidates before testing it, so a challenger chosen from many has a better chance of
passing by luck than one tested alone. In the first comparison, the rankings disagreed with `nomic-embed-text + keyword` on 2 to 10 of
33 questions, so on 80 questions the needed net gain is expected to be about 5 to 10.

*Alternatives:* a fixed margin of 0.04, 4 of 80, which the owner first set as a rough guess. It's
within the noise whenever the rankings disagree on more than 4 questions, and the first runs suggest
they usually will. An exact sign test (McNemar's test) at p ≤ 0.05 is more exact, but with small
counts its cutoffs jump unevenly, and it's harder to state in the docs. A bootstrap over questions
gives about the same answer as the formula, with more machinery.

### 2. MRR and trap rate are guardrails that call for review

hit@5 decides. A challenger that beats the current choice under Decision 1 but has a lower MRR, or a
higher trap rate, than the current choice still passes, marked **review needed**. The write-up names
the guardrail and both values, and the owner reviews it before the follow-up change switches
anything. Stale exposure is reported for information and is no guardrail.

The trap rate is measured on 16 stale-trap questions, so each trap moves it by 1/16. A fixed cap
would decide on one or two questions, which is within the noise, so a rise is reviewed rather than
rejected.

*Alternative:* reject on any drop in MRR or rise in trap rate, as the first rules did with "MRR no
lower" and the cap of 2/9. That would let a difference of 0.005 in MRR outweigh a significant gain in
hit@5.

### 3. The model rule is the first comparison's, with the new test

The deciding score stays the comparison's hybrid hit@5: each model's first 20 fused with keyword
search's at k = 60, and the current choice is `nomic-embed-text + keyword`.

- **A model passes** if its hybrid beats `nomic-embed-text`'s hybrid under Decision 1 and that
  model's own hit@5 is no worse than `nomic-embed-text`'s.
- **Among the models that pass, prefer the smallest,** unless a larger one's hybrid beats the smaller
  one's under Decision 1. A smaller model is cheaper to run and faster to embed.
- **The task prefixes and the heading line stay** unless removing one makes the hybrid beat
  `nomic-embed-text + keyword` under Decision 1.
- **Decision 2's guardrails** compare a passing hybrid's MRR and trap rate with
  `nomic-embed-text + keyword`'s.

The comparison doesn't apply status-aware ranking, as the first one didn't. The step moves the same
obsolete RFCs down after any ranking, so it shifts every variant the same way. If a model passes, the
follow-up change measures it with the step on before switching.

*Alternative:* decide on each model's own hit@5, now that vector search is the default. That would
change the rule rather than repeat it.

### 4. The hybrid rule compares the methods as queries run them

Score vector search and the four settings, k ∈ {60, 10} × w ∈ {1, 2}, in that order, with
status-aware ranking on, which is how queries run. The best setting has the highest hit@5, with ties
going to the higher MRR. It would become the default only if it beats vector search under
Decision 1. Decision 2's guardrails compare its MRR and trap rate with vector search's, and either
one marks a pass as review needed.

Score the same five rankings and keyword search with the step off too, for information and as a
check: with the step off, vector search must match the comparison's `nomic-embed-text` ranks, and
k = 60, w = 1 must match its `nomic-embed-text + keyword` ranks, exactly as in the first grid.

*Alternative:* the rule with the step off, as first measured. The step didn't exist then. Now it's on
for every query, so the rule measures what a query would get.

### 5. The reports follow the first ones' layout, with the test added

Save the comparison's output as `eval/experiments/compare-embeddings-<date>.txt`. The script doesn't
list gains and losses, so add a section after its output, "Against nomic-embed-text + keyword, in the
first 5", worked out from the ranks in its reports. Each variant gets a line with the questions it
gained and lost, the net, the net gain needed, and whether it passes. Add a line for each comparison
the smaller-model preference needs.

Save the grid as `eval/experiments/compare-fusion-<date>.txt`, with the first grid's sections: the
reports with the step on, a comparison table (hit@1, hit@5, MRR, trap rate, stale exposure and hit@5
by kind, with `partial` added), the ranks side by side, and the questions each setting gains and
loses against vector search in the first 5, now with the net, the net gain needed and whether it
passes. A second part holds the step-off reports and their table, with no test.

Each file's header states the rule and links this design. Each outcome names any guardrail that
marks it review needed. No file names a home directory.

### 6. Where the results are written up

`docs/evaluation.md` keeps the first results and adds the new ones under them, in "Comparing
embedding models" and in "Choosing the settings, and whether hybrid is the default": what was
measured, the table, the outcome under the rule, and what the numbers show. "Choosing the settings"
also states the test, with its table, because later comparisons will reuse it. `docs/roadmap.md`
marks step 4's second change complete with the outcome. If a rule passes, it says that a follow-up
change makes the switch, after the owner's review if a guardrail marked it.

## Risks / Trade-offs

- [The rules are applied to the same questions that later judge the result] → The test and the
  default to the current choice limit fitting the choice to the set, as the margin did in step 3.
- [The test treats questions as independent, but several questions ask about the same RFC] →
  Related questions tend to move together, so the true noise is somewhat larger than the formula's.
  Two standard deviations leaves room for it, and the reports list each question gained and lost, so
  a narrow pass can be read in detail before the follow-up switches anything.
- [With few disagreements, no lead is enough] → With 3 or fewer, the test can't pass. Rankings that
  disagree on so few questions are close enough that keeping the current choice costs little.
- [A guardrail marks a pass review needed and the owner rejects it] → The current choice stays, as it
  would after a failed test. The write-up records the decision.
- [A cached vector file from before the change doesn't match the index] → The cache is keyed by the
  index file and the model digest, so a mismatch re-embeds. The step-off checks in Decision 4 catch
  any difference in ranks.
- [The comparison script doesn't apply the status step] → Decision 3 keeps the first comparison's
  rule, and a model that passes is measured with the step on before any switch.

## Migration Plan

None. Nothing installed changes.
