# Tasks

## 1. The five edits

- [x] 1.1 Reword `cert-revocation-ocsp`'s question and gap to the text in design Decision 1, keeping
  its ID, kind, expected sections and key facts. Verify with `rfc-search` (`--limit 20`) on the new
  question that no passage in the corpus says what an OCSP response reports about a certificate's
  status, and that each fact's quote is still found with `grep -F` on one line of its RFC.
- [x] 1.2 Reword `tls-sni-server-name` fact 2 to the text in design Decision 1, keeping its RFC,
  section and quote. Verify that the quote is still found with `grep -F` on one line of RFC 9325.
- [x] 1.3 Reword `rfc9110-login-required`'s question to the text in design Decision 1 and add RFC
  9110 §11.4 to its expected sections, keeping its ID, kind, other expected sections, obsolete
  sections and facts. Verify with `rfc-search` (`--limit 20`) which sections answer it, checking
  that 511 no longer fits it and that RFC 7235 still matches, so it stays `stale-trap`, and that the
  new quote is found with `grep -F` on one line of RFC 9110. Record its rank for the PR, as
  information only.
- [x] 1.4 Remove `http-status-code-429` fact 4 and `tls13-resumption` fact 4, keeping every
  expected section. Verify that each question keeps 3 facts.
- [x] 1.5 Check the whole set: 100 questions, 16 of each answerable kind and 20 out-of-corpus, and
  272 graded facts, 16 of them gap facts. Run `python scripts/score_retrieval.py` and
  `pytest tests/scripts/test_score_retrieval.py`, and verify that both pass and that only the five
  questions differ from `main` (`git diff eval/golden.toml`).
- [x] 1.6 Stop the two tests in `tests/scripts/test_judge_answers.py` that ran `grades` on the
  committed v0.4.0 rescore sheet from reading the live golden set, which no longer has that sheet's
  wording of two facts. `test_the_committed_v040_rescore_run_is_read_as_an_ollama_run` checks the
  committed run's header with `answer_provider` and `answer_model_label` only, and
  `test_a_hosted_run_is_named_by_its_provider` runs `grades` on the `judging` fixture's sheet and
  golden set. Verify that `pytest tests/scripts/test_judge_answers.py` passes.

## 2. Docs and changelog

- [x] 2.1 Add a note to `docs/evaluation.md`'s golden-set guidance, under "The kinds of question":
  the set was revised on 2026-12-14, five questions changed and two facts were removed, so results
  from before name 274 facts, and each run file records the set it was scored on. Verify with
  `pytest tests/test_docs.py`.
- [x] 2.2 Add one `CHANGELOG.md` entry under `[Unreleased]`, Changed: five golden questions are
  revised, where a correct answer from the corpus was graded wrong or a question had two right
  answers, and two facts a complete answer doesn't need are removed. Results from before used the
  earlier set. Verify that it sits under the existing Changed heading.
- [x] 2.3 Check whether ARCHITECTURE.md describes anything this change affects. It describes the
  golden set's format and kinds, not its questions or fact count, so no update is expected. Verify
  with `grep -n "274\|golden" ARCHITECTURE.md` that no statement there becomes wrong, and say so in
  the PR.

## 3. Final checks

- [x] 3.1 Run `RFC_QA_INSTALL_TESTS=1 pytest`, `pre-commit run --all-files` with the venv on
  `PATH`, and `openspec validate revise-golden-set --strict`. Verify that all pass, and that no
  committed file names a home directory.

## Workflow follow-up

- Work on the branch `revise-golden-set`. Open a pull request with the reworded questions' retrieval
  ranks in its description. The `test`, `quality` and `secrets` checks must pass, and
  `archive-check` is expected to fail until the archive.
- After apply, the repository owner reviews the change and CI runs on the pull request. Any changes
  are made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete. It has
  no delta specs to sync.
- The repository owner then merges as long as CI still passes, so the data, docs and archive land as
  one commit on `main`.
- The `release/v0.5.0` branch starts from `main` after this merge, so the tag carries the revised
  set.
