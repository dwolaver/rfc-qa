# Proposal

## Why

The API can already answer a found answer's question again from the model's memory alone, but only
for a client that knows the route exists and that the server enabled it. The page from change 1
ignores it. Showing the two answers side by side is the clearest way to show a visitor what the RFCs
add. This is the second of step 6's three changes:

1. the page (complete);
2. this change, answers without the RFCs on the page;
3. the v0.6.0 release.

## What Changes

- **Each answer says whether an answer without the RFCs can be asked**, in a new field,
  `without_rfcs_url`. It holds the path to post to, `/api/query/<id>/without-rfcs`, or `null` when
  the server runs without `--memory-answers` or the answer wasn't found. It doesn't reflect the
  limit, because an answer already made is returned again at no cost. The field is in every answer,
  so the answer's schema is the same whether the feature is on or off.
- **The schema copy is exported with the route switched on**, so the page gets types for the answer
  without the RFCs and its errors. With the field always present, the copy is the default schema
  plus that route.
- **A found answer with a `without_rfcs_url` gets a button** that asks the same model without the
  RFCs. Its answer appears beneath the sources:
  - labelled as unchecked, with no sources, from the same model, and there only to compare;
  - shown as plain text, with line breaks kept and any Markdown symbols left as they are;
  - with a note when the model stopped at its length limit.
- **One request at a time.** While the answer without the RFCs is loading, nothing else can be asked.
  A new question clears it along with the previous answer.
- **The button goes away after a successful answer.** After an error the message appears in the
  comparison box, with its request ID, and the button stays.
- **`docs/web.md` and `docs/api.md`** explain the field, and that in development the button needs
  `rfc-serve --memory-answers N`, where each new answer is a paid call.
- **The roadmap** marks change 2 complete, and adds Markdown rendering to its "Decisions for later".

Out of scope:

- Rendering Markdown in either answer. It's recorded in the roadmap for later.
- Naming the model or provider on the page, and showing timings.
- Any change to how answers without the RFCs are made, remembered or limited, or to their route,
  body and errors.
- The real spending cap, which is one of step 8's guardrails. The route stays off by default.
- Asking without the RFCs for a declined answer, and asking it for a question that wasn't asked
  first.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `http-api`: each answer carries `without_rfcs_url`; the schema while the feature is off now differs
  from the schema before it existed by that field alone, and the schema while it's on describes
  `POST /api/query` the same way.
- `web-page`: a found answer offers the answer without the RFCs, labelled as unchecked, shown as
  text, with its errors.
- `continuous-integration`: the schema copy that the page's types come from is the one the server
  publishes with answers without the RFCs enabled.

## Impact

- **API:** the answer body gains one field, `without_rfcs_url`, a string or `null`. It's an
  addition, so clients that ignore unknown fields are unaffected. `src/rfc_qa/api/app.py`.
- **Code:** `scripts/export_openapi.py`; `web/src/api/client.ts`, `web/src/App.tsx` and a new
  component for the answer without the RFCs.
- **Tests:** API tests for the field, the schema test for the copy, and the page's Vitest tests.
- **Dependencies:** none.
- **Cost:** none in tests or CI. Checking the button on the real server is three paid calls, made
  only with the owner's approval.
- **Documentation:** `docs/api.md`, `docs/web.md`, `docs/roadmap.md`, `ARCHITECTURE.md` and the
  changelog.
