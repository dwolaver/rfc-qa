# Tasks

## 1. The corpus route

- [x] 1.1 Add `list_rfcs(path)` to `src/rfc_qa/retrieval/keyword_index.py`, returning one
  `(number, title, family)` per RFC with a chunk, in ascending order of number, and raising
  `IndexUnavailableError` for a missing or unreadable index (design: "Read from the index on every
  request"). Add `rfc_url(number)` to `src/rfc_qa/query.py` and use it in `citation_url`. Test both
  in the existing index and query tests, including an index with several chunks of one RFC and a
  missing index. Verify with `pytest tests/` for those files and `mypy`.
- [x] 1.2 In `src/rfc_qa/api/app.py`, add `CorpusRfcBody`, `CorpusBody` and `GET /api/corpus`
  (design: "The route runs in a worker thread, under the question deadline, without a slot" and "The
  body"), logging outcome `listed` or `failed`. In `tests/test_api.py`, add tests for each scenario
  of the http-api delta:
  - the list, its order, `url` and `id` equal to `X-Request-ID`;
  - `obsoleted_by` for an obsolete and a current RFC;
  - a rebuilt index listed without a new application;
  - a missing index getting `INDEX_UNAVAILABLE` with no detail in the body;
  - `POST /api/corpus` getting 405 with `Allow: GET`;
  - the schema, on and off;
  - the request log's line for a listed and a failed request;
  - the corpus still listed while every question slot is taken.

  Verify with `pytest tests/test_api.py` and `mypy`.
- [x] 1.3 Write the schema copy again with `python -m scripts.export_openapi`, and run
  `npm run gen:api` in `web/`. Verify with `pytest tests/scripts/test_export_openapi.py` and
  `npm run check:api` once the types are staged.
- [x] 1.4 In `docs/api.md`, add a "The corpus" section with the route, an example body, its errors
  and its log outcome. Verify with `pytest tests/test_docs.py`.

## 2. The page

- [x] 2.1 In `web/src/api/client.ts`, add the `CorpusRfc` type from the generated schema, `isCorpus`
  and `fetchCorpus()`, which never rejects and resolves to the list or `null` (design: "The page
  fetches once and keeps quiet on failure"). In `web/src/api/client.test.ts`, test a list, an error
  body, an HTML 502, a network failure, and bodies missing `rfcs` or with an entry missing a field.
  Verify with `npm test` and `npm run typecheck` in `web/`.
- [x] 2.2 Add `web/src/components/Corpus.tsx`, with `Corpus({rfcs})` and `corpusSummary(rfcs)`, and
  fetch the corpus once in `App` on mount, rendering it between the intro and the question form.
  Add its styles to `web/src/styles.css`. Add tests in a new `web/src/components/Corpus.test.tsx` and
  in `web/src/App.test.tsx` for each scenario of the web-page delta's corpus requirements:
  - the summary for three families and for one, and for a single RFC;
  - the list collapsed at first, with families in order and RFCs in order;
  - each link's text, target and `rel`;
  - an obsolete RFC naming its replacements;
  - a title with markup shown as text;
  - nothing shown while loading, after `INDEX_UNAVAILABLE`, or for a body that isn't a corpus, with
    asking still working.

  Verify with `npm run check` in `web/`.
- [x] 2.3 Rename the page (design: "Naming"): the heading in `web/src/App.tsx`, the `<title>` and
  `<meta name="description">` in `web/index.html`, and the intro. Update the tests that name the
  heading, and test the document title. Verify with `npm run check` in `web/`.
- [x] 2.4 In `docs/web.md`, use the page's new name, and add the summary and the list to "What the
  page shows". Verify with `pytest tests/test_docs.py`.

## 3. Integration and project records

- [x] 3.1 Check the built page in headless Chromium, with no paid call, against the real index and
  fake models, outside the repository. Check that:
  - the summary reads "Answers come from 59 RFCs on HTTP, TCP and TLS.", and the list opens with the
    keyboard and shows the three families;
  - an obsolete RFC such as RFC 2616 names its replacements, and links open the RFC Editor's pages;
  - with the index moved away, the page shows no summary and no error, and asking reports the
    index's error as before;
  - the console shows no content security policy violation, and every request goes to the page's
    own server, in light and dark.

  Report screenshots to the owner, and start the fake-model server for the owner's own check.

  Done: all checks passed in Chromium (59 RFCs; HTTP 24, TCP 18, TLS 17; RFC 2616 names RFC 7230
  to 7235; no summary or error with no index; no policy violations, own origin only, light and
  dark). The owner checked the page in their own browser.
- [x] 3.2 In `docs/roadmap.md`, split step 6 into four changes, mark this one complete, and make the
  release change 4. Verify with `pytest tests/test_docs.py`.
- [x] 3.3 Add the changelog entries under `[Unreleased]`: under Added, `GET /api/corpus` and the
  corpus on the page; under Changed, the page's name, "RFC Answer Service". Verify with
  `pytest tests/test_docs.py`.

  As done: the page hasn't been released, so its name went into its existing Added entry rather
  than under Changed, which would describe a change no user saw.
- [x] 3.4 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill:
  - the route in the HTTP API table, its body, and outcome `listed` in the request log;
  - the page's corpus request and component in "Serving and using the web page" and the web page's
    public interface;
  - `list_rfcs`, `rfc_url`, the new bodies and `web/src`'s new names in the internal interfaces.

  The change adds no key decision: reading the corpus from the index is cheap to reverse. Leave the
  check line unchanged. Verify every name the edits add against the code, and run
  `pytest tests/test_docs.py`.
- [x] 3.5 Run:
  - `RFC_QA_INSTALL_TESTS=1 pytest`;
  - `pre-commit run --all-files`;
  - `npm ci && npm run check` in `web/`;
  - `openspec validate add-corpus-to-page --strict`.

  Check that no changed file names a home directory. Verify that all pass.

## Workflow follow-up

- Work on the branch `add-corpus-to-page`. Open a pull request. The `test`, `quality`, `secrets`,
  `web-quality` and `web-test` checks must pass, and `archive-check` is expected to fail until the
  archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes
  are made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete. The
  archive syncs the delta specs: `http-api` and `web-page`. ARCHITECTURE.md doesn't link this
  change's design, so there's no link to repoint.
- The repository owner then merges as long as CI still passes, so the code, spec and archive land as
  one commit on `main`.
