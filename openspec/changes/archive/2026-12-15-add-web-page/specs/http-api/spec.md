# Spec Delta

## ADDED Requirements

### Requirement: Serve a built page from a directory

When started with `--web-dir DIR`, `rfc-serve` SHALL serve `DIR/index.html` at `/` and each other
file in `DIR` at its relative path, on the same address as the API. A path outside `/api` that names
no file SHALL keep the framework's 404. Without the flag, the server SHALL serve no page.

#### Scenario: Page served

- **WHEN** `rfc-serve --web-dir web/dist` runs and a browser requests `/` and then `/assets/index-abc123.js`
- **THEN** it gets `index.html` as `text/html` and the script as JavaScript, each with status 200

#### Scenario: Missing file

- **WHEN** a client requests `/assets/missing.js` from a server with a page directory
- **THEN** the response is the framework's own 404, with no request ID and no request log line

#### Scenario: No page directory

- **WHEN** `rfc-serve` runs without `--web-dir` and a client requests `/`
- **THEN** the response is the framework's own 404, as before this change

### Requirement: Keep the API's routes ahead of the page

A file in the page directory SHALL NOT replace a route the server already has: every path under
`/api`, `/healthz`, `/readyz`, `/openapi.json` and `/docs` SHALL answer as it does without a page
directory.

#### Scenario: Page directory holds a file named like a route

- **WHEN** the page directory holds a file `healthz` and a directory `api` with a file `query`
- **THEN** `GET /healthz` returns `{"status": "ok"}`, and `GET /api/query` returns 405 with code `METHOD_NOT_ALLOWED`

### Requirement: Refuse a page directory without a page

`rfc-serve` SHALL check `--web-dir` when it starts, and SHALL exit with status 2 and a usage message
naming the flag when the directory doesn't exist, holds no `index.html`, or holds an `index.html`
that doesn't resolve to a regular file inside it, which the server wouldn't serve.

#### Scenario: Page not built

- **WHEN** `rfc-serve --web-dir web/dist` runs before the page is built, so `web/dist` doesn't exist
- **THEN** it prints a usage message naming `--web-dir` and exits with status 2 without serving

#### Scenario: Directory without an index

- **WHEN** `--web-dir` names a directory that exists but holds no `index.html`
- **THEN** it prints a usage message naming `--web-dir` and exits with status 2 without serving

#### Scenario: Index linked outside the directory

- **WHEN** the directory's `index.html` is a symbolic link to a file outside the directory
- **THEN** it prints a usage message naming `--web-dir` and exits with status 2 without serving

#### Scenario: Index linked inside the directory

- **WHEN** the directory's `index.html` is a symbolic link to another file inside the directory
- **THEN** it starts, and `/` serves that file

### Requirement: Serve nothing outside the page directory

The server SHALL serve only regular files inside the page directory. A path that leaves it, by `..`,
an encoded separator or a symbolic link that points outside it, SHALL get the framework's 404.

#### Scenario: Path that climbs out

- **WHEN** a client requests `/..%2fpyproject.toml` or `/assets/../../pyproject.toml` from a server with a page directory
- **THEN** the response is a 404 and holds none of the file outside the directory

#### Scenario: Link that points outside

- **WHEN** the page directory holds a symbolic link to a file outside it
- **THEN** a request for the link's path gets a 404

### Requirement: Limit what the page can load and where it can be shown

Each response from the page directory SHALL carry a content security policy that allows scripts,
styles, connections and fonts only from the page's own origin, allows no plugins, and stops other
sites from framing the page. It SHALL also carry `X-Content-Type-Options: nosniff`.

#### Scenario: Index served

- **WHEN** a browser requests `/` from a server with a page directory
- **THEN** the response has a `Content-Security-Policy` header with `default-src 'self'`, `object-src 'none'` and `frame-ancestors 'none'`, and `X-Content-Type-Options: nosniff`

#### Scenario: API responses unchanged

- **WHEN** a client posts a question to `/api/query` on a server with a page directory
- **THEN** the response's headers are those it has without a page directory

### Requirement: Have browsers check the page's index before reusing it

The page's `index.html` SHALL be served with `Cache-Control: no-cache`, so that a browser asks the
server again before reusing it and picks up a new build.

#### Scenario: Index requested

- **WHEN** a browser requests `/` or `/index.html` from a server with a page directory
- **THEN** the response has `Cache-Control: no-cache`
