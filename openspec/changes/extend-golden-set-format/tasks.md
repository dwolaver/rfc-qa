# Tasks

## 1. The golden set's format

- [x] 1.1 In `scripts/score_retrieval.py`, add the `partial` kind to `KINDS` before `out-of-corpus`,
  and a `gap` field to `Question`. Require a non-empty `gap` on `partial` questions and reject it on
  every other kind. Forbid obsolete sections and replacing RFCs on `partial`, as for `direct`
  (design Decisions 1 and 6). Verify with tests in `tests/scripts/test_score_retrieval.py` for a
  valid `partial` question, a `partial` question without a gap, a gap on a `direct` question and a
  `partial` question with an obsolete section, each error naming the question.
- [x] 1.2 Raise `MAX_KEY_FACTS` to 5, and reject a `partial` question whose key facts and gap
  together are more than five (design Decision 5). Verify with tests for five key facts (accepted),
  six (rejected), and a `partial` question with four key facts and a gap (accepted) or five and a gap
  (rejected).
- [x] 1.3 Add a method on `Question` that returns the facts to grade: its key facts, then, for a
  `partial` question, the gap fact "The answer says the RFCs don't answer <gap>" with no section or
  quote (design Decision 2). Verify with a test that a `partial` question's last fact is its gap fact
  and that other questions return their key facts unchanged.
- [x] 1.4 Check that retrieval scoring scores a `partial` question by its expected sections and
  reports it in its own row by kind, and that `score_retrieval.py` doesn't check the gap against the
  index. Verify with a test, and that `python -m scripts.score_retrieval` on the current golden set
  gives the same scores as before.

## 2. Stale citations

- [x] 2.1 In `scripts/score_answers.py`, read the index's obsolete RFCs once, and mark a stale
  citation when a `stale-trap` answer cites any section of one of them (design Decision 7). Verify
  with tests for a labelled obsolete section, an unlabelled section of an obsolete RFC, and a
  `version-specific` answer citing an obsolete RFC (not marked).
- [x] 2.2 Check that a `partial` question is scored like any answerable question: a citation outcome,
  a cause for a miss, and `abstained` counted among answerable questions declined. Verify with a
  test.

## 3. Grading the gap

- [x] 3.1 In `scripts/judge_answers.py`, use the facts-to-grade method wherever key facts are judged,
  written to a sheet, carried over, required by `grades` or compared, so a `partial` question's gap
  fact is graded last. Verify with tests: a sheet for a run with a `partial` question has its gap
  fact as the last entry, `grades` rejects a sheet whose gap fact is ungraded, and a gap fact's grade
  carries over when the answer and gap are unchanged.
- [x] 3.2 Send a gap fact to the judge with the question, the answer, the gap fact and the meaning
  of each verdict for a gap, without an RFC quote, and leave `JUDGE_SYSTEM_PROMPT` unchanged (design
  Decisions 3 and 4). Verify with a test against the fake Ollama server that the gap request has no
  quote and says `contradicted` means the answer answered the gap, and that a key-fact request is
  unchanged.
- [x] 3.3 Add the gap verdicts to `SHEET_HEADER`: `stated` when the answer says it can't answer that
  part from the RFCs, `missing` when it leaves that part out without saying so, and `contradicted`
  when it answers that part anyway. Verify with a test that a written sheet's header has them.
- [x] 3.4 Check that correctness outcomes and fact totals count gap facts like key facts. Verify with
  tests for the three scenarios in the spec: gap `stated` with every key fact stated gives `correct`,
  gap `contradicted` gives `wrong`, and gap `missing` gives `partial`.

## 4. Documentation

- [x] 4.1 In the header of `eval/golden.toml`, add the `partial` kind and its `gap` field, change
  "one to three" key facts to one to five, and state the one-claim rule. Change no question. Verify
  that `git diff` touches only comment lines.
- [x] 4.2 In `docs/evaluation.md`, update the key-fact count, the table of kinds, and how to add a
  question: the one-claim rule, with the SYN example split into two facts, and how to write a
  `partial` question and check that no corpus RFC answers its gap. Describe the new stale-citation
  rule and the gap verdicts where stale citations and verdicts are explained. Verify with
  `pytest tests/test_docs.py`.
- [x] 4.3 Update `ARCHITECTURE.md` where it describes what this change touches: the golden set's
  fields table (`kind`, `gap`, key facts up to 5), the answer-scoring workflow's stale-citation step,
  and the judging workflow's facts, including the gap fact. Set the golden set's key decision to
  `Review needed`, since its format changes, and leave the check line as it is.
  Verify with `pytest tests/test_docs.py`.
- [x] 4.4 Add an entry to `CHANGELOG.md` under `[Unreleased]`, under Changed: golden questions can
  list up to five key facts, a new `partial` kind tests questions the RFCs answer only in part, and
  stale citations now count any citation of an obsolete RFC. Verify that it sits under the existing
  heading.

## 5. Final checks

- [x] 5.1 Run `pytest`, `pre-commit run --all-files` with the venv on `PATH`, and
  `openspec validate extend-golden-set-format --strict`. Verify that all pass.

## Workflow follow-up

- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are
  made in this change, before the archive.
- Archive the change on the same branch as the last step, which updates the `retrieval-evaluation`
  and `answer-evaluation` specs and makes the change complete.
- The repository owner then merges once CI still passes, so that the code, the specs and the archive
  land as one commit on `main`.
- The next change grows the golden set, revises `rfc5246-replaced` and the four disputed facts, and
  rescores v0.4.0 on the larger set.
