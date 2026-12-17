# Tasks

## 1. Check the RFC files at build time

- [x] 1.1 Extend `scripts/check_image_index.py` to take an RFC folder and a list of their hashes, as
  in design.md decision 2: each file named `rfcN.txt`, each SHA-256 listed under its own name, and the
  set of numbers equal to the index's distinct `rfc_number`s, with one message per failure naming the
  file or RFC, and a message saying how to give `--build-context rfcs=DIR` when the folder is empty.
  Add tests in `tests/scripts/test_check_image_index.py` for each scenario of "Accept only the
  expected RFC files". Verify that they pass.
- [x] 1.2 Write `docker/rfcs.sha256` from the 59 files in the data directory's `rfcs/`, in
  `sha256sum`'s format with a header comment like `docker/index.sha256`'s. Verify by running the
  extended check on the host against the real index (`c4477ab9560c…`), its `rfcs/` folder and the
  committed lists: it passes. Copy one file elsewhere, change one byte, and check that it fails.
  No image is built in this task.

## 2. Ship the files in the image

- [x] 2.1 In the `Dockerfile`, add an empty `rfcs` stage replaced by `--build-context rfcs=DIR`;
  read `rfcs.sha256` from the `index-list` stage, which copies `docker/rfcs.sha256` by default; run
  the extended check in `checked-index`; and copy the files, mode 444, with `docker/rfcs/README.md`
  to `/usr/share/doc/rfc-qa/rfcs/`. Allow `docker/rfcs.sha256` and `docker/rfcs/` in
  `.dockerignore`. Verify that a build with no `rfcs` context fails with the message from 1.1.
- [x] 2.2 Write `docker/rfcs/README.md` as design.md decision 3 says: what the files are, credited to
  the IETF, each under the notice it carries, claiming no terms beyond that. Verify that it reads
  correctly in the built image.
- [x] 2.3 Make `docker/fixture-index.sh` also write `$OUT/rfcs/` with the four fixtures as
  `rfcN.txt` and `$OUT/rfcs.sha256`, labelled as fixture excerpts, and pass
  `--build-context rfcs=…` in `.github/workflows/ci.yml` and in `tests/test_image.py`'s build. Add an
  image test that the RFC folder holds one file per RFC in the index and the README, unchanged and
  read-only. Verify the `image` job's commands pass locally with the fixture index.

## 3. Credit the source on the page

- [x] 3.1 Add the credit after the notice in `web/src/App.tsx`, as design.md decision 4 says, with a
  test that it's visible when the page opens. Verify that `npm run check` and the browser test pass.

## 4. Credit the excerpts in the repository

- [x] 4.1 Write `tests/ingestion/fixtures/NOTICES.md` for RFCs 793, 1122, 2616 and 9110 and
  `eval/RFC-NOTICES.md` for every RFC that `eval/golden.toml` quotes, each with the copyright
  statement's lines exactly as the downloaded RFC prints them, or "No copyright notice." Verify each
  entry against its file in the data directory's `rfcs/`.
- [x] 4.2 Add a test in `tests/test_docs.py` that each fixture's RFC and each RFC in `golden.toml`
  is listed in its notices file. Verify that it fails with an RFC removed and passes as written.
- [x] 4.3 In `README.md`'s license section, drop the BCP 78 claim and say that the excerpts aren't
  under the MIT License, are credited to the IETF and their RFCs, and are listed with their notices
  in the two files, linked. Verify that the docs tests pass.

## 5. Documentation

- [x] 5.1 Update `docs/docker.md` as design.md decision 6 says: the real-index image is built only
  locally and never pushed until step 8's decision, the build command gives `--build-context rfcs=…`,
  and "What's inside" lists the RFC files. Verify that the docs tests pass.
- [x] 5.2 Update `docs/roadmap.md` as design.md decision 6 says: this change as step 7's fourth,
  complete; the release as the fifth, scored in a real-index image built locally; and the RFC-text
  item in "Decisions for later" replaced by a by-step-8 item for the RFCs' terms for a push or a
  public deploy, beside the Go-module notices. Verify that the docs tests pass.
- [x] 5.3 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill:
  - In the container image's description and in "Building and running the image", add the `rfcs`
    context, `docker/rfcs.sha256`, the extended check and `/usr/share/doc/rfc-qa/rfcs/`.
  - Add as `New` a key decision: the image ships each RFC its index holds, whole and unmodified,
    checked against committed hashes, so the notices go with the text, linking this change's design.

  Verify that no other row, Last reviewed or the check line changed.
- [x] 5.4 Add to `CHANGELOG.md` under [Unreleased]: Added, the image ships the RFCs its index was
  built from with their notices, and the page credits the IETF; Fixed, the README no longer says
  all the RFC excerpts are under BCP 78, and lists their notices. Verify that the docs tests pass.

## 6. Integration

- [x] 6.1 Run the whole suite with the install tests, pre-commit on all files, `npm run check`, the
  `image` job's commands and `openspec validate credit-rfc-text --strict`. Verify that all pass, and
  that no image built here holds the real index and none was pushed.

## Workflow follow-up

- After apply, the owner reviews the code and CI runs on the pull request. Changes before archive are
  made in the active change.
- The archive is the last step on the same branch. Its commit repoints ARCHITECTURE.md's new decision
  link to this change's archived design.
- The owner merges while CI still passes, so the code, specs and archive land as one commit on main.
