## Why

Answering a question takes the page, the API, the index and Ollama with the embedding model, set up
by hand. Step 8 can't deploy that. Step 7 puts all of it in one image that's tested as it runs, and
that carries the licences and terms of what it ships.

The owner is still reviewing the terms for shipping the RFCs' text. This change is built and tested
with an index of the test fixtures, and doesn't depend on that decision.

## What Changes

- **One private `linux/amd64` image:** the built page, the package at locked versions, the index,
  and Ollama for the CPU with `embeddinggemma`'s weights. Every download is pinned by hash or
  digest, except the Python and npm packages, which keep their locks' exact versions.
- **The index is checked when the image is built,** against a committed SHA-256 list and against
  the digest of the weights.
- **A supervisor** loads the model before serving, drains the server on stop, and ends the
  container if either process dies.
- **Licences and terms:** Gemma's terms, Prohibited Use Policy and Notice, and the licences of
  Ollama and `sqlite-vec`, in the image; the page's bundled licences, served at `/licenses.txt`.
  The README also says that the quotes in `eval/` are RFC excerpts, outside the MIT License.
- **A CI check, `image`,** builds the image with a fixture index and runs it with no internet
  beside a fake Anthropic. It never pushes, uploads or caches the image or the weights.
- **Docs:** a Docker guide, and corrections to the roadmap and the architecture document, which
  assumed that nothing here redistributes the weights.

Not in this change:

- How the RFCs' text is shipped and credited, which is the owner's open decision. Until it's made,
  no image holds the real index and none is pushed to a registry.
- The browser test and the v0.7.0 release, which are step 7's next changes.
- The public site's terms of use, guardrails and deployment, which are step 8.

## Capabilities

### New Capabilities

- `container-image`: what the image holds, how its build checks that, and how it starts, serves and
  stops.

### Modified Capabilities

- `continuous-integration`: a required check builds and runs the image.
- `web-page`: the built page includes the licences of the packages bundled into it.

## Impact

- **New files:** `Dockerfile`, `.dockerignore`, `docker/` (manifest, index list, licence texts),
  `scripts/container_entrypoint.py`, the tests for both, and `docs/docker.md`.
- **Edited:** `.github/workflows/ci.yml`, `web/vite.config.ts`, `README.md`, `CONTRIBUTING.md`,
  `docs/roadmap.md`, `docs/web.md`, `ARCHITECTURE.md`, `CHANGELOG.md`.
- **Unchanged:** the package, its API, retrieval and prompts. No new Python or npm dependency.
- **CI:** each run downloads about 2.2 GB, for Ollama's archive and the weights.
- **The owner:** adds `image` to `main`'s required checks once it has run.
