## 1. Prove the approach

- [x] 1.1 In a scratch directory, build a container from the pinned Python image, Ollama's archive
  without its GPU folders (design 2) and a hand-written store of the five pinned blobs (design 3).
  Verify that, as a non-root user with `--network none`, `/api/tags` reports
  `85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1` and an embedding
  succeeds.
- [x] 1.2 Score the golden set with the host's `scripts/score_retrieval.py` calling that
  container's Ollama on `127.0.0.1`, so the real index stays outside it, and time embeddings at
  `--cpus 2`. Verify hit@5 61/80 and a median of at most 500 ms, and record the results and the
  least store layout in design.md. If either fails, or 1.1 does, stop and ask the owner.

## 2. The supervisor

- [ ] 2.1 Write `scripts/container_entrypoint.py` (design 7) with tests in `tests/scripts/` using
  stand-in processes and the fake Ollama: start order, allowlisted environment, digest mismatch,
  startup timeout, stop during startup and during a request, kill after the limit, either child
  dying, reaping, reading the CPU limit (affinity, both cgroup versions, rounding, none,
  unreadable), and the log filter with its last 20 lines. Verify that the tests pass and that mypy
  and ruff are clean.

## 3. The licences

- [ ] 3.1 Add to `docker/licenses/` the current Gemma terms, its Prohibited Use Policy and the
  exact Notice, each with its source and date, and the licences of Ollama v0.40.12 and
  `sqlite-vec` v0.1.9 from their tags. Verify each word for word against its source.
- [ ] 3.2 Set Vite's `build.license` to write `licenses.txt`, and describe it in `docs/web.md`.
  Verify that the build holds React's, React DOM's and scheduler's licences and that `rfc-serve
  --web-dir` serves it as plain text.
- [ ] 3.3 In the README's License section, add after the fixtures' sentence: "The quotes in `eval/`
  are excerpts of RFCs too, and aren't covered by the MIT License." It states no terms for them,
  which are part of the owner's open decision. Verify the wording and that `tests/test_docs.py`
  passes.

## 4. The image

- [ ] 4.1 Write `Dockerfile` through its `base` stage, `.dockerignore` as an allowlist and the
  manifest in `docker/`, committed byte for byte and checked by the build, with the other four
  files downloaded by hash (designs 2–5). Verify that `base` builds, that its context holds no
  `venv`, `node_modules`, `.env` or index, that a changed checksum and a changed manifest each fail
  the build, and that `rfc-ingest` makes a fixture index in it with no network.
- [ ] 4.2 Score the host's real index again, with no image involved, and only if hit@5 is 61/80
  record its SHA-256 in `docker/index.sha256`, with a test of the list's format. Verify that the
  hash is the scored file's.
- [ ] 4.3 Write the final stage: page, index checks, supervisor, licences, non-root user (designs
  6–9). Verify, with a fixture index only, that it builds, and that it fails with no index, with
  an index not in the list and with an index recording another digest.
- [ ] 4.4 Write `tests/test_image.py` and the fake Anthropic (design 10), covering each scenario of
  the container-image spec that needs a running container or its files, among them one pinned
  core reporting one thread, two pinned cores answering within the deadline, and the filtered log.
  Verify that they pass on the fixture image, fail on one with a broken entrypoint and on one
  that drops the thread setting, and skip when no image is named.

## 5. The check

- [ ] 5.1 Add the `image` job to `.github/workflows/ci.yml`: build `base`, make the fixture index
  and its list, build the image, test it, with no secret, login, push, cache or artifact, and
  describe it in `CONTRIBUTING.md`. Verify by running the job's commands in a fresh clone and by
  searching the job for each of those five.

## 6. The documents

- [ ] 6.1 Add `docs/docker.md`, linked from the README: what's inside; private; building with an
  index and, for one's own, another list; running with `-e ANTHROPIC_API_KEY`,
  `-p 127.0.0.1:8000:8000` and `--stop-timeout 40`; health checks; moving each pin; and that
  building with the real index and pushing to a registry wait on the owner's decision about RFC
  text. Verify each command with the fixture index, and that the docs tests pass.
- [ ] 6.2 In `docs/roadmap.md`'s Step 7, replace "It's private because it holds the RFCs' text and
  the model's weights, which have redistribution terms of their own." with "It's private because
  it holds the RFCs' text. Privacy doesn't settle the weights' terms, the Gemma Terms of Use,
  which the project follows as a hosted service." Mark change 2 "(complete)". Append to change
  4: "It waits on the decision below about the RFCs' text." Add these under "Decisions for later":
  - "**Before an image holds the real index or goes to a registry: the RFCs' text,** and how it's
    shipped and credited under its terms. The notices of the modules compiled into Ollama are
    reviewed before a push too."
  - "**By step 8: the site's terms of use,** which make Gemma's use restrictions binding on
    visitors and link its terms and policy, with abuse handling to match."
  - "**By step 8: Anthropic's supported-countries policy,** and what it asks of a public link."
  - "**By step 8: each provider's stop grace period,** since an answer can take 30 seconds."

  Verify that the wording matches and that the docs tests pass.
- [ ] 6.3 Update `ARCHITECTURE.md` following the update-architecture skill's sections 4 and 5: the
  overview, a workflow for building and running the image, the CI workflow, the page's licence
  file, the new files and variables, and key decisions. Add as `New` the one supervised image and
  the pinned weights with the checked index. On the `embeddinggemma` row add to Review needed
  that the image ships the weights and the service is treated as hosted, so its assumption about
  redistribution no longer holds. Verify that no other row, Last reviewed or the check line
  changed.
- [ ] 6.4 Add to `CHANGELOG.md` under [Unreleased]: Added, for the image, its check and the
  licence file, and Changed, for the roadmap and the README's credit, written for users and
  contributors. Verify that the docs tests pass.

## 7. Integration

- [ ] 7.1 Run the whole suite with the install tests, pre-commit on all files, `npm run check`,
  the image job's commands and `openspec validate add-docker-image --strict`. Verify that all
  pass, that no image built here holds the real index, and that none was pushed.

## Waiting on the owner's decision about RFC text

These have no checkboxes: they aren't part of completing this change, and none may start before
the decision.

- **Waiting:** build the image with the real index.
- **Waiting:** score the golden set inside that image, in step 7's release.
- **Waiting:** push an image to any registry, which also needs the review of Ollama's module
  notices.
- **Waiting:** whatever the decision adds to the image, the site or the README, planned in a
  change of its own.

## Workflow follow-up

- After apply, the owner reviews and CI runs on the pull request. Changes before archive are made
  in the active change.
- Once the `image` check has run, the owner adds it to `main`'s required checks, before merging.
- The archive is the last step on the same branch. Its commit repoints ARCHITECTURE.md's links to
  this change's design.
- The owner merges while CI passes, so the code, specs and archive land as one commit.
