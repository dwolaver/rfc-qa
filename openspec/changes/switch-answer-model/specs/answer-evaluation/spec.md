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
