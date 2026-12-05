# Design

## Context

See proposal.md for why. Today:

- `retriever.retrieve(index_path, question, limit, service)` is the one retrieval used by `query()`,
  `scripts/score_retrieval.py` and `scripts/score_answers.py`. It embeds the question and calls
  `keyword_index.vector_search`. `retriever.METHOD` is `"vector"`.
- `keyword_index.search(path, text, limit)` is BM25 over `section_title` (weight 10) and `text`. It
  doesn't index the RFC number or the heading line that vector search embeds.
- `rfc-search` (`search_command.py`) chooses between `retrieve()` and `keyword_index.search` itself.
- `scripts/compare_embeddings.py` has its own fusion, fixed at k = 60 over each list's first 20. Its
  per-question ranks for `nomic-embed-text`, keyword search and their hybrid are in
  `eval/experiments/compare-embeddings-2026-12-03.txt`.
- `scripts/judge_answers.py sheet RUN` writes a sheet with every verdict empty. Each entry holds the
  question ID, the fact and the answer it grades. `grades` reports correctness from a full sheet. The
  only graded sheet is `eval/calibration/answers-20261128T144235Z.grades.toml`, whose answers are the
  v0.3.0 keyword answers.

Per-question ranks from the comparison, which this design relies on:

```
                         keyword  vector  fixed hybrid (k 60, w 1)
  vector top 5 ................................... 22/33
  of the 11 vector misses, keyword top 5 ......... 4   -> ceiling 26/33
  fixed hybrid gained ............................ 2   (tls13-resumption, tls-certificate-formats)
  fixed hybrid lost .............................. 4   (tcp-data-in-syn, websocket-message-
                                                        fragmenting, rfc4346-required-ciphers,
                                                        rfc8446-client-first-msg)
```

## Goals / Non-Goals

**Goals:**

- One place that knows every retrieval method, so `rfc-search`, the scoring script and queries can't
  rank differently under the same name.
- A grid that is small and fixed before any score is seen, and a switch rule that is fixed with it.
- At k = 60 and w = 1, hybrid search reproduces the comparison's `nomic-embed-text + keyword` ranks
  exactly, which checks the implementation against a known result.
- A way for the owner to grade only the answers that changed, ready for step 3's release baseline.

**Non-Goals:**

- Changing keyword search, for example indexing the RFC number or heading line. It would help the
  questions hybrid loses when keyword search misses, but it changes a second thing at once. It's a
  candidate for later.
- Fusing by section rather than by chunk. See Risks.
- Making the fusion settings configurable in `query.toml`. They are measured on 33 questions, so they
  stay constants until step 4 measures them on the larger set.
- Changing `scripts/compare_embeddings.py`, so the comparison can be run again unchanged in step 4.

## Decisions

### 1. `retrieve()` takes a method name, and it is the only place methods are dispatched

`retrieve(index_path, question, limit, service, method=METHOD)`, with `METHODS = ("vector",
"keyword", "hybrid")`. `METHOD` stays the default's name, which scores and run files record. An
unknown name raises `ValueError` naming `METHODS`, because only code passes it. The command-line
callers check it first with argparse's `choices`. The `keyword` method doesn't use `service`, so it
needs no Ollama. `search_command._search` becomes one call to `retrieve()`.

Alternative: a function per method, chosen by each caller. That is what `search_command` does today,
and it is how a script and `rfc-search` could drift apart. The spec's "Share retrieval between
queries and their evaluation" requirement is easier to keep with one dispatch.

### 2. Fusion is a pure function in `retriever.py`, over each list's first 20

`fuse(vector_results, keyword_results, settings, limit)` takes two ranked lists and returns
`SearchResult`s, with no I/O, so it is tested with hand-made lists. Hybrid search asks each method
for `FUSION_DEPTH = 20` results, whatever the limit. The depth is the same as scoring's search depth,
as in the comparison.

A fixed depth is what makes a deeper retrieval extend a shallower one. If the depth grew with the
limit, a limit of 30 could reorder the first 5. The cost is that hybrid search returns at most 40
chunks. That's more than any caller asks for: a query asks for 5 and scoring for 20.

Ties on the fused score are broken by chunk ID, as in both other methods. SQL stays in
`keyword_index.py`.

### 3. Settings are a small frozen dataclass with one product value

`HybridSettings(fusion_k: float, vector_weight: float)` and `HYBRID_SETTINGS`, the product's value.
The scoring script builds its own from `--fusion-k` and `--vector-weight` and passes it through
`retrieve(..., hybrid_settings=...)`. Queries never pass it.

### 4. The grid, fixed now

| k | w |
| --- | --- |
| 60 | 1 |
| 60 | 2 |
| 10 | 1 |
| 10 | 2 |

- **k = 60, w = 1** is the usual default, and the comparison's setting. It must reproduce the
  comparison's ranks exactly.
