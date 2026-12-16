# Design

## Context

See proposal.md for the motivation, and the specs for the behaviour.

- The index, `index.db`, has a `chunks` table with each chunk's `rfc_number`, `rfc_title` and
  `family`, and an `obsolete_rfcs` table of `(rfc, obsoleted_by)` pairs between corpus RFCs.
  `keyword_index.obsolete_rfcs(path)` already reads the second, and raises `IndexUnavailableError`
  for a missing or unreadable index, or one built before it recorded obsolete RFCs.
  `keyword_index.list_sections(path)` is a similar read of distinct values from `chunks`.
- A question reads the index on every request, through `query()`, so a rebuilt index is used without
  restarting `rfc-serve`. `_readiness` in `src/rfc_qa/api/app.py` finds the index with
  `paths.resolve_data_dir(server.data_dir, ...).file(paths.INDEX_FILE)`.
- Every `/api` request gets an ID, is logged by `log_request` with an outcome, and fails with the
  error body. `QUERY_ERRORS` holds `INDEX_UNAVAILABLE`'s status, 503, and its fixed message.
- `citation_url` in `src/rfc_qa/query.py` builds section links from `_RFC_PAGE`, the RFC Editor's
  page for an RFC.
- `web/src/main.tsx` renders `App` inside React's `StrictMode`, which runs each effect twice in
  development, but once in a production build.
- `scripts/export_openapi.py` exports the schema with answers without the RFCs on, and the page's
  types are generated from it.

## Goals / Non-Goals

**Goals:**

- The page shows the corpus the server can actually answer from, including a custom one.
- A failure to read the corpus never gets in the way of asking.
- The route costs nothing: no model, no slot, and a single short read of the index.

**Non-Goals:**

- Caching the list on the server or in the browser.
- Describing the families beyond their RFCs' titles.

## Decisions

### Read from the index on every request

`keyword_index.list_rfcs(path)` returns one `(number, title, family)` row per RFC with a chunk, by
grouping `chunks` on `rfc_number`, in ascending order. The route combines it with `obsolete_rfcs`
and a new `rfc_url(number)` in `query.py`, which `citation_url` also uses, so both links come from
one template.

The route reads the index on each request. The read is a few milliseconds for 59 RFCs, and it
follows a rebuilt index the way questions do.

Alternatives considered:

- **Read once when the server starts.** This was the first idea. It saves a read per request, but a
  server started before `rfc-ingest` would list nothing until restarted, and a rebuilt index would
  show the old corpus beside answers from the new one.
- **Cache keyed on the index file's modification time.** Correct, but more code than the read it
  saves.
- **Read `corpus.toml`.** It lists what ingestion should index, not what the index holds, and the
  server doesn't otherwise read it.

### The route runs in a worker thread, under the question deadline, without a slot

The handler runs the read with `run_in_threadpool` inside `asyncio.wait_for(..., timeout_seconds)`,
so a stuck disk returns `TIMED_OUT` rather than holding the request. It doesn't take one of the
slots that limit questions: it calls no model and finishes quickly, and a visitor loading the page
while questions fill every slot should still see the corpus.

Its failures use the error body and `QUERY_ERRORS`' status and message for `INDEX_UNAVAILABLE`, and
`INTERNAL_ERROR` for a bug, as `POST /api/query` does. `log_request` gets outcome `listed` or
`failed`, `question=None` and the error's detail. The request log's other fields are null or false,
as for a request that isn't a question.

### The body

`CorpusBody` is `{id, rfcs}`, and each `CorpusRfcBody` is `{number, title, family, url,
obsoleted_by}`, every field required. `obsoleted_by` is a list rather than a boolean, so the page can
name the replacements. The index only records obsoletion between corpus RFCs, so a list never names
an RFC the page can't link to.

### The page fetches once and keeps quiet on failure

`client.ts` gains `fetchCorpus()`, which never rejects and resolves to the list or `null`: `null` for
a network failure, an error status, a body that isn't JSON, or one that fails `isCorpus`. `App` calls
it in an effect on mount, stores the list, and ignores the result if the component has unmounted.
Under `StrictMode` in development the effect runs twice and makes two requests; a production build
makes one, which is what the spec describes.

A new `web/src/components/Corpus.tsx` renders, between the intro and the question form:

- the summary, built by `corpusSummary(rfcs)`: the count with "RFC" or "RFCs", and the families in
  alphabetical order, in capitals, joined with commas and "and";
- a native `<details>` element with the summary text "Which RFCs?", holding one `<h3>` and one list
  per family. The element needs no state, opens with the keyboard, and stays closed by default.

Each entry is a link with the label "RFC <number>: <title>", with `target="_blank"` and
`rel="noopener noreferrer"` as source links have. An obsolete entry gets text after the link:
"Obsolete, replaced by RFC 9110 and RFC 9112." The same muted style as the obsolete source mark is
used, in words, so it reads without colour.

Nothing is shown while the request is pending or after it fails, so the page never flashes a
placeholder.

### Naming

The heading and `<title>` become "RFC Answer Service". The intro becomes "Ask a question about the
Internet's protocol standards, the RFCs, and get an answer with the sections it comes from." The
`<meta name="description">` matches it. The caution about answers and the declined answer's heading
keep saying "the indexed RFCs", which the summary now explains.

### Documentation

- `docs/api.md`: a "The corpus" section with the route, an example body and its errors, and the
  route in the request log's outcomes.
- `docs/web.md`: the summary and the list in "What the page shows", and the page's new name.
- `docs/roadmap.md`: step 6 in four changes, this one complete, the release as change 4.
- `ARCHITECTURE.md`: the route, the page's new request and component, and the outcome `listed`.

## Risks / Trade-offs

- [A large custom corpus makes a long list] → It's collapsed by default. The default corpus is 59
  RFCs.
- [Each page load reads the index once] → The read is small and needs no slot. Step 8's guardrails
  cover request rates for the whole API.
- [The summary disappears when the index is unavailable] → Questions fail in that case too, with
  their own error, and readiness reports the index.
- [Two corpus requests in development under `StrictMode`] → Development only, and harmless.

## Migration Plan

No migration. The route is new, and the page and API ship together. Rolling back is reverting the
merge commit.
