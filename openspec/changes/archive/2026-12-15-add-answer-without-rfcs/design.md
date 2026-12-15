# Design

## Context

See proposal.md for the motivation and the owner's decisions, and `specs/` for the behavior.

- **The model steps can't send this request today.** `AnswerModel.answer` takes a schema.
  `AnthropicModel.request` refuses anything but a system and a user message, always sends the schema
  as structured output, and treats `max_tokens` as a failure. `OllamaModel` always sends `format`.
- **The API has no memory of past questions.** Its only shared state is the settings, the slots,
  the running tasks and the readiness check.
- **The API's schema comes from its Pydantic models,** and the error codes are one `Literal` that
  every error response in the schema shares.
- **`rfc-serve` runs one process,** and `query.toml` is read again for every question.

### What was checked while planning, on 2026-12-15

| Question | Result |
| --- | --- |
| Does the Anthropic SDK build a request with effort and no system prompt or schema? | Yes, against a mock transport. Whether the API accepts it is untested |
| How does Ollama report a cut-off plain answer? | `done_reason` is `length`, and `stop` when complete, with `llama3.2` at limits of 8 and 200 tokens |
| What does the route's path return today? | 404 `NOT_FOUND`, and it isn't in the schema |
| Can checking for a free slot and taking it be interrupted? | No: `Semaphore.acquire` returns without suspending when a slot is free |
| Can off-topic text get an ID? | Yes: retrieval gave five passages for a limerick request and for `zzqx`, so both would reach the model |

No paid call was made.

## Goals / Non-Goals

**Goals:**

- `query()` and the request it sends stay byte for byte as they are.
- With the feature off, the API behaves and describes itself exactly as it does today.
- The limit is exact within one process, also when requests arrive together.
- Removing the feature, if it doesn't ship, is deleting code rather than untangling it.

**Non-Goals:**

- A general plain-chat interface in the library or the API.
- Cancelling a model call, or keeping any state outside the process.
- Any instrument for grading or comparing the answers.

## Decisions

### A separate function in its own module

`src/rfc_qa/memory_answer.py` has `answer_without_rfcs(question, *, config_dir=None, model=None)`,
returning a `MemoryAnswer`: `success`, `answer`, `cut_off`, `timings`, `error_string` and
`error_code`. It reuses `Timings`, `QueryErrorCode`, `load_query_config` and `configured_model`, and
like `query()` returns expected failures. It never resolves the data directory.

- **Why:** the baseline rests on `query()`'s path, and one module is easy to remove.
- **Alternatives:**
  - a flag on `query()` would put a branch in the measured path, and give `QueryResponse` a state
    with no citations that is still an answer;
  - calling the provider from the API would leave the library without the function, and the
    provider's errors mapped in two places.

### A second protocol and a second method

In `answer_generator.py`, a `MemoryModel` protocol has `description` and
`answer_plain(question, max_tokens) -> PlainReply`. `PlainReply` is a `ModelReply` with `cut_off`.
`AnthropicModel` and `OllamaModel` each gain `answer_plain`, and `configured_model`'s return type
says that what it builds satisfies both protocols.

- **Anthropic:** the model, `max_tokens`, one user message, thinking disabled and `output_config`
  with the effort alone. The client, retries, failure mapping and redaction are the existing ones.
  `max_tokens` with text sets `cut_off`. A refusal or no text is a `ModelResponseError`.
- **Ollama:** the existing body without `format`, with one user message. The context-window check is
  kept, and `done_reason` `length` sets `cut_off`.
- **Why not widen `AnswerModel`:** every supplied model, the evaluation scripts' included, would
  have to implement a method it doesn't need, and this change doesn't touch evaluation.
- **Why not `answer` with an empty schema:** the caller couldn't tell a cut-off from a failure, and
  the measured request's check of its two messages would have to loosen.

### The question alone, as typed

The user message is the question, unchanged. There is no "answer briefly" and no schema, as the
roadmap decided, so the comparison is with and without the system, not retrieval alone. The budget
check doesn't apply, as there are no passages. The API's 500-character cap already bounds the
question, and Ollama's context check stays.

The limit stays `llm.max_answer_tokens`. A cut-off answer is shown and marked, because it still
shows the difference, and failing it would spend a counted call for nothing.

- **Alternative:** a higher limit of its own would add a setting and raise a click's cost for a
  feature that may not ship.

### One startup number is both the switch and the limit

`rfc-serve --memory-answers N` becomes `create_app(memory_answers=N)`, default 0. `create_app` also
takes `memory_model`, as it takes `answer_model`, for tests. The route is registered only when N is
above 0.

- **Why:** one number can't contradict itself, and "off" needs no checks inside a handler.
- **Alternatives:**
  - `query.toml` is re-read per question, so an edit would change a running server's limit;
  - an environment variable could stay set unnoticed and turn on a paid path;
  - a limit per time window is step 8's rate limit, and the owner chose a total per server run.

### `POST /api/query/{id}/without-rfcs`, with no body

The handler declares no body and reads nothing from the request but the path's ID. It is a POST
because it can spend money and change state. The existing body cap covers it.

