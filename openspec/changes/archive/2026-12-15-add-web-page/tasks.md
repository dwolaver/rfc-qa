# Tasks

## 1. Serving a page from `rfc-serve`

- [x] 1.1 Add `web_dir` to `create_app()` in `src/rfc_qa/api/app.py` (design: "A mount that never
  matches the API's paths"):
  - a `Mount("/", ...)` added after every route, whose `matches` returns no match for `/api` and
    every path under it;
  - a `StaticFiles(html=True)` subclass that adds the content security policy and
    `X-Content-Type-Options: nosniff` to every response, and `Cache-Control: no-cache` to
    `index.html`;
  - a `ValueError` for a directory that doesn't exist or holds no `index.html`.

  In `tests/test_api.py`, with a temporary page directory, add tests for each scenario of the
  http-api delta:
  - `/` and an asset, with their content types;
  - a missing file, getting the framework's 404 with no log line;
  - no page directory, as before;
  - files named `healthz` and `api/query`, with `GET /api/query` still 405 and `/healthz`,
    `/openapi.json` and `/docs` unchanged;
  - `..`, `%2f` and a symbolic link pointing outside, each a 404;
  - the three headers on page responses, and none of them on `POST /api/query`;
  - a bad `web_dir`, raising `ValueError`.

  Verify with `pytest tests/test_api.py` and `mypy`.
- [x] 1.2 Add `--web-dir` to `build_parser()` in `src/rfc_qa/api/command.py`, with a type function
  that checks the directory and its `index.html`, and pass it to `create_app()`. Test that a missing
  directory and one with no `index.html` each print a usage message naming `--web-dir` and exit 2,
  and that `--help` lists the flag. Verify with `pytest tests/test_api.py`.
- [x] 1.3 In `docs/api.md`, add `--web-dir` to the flag table and a short "Serving the page" section:
  - what is served at `/`;
  - that the API's routes come first;
  - the headers;
  - a link to `docs/web.md` for building the page.

  Verify with `pytest tests/test_docs.py`.

  As done: the link to `docs/web.md` is added with that document, in task 3.4, since the docs test
  fails on a link to a file that doesn't exist yet.

## 2. The schema copy

- [x] 2.1 Add `scripts/export_openapi.py`, writing `create_app().openapi()` to `web/openapi.json`
  with sorted keys, two-space indents and a final newline, and with a `--check` option that exits 1
  when the file differs (design: "The schema copy is Python's, the types are the page's"). Commit
  its output. Add a test in `tests/scripts/` that fails when the committed copy differs, with a
  message naming the command to run. Verify with `pytest tests/scripts`, and by adding a field to
  `AnswerBody` locally and seeing the test fail.

## 3. The page's scaffold and toolchain

- [x] 3.1 Create `web/` (design: "Toolchain"):
  - `.nvmrc` with Node 26, `engines` of `>=26`, and `.npmrc` with `save-exact=true`;
  - a private `package.json` with no `version`, and its `package-lock.json`;
  - Vite, React and TypeScript, with `tsconfig` in `strict` with `noUncheckedIndexedAccess`;
  - `vite.config.ts` proxying `/api` to `127.0.0.1:8000`;
  - ESLint's flat config, banning `dangerouslySetInnerHTML`, and Prettier at width 110;
  - Vitest with jsdom and Testing Library;
  - the npm scripts the design lists.

  Add `web/node_modules/` and `web/dist/` to `.gitignore`. Verify that `npm ci` and
  `npm run check` pass in `web/` with a placeholder `App` and one test.
- [x] 3.2 Add `npm run gen:api`, generating `web/src/api/schema.d.ts` from `web/openapi.json` with
  `openapi-typescript`, and commit its output. Verify that running it twice leaves `git status`
  clean, and that editing `web/openapi.json` changes the file.
- [x] 3.3 Check each lint, format and type rule of the code-quality delta by hand: an unused
  variable, an unawaited async call, a conditional hook, `dangerouslySetInnerHTML`, an unformatted
  file and a citation's `rfc_number` read as a string. Each must fail its check. Revert the
  examples, and report the output to the owner.

  As done, with one file for each in `web/src/`, deleted afterwards:
  - lint failed four times: `@typescript-eslint/no-unused-vars`,
    `@typescript-eslint/no-floating-promises`, `react-hooks/rules-of-hooks`, and
    `no-restricted-syntax` for `dangerouslySetInnerHTML`;
  - the format check named the unformatted file and left it unchanged;
  - the type check failed with TS2322 for `rfc_number` read as a string, and TS6133 for the unused
    variable.
- [x] 3.4 Write `docs/web.md`, linked from the README:
  - what the page is;
  - installing Node 26 (for example with nvm) and running `npm ci`;
  - `npm run dev` beside `rfc-serve`, saying each question is a paid call;
  - `npm run build` and `rfc-serve --web-dir web/dist`;
  - `npm run check`;
  - regenerating the schema copy and the types after an API change;
  - that the page shares the package's version and changelog.

  Verify with `pytest tests/test_docs.py`, and by following each command in a clean checkout.

  As done: in a copy of `web/` with no `node_modules` or `dist`, `nvm install`, `npm ci` and
  `npm run build` worked, `rfc-serve --web-dir` served `/` with its three headers and `/healthz`, and
  `npm run dev` served the page and passed `/api` to `127.0.0.1:8000`. `docs/api.md` now links to
  `docs/web.md`, as task 1.3 left for this task.

## 4. The page

- [x] 4.1 Write `web/src/api/client.ts`, with `ask(question)` resolving to the `answer`, `apiError`
  or `unreachable` union, using only the generated types and a type guard on the fields the page
  reads (design: "One API module, one result type"). Test with a stubbed `fetch`:
  - an answer;
  - a declined answer;
  - `BUSY`, `CONFIG_INVALID` and `TIMED_OUT` error bodies;
  - a rejected `fetch`;
  - a 502 with an HTML body;
  - a 200 with a body missing `citations`.

  Verify with `npm test` and `npm run typecheck`.
- [x] 4.2 Write `QuestionForm`: the labelled box, the button, the characters-left hint, the
  too-long message and the four example questions from `web/src/examples.ts` (design: "Example
  questions from the golden set"). Test the scenarios of "Ask a question from the page", "Offer
  example questions" and "Ask one question at a time", including a question of 500 emoji, which is
  allowed, and one of 501, which isn't. Verify with `npm test`.
- [x] 4.3 Write `Answer` and `Sources`: paragraphs as text, the links with their labels, new tab
  with no opener and no referrer, and the obsolete mark with its explanation. Test the scenarios of
  "Show a found answer as text", "Link each source" and "Mark a source from an obsolete RFC",
  including the `<img onerror>` answer creating no element, and a declined answer showing no
  sources. Verify with `npm test`.
- [x] 4.4 Write `ErrorNotice` and wire `App`'s `idle`, `waiting` and `done` states, with the result
  in a live region and the notice that answers can be wrong. Test the scenarios of "Show a declined
  answer as an answer", "Show an API error's message and ID", "Report a server it can't use" and
  "Say that answers can be wrong", and that no error is retried. Verify with `npm test`.
- [x] 4.5 Write one plain stylesheet: readable width, the system font stack, visible focus, a
  declined answer styled apart from an error, and the obsolete mark readable without colour.
  Verify by `npm run build`, with no request to another origin in the built files: no URL other
  than the page's own in `web/dist`.

  As done: the only other-origin strings in `web/dist` are in React's code and are never requested:
  the XML namespace names of SVG, MathML and XLink (`http://www.w3.org/...`), and
  `https://react.dev/errors/`, the start of a production error's message. No stylesheet, font, script
  or image comes from another origin. Task 6.1 checks the requests in a browser.

## 5. CI and contributing

- [x] 5.1 Add the `web-quality` and `web-test` jobs to `.github/workflows/ci.yml` (design: "Two CI
  jobs"), with `actions/setup-node` reading `web/.nvmrc` and caching on `web/package-lock.json`.
  Verify by pushing the branch: both jobs pass. Then push a temporary commit with a lint finding,
  one with a failing test, and one that edits `web/openapi.json` without the types, and see the
  right job fail each time. Drop the temporary commits.

  As done, on pull request #64: the first push passed all six checks but `archive-check`. Each
  probe was then pushed and reverted, with no force-push:
  - an unhandled promise failed `web-quality` at its lint step, and nothing else;
  - a failing test failed `web-test` at its test step (that run also failed `web-quality`, because
    the first probe's revert hadn't been made yet);
  - the route's description changed with `web/openapi.json` written again but not the types: the
    Python tests passed, and only `web-quality` failed, at its types step, naming `npm run gen:api`.
- [x] 5.2 In CONTRIBUTING.md, describe the page's checks: `npm run check` in `web/`, that the
  pre-commit hook doesn't run them, and the two commands to run after an API change. Verify with
  `pytest tests/test_docs.py`.

## 6. Integration and project records

- [x] 6.1 Check the built page in a browser, on the real index, with no paid call: run
  `create_app(web_dir="web/dist", answer_model=...)` under uvicorn from a scratch script, with a fake
  model that cites the passages it is given. Check that:
  - the console shows no content security policy violations;
  - the network panel shows requests only to the page's origin;
  - the keyboard alone can ask a question and open a source;
  - an answer, a declined answer, an obsolete source and `BUSY` (with `--max-in-flight 1` and two
    tabs) each look as the specs say.

  Report screenshots to the owner.

  As done, in headless Chromium driven by Playwright, outside the repository, against the built page
  and the real index, with a fake model and `max_in_flight=1`: no content security policy violation
  (none in the console, none from `securitypolicyviolation`), and every request went to the page's
  own origin. Tab reached the question box first, Enter asked, and Tab reached a source link. Markup
  in an answer showed as text. The RFC 7540 example marked its three sources obsolete, the DNS example
  showed a declined answer with no error styling, and a second tab got `BUSY` with its request ID.
  The only console line was Chromium logging that 503. Screenshots of each, and of dark mode, went
  to the owner.
- [x] 6.2 With the owner's approval at the time, ask each of the four example questions once on the
  real server, four paid calls of about $0.0003 each. Check that each shows its kind: found with
  current sources, an obsolete source marked, the gap stated, and declined. Replace an example that
  doesn't, with another golden question of its kind, and report the four answers to the owner.

  As done, with the owner's approval: each example was clicked once in Chromium, on `rfc-serve
  --web-dir web/dist` with Claude Haiku 5.5, four paid calls (10,259 prompt and 521 answer tokens in
  all). Each showed its kind, so none was replaced:
  - `tcp-data-in-syn`: found, citing RFC 7413 section 2, current. The answer also said the passages
    don't cover the client's cookie mechanics;
  - `http2-rfc7540-priority`: found, citing RFC 7540 section 5.3.1, marked obsolete;
  - `cookies-cross-site-samesite`: found, citing RFC 6265 sections 8.1 and 8.2, and saying the
    passages don't describe how SameSite prevents it;
  - `dns-over-https`: declined.
- [x] 6.3 In `docs/roadmap.md`:
  - split step 6 into its three changes and mark this one complete;
  - settle the decisions on the first page's scope, its toolchain and its versions;
  - record that answers without the RFCs will be shown, labelled, through `without_rfcs_url` in
    change 2, with their real spending cap left to step 8's guardrails.

  Update the opening paragraph. Verify with `pytest tests/test_docs.py`.
- [x] 6.4 Add the changelog entries under `[Unreleased]`: under Added, the web page,
  `rfc-serve --web-dir`, and the page's CI checks. Verify with `pytest tests/test_docs.py`.
- [x] 6.5 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill:
  - the page and the serving workflow, from browser to mount to API;
  - `create_app(web_dir=...)`, `--web-dir` and `scripts/export_openapi.py`;
  - the `web/` directory and its CI jobs;
  - a key decision with status `New` and Last reviewed `-`, linking this change's design: the
    page is served from a directory, not the wheel, behind a mount that excludes `/api`, with its
    types generated from a committed schema copy.

  Leave the check line unchanged. Verify every name the edits add against the code, and run
  `pytest tests/test_docs.py`.
- [x] 6.6 Run:
  - `RFC_QA_INSTALL_TESTS=1 pytest`;
  - `pre-commit run --all-files`;
  - `npm ci && npm run check` in `web/`;
  - `openspec validate add-web-page --strict`.

  Check that no changed file names a home directory. Verify that all pass.
- [x] 6.7 From review on pull request #64: make `npm run check` run what CI runs. Add
  `npm run check:api`, which runs `gen:api` and fails when `src/api/schema.d.ts` changes, and run it
  from both `npm run check` and the `web-quality` job, so the two can't drift apart. Update
  `docs/web.md`, `ARCHITECTURE.md` and the design.

  As done: `npm run check` passed on the branch, and failed at `check:api` with `web/openapi.json`
  edited and the types not generated again.

- [x] 6.8 From review on pull request #64: refuse a page directory whose `index.html` resolves
  outside it. `check_page_dir` followed the link with `Path.is_file()`, so `rfc-serve` started and
  then served `/` as a 404, since `PageFiles` doesn't follow links out of the directory. Require the
  resolved index to be inside the resolved directory, as `StaticFiles` does. Test an index linked
  outside (refused by `create_app` and by `rfc-serve` with status 2), one linked inside and a linked
  directory (both served). Update the http-api delta, `docs/api.md` and `ARCHITECTURE.md`.

  As done: reproduced first, with the directory accepted and `/` a 404. With the check removed, both
  refusal tests fail.

## Workflow follow-up

- Work on the branch `add-web-page`. Open a pull request. The `test`, `quality`, `secrets`,
  `web-quality` and `web-test` checks must pass, and `archive-check` is expected to fail until the
  archive.
- Once the pull request has run `web-quality` and `web-test`, the repository owner adds them to the
  required checks in `main`'s branch protection.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes
  are made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete. The
  archive syncs the delta specs: the new `web-page`, and `http-api`, `code-quality` and
  `continuous-integration`. In the same commit, it repoints ARCHITECTURE.md's link to this change's
  design to the archived design.
- The repository owner then merges as long as CI still passes, so the code, spec and archive land as
  one commit on `main`.
