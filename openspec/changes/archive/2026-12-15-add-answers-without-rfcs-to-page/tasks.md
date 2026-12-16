# Tasks

## 1. The field in each answer

- [x] 1.1 In `src/rfc_qa/api/app.py` (design: "The field is in every answer, `null` while the feature
  is off"):
  - add `without_rfcs_url: str | None` to `AnswerBody`, with no default;
  - give the route's path template a module-level name, used by both the decorator and a function
    that builds the path for an ID;
  - in `ask`, decide whether the answer is remembered before building it, remember it, and pass the
    path or `None` to `answer_response()`.

  In `tests/test_api.py`, add tests for each scenario of the http-api delta's new requirement:
  - a found answer while enabled carries the path for its own `id`;
  - posting to that path returns the answer without the RFCs with that `query_id`;
  - a declined answer while enabled, and a found answer while off, carry `null`;
  - with the limit used up, a found answer still carries its path, and posting to it gets
    `MEMORY_LIMIT_REACHED`;
  - the schema requires the field as a string or `null`, on and off.

  Update existing tests that compare a whole answer body. Verify with `pytest tests/test_api.py` and
  `mypy`.
- [x] 1.2 In `docs/api.md`, add `without_rfcs_url` to the answer examples and the field description,
  and say in "Answers without the RFCs" that a client should post to the field's path rather than
  build it, and that the field doesn't reflect the limit. Verify with `pytest tests/test_docs.py`.

## 2. The schema copy, with the route on

- [x] 2.1 Change `scripts/export_openapi.py` to export `create_app(memory_answers=1).openapi()`
  (design: "The schema copy is exported with the route on"), and update its docstring. In
  `tests/scripts/test_export_openapi.py`:
  - compare the copy with `/openapi.json` of `create_app(memory_answers=1)`;
  - add a test that the default application's schema equals the copy with the route's path and the
    two memory bodies removed, covering the reworded "Schema while off" and "Schema while on"
    scenarios.

  Write the copy again with the script, then run `npm run gen:api` in `web/`. Verify with
  `pytest tests/scripts/test_export_openapi.py`, `python -m scripts.export_openapi --check` and
  `npm run check:api`.
- [x] 2.2 In `docs/web.md`'s "After changing the API", say that the copy is exported with answers
  without the RFCs switched on, and why. Verify with `pytest tests/test_docs.py`.

## 3. The page

- [x] 3.1 In `web/src/api/client.ts` (design: "The page trusts the path only for its own answer"):
  - add `without_rfcs_url` to the `Answer` type and to `isAnswer`, accepting a string or `null`;
  - add `withoutRfcsPath(answer)`, returning the path only when `found` is true and the path equals
    `/api/query/<id>/without-rfcs` with the ID encoded as a path segment, and `null` otherwise;
  - add `askWithoutRfcs(path, queryId)`, posting with no body and resolving to `memoryAnswer`,
    `apiError` or `unreachable`, never rejecting.

  In `web/src/api/client.test.ts`, test:
  - the path check, with a matching path, `null`, a missing field, another origin, `/elsewhere`, a
    path for another ID and a declined answer;
  - each `askWithoutRfcs` result: an answer, an answer with another `query_id`, `cut_off` missing,
    the error body, an HTML 502 and a network failure;
  - that the post has no body.

  Verify with `npm test` and `npm run typecheck` in `web/`.
- [x] 3.2 Add `web/src/components/WithoutRfcs.tsx` and the comparison status in `web/src/App.tsx`
  (design: "State stays in `App`, the view in one new component", "Plain text with
  `white-space: pre-wrap`", "The button stays after an error" and "Labels"):
  - the button after the sources, only when `withoutRfcsPath` gives a path;
  - the waiting message, with the question form, the examples and the button disabled;
  - the heading, the notice and the text in one `pre-wrap` element, with the cut-off note;
  - errors through `ErrorNotice` with its own heading, keeping the button;
  - the status reset when a question is asked, and a late response for another answer ignored.

  Add the block's styles to `web/src/styles.css`, apart from the found answer's, in light and dark.
  Add tests in a new `web/src/components/WithoutRfcs.test.tsx` and in `web/src/App.test.tsx` for
  each scenario of the web-page delta: the button shown and not shown, the post, waiting, a new
  question clearing it, the label and no sources, markup and Markdown shown as written on their
  lines, the cut-off note, the button gone after an answer, and `MEMORY_LIMIT_REACHED`,
  `ANSWER_NOT_AVAILABLE`, `BUSY`, an answer for another question and an unreachable server. Verify
  with `npm run check` in `web/`.
- [x] 3.3 In `docs/web.md`'s "What the page shows", describe the button, the label and the plain
  text, and in "Working on the page", say that the button needs `rfc-serve --memory-answers N` and
  that each new answer is a paid call. Verify with `pytest tests/test_docs.py`.

## 4. Integration and project records

- [x] 4.1 Check the built page in a browser, with no paid call, against the real index with a fake
  answer model and `memory_answers=2`. Playwright's Chromium was removed after change 1, so ask the
  owner first whether to install it again, or whether the owner checks in their own browser. Check
  that:
  - the console shows no content security policy violation, and every request goes to the page's
    origin;
  - the keyboard alone can reach and press the button;
  - the answer without the RFCs, its label, a cut-off note, `MEMORY_LIMIT_REACHED` and the page
    without `--memory-answers` each look as the specs say, in light and dark.

  Report screenshots to the owner.

  As done: the owner chose both, and approved installing Chromium again. In headless Chromium driven
  by Playwright, outside the repository, against the built page and the real index, with fake
  answer and memory models (limit 2, and a second server with the feature off): no content security
  policy violation, and every request went to the page's own server. Tab reached the button and
  Enter pressed it, and the button went away once the answer was shown. The Markdown in the fake
  answer stayed as written, on its lines, with no element made from it. Waiting disabled asking, the
  cut-off note appeared, and `MEMORY_LIMIT_REACHED` showed its message and ID with the button kept,
  in light and dark. A declined answer and the server without `--memory-answers` showed no button.
  The only console lines were Chromium logging the two expected 503s. Screenshots went to the owner,
  who then checked the page in their own browser against the same fake server.
- [x] 4.2 With the owner's approval at the time, run `rfc-serve --web-dir web/dist
  --memory-answers 2` through the owner's key wrapper and check the button on the real server, three
  paid calls of about $0.0003 each:
  - ask the `tcp-data-in-syn` example and press the button: the answer without the RFCs appears,
    labelled, as plain text;
  - ask the `dns-over-https` example: no button.

  Report what each showed, and how the answer without the RFCs looks with its Markdown as text, to
  the owner.

  As done, with the owner's approval: exactly three paid calls with Claude Haiku 5.5, 5,839 prompt
  and 700 answer tokens in all. The TCP example was found, citing RFC 7413 sections 2 and 4.2.2, and
  got the button. Its answer without the RFCs described TCP Fast Open as Markdown, with `**`, a
  numbered list and `-` showing as written, and reached `llm.max_answer_tokens` (512), so the page
  showed the note that the model stopped. The button went away. The DNS example was declined, with
  no button.
- [x] 4.3 In `docs/roadmap.md`, mark change 2 complete in step 6, and add "Later: Markdown in answers"
  to "Decisions for later" (design: "Documentation"). Verify with `pytest tests/test_docs.py`.
- [x] 4.4 Add the changelog entries under `[Unreleased]`: under Added, the button on the page for
  the answer without the RFCs, and `without_rfcs_url` in each answer. Verify with
  `pytest tests/test_docs.py`.
- [x] 4.5 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill:
  - the workflow for using the web page, with the button and its request;
  - the answer body's `without_rfcs_url`, and the schema copy exported with the route on;
  - `web/src`'s new component;
  - a key decision with status `New` and Last reviewed `-`, linking this change's design: answers
    without the RFCs are offered through a field in every answer, `null` while off, which the page
    trusts only for its own answer.

  Leave the check line unchanged. Verify every name the edits add against the code, and run
  `pytest tests/test_docs.py`.
- [x] 4.6 Run:
  - `RFC_QA_INSTALL_TESTS=1 pytest`;
  - `pre-commit run --all-files`;
  - `npm ci && npm run check` in `web/`;
  - `openspec validate add-answers-without-rfcs-to-page --strict`.

  Check that no changed file names a home directory. Verify that all pass.

## Workflow follow-up

- Work on the branch `add-answers-without-rfcs-to-page`. Open a pull request. The `test`, `quality`,
  `secrets`, `web-quality` and `web-test` checks must pass, and `archive-check` is expected to fail
  until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes
  are made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete. The
  archive syncs the delta specs: `http-api`, `web-page` and `continuous-integration`. In the same
  commit, it repoints ARCHITECTURE.md's link to this change's design to the archived design.
- The repository owner then merges as long as CI still passes, so the code, spec and archive land as
  one commit on `main`.
