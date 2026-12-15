# Proposal

## Why

A citation names an RFC section but gives no way to open it, and doesn't say when its RFC has been
replaced. In each of the three v0.5.0 baseline runs, 9 of the 71 or 72 answers with citations cite
only obsolete RFCs. All 9 are right to, because their questions name that RFC, but a reader who asks
about RFC 8446 or RFC 7540 isn't told that it has been replaced. Step 6's page needs both facts to
link a source and mark a stale one.

This is the second of roadmap step 5's three changes.

## What Changes

- **A link on every citation**, `url`: the RFC's HTML page at the RFC Editor, at the cited section
  when it is numbered or is an appendix, and otherwise at the top of the document.
- **An obsolete mark on every citation**, `obsolete`: true when the index records another corpus RFC
  that obsoletes the cited one. This is the status that status-aware ranking already uses.
- **The same two fields everywhere a citation appears:**
  - `query()`'s `Citation`;
  - `rfc-query`, which prints each source's link below it and marks an obsolete one;
  - `POST /api/query` and its OpenAPI schema;
  - the run files answer scoring writes.
- **BREAKING** for code that constructs a `Citation` itself: both fields are required. Code that
  only reads citations is unaffected.
- **`rfc-query`'s output changes:** each source takes two lines instead of one.

Out of scope:

- Retrieval, the prompt, the answer schema and which passages are cited.
- The index: its schema and contents stay as they are, so no one has to run `rfc-ingest` again.
- Which RFC replaces an obsolete one. The roadmap asks only whether it is obsolete.
- `rfc-search`, which prints passages rather than citations.
- How the page shows a link or a stale source (step 6).
- The answer without the RFCs (step 5's third change).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `answer-generation`: each citation also gives a link to its text and whether its RFC is obsolete.
- `query-interface`: `rfc-query` prints each citation's link and marks an obsolete source.
- `http-api`: each citation in an answer, and in the published schema, has the two fields.

## Impact

- **Code:** `src/rfc_qa/query.py` and `src/rfc_qa/api/app.py`.
- **Tests:** the query and API tests, and the one helper in the answer scoring tests that constructs
  a `Citation`.
- **Dependencies, configuration and network:** none. A link is worked out from the RFC and section
  numbers, and is never fetched.
- **Baselines:** v0.5.0 still describes the answers, because the model is sent the same request.
  Committed run files without the fields are still read, since no script reads either field.
- **Documentation:** README, `docs/usage.md`, `docs/library.md`, `docs/api.md`, `docs/roadmap.md`,
  `ARCHITECTURE.md` and the changelog.
