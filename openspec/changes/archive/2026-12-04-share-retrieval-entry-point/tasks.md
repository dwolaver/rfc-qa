# Tasks

## 1. The retrieval entry point

- [x] 1.1 Add `src/rfc_qa/retrieval/retriever.py` with `METHOD = "keyword"` and `retrieve(index_path, question, limit) -> list[SearchResult]`, which returns keyword search's results, as design.md describes. Add `tests/retrieval/test_retriever.py` for the `passage-retrieval` scenarios: the same order as keyword search, no matches, a missing index that isn't created, the method's name, and the first 5 of a 20-deep retrieval equal to a 5-deep one on an index whose chunks tie on BM25. Verify with `pytest tests/retrieval/test_retriever.py`

## 2. Callers

- [x] 2.1 Make `query()` retrieve through `retriever.retrieve`, importing the module. Answers, citations, timings, error codes and the "Retrieved N passages" record stay the same. Verify with `pytest tests/test_query.py`, unchanged
- [x] 2.2 Make `scripts/score_retrieval.py` retrieve through `retriever.retrieve`, and name the method in its first line as design.md shows. Update the expected output in its tests, and add the "Method named" scenario. Verify with `pytest tests/scripts/test_score_retrieval.py`
- [x] 2.3 Make `scripts/score_answers.py` rank each question through `retriever.retrieve`, record `"retrieval_method"` in the run file's first line, and name the method in its printed first line. Add tests for the recorded method, and one showing that `judge_answers.py`'s `judge` and `grades` read a run file whose first line lacks the field. Verify with `pytest tests/scripts/test_score_answers.py tests/scripts/test_judge_answers.py`
- [x] 2.4 Add a test for the "One ranking for all three" scenario: replace `retriever.retrieve` with a fake ranking, and check that the passages a query sends the model, the ranks retrieval scoring reports and the causes answer scoring gives all follow it. Verify with `pytest`, and that `scripts/compare_embeddings.py`, `rfc-search` and their tests are unchanged
- [x] 2.5 Run `pytest` and `pre-commit run --all-files`. Verify that both pass

## 3. Reproducing the v0.3.0 baseline

- [x] 3.1 Run `python scripts/score_retrieval.py` against the current index. Verify that every rank and total matches the v0.3.0 output in `docs/baselines.md`, and that only the first line differs. Also verify that for every answerable golden question, the first 5 of a 20-deep retrieval match a 5-deep one
- [x] 3.2 Run `python -m scripts.score_answers` with Ollama and `llama3.2`. Verify that its citation totals match v0.3.0, and that `python -m scripts.judge_answers grades eval/calibration/answers-20261128T144235Z.grades.toml <run>` accepts the new run and reports the baseline's correctness totals. If an answer differs, stop and report the question before going on. Keep the run in the data directory, uncommitted

## 4. Documentation

- [x] 4.1 Update `docs/evaluation.md`: retrieval scoring and answer scoring use the same retrieval as a query, the report's first line names the method, the run file records it, and a script that compares methods may call one directly. Verify with `pytest tests/test_docs.py`
- [x] 4.2 Add an entry under `[Unreleased]` in `CHANGELOG.md`, under Changed: retrieval scoring and answer scoring now rank questions with the same retrieval a query uses, and name the method in their output and run files. Verify with `pytest tests/test_docs.py`

## 5. Integration

- [x] 5.1 Run `pytest`, with and without `RFC_QA_INSTALL_TESTS=1`, and `pre-commit run --all-files`. Verify that all pass, that `rfc-search` returns the same results as `main` for a sample query, and that no committed file names a home directory

## Workflow follow-up

- Open a pull request from `share-retrieval-entry-point` with the baseline reproduction in its description. The `test`, `quality` and `secrets` checks must pass, and `archive-check` is expected to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are made on this branch, in the active change, before the archive, and the checks must pass again.
- Archive the change on this branch as the last step, which adds the `passage-retrieval` spec, updates the `answer-generation`, `retrieval-evaluation` and `answer-evaluation` specs, and makes the change complete.
- The repository owner merges once CI still passes, so that the code, spec and archive land as one commit on `main`.