- **k = 10** makes the top ranks count for more. With k = 60, a rank-1 vote is worth barely more than
  a rank-20 vote (1/61 against 1/80), so agreement anywhere in the two lists wins. Two votes at ranks
  15 and 20 (1/75 + 1/80) outweigh one at rank 1. With k = 10, the same rank-1 vote (1/11) outweighs
  them (1/25 + 1/30), so agreement low in both lists no longer beats one list's first choice. The cost
  is that a passage only keyword search ranks first also rises.
- **w = 2** lets vector search, the better method alone, outvote keyword search when the two
  disagree. It is aimed at the two questions lost when keyword search found nothing relevant.

Each setting is one run of `score_retrieval.py --method hybrid`, with `--method vector` and
`--method keyword` alongside. The six reports are saved together as
`eval/experiments/compare-fusion-<date>.txt`, with a final comparison table in the format of the
embeddings comparison.

Alternative: a sweep over k and w. With 33 questions, some setting in a large grid would clear any
margin by luck. Four settings that were chosen beforehand, each for a stated reason, keep that risk
small.

### 5. The rule for choosing, fixed now

- **The best setting** has the highest hit@5. Ties go to the higher MRR, then to the first in the
  grid's order above. The hybrid method keeps that setting as `HYBRID_SETTINGS` whatever happens
  next.
- **Switch the default to `hybrid`** only if the best setting has:
  - hit@5 of at least 25/33, which is 3 above vector search's 22;
  - MRR of at least 0.47, vector search's own;
  - a trap rate of at most 2/9, one question above vector search's 1/9.
- **Otherwise `vector` stays the default**, and the result is recorded in `docs/evaluation.md` and
  the roadmap. Step 4 measures the hybrid again on the larger golden set.

If the rule passes, the same change sets `METHOD = "hybrid"`. It also updates this change's delta
for `passage-retrieval` so that "Name the ranking method" names `hybrid`, and runs answer scoring
with hybrid search. Those steps are a conditional task group. If the rule fails, that group is marked
done with a note that it didn't apply.

### 6. Grades carry over by question ID, fact wording and answer text

`judge_answers.py sheet RUN --from SHEET`. The earlier sheet is read with the existing sheet reader
and must be fully graded. For each entry the new sheet would hold, it looks up the earlier entry by
question ID and fact wording. It takes the verdict only if that entry's answer is the same, word for
word, as the new run's answer. It doesn't need the earlier run file, because the sheet holds each
answer it graded. The new sheet's header adds a `carried_from` table with the earlier sheet's path and
SHA-256. The line that says where the sheet was saved also says how many entries were carried over,
and how many are left. It goes to standard output, as the line without `--from` does.

The sheet `grades` already accepts still has a verdict for every fact. Carried-over entries are
ordinary entries, so `grades` and `compare` don't change.

Alternative: carry a whole question's grades only if all of its facts match. That's stricter than
needed. A reworded fact means only that fact needs a new grade.

### 7. Correctness waits for the release baseline

Correctness was last measured for v0.3.0's keyword answers. The plan was to grade a fresh run of the
default method at the end of this change. That run's answers are word for word the same as the
vector run from `add-vector-search`, and a sheet carried over from the calibration sheet kept only 4
of its 88 facts, from 2 questions. Vector search changed the passages, and so the answers, for
almost every question.

Status-aware ranking, the next change, will change the answers again, so most of those 84 grades
would be redone there. On 2026-12-05 the owner decided to measure correctness once, at step 3's
release baseline (change 6), with grades carried over from the calibration sheet. This change ships
`sheet --from` for that and reports the answer run's citation and abstention scores in its pull
request, but commits no answer run or sheet.

## Risks / Trade-offs

- [Settings chosen on the same 33 questions that judge them] → Only four settings, fixed in advance,
  and a 3-question margin. Step 4 measures the chosen setting again on the larger set.
- [Votes can split across sections] → For tcp-data-in-syn, both lists rank a right passage first, yet
  the fixed hybrid ranks one 6th. The likely reason is that each list found a different right
  section, so each right passage got one vote while passages both lists share got two. Fusing by
  chunk can't help with that. The per-question reports will show whether it's still there at k = 10.
  If it is, fusing by section is a candidate for later, but it isn't in this change.
- [Keyword search can't match an RFC number] → Two of the fixed hybrid's losses ask about a numbered
  RFC that keyword search can't match. w = 2 is meant to limit the damage. Indexing the heading line
  for keyword search is out of scope (see Non-Goals).
- [The owner has to grade answers] → Carrying grades over means only changed answers need grading.
  Vector search changed which passages the model sees, so many answers will have changed.
- [The trap rate allows one question worse] → It's within noise at 9 questions. Status-aware ranking,
  the next change, is what targets the trap rate.

## Migration Plan

No migration if `vector` stays the default. If the default changes to `hybrid`, queries rank by
hybrid search after upgrading, with no rebuild, because the index already holds both the keyword
index and the vectors. Rolling back is `METHOD = "vector"`.
