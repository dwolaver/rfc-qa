# Design

## Context

See proposal.md, "Why". This implements decisions 4, 5 and 6 of step 8's scope, the archived change
[`scope-cloud-cd`](https://github.com/dwolaver/rfc-qa/blob/main/openspec/changes/archive/2026-12-17-scope-cloud-cd/design.md),
and settles the retry cap's value, which it left open. The options marked "owner's choice" were
decided on 2026-12-17.

Everything below was probed on 2026-12-17 in memory and on loopback, with fakes, a fake key and no
paid call, on Python 3.14.4, `anthropic` 2.22.0, FastAPI 0.168.2 and uvicorn 0.58.0 with h11.

### Measured: retries and timeouts

The SDK had `max_retries=2`. "Hook" is decision 1's prototype.

| Anthropic replies | Today | With the hook |
| --- | --- | --- |
| 429 once, `Retry-After: 6` | Answered at 6.00 s, 2 tries | Answered at 6.01 s, 2 tries |
| 429 always, `Retry-After: 7` | Not run | Failed at 14.04 s, 3 tries |
| 429, `Retry-After: 60` | Still waiting at 16 s | Failed at once, 1 try |
| 429, `retry-after-ms: 60000`, a date 90 s away, or `inf` | Not run | Failed at once, 1 try |
| 429, 60 s and `x-should-retry: true` | Not run | Failed at once, 1 try |
| 429, no header, or `nan` | Not run | The SDK's backoff: about 1.3 s, 3 tries |
| 200, the body trickling, `timeout=1` | Succeeded at 4.57 s | A cap doesn't affect it |

So the configured timeout bounds each wait on the connection, not a try.

### Measured: where typed text reached the output

A marker stood in for a question.

| Where | Today | With the prototype fix |
| --- | --- | --- |
| The request log's `question` | As typed, by design | Not needed: the field becomes null |
| Its `path`, for `/api/<anything>` | As typed, and 30,000 characters weren't cut | Placeholder, not prototyped |
| Its `method`, which h11 lets be any token | As typed | Placeholder, not prototyped |
| `error_detail`, for a bug quoting the question | Present, also through Pydantic's message | Absent from types and frames |
| asyncio's "exception in shielded future", for a bug after the 504 | Present | Nothing logged |
| uvicorn's "Exception in ASGI application", for a bug outside `query()` | Present | Nothing logged |
| The Anthropic SDK with `ANTHROPIC_LOG=debug` | Present | Absent when the variable is removed before the import |

By reading the code, `keyword_index.search`'s `DEBUG` record holds the question too, and Ollama's
error text reaches `error_detail` uncut.

FastAPI's `/docs` loads scripts from jsDelivr, and `/redoc` also fonts from Google. With both URLs
off, they and `/docs/oauth2-redirect` return 404 and `/openapi.json` 200.

## Goals / Non-Goals

**Goals:**

- A long `Retry-After` can't hold a slot, and the stated bound says what it rests on.
- By default, no code path of ours puts question text on standard output or standard error, and a
  test fails if one starts to.
- The same measured request, so that the v0.5.0 baseline still describes the answers.

**Non-Goals:**

- A hard limit on a whole call, or cancelling work after a 504. See "Handed to change 3".
- What a platform logs itself, such as Cloud Run's request log with each URL. Change 6's terms page
  says what that keeps.
- Redacting paraphrases.

## Decisions

### 1. Past 8 seconds, don't retry (owner's choice)

`AnthropicModel` gives the SDK `DefaultHttpxClient` with a response event hook. When an error
response asks for more than 8 seconds, the hook sets `x-should-retry: false`, which the SDK obeys,
so the failure is immediate. The hook reads `retry-after-ms` and `retry-after`, in seconds or as a
date, and takes the larger. A date too large to convert counts as over the cap, and a value it can't
read leaves the SDK's backoff, which is at most 8 seconds.

`DefaultHttpxClient` keeps the SDK's keepalive, proxy and redirect defaults. The hook uses only the
SDK's public client and the header it documents in its own retry code.

*Found in apply:* the SDK closes only the connections it made itself, and a client is built for each
question. So `AnthropicModel` closes the ones it passes in when its client is garbage collected,
with `weakref.finalize`.

Eight seconds: a limit of 10 requests a minute refills about every 6 (inferred: Anthropic's real
header hasn't been seen), it's the SDK's own longest backoff, and two such waits with the slowest
answer found in the evaluation runs (4.4 s) fit in the 30 second deadline.

*Alternatives:* waiting 8 seconds and retrying anyway, which would mostly meet the same 429 while
holding the slot. Overriding the SDK's private `_calculate_retry_timeout`. Our own retry loop, which
replaces more measured behavior than this needs. A cap for the server only, which makes two clients
of one.

### 2. Report the tries really made

The failed request carries `x-stainless-retry-count`, also on a connection error, so tries are that
plus one, falling back to not stating a number if it's absent. A failure for a long wait says that
Anthropic asked for more than 8 seconds and how long.

### 3. State the bound with its condition (owner's choice)

With Anthropic: two Ollama timeouts, three tries' timeouts and two waits of 8 seconds, so
240 + 180 + 16 = 436 s with the packaged settings. The line, still one line:

> A question holds its slot for at most 436 s, from the timeouts, tries and retry waits configured
> at startup, if each call ends within its timeout. A timeout limits each wait on a connection, so a
> trickling reply can take longer.

The server reads `query.toml` again for each question, so an edit while it runs can make a question
hold its slot for longer. The line and the recovery it promises are for the configuration read at
startup, and a restart states a new bound. The image's configuration doesn't change while it runs.

`limits.py` takes the cap from the model's module and drops its copies of the SDK's backoff
constants. A test checks that the SDK's longest backoff is still within the cap.

*Alternatives:* passing the deadline through `query()` so that no try starts after the 504, or a
hard deadline by an async client or a watchdog. Both guard against a hung or trickling provider,
and the right fix depends on what Cloud Run does with work after a 504, which nobody has measured.
Reading the configuration once would end editing it without a restart, which the spec promises.
Stating the bound again on an edit still wouldn't bound the questions already running.

### 4. Log no question text unless asked (owner's choice)

`create_app(log_questions=False)` and `rfc-serve --log-questions` are the one switch.

| What | Default | With the switch |
| --- | --- | --- |
| `question` | `null`, and `question_chars` stays | The first 500 characters |
| A bug | Types and frames | The whole traceback |
| A provider's message | An exact quote of the question replaced, 300 characters | 300 characters |
| `ANTHROPIC_LOG` | Removed from the process before the SDK is imported | Left alone |
| A path the API doesn't have | `(unknown)` | The same |
| A method other than the standard ones | `(other)` | The same |
| The search's `DEBUG` record | The text's length | The same |

The last three don't follow the switch: the first two also bound the line, and the third is in
library code that knows nothing of the server.

A known path is `/api/query`, `/api/corpus` or, while answers without the RFCs are on, their route
with an ID of 32 lowercase hexadecimal characters.

*Found in apply:* the path is judged as the ASGI scope has it, decoded, and not as
`request.url.path`, which ends at a decoded `?` or `#` and made a typed path look like a known
one.

`rfc-serve` removes `ANTHROPIC_LOG` itself, so that the rule holds outside the container too. The
SDK is imported lazily, later than that, and a test keeps it so.

*Alternatives:* nulling only the field, which leaves every other leak above. No free text at all,
which loses the one message that tells a spent budget from a bad request: both are a 400
`invalid_request_error`.

### 5. Contain a bug where it happens

Cleaning `error_detail` isn't enough, because asyncio and uvicorn log exceptions themselves.

- **In the worker thread:** each `run_in_threadpool` call runs through a wrapper that returns a
  contained failure in place of raising, so no future ever holds an exception with a message. It
  covers the query, the answer without the RFCs, the corpus and readiness. The contained value and
  anything else handed to a task has a `repr` without text, since asyncio prints results' reprs.
- **Around the app:** the outermost user middleware catches what's left, writes the request log's
  line and returns the fixed 500, or only logs if the response had started. It doesn't raise again.
  It replaces the `bug` exception handler, whose re-raise was deliberate and is given up. A bug
  outside `/api` gets a line too, because uvicorn no longer logs it. In the probe, a bug in a
  started stream left only uvicorn's "ASGI callable returned without completing response".
- **The format:** each exception in the cause and context chain as its type and its frames' file,
  line, function and source line, without calling `str()` on it, with the chain's length bounded.

*Found in apply:* a bug in the corpus read or the readiness checks that ends after their deadline
would leave no record at all, now that nothing else prints it. Each writes a late line. The
readiness checks are shared, so only the probe that started them writes theirs.

*Found in review:* each probe that waited for those checks also wrote a line for the same bug. Now
the checks' end writes the only one, as the probe that started them: a 500, or a late 503 if that
probe had timed out. Each probe still waiting gets its 500.

### 6. Redact a provider's message where it's made

A provider's message is cut to 300 characters before the app sees it, so replacing the question
afterward would miss a quote that the cut splits. Instead, one small module supplies
`provider_text()`, used by `AnthropicModel.clean` and by each place that takes Ollama's error text.
It replaces the question, then collapses the whitespace, then cuts.

The question comes from a context variable that the app's worker wrapper sets when the switch is
off. Outside the server it's unset, and only the whitespace and the cut apply. It matches the
question as sent, trimmed, with its whitespace collapsed and JSON-escaped, at word boundaries, so a
one-word question doesn't garble other words.

*Found in apply:* an error from Ollama's chat that isn't text is written as JSON, where it was
written as Python shows it, so that a quote in it is escaped in a way the pattern recognizes.

*Found in review:* taking the key out first hid a quote of a question that holds the key. The other
order is worse: a question that's a word of the key would split it, so that it's no longer found,
and the cut could leave part of it. So `provider_text()` takes the key too, finds both in the text
as it came, and replaces overlapping matches as one, before the whitespace and the cut.

*Alternative:* passing the question through `query()` and each model's interface for a logging
concern.

### 7. `--no-docs` for the image (owner's choice)

`create_app(api_docs=True)`. Off, it passes `docs_url=None` and `redoc_url=None` to FastAPI
explicitly, since leaving them out keeps both pages on, and leaves `openapi_url` at its default. The
supervisor's server command adds `--no-docs` and never `--log-questions`. The pages stay on locally,
where they help and have no visitor, while the log defaults to private because a leak there is
silent. The schema stays, since the repository already publishes it and it loads no script.

*Alternatives:* off everywhere with `--docs`, or the schema off too.

### 8. `/health` and `/ready`, without aliases (owner's choice)

Cloud Run [reserves some paths that end in `z`](https://docs.cloud.google.com/run/docs/known-issues)
and recommends avoiding them all. Nothing deployed uses the old names, and aliases would be two
names to test for the year, one possibly unreachable. Handlers are renamed with their paths, so the
schema's operation IDs change and the page's types are generated again.

### 9. The page never serves a removed path

Removing a route isn't enough, because the page's mount at `/` then serves a file of that name.
`PageFiles.get_response` gets the normalized path and returns 404 when its first segment is
`healthz` or `readyz`, or, while the API's pages are off, `docs` or `redoc`. Checking there rather
than in the mount's match also catches `//docs`, `/./healthz` and `/x/../redoc`, which normalize to
those files. A prototype returned 404 for each, for colliding files and directories, and still
served the index.

*Found in apply:* that prototype still served `docs` through `/../<page folder>/docs`, which leaves
the directory and comes back. So the first segment is taken from the path's position relative to the
directory, which catches that too.

*Alternative:* narrow the specs to "no route", and let the page's files answer. A stale probe could
then get 200 from a file.

## Handed to change 3

On Cloud Run, the first private deploy measures:

- A hung or trickling model call, and whether it needs a hard deadline.
- Work, and a paid retry, that goes on after the 504 with CPU given only during requests.
- That `/health` and `/ready` reach the container, from a probe and from outside.
- The wait Anthropic really asks for at 10 requests a minute, if the deploy meets one.

## Risks / Trade-offs

- [A provider paraphrases or partly quotes the question in an error] → Accepted for the message that
  shows a spent budget. No such quote was seen, and nothing guarantees there's none.
- [A one-word question is also a word of the provider's message] → That word is replaced. The status
  and the error code remain.
- [A bug's message is lost in public] → Frames and types locate it, and `--log-questions` gives the
  message locally.
- [A dependency adds another logger or warning that prints input] → The marker test reads the whole
  process's standard output and error, not only the request log.
- [Someone installs an OpenTelemetry SDK and sets the Anthropic SDK's content-tracing variable] →
  Out of scope: the lock has only the API package, which exports nothing.
- [Ollama writes input in a warning, which the container passes on] → None seen. The image's marker
  test would show one for the question it asks.
- [A throttled scoring run of the configured model stops] → It keeps the questions it finished.
  Named candidates keep their own retries.
- [An SDK upgrade changes the hook's effect or the retry-count header] → The loopback tests use the
  real SDK, so the lock's upgrade fails them.
- [Create-app callers outside `rfc-serve` keep `ANTHROPIC_LOG`] → Only the command removes it. The
  API guide says so.

## Migration Plan

Breaking for the log's readers and for probes, as the changelog says. There's no deployment to
migrate. Rolling back is reverting the squash commit.
