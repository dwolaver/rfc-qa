# answer-generation Specification

## Purpose

Produces an answer to an RFC question from passages retrieved from the index, with citations to
the RFC sections used, and reports clearly when the indexed RFCs don't answer the question.

## Requirements

### Requirement: Retrieve passages for a question

For a query, the service SHALL retrieve passages for the question with passage retrieval and pass
the top results, up to the configured retrieval limit, to the model. When retrieval returns no
passages, the service SHALL report the question as not found without calling the model.

#### Scenario: Passages retrieved

- **WHEN** a question matches chunks in the index
- **THEN** up to the configured limit of the best-ranked chunks are sent to the model

#### Scenario: No passages retrieved

- **WHEN** a question matches nothing in the index
- **THEN** the response is not found, and the model is not called

### Requirement: Answer only from the retrieved passages

For a query, the service SHALL instruct the model to answer using only the retrieved passages, and
to report whether they answer any part of the question. When the passages answer only part of it,
the service SHALL instruct the model to answer that part and to say, in the answer, which part the
passages don't answer. The model's output SHALL be structured, giving whether an answer was found,
the answer text, and the passages used.

#### Scenario: Passages answer the question

- **WHEN** the retrieved passages answer the question
- **THEN** the response is found, with the model's answer

#### Scenario: Passages answer part of the question

- **WHEN** the model is asked a question
- **THEN** its instructions tell it to answer the part of the question the passages answer, and to
  say which part they don't answer, rather than report that no answer was found

#### Scenario: Model answers part of the question

- **WHEN** the model reports an answer, with valid citations, that says which part of the question
  the passages don't answer
- **THEN** the response is found, with the model's answer, including what it says the passages don't
  answer

#### Scenario: Model reports no answer

- **WHEN** the model reports that the passages don't answer the question
- **THEN** the response is not found

### Requirement: Check citations against the retrieved passages

Passages SHALL be labeled for the model with short labels, and the service SHALL map each cited
label back to its chunk. A citation SHALL be kept only when it names a passage that was sent to the
model. Repeated citations SHALL be kept once, in the order first cited.

#### Scenario: Valid citations

- **WHEN** the model cites `P1` and `P3`
- **THEN** the response cites the first and third retrieved chunks

#### Scenario: Invented citation

- **WHEN** the model cites a label that wasn't sent, such as `P9` or `RFC4271`
- **THEN** that citation is dropped

#### Scenario: Repeated citation

- **WHEN** the model cites `P2` twice
- **THEN** the chunk appears once in the citations

#### Scenario: No valid citations

- **WHEN** the model reports an answer but none of its citations are valid
- **THEN** the response is not found, and the model's answer is not returned

### Requirement: Report not found as a successful outcome

When the indexed RFCs don't answer a question, the service SHALL return a successful response
marked not found, with a standard message saying so and no citations.

#### Scenario: Out-of-corpus question

- **WHEN** a question is about something the indexed RFCs don't cover and the model reports no answer
- **THEN** the response has `success` true, `found` false, the standard not-found message, and no citations

### Requirement: Mark a rejected answer

When the model reports that it found an answer, but the service returns not found because no
citation names a passage that was sent or the answer is blank, the service SHALL mark the answer as
rejected. Every other outcome, including the model reporting no answer, SHALL NOT be marked as
rejected. A rejected answer SHALL otherwise be reported exactly as not found.

#### Scenario: Answer with no valid citations

- **WHEN** the model reports an answer but none of its citations are valid
- **THEN** the response is not found, with the standard not-found message and no citations, and marks the answer as rejected

#### Scenario: Blank answer

- **WHEN** the model reports that it found an answer, with a valid citation, but the answer is empty or only whitespace
- **THEN** the response is not found and marks the answer as rejected

#### Scenario: Model reports no answer

- **WHEN** the model reports that the passages don't answer the question
- **THEN** the response is not found and doesn't mark the answer as rejected

#### Scenario: Answered question

- **WHEN** the model's answer is returned with at least one valid citation
- **THEN** the response doesn't mark the answer as rejected

### Requirement: Describe each citation

Each citation SHALL give its chunk ID, RFC number and title, section number and title, a link to the
cited text and whether its RFC is obsolete, so that a reader can find the cited text and tell when it
has been replaced.

#### Scenario: Citation fields

- **WHEN** an answer cites a chunk
- **THEN** the citation provides the chunk ID, RFC number, RFC title, section number and section title from the index, with a link and whether the RFC is obsolete

