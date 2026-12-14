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
finishes. The first line SHALL record the answer model's provider, the model, and its digest for an
Ollama model or the version its provider reports for a hosted one, the Ollama address, the retrieval
method and limit, the commit and whether the working tree had changes, the golden set and the start
time. Each later line SHALL record one question's ID, kind, retrieval rank, full response and scores.
A run file saved before the retrieval method or the answer model's provider was recorded SHALL still
be read wherever a run file is read.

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

#### Scenario: Hosted answer model recorded

- **WHEN** answer scoring runs with a hosted candidate whose provider reports the version `model-2026-12-01`
- **THEN** the first line records the provider, the model named, the reported version and the candidate's reasoning and temperature settings, and no digest

#### Scenario: Run file without a provider

- **WHEN** a run file whose first line names no answer model provider is read
- **THEN** it is read as a run answered by an Ollama model

#### Scenario: Configured Anthropic model recorded

- **WHEN** answer scoring runs without `--answer-model` and the configured provider is `anthropic`
- **THEN** the first line records `anthropic` as the provider, the configured model, the version Anthropic reports, its thinking and effort settings and its output limit, and no digest

### Requirement: Run answer scoring against the model

Answer scoring SHALL choose the index's data directory as the commands do, and the query
configuration as the query entry point does. It SHALL answer with the configured model, Anthropic's
or Ollama's, or with a hosted candidate a flag names by provider and model. Before the first
question it SHALL confirm the answer model can be used, and exit with status 1 if not. It SHALL
NOT be part of the automated checks, and SHALL exit with status 0 once every question is scored,
whatever the results.

#### Scenario: Model not available

- **WHEN** the configured provider is `ollama`, and Ollama can't be reached or doesn't have the configured model when answer scoring starts
- **THEN** it reports the problem, asks no question, and exits with status 1

#### Scenario: Scored run

- **WHEN** every question has been asked and scored
- **THEN** answer scoring exits with status 0, however many questions it got wrong

#### Scenario: Hosted candidate named

- **WHEN** answer scoring runs with `--answer-model anthropic:MODEL`
- **THEN** every question is answered through the query entry point by that model at Anthropic, and the configured model is not called

#### Scenario: Provider not offered

- **WHEN** `--answer-model` names a provider other than `anthropic`, `openai` or `google`, or has no model after the provider
- **THEN** answer scoring lists the providers it offers, asks no question, and exits with status 1

#### Scenario: Configured Anthropic model

- **WHEN** answer scoring runs without `--answer-model` and the configured provider is `anthropic`
- **THEN** it sends the check request to the configured model, then answers every question through the query entry point with that model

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
SHALL record the run file it judged, that run's model and digest, the judge's provider, the judge
model, the golden set and the start time. For an Ollama judge it SHALL record the model's digest, and
for a hosted judge the model version the provider reports, its address and the reply format. Each later line
SHALL record one question's ID, outcome and, for each fact, its statement, verdict and reason.

#### Scenario: Default judged file

- **WHEN** judging runs without `--output`
- **THEN** it writes next to the run file, in a file named for the run and the judge model, and prints its path

#### Scenario: Two judges on one run

- **WHEN** a run is judged once with each of two judge models
- **THEN** each judge's verdicts are written to a separate file, and neither replaces the other

#### Scenario: Another provider's judged file

- **WHEN** judging runs without `--output`, and the default file holds verdicts from a judge at another provider with the same model name
- **THEN** judging names the file and `--output`, makes no judge call, leaves the file as it was, and exits with status 1

#### Scenario: Hosted judge recorded

- **WHEN** a run is judged by a hosted judge whose provider reports the model version `mistral-large-4-0`
- **THEN** the first line records the provider, the model named, the reported version `mistral-large-4-0`, the provider's address and the reply format, and no digest

#### Scenario: Judged file from before hosted judges

- **WHEN** a judged file whose first line names no provider is given to `compare`
- **THEN** it is read as an Ollama judge's file, as before

### Requirement: Run the judge

Judging SHALL use the default judge, or the judge model a flag names, in Ollama unless a flag names a
hosted provider. An Ollama judge SHALL use the Ollama address from the query configuration. Before the
first fact judging SHALL confirm that the judge can be used, and exit with status 1 if not. A judge
that becomes unavailable SHALL stop the run with status 1, keeping the questions already saved.
Judging SHALL NOT be part of the automated checks.

#### Scenario: Judge model not pulled

- **WHEN** Ollama doesn't have the judge model when judging starts
- **THEN** judging reports the model, makes no judge call, and exits with status 1

#### Scenario: Judged run

- **WHEN** every question has been judged
- **THEN** judging exits with status 0, whatever the outcomes

#### Scenario: Judge model named without a provider

- **WHEN** judging is given a judge model and no provider
- **THEN** the judge is that model in Ollama, whatever the default judge's provider is

