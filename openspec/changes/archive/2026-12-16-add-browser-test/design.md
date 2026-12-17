# Design

## Context

The image tests in `tests/test_image.py` already have what a browser test needs:

- An internal Docker network with no internet.
- A fake Anthropic container on that network under the alias `anthropic`.
- A healthy container of the image, shared by the tests that only look at it (the `running` fixture).
- A `client()` helper that runs code in another container on the network.

All of them are skipped unless `RFC_QA_IMAGE` names an image, and CI's `image` job sets it.

The page's markup gives stable, accessible handles:

- The question box is labelled "Your question" and the button is named "Ask".
- A found answer is an `article` headed "Answer".
- Its sources are a list under the heading "Sources". Each source is a link that opens in a new tab
  (`target="_blank"`, `rel="noopener noreferrer"`).
- Each link points to `https://www.rfc-editor.org/rfc/rfcN.html`, with `#section-X` or
  `#appendix-X` when the section has one of those shapes. Its text starts with `RFC N, `.

The fake Anthropic answers "A fixture answer from the fake Anthropic." and cites passage P1, so the
fixture question always gets a found answer with one source.

Measured on 2026-12-16:

- Microsoft's Playwright image for Python, `mcr.microsoft.com/playwright/python:v1.66.0-noble`, is
  the newest release.
- Its index digest is `sha256:3bf4f79ee1a783259b966e0b6f5ec2275c50090afdcb08b12bb4cc03d53396d0`, with
  amd64 and arm64 images. The amd64 image is 1,055 MB compressed.
- It holds Chromium build 1259, the other browsers and their system libraries, in
  `/ms-playwright`, but not the `playwright` Python package. Its build installs the package in a
  temporary virtualenv to download the browsers, then deletes it. Each user installs the package
  at the version matching the tag.
- Its Python is 3.12, with pip, and without the marker that stops pip installing into the system
  Python. Its user `pwuser` has UID 1001.
- playwright 1.66.0 depends only on greenlet, at 3.1.1 or later and below 4.

## Goals / Non-Goals

**Goals:**

- One test that does what a visitor does: open the page, type a question, press Ask, and see an
  answer with a source that links to the right RFC.
- The browser has no internet, and the run uses no paid call, secret or cache, like the rest of the
  `image` job.
- The test fails if the page, served from the image, breaks in a real browser in a way jsdom can't
  show. That covers the Content-Security-Policy, the built bundle and same-origin API calls.

**Non-Goals:**

- More browser tests: the declined answer, errors, the answer without the RFCs and the corpus list
  stay covered by Vitest. The roadmap asks for one.
- Other browsers, screenshots, visual comparisons and accessibility audits.
- Following a source link. That would need the internet, and the link's target is checked instead.
- Changing the page, the server or the image.

## Decisions

### 1. The browser runs in a small test image on the pinned Playwright image

`docker/browser/` holds a test image of its own:

- **`Dockerfile`:** `FROM` the Playwright image for Python, pinned by its index digest with the tag
  beside it. It copies the lock file and runs `pip install --no-cache-dir --require-hashes -r
  requirements.txt`, as root. It ends with `USER pwuser`.
- **`requirements.in`:** `playwright==1.66.0`, the version that matches the tag.
- **`requirements.txt`:** made from it with `uv pip compile --generate-hashes --universal
  --python-version 3.12`. It holds playwright and greenlet, each at an exact version, with every
  wheel's hash.

The folder is the build's whole context, so the main image's allowlist in `.dockerignore` is
unaffected. The test builds the image with `--platform linux/amd64`, as the base image's test
already runs. The container joins the same internal network as the image under test and runs a
script mounted read-only.

This lock file has hashes, though the project's other lock files don't. It feeds a container the
way the main `Dockerfile`'s downloads do, and those are all checked by checksum.

- **Why:** the browser gets its "no internet" from Docker, as every other container in these tests
  does, and not from code in the test. Both the browser and its driver are pinned by a hash: the
  browser inside a digest-pinned image, so nothing comes from Playwright's own servers, and the
  driver by the lock file. And nothing new goes on the host or into `requirements-dev.txt`, so the
  unit test jobs and `pip-audit` are unaffected.
- **Alternatives:**
  - *The Playwright image as it is.* It has no `playwright` package, and a container with no
    internet can't install one when it runs.
  - *Wheels downloaded on the host, installed offline in the container on each run.* The same lock
    file, but every run repeats the install, and the test has to download, mount and clean up a
    folder of wheels. A build does the install once and keeps the test simple.
  - *`pytest-playwright` on the host, with `playwright install chromium`.* This adds a dev dependency
    and an unpinned browser download, and the host browser would have the internet.
  - *Playwright Test in TypeScript under `web/`.* This needs its own way to start the image, the fake
    Anthropic and the network. It would duplicate what `test_image.py` already does, and it would add
    a browser download to `npm ci`.
  - *Playwright's remote server in a container, driven from host Python.* This still needs the
    Playwright package on the host, at the server's exact version.