### Requirement: Configure the model and retrieval

The service SHALL read the retrieval limit, answer provider, answer length limit, each provider's
settings, and Ollama's address and timeout from a version-controlled configuration. The provider
SHALL be `anthropic` or `ollama`, and both providers' settings SHALL be checked whichever is in use.
The index location SHALL come from the data directory. `OLLAMA_BASE_URL`, when set and not empty,
SHALL replace the Ollama address. A missing or invalid value SHALL fail before the model is called.

#### Scenario: Different model

- **WHEN** the provider is `ollama` and the configuration names another installed Ollama model
- **THEN** answers come from that model with no code change

#### Scenario: Invalid configuration

- **WHEN** a configuration value is missing, has the wrong type, or is not positive where it must be
- **THEN** the response is a failure with the configuration error code, naming the value

#### Scenario: No characters-per-token ratio

- **WHEN** the configuration has no `llm.anthropic.chars_per_token`
- **THEN** the response is a failure with the configuration error code, naming `llm.anthropic.chars_per_token`, and the model is not called

#### Scenario: Ollama address from the environment

- **WHEN** `OLLAMA_BASE_URL` is set to `http://ollama:11434`
- **THEN** requests to Ollama go to `http://ollama:11434`, whatever the configuration's `ollama.base_url` says

#### Scenario: Ollama address from the configuration

- **WHEN** `OLLAMA_BASE_URL` is unset or empty
- **THEN** requests to Ollama go to the configuration's `ollama.base_url`

#### Scenario: Anthropic by default

- **WHEN** a query uses the packaged configuration
- **THEN** the provider is `anthropic`, and the question is still embedded through Ollama

#### Scenario: Unknown provider

- **WHEN** `llm.provider` is `openai`
- **THEN** the response is a failure with the configuration error code, naming `llm.provider` and the providers offered

#### Scenario: Unused provider's settings invalid

- **WHEN** the provider is `anthropic` and `llm.ollama.num_ctx` is 0
- **THEN** the response is a failure with the configuration error code, naming `llm.ollama.num_ctx`

### Requirement: Keep the prompt within the context window

The service SHALL check, before calling the model, that the retrieval limit times the tokens of the
longest passage, plus the prompt and answer allowances, fits the active provider's limit: Ollama's
context window, or Anthropic's prompt limit. The longest passage SHALL count as the index's maximum
chunk size in characters divided by the active provider's characters-per-token ratio, rounded up. An
Ollama response whose reported prompt size reaches the context window SHALL be treated as cut short.

#### Scenario: Budget too large

- **WHEN** the retrieval limit and the longest passage can't fit in the active provider's limit
- **THEN** the response is a failure with the configuration error code, and the model is not called

#### Scenario: Passage counted with the answer model's ratio

- **WHEN** the provider is `ollama`, the index's maximum chunk size is 2,640 characters, the ratio is 1.9, the retrieval limit is 5, the answer limit is 512 and the context window is 8,192
- **THEN** each passage counts as 1,390 tokens, the budget is 7,974 tokens, and the model is called

#### Scenario: Index from before this change

- **WHEN** the index records a token target as well as its maximum chunk size
- **THEN** the budget is counted from the maximum chunk size and the ratio, and the token target is ignored

#### Scenario: Index without a maximum chunk size

- **WHEN** the index doesn't record a usable maximum chunk size
- **THEN** the response is a failure with the index unavailable error code, saying to rebuild the index with `rfc-ingest`, and the model is not called

#### Scenario: Prompt cut short

- **WHEN** the provider is `ollama` and the model reports a prompt size equal to or above the context window
- **THEN** the response is a failure with the invalid model response error code

#### Scenario: Anthropic's prompt limit

- **WHEN** the provider is `anthropic`, the index's maximum chunk size is 1,760 characters, the ratio is 1.0, the retrieval limit is 5, the answer limit is 512 and the prompt limit is 100,000
- **THEN** each passage counts as 1,760 tokens, the budget is 9,824 tokens, and the model is called

### Requirement: Report model and index failures

The service SHALL return a failure response, rather than raising, when the index can't be read, the
model can't be reached, rejects the key, doesn't offer the model or returns an error, the request
times out, or the model's output isn't valid structured output.

#### Scenario: Index missing

- **WHEN** the configured index doesn't exist
- **THEN** the response is a failure with the index unavailable error code

#### Scenario: Ollama not running

- **WHEN** the model service can't be reached or the request times out
- **THEN** the response is a failure with the model unavailable error code, describing the problem and saying to start Ollama

