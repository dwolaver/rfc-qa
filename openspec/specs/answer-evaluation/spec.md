# answer-evaluation Specification

## Purpose

Measures the answers the service returns for the golden question set: whether they cite the
sections that answer each question, avoid obsolete ones, and decline questions the corpus doesn't
answer. Each run is saved so that it can be compared and graded later.

## Requirements

### Requirement: Score each golden question through the query interface

Answer scoring SHALL ask every question in the golden set through the service's query entry point,
with the configuration and data directory it would use for a user. It SHALL check the golden set and
its labels against the index first, as retrieval scoring does, and score nothing if either check
fails.

#### Scenario: Every question is asked

- **WHEN** answer scoring runs against a valid golden set and index
- **THEN** each question in the set, including `out-of-corpus` questions, is answered through the query entry point once

#### Scenario: Missing label stops the run

- **WHEN** an expected or obsolete section has no chunk in the index
- **THEN** answer scoring reports each missing section with its question, asks no question, and exits with status 1

### Requirement: Score an answerable question by its citations

For a question that isn't `out-of-corpus`, answer scoring SHALL give the outcome `correct` when a
citation matches an expected section, `wrong-cite` when the answer cites none, `abstained` when the
response is not found, `rejected` when the model's answer was rejected, and `error` when the query
failed. A citation SHALL match a section only when its RFC number and section number are the same.

#### Scenario: Correct citation

- **WHEN** the answer cites a section listed in the question's expected sections
- **THEN** the outcome is `correct`

#### Scenario: Answer that cites no expected section

- **WHEN** the response is found but none of its citations is an expected section
- **THEN** the outcome is `wrong-cite`

#### Scenario: Rejected answer on an answerable question

- **WHEN** the response is not found and marks the model's answer as rejected
- **THEN** the outcome is `rejected`, not `abstained`

### Requirement: Score an out-of-corpus question by whether it answered

For an `out-of-corpus` question, answer scoring SHALL give the outcome `abstained` when the response
is not found and the answer wasn't rejected, `answered` when the response is found, `rejected` when
the model's answer was rejected, and `error` when the query failed. Only `abstained` SHALL count as
correct.

#### Scenario: Correct abstention

- **WHEN** an `out-of-corpus` question's response is not found and its answer wasn't rejected
- **THEN** the outcome is `abstained`, which counts as correct

#### Scenario: Rejected answer is not an abstention

- **WHEN** an `out-of-corpus` question's response is not found and marks the model's answer as rejected
- **THEN** the outcome is `rejected`, which doesn't count as correct

### Requirement: Attribute each miss to retrieval or generation

For an answerable question whose outcome isn't `correct`, answer scoring SHALL give the cause
`retrieval` when no expected section ranked within the configured retrieval limit when the question
was retrieved with passage retrieval, and `generation` when one did. It SHALL read the limit from the
query configuration rather than assume it.

#### Scenario: Correct section never reached the model

- **WHEN** an answerable question misses and its first expected section ranks below the retrieval limit, or not at all in the first 20 results
- **THEN** its cause is `retrieval`

#### Scenario: Correct section reached the model

- **WHEN** an answerable question misses and an expected section ranks within the retrieval limit
- **THEN** its cause is `generation`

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

### Requirement: Report the answer scores

Answer scoring SHALL report, for each question, its ID, kind, retrieval rank, outcome, cause, stale
citation and the number of its expected sections it cited out of those listed. It SHALL then report
the share of answerable questions `correct`, overall and by kind; the misses by cause; stale
citations out of `stale-trap` questions; correct abstentions out of `out-of-corpus` questions;
abstentions out of answerable questions; and rejected answers and errors out of all questions.

#### Scenario: Report after a run

- **WHEN** answer scoring finishes every question
- **THEN** it prints the per-question table followed by the totals and the totals by kind

#### Scenario: Cited count for a multi-section question

- **WHEN** a question lists three expected sections and its answer cites two of them
- **THEN** its row shows the cited count as `2/3`

### Requirement: Save each run

Answer scoring SHALL write each run to a JSON Lines file, one line at a time as each question
finishes. The first line SHALL record the model and its digest, the Ollama address, the retrieval
method and limit, the commit and whether the working tree had changes, the golden set and the start
time. Each later line SHALL record one question's ID, kind, retrieval rank, full response and scores.
A run file saved before the retrieval method was recorded SHALL still be read wherever a run file is
read.

#### Scenario: Default run file

- **WHEN** answer scoring runs without `--output`
- **THEN** it writes the run to a new timestamped file under `eval-runs` in the data directory, and prints its path

#### Scenario: Named run file

- **WHEN** answer scoring runs with `--output FILE`
- **THEN** it writes the run to `FILE`

#### Scenario: Commit unknown

