# Proposal

## Why

The roadmap ends with a system that only a terminal or an HTTP client can use, deployed to one
cloud. The project should end with a page anyone can open from a public link in the README. It
should also be shown deploying to two well-known cloud providers, not one. Both shape earlier steps:
the API gains a browser as its first client, the Docker image has to serve the page, and the cloud
model choice has to work on two providers. So the roadmap should say so now, before those steps
start.

## What Changes

- **A new step 6, Web UI**, between the HTTP API and Docker: a single-page application in React with
  TypeScript, built with Vite, in `web/` in this repository, with its own lint, type-check and test
  jobs in CI. The HTTP API serves the built files, so the page and the API share one origin.
- **The later steps are renumbered**: 7 Docker, 8 Cloud + CD, 9 Observability, 10 Kubernetes
  (optional). The deep-evaluation bracket runs alongside steps 5 to 10.
- **Step 7, Docker**, builds one image: Node builds the page, and the Python image serves it with the
  API.
- **Step 8, Cloud + CD**, deploys to two big-name providers. One serves the public link, which goes
  in the README. CD also deploys to the other, to prove it works there, without keeping it public.
- **Step 4, change 3**, the cloud model choice, chooses between a small CPU model and a hosted API.
  A GPU node is ruled out by cost. The choice has to run on both providers.
- **Step 5, the HTTP API**, notes that the web UI is its first client: a response a browser can
  render, citations it can link to, and abstaining as a normal answer rather than an error.
- **"Open questions" becomes "Decisions for later"**, each naming the step it must be decided by,
  so that no deferred decision is forgotten. It keeps the chunk-size question, for step 4, and adds:
  - **By step 6:** the first page's scope; its toolchain (package manager, Node version, test runner,
    lint rules, and whether to add browser end-to-end tests); how its version relates to the
    package's releases.
  - **By step 8:** which two providers; which one is public and how the other is proven; the public
    link's guardrails (rate limits, a spending cap with alerts, and what to do about abuse), in place
    before the link goes in the README; when CD deploys and how CI authenticates to each cloud; the
    link's address.
  - **By step 10:** which provider runs Kubernetes.
- **The README's diagram** matches the roadmap's.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The `documentation` spec requires the README to show the roadmap's steps but doesn't say what
they are, so no requirement changes. The change sets `skip_specs: true`. The web UI's capabilities
and its CI jobs are specified by the changes in step 6 that build them.

## Impact

- **Documentation:** `docs/roadmap.md`, `README.md` and `CHANGELOG.md`.
- **Code, dependencies and CI:** none. No Node tooling is added until step 6.
- **Step 4's plan:** change 3 has one option fewer. Its order and the other changes are unchanged.