#### Scenario: Model not installed

- **WHEN** the provider is `ollama` and the configured model isn't available in Ollama
- **THEN** the response is a failure with the model unavailable error code, naming the model and saying to run `ollama pull` for it

#### Scenario: No side effects on the model service

- **WHEN** the model isn't installed or Ollama isn't running
- **THEN** the service doesn't download the model or start Ollama

#### Scenario: Unreadable model output

- **WHEN** the model's output isn't valid JSON in the expected shape
- **THEN** the response is a failure with the invalid model response error code

#### Scenario: Anthropic rejects the key

- **WHEN** the provider is `anthropic` and Anthropic's API rejects the key
- **THEN** the response is a failure with the model unavailable error code, saying that Anthropic refused the key in `ANTHROPIC_API_KEY`

#### Scenario: Anthropic doesn't offer the model

- **WHEN** the provider is `anthropic` and Anthropic's API doesn't have the configured model
- **THEN** the response is a failure with the model unavailable error code, naming the model

### Requirement: Report timings and cold starts

Every response that reaches the retrieval stage SHALL report its total time and retrieval time in
milliseconds. When the model is called, it SHALL also report the generation time and the prompt and
answer token counts the model service gives, and Ollama's model load time. It SHALL mark a cold
start when the model load time is 500 milliseconds or more. An Anthropic answer SHALL report no load
time and no cold start.

#### Scenario: Warm model

- **WHEN** the model is already loaded and answers the question
- **THEN** the timings report a model load time below 500 milliseconds and no cold start

#### Scenario: Model loaded for this query

- **WHEN** the model service has to load the model before answering
- **THEN** the query still answers, and the timings report the load time and mark a cold start

#### Scenario: No model call

- **WHEN** nothing is retrieved, so the model isn't called
- **THEN** the timings report total and retrieval time, with no model load time, generation time or token counts, and no cold start

#### Scenario: Model failure

- **WHEN** the model call fails
- **THEN** the failure response still reports total and retrieval time

#### Scenario: Anthropic answer

- **WHEN** the provider is `anthropic` and Anthropic's API reports 2,551 input tokens and 180 output tokens
- **THEN** the timings report 2,551 prompt tokens, 180 answer tokens and the call's time as the generation time, with no model load time and no cold start

### Requirement: Answer with a model the caller supplies

The query entry point SHALL accept, from a program that calls it, a model to answer with in place of
the configured one. Retrieval, the prompt, the answer schema, the citation check and the response
SHALL be the same as with the configured model. The configured model SHALL NOT be called. Without a
supplied model, queries SHALL behave exactly as before.

#### Scenario: Supplied model answers

- **WHEN** a program queries with a supplied model, and the question retrieves five passages
- **THEN** the supplied model receives the same messages and answer schema the configured model would, and its answer's citations are checked against those five passages

#### Scenario: Supplied model's answer rejected

- **WHEN** the supplied model reports an answer whose citations name no passage that was sent
- **THEN** the response is not found and marks the answer as rejected, as for the configured model

#### Scenario: No supplied model

- **WHEN** a query is made without a supplied model
- **THEN** the configured model answers, and the response is the same as before this change

### Requirement: Report a supplied model's failures as model failures

When a supplied model can't be reached or refuses the request, the query SHALL fail with the
model-unavailable error code. When its reply isn't a valid structured answer, the query SHALL fail
with the invalid-response error code, as for the configured model.

#### Scenario: Supplied model unreachable

- **WHEN** a supplied model's provider can't be reached
- **THEN** the response is a failure with `MODEL_UNAVAILABLE`

#### Scenario: Supplied model's reply isn't an answer

- **WHEN** a supplied model replies with text that isn't the structured answer
- **THEN** the response is a failure with `MODEL_INVALID_RESPONSE`

### Requirement: Answer with Claude through Anthropic's API

For a query, when the provider is `anthropic`, the service SHALL ask the configured model through
Anthropic's API with thinking off, the configured effort and no temperature. It SHALL send the
package's prompt, the answer schema as structured output, and the answer length limit as the output
limit. The packaged configuration SHALL name `claude-haiku-5-5` at effort `low`.

#### Scenario: Default answer

- **WHEN** a query is made with the packaged configuration and `ANTHROPIC_API_KEY` set
- **THEN** `claude-haiku-5-5` answers from the retrieved passages, and its citations are checked as for any model

#### Scenario: Ollama chosen

