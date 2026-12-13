# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: Run answer scoring locally against the model`
- TO: `### Requirement: Run answer scoring against the model`

## MODIFIED Requirements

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

### Requirement: Run answer scoring against the model

Answer scoring SHALL choose the index's data directory as the commands do, and the query
configuration as the query entry point does. It SHALL answer with the configured Ollama model, or
with a hosted candidate that a flag names as a provider and a model. Before the first question it
SHALL confirm that the answer model can be used, and exit with status 1 if not. It SHALL NOT be part
of the automated checks, and SHALL exit with status 0 once it has scored every question, whatever the
results.

#### Scenario: Model not available

- **WHEN** Ollama can't be reached, or doesn't have the configured model, when answer scoring starts
- **THEN** it reports the problem, asks no question, and exits with status 1

#### Scenario: Scored run

- **WHEN** every question has been asked and scored
- **THEN** answer scoring exits with status 0, however many questions it got wrong

#### Scenario: Hosted candidate named

- **WHEN** answer scoring runs with `--answer-model anthropic:MODEL`
- **THEN** every question is answered through the query entry point by that model at Anthropic, and the configured Ollama model is not called

#### Scenario: Provider not offered

- **WHEN** `--answer-model` names a provider other than `anthropic`, `openai` or `google`, or has no model after the provider
- **THEN** answer scoring lists the providers it offers, asks no question, and exits with status 1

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

## ADDED Requirements

### Requirement: Check a hosted answer model before the first question

Before the first question, answer scoring SHALL send a hosted candidate one check request with a
built-in question and passage, and SHALL go on only when the reply is a structured answer. It SHALL
take the version to record from that reply. A rejected key, an unknown model, a refused request or a
reply that isn't a structured answer SHALL stop answer scoring with status 1 before the run file is
written.

#### Scenario: Key rejected

- **WHEN** the provider rejects the key in the check request
- **THEN** answer scoring reports that the key was rejected, writes no run file, and exits with status 1

#### Scenario: Model unknown

- **WHEN** the provider doesn't have the named model
- **THEN** answer scoring reports the model and the provider, writes no run file, and exits with status 1

#### Scenario: Check reply isn't an answer

- **WHEN** the check request's reply isn't the structured answer
- **THEN** answer scoring reports the reply, writes no run file, and exits with status 1

### Requirement: Keep an answer model's key secret

A hosted candidate's API key SHALL be read from an environment variable named for its provider.
Answer scoring SHALL NOT write the key to a run file, print it, or log it, even with `-v`, and SHALL
show `***` in its place in any message from the provider that contains it.

#### Scenario: Key not set

- **WHEN** answer scoring names a hosted candidate and its provider's key variable isn't set
- **THEN** it names the variable, asks no question, and exits with status 1

#### Scenario: Key kept out of the output

- **WHEN** a run is answered by a hosted candidate with `-v`
- **THEN** neither the run file nor anything printed or logged contains the key

#### Scenario: Provider repeats the key

- **WHEN** a provider's error message contains the key
- **THEN** the message printed shows `***` in place of the key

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

For each question a hosted candidate answers, the run file SHALL record the input tokens and the
billed output tokens its provider reports, reasoning tokens included, and the time the call took.

#### Scenario: Tokens recorded

- **WHEN** a provider reports 2,400 input tokens and 180 output tokens, 40 of them reasoning, for a question
- **THEN** that question's line records 2,400 input tokens and 180 output tokens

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
