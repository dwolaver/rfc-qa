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
and its digest or, for a hosted model, its provider, the version it reported and its settings, the
retrieval method as the scoring scripts name it, the embedding model and its digest when retrieval
uses one, the number of passages per query, the index's build settings, the golden set's question
count and SHA-256, and the date of the run.

#### Scenario: Reproducing a baseline

- **WHEN** someone wants to rerun a baseline
- **THEN** its section names the commit, the model digest, the index's build settings and the golden set's hash to rerun it with

#### Scenario: Retrieval by embedding

- **WHEN** a baseline's retrieval ranks by vector similarity
- **THEN** its section names the retrieval method, such as `vector+status`, and the embedding model and its digest, as the index records them

#### Scenario: A hosted answer model

- **WHEN** a baseline's answers come from `claude-haiku-5-5` at Anthropic
- **THEN** its section names the provider, the version each run reported, the reasoning setting, the temperature and the output limit, and gives no digest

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
Scores from a judge model SHALL name the judge and its digest, or for a hosted judge its provider and
the version it reported, and SHALL be labeled unvalidated unless that judge passed calibration.

#### Scenario: Correctness from hand grades

- **WHEN** a baseline's correctness comes from hand grades
- **THEN** its section names the grading sheet and says that every graded answer matches the baseline run

#### Scenario: Correctness from a judge that didn't pass

- **WHEN** a baseline's correctness comes from a judge that didn't pass calibration
- **THEN** its section names the judge and its digest, and labels the correctness scores unvalidated

#### Scenario: Correctness from a hosted judge that passed

- **WHEN** a baseline's correctness comes from `mistral-large-4-0` at Mistral, which passed calibration
- **THEN** its section names the provider and the version the judge reported, and doesn't label the scores unvalidated

### Requirement: Commit each baseline's run

Each baseline SHALL be run with a clean working tree, on the commit its version's release tag points
to or, for a rescored baseline, on a commit whose `src/` is the tag's. Its answer run files, and the
judged files and grading sheets its correctness comes from, SHALL be committed in
`eval/baselines/<version>/`, and their recorded paths SHALL name no home directory.

#### Scenario: The v0.3.0 run

- **WHEN** the v0.3.0 baseline is recorded
- **THEN** `eval/baselines/v0.3.0/` holds its run file, whose header names the commit that the `v0.3.0` tag points to and records a clean working tree

#### Scenario: The v0.4.0 rescore's run

- **WHEN** the v0.4.0 rescore is recorded
- **THEN** `eval/baselines/v0.4.0/` holds its run file beside the original run, and its header names the commit it ran on and records a clean working tree

#### Scenario: The v0.5.0 runs

- **WHEN** the v0.5.0 baseline is recorded
- **THEN** `eval/baselines/v0.5.0/` holds its three run files, whose headers name the commit that the `v0.5.0` tag points to and record a clean working tree, with each run's judged file and hand-check sheet and the retrieval scores' output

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

### Requirement: Judge a baseline's runs from a clean commit

When a baseline's correctness comes from a judge, each judge run SHALL be made with a clean working
tree, from the release tag's commit or a later one, since judging doesn't change an answer. Its
judged file records that commit, and the section SHALL name it.

#### Scenario: Judging code newer than the tag

- **WHEN** the judge that records tokens is merged after the `v0.5.0` tag
- **THEN** the answer runs are made at the tag, each judge run from a later commit with a clean working tree, and the section names both commits

### Requirement: Run a hosted answer model three times

A baseline whose answer model is hosted SHALL make three answer runs, from the same commit, index and
configuration, and score retrieval once. Its section SHALL report each run's overall totals and,
for every answer and correctness figure, the median of the three.

#### Scenario: Three runs reported

- **WHEN** three runs state 150, 156 and 147 facts
- **THEN** the section gives each run's 150, 156 and 147, and reports 150 as the facts stated

#### Scenario: Retrieval measured once

- **WHEN** the three runs are made
- **THEN** the retrieval scores come from one scoring of retrieval, which the three runs share

### Requirement: Check a judge's contradicted verdicts by hand

When a baseline's correctness comes from a judge, the repository owner SHALL grade by hand every fact
the judge graded `contradicted`, in every run. The section SHALL report the judge's figures and the
hand-checked figures, in which the owner's grades replace the judge's verdicts on those facts, and
how many verdicts the hand check changed.

#### Scenario: A verdict the owner changes

- **WHEN** the judge graded a fact `contradicted` and the owner grades it `missing`
- **THEN** the hand-checked figures count it as missing, the judge's figures as contradicted, and the section counts it among the verdicts the hand check changed

#### Scenario: A contradicted verdict left unchecked

- **WHEN** a fact the judge graded `contradicted` has no hand grade
- **THEN** no hand-checked figures are reported until it is graded

### Requirement: Compare on what both golden sets share

When the golden set changed since the previous baseline, the comparison SHALL cover only the questions
whose wording, kind and labels are the same in both sets, and their facts whose wording is the same
in both. Both sides SHALL be worked out again on that common part, from each baseline's committed
files, and the section SHALL name each question and fact left out.

#### Scenario: v0.5.0 beside the v0.4.0 rescore

- **WHEN** the v0.5.0 baseline is compared with the v0.4.0 rescore, after `revise-golden-set`
- **THEN** both sides leave out `cert-revocation-ocsp` and `rfc9110-login-required`, whose wording changed, and three facts of `tls-sni-server-name`, `http-status-code-429` and `tls13-resumption`, and the section names them

#### Scenario: A golden set that didn't change

- **WHEN** the golden set is the same for both baselines
- **THEN** the comparison covers every question and fact, and nothing is worked out again

### Requirement: Work out a baseline's figures with a committed script

A baseline's medians, its hand-checked figures and the comparison's figures on the common part SHALL
come from a committed script that reads only committed files: the run files, judged files, grading
sheets, retrieval scores and golden sets. Run again on the same files, it SHALL give the same
figures. The trap rate and stale exposure, which run files don't record, SHALL be counted from each
baseline's committed per-question retrieval scores, less the questions left out.

#### Scenario: Checking the figures

- **WHEN** someone runs the script on the files `eval/baselines/v0.5.0/` and `eval/baselines/v0.4.0/` hold
- **THEN** it prints the figures the section reports, with no model call

#### Scenario: The trap rate on the common part

- **WHEN** the comparison leaves out `rfc9110-login-required`, a `stale-trap` question
- **THEN** each side's trap rate and stale exposure are counted over the other 15 `stale-trap` questions, from that side's committed retrieval scores

### Requirement: Say what a rerun needs

A baseline that calls a hosted model SHALL say which keys a rerun needs, by variable name and never by
value, and what its paid calls cost: the tokens each model's calls recorded, at the list prices on
the day of the runs, with where the prices came from. It SHALL say that a hosted model's answers vary
from run to run, so a rerun gives different figures.

#### Scenario: The v0.5.0 rerun notes

- **WHEN** someone reads how to rerun the v0.5.0 baseline
- **THEN** it names `ANTHROPIC_API_KEY` and `MISTRAL_API_KEY`, gives the cost of the answer runs and of the judge runs from their recorded tokens, and says that the answers vary between runs