### 2. One test in `tests/test_image.py`, with the browser's script in `tests/browser_visit.py`

`test_a_visitor_asks_and_sees_a_linked_source` uses the existing `network` and `running`
fixtures, and a new module-level fixture, `browser_image`. That fixture builds `docker/browser/` once
per run, tagged `rfc-qa-browser:test`. The test creates the browser container, named after the
network, with the page's URL (`http://<container>:8000/`) and the question as arguments, then
starts it with `docker start --attach`. The script prints one JSON report to
stdout, and the test makes its assertions on that report. The report holds:

- the answer's heading and text;
- each source link's text, `href`, `target` and `rel`;
- every console message of type `error` and every uncaught page error;
- every request the page made whose origin isn't the container's.

The assertions live in pytest and not in the script, so a failure shows a normal pytest diff of
what the browser saw. The script stays a plain Playwright program that can be run by hand.

- **Why in `test_image.py`:** the test needs that file's network, its fake Anthropic and a healthy
  container, and the roadmap asks for one test. Keeping it in the same file means:
  - CI's command, `pytest tests/test_image.py -rs`, picks it up;
  - it's skipped for the same reason as the rest;
  - no helper module is needed.
- **Alternative:** a `tests/test_browser.py` with the helpers moved to a shared module. That's worth
  doing when there's a second browser test, not for one.

### 3. What the test checks

- **The answer:** the `article` headed "Answer" appears within 90 seconds, the image tests' answer
  timeout, and holds the fake's answer text.
- **The source:**
  - There's at least one link under "Sources".
  - Its `href` matches `https://www.rfc-editor.org/rfc/rfc(\d+)\.html(#(section|appendix)-…)?`.
  - Its text starts with `RFC <the same number>, `.
  - It has `target="_blank"` and a `rel` holding `noopener`.
  - The link isn't clicked.
- **No console errors and no page errors.** A Content-Security-Policy violation is a console error.
- **No request to another origin.** Every request the page makes has the origin
  `http://<container>:8000`. That checks the "Load nothing from other origins" requirement in a real
  browser, where jsdom can't.

The question is typed into the box found by its label, and Ask is found by its role and name, so
the test uses the page as a visitor or a screen reader would. The test waits on locators and never
on fixed sleeps.

### 4. How the browser container runs

- It's built as root, so that pip can install, and runs as the base image's non-root user
  `pwuser`, with `--rm`.
- It runs no init and gets no `--ipc=host`: one page in one short run doesn't need them.
- Chromium is launched headless with `--disable-dev-shm-usage`, so Docker's 64 MB `/dev/shm`
  default can't crash it. That avoids widening the container's options with `--shm-size` or
  `--ipc=host`.
- The visit is bounded by a 180-second limit on `docker start --attach`. A timeout stops only the
  Docker client, and `--rm` removes a container only once it exits, so the test force-removes the
  container by name whatever happens. The container is created before the limit starts, so the
  name always exists when that cleanup runs: a 3-second limit, tried twice, left no container and
  no network behind.

### 5. CI is unchanged unless a build step is needed

The `browser_image` fixture builds the test image with an ordinary `docker build`, which has the
network: it pulls the pinned Playwright image and installs from PyPI. Only the container it then
runs is on the internal network. The `image` job's command already runs every test in the file, so
the workflow needs no edit.

If the build inside the test's timeout proves too slow on a runner, a "Build the browser image"
step is added before the tests, building the same folder with the same tag. Either way, nothing is
uploaded or pushed. CI's runners keep no build cache between runs. On a developer's machine,
Docker's own layer cache makes later builds quick.

## Risks / Trade-offs

- **The job pulls about 1 GB more,** and installs about 40 MB → a minute or so on GitHub's
  runners. The job's 45-minute timeout has room for it.
- **The pin is three things that move together:** the tag and digest in the `Dockerfile`, the
  version in `requirements.in`, and the regenerated lock file. They go stale until someone updates
  them, as with the other pins in this project. `docs/docker.md` gives the steps.
- **The lock and the tag can drift apart** → Playwright then can't find the browser build it
  expects, and the test fails loudly with Playwright's missing-executable error, not silently.
- **PyPI is one more source for the job** → the main image's build already installs from it.
- **A Microsoft-hosted registry is one more thing CI depends on** → it's used only by the `image`
  job, which already depends on Docker Hub and the Ollama registry.
- **Timing in a real browser** → the answer can take a few seconds on CPU. Waiting on the answer's
  heading with the same 90-second bound as the API tests keeps it from being flaky without making a
  real failure slow to show.
- **The arm64 image isn't used** → the image under test is amd64 only, so the browser runs amd64 to
  match.
