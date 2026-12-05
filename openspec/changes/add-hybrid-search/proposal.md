# Proposal

## Why

Vector search finds 22 of the 33 answerable golden questions in its first 5 results. Keyword search
has 4 of the other 11 in its first 5, so a hybrid of the two could reach at most 26. The embedding
comparison's fixed hybrid, which used reciprocal rank fusion with k = 60 over each list's first 20,
gained 2 of those 4 but lost 4 that vector search had, for 20/33. This change, step 3's fourth,
adds hybrid search as a method in the product. It measures a small grid of fusion settings, fixed
in advance, and switches the default only if a rule decided before measuring says so. With noise of
1 or 2 questions on 33, vector search is likely to stay the default. Hybrid search is still added,
so that step 4 can measure it again on the larger golden set.

## What Changes

- **Passage retrieval gains a hybrid method.** It fuses the first 20 results of vector search and
  of keyword search by weighted reciprocal rank fusion, with fixed settings. Ties are broken by
  chunk ID, and a deeper retrieval extends a shallower one, as for vector search.
- **Retrieval methods are selected by name:** `vector`, `keyword` or `hybrid`. Queries and answer
  scoring always use the default method, while `rfc-search` and retrieval scoring can choose
  another. The default stays `vector` unless the switch rule passes.
- **`rfc-search --method hybrid`** shows what hybrid search retrieves.
- **Retrieval scoring takes `--method`, with fusion settings for `hybrid`**, so the grid is measured
  with the scoring that the baselines use. Its report names the method and its settings. The grid
  run is committed under `eval/experiments/`.
- **The switch rule, fixed before measuring:** hybrid becomes the default only if its best grid
  setting has hit@5 at least 25/33 (3 above vector's 22), MRR at least 0.47, and a trap rate of at
  most 2/9. Otherwise `vector` stays the default, and the hybrid method keeps the best setting
  measured.
- **Hand grades carry over to a new run.** A new grading sheet can take the verdicts from an earlier
  sheet for each answer that is the same, word for word, so the owner grades only the answers that
  changed. Correctness for the default method's answers is measured at step 3's release baseline,
  after status-aware ranking, which will change the answers again. (Decided 2026-12-05, after a run
  carried over only 4 of 88 grades.)
- **The roadmap** marks step 3's change 3 complete and records the outcome of change 4. Step 4's
  repeat of the embeddings comparison also measures the hybrid again on the larger set.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `passage-retrieval`: adds hybrid search, and selecting a retrieval method by name.
- `retrieval-evaluation`: retrieval scoring can score a chosen method, and hybrid search with chosen
  fusion settings.
- `answer-evaluation`: a grading sheet can carry hand grades over from an earlier sheet.
- `project-packaging`: `rfc-search --method` accepts `hybrid`.

## Impact

- **Code:**
  - `src/rfc_qa/retrieval/retriever.py`
  - `src/rfc_qa/retrieval/search_command.py`
  - `scripts/score_retrieval.py`
  - `scripts/judge_answers.py`
- **Dependencies:** none. Fusion is plain Python over two lists of 20.
- **Users:** nothing changes unless the switch rule passes. If it does, queries rank by hybrid
  search, and no rebuild is needed, because the index already has both the keyword index and the
  vectors.
- **Evaluation:**
  - a committed grid run under `eval/experiments/`
  - a grading sheet for the vector run, graded by the owner
- **Documentation:**
  - `docs/usage.md` and `docs/evaluation.md`
  - `docs/roadmap.md`
  - `CHANGELOG.md`
