## ADDED Requirements

### Requirement: Record the judge's tokens

For each fact judged, the judged file SHALL record the input tokens and the output tokens the judge
reported for that fact's call: an Ollama judge's prompt and reply counts, and a hosted judge's usage.
A count the judge didn't report SHALL be recorded as null, and SHALL NOT stop the run.

#### Scenario: Hosted judge's tokens

- **WHEN** a hosted judge's reply for a fact reports 1,900 prompt tokens and 60 completion tokens
- **THEN** that fact's entry in the judged file records 1,900 input tokens and 60 output tokens

#### Scenario: Ollama judge's tokens

- **WHEN** an Ollama judge's reply for a fact reports a prompt count of 1,850 and a reply count of 45
- **THEN** that fact's entry records 1,850 input tokens and 45 output tokens

#### Scenario: No usage in the reply

- **WHEN** a judge's reply for a fact has a verdict but no token counts
- **THEN** that fact's verdict is recorded, its token counts are null, and judging goes on

### Requirement: Report the judge's tokens

After the correctness totals, judging SHALL print the run's total input and output tokens across the
facts it judged, and how many facts reported no token counts.

#### Scenario: Totals printed

- **WHEN** a run's 240 facts are judged and every reply reports its tokens
- **THEN** judging prints the sum of their input tokens and the sum of their output tokens, and that no fact lacked counts

#### Scenario: Some facts without counts

- **WHEN** 3 of a run's 240 judged facts reported no token counts
- **THEN** judging prints the totals of the other 237 and says that 3 facts reported none

### Requirement: Write a hand-check sheet from a judged file

`sheet RUN --contradicted JUDGED` SHALL write a grading sheet with an entry only for each fact that
judged file graded `contradicted`, gap facts included. The judged file SHALL be one that judged this
run, matched by the run's SHA-256. The sheet SHALL record the judged file it was written from and
that file's SHA-256. `grades` and `compare` SHALL refuse it as a limited sheet. It SHALL NOT be
combined with `--question`.

#### Scenario: Sheet of contradicted facts

- **WHEN** a judged file graded 5 of a run's facts `contradicted`, one of them a gap fact
- **THEN** the sheet has those 5 entries with empty verdicts, and names the run, the judged file and its SHA-256

#### Scenario: Judged file of another run

- **WHEN** the judged file records a run SHA-256 other than the run file's
- **THEN** no sheet is written, the mismatch is reported, and the command exits with status 1

#### Scenario: Nothing contradicted

- **WHEN** the judged file graded no fact `contradicted`
- **THEN** no sheet is written, judging says that there is nothing to check, and exits with status 0

#### Scenario: Hand-check sheet given to grades

- **WHEN** a sheet written with `--contradicted` is given to `grades` or `compare`
- **THEN** it is refused as a limited sheet, nothing is reported, and the command exits with status 1

#### Scenario: Combined with a question

- **WHEN** `sheet` is given both `--contradicted` and `--question`
- **THEN** it reports that they can't be combined, writes no sheet, and exits with status 1
