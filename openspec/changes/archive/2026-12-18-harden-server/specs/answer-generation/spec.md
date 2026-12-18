# Spec Delta

## ADDED Requirements

### Requirement: Report the tries really made

A failure after asking Anthropic's API SHALL state no number of tries other than the number made.
When the failure is for a wait longer than 8 seconds, its message SHALL say so and give the wait
asked.

#### Scenario: Gave up at once

- **WHEN** the first reply is rate-limited and asks for a wait of 60 seconds
- **THEN** the message says 1 try and that a wait of 60 seconds was asked, more than the 8 allowed

#### Scenario: All tries used

- **WHEN** all three tries fail with a server error or can't connect
- **THEN** the message says 3 tries

#### Scenario: Told not to retry

- **WHEN** the first reply is a server error that says not to retry
- **THEN** the message says 1 try

## MODIFIED Requirements

### Requirement: Retry a busy Anthropic API

When Anthropic's API replies that it is rate-limited, overloaded or has a server error, or doesn't
reply within the configured timeout, or can't be reached, the service SHALL ask again up to two more
times, waiting longer each time, or as long as the API asks where that is at most 8 seconds. When
the tries run out, or the API asks for a longer wait, the query SHALL fail with the model
unavailable error code.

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
