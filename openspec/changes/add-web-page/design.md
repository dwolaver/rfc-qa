# Design

## Context

See proposal.md for the motivation, and the specs for the behaviour.

- `create_app()` in `src/rfc_qa/api/app.py` builds the FastAPI application. FastAPI adds `/docs`,
  `/docs/oauth2-redirect`, `/redoc` and `/openapi.json` when it is built, and `create_app()` then
  adds `/api/query`, `/healthz`, `/readyz` and, when enabled, the route for answers without the
  RFCs.
- A routing error under `/api` reaches `routing_error`, which returns the API's error body. Any other
  path keeps Starlette's own response.
- `rfc-serve`'s flags are checked by `argparse` type functions in `src/rfc_qa/api/command.py`, so a
  bad value prints the usage message and exits with status 2.
- Starlette's router takes the first route that fully matches. A route whose path matches but whose
  method doesn't is only a partial match, kept in case nothing later matches fully. This is what
  turns `GET /api/query` into 405 today.
- The repository has no JavaScript yet. The owner's machine has Node 22, so
  working on the page means installing Node 26 beside it, for example with nvm.

## Goals / Non-Goals

**Goals:**

- The page works by itself with the API's default settings: no answers without the RFCs, and no
  flags beyond `--web-dir`.
- The page's code and the API can't drift apart without a check failing.
- The Python package, its wheel, its install check and its existing tests don't need Node.
- Change 2 adds a button and a field without restructuring the page.

**Non-Goals:**

- A design system, component library or CSS framework. The page uses one plain stylesheet.
- Server-side rendering, client-side routing and more than one view.
- Supporting browsers older than Vite's default build targets.

## Decisions

### The page directory is a flag, not package data

`rfc-serve --web-dir DIR` serves a built page, and `create_app(web_dir=...)` takes the same path, as
an existing directory holding `index.html`. Without either, nothing changes.

- **Alternative: build the page into the wheel**, under `src/rfc_qa/`. Building or installing the
  package from source would then need Node, or a built page committed to the repository. The wheel
  isn't how the page is deployed anyway: step 7's image builds the page with Node and copies
  `dist/` into the Python image, where the flag points at it.
- **Alternative: serve `web/dist` whenever it exists.** That needs the checkout, which the install
  check forbids, and it would make the server's behaviour depend on a build leftover.

### A mount that never matches the API's paths

The page is a `Mount("/", ...)` added last, after every route, around a `StaticFiles(directory=DIR,
html=True)` that adds two headers to its responses. Because a mount at `/` fully matches every path,
a plain mount would answer `GET /api/query` with the page's 404 instead of the route's 405. So the
mount's `matches` returns no match for `/api` and every path under it. The routes FastAPI and
`create_app()` add are exact paths placed earlier, so they already win.

- **The headers:**
  - `Content-Security-Policy: default-src 'self'; img-src 'self' data:; object-src 'none';
    base-uri 'none'; form-action 'self'; frame-ancestors 'none'`;
  - `X-Content-Type-Options: nosniff`;
  - `Cache-Control: no-cache` on `index.html` only. Vite gives every other built file a hashed name,
    so its validators are enough.

  They go only on the page's responses: the API's headers stay exactly as they are.
- **Paths outside the directory.** `StaticFiles` already refuses a path that resolves outside its
  directory, and with `follow_symlink` left off it refuses a link that points outside. The tests pin
  both, so that an upgrade of Starlette that changes either fails a test.
- **Alternative: a catch-all `GET /{path}` route that reads files.** It would reimplement content
  types, ranges, validators and path checks that `StaticFiles` already gets right.
- **Alternative: serve the page under `/app/`.** It avoids the matching question, but gives the
  public link an extra path segment and a redirect, for no gain once the mount excludes `/api`.

The policy allows `'self'` only. A Vite production build has no inline script, and React sets styles
through the DOM rather than `style` attributes in markup, so the built page needs no
`'unsafe-inline'`. The Vite dev server injects inline scripts, but its responses don't come from
`rfc-serve`, so the policy never applies to them.