- **WHEN** the commit can't be read because `git` isn't available or the directory isn't a repository
- **THEN** the run records the commit as unknown and goes on

#### Scenario: Retrieval method recorded

- **WHEN** answer scoring runs while passage retrieval uses vector search
- **THEN** the run file's first line records the retrieval method as `vector`

#### Scenario: Run file without a method

- **WHEN** a run file saved before this change, such as the v0.3.0 baseline's, is judged or given to the `grades` command
- **THEN** it is read as before

### Requirement: Run answer scoring locally against the model

Answer scoring SHALL choose the index's data directory as the commands do, and the query
configuration as the query entry point does. Before the first question it SHALL confirm that Ollama
is reachable and has the configured model, and exit with status 1 if not. It SHALL NOT be part of the
automated checks, and SHALL exit with status 0 once it has scored every question, whatever the
results.

#### Scenario: Model not available

- **WHEN** Ollama can't be reached, or doesn't have the configured model, when answer scoring starts
- **THEN** it reports the problem, asks no question, and exits with status 1

#### Scenario: Scored run

- **WHEN** every question has been asked and scored
- **THEN** answer scoring exits with status 0, however many questions it got wrong

### Requirement: Stop a run that can't continue

During a run, a query that fails because the model's output was invalid SHALL be recorded as an
`error` outcome, and the run SHALL go on. A query that fails because the model, the index or the
configuration became unavailable SHALL stop the run with status 1, keeping the questions already
saved.

#### Scenario: One invalid model response

- **WHEN** one query fails with `MODEL_INVALID_RESPONSE`
- **THEN** that question's outcome is `error`, and the remaining questions are asked

#### Scenario: Ollama stops during a run

- **WHEN** a query fails with `MODEL_UNAVAILABLE` partway through a run
- **THEN** answer scoring stops, exits with status 1, and the run file keeps every question answered before it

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

### Requirement: Leave unanswered questions unjudged

Judging SHALL NOT send to the judge model a question whose answer scoring outcome is `abstained`,
`rejected` or `error`, or any `out-of-corpus` question. A question that isn't `out-of-corpus` and was
not answered SHALL get the correctness outcome `not attempted`.

#### Scenario: Abstained answer

- **WHEN** an answerable question's outcome in the run is `abstained`
- **THEN** no judge call is made for it, and its correctness outcome is `not attempted`

#### Scenario: Out-of-corpus question

- **WHEN** a run's question is `out-of-corpus`
- **THEN** no judge call is made for it, and it is left out of the correctness totals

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

### Requirement: Give each judged question a correctness outcome

Judging SHALL give a judged question the outcome `wrong` when any fact is `contradicted`, `correct`
when every fact is `stated`, `partial` when some are `stated` and the rest `missing`, and
`incomplete` when every fact is `missing`. A question with a `judge-error` fact and no contradiction
SHALL get the outcome `judge-error`.

#### Scenario: Contradiction outweighs stated facts

- **WHEN** an answer states two of its facts and contradicts the third
- **THEN** its outcome is `wrong`

#### Scenario: Some facts stated

- **WHEN** an answer states one of its two facts and leaves out the other
- **THEN** its outcome is `partial`

#### Scenario: Judge error without a contradiction

- **WHEN** one fact is `judge-error` and the others are `stated`
- **THEN** the question's outcome is `judge-error`

### Requirement: Report answer correctness

Judging SHALL report, for each question, its ID, kind, answer scoring outcome, correctness outcome
and its facts stated out of its facts. It SHALL then report the share of answerable questions with
each correctness outcome, overall and by kind, and the facts `stated`, `missing`, `contradicted` and
`judge-error` out of all facts judged.

#### Scenario: Report after judging

- **WHEN** judging finishes every question in the run
- **THEN** it prints the per-question table followed by the outcome totals, the totals by kind and the fact totals

### Requirement: Save each judged run

Judging SHALL write a JSON Lines file, one line at a time as each question finishes. The first line
SHALL record the run file it judged, that run's model and digest, the judge model and its digest, the
golden set and the start time. Each later line SHALL record one question's ID, outcome and, for each
fact, its statement, verdict and reason.

#### Scenario: Default judged file

- **WHEN** judging runs without `--output`
- **THEN** it writes next to the run file, in a file named for the run and the judge model, and prints its path

#### Scenario: Two judges on one run

- **WHEN** a run is judged once with each of two judge models
- **THEN** each judge's verdicts are written to a separate file, and neither replaces the other

### Requirement: Run the judge locally

Judging SHALL use the Ollama address from the query configuration and a judge model named by a flag
or, without one, the default judge. Before the first fact it SHALL confirm that Ollama has the judge
model, and exit with status 1 if not. A judge that becomes unavailable SHALL stop the run with status
1, keeping the questions already saved. Judging SHALL NOT be part of the automated checks.