#### Scenario: Provider named without a model

- **WHEN** judging is given a provider and no judge model
- **THEN** it reports that a provider needs a model, makes no judge call, and exits with status 1

### Requirement: Write a grading sheet for hand grades

Judging SHALL write, for a run, a grading sheet with one entry per fact it would judge, gap facts
included. Each entry SHALL identify the question and the fact, show the question, the answer and the
fact for reading, and leave the verdict empty for a person to fill in with `stated`, `missing` or
`contradicted`. The sheet's header SHALL say what each verdict means for a key fact and for a gap
fact. When questions are named, the sheet SHALL hold only their entries.

#### Scenario: Sheet for a run

- **WHEN** a grading sheet is written for a run with 30 answered questions and 70 key facts among them
- **THEN** the sheet has 70 entries with empty verdicts, and names the run it was written for

#### Scenario: Sheet with a partial question

- **WHEN** a grading sheet is written for a run whose answered questions include a `partial` question with two key facts and a gap
- **THEN** the sheet has three entries for that question, the last of them the gap fact, and its header explains the gap verdicts

#### Scenario: Sheet for named questions

- **WHEN** a grading sheet is written for a run with two questions named, each answered with three key facts
- **THEN** the sheet has those six entries only, and names the run and the questions it was limited to

#### Scenario: Named question not in the run

- **WHEN** a named question wasn't answered in the run, or isn't in the golden set
- **THEN** no sheet is written, the question is reported, and the command exits with status 1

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
passed against the hand grades of the v0.4.0 rescore, `answers-20261209T013830Z.grades.toml`, in
each of two separate judged runs of that run file. A comparison SHALL exit with status 0 whether or
not the judge passes.

#### Scenario: Agreement high, contradictions missed

- **WHEN** a judge agrees on 90% of facts but marks only 3 of 6 graded contradictions as `contradicted`
- **THEN** the comparison reports that the judge fails, giving both measures and `3/6`

#### Scenario: Both measures met

- **WHEN** a judge agrees on 88% of facts and marks 5 of 6 graded contradictions as `contradicted`
- **THEN** the comparison reports that the judge passes

#### Scenario: No graded contradictions

- **WHEN** no fact in the grading sheet is graded `contradicted`
- **THEN** the comparison reports contradiction recall as not measurable, and that the judge fails

#### Scenario: Bar on the v0.4.0 rescore

- **WHEN** a judge's verdicts on the v0.4.0 rescore agree on 221 of 259 facts and catch 20 of the 24 graded contradictions
- **THEN** the comparison reports that the judge passes

#### Scenario: One of two runs fails

- **WHEN** a judge passes in one judged run of the v0.4.0 rescore and fails in the other
- **THEN** it isn't made the default judge

#### Scenario: Version changed between the two runs

- **WHEN** a hosted judge passes both runs, but its provider reported a different model version in each
- **THEN** it isn't made the default judge, because the two runs didn't measure one model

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

### Requirement: Call a hosted judge directly

Judging SHALL offer a fixed set of hosted judge providers, each called at its own address through an
OpenAI-compatible chat API, never through a service that routes one model name to several hosts. A
hosted judge SHALL get the same messages and verdict rules as an Ollama
judge, except that a provider without JSON Schema output SHALL get one more message giving the reply's
form.

#### Scenario: Provider not offered

- **WHEN** judging names a provider that isn't in the set
- **THEN** it lists the providers it offers, makes no judge call, and exits with status 1

#### Scenario: Same request as an Ollama judge

- **WHEN** a hosted judge is asked about a fact
- **THEN** its messages are the ones an Ollama judge gets for that fact, and its reply is read with the same verdict rules

#### Scenario: Provider without JSON Schema

- **WHEN** a judge whose provider offers only JSON mode is asked about a fact
- **THEN** its messages are an Ollama judge's with one more message giving the reply's form, and the judged file records that reply format

### Requirement: Choose a hosted provider's address

A hosted provider's address SHALL default to the one the provider publishes for all customers, and an
environment variable named for the provider SHALL replace it. A provider whose address depends on the
customer's account SHALL have no default.

#### Scenario: Address replaced

- **WHEN** a provider's address variable is set
- **THEN** the judge's requests go to that address, and the judged file records it

#### Scenario: Provider without a default address

- **WHEN** a provider has no default address and its address variable isn't set
- **THEN** judging names the variable, makes no judge call, and exits with status 1

### Requirement: Keep a hosted judge's key secret

A hosted judge's API key SHALL be read from an environment variable named for its provider. Judging
SHALL NOT write the key to a judged file, print it, or log it, even with `-v`.

#### Scenario: Key not set

- **WHEN** judging names a hosted provider and its key variable isn't set
- **THEN** judging names the variable, makes no judge call, and exits with status 1

