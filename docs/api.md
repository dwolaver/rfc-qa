# The HTTP API

[Back to README](../README.md)

`rfc-serve` answers questions over HTTP, the same way `rfc-query` does: with the same configuration,
the same index and the same answers. It's for a web page or another program to ask questions; the
commands in [Usage](usage.md) work as before. Switched off unless you ask for it, it can also give a
found answer's question to the same model [without the RFCs](#answers-without-the-rfcs), for
information.

## Installing and running it

The server needs FastAPI and uvicorn, which are in the `api` extra, so a plain install doesn't bring
them:

```
pip install '.[api]'
```

`rfc-serve` is installed either way. Without the extra it prints
`rfc-serve needs the api extra: install it with pip install 'rfc-qa[api]'.` and exits with status 1.

With the index built and the answer model's key set, as in the [quick start](../README.md#quick-start):

```
$ rfc-serve
A question holds its slot for at most 270 s, from the timeouts and deadline configured at startup, if each Ollama call ends within its timeout. A timeout limits each wait on a connection, so a trickling reply from Ollama can take longer.
Visitor guards: all off. A visitor's address is the connection's, questions are answered wherever the visitor is, and no visitor is limited.
INFO:     Started server process [12345]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

| Flag | What it sets | Default |
| --- | --- | --- |
| `--host` | The address to listen on | `127.0.0.1`, this machine only |
| `--port` | The port to listen on | `8000` |
| `--timeout` | Seconds a visitor waits for an answer before getting `TIMED_OUT` | `30` |
| `--max-in-flight` | Questions worked on at once, from 1 to 32 | `8` |
| `--memory-answers` | The most [answers without the RFCs](#answers-without-the-rfcs) one run of the server makes; 0 turns them off | `0` |
| `--web-dir` | A directory of a built web page to [serve at `/`](#serving-the-page), beside the API | none: no page |
| `--no-docs` | Turn off FastAPI's pages at `/docs` and `/redoc`, which load scripts from other sites; `/openapi.json` stays | on: both pages |
| `--behind-proxy` | Take a visitor's address from the proxy's entry in `X-Forwarded-For`, as [Visitor guards](#visitor-guards) gives; only behind such a proxy | off: the connection's address |
| `--region-list FILE` | Answer questions only from visitors whose address is in this list, plain or gzipped; see [Visitor guards](#visitor-guards) | none: every visitor is answered |
| `--visitor-limits` | Limit each visitor to 5 questions a minute and 30 a day; see [Visitor guards](#visitor-guards) | off |
| `--log-questions` | Log [questions' text](#questions-in-the-log), bugs' whole tracebacks and providers' messages as they came, and leave `ANTHROPIC_LOG` to the SDK: for local use | off: no question text |
| `--config-dir` | The directory holding `query.toml` | as for the commands, in [Configuration](configuration.md#choosing-the-configuration-directory) |
| `--data-dir` | The directory holding `index.db` | as for the commands, in [Configuration](configuration.md#choosing-the-data-directory) |
| `-v`, `-vv` | The library's progress and details on standard error, as in [Usage](usage.md#seeing-what-the-commands-are-doing) | off |

The server reads the configuration when it starts, and stops with an error, as the commands do, if
it can't. Each question reads it again, so an edit to `query.toml` takes effect at the next question
without a restart. The bound stated at startup doesn't include such an edit: a longer timeout can
hold a slot past it, until a restart states the new bound. The server starts without an index, so
that one can be built while it runs; until then questions get `INDEX_UNAVAILABLE`.
`python -m rfc_qa.api` runs the same command.

## Serving the page

With `--web-dir`, the server also serves a built web page from that directory, on the same address
as the API, so the page and the API share one origin:

```
rfc-serve --web-dir web/dist
```

- **What is served.** `index.html` at `/`, and every other file of the directory at its own path. A
  path that names no file gets FastAPI's own 404, and isn't in the request log.
- **The API comes first.** A file in the directory never replaces a route: every path under `/api`,
  and `/health`, `/ready`, `/openapi.json`, and `/docs` and `/redoc` while they're on, answer as
  they do without a page.
- **Only the directory.** A path that leads out of it, by `..` or through a symbolic link, gets a 404.
- **The page's headers.** Each file is sent with a `Content-Security-Policy` that lets the page load
  scripts, styles, fonts and data only from its own origin and stops other sites from framing it,
  and with `X-Content-Type-Options: nosniff`. `index.html` is also sent with
  `Cache-Control: no-cache`, so a browser picks up a new build. The API's responses don't change.

The server checks the directory when it starts. If it doesn't exist or holds no `index.html`, as
before the page is built, or its `index.html` is a symbolic link that leads outside it, which would
never be served, `rfc-serve` prints its usage message and exits with status 2. Without the
flag, no page is served and `/` is a 404.

The page isn't part of the Python package, so `pip install` never needs Node. [The web page](web.md)
describes building it.

## Asking a question

Post the question as JSON to `/api/query`:

```
curl -s http://127.0.0.1:8000/api/query \
  -H 'Content-Type: application/json' \
  -d '{"question": "What does a 404 status code mean?"}'
