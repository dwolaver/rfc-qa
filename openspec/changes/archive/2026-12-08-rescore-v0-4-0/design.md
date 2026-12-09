# Design

## Context

See proposal.md for why. Today:

- `record-baseline-v0-4-0` set the pattern this change follows. Its run and retrieval scores came
  from a `git worktree` at the tag, with `PYTHONPATH` set to the worktree's `src`. Its sheet was made
  with `sheet --from` an earlier sheet, the owner graded it, and `grades` produced the correctness
  report.
- `git diff v0.4.0 d834f70 -- src` is empty: the package code at the merge of the new set is the
  tag's. Since the tag, only `scripts/score_answers.py`, `scripts/score_retrieval.py` and their
  tests changed, to read and report the new set's format.
- `sheet --from` carries a verdict when the question ID, the fact's wording and the answer are all
  the same, word for word. 63 of the new set's 274 graded facts keep their wording from the v0.4.0
  sheet.
- The index in the data directory is the one the v0.4.0 baseline used: `nomic-embed-text` with
  digest `0a109f422b47`, 5,261 chunks, a target of 1,100 tokens and at most 1,760 characters per
  chunk. Nothing that builds it has changed since the tag, and the corpus is fixed.
- `docs/evaluation.md` estimates both run lengths by scaling from 40 questions and 88 facts: "two to
  three minutes" for 100 questions, and "7 to 14 minutes" for a 12 to 27B judge on 274 facts.

## Goals / Non-Goals

**Goals:**

- A starting point on the 100-question set for the rest of step 4, measuring the code that v0.4.0
  released.
- Correctness from the owner's hand grades of the run that the section reports.

**Non-Goals:**

- Comparing the rescore with the v0.4.0 section, on all questions or on the 40 they share. On the
  shared questions the code, model and index are the same, so the answers are too, and a comparison
  would only measure the changes to the facts.
- Grading with a judge, and measuring how long a judge takes.

## Decisions

### 1. Run from the merge of the new set, not the tag

The run and the retrieval scores come from a clean `git worktree` at `d834f70`, with `PYTHONPATH`
set to the worktree's `src`. Before the run, `git diff --quiet v0.4.0 d834f70 -- src` must succeed,
as the spec requires. The run's header then records `d834f70` and a clean working tree, and the
section names both that commit and the tag.

*Alternative:* the tag's code with the new scripts copied in. The run header would record the tag
but a changed working tree, and nobody could reproduce the run from one commit.

*Alternative:* this branch's commit. Its working tree holds the change's own files while the run is
made, so the run would record a changed working tree.

### 2. Reuse the index after checking it

Nothing that builds the index has changed since the tag, so the index the v0.4.0 baseline used is
what `rfc-ingest` builds at `d834f70`. Before the run, check that its metadata names
`nomic-embed-text` with digest `0a109f422b47`, a target of 1,100 tokens and 1,760 characters per
chunk, and that it holds 5,261 chunks and records obsolete RFCs. If any check fails, rebuild it with
the worktree's `rfc-ingest` first.

*Alternative:* always rebuild. It gives the same index, and takes as long as an ingestion.

### 3. Carry grades from the v0.4.0 sheet

Make the sheet with `sheet RUN --from eval/baselines/v0.4.0/answers-20261206T003617Z.grades.toml`,
the latest grades of the original questions. A fact whose wording changed, and every fact of a new
question, starts empty. Apply pauses until the owner has graded every fact, and then `grades SHEET
RUN` must exit 0 before the report is written.

*Alternative:* carry from the calibration sheet as well. The v0.4.0 sheet already holds every
verdict that carried from it and still applies.

### 4. A rescored section without a comparison

The section is named "v0.4.0, rescored on 100 questions" and goes above the v0.4.0 section. It keeps
the v0.4.0 section's headings, except that "Compared with v0.3.0" becomes "Not comparable with
v0.4.0", and "What the scores show" becomes "What the rescore shows". The v0.4.0 section links to
`#what-the-scores-show`, and a heading of that name above it would take the anchor. The first part
says the two sections measure the same code on different golden sets, and
summarises how the set changed: 40 questions became 100, the `partial` kind was added with gap
facts, facts were split or trimmed, and `rfc5246-replaced` was reworded. The tables by kind gain a
`partial` row, and the correctness part reports gap facts as the scripts do.

"What was measured" names `d834f70`, the `v0.4.0` tag and that `src/` is the same at both, along
with everything the v0.4.0 section records. Retrieval scoring and the answer run use the default
`vector+status` method, so the retrieval method and embedding model rows are the same as v0.4.0's.

### 5. Measure the answer run with the model loaded

Before timing, load `llama3.2` with one query, so that the time excludes loading the model, as the
sentence in `docs/evaluation.md` says. Then time the full answer run, wall clock, and round the
result to the nearest minute, or half minute under five, in the sentence. The judge's estimated run
length is removed rather than measured: no judge is used for baselines, none passed calibration, and
none is installed.

## Risks / Trade-offs

- [The original questions' answers differ from the v0.4.0 run's] → Generation runs at temperature 0
  with the same code, model and index, so they should match. If some don't, fewer grades carry over
  and the owner grades more; the sheet is made from this run whatever happens, so the grades fit the
  run reported.
- [Up to 274 facts to grade by hand] → At least 211 need grading. That's within the owner's budget of
  300 per baseline, and apply pauses at that task.
- [The scripts changed since the tag] → Only the scoring and reporting changed, not how questions are
  asked: `score_answers.py` calls the package code at `src/`, which is the tag's. The section says
  which commit's scripts scored it.
- [One person's grades are the only correctness measure] → As for v0.4.0, the section names the
  sheet, whose header holds the grading rules.

## Migration Plan

None. Nothing installed changes.