#### Scenario: Key kept out of the output

- **WHEN** a run is judged by a hosted judge with `-v`
- **THEN** neither the judged file nor anything printed or logged contains the key

#### Scenario: Provider repeats the key

- **WHEN** a provider's error message, or its reply to the check request, contains the key
- **THEN** the message printed shows `***` in place of the key

### Requirement: Check a hosted judge before the first fact

Before the first fact, judging SHALL send a hosted judge one check request about a built-in example,
and SHALL go on only when the reply is a verdict. It SHALL take the model version to record from that
reply. A rejected key, an unknown model, a refused request or a reply that isn't a verdict SHALL stop
judging with status 1 before the judged file is written.

#### Scenario: Key rejected

- **WHEN** the provider rejects the key in the check request
- **THEN** judging reports that the key was rejected, writes no judged file, and exits with status 1

#### Scenario: Model unknown

- **WHEN** the provider doesn't have the named model
- **THEN** judging reports the model and the provider, writes no judged file, and exits with status 1

#### Scenario: Check reply isn't a verdict

- **WHEN** the check request's reply can't be read as a verdict with a reason
- **THEN** judging reports the reply, writes no judged file, and exits with status 1

### Requirement: Retry a busy hosted judge

When a hosted judge replies that it is rate-limited or has a server error, or doesn't reply within
the judge's timeout, judging SHALL wait and ask again, up to a fixed number of tries. When the tries
run out it SHALL stop the run with status 1, keeping the questions already saved.

#### Scenario: Rate-limited once

- **WHEN** a hosted judge replies once that it is rate-limited, then gives a verdict
- **THEN** the fact gets that verdict, and judging goes on

#### Scenario: Provider keeps failing

- **WHEN** a hosted judge returns a server error on every try for one fact
- **THEN** judging stops with status 1, and the judged file keeps every question judged before it

### Requirement: Warn when the default judge's model changes

The default judge SHALL record the model version it was calibrated with. When judging with the default
judge, if the provider reports a different version, judging SHALL say so before the first fact and go
on, and the judged file SHALL record the reported version.

#### Scenario: Provider updated the model

- **WHEN** the default judge was calibrated as version A and the check request reports version B
- **THEN** judging prints that the judge's version changed from A to B and that its verdicts aren't calibrated, then judges the run

### Requirement: Check a hosted answer model before the first question

Before the first question, answer scoring SHALL send a hosted answer model, a named candidate or the
configured Anthropic model, one check request with a built-in question and passage, and SHALL go on
only when the reply is a structured answer. It SHALL take the version to record from that reply. A
rejected key, an unknown model, a refused request or a reply that isn't a structured answer SHALL
stop answer scoring with status 1 before the run file is written.

#### Scenario: Key rejected

- **WHEN** the provider rejects the key in the check request
- **THEN** answer scoring reports that the key was rejected, writes no run file, and exits with status 1

#### Scenario: Model unknown

- **WHEN** the provider doesn't have the named model
- **THEN** answer scoring reports the model and the provider, writes no run file, and exits with status 1

#### Scenario: Check reply isn't an answer

- **WHEN** the check request's reply isn't the structured answer
- **THEN** answer scoring reports the reply, writes no run file, and exits with status 1

#### Scenario: Configured model's key rejected

- **WHEN** the configured provider is `anthropic` and Anthropic rejects the key in the check request
- **THEN** answer scoring reports that the key was rejected, writes no run file, and exits with status 1

### Requirement: Keep an answer model's key secret

A hosted answer model's API key, a named candidate's or the configured Anthropic model's, SHALL be
read from an environment variable named for its provider. Answer scoring SHALL NOT write the key to a
run file, print it, or log it, even with `-v`, and SHALL show `***` in its place in any message from
the provider that contains it.

#### Scenario: Key not set

- **WHEN** answer scoring names a hosted candidate and its provider's key variable isn't set
- **THEN** it names the variable, asks no question, and exits with status 1

#### Scenario: Key kept out of the output

- **WHEN** a run is answered by a hosted candidate with `-v`
- **THEN** neither the run file nor anything printed or logged contains the key

#### Scenario: Provider repeats the key

- **WHEN** a provider's error message contains the key
- **THEN** the message printed shows `***` in place of the key

#### Scenario: Check reply repeats the key

- **WHEN** a hosted answer model's reply to the check request isn't an answer and contains the key
- **THEN** the reply printed with the failure shows `***` in place of the key

#### Scenario: Configured model's key not set

- **WHEN** answer scoring runs without `--answer-model`, the configured provider is `anthropic` and `ANTHROPIC_API_KEY` isn't set
- **THEN** it names the variable, asks no question, writes no run file, and exits with status 1

### Requirement: Retry a busy hosted answer model