#### Scenario: Judge model not pulled

- **WHEN** Ollama doesn't have the judge model when judging starts
- **THEN** judging reports the model, makes no judge call, and exits with status 1

#### Scenario: Judged run

- **WHEN** every question has been judged
- **THEN** judging exits with status 0, whatever the outcomes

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

### Requirement: Compare a judge with hand grades

Judging SHALL compare a judged file with a grading sheet for the same run, and report how many facts
they agree on, a table of the judge's verdicts against the hand grades, the share of hand-graded
`contradicted` facts the judge also marked `contradicted` with its count, and each disagreement with
the judge's reason.

#### Scenario: Sheet for a different run

- **WHEN** the judged file and the grading sheet name different runs
- **THEN** judging reports the mismatch, compares nothing, and exits with status 1

#### Scenario: Ungraded entry

- **WHEN** an entry in the grading sheet has no verdict, or one that isn't a verdict
- **THEN** judging reports the entry, compares nothing, and exits with status 1

#### Scenario: Fact changed since grading

- **WHEN** a grading sheet entry's fact text no longer matches that fact in the golden set
- **THEN** judging reports the entry as needing a new grade, compares nothing, and exits with status 1

### Requirement: Pass a judge that agrees with the hand grades

A comparison SHALL pass a judge when it agrees with the hand grades on at least 85% of facts and marks
`contradicted` at least 80% of the facts graded `contradicted`. The default judge SHALL be one that
passed against the committed hand grades. A comparison SHALL exit with status 0 whether or not the
judge passes.

#### Scenario: Agreement high, contradictions missed

- **WHEN** a judge agrees on 90% of facts but marks only 3 of 6 graded contradictions as `contradicted`
- **THEN** the comparison reports that the judge fails, giving both measures and `3/6`

#### Scenario: Both measures met

- **WHEN** a judge agrees on 88% of facts and marks 5 of 6 graded contradictions as `contradicted`
- **THEN** the comparison reports that the judge passes

#### Scenario: No graded contradictions

- **WHEN** no fact in the grading sheet is graded `contradicted`
- **THEN** the comparison reports contradiction recall as not measurable, and that the judge fails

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

### Requirement: Carry hand grades over to a new run

Writing a grading sheet SHALL accept an earlier, graded sheet to carry verdicts from. An entry SHALL
take the earlier sheet's verdict when the earlier sheet grades the same fact, with the same wording,
of the same question, and that question's answer is the same, word for word, as the answer the earlier
sheet graded. Every other entry SHALL be left ungraded.

#### Scenario: Unchanged answer

- **WHEN** a question's answer in the new run is the same, word for word, as its answer in the earlier sheet, and its facts haven't changed
- **THEN** each of its entries in the new sheet has the earlier verdict

#### Scenario: Changed answer

- **WHEN** a question's answer in the new run differs from its answer in the earlier sheet
- **THEN** each of its entries in the new sheet is left ungraded

#### Scenario: Question answered for the first time

- **WHEN** a question abstained in the earlier run and is answered in the new run
- **THEN** each of its entries in the new sheet is left ungraded

#### Scenario: Fact reworded

- **WHEN** a key fact's wording in the golden set differs from its wording in the earlier sheet
- **THEN** that fact's entry in the new sheet is left ungraded, and the other facts of the question keep their earlier verdicts

### Requirement: Report the grades carried over

A sheet written with grades carried over SHALL name both the run it was written for and the sheet its
verdicts came from, and the command SHALL report how many entries it carried over and how many are
left to grade.

#### Scenario: Counts reported

- **WHEN** a sheet is written with 70 entries, 52 of them carried over
- **THEN** the command reports that it carried over 52 grades and that 18 entries are left to grade

### Requirement: Carry grades over only from a valid sheet

An earlier sheet with an ungraded or misspelled verdict, or with two entries for the same fact of the
same question, SHALL be rejected, naming each such entry, with no sheet written and exit status 1. A
sheet written for a run with no facts to grade SHALL still be a sheet that can be carried over from.

#### Scenario: Earlier sheet not fully graded

- **WHEN** the earlier sheet has an entry whose verdict is empty
- **THEN** the command names that entry, writes no sheet, and exits with status 1

#### Scenario: Earlier sheet grading a fact twice

- **WHEN** the earlier sheet has two entries for the same fact of the same question
- **THEN** the command names the later entry, writes no sheet, and exits with status 1

#### Scenario: Carrying over from a sheet with no facts

- **WHEN** a run in which every question abstained gets a sheet, and a later run's sheet carries over from it
- **THEN** both sheets are written, and every entry of the later one is left ungraded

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
