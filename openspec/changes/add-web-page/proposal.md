# Proposal

## Why

Step 5 serves answers over HTTP, shaped for a browser, but the only ways to ask are `curl`, the
FastAPI `/docs` page and `rfc-query`. Step 6 gives the system a page a visitor can use, and step 7's
image has to include it, so the page comes first. This is the first of step 6's three changes:

1. this page;
2. answers without the RFCs on the page, labelled as unchecked;
3. the v0.6.0 release.

## What Changes

- **A web page in `web/`**, a single-page application in React with TypeScript, built with Vite.
  It is deliberately simple. It has:
  - a question box;
  - four example questions from the golden set: a found answer, a question naming an obsolete RFC,
    a partly answered question and an out-of-corpus question;
  - the answer, shown as text;
  - its sources, each a link to the cited section, with an obsolete RFC marked;
  - a declined answer, shown as an answer rather than as an error;
  - each API error's fixed message with its request ID;
  - a waiting state.
- **`rfc-serve --web-dir DIR`** serves a built page from `DIR` at `/`, on the same origin as the API,
  so the page needs no CORS. Without the flag the server is the API alone, as now. The page isn't in
  the Python wheel, so building and installing the package never needs Node.
- **The page's API types come from the server's schema.** A committed copy of `/openapi.json` is
  checked against `create_app()` by a test, and the TypeScript types generated from it are checked
  against that copy in CI. A change to the API that the page doesn't follow fails a check.
- **The page's toolchain, pinned:**
  - Node 26, the active LTS line, in `.nvmrc`;
  - npm with a committed lockfile and exact versions;
  - ESLint with typescript-eslint, and Prettier;
  - `tsc` for the type check;
  - Vitest with Testing Library. No browser end-to-end tests yet.
- **Two CI checks for the page**, `web-quality` (lint, format, type check, generated types) and
  `web-test` (tests and a production build), separate from the Python checks and required to merge.
- **One version for the project.** `web/package.json` is private, the page is released with the
  package and CHANGELOG.md covers both.
- **The roadmap records step 6's decisions:**
  - the first page's scope;
  - the toolchain;
  - versions;
  - that answers without the RFCs will be shown, labelled, through a `without_rfcs_url` field in
    change 2, with the real spending cap left to step 8.

Out of scope:

- Answers without the RFCs on the page, and the API field that offers them (change 2). This page
  ignores the route.
- Question history, timings, more than one view, client-side routing, themes and a UI framework.
- Retrying `BUSY` for the visitor, and cancelling a question.
- The page in Docker (step 7), and any public deployment or guardrail (step 8).
- Any change to how questions are answered: retrieval, the prompt, the model and the answer body.

## Capabilities

### New Capabilities

- `web-page`: the page a visitor uses to ask a question and read its answer, sources, a declined
  answer or an error, with example questions.

### Modified Capabilities

- `http-api`: `rfc-serve` can serve a built page from a directory, beside the API.
- `code-quality`: the page's TypeScript code is linted, formatted and type-checked with pinned tools.
- `continuous-integration`: the page's checks and tests run in CI, and its API types are checked
  against the server's schema.

## Impact

- **Code:** a new `web/` directory; `src/rfc_qa/api/app.py` and `src/rfc_qa/api/command.py` for
  `--web-dir`; a script that writes the schema copy.
- **Tests:** new API tests for serving a page; a schema drift test; the page's own Vitest tests.
- **CI:** `.github/workflows/ci.yml` gains two jobs. Branch protection needs `web-quality` and
  `web-test` added as required checks, which the owner does in GitHub's settings.
- **Dependencies:** Node 26 and npm for anyone working on the page, and the npm packages in
  `web/package-lock.json`. The Python package's dependencies don't change.
- **Cost:** none in tests or CI, which never call a model. Checking the example questions against
  the real server is four paid calls, made only with the owner's approval.
- **Documentation:** a new `docs/web.md`; README, `docs/api.md`, CONTRIBUTING.md, `docs/roadmap.md`,
  `ARCHITECTURE.md` and the changelog.
