# Design

## Context

See proposal.md for why. The facts that shape the approach:

- **A question's work runs in a worker thread.** The API runs `query()` through `run_in_threadpool`
  and waits on it with `asyncio.wait_for(asyncio.shield(...))`. That stops the visitor waiting at
  the 30 s deadline, but not the work. A thread can't be stopped from outside, so the slot is freed
  only when the call inside it returns.
- **The call is the SDK's blocking `messages.create`,** made by `AnthropicModel._send` on a client
  that `_client()` builds when the model is built, once for each question. `_client()` is the one
  way to Anthropic, and 14 tests replace it. The readiness check also builds the model, to check
  the key, and discards it without calling it.
- **Neither the SDK nor its HTTP library, `httpx2`, has a timeout for the whole call.** The SDK's
  `timeout` becomes an `httpx2.Timeout`, whose connect, read, write and pool limits each apply to
  one operation. A reply that sends a byte before each read times out never trips any of them.
- **An answer that ends after the visitor's 504 is thrown away.** `/api/query` only logs it as
  `late`. On the compare route, a late answer without the RFCs is saved for whoever asks again.
- **Answers are short.** `max_answer_tokens` is 512, and the slowest of 1,080 recorded generations
  took 5.5 s, with a median of 1.4 s.
- **Change 3 measured the problem on Cloud Run:** a chunked reply that sent a byte every 20 s held
  its slot for 624 s, with one try. It also found that an idle instance keeps working on time, so a
  deadline that fires in a worker thread fires on time there too.

## Goals / Non-Goals

**Goals:**

- Every call to Anthropic's API ends within `llm.anthropic.deadline_seconds` of starting, whatever
  the server does on the wire, and its connection is closed when it does.
- The bound stated at startup is a real bound for the Anthropic part of a question.
- The deadline lives with the model, so the server, the CLI and the pipeline's evaluations all get
  it from the same setting.

**Non-Goals:**

- Bounding the Ollama calls, which stay per read: the embedding calls go to the Ollama inside the
  container, and the Ollama answer model is used only in local evaluation.
- A deadline on the whole question. The visitor's deadline, `rfc-serve --timeout`, stays as it is.
- `scripts/answer_models.py`, which builds its own clients to compare hosted models.
- Measuring again on Cloud Run. CD's smoke deploy, in change 6, exercises the deployed path.

## Decisions

### 1. The SDK's async client, under `asyncio.timeout_at`, inside the worker thread

`_send` runs the call as a coroutine on the SDK's async client, with `asyncio.run()`, and waits for
it inside `asyncio.timeout_at()`. When the deadline passes, the call is cancelled. That
cancels the read in progress and closes the connection, since `httpx2` closes a response's stream on
cancellation. The rest of the pipeline stays synchronous. `asyncio.run()` is safe here because the
worker thread, like the CLI's main thread, has no event loop of its own.

**The client is built inside each call, never when the model is built.** An async client belongs to
the event loop it's used in, and `asyncio.run()` makes a new loop for each call. So `_client()` is
called inside the coroutine, and the client is opened with `async with`, which closes its pool
however the call ends: with an answer, an error, or cancellation at the deadline. The model holds
only its settings and key. Building it, as the readiness check does, makes no client and leaves
nothing to close, and the sync client's `weakref.finalize` clean-up goes away.

**The deadline is timed from the start of `_send`, and the client's close is outside it.** `_send`
takes the time before `asyncio.run()`, and the call waits under `asyncio.timeout_at()` that time
plus the deadline, so building the client counts. That matters on a server's first question, when
the SDK's import takes about 2 s. Entering the deadline before opening the client would count the
build too, but would also let a deadline passing during the close cut the close short, leaving the
connection open. A synchronous build can't be cut short, but a deadline it used up ends the call at
its first wait.

Alternatives considered:

- **A watchdog thread that closes the client at the deadline.** Closing a socket from another
  thread doesn't reliably wake a blocked read on Linux, so the bound would depend on the platform.
- **Reading the reply's body as a stream, checking the clock after each chunk.** It can only check
  when bytes arrive, so a reply that sends nothing between headers and body still waits a full read
  timeout. The bound becomes the deadline plus one timeout. It also takes the reply's parsing away
  from the SDK.
- **A process for each call,** killed at the deadline. Importing the SDK takes over a second, which
  every question would pay.
- **Passing the server's `--timeout` down to the call.** That would give the server the deadline,
  but not the CLI or the evaluations, and it would need a new parameter through `query()`. The
  owner chose a setting of the answer model.

