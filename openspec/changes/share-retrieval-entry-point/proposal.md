# Proposal

## Why

The scoring scripts can measure only what a query runs. `query()`, `scripts/score_retrieval.py` and
`scripts/score_answers.py` each call `keyword_index.search` themselves today. When step 3 adds
vector and hybrid search, each of the three would have to switch in the same way, and the scores
would stop describing the product if one were missed. A single retrieval entry point that all three
call keeps them in step. It's the second of step 3's six changes, and it comes before any change to
how retrieval works, so the v0.3.0 baseline can confirm that nothing moved.

## What Changes

- **A retrieval entry point:** the library gains one function that returns the passages for a
  question, best first, up to a limit, with the name of the method that ranked them. It uses keyword
  search, as now, so every result stays the same.
  - The first results of a deeper retrieval are always the results of a shallower one. Answer scoring
    depends on this when it ranks a question 20 deep but `query()` sends the model only the first 5.
- **`query()` retrieves through it.** Answers, citations, timings and error codes don't change.
- **Both scoring scripts retrieve through it**, in place of calling keyword search themselves.
  - `score_retrieval.py` names the retrieval method in its report's first line.
  - `score_answers.py` records the method in its run file's first line, beside the retrieval limit.
- **`scripts/compare_embeddings.py` doesn't change.** Its keyword row compares methods, so it has to
  stay keyword search even after the product moves to hybrid search.
- **The baseline is reproduced:** retrieval scores and citation scores match v0.3.0 exactly, and every
  answer is the same word for word, so its hand grades still apply.

## Capabilities

### New Capabilities

- `passage-retrieval`: the one way the service finds passages for a question, shared by queries and
  their evaluation. It owns the ranking method, which later step 3 changes replace.

### Modified Capabilities

- `answer-generation`: a question's passages come from passage retrieval, not from keyword search
  directly.
- `retrieval-evaluation`: retrieval scoring ranks each question with passage retrieval, as a query
  does, and names its method in the report.
- `answer-evaluation`: a miss's cause is decided by passage retrieval's rank, and the run file
  records the retrieval method.

## Impact

- **Code:**
  - A new module in `src/rfc_qa/retrieval/` holds the entry point.
  - `src/rfc_qa/query.py`, `scripts/score_retrieval.py` and `scripts/score_answers.py` call it.
  - `keyword_index.search` stays, and `rfc-search` behaves exactly as it does now.
- **Output:**
  - `score_retrieval.py`'s first line gains the method.
  - `score_answers.py`'s run files gain a `retrieval_method` field, which older run files lack. The
    judge and the `grades` command read run files, so they must accept both.
- **Dependencies:** none.
- **Documentation:** `docs/evaluation.md` and `CHANGELOG.md`. `ARCHITECTURE.md` is regenerated at
  each release, so it picks up the new module then.
