# Tasks

## 1. The lock

- [x] 1.1 Generate `requirements.txt` at the tested versions. With the venv active, write
  `pip list --format=freeze`, without `rfc-qa` and `pip`, to a temporary file outside the repository,
  then run:

  ```
  uv pip compile pyproject.toml --extra api --universal --python-version 3.12 --no-annotate \
    --custom-compile-command "see CONTRIBUTING.md" -c TESTED_FILE -o requirements.txt
  ```

  Verify that the file has 28 pins, that every one except the Emscripten-only `httpx2-jsfetch` equals
  the tested environment's version, that no path is in its header, and that running the command again
  without `-c` leaves it unchanged.
- [x] 1.2 In `requirements-dev.txt`, remove the pins of `fastapi`, `uvicorn`, `anthropic` and
  `httpx2` with the comments that describe only them. Keep the answer model candidates' comment for
  `openai` and `google-genai`. Add `packaging==26.3`, saying that the lock's test reads requirement
  markers with it. Verify that no package is pinned in both files, and that
  `pip install -r requirements-dev.txt` into fresh Python 3.12 and 3.14 environments succeeds and
  passes `pip check`.
- [x] 1.3 Add the two tests from the design to `tests/test_packaging.py`. Their failures name the
  package. Verify that they pass in both fresh environments, and that they fail, in a scratch copy,
  for each of: a missing direct pin, a missing indirect pin, an inexact pin, an installed version
  that differs, and a pin outside its declared range.

## 2. Documentation

- [x] 2.1 In `CONTRIBUTING.md`, add a "Dependencies" section after "Setting up": `pyproject.toml`
  holds ranges and `requirements.txt` the lock; changing the lock needs uv, installing doesn't; the
  command to regenerate it (1.1's, without `-c`); `--upgrade-package NAME` for one package, such as
  for a security fix; and the install tests run unlocked. Verify that both commands, copied from the
  document, run in a scratch copy, the first leaving the lock unchanged.
- [x] 2.2 In `docs/releasing.md`, add a step after "Start a release branch": upgrade the lock with
  `--upgrade`, install it, run the tests, commit it, and hold back any package that breaks them, to
  upgrade in a change of its own. Renumber the steps after it, and add the upgrade to the opening
  sentence. Verify that the numbering and every link still work.
- [x] 2.3 In `docs/roadmap.md`, replace the heading "Steps 7 to 10: deploying, then an MCP server",
  its first sentence and its step 7 item with the following, leaving steps 8 to 10's items as they
  are:

  ```
  ## Step 7: Docker

  Step 7 puts the page, the API and everything a question needs, apart from Anthropic, in one image.
  It was scoped on 2026-12-16:

  - **One private image:** the page built with Node, the package at locked versions, the index, and
    Ollama, for the CPU only, with `embeddinggemma`'s weights. It's private because it holds the
    RFCs' text and the model's weights, which have redistribution terms of their own. The Dockerfile
    and the site are public. Letting others pull the image isn't a goal.
  - **The index is built before the image,** where there's a GPU, and copied in. The build fails
    unless the weights' digest is the one the index records. Queries embed on the CPU, and nothing is
    downloaded when the container runs.
  - **Its defaults:** `linux/amd64` only; a user other than root; the key passed only when the
    container runs; Ollama reachable only inside the container; the model loaded before serving and
    kept loaded; the container stops if either process dies; `/healthz` for liveness and `/readyz`
    for readiness; port 8000 published on `127.0.0.1` until step 8's guardrails exist; no local
    answer model; and answers without the RFCs off.

  Its changes are in this order, because each depends on the ones before it:

  1. **Pin the runtime dependencies** (complete): every package the server needs, at an exact
     version in `requirements.txt`, so that the image runs what the tests ran.
  2. **The image,** starting with proof that Ollama works without its GPU libraries. CI builds it
     with an index of the test fixtures, runs it with no internet beside a fake Anthropic, and never
     publishes, uploads or caches it.
  3. **One browser test** against that image: a visitor asks a question and sees a linked source.
  4. **A release,** v0.7.0, with the golden set's retrieval scored inside the image built with the
     real index, where hit@5 is expected to match the v0.5.0 baseline's 61/80.

  ## Steps 8 to 10: deploying, then an MCP server

  These steps deploy the image, watch it, then open the service to MCP clients:
  ```

  and add these after the "By step 8: when CD deploys" item:

  ```
  - **By step 8: how CD gets the index.** It can't be in git, a GitHub release or an Actions cache,
    which are public with this repository, and building it on a CPU takes an estimated 15 to 40
    minutes and gives an index that hasn't been scored.
  - **By step 8: Arm.** The image is `linux/amd64` only, unless a provider makes Arm worth building.
  ```

  Verify that the step diagram is unchanged and still identical to the README's, and that the
  documentation tests pass.
- [x] 2.4 Update `ARCHITECTURE.md`:
  - the `test` job's description, saying that `requirements-dev.txt` installs the runtime packages
    from the lock and that the install test resolves the wheel's ranges instead;
  - anything else that describes the requirements files;
  - one key decision, status `New`, Last reviewed `-`: the runtime dependencies are locked to exact
    versions in `requirements.txt`, generated by uv, while the package declares ranges. Why: the
    image and the tests run the same versions, and installing needs only pip. Assumption to revisit:
    uv keeps producing a universal file pip installs, releases refresh the lock often enough for
    security fixes, and hashes aren't needed. Source: this change's design.

  Verify that no other row, no Last reviewed cell and not the check line changed.
- [x] 2.5 Add to `CHANGELOG.md` under [Unreleased], Changed: development installs and CI use exact
  versions of every runtime package from `requirements.txt`, with how to upgrade one in
  CONTRIBUTING.md, while installing the package still accepts ranges; and the roadmap describes step
  7's image and changes. Verify that the released versions' entries are unchanged.

## 3. Checks

- [x] 3.1 In the project's venv, run `pip install -r requirements-dev.txt` and verify that it changes
  no dependency's version. Only the project's own editable install may change, to refresh its stale
  metadata to the version in `pyproject.toml`. Then, checking each command's own exit status, run
  `RFC_QA_INSTALL_TESTS=1 pytest`, `pre-commit run --all-files` and
  `openspec validate pin-runtime-dependencies --strict`. Verify that all pass.

## Workflow follow-up

- After apply, the repository owner reviews the change and CI runs on the pull request. Any changes
  are made before archive, in this change.
- Archive the change on the same branch as the last step, which completes it. In the same commit,
  repoint ARCHITECTURE.md's link to this design at the archived design, then run the full test
  suite, which checks the links.
- The repository owner then merges once CI still passes, so that the code, spec and archive land as
  one commit on `main`.