### The schema copy is Python's, the types are the page's

`scripts/export_openapi.py` writes `create_app().openapi()` to `web/openapi.json`, as JSON with
sorted keys, two-space indents and a final newline, so that it is the same on every machine.

- **Python's side:** a test compares the committed file with what the script would write, and
  fails with the command to run.
- **The page's side:** `openapi-typescript` generates `web/src/api/schema.d.ts` from the copy, with
  `npm run gen:api`. `npm run check:api` runs it, then `git diff --exit-code` on the types file, and
  both `npm run check` and the `web-quality` job run `check:api`, so the local check and CI agree.

The page's API module imports only these generated types, never hand-written copies of the bodies.

- **Alternative: generate the types from a running server in CI.** It needs Python in the page's
  job and a server process, for the same result.
- **Alternative: no types check.** The page would compile against bodies that no longer exist.

The copy is exported with answers without the RFCs off, as the server runs by default. Change 2
decides whether to export it with that route switched on, since its types are what the page will
need.

### One API module, one result type

`web/src/api/client.ts` exposes `ask(question)`, which always resolves, never rejects, to one of
three results:

| Result | When |
| --- | --- |
| `answer` | Status 200 with an answer body |
| `apiError` | An error status with the API's error body: its code, fixed message and ID |
| `unreachable` | No response, or a body that isn't one of the two above, such as a proxy's HTML |

The components only switch on that union, so every case in the specs is a branch the compiler checks
for exhaustiveness. The body is checked with a small hand-written type guard on the fields the page
reads, not trusted because of the status.

### Components and state

The page is one `App` component with these parts:

- `QuestionForm`: the labelled text area, the characters-left hint near the limit, the button and
  the example questions.
- `Answer`: the text, as paragraphs split on blank lines, rendered as React text nodes.
- `Sources`: the list of links, each with its obsolete mark.
- `ErrorNotice`: an `apiError` or an `unreachable` result.

State is `useState`: the question text, and an `idle`, `waiting` or `done(result)` status. There is
no state library, no data-fetching library and no router. Change 2 adds a button to `Answer` and a
second request, without changing this shape.

The 500-character check counts with `[...text].length`, Unicode code points, which is how Python
counts the same limit. The server still checks the question.

`dangerouslySetInnerHTML` is banned by a lint rule, so that no answer can ever be rendered as HTML.

### Example questions from the golden set

Four questions from `eval/golden.toml`, copied into `web/src/examples.ts` with their golden IDs in a
comment:

| Kind | Golden ID | What it shows |
| --- | --- | --- |
| direct | `tcp-data-in-syn` | A plain found answer with current sources |
| version-specific | `http2-rfc7540-priority` | An answer that rightly cites an obsolete RFC, marked |
| partial | `cookies-cross-site-samesite` | An answer saying which part the RFCs don't answer |
| out-of-corpus | `dns-over-https` | A declined answer |

Their answers vary from run to run, so the page claims nothing about what each will say. A task
checks each once against the real server, with the owner's approval, and replaces one that doesn't
show its kind.

### Toolchain

- **Node 26**, in `web/.nvmrc`, and `engines` set to `>=26` in `web/package.json`. It became the
  active LTS line in October 2026 and is supported until April 2029, so it covers steps 7 to 10.
  Node 24, the alternative, is already in maintenance and ends in April 2028. Node 26 is also the
  last line under the old schedule; from Node 27 every major line becomes LTS, once a year.
- **npm**, with `save-exact=true` in `web/.npmrc` and a committed `package-lock.json`. CI runs
  `npm ci`, which fails when the lockfile and `package.json` disagree.
- **Vite, React, react-dom, TypeScript.** React and react-dom are the only runtime dependencies.
  TypeScript is pinned at 5.9, the newest release that both typescript-eslint (below 6.1) and
  openapi-typescript (5.x) accept.
