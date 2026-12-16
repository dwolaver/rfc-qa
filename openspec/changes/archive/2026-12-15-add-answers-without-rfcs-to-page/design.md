# Design

## Context

See proposal.md for the motivation, and the specs for the behaviour.

- In `src/rfc_qa/api/app.py`, `answer_response()` builds `AnswerBody` (id, found, answer, citations,
  timings). In `ask`, the answer is built first, and then, only when `recent is not None and
  response.found`, `recent.remember(request_id, question)` stores the question for the route
  `POST /api/query/{query_id}/without-rfcs`. That route exists only when `create_app()` gets
  `memory_answers` above 0, and its answer is `MemoryAnswerBody` (id, query_id, answer, cut_off,
  timings). Its errors use `MemoryErrorBody`, which has the same shape as `ErrorBody` with two more
  codes.
- The http-api spec promises that the schema while the feature is off equals the schema from before
  it existed, and that the schema while it's on describes `POST /api/query` the same way. A field in
  every answer breaks the first promise, so both are reworded in this change's delta.
- `scripts/export_openapi.py` writes `create_app().openapi()`, the default schema, to
  `web/openapi.json`. `tests/scripts/test_export_openapi.py` checks that the copy equals what the
  default application publishes. The page's types in `web/src/api/schema.d.ts` are generated from
  the copy, so today they have no types for the route.
- On the page, `App` holds one status (idle, waiting, or done with a result), and `ask()` in
  `web/src/api/client.ts` never rejects: it resolves to an `answer`, `apiError` or `unreachable`
  result. `Answer` shows the found answer and its `Sources`. `ErrorNotice` shows an error's message
  and ID, or the fixed message for a server the page can't use.
- The page's content security policy allows requests only to its own origin.

## Goals / Non-Goals

**Goals:**

- The page needs no knowledge of how the server was started: the answer says whether the button
  appears.
- The answer body has one shape, whether the feature is on or off.
- An answer without the RFCs never looks like a checked answer, and nothing in it is interpreted.

**Non-Goals:**

- Rendering Markdown, in either answer. The roadmap records it for later.
- Changing the route for answers without the RFCs, its body, its errors, its memory or its limit.
- Supporting a server behind a proxy that adds a path prefix. Step 7 or 8 decides that, if it's ever
  needed.

## Decisions

### The field is in every answer, `null` while the feature is off

`AnswerBody` gains `without_rfcs_url: str | None` with no default, so the schema marks it required
and nullable, and the generated type is `string | null`. In `ask`, the server decides first whether
it remembers the answer, the same test as today, then remembers it and builds the answer with the
path or `None`. The path is built from the same template string as the route's decorator, so the two
can't drift apart.

The field holds a path from the server's root, not a full URL. The page and the API share an origin,
and a full URL would need the server to trust the `Host` header.

It doesn't reflect the limit. An answer already made is returned again at no cost, and the limit can
be used up between the answer and the click anyway. A click after the limit gets
`MEMORY_LIMIT_REACHED`, which the page shows.

Alternatives considered:

- **The field only while the feature is on.** The answer would have two shapes, FastAPI would need
  two response models, and the page would have to treat a missing field as `null`. The existing
  "Schema while off" promise would hold as written, but the page gains nothing from that.
- **A route that says whether the feature is on.** One more request on every page load, and it
  still couldn't say whether a given answer was remembered: a declined answer never is.
- **A boolean, with the page building the path.** Simpler, but it puts the route's shape in two
  places, and the page would break silently if the route ever moved.

### The schema copy is exported with the route on

`scripts/export_openapi.py` writes `create_app(memory_answers=1).openapi()`. The limit's value
doesn't appear in the schema, so 1 is as good as any. The copy is then the default schema plus the
route and its two bodies, and the page's types include `MemoryAnswerBody` and `MemoryErrorBody`.

`tests/scripts/test_export_openapi.py` checks the copy against `/openapi.json` of
`create_app(memory_answers=1)`. A second test checks the reworded "Schema while off" promise from the
other side: the default application's schema equals the copy with the route's path and the two
memory bodies taken out. Together they mean the answer body, `without_rfcs_url` included, is the same
in both modes.

