## ADDED Requirements

### Requirement: Bound the whole call to Anthropic's API

When the provider is `anthropic`, the service SHALL stop asking Anthropic's API once the configured
deadline, `llm.anthropic.deadline_seconds`, has passed since the call began, whether it is waiting
for a reply, reading one, or waiting between tries. It SHALL then close the connection and fail the
query with the model unavailable error code, naming the setting. The packaged configuration SHALL
set the deadline to 30 seconds and each try's timeout to 15 seconds.

#### Scenario: Trickling reply

- **WHEN** Anthropic's API sends a reply one byte every 20 seconds, so that no single wait reaches the try's timeout
- **THEN** the query fails with the model unavailable error code at the deadline, and the message names `llm.anthropic.deadline_seconds` and its value

#### Scenario: Hung connection retried within the deadline

- **WHEN** the first try gets no reply and the second is answered at once
- **THEN** the first try ends at its 15-second timeout, and the query succeeds with the second try's answer, before the deadline

#### Scenario: Tries that would run past the deadline

- **WHEN** every try gets no reply
- **THEN** the query fails at the deadline with the model unavailable error code, and no try is started after it

#### Scenario: Tries counted at the deadline

- **WHEN** the deadline passes during the second try
- **THEN** the message says 2 tries, or gives no number

#### Scenario: Answer without the RFCs

- **WHEN** an answer without the RFCs is asked of Anthropic and its reply trickles
- **THEN** it fails with the model unavailable error code at the same deadline

#### Scenario: Prompt answer unaffected

- **WHEN** Anthropic's API answers within the deadline
- **THEN** the query succeeds, as it would with no deadline

#### Scenario: Deadline missing or out of range

- **WHEN** `llm.anthropic.deadline_seconds` is missing, 0, negative, infinite or not a number
- **THEN** the response is a failure with the configuration error code, naming `llm.anthropic.deadline_seconds`, and the model is not called

## MODIFIED Requirements

### Requirement: Retry a busy Anthropic API

When Anthropic's API replies that it is rate-limited, overloaded or has a server error, or doesn't
reply within the configured timeout, or can't be reached, the service SHALL ask again up to two more
times, waiting longer each time, or as long as the API asks where that is at most 8 seconds, as long
as the deadline on the whole call allows. When the tries run out, or the API asks for a longer wait,
the query SHALL fail with the model unavailable error code.

#### Scenario: Overloaded once

- **WHEN** Anthropic's API replies once that it is overloaded, then answers
- **THEN** the query succeeds with that answer

#### Scenario: Still failing after the retries

- **WHEN** Anthropic's API returns a server error on all three tries
- **THEN** the response is a failure with the model unavailable error code, describing the last problem

#### Scenario: Short wait asked

- **WHEN** Anthropic's API replies once that it is rate-limited, asking for a wait of 6 seconds, then answers
- **THEN** the service waits about 6 seconds and the query succeeds

#### Scenario: Long wait asked

- **WHEN** Anthropic's API asks for a wait of more than 8 seconds, in seconds, milliseconds or as a date, even while saying to retry
- **THEN** the service doesn't ask again, and the query fails at once with the model unavailable error code

#### Scenario: Wait that can't be read

- **WHEN** the wait the API gives isn't a number or a date
- **THEN** the service retries after its own wait of at most 8 seconds

#### Scenario: Wait cut short by the deadline

- **WHEN** a retry's wait would end after the deadline
- **THEN** the query fails at the deadline with the model unavailable error code, without asking again
