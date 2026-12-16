# Proposal

## Why

The page says its answers come from "the indexed RFCs", but nothing tells a visitor which RFCs those
are, so they can't aim a question at what the corpus covers. A question outside it is declined, which
looks like a failure of the system rather than of the question. The page's name, "rfc-qa", is the
repository's name and says nothing to a visitor. Step 6 now has four changes:

1. the page (complete);
2. answers without the RFCs on the page (complete);
3. this change, the corpus and the page's name;
4. the v0.6.0 release.

## What Changes

- **`GET /api/corpus`** lists the RFCs in the index the server uses: each one's number, title,
  family, link at the RFC Editor, and the corpus RFCs that obsolete it, if any. It's read from the
  index on each request, so a rebuilt index shows without a restart, as it does for questions. Like
  every `/api` route it carries a request ID and writes a request log line. An index that can't be
  read gets the existing `INDEX_UNAVAILABLE` error.
- **The page says what the corpus covers**, near the question box:
  - a one-line summary, such as "Answers come from 59 RFCs on HTTP, TCP and TLS.";
  - a collapsible "Which RFCs?" list, grouped by family, each RFC linked to its page at the RFC
    Editor, and each obsolete RFC marked with the RFCs that replace it.

  If the corpus can't be fetched, the page leaves out both and asking works as before.
- **The page is named "RFC Answer Service"**, in its heading and its browser tab, with an intro that
  no longer depends on knowing what "the indexed RFCs" are. The project, the package and the
  commands keep the name rfc-qa.
- **The schema copy and the page's types** include the new route, through the existing export.
- **The roadmap** splits step 6 into four changes, with the release as change 4.

Out of scope:

- Searching or filtering the list, and showing how many sections or chunks each RFC has.
- Choosing which RFCs a question searches.
- Describing what each family covers beyond its RFCs' titles.
- Any change to ingestion, the index or how questions are answered.
- Renaming the repository, the package or the commands.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `http-api`: a new route lists the RFCs in the index.
- `web-page`: the page says what the corpus covers, and has a name of its own.

## Impact

- **API:** a new route, `GET /api/corpus`, and its body in the schema. No existing route or body
  changes. `src/rfc_qa/api/app.py`, and a reader in `src/rfc_qa/retrieval/keyword_index.py`.
- **Code:** `web/index.html`, `web/src/App.tsx`, `web/src/api/client.ts` and a new component for the
  corpus; the schema copy and the generated types.
- **Tests:** API and index tests for the route, the export's schema test, and the page's tests.
- **Dependencies:** none.
- **Cost:** none. The route never calls a model, and checking it in a browser uses fake models.
- **Documentation:** `docs/api.md`, `docs/web.md`, `docs/roadmap.md`, `ARCHITECTURE.md` and the
  changelog.