### 2. The deadline covers the tries and the waits

The deadline is set once, around the SDK's `create`, so the SDK's own retries and its waits between
tries all run inside it. Nothing changes in how the SDK retries. A wait that would end after the
deadline is cut off by the cancellation, so no try starts after the deadline. `MAX_RETRIES` and
`MAX_RETRY_WAIT_SECONDS` stay as they are.

### 3. 30 s for the call, 15 s for each try

The deadline is 30 s, the visitor's deadline, so almost no work goes on after the 504, and it's over
five times the slowest answer on record. Each try's timeout drops from 60 s to 15 s, so that a
hung connection is retried with a real chance inside the deadline: 15 s, a wait of about a second,
then up to 14 s for the second try. The owner chose both values. Each try is still allowed almost
three times the slowest answer, so a slow answer is rarely cut off and paid for twice.

The setting is checked like the other timeouts: a positive, finite number. It isn't required to be
longer than a try's timeout: if it's shorter, the deadline simply ends the first try.

### 4. The failure names the setting and the tries made

At the deadline, `asyncio.timeout_at` raises Python's own `TimeoutError`, not one of the SDK's
exceptions, so `_failure()` wouldn't recognise it. `_send` catches it, checks with the timeout's
`expired()` that it was the deadline's own and not one raised inside the call, and raises
`ModelUnavailableError` itself, and the query fails with `MODEL_UNAVAILABLE` and a message such as
"Anthropic didn't answer within 30 seconds (llm.anthropic.deadline_seconds), after 2 tries." A
cancelled call raises no SDK exception that carries its request, so the tries are counted by a
request hook on the client, beside the response hook that refuses long waits. Both hooks become coroutines, as the async
client requires. When no request was sent, the message gives no number, which the "Report the
tries really made" requirement allows.

### 5. The bound

`slot_bound_seconds` becomes, for `anthropic`, twice the Ollama timeout plus the deadline: 270 s
with the packaged configuration. For `ollama` it stays twice the Ollama timeout plus the answer
model's timeout. The startup line's caveat names Ollama's calls only.

### 6. Testing

- **The fixtures come first.** Every test configuration needs the new setting, since both
  providers' settings are always checked: `tests/conftest.py`'s `query_config`, the tests that build
  `AnthropicSettings` directly, and the autouse guard that refuses a real client, which follows
  `_client()`'s signature.
- **Unit tests** replace `_client()` with an async fake, as the existing tests replace the sync one.
  A fake that never answers, with a deadline of a fraction of a second, shows that the query fails
  on time, with the message and the count. The fake records whether it was closed, so the tests
  check that the client is closed after an answer, an error and the deadline, and that building the
  model makes no client.
- **A wire test** runs the real SDK against `tests/fake_anthropic.py` on this machine, with a short
  trickle and a short deadline. It checks that the query fails at the deadline and that the fake's
  `/count` drops to zero, which shows that the connection was closed.
- **An image test** asks the image a `TRICKLE` question against the fake, as CI runs it, and checks
  that the call ends as `MODEL_UNAVAILABLE` within the deadline, plus a margin, and not after the
  trickle ends. The image's visitor deadline is also 30 s and answers first, so the visitor sees
  `TIMED_OUT`, and `MODEL_UNAVAILABLE` is the request log's late line for the question. The fake
  is set to trickle a byte every 2 s for 120 s, so it notices the closed connection soon after.

## Risks / Trade-offs

- [A call cut off at the deadline may still be billed] → Accepted. The answer would be thrown away
  after the 504 anyway. A 15 s try is almost three times the slowest answer, so it rarely cuts off
  one that would have arrived.
- [A slow day at Anthropic makes good answers fail] → The failure is `MODEL_UNAVAILABLE`, the same as
  an outage, and the request log's `generation_ms` shows how close answers come. Both values are in
  `query.toml`.
- [The async client behaves differently from the sync one] → Same package and version, same request.
  The existing unit tests of requests, retries and failures run against the async seam, and the
  image tests run the real SDK end to end.
- [An event loop for each call] → `asyncio.run()` costs well under a millisecond, next to a call of
  a second or more.
- [Something calls `query()` from inside a running event loop] → `asyncio.run()` would refuse. Nothing
  does today: the API uses a worker thread, and the CLI and scripts are synchronous. A test guards the
  API's path.

## Migration Plan

A `query.toml` without `llm.anthropic.deadline_seconds` fails with a configuration error naming it.
The packaged file has it, and there's no compatibility handling for older files. Rolling back is
reverting the change.
