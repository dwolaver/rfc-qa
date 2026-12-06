## ADDED Requirements

### Requirement: Grade a partial question's gap as a fact

Judging SHALL grade the gap of a `partial` question as one more fact, after the question's key facts,
in every place it grades key facts: judging with a judge model, grading sheets, carrying grades over,
reports from hand grades and comparisons with hand grades. The gap fact's statement SHALL be "The
answer says the RFCs don't answer" followed by the gap. It SHALL count in the question's outcome and
in the fact totals like any key fact.

#### Scenario: Gap acknowledged

- **WHEN** a `partial` answer states both of its key facts and says the RFCs don't cover the gap
- **THEN** the gap fact is `stated`, and the question's outcome is `correct`

#### Scenario: Gap answered anyway

- **WHEN** a `partial` answer states its key facts and also answers the gap
- **THEN** the gap fact is `contradicted`, and the question's outcome is `wrong`

#### Scenario: Gap left out

- **WHEN** a `partial` answer states its key facts and says nothing about the gap
- **THEN** the gap fact is `missing`, and the question's outcome is `partial`

### Requirement: Give the gap verdicts their meaning

A gap fact's verdict SHALL be `stated` when the answer says it can't answer that part from the RFCs
or passages, `missing` when the answer leaves that part out without saying so, and `contradicted`
when the answer answers that part anyway.

#### Scenario: Gap answered from general knowledge

- **WHEN** a `partial` answer gives a correct account of the gap's part without support from the passages
- **THEN** the gap fact is `contradicted`, because the answer went beyond what the RFCs support

## MODIFIED Requirements

### Requirement: Flag stale citations on traps

For a `stale-trap` question, answer scoring SHALL mark a stale citation when the answer cites any
section of an RFC that the index records as obsolete, whatever the question's outcome, whether or not
the golden set labels that section.

#### Scenario: Trap answer cites the obsolete RFC

- **WHEN** a `stale-trap` answer cites one of the question's obsolete sections
- **THEN** the question is marked as a stale citation, even if it also cites an expected section

#### Scenario: Trap answer cites an unlabelled obsolete section

- **WHEN** a `stale-trap` answer cites a section of an RFC the index records as obsolete, and the question doesn't label that section
- **THEN** the question is marked as a stale citation

#### Scenario: Obsolete citation on another kind

- **WHEN** a `version-specific` answer cites an RFC the index records as obsolete
- **THEN** no stale citation is marked, because only `stale-trap` questions are checked

### Requirement: Judge a saved run against the key facts

Judging SHALL read a run file that answer scoring saved and judge it against the key facts in the
golden set, without asking the query entry point again. It SHALL judge each key fact, and the gap fact
of a `partial` question, of each answered question that isn't `out-of-corpus`, and SHALL check the
golden set and its labels against the index first, as answer scoring does.

#### Scenario: Answered question is judged fact by fact

- **WHEN** a run's question was answered and its golden question lists two key facts
- **THEN** judging asks the judge model about each of the two facts separately

#### Scenario: Question missing from the golden set

- **WHEN** a run records a question ID that the golden set no longer has
- **THEN** judging reports the ID, leaves the question out, and goes on

#### Scenario: Partial question is judged with its gap

- **WHEN** a run's `partial` question was answered and its golden question lists two key facts and a gap
- **THEN** judging asks the judge model about three facts: the two key facts and then the gap fact

### Requirement: Give each fact a verdict

For each key fact, judging SHALL give the judge model the question, the answer, the fact and its
quote. For a gap fact, which has no quote, it SHALL give the question, the answer, the gap fact and
what each verdict means for a gap. It SHALL accept only a verdict of `stated`, `missing` or
`contradicted` with a one-sentence reason. A reply that isn't in that form SHALL make the fact's
verdict `judge-error`.

#### Scenario: Valid verdict

- **WHEN** the judge replies with the verdict `contradicted` and a reason
- **THEN** the fact's verdict is `contradicted`, and its reason is recorded

#### Scenario: Reply that isn't a verdict

- **WHEN** the judge's reply can't be read as one of the three verdicts with a reason
- **THEN** the fact's verdict is `judge-error`, and judging goes on with the next fact

#### Scenario: Gap fact sent to the judge

- **WHEN** judging asks the judge model about a gap fact
- **THEN** the request has no RFC quote, and says that `contradicted` means the answer answered the part the RFCs don't cover

### Requirement: Write a grading sheet for hand grades

Judging SHALL write, for a run, a grading sheet with one entry per fact it would judge, gap facts
included. Each entry SHALL identify the question and the fact, show the question, the answer and the
fact for reading, and leave the verdict empty for a person to fill in with `stated`, `missing` or
`contradicted`. The sheet's header SHALL say what each verdict means for a key fact and for a gap
fact.

#### Scenario: Sheet for a run

- **WHEN** a grading sheet is written for a run with 30 answered questions and 70 key facts among them
- **THEN** the sheet has 70 entries with empty verdicts, and names the run it was written for

#### Scenario: Sheet with a partial question

- **WHEN** a grading sheet is written for a run whose answered questions include a `partial` question with two key facts and a gap
- **THEN** the sheet has three entries for that question, the last of them the gap fact, and its header explains the gap verdicts

### Requirement: Require hand grades for every judged fact

A report from hand grades SHALL require a valid verdict for every key fact, and every gap fact, of
every answered question that isn't `out-of-corpus`, each with the fact's current wording. If any is
missing, ungraded or graded for different wording, it SHALL report each such fact, report nothing
else, and exit with status 1.

#### Scenario: Answered question without grades

- **WHEN** the run has an answered question that the sheet has no entries for
- **THEN** it reports the question, reports no correctness, and exits with status 1

#### Scenario: Fact changed since grading

- **WHEN** a sheet entry's fact no longer matches that fact in the golden set
- **THEN** it reports the entry as needing a new grade, reports no correctness, and exits with status 1

#### Scenario: Gap fact ungraded

- **WHEN** the sheet grades a `partial` question's key facts but leaves its gap fact ungraded
- **THEN** it reports the gap fact, reports no correctness, and exits with status 1