Alternative considered: two copies, one per mode. It doubles the drift checks, and the page would
still need the "on" copy for its types.

### The page trusts the path only for its own answer

The page shows the button only when `found` is true and `without_rfcs_url` equals
`/api/query/<id>/without-rfcs` for the answer's own `id`, with the ID encoded as a path segment. It
posts to that string. The content security policy would block any other origin anyway, but this
check also stops a malformed or unexpected path from becoming a request at all, and keeps the page's
rule in one place in `client.ts`.

`client.ts` gains `askWithoutRfcs(path, queryId)`, which never rejects and resolves to:

- `memoryAnswer`, when the body has a string `id`, a `query_id` equal to `queryId`, a string `answer`
  and a boolean `cut_off`;
- `apiError`, for the API's error body, using the same check as `ask()`;
- `unreachable`, for anything else.

Timings are in the body but the page doesn't read them.

### State stays in `App`, the view in one new component

`App` keeps a second status for the comparison next to the question's: none, waiting, or done with a
result. Asking a question resets it to none. While either status is waiting, the question form, the
examples and the button are disabled, so only one request is ever in flight. When the comparison's
response arrives, `App` checks it still belongs to the shown answer before storing it.

A new `web/src/components/WithoutRfcs.tsx` renders, after the sources:

- the button, when the comparison is none, or done with an error;
- the waiting message, "Asking the same model without the RFCs…";
- the answer: the heading "Without the RFCs", the notice, the text, and the cut-off note when
  `cut_off` is true;
- an error, through `ErrorNotice` with a heading of its own, "The answer without the RFCs couldn't be
  made", so it doesn't read as the question failing.

It renders inside the result's live region, so its result is announced like the question's.

### Plain text with `white-space: pre-wrap`

The text is one React text node in an element styled `white-space: pre-wrap`, so line breaks and
indentation show as written and nothing is parsed. The found answer splits paragraphs at blank lines
because its prompt asks for plain paragraphs. An answer without the RFCs has no prompt and usually
comes as Markdown, so its single line breaks carry list items and headings, and need keeping.

The block is styled apart from the found answer: a muted background, a border and the heading, so
the two can't be mistaken for each other.

### The button stays after an error

As decided, every error keeps the button. A retry after `BUSY` or `TIMED_OUT` can work: a timed-out
call keeps running, and once it finishes its answer is returned at no cost. A retry after
`ANSWER_NOT_AVAILABLE` or `MEMORY_LIMIT_REACHED` can't work in this run of the server, but it costs
nothing either, because the server refuses it before calling a model. Keeping one rule is simpler
than hiding the button for some codes.

### Labels

The page says "the same model" and never names it. The API doesn't expose the model's name, and the
point is the comparison, not the model. The notice reads: "The same model's answer from its memory
alone, with no RFC passages and no sources. It isn't checked and may be wrong, and is shown only to
compare."

### Documentation

- `docs/api.md`: `without_rfcs_url` in the answer example and the field list, and a sentence in
  "Answers without the RFCs" that a client should use the field rather than build the path.
- `docs/web.md`: what the button shows, and that in development it needs
  `rfc-serve --memory-answers N`, where each new answer is a paid call.
- `docs/roadmap.md`: change 2 complete, and "Later: Markdown in answers" in "Decisions for later".
  Rendering would apply to both answers at once, so the unchecked one never looks more polished, and
  would keep HTML switched off.

## Risks / Trade-offs

- [Clients that reject unknown fields break on the new field] → It's an addition to a body no
  published client uses yet, and the changelog records it.
- [The button makes paid calls one click away] → The route is still off by default, and
  `--memory-answers` caps the calls in a run. The real spending cap stays with step 8, and the
  roadmap already says so.
- [An unchecked answer reads as convincing as the checked one] → The heading, the notice, the muted
  style, no sources and raw Markdown all set it apart.
- [A visitor waits and the comparison times out] → The error says so, the button stays, and a retry
  returns the late answer at no cost once it's saved.
- [A path prefix from a proxy would break the path] → No deployment uses one yet. The field can carry
  a prefixed path later without the page changing, if the page's check is relaxed with it.

## Migration Plan

No migration. The field is additive and the page and API ship together. Rolling back is reverting
the merge commit.
