# evaluation-baselines Specification

## Purpose

Keeps committed baselines of the evaluation scores, so that a change to retrieval, chunking or the
model can be compared with a fixed, reproducible starting point.

## Requirements

### Requirement: Keep the baselines in one document

The baselines SHALL be recorded in `docs/baselines.md`, one section per baseline, newest first. Each
section SHALL be named for the version it measures. A baseline SHALL NOT be changed after it is
recorded, except to correct an error, which the section SHALL then say.

#### Scenario: A later baseline

- **WHEN** a later baseline is recorded after v0.3.0
- **THEN** it is added as a new section above the v0.3.0 section, and the v0.3.0 section is unchanged

### Requirement: Record what a baseline measured

Each baseline SHALL record the commit it ran on and that the working tree was clean, the answer model
and its digest, the retrieval method as the scoring scripts name it, the embedding model and its
digest when retrieval uses one, the number of passages per query, the index's build settings, the
golden set's question count and SHA-256, and the date of the run.

#### Scenario: Reproducing a baseline

- **WHEN** someone wants to rerun a baseline
- **THEN** its section names the commit, the model digest, the index's build settings and the golden set's hash to rerun it with

#### Scenario: Retrieval by embedding

- **WHEN** a baseline's retrieval ranks by vector similarity
- **THEN** its section names the retrieval method, such as `vector+status`, and the embedding model and its digest, as the index records them

### Requirement: Record the three kinds of score

Each baseline SHALL record the retrieval scores, the answer scores for citations and abstention, and
the answer correctness scores, each overall and by kind of question, as the scoring scripts report
them.

#### Scenario: Scores in the v0.3.0 baseline

- **WHEN** someone reads the v0.3.0 baseline
- **THEN** it gives hit@1, hit@5, mean reciprocal rank and the trap rate; the citation, stale-citation, abstention and rejection totals; and the correctness outcomes and fact totals

### Requirement: Compare each baseline with the previous one

Each baseline after the first, except a rescored one, SHALL include a table of its overall totals
beside the previous baseline's: hit@1, hit@5, mean reciprocal rank, the trap rate, the share of
answerable questions citing an expected section, stale citations, out-of-corpus questions declined,
and correct answers and stated facts. A measure the previous baseline didn't record SHALL be shown as
not recorded, not worked out again. The section SHALL say what changed between the two releases.

#### Scenario: v0.4.0 beside v0.3.0

- **WHEN** someone reads the v0.4.0 baseline
- **THEN** it shows v0.4.0's totals beside v0.3.0's, such as hit@5 17/33 for v0.3.0, and says that step 3 of the roadmap changed retrieval between them

#### Scenario: A measure that is new

- **WHEN** a baseline reports stale exposure and the previous baseline doesn't
- **THEN** the comparison shows stale exposure as not recorded for the previous baseline

### Requirement: Say where correctness comes from

Each baseline SHALL say whether its correctness scores come from hand grades or from a judge model.
Scores from a judge model SHALL name the judge and its digest, and SHALL be labeled unvalidated unless
that judge passed calibration.

#### Scenario: Correctness from hand grades

- **WHEN** a baseline's correctness comes from hand grades
- **THEN** its section names the grading sheet and says that every graded answer matches the baseline run

#### Scenario: Correctness from a judge that didn't pass

- **WHEN** a baseline's correctness comes from a judge that didn't pass calibration
- **THEN** its section names the judge and its digest, and labels the correctness scores unvalidated

### Requirement: Commit each baseline's run

Each baseline SHALL be run with a clean working tree, on the commit its version's release tag points
to or, for a rescored baseline, on a commit whose `src/` is the tag's. Its answer run file SHALL be
committed in `eval/baselines/<version>/`, and its recorded paths SHALL name no home directory.

#### Scenario: The v0.3.0 run

- **WHEN** the v0.3.0 baseline is recorded
- **THEN** `eval/baselines/v0.3.0/` holds its run file, whose header names the commit that the `v0.3.0` tag points to and records a clean working tree

#### Scenario: The v0.4.0 rescore's run

- **WHEN** the v0.4.0 rescore is recorded
- **THEN** `eval/baselines/v0.4.0/` holds its run file beside the original run, and its header names the commit it ran on and records a clean working tree

### Requirement: Rescore a release when the golden set changes

A rescored baseline SHALL measure a released version on a golden set that changed after the release.
It SHALL run from a commit whose `src/` is identical to the release tag's, and its section SHALL name
that commit and the tag, and say that the package code is the same. It SHALL be a new section above
the version's earlier sections, named for the version and the golden set's question count.

#### Scenario: v0.4.0 on the 100-question set

- **WHEN** v0.4.0 is rescored on the 100-question golden set
- **THEN** a section named "v0.4.0, rescored on 100 questions" sits above the v0.4.0 section, which is unchanged, and it names the commit it ran on, the `v0.4.0` tag, and that `src/` is the same at both

#### Scenario: Package code that differs from the tag

- **WHEN** the commit's `src/` differs from the release tag's
- **THEN** its run isn't recorded as a rescore of that release

### Requirement: Say that a rescored baseline isn't comparable

Instead of a comparison table, a rescored baseline SHALL say that its scores aren't comparable with
the version's earlier section, because the golden set differs. The next baseline SHALL compare its
totals with the rescored baseline's, on the same golden set.

#### Scenario: Reading the rescore

- **WHEN** someone reads the v0.4.0 rescore
- **THEN** it has no table beside the v0.4.0 section's totals, and says that the two use different golden sets

#### Scenario: The baseline after a rescore

- **WHEN** the next release's baseline is recorded after the v0.4.0 rescore, on the 100-question set
- **THEN** its comparison table shows the rescore's totals as the previous baseline's
