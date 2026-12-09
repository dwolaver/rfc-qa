# Tasks

## 1. Revisions

- [x] 1.1 Reword `rfc5246-replaced` to "Why was TLS 1.2 replaced?", keeping its ID, sections and
  facts. Verify with `python scripts/score_retrieval.py` that it still loads and is scored.
- [x] 1.2 Split `tcp-three-way-handshake` fact 1, `http-problem-details-format` fact 3,
  `websocket-open-close` fact 1 and `cookies-management` fact 3 into one-claim facts, each with a
  quote from its section, agreed with the owner. Verify that `score_retrieval.py` finds every quote.

## 2. New questions

Each question is drafted by the owner for a suggested RFC and kind, reviewed as design Decision 1
describes, and added once agreed. Mark a task done when its kind reaches its target.

- [x] 2.1 8 `direct` questions (8/8).
- [x] 2.2 8 `multi-section` questions (8/8).
- [x] 2.3 7 `stale-trap` questions (7/7).
- [x] 2.4 8 `version-specific` questions (8/8), most of them naming a version rather than an RFC.
- [x] 2.5 16 `partial` questions (16/16), each gap checked with `rfc-search`.
- [x] 2.6 13 `out-of-corpus` questions (13/13), mixing far, near and how-to questions.
- [x] 2.7 Check the whole set: 100 questions, the counts by kind above, at most 300 facts, and
  `pytest tests/scripts/test_score_retrieval.py` and `python scripts/score_retrieval.py` pass.
  Re-check every fact, old and new: each quote is on one line of its RFC; no cited RFC is obsoleted
  by another in the corpus unless the question is `version-specific` or the section is listed as
  obsolete; every `replaced_by` matches the `Obsoletes:` headers; and each fact states one claim
  without a qualifier a grader could fail on. Changes are agreed with the owner.

## 3. Docs and changelog

- [x] 3.1 Update the golden set's counts in `ARCHITECTURE.md` and the length of a run in
  `docs/evaluation.md`. Verify with `pytest tests/test_docs.py`.
- [x] 3.2 Add one `CHANGELOG.md` entry under [Unreleased] → Changed: the golden set grows to 100
  questions, with `partial` questions and more of every kind, and the disputed facts are split.
  Verify that it sits under the existing Changed heading.

## 4. Final checks

- [x] 4.1 Run `pytest`, `pre-commit run --all-files` with the venv on `PATH`, and
  `openspec validate grow-golden-set --strict`. Verify that all pass.

## Workflow follow-up

- After apply, the repository owner reviews the change and CI runs on the pull request. Any changes
  are made before archive, in this change.
- Archive the change on the same branch as the last step, which completes it.
- The repository owner then merges once CI still passes, so that the data, docs and archive land
  as one commit on `main`.
- The next change rescores v0.4.0 on the new set, with a new `evaluation-baselines` requirement
  for a rescored release.