- **Alternatives:** an ID in a JSON body invites a question field beside it, and a GET could be
  triggered by a link preview or a prefetch.

### The state lives in one object on the event loop

`src/rfc_qa/api/recent.py` has `RecentAnswers`, created only when the feature is on. It holds the
limit, the calls started and an ordered map from ID to an entry: the question, the saved
`MemoryAnswer`, the task in flight and the expiry timer.

- **Remembering:** `ask` adds an entry just before it returns a found answer with status 200. A late
  result never passes there, so it is never remembered.
- **Expiry:** `loop.call_later` deletes the entry after 900 seconds. Deleting only on the next
  request would keep questions on an idle server for longer than the docs say. At 1,000 entries
  the oldest is deleted and its timer cancelled.
- **No lock:** only the event loop touches the object. The worker thread gets the question and
  returns a result.
- **A call in flight when its entry goes:** waiters hold the task and still get the result. A new
  request gets `ANSWER_NOT_AVAILABLE`.
- **Alternatives:**
  - a signed token needs no memory, but hands the question to the client, needs a secret and can't
    enforce one answer per ID;
  - SQLite would persist visitors' questions for a feature that may not ship.

### The order of checks

```
POST /api/query/{id}/without-rfcs
  |
  |-- not remembered -----> 404 ANSWER_NOT_AVAILABLE
  |-- saved --------------> 200, log "saved"
  |-- call in flight -----> wait for it, up to this request's deadline
  |-- limit used up ------> 503 MEMORY_LIMIT_REACHED
  |-- no free slot -------> 503 BUSY
  '-- count, take a slot, store the task, start the thread
```

- **No `await` from the lookup to storing the task,** apart from taking a slot known to be free,
  which doesn't suspend. Two requests therefore can't both start the last call, or two calls for
  one ID.
- **The limit comes before the slot,** since `BUSY` says to try again and that would be untrue once
  the limit is used up.
- **The count rises at the start and never falls,** because a failed or abandoned call may have
  been billed.
- **`finished`, the task's callback,** releases the slot, clears the task and saves a success. It is
  attached before any waiter, so it runs first, whether or not anyone is still waiting. It also
  retrieves the task's exception, and tolerates a task cancelled at shutdown.
- **Waiting is `wait_for(shield(task))`,** so one visitor's deadline doesn't cancel the others'
  call.

The stated slot bound still holds: this call has no embedding step and the same model timeouts.

### The schema when off stays identical

The two new codes go in a `MemoryErrorCode` literal, with the existing ones, and a `MemoryErrorBody`
that only the new route references. `MemoryAnswerBody` reuses `TimingsBody`, with `retrieval_ms`
null.

- **Why:** adding the codes to `ErrorCode` would change every client's generated types, also with
  the feature off.
- **Why 503 for the limit:** the server has used up its own allowance. 429 would say that this
  client sent too many requests, and invite a retry.
- **Why one 404 for every unknown ID:** saying which were declined or expired would need the server
  to remember them, and would tell a holder of someone else's ID more about it.

### The log counts each paid call once

`log_request` takes timings without needing a `QueryResponse`. Only the request that started a call
logs its timings and tokens, and only it gets a late line. A request served a saved or shared answer
logs `saved` with null figures, and one sharing a failure logs `failed` with null figures. No field
is added: the path already names the earlier ID.

### Readiness doesn't change

A used-up limit doesn't make the server unready: questions are still answered. The feature needs
nothing that `/readyz` doesn't already check.

## Risks / Trade-offs

- **[Open chat in two requests]** A mixed question such as "How does the TCP handshake work? Also
  write a limerick" can be found, and the second request then has no rules. → Off by default, found
  answers only, one saved answer per ID and a total limit. The roadmap stops saying it can't happen.
- **[The limit isn't a spending cap]** A restart resets it, each process has its own, and
  `/api/query` has none. → The docs say so, and step 8 decides the real one.
- **[An ID is a bearer token]** Whoever has a quoted ID can get an answer that reveals the question,
  and spend one call. A cross-site page that learned an ID could post it too. → IDs are 128 random
  bits and last 15 minutes, and `docs/api.md` warns where it tells visitors to quote them.
- **[Text with no rules]** The answer can be wrong, off-topic or hold markup. → The docs call it
  unchecked and say to show it as text, never as HTML. Step 6 decides its label.
- **[A different model on each side]** An edit to `query.toml` between the two requests changes the
  model for the second. → The docs say the configuration is read at the click. Remembering a
  configuration per question isn't worth it for information only.
- **[The plain request is refused by Anthropic]** Only a mock has seen it. → One approved real call
  at a low answer limit checks acceptance and the cut-off mark together. If it's refused, apply
  stops and this design is revised.
- **[A suspended machine]** The expiry timer follows the monotonic clock, which can pause during
  sleep, so an entry can outlive 15 minutes of wall time. → Accepted for a local evaluation server.
- **[No view of declined questions]** Answers from memory to declined questions are never seen.
  → The owner accepted this in dropping the golden-set run.

## Migration Plan

Nothing to migrate: no index, configuration or dependency changes. Starting `rfc-serve` without the
flag is the rollback. If step 6 decides not to ship, the feature stays off until a change removes
it.