When a hosted candidate replies that it is rate-limited or has a server error, or doesn't reply
within the configured timeout, answer scoring SHALL wait and ask again, up to a fixed number of
tries. When the tries run out, the query SHALL fail as model-unavailable, which stops the run.

#### Scenario: Rate-limited once

- **WHEN** a hosted candidate replies once that it is rate-limited, then answers
- **THEN** the question is scored on that answer, and the run goes on

#### Scenario: Provider keeps failing

- **WHEN** a hosted candidate returns a server error on every try for one question
- **THEN** answer scoring stops with status 1, and the run file keeps every question answered before it

### Requirement: Record a hosted answer model's tokens

For each question a hosted answer model answers, a named candidate or the configured Anthropic model,
the run file SHALL record the input tokens and the billed output tokens its provider reports,
reasoning tokens included, and the time the call took.

#### Scenario: Tokens recorded

- **WHEN** a provider reports 2,400 input tokens and 180 output tokens, 40 of them reasoning, for a question
- **THEN** that question's line records 2,400 input tokens and 180 output tokens

#### Scenario: Configured model's tokens recorded

- **WHEN** the configured Anthropic model's reply reports 2,551 input tokens and 150 output tokens for a question
- **THEN** that question's line records 2,551 input tokens and 150 output tokens

### Requirement: Choose the leader by facts stated

A comparison of answer models SHALL read one judged run for each candidate, judged by the same judge
model and version on the same golden set, and SHALL count the key facts each candidate's answers
state. The leader SHALL be the candidate with the most. It SHALL refuse to compare runs judged by
different judges or on different golden sets.

#### Scenario: Leader found

- **WHEN** three candidates' runs state 180, 171 and 150 of 259 facts
- **THEN** the candidate with 180 is the leader

#### Scenario: Judges differ

- **WHEN** two candidates' runs were judged by different judge models or versions
- **THEN** the comparison names both judges, compares nothing, and exits with status 1

### Requirement: Pass a quality win only by the sign test

The leader SHALL win on quality only when it beats every other candidate. It beats a candidate when,
over the answerable questions, more of them have more facts stated by the leader than by that
candidate, with a two-sided exact sign test on those questions at p ≤ 0.05. Questions where the two
state the same number, or where either has a judge error, SHALL be left out of that test.

#### Scenario: Leader beats both

- **WHEN** the leader states more facts than one candidate on 28 questions and fewer on 8, and more than the other on 30 and fewer on 7
- **THEN** both tests pass, and the leader wins on quality

#### Scenario: Leader doesn't beat one

- **WHEN** the leader states more facts than a candidate on 20 questions and fewer on 14
- **THEN** that test doesn't pass, and the leader doesn't win on quality

### Requirement: Break a tie by cost per question

When the leader doesn't win on quality, the comparison SHALL choose the cheapest per question among
the leader and the candidates it doesn't beat. Cost per question SHALL be each run's recorded input
and output tokens at the prices in a prices file, over every question asked. When candidates tie for
the most facts stated, each SHALL be a leader. It SHALL refuse to compare a candidate with no price.

#### Scenario: Cheaper candidate not beaten

- **WHEN** the leader doesn't beat a candidate whose cost per question is lower
- **THEN** that candidate wins, and the comparison says it won on cost with no measurable difference in quality

#### Scenario: Beaten candidate is cheaper

- **WHEN** the leader beats the cheapest candidate but not a second one, which costs more than the leader
- **THEN** the leader wins on cost, among the leader and the second candidate

#### Scenario: Price missing

- **WHEN** the prices file has no price for one candidate's model
- **THEN** the comparison names the model, chooses nothing, and exits with status 1

### Requirement: Check a quality win with hand grades

When the leader wins on quality, the comparison SHALL name the questions that decided each test, for
hand grading. Given hand grades for those questions, it SHALL use them in place of the judge's
verdicts and test again. The leader's win SHALL stand only if it still beats every candidate.
Otherwise, cost SHALL decide among the leader and the candidates it no longer beats.

#### Scenario: Win confirmed by hand grades

- **WHEN** the leader still beats both candidates with the hand grades in place of the judge's
- **THEN** the leader wins on quality, and the comparison says the hand grades confirmed it

#### Scenario: Win lost on hand grades

- **WHEN** with the hand grades in place, the leader no longer beats one candidate
- **THEN** the cheaper of the leader and that candidate wins, on cost

### Requirement: Report the other answer measures for information

The comparison SHALL report, for each candidate and for any reference run it is given, the facts
stated, the answerable questions citing an expected section, the out-of-corpus questions declined,
the median time per question and the cost per question. A reference run SHALL NOT be a candidate.

#### Scenario: Reference run

- **WHEN** a `llama3.2` run is given as a reference
- **THEN** its measures are reported beside the candidates', and it is never the leader or the winner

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
