# Design

## Context

See proposal.md for why. Today:

- `record-baseline-v0-3-0` set the pattern. The run was made in a `git worktree` at the release tag,
  with `PYTHONPATH` set to the worktree's `src`, and saved with `--output` into
  `eval/baselines/v0.3.0/`. Retrieval scoring ran in the same worktree. `judge_answers.py grades`
  turned hand grades into the correctness report.
- `judge_answers.py sheet RUN --from SHEET` writes a grading sheet for a run, carrying over the
  verdicts of every answer that is the same, word for word. Against the baseline run it carries 6
  of the 88 facts, from the 2 answers that match the graded run's.
- An answer run's header records the answer model and digest, `retrieval_method`, the commit and
  `working_tree_changed`. The index's `metadata` table records the embedding model, its digest, its
  prefixes and the chunk settings.
- Retrieval scoring reports hit@1, hit@5, MRR, the trap rate and stale exposure, overall and by kind.
- The current index was built from the `add-status-aware-ranking` working tree, a few minutes before
  that change's commit, and records which RFCs are obsolete.

## Goals / Non-Goals

**Goals:**

- A v0.4.0 baseline that `git checkout v0.4.0` reproduces, with correctness from hand grades of the
  run it reports.
- A comparison that shows what step 3 changed, without changing the v0.3.0 section.

**Non-Goals:**

- Recording the embedding model in the run file's header. The index already records it, and the
  report takes it from there.
- Grading with a judge, even as a check on the hand grades.

## Decisions

### 1. Release first, then the baseline at the tag

The release branch follows `docs/releasing.md`: the `/update-architecture v0.4.0` drift check, the
changelog and the version, a pull request, the merge, the tag and the pre-release. This change's
apply starts only once `v0.4.0` exists, and the branch is rebased onto `main` first. The run and the
retrieval scores come from a worktree at the tag, as for v0.3.0, so the run header records the tag's
commit and a clean working tree.

*Alternative:* a baseline of `main` before the release. It wouldn't be reproducible from a tag, and
the release would follow a baseline of code it doesn't name.

### 2. Reuse the index only if nothing it depends on changed

Before the run, compare the commit that built the current index with the tag, over
`src/rfc_qa/config/`, `src/rfc_qa/ingestion/` and `src/rfc_qa/retrieval/keyword_index.py`. If none
of them changed, the index is what `rfc-ingest` builds at the tag, and the run uses it. Otherwise,
rebuild it with the worktree's `rfc-ingest` first. The index doesn't record the commit that built
it, so the commit is inferred from when the index was built. If that can't be pinned to a commit,
rebuild. Either way, check that its metadata names
`nomic-embed-text` with digest `0a109f422b47` before running.

*Alternative:* always rebuild. It takes as long as the last ingestion and gives the same index when
nothing changed.

### 3. A new sheet beside the run, graded by the owner

Make the sheet with `sheet RUN --from eval/calibration/answers-20261128T144235Z.grades.toml
--output eval/baselines/v0.4.0/<run>.grades.toml`. `--from` keeps the verdicts of any answer that
matches the graded run's, so only the answers that changed need grading. Apply pauses here until the
owner has graded every fact. Then `grades SHEET RUN` must exit 0 before the report is written.

The sheet sits beside its run, not in `eval/calibration/`, because it grades the baseline run, not a
calibration run. v0.3.0's section, which names the calibration sheet, stays as it is.

### 4. The comparison uses each baseline's own reported totals

The table takes every v0.3.0 number from the v0.3.0 section, so nothing about v0.3.0 is measured
again. Shares are shown with their counts, because their denominators can differ: v0.3.0 graded 78
facts of the 29 questions it answered, and v0.4.0 grades the facts of the questions its run answers.
Stale exposure is new, so v0.3.0's cell reads "not recorded", as the spec requires. The text says
that step 3 changed retrieval only, from keyword search to vector search with status-aware ranking,
with the same model, golden set and chunking, so the differences come from retrieval.

### 5. Same layout as the v0.3.0 section

The section keeps v0.3.0's headings: what was measured, retrieval, citations and abstention, answer
correctness, what the scores show, rerunning it, and full output in collapsed blocks. "What was
measured" adds the retrieval method and the embedding model. The comparison goes after what was
measured, so readers see the change before the detail.

## Risks / Trade-offs

- [The tag's answers differ from the latest run's] → Expected for no question, since generation runs
  at temperature 0 and the retrieval is the same. The sheet is made from the tag's run whatever
  happens, so the grades always fit the run reported.
- [One person's grades are the only correctness measure] → As for v0.3.0, the section says the grades
  are the owner's and links to the sheet, whose header holds the grading rules.
- [Grading 88 facts takes a while] → Apply pauses at that task, and nothing after it depends on
  anything but the finished sheet.
- [The release changes something the run depends on] → Decision 2's check catches changes to the
  index, and the run is made at the tag in any case.

## Migration Plan

None. Nothing installed changes.
