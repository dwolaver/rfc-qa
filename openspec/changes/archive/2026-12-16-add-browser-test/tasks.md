# Tasks

## 1. The browser image

- [x] 1.1 Add `docker/browser/`, following design decision 1:
  - `requirements.in` with `playwright==1.66.0`;
  - `requirements.txt` made from it with `uv pip compile --generate-hashes --universal
    --python-version 3.12`, with the command in its header;
  - a `Dockerfile` `FROM mcr.microsoft.com/playwright/python:v1.66.0-noble` pinned by its index
    digest `sha256:3bf4f79ee1a783259b966e0b6f5ec2275c50090afdcb08b12bb4cc03d53396d0`, installing
    the lock file with `--require-hashes` as root and ending with `USER pwuser`.

  Build it with `--platform linux/amd64`, tagged `rfc-qa-browser:test`. Verify that its Python
  imports `playwright` at 1.66.0, and that Chromium launches headless as `pwuser` with
  `--disable-dev-shm-usage` and `--network none`. Then change one hash in a copy of the lock file
  and verify that the build fails.

## 2. The browser's script

- [x] 2.1 Add `tests/browser_visit.py`, following design decision 2. It is a plain Playwright
  program taking the page's URL and a question. It opens the page, types into the box labelled
  "Your question", presses the button named "Ask" and waits up to 90 seconds for the article
  headed "Answer". It prints one JSON report on stdout:
  - the answer's heading and text;
  - each link under "Sources", with its text, `href`, `target` and `rel`;
  - console errors and page errors;
  - requests to any origin but the page's.

  It never clicks a source link. Verify by running it by hand in the pinned image against a
  fixture image on an internal network, and check that the report holds a source. Then break it
  deliberately with a page URL on another port, and check that it exits non-zero with a readable
  message and no traceback noise beyond Playwright's error.

## 3. The test

- [x] 3.1 In `tests/test_image.py`, add a module-level `browser_image` fixture that builds
  `docker/browser/` with `--platform linux/amd64`, tagged `rfc-qa-browser:test`. The tag and digest
  stay in the `Dockerfile`, and the test names only the local tag. Add
  `test_a_visitor_asks_and_sees_a_linked_source`, using that fixture and the `network` and
  `running` fixtures. It runs the browser image with `--rm`, `--platform linux/amd64`, the test
  network and `tests/browser_visit.py` mounted read-only. Then it asserts on the report, as
  in design decision 3:
  - the fake's answer text;
  - a source whose `href` matches the RFC Editor pattern, and whose text starts with
    `RFC <the same number>, `;
  - `target="_blank"` and `noopener`;
  - no console or page errors;
  - no request to another origin.

  Verify that it passes against `rfc-qa:fixture`. Verify that it's skipped without
  `RFC_QA_IMAGE`. Then verify that it fails, with a diff that shows what the browser saw, in each
  of these cases:
  - against a fixture image whose page is built with a script loaded from another origin;
  - against a fixture image whose Content-Security-Policy blocks the page's own script;
  - with the expected answer text changed in the test.

  Remove those broken images afterwards.
- [x] 3.2 Run `RFC_QA_IMAGE=rfc-qa:fixture pytest tests/test_image.py -rs` and time the new test.
  Verify that all image tests pass (23), with none skipped. Time the browser image's build, the
  pull and the install, from a cold Docker cache. If it doesn't fit in the fixture's timeout, add a
  "Build the browser image" step to the `image` job in `.github/workflows/ci.yml` before the
  tests, building the same folder with the same tag. Verify that
  the job still contains none of the words secret, login, push, cache or artifact.

## 4. The documents

- [x] 4.1 In `docs/docker.md`'s section on the image tests and in `CONTRIBUTING.md`, say that
  one of the tests loads the page in Chromium from a pinned Playwright image on the same internal
  network, built from `docker/browser/`, and that it pulls about 1 GB the first time. In
  `docs/docker.md`'s section on moving each pin, add the browser image's three parts, moved
  together: the tag and digest in `docker/browser/Dockerfile`, the matching version in
  `requirements.in`, and the lock file regenerated with its command. Verify that the commands are as written and that the docs
  tests pass.
- [x] 4.2 In `docs/roadmap.md`'s Step 7, mark change 3 "(complete)". In step 6's change 1, which
  says "Browser end-to-end tests are left for later, when there's an image to run them against",
  add that step 7's browser test is the first. Verify the wording and that the docs tests pass.
- [x] 4.3 Update `ARCHITECTURE.md` following the update-architecture skill's sections 4 and 5:
  - In "Building and running the image" and in the CI workflow's `image` description, add that a
    browser test runs in the test image built on the pinned Playwright image.
  - Add `tests/browser_visit.py` and `docker/browser/` where the image tests' files are described.
  - Add as `New` a key decision: the browser test runs in a test image built on a digest-pinned
    Playwright image, with its driver locked by hash, on the image tests' internal network,
    linking this change's design.

  Verify that no other row, Last reviewed or the check line changed.
- [x] 4.4 Add to `CHANGELOG.md` under [Unreleased], Added: a browser test that loads the page from
  the image, asks a question and checks for a linked source, with no internet and no paid call.
  Write it for contributors. Verify that the docs tests pass.

## 5. Integration

- [x] 5.1 Run the whole suite with the install tests, pre-commit on all files, `npm run check`,
  the `image` job's commands and `openspec validate add-browser-test --strict`. Verify that all
  pass, and that no image built here holds the real index and none was pushed.

## Workflow follow-up

- After apply, the owner reviews and CI runs on the pull request. Changes before archive are made
  in the active change.
- The archive is the last step on the same branch. Its commit repoints ARCHITECTURE.md's new
  decision link to this change's archived design.
- The owner merges while CI passes, so the code, specs and archive land as one commit.
