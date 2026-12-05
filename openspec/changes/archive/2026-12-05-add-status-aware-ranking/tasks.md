# Tasks

## 1. RFC status at ingestion

- [x] 1.1 Add `rfc_parser.parse_obsoletes(text) -> set[int]` (design Decision 1). Verify with tests on
  header lines copied from corpus RFCs: a one-line list (RFC 9111), a list beside the author column
  (RFC 7230), a list wrapped onto the next line (RFC 9110), an `Updates:` line beside `Obsoletes:`
  (RFC 9293) contributing nothing, and a header without `Obsoletes:` giving an empty set.
- [x] 1.2 Add the `obsolete_rfcs` table to `build_index` and `keyword_index.obsolete_rfcs(path)`
  (design Decision 2). Verify with tests that the pairs round-trip, that RFC 5246 can map to two
  replacing RFCs, and that an index without the table raises `IndexUnavailableError` naming the path
  and `rfc-ingest`.
- [x] 1.3 In `ingest.py`, collect the pairs from every corpus RFC's text, keeping only those where both
  RFCs are in the corpus, and pass them to `build_index`. Verify with an ingestion test on a small
  corpus that a replaced RFC is recorded, that an RFC obsoleted only from outside the corpus is not,
  and that an `Updates:` relationship is not.
- [x] 1.4 Update `ARCHITECTURE.md` for this group: the ingestion workflow and its diagram, the index's
  tables in Public interfaces, and `parse_obsoletes` and `obsolete_rfcs` in Internal interfaces. Leave
  the check line unchanged. Verify that `pytest tests/test_docs.py` passes.

## 2. Status-aware ranking in retrieval

- [x] 2.1 Add `named_rfcs(question) -> frozenset[int]` (design Decision 4). Verify with tests for each
  scenario of "Keep the RFCs a question names": one RFC, `RFC 2616 and rfc7230`, `RFCs 7231, 7232 or
  7233`, `RFC-7540`, `RFC 7230/7231`, a bare number giving nothing, and a question with no RFC.
- [x] 2.2 Add `STATUS_WINDOW = 20` and the pure `demote_obsolete(results, obsolete, named)` (design
  Decision 3). Verify with tests on hand-made results: the 7540/9113 scenario, the order kept within
  each group, a named obsolete RFC staying among the current ones, fewer than 5 current results, and
  results past the 20th left in order.
- [x] 2.3 Add `status_aware: bool | None = None` to `retrieve()`, `STATUS_AWARE = False`, and
  `method_name(method, status_aware)` (design Decision 5). Retrieve `max(limit, STATUS_WINDOW)` from
  the method when the step is on. Verify with tests: off returns the method's results exactly; on works
  for `vector`, `keyword` without Ollama, and `hybrid`; limit 5 equals the first 5 of limit 20 with the
  step on; an index without status raises `IndexUnavailableError` before calling Ollama when the step
  is on; and `method_name` gives `vector` and `vector+status`.
- [x] 2.4 Update `ARCHITECTURE.md` for this group: the question-answering workflow and its diagram,
  and `retrieve`, `named_rfcs`, `demote_obsolete`, `method_name`, `STATUS_AWARE` and `STATUS_WINDOW` in
  Internal interfaces. Verify that `pytest tests/test_docs.py` passes.

## 3. Commands and scoring

- [x] 3.1 Add `--status-aware` and `--no-status-aware` to `rfc-search`, defaulting to `STATUS_AWARE`.
  Verify with tests that the default search equals a query's retrieval, that `--no-status-aware`
  returns the method's results, and that `--method keyword --status-aware` needs no Ollama.
- [x] 3.2 In `score_retrieval.py`, add the same flags, compute stale exposure from the index's status
  (design Decision 6), show it per `stale-trap` question and beside the trap rate, and name the method
  with `method_name` on the first line. Verify with tests for the "Report the stale exposure" and
  "Score with status-aware ranking on or off" scenarios, including `hybrid+status` with the fusion
  settings.
- [x] 3.3 In `score_answers.py`, record `retrieval_method` with `method_name` for the default setting.
  Verify with a test that a run file records the default's name and that older run files are still read.
- [x] 3.4 Document the flags in `docs/usage.md`, and stale exposure and the flags in
  `docs/evaluation.md`. Update `ARCHITECTURE.md`'s Public interfaces rows for `rfc-search` and
  `score_retrieval.py`, and their sections in Internal interfaces. Verify that `pytest
  tests/test_docs.py` passes.

