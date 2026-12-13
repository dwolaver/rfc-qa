# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: Run the judge locally`
- TO: `### Requirement: Run the judge`

## MODIFIED Requirements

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

## ADDED Requirements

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