- **WHEN** `llm.provider` is `ollama`
- **THEN** the Ollama model answers, Anthropic's API is not called, and `ANTHROPIC_API_KEY` isn't needed

### Requirement: Read Anthropic's key from the environment only

The service SHALL read Anthropic's key only from `ANTHROPIC_API_KEY`, never from a configuration
file. When the provider is `anthropic` and the variable is unset or empty, the query SHALL fail with
the configuration error code before anything is sent. The key SHALL NOT appear in a response, an
error message, a log record or an object's printed form; a message that would contain it SHALL show
`***` in its place.

#### Scenario: Key not set

- **WHEN** the provider is `anthropic` and `ANTHROPIC_API_KEY` is unset
- **THEN** the response is a failure with the configuration error code, saying to set `ANTHROPIC_API_KEY`, and nothing is sent to Anthropic or retrieved

#### Scenario: Key kept out of the output

- **WHEN** `rfc-query -v` answers with Anthropic, or fails
- **THEN** nothing it prints or logs contains the key

#### Scenario: Error message repeats the key

- **WHEN** an error message from Anthropic's API contains the key
- **THEN** the failure response's message shows `***` in place of the key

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

### Requirement: Report a cut-off or declined answer

When Anthropic's API stops an answer at the answer length limit, or the model declines to answer,
the query SHALL fail with the invalid model response error code. The message SHALL say which: that
the answer reached the limit, naming it, or that the model declined to answer. Neither SHALL be
reported as not found.

#### Scenario: Answer cut off

- **WHEN** Anthropic's API stops the answer because it reached the 512-token limit
- **THEN** the response is a failure with the invalid model response error code, saying the answer reached the 512-token limit

#### Scenario: Model declines

- **WHEN** Anthropic's API reports that the model declined to answer
- **THEN** the response is a failure with the invalid model response error code, saying the model declined to answer, and the response isn't marked not found

### Requirement: Link each citation to the RFC's text

A citation's link SHALL be `https://www.rfc-editor.org/rfc/rfc<number>.html`, followed by
`#section-<section>` when the section is dot-separated numbers, or `#appendix-<section>` when it is
one capital letter with optional dot-separated numbers. For any other section it SHALL have no
fragment. Making a link SHALL NOT use the network.

#### Scenario: Numbered section

- **WHEN** an answer cites RFC 9110 section 15.5.5
- **THEN** the citation's link is `https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5`

#### Scenario: Appendix

- **WHEN** an answer cites appendix B.2 of RFC 8446
- **THEN** the citation's link is `https://www.rfc-editor.org/rfc/rfc8446.html#appendix-B.2`

#### Scenario: Section without a number

- **WHEN** an answer cites RFC 2616's `abstract` or RFC 2818's `security` section
- **THEN** the citation's link is that RFC's page with no fragment

#### Scenario: Unexpected section value

- **WHEN** a cited section's number in the index holds a space, a quote, a `#`, a newline or a non-ASCII digit
- **THEN** the citation's link is the RFC's page with no fragment, and none of that value is in the link

#### Scenario: Several chunks of one section

- **WHEN** an answer cites two chunks of the same section
- **THEN** both citations have the same link

### Requirement: Mark citations of obsolete RFCs

A citation SHALL be marked obsolete exactly when the index records another corpus RFC that obsoletes
the cited RFC. The mark SHALL NOT depend on whether the question names that RFC. The status SHALL be
read before the answer model is called, so that an index without it fails before a paid call.

#### Scenario: Obsolete RFC cited

- **WHEN** the index records RFC 2616 as obsoleted and an answer cites it
- **THEN** that citation is marked obsolete

#### Scenario: Current RFC cited

- **WHEN** the index records nothing that obsoletes RFC 9110 and an answer cites it
- **THEN** that citation is not marked obsolete

#### Scenario: Obsolete and current cited together

- **WHEN** an answer cites RFC 2616 and RFC 9110
- **THEN** only the RFC 2616 citation is marked, and the citations keep the order first cited

#### Scenario: Named by the question

- **WHEN** the question names RFC 2616, so its passages aren't ranked down, and the answer cites it
- **THEN** that citation is still marked obsolete

#### Scenario: Status can't be read

- **WHEN** the index's record of obsolete RFCs can't be read when a question is answered
- **THEN** the response fails with `INDEX_UNAVAILABLE` and the answer model isn't called

#### Scenario: Same request to the model

- **WHEN** a question is answered
- **THEN** the messages and answer schema sent to the model hold no link and no obsolete mark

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