```

An answer has status 200. This one is an example, with its answer shortened:

```json
{
  "id": "5f0c3a9e2b7d4c1e8a6f9b2d4e7c1a3f",
  "found": true,
  "answer": "A 404 (Not Found) status code indicates that the origin server did not find a current representation for the target resource ...",
  "citations": [
    {
      "chunk_id": "rfc9110-s15.5.5-p0",
      "rfc_number": 9110,
      "rfc_title": "HTTP Semantics",
      "section_number": "15.5.5",
      "section_title": "404 Not Found",
      "url": "https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5",
      "obsolete": false
    }
  ],
  "timings": {
    "total_ms": 2140,
    "retrieval_ms": 180,
    "generation_ms": 1950,
    "prompt_tokens": 2183,
    "answer_tokens": 95
  },
  "without_rfcs_url": null
}
```

Each citation always has these seven fields. `url` is the RFC's page at the RFC Editor, and is
worked out from the RFC and section numbers without fetching it. It opens:

- at the section, for most numbered sections and appendices;
- at the top of the document for an abstract or an unnumbered security section, which get no
  fragment;
- at the top of the document for most sections of RFC 1122 and RFC 1323, and for section 1 of RFC
  793. Those pages have no anchor for them, so the link's fragment finds nothing.

`obsolete` is true when another RFC in the corpus obsoletes the cited one. It is the corpus's view:
an RFC replaced only by one outside the corpus isn't marked. A question can ask about an obsolete
RFC by name, so a marked source isn't necessarily a wrong one.

`timings` always has these five fields. `total_ms` is the whole question, `retrieval_ms` includes
embedding the question, and `generation_ms` and the token counts are the answer model's. A figure
that wasn't measured is `null`.

`without_rfcs_url` is always there. It's the path to post to for the same question's
[answer without the RFCs](#answers-without-the-rfcs), or `null` when there is none: the server runs
without `--memory-answers`, as in this example, or the answer wasn't found.

A question the indexed RFCs don't answer isn't an error. It also has status 200, with `found` false,
the answer `The indexed RFCs don't answer this question.` and no citations:

```json
{
  "id": "0b8e1d5c7a2f4e3b9c6d8a1f2e5b7c4d",
  "found": false,
  "answer": "The indexed RFCs don't answer this question.",
  "citations": [],
  "timings": {"total_ms": 1480, "retrieval_ms": 170, "generation_ms": 1300, "prompt_tokens": 2051, "answer_tokens": 12},
  "without_rfcs_url": null
}
```

The same holds when the model's answer is rejected: when it says it found an answer but none of
its citations names a passage it was given, or the answer is blank. The request log tells the two
apart.

## The corpus

`GET /api/corpus` lists the RFCs in the index the server uses, so a client can say what questions
it can answer:

```
curl -s http://127.0.0.1:8000/api/corpus
```

