# Design

## Context

Three places retrieve passages today, each by calling `keyword_index.search` itself:

- `query._retrieve` asks for `retrieval.limit` results (5), and times the call for `Timings`.
- `score_retrieval.main` asks for `SEARCH_DEPTH` (20) and scores them.
- `score_answers.main` asks for 20 to rank each question, then calls `query()`, which retrieves its
  own 5. A miss is put down to retrieval when the rank in the 20 is above the limit. That's right
  only if the 5 a query sends are the first 5 of the 20.

`keyword_index.search` orders by BM25 and then by chunk ID, with `LIMIT`, so a shallower search is
always the start of a deeper one. `SearchResult` is defined in `keyword_index.py`. The other callers
of `search`, `rfc-search` and `scripts/compare_embeddings.py`, name keyword search on purpose.

## Goals / Non-Goals

**Goals:**

- One function that every product path and both scoring scripts use, so that changes 3 to 5 of step
  3 change retrieval in one place.
- Results identical to v0.3.0, shown by reproducing its baseline.

**Non-Goals:**

- **Changing ranking, the index or the configuration.** No new `query.toml` setting chooses the
  method. One comes when there's a second method to choose.
- **Moving `SearchResult`.** It stays in `keyword_index.py` until vector search needs it elsewhere.
- **Changing `rfc-search` or `compare_embeddings.py`.** Both measure or show keyword search itself.
- **Giving `QueryResponse` its passages**, so that answer scoring could read the query's retrieval
  instead of retrieving again. Answer scoring needs a rank 20 deep, and a query retrieves 5.

## Decisions

- **A module function, `retriever.retrieve(index_path, question, limit)`**, in a new
  `src/rfc_qa/retrieval/retriever.py`, returning `list[SearchResult]`. Today it returns
  `keyword_index.search(index_path, question, limit)`. A class holding settings was considered, but
  there are no settings yet, and vector search will show what it needs: at least the Ollama address
  and model to embed the question. Adding a parameter then changes three call sites, which this
  change makes easy to find.

- **The method's name is a module constant, `retriever.METHOD = "keyword"`.** It's what the scripts
  record. When a later change makes the method configurable, the constant becomes a function of the
  configuration, and the outputs keep their form.

- **Callers import the module, not the function**: `from rfc_qa.retrieval import retriever`, then
  `retriever.retrieve(...)`. A test can then replace `retriever.retrieve` once and see that a query,
  retrieval scoring and answer scoring all follow it. That's the spec's "one ranking for all three"
  scenario. A test that greps the imports was considered, but it checks spelling, not behavior.

- **The prefix property is tested, not just assumed**: a unit test retrieves with limits 5 and 20 on
  a small index whose chunks tie on BM25. The baseline check also compares, for every golden
  question, the first 5 of a 20-deep retrieval with a 5-deep one on the real index.

- **Where the method appears in output:**
  - `score_retrieval.py`'s first line becomes `Retrieval scores for 33 questions, from <index>
    (keyword retrieval, search depth 20)`.
  - `score_answers.py`'s printed first line says `... and 5 passages per query from keyword
    retrieval`.
  - Its run file's first line gains `"retrieval_method": "keyword"`, beside `retrieval_limit`.
  - `judge_answers.py` already ignores header fields it doesn't use, so the baseline's run file still
    reads. A test proves this with a header that lacks the field.

- **`query()`'s log records don't change.** The method doesn't vary yet, so the progress record
  "Retrieved N passages in M ms" stays as it is, which the query tests check.

- **The baseline is reproduced locally, not committed**:
  - `score_retrieval.py`'s per-question ranks and totals must equal the v0.3.0 output in
    `docs/baselines.md`. Only the first line differs.
  - A `score_answers.py` run must give the same citation totals.
  - `python -m scripts.judge_answers grades` must accept the hand-grade sheet against the new run,
    which it does only when every graded answer is the same word for word. The correctness totals
    then equal the baseline's.
  - The run is evidence for the pull request, so it stays in the data directory. A baseline is only
    recorded at a release.

## Risks / Trade-offs

- [Vector or hybrid search breaks the prefix property, for example by fusing top-k lists whose k
  follows the limit] → The `passage-retrieval` spec requires it, and its test runs against whatever
  method `retrieve` uses. The hybrid change will need to fuse lists of a fixed depth, then cut them
  to the limit.
- [A later change adds a caller that calls `keyword_index.search` directly] → The behavior test only
  covers the three known paths. The spec names the rule, and `docs/evaluation.md` states it for
  scripts.
- [Answers vary between runs, so the baseline can't be reproduced] → Generation runs at temperature
  0, and the v0.3.0 baseline already reproduced the graded run word for word. If an answer still
  differs, the report names the question, and retrieval for it is compared directly to see whether
  it's this change or the model.

## Migration Plan

Nothing to migrate. Old run files read as before. To roll back, revert the pull request.
