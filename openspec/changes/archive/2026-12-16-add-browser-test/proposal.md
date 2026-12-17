# Proposal

## Why

The page's Vitest tests run in jsdom against stubbed responses, and the image tests call the API
with Python. Nothing yet loads the built page in a real browser from the image and checks that a
visitor gets an answer with a source they can follow. Step 7's image is the first place where the
page, the server, Ollama and the index run together, so this is where that test belongs.

## What Changes

- **One browser test** against the image, added to `tests/test_image.py`: a headless Chromium opens
  the page the container serves, asks the fixture question by typing it and pressing the button,
  and sees the answer and a source that links to the RFC Editor's page for the cited section.
- **The same test checks the page's limits:** no error in the browser console, which would catch
  a broken Content-Security-Policy, and no request to any origin but the container's.
- **The browser runs in a container.** Microsoft's Playwright image for Python, pinned by digest,
  brings Chromium and the libraries it needs, but not the `playwright` package that drives it. A
  small test image adds that package, and its one dependency, from a file locked with hashes. The
  test builds it, then runs it on the image tests' internal network, so the browser has no
  internet. Nothing new is installed on the host or added to `requirements-dev.txt`.
- **It answers from the fake Anthropic,** as the image tests do, so it makes no paid call.
- **The CI `image` job runs it** with the other image tests, so the required checks don't change.
- **The docs** say how to run it, and the roadmap marks step 7's third change complete.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `continuous-integration`: the image check also loads the page in a browser from the running
  container and fails unless a question gets an answer with a linked source.

## Impact

- **New:** `tests/browser_visit.py`, the script the browser container runs, and the test image in
  `docker/browser/`: a `Dockerfile`, a `requirements.in` naming playwright 1.66.0, and a
  `requirements.txt` locked with hashes.
- **Changed:** `tests/test_image.py` (the new test and the Playwright image's pin),
  `CONTRIBUTING.md`, `docs/docker.md`, `docs/roadmap.md`, `ARCHITECTURE.md` and `CHANGELOG.md`.
  `.github/workflows/ci.yml` is unchanged unless the job needs a step of its own to build the test
  image.
- **New downloads in CI:** the Playwright image, about 1 GB compressed, pulled by digest, and
  about 40 MB from PyPI when the test image is built, checked by hash. The test image is built, not
  cached or pushed, so the `image` job still uses no cache, artifact or secret.
- **Not changed:** the image, the page, the server and the API.