- **ESLint** with a flat config:
  - `@eslint/js` recommended;
  - typescript-eslint `recommendedTypeChecked`, for floating promises and unsafe `any`;
  - `eslint-plugin-react-hooks`;
  - ESLint's own `no-restricted-syntax`, banning the `dangerouslySetInnerHTML` attribute. The
    plan was `react/no-danger`, but `eslint-plugin-react` doesn't yet support ESLint 10, and one
    rule didn't justify holding ESLint at 9.

  Warnings fail the lint too (`--max-warnings 0`).
- **Prettier**, with a print width of 110 to match the Python code, and `eslint-config-prettier`
  so the two don't fight.
- **`tsc --noEmit`** with `strict` and `noUncheckedIndexedAccess`.
- **Vitest** with jsdom, Testing Library and `@testing-library/user-event`. `fetch` is stubbed with
  `vi.stubGlobal` and nothing else: there are only three response shapes, so MSW would be a
  dependency for little gain.
- **npm scripts:** `dev`, `build`, `lint`, `format`, `format:check`, `typecheck`, `test`, `gen:api`,
  `check:api`, and `check`, which runs everything `web-quality` and `web-test` run.

The page's checks aren't added to the pre-commit configuration. The `quality` job runs
`pre-commit run --all-files` with Python only, and a hook that needs `node_modules` would make it, and
every Python contributor's commit, depend on Node. `npm run check` in `web/` is the local equivalent,
and CONTRIBUTING.md says so.

### Two CI jobs

Both jobs run on Ubuntu with `actions/setup-node`, using `web/.nvmrc` and npm's cache keyed on the
lockfile, with the workflow's read-only permissions. Both run `npm ci` in `web/`:

- **`web-quality`** then runs lint, the format check, the type check and `check:api`.
- **`web-test`** then runs Vitest and `vite build`.

They mirror the Python `quality` and `test` checks, so a failure says which kind of problem it is.
They run on every pull request, including Python-only ones: a path filter on a required check would
leave the check pending when it doesn't run. Each takes about a minute.

### Development: Vite in front, `rfc-serve` behind

`npm run dev` serves the page on `127.0.0.1:5173` and proxies `/api` to `127.0.0.1:8000`, where the
developer runs `rfc-serve`. So the page uses relative URLs in development and when served by
`rfc-serve` alike. Each question asked in development is a real, paid call; the tests never make
one.

### Versions

`web/package.json` is `"private": true` and has no `version` field, so npm can't publish it and
there's no second number to keep in step. The page is released with the package, under the
package's version, and its changes go in the one CHANGELOG.md.

## Risks / Trade-offs

- [A dependency doesn't support Node 26 yet] → Vite, Vitest, ESLint and TypeScript all declare
  support for current Node lines. If one fails on 26, `npm ci` or the checks show it in task 3.1,
  before any page code is written. Step 7's image pins the same version from `web/.nvmrc`.
- [A Starlette upgrade changes how mounts match, and the page shadows a route] → The tests ask for a
  route's 405, `/healthz`, `/openapi.json` and `/docs` with a page directory that holds files named
  like them.
- [The policy blocks something the built page needs, which jsdom tests can't see] → The integration
  task loads the built page through `rfc-serve` in a browser and checks the console for policy
  violations.
- [Answers vary, so an example stops showing its kind] → They are checked once in this change.
  The page claims nothing about them, and they're one file to change.
- [Two more required checks, run on every pull request] → They need no secrets and no services.
  Branch protection has to list them, or a failing page could still merge; the follow-up says so.
- [The npm dependency tree is a new supply chain, and some build tools, such as esbuild under Vite,
  run install scripts] → Exact pins, a lockfile and `npm ci`, so only reviewed versions install,
  and no runtime dependency beyond React and react-dom. None of the build tools reaches the built
  page except through Vite's output.

## Migration Plan

Nothing to migrate: the server behaves as before without `--web-dir`. To roll back, stop passing the
flag, or revert the change.

Once the pull request has run the two new jobs, and before it merges, the owner adds `web-quality`
and `web-test` to the required checks in `main`'s branch protection.