## 4. Measure on the real index

- [x] 4.1 Confirm that Ollama has `nomic-embed-text` (digest `0a109f422b47...`) and `llama3.2` (digest
  `a80c4f17acd5`). If either is missing or different, stop and ask the owner before pulling anything.
- [x] 4.2 Rebuild the index with `rfc-ingest`. Verify that it records the obsolete pairs listed in the
  exploration (for example 7540 by 9113, 5246 by 8446 and 9846, 793 and 6528 by 9293), and no pair for
  RFC 1122, 5961 or 6066, which are only updated.
- [x] 4.3 Run `score_retrieval.py --no-status-aware`. Verify that every rank matches the `vector`
  section of `eval/experiments/compare-fusion-2026-12-05.txt`, and that stale exposure is 9/9, or
  explain each difference before going on.
- [x] 4.4 Run `score_retrieval.py --status-aware`, and `--method hybrid --status-aware` for
  information. Save the three reports and a comparison table (hit@1, hit@5, MRR, stale exposure, trap
  rate and per-kind hit@5) as `eval/experiments/compare-status-<date>.txt`, stating the rule from
  design Decision 7 at the top. Verify that the file names no home directory.
- [x] 4.5 Apply the rule in design Decision 7 and record the outcome, with the questions whose rank or
  exposure changed, in a new "Status-aware ranking" section of `docs/evaluation.md`. Verify that
  `pytest tests/test_docs.py` passes.

## 5. Set the default (only if the rule passes)

- [x] 5.1 If the rule passed, set `STATUS_AWARE = True`, and update the tests and docs that assume the
  step is off by default. Verify that the full test suite passes. If the rule failed, mark this task
  done with "Not applied: the rule failed", and change nothing.
- [x] 5.2 Add a key decision to `ARCHITECTURE.md` with status `New` and `-` for Last reviewed, linking
  `openspec/changes/add-status-aware-ranking/design.md`: obsolete RFCs are moved below current ones by
  a stable partition of the first 20, unless named, with status read from `Obsoletes:` headers. Record
  whether it is on by default. If the outcome touches the vector-search decision's assumption, set
  that row to `Review needed` with the reason. Verify that `pytest tests/test_docs.py` passes.

## 6. Answer scores for the default ranking

- [x] 6.1 Run `python -m scripts.score_answers` with `llama3.2`. Compare its citations, abstention and
  stale citations with the vector run `answers-20261204T231936Z.jsonl` (18/33 cited, 5/7 declined, 4/9
  stale). If any answer is an error outcome, stop and report it. Keep the run in the data directory,
  and report its totals in the pull request.

## 7. Roadmap and changelog

- [x] 7.1 In `docs/roadmap.md`, mark step 3's change 5 complete with its outcome. Verify that `pytest
  tests/test_docs.py` passes.
- [x] 7.2 Add `CHANGELOG.md` entries under [Unreleased]. Under Added: `rfc-search --status-aware` and
  `--no-status-aware`, the same flags and stale exposure in `score_retrieval.py`. Under Changed:
  `rfc-ingest` records which RFCs are obsolete, so the index must be rebuilt, and, only if group 5
  applied, queries rank obsolete RFCs below current ones unless the question names them. Verify that
  the entries sit under the existing headings.

## 8. Final checks

- [x] 8.1 Run the full test suite, pre-commit and `openspec validate add-status-aware-ranking
  --strict`, and verify that they pass.

## Workflow follow-up

- Open a pull request from `add-status-aware-ranking`, with the comparison table, the rule's outcome
  and the answer run's citation, abstention and stale-citation totals in its description. The `test`,
  `quality` and `secrets` checks must pass, and `archive-check` is expected to fail until the archive.
- The repository owner reviews the code, and CI runs on the pull request. Any changes are made in
  this change, before the archive.
- Archive the change on the same branch as the last step, which completes it. In the same commit,
  repoint the Source link in `ARCHITECTURE.md` from `openspec/changes/add-status-aware-ranking/` to the
  archived path, and check that `pytest tests/test_docs.py` passes.
- The repository owner then merges once CI still passes, so that the code, the specs and the archive
  land as one commit on `main`.
