# Spec Delta

## ADDED Requirements

### Requirement: Report correctness from hand grades

Judging SHALL report a run's answer correctness from a grading sheet's hand grades, without a judge
model or Ollama. The report SHALL have the same per-question table and totals as a judge's report,
and SHALL name the sheet the verdicts came from. It SHALL exit with status 0 after a report.

#### Scenario: Report for the graded run

- **WHEN** correctness is reported for the run a fully graded sheet was written for
- **THEN** each answered question's outcome comes from its hand grades, the totals are printed, and the exit status is 0

#### Scenario: Unanswered questions

- **WHEN** an answerable question in the run abstained
- **THEN** it is reported as `not attempted`, as a judge's report does

### Requirement: Match hand grades to the run's answers

A report from hand grades SHALL accept a run other than the one the sheet was written for only when
each graded answer is the same, word for word, as that question's answer in the run. Otherwise it
SHALL report each question whose answer differs, report nothing else, and exit with status 1.

#### Scenario: Another run with the same answers

- **WHEN** a run differs from the graded run but every answered question's answer is the same as the graded answer
- **THEN** the report is made from the hand grades, and says that the answers match the graded run's

#### Scenario: An answer changed

- **WHEN** one question's answer in the run differs from its graded answer
- **THEN** it reports that question, reports no correctness, and exits with status 1

### Requirement: Require hand grades for every judged fact

A report from hand grades SHALL require a valid verdict for every key fact of every answered question
that isn't `out-of-corpus`, each with the fact's current wording. If any is missing, ungraded or
graded for different wording, it SHALL report each such fact, report nothing else, and exit with
status 1.

#### Scenario: Answered question without grades

- **WHEN** the run has an answered question that the sheet has no entries for
- **THEN** it reports the question, reports no correctness, and exits with status 1

#### Scenario: Fact changed since grading

- **WHEN** a sheet entry's fact no longer matches that fact in the golden set
- **THEN** it reports the entry as needing a new grade, reports no correctness, and exits with status 1