The answer has status 200. This one is an example, shortened to three of its RFCs:

```json
{
  "id": "2d4f8a1c9b3e4d7f8a6c1e5b9d2f4a7c",
  "rfcs": [
    {"number": 2616, "title": "Hypertext Transfer Protocol -- HTTP/1.1", "family": "http", "url": "https://www.rfc-editor.org/rfc/rfc2616.html", "obsoleted_by": [7230, 7231, 7232, 7233, 7234, 7235]},
    {"number": 9110, "title": "HTTP Semantics", "family": "http", "url": "https://www.rfc-editor.org/rfc/rfc9110.html", "obsoleted_by": []},
    {"number": 9293, "title": "Transmission Control Protocol (TCP)", "family": "tcp", "url": "https://www.rfc-editor.org/rfc/rfc9293.html", "obsoleted_by": []}
  ]
}
```

There's one entry for each RFC with a chunk in the index, in ascending order of number. `url` is the
RFC's page at the RFC Editor. `obsoleted_by` lists the RFCs in the corpus that obsolete it, and is
empty for a current RFC.

The list is read from the index on every request, so a rebuilt index shows at once, without
restarting the server. The route takes no body, never calls a model and doesn't use one of the
question slots, but it has the same deadline as a question. An index that is missing or can't be
read gets 503 `INDEX_UNAVAILABLE`, a read that runs past the deadline gets 504 `TIMED_OUT`, and
each request writes a [request log](#the-request-log) line with outcome `listed` or `failed`.

## Answers without the RFCs

With `--memory-answers` above 0, the server can also show what the same model says to a found
answer's question from its memory alone: no passages, no system prompt and no answer format, only
the question. **These answers are for information. They have no sources, nothing checks them, and
they may be wrong.** They can be off-topic or hold markup too, as the model has no rules to follow,
so show them as text, never as HTML.

They are off by default. Then the route doesn't exist (404 `NOT_FOUND`), the schema doesn't have it,
the server remembers no question, and every answer's `without_rfcs_url` is `null`.

While they're on, a found answer's `without_rfcs_url` is the path of its route,
`/api/query/<id>/without-rfcs`. Post to that path rather than building it. It doesn't say whether
the limit is used up, because an answer already made is returned again at no cost: a post after the
limit gets [`MEMORY_LIMIT_REACHED`](#errors-of-this-route).

### Comparing by hand

Start the server with a small limit:

```
rfc-serve --memory-answers 5
```

With Anthropic as the provider, every question and every new answer without the RFCs is a paid call.
The server's process needs the key for as long as it runs, so stop the server when you've finished.

Ask a question, and copy the `without_rfcs_url` from a response whose `found` is true:

```
curl -s http://127.0.0.1:8000/api/query \
  -H 'Content-Type: application/json' \
  -d '{"question": "What does a 404 status code mean?"}'
```

Within 15 minutes, post to that path, with no body:

```
curl -s -X POST http://127.0.0.1:8000/api/query/5f0c3a9e2b7d4c1e8a6f9b2d4e7c1a3f/without-rfcs
```

The page at `http://127.0.0.1:8000/docs` can send both requests as well. An answer has status 200.
This one is an example, with its answer shortened:

```json
{
  "id": "c27a9d0e4b1f4a6d8e3b5c7f9a1d2e40",
  "query_id": "5f0c3a9e2b7d4c1e8a6f9b2d4e7c1a3f",
  "answer": "A 404 status code means the server couldn't find the requested page ...",
  "cut_off": false,
  "timings": {"total_ms": 1210, "retrieval_ms": null, "generation_ms": 1190, "prompt_tokens": 18, "answer_tokens": 142}
}
```

`id` is this request's own and `query_id` the earlier answer's. `cut_off` is true when the text was
cut off at `llm.max_answer_tokens`: it's returned as far as it got. `retrieval_ms` is always `null`,
as nothing is retrieved.

The configuration is read when the answer is requested, so an edit to `query.toml` since the
question was asked changes the model or the limit on its length.

### What the server remembers

- **Only found answers.** It keeps each one's ID and question, in memory only, for 15 minutes and for
  at most the 1,000 newest. A declined, rejected, failed or timed-out question is never kept. A
  restart forgets them all.
- **One answer for each ID.** A successful answer without the RFCs is kept with its ID, and a second
  request gets it again with no model call. Requests that arrive while the call runs wait for it. A
  failed call isn't kept, so asking again makes a new one.
- **The question comes only from that memory.** A body, query string or header can't supply or change
  it.

### The limit

`--memory-answers` is the most model calls for these answers in one run of the server. Each call
counts when it starts, also if it fails or times out, as it may still be billed. An unknown ID, a
`BUSY`, a kept answer and waiting for another request's call don't count. The count starts again when
the server restarts.

**The limit isn't a spending cap.** It doesn't cover `/api/query`, and each server process has its
own. Nor does it stop the route being used as open chat: a question that mixes an RFC topic with
another request can get a found answer, and its answer without the RFCs follows no rules.

### Errors of this route

The route has two codes of its own, beside those of a question, which it uses in the same way:

| Status | Code | Message |
| --- | --- | --- |
| 404 | `ANSWER_NOT_AVAILABLE` | `There's no recent answer with that ID to compare.` |
| 503 | `MEMORY_LIMIT_REACHED` | `The server has used up its answers without the RFCs.`, with no `Retry-After` |

An ID that was never issued, has expired or belongs to a question with no found answer gets the same
404. Each call takes a place under `--max-in-flight` and has the `--timeout` deadline, as a question
does. A used-up limit is reported before `BUSY`, since waiting won't help. With `--region-list`, a
visitor outside the places served gets `REGION_NOT_SERVED` here too, before the ID is looked up;
`--visitor-limits` doesn't count these calls, which `--memory-answers` already caps.

## Errors

A question that can't be answered gets an error status and a body with the request's ID, a code and
a fixed message:

```json
{
  "id": "59895ffe6cba408cb7e7e8f0486fc4e7",
  "error": {"code": "CONFIG_INVALID", "message": "The server isn't configured correctly."}
}
```

The message is the same every time for its code, so it never shows a path, a setting or a
provider's reply. The detailed message goes to the request log, under the same ID.

| Status | Code | Message |
| --- | --- | --- |
| 400 | `INVALID_QUERY` | `The question is empty.`, `The question is longer than 500 characters.` or `The request must be a JSON object with a question string.` |
| 403 | `REGION_NOT_SERVED` | `Questions are answered only for visitors in the United States and Canada.` |
| 404 | `NOT_FOUND` | `The API has no such route.` |
| 405 | `METHOD_NOT_ALLOWED` | `This route doesn't accept that method.`, with the header `Allow` |
| 500 | `CONFIG_INVALID` | `The server isn't configured correctly.` |
| 500 | `INTERNAL_ERROR` | `Something went wrong on the server.` |
| 502 | `MODEL_INVALID_RESPONSE` | `The answer model gave a reply that couldn't be used. Try asking again.` |
| 503 | `INDEX_UNAVAILABLE` | `The RFC index isn't available right now. Try again later.` |
| 503 | `MODEL_UNAVAILABLE` | `The answer model isn't available right now. Try again later.` |
| 429 | `RATE_LIMITED` | `You've asked too many questions. Try again later.`, with the header `Retry-After` |
| 503 | `BUSY` | `The server is busy. Try again in a moment.`, with the header `Retry-After: 5` |
| 504 | `TIMED_OUT` | `The answer took too long. Try again later.` |

A question is checked before any model is called: it must be a string, not blank, and at most 500
characters as Python counts them. A body over 16 KiB is turned away as too long before the server
reads the rest of it. A missing key for the answer model is `CONFIG_INVALID`, since the server's
configuration has to change before any question can be answered.

`NOT_FOUND` and `METHOD_NOT_ALLOWED` answer a path under `/api` the API doesn't have, or a method its
route doesn't accept, such as `GET /api/query`; paths outside `/api` get FastAPI's own response.
`INTERNAL_ERROR` means a bug in the server: the request log records it, as its exceptions' types and
stack frames, or as the whole traceback with `--log-questions`.

## The deadline and the cap

Each question is answered in its own worker thread, so one visitor's wait for a model never holds up
another's. Two limits make sure every request ends:

- **The deadline.** A visitor waits at most `--timeout` seconds, then gets `TIMED_OUT`.
- **The cap.** At most `--max-in-flight` questions are worked on at once. A question past the cap
  gets `BUSY` at once, with `Retry-After`; questions never queue.

A running thread can't be stopped, so a question that times out keeps its place under the cap until
its work really finishes. How long that can take depends on the configuration's timeouts and
deadline, and the server states it when it starts: 270 s with the packaged settings. That's two
Ollama calls of up to 120 s each, then Anthropic's deadline of 30 s on the whole call, every try and
wait between tries included. At the deadline the call is stopped and the question fails with
`MODEL_UNAVAILABLE`. The bound rests on two conditions:

- **The configuration is the one read at startup.** An edit while the server runs isn't in the stated
  bound until a restart.
- **Each Ollama call ends within its timeout.** A timeout limits each wait on a connection rather
  than the whole call, so a reply from Ollama that trickles in can take longer. Ollama runs beside
  the server, so this isn't expected.

When Anthropic asks for a wait of more than 8 seconds, in `retry-after-ms` or `Retry-After`, it
isn't asked again: the question fails at once with `MODEL_UNAVAILABLE`, and its place is free. The
log's message gives the tries made and the wait asked. The same cap applies to `rfc-query` and to
[scoring the configured model](evaluation.md#scoring-answers), which share the client.

When a dependency hangs, for example Ollama accepting connections but never replying:

1. Each question gets `TIMED_OUT` at the deadline.
2. Once every place under the cap is held by such a question, new questions get `BUSY` at once.
3. `/health` still answers 200, and `/ready` answers 503 at the deadline, showing what it couldn't
   check and the capacity as `busy`.
4. As each held question's work ends, by its own timeout or because the dependency answers, its place
   is freed and logged. The server answers again without a restart.

## Visitor guards

A server open to anyone can turn on three guards, each with its own flag and each off by default.
The image turns all three on with one switch, as [Docker](docker.md) describes.

- **`--behind-proxy`: the visitor's address.** Behind a proxy, the connection comes from the proxy,
  so the visitor's address has to come from a header. Cloud Run appends the address it got the
  request from as the last entry of `X-Forwarded-For`, and keeps whatever the visitor wrote before
  it. With this flag the server takes that last entry and nothing else: not an earlier entry, not
  `Forwarded`, and no address at all when the request has two `X-Forwarded-For` headers or the last
  entry isn't an address. An IPv4-mapped IPv6 address counts as its IPv4 address. Without the flag
  the address is the connection's, and the header is ignored; uvicorn is told not to read it either.
  Use the flag only behind a proxy that appends the entry: reached directly, a visitor could write
  it.
- **`--region-list FILE`: the places served.** Questions are answered only for visitors whose
  address is in the list's ranges; any other visitor, and one with no address, gets
  `REGION_NOT_SERVED`. The list is built from DB-IP's free country database by
  `scripts/build_country_list.py`, and the one committed in `docker/countries/` serves the United
  States and Canada; its README says how to refresh it. Its first line names its source and month.
  The server reads it when it starts, and exits with status 2, naming the flag, when it's missing,
  empty or has a bad line. A database can place an address wrongly, and a VPN changes where a
  visitor seems to be, so the check keeps out casual use from elsewhere rather than everyone.
- **`--visitor-limits`: questions per visitor.** Each visitor may ask 5 questions in any minute and
  30 in any 24 hours. Past either, a question gets `RATE_LIMITED`, with `Retry-After` the seconds
  until a question would be counted again, the later of the two when both are full. A visitor is an
  IPv4 address, or an IPv6 /64, since one IPv6 home or phone network usually has a whole /64. All
  visitors with no address share one count. The counts are kept in memory only, so a restart or a
  new instance starts them again, and the server keeps at most 10,000 visitors, dropping the one
  counted longest ago.

The guards apply only to `POST /api/query`, and the region check also to the answer without the
RFCs. The page, `/api/corpus`, `/health`, `/ready` and the schema answer every visitor. A question
is checked in this order, and the first that fails answers it:

1. `INVALID_QUERY`, for a question that isn't valid.
2. `REGION_NOT_SERVED`, for a visitor outside the places served.
3. `RATE_LIMITED`, for a visitor past a limit.
4. `BUSY`, when every place under the cap is held.

A question that passes all four is counted against its visitor's limits, whatever its outcome: an
answer, a failure or a timeout each count. One turned away by any of the four isn't counted. Neither
model is called for a refused or limited question. The server says at startup which guards are on,
with the list's source line and the limits, and `/ready` reports them in `guards`.

## The request's ID

Every request to a path under `/api` gets a random ID of 32 lowercase hexadecimal characters. It's in
the body, as `id`, and in the `X-Request-ID` response header, whether the question was answered or
not, and it's the `id` of the request's line in the log. A visitor reporting a problem can quote it to
find the detailed message.

While [answers without the RFCs](#answers-without-the-rfcs) are on, a found answer's ID also gives
access for 15 minutes to an answer to its question, which can reveal the question, and using it can
spend one of the server's calls. A visitor who quotes such an ID shares that too.

## Health and the schema

- **`GET /health`** answers `{"status": "ok"}` with status 200 while the process is up. It checks
  nothing else, and answers even when every place under the cap is held.
- **`GET /ready`** answers 200 when a question could be answered now, and 503 otherwise, with each
  check's result, and `guards`, which says whether each visitor guard is on and doesn't change
  `ready`. It never calls a paid provider: for Anthropic it only checks that the key is set.
  It answers within the same deadline as a question. Only one set of checks runs at a time: a probe
  that comes while one runs waits for it, so frequent probes during a hang don't pile up.

  ```json
  {"ready": false, "checks": {"index": "ok", "embedding_model": "ok", "answer_model": "no_key", "capacity": "ok"}, "guards": {"behind_proxy": false, "region_check": false, "visitor_limits": false}}
  ```

  | Check | Results other than `ok` |
  | --- | --- |
  | `index` | `unavailable`: no index, or one a question can't use, such as one with no record of obsolete RFCs |
  | `embedding_model` | `unavailable`: Ollama can't be reached; `changed`: Ollama's model isn't the one the index was built with; `unchecked`: there's no index or configuration to check it against |
  | `answer_model` | `unavailable`: a local answer model can't be reached; `no_key`: the provider's key isn't set; `invalid_config`: the configuration can't be read, or doesn't fit its prompt budget with the index; `unchecked` |
  | `capacity` | `busy`: every place under the cap is held, when the checks end |

  The first three can also be `timed_out`, when the check didn't finish by the deadline.
- **`GET /openapi.json`** is the API's OpenAPI schema, with the question, answer and error bodies, so
  a client's types can be generated from it.
- **`GET /docs` and `GET /redoc`** are FastAPI's pages of the schema. They load scripts from jsDelivr,
  and `/redoc` fonts from Google. With `--no-docs`, or `create_app(api_docs=False)`, both and
  `/docs/oauth2-redirect` are 404, and `/openapi.json` is still served.

## The request log

The server writes one line of JSON to standard error for each request to a path under `/api`, with
or without `-v`. Requests to `/health` and `/ready` aren't logged, unless one meets a bug.

```json
{"id": "59895ffe6cba408cb7e7e8f0486fc4e7", "method": "POST", "path": "/api/query", "status": 500, "outcome": "failed", "late": false, "error_code": "CONFIG_INVALID", "error_detail": "Set ANTHROPIC_API_KEY to your Anthropic API key ...", "answer_rejected": false, "question": null, "question_chars": 12, "total_ms": null, "retrieval_ms": null, "model_load_ms": null, "generation_ms": null, "prompt_tokens": null, "answer_tokens": null, "cold_start": null}
```

| Field | What it holds |
| --- | --- |
| `id` | The request's ID |
| `method` | The method, or `(other)` for one that isn't a standard HTTP method |
| `path` | The path of a route the API has, or `(unknown)` for any other, so that text typed as a path isn't logged |
| `status` | The status it was answered with |
| `outcome` | `answered`, `declined`, `rejected` (the model's answer was turned down), `failed`, `timed_out`, `busy`, `refused` (`REGION_NOT_SERVED`) or `limited` (`RATE_LIMITED`); for an answer without the RFCs also `saved`, `limited` and `refused`; for the corpus `listed` or `failed` |
| `late` | `true` on the extra line for a timed-out question, written when its work finishes |
| `error_code`, `error_detail` | The error's code, and its detailed message, which the visitor doesn't see; for `INTERNAL_ERROR`, the exceptions' types and stack frames, or the whole traceback with `--log-questions`. A provider's message in it is at most 300 characters |
| `answer_rejected` | Whether the model's answer was rejected |
| `question` | `null`, or with `--log-questions` the question as the visitor sent it, cut to its first 500 characters |
| `question_chars` | The question's full length; `null` for a request that wasn't a question |
| `total_ms`, `retrieval_ms`, `model_load_ms`, `generation_ms`, `prompt_tokens`, `answer_tokens`, `cold_start` | Every timing the question measured, or `null` |

A request for an answer without the RFCs has the earlier answer's ID in its `path`, and that
answer's question's length as `question_chars`, with the question too under `--log-questions`, or
`null` for an ID the server doesn't remember. Only the request
that started a model call logs that call's timings and tokens, with `answered` or `failed`. One that
got another request's answer logs `saved`, and one refused by the limit `limited`, both with `null`
figures, so adding up the log counts each paid call once. Only the request that started a call gets
a late line.

A refused or limited question's line has its status, code and `question_chars`, and never the
visitor's address, country or block; Cloud Run's own request log keeps the address.

A bug gets one line wherever it's met, outside `/api` too, where the path is `(unknown)`. The line
is the bug's only record: the web server and the event loop print no traceback of it. Probes of
`/ready` that share one run of the checks share its line too, with the first probe's ID, and `late`
true if that probe had timed out.

A timed-out question gets a second line with `late` true when its work finishes, with the outcome it
would have had, so the log shows how long the hang lasted. When the work ends in a bug, that line
has `INTERNAL_ERROR` and the bug's types and stack frames.

### Questions in the log

**By default the server's output holds no question's text,** on standard output or standard error,
at any `-v`:

- The log's `question` is `null`, and `question_chars` keeps its length.
- A path the API doesn't have and an unusual method are placeholders.
- A bug is logged as types and frames, without its exceptions' messages, which can quote a question.
- Where Anthropic's or Ollama's error message quotes the question exactly, it's replaced with
  `(question)`. The rest of the message stays, so that a spent budget can be told from a bad request.
- `rfc-serve` removes `ANTHROPIC_LOG` from its environment, since the SDK's own log prints each
  request, question and all.

Two things stay possible:

- **A provider's paraphrase.** A message that quotes part of a question, or rewords it, isn't
  recognized.
- **A platform's own log.** A proxy or host in front of the server can log what it sees, such as each
  URL, whatever the server logs.

`--log-questions` turns questions, whole tracebacks, providers' messages as they came and the SDK's
`ANTHROPIC_LOG` back on, for debugging on your own machine. Keep that in mind before sharing such a
log. The placeholders for paths and methods stay.

A program that builds the app with `create_app` gets the same default, and `log_questions=True`
turns it on, with one difference: `create_app` leaves `ANTHROPIC_LOG` alone. Remove it yourself
before the SDK is first imported.
