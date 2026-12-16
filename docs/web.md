# The web page

[Back to README](../README.md)

The web page, titled "RFC Answer Service", lets a visitor ask the indexed RFCs a question in a
browser, and read the answer with links to the sections it comes from. It's a single page in React with TypeScript, built with Vite,
in `web/`. `rfc-serve` serves the built page beside [the HTTP API](api.md), on the same address, so
the page needs no CORS.

## What the page shows

- What the answers come from: a line such as "Answers come from 59 RFCs on HTTP, TCP and TLS.", and
  under it a closed "Which RFCs?" list of the RFCs by family. Each RFC links to its page at the RFC
  Editor, and an obsolete one names the RFCs in the corpus that replace it. The page reads the list
  from [`/api/corpus`](api.md#the-corpus) as it opens, so it's the index the server uses. If the list
  can't be read, the page leaves out both and works as before.
- A question box, with four example questions from the golden set to try.
- The answer, as plain text. It's written by a language model from the indexed RFCs and can be
  wrong, as the page says.
- The answer's sources, each a link to its RFC section at the RFC Editor. A source whose RFC another
  RFC in the corpus replaces is marked obsolete; a question that names that RFC can rightly cite it.
- A question the RFCs don't answer, as a normal answer saying so.
- An error's message, with the request's ID to quote when reporting a problem.
- When the server offers it, a button under a found answer's sources that asks the same model the
  same question without the RFCs, to compare. Its answer is labelled as unchecked and from memory
  alone, with no sources. It's shown as plain text, with its line breaks, so any Markdown in it shows
  as written. If the model stopped at its length limit, the page says so. The button appears only
  when the answer carries a `without_rfcs_url` for its own ID, which the server gives only with
  [`--memory-answers`](api.md#answers-without-the-rfcs) above 0, and it goes away once the answer is
  shown.

## Serving the built page

Building the page needs Node 26 and npm. [nvm](https://github.com/nvm-sh/nvm) reads the version from
`web/.nvmrc`:

```
cd web
nvm install
npm ci
npm run build
cd ..
rfc-serve --web-dir web/dist
```

Then open `http://127.0.0.1:8000`. `rfc-serve` needs the `api` extra, the index and the answer
model's key, as in [The HTTP API](api.md#installing-and-running-it), which also describes
[what `--web-dir` serves](api.md#serving-the-page). Every question asked is a model call, which is
paid with Anthropic as the provider.

The build also writes `licenses.txt`, with the name, version and licence of each package bundled
into the page: today React, React DOM and scheduler. `rfc-serve` serves it with the page, at
`/licenses.txt`. Vite writes it from the packages' own licence files, so it stays current as they
change.

## Working on the page

Run `rfc-serve` in one terminal and Vite's development server in another:

```
rfc-serve
```

```
cd web
npm run dev
```

Then open `http://127.0.0.1:5173`. Vite reloads the page as you edit it, and passes requests under
`/api` to `rfc-serve` on `http://127.0.0.1:8000`. Each question asked this way is a real model call,
so it may be paid. The page's tests never call a model or the server.

The button for the answer without the RFCs appears only when the server runs with
`--memory-answers`, for example `rfc-serve --memory-answers 5`. Each new answer it makes is another
model call, which is paid with Anthropic as the provider, up to that many in one run of the server.

| Command, in `web/` | What it does |
| --- | --- |
| `npm run dev` | Serves the page for development, on `http://127.0.0.1:5173` |
| `npm run build` | Builds the page, with its `licenses.txt`, into `web/dist` |
| `npm test` | Runs the tests, with Vitest |
| `npm run lint` | Lints the code with ESLint; a warning fails it too |
| `npm run format` | Formats the files with Prettier; `npm run format:check` only checks them |
| `npm run typecheck` | Type-checks the code with TypeScript |
| `npm run gen:api` | Generates the API's types, `src/api/schema.d.ts`, from `openapi.json` |
| `npm run check:api` | Generates the API's types again, and fails if they differ from the committed file |
| `npm run check` | Runs all of the checks, including `check:api`, the tests and the build, as CI does |

Node and every npm package are pinned: Node in `.nvmrc`, and the packages to exact versions in
`package.json`, with the whole tree in `package-lock.json`. `npm ci` installs exactly that tree.

## After changing the API

The page's types come from a copy of the API's schema, so a change to the API's bodies needs two
commands, from the repository root:

```
python -m scripts.export_openapi
cd web && npm run gen:api
```

The first writes `web/openapi.json` from the server's schema, and the second generates the page's
types from it. The copy is the schema the server publishes with
[answers without the RFCs](api.md#answers-without-the-rfcs) switched on, so that the page has types
for their route and its errors. It's the default schema plus that route: every answer carries
`without_rfcs_url` either way, and a test checks that the default schema is the copy without the
route. The Python tests fail when the copy is out of date, and CI's `web-quality` check fails
when the types are, so the page can't fall behind the API unnoticed.

## Versions

The page has no version of its own: `web/package.json` is private and has no `version`. The page is
released with the Python package, under its version, and its changes are in the one
[changelog](../CHANGELOG.md).
