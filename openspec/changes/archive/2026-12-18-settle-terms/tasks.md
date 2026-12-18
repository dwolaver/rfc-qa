# Tasks

## 1. Drop `libgomp`

- [x] 1.1 In the Dockerfile's `ollama` stage, filter out names starting `libgomp` and fail the build
  if a kept file needs it, as in design.md decision 6. Add an image test that none is in the image
  and that a question is embedded. Verify that the test fails on an image built before the filter
  and passes after it.
- [x] 1.2 In `docs/docker.md`, say under "What's inside" that Ollama's `libgomp` is left out, and
  under "Moving a pin" to recheck that nothing needs it. Verify that the docs tests pass.

## 2. Copy CPython's and mongo-driver's notices

- [x] 2.1 Commit the three files at the SHA-256s in design.md decision 5, with `-text` in
  `.gitattributes`, and list them in `docker/licenses/README.md` with source, version and hash.
  Correct that README's statement that Ollama's archive doesn't include Ollama's license. Verify
  each committed file with `sha256sum`.
- [x] 2.2 Commit `docker/licenses/ollama/go-modules.txt`, the 55 modules in the pinned binary's build
  information with their versions and hashes. Add image tests that the binary's modules equal it,
  and that each committed notice is in the image with
  its recorded hash. Verify that each test fails with one recorded value changed, and passes as
  committed.
- [x] 2.3 In `docs/docker.md`, list the three files under "What's inside", and under "Moving a pin"
  give the steps for a new Python and a new Ollama: copy the notices again, and compare a changed
  module list's notices with `GO_LICENSE` before updating the list. Verify that the docs tests pass.

## 3. Generate the Rust notices

- [x] 3.1 Write `scripts/rust_notices.py` as in design.md decisions 3 and 4, with tests in
  `tests/scripts/` that use no network: merged and excluded components, a wrong crate hash, a wrong
  toolchain hash, a crate with no license file, the one exception,
  the standard library's license files, identical texts written once,
  and identical output from a second run. Verify that they pass with ruff and mypy.
- [x] 3.2 Run it on the built base image and commit `docker/licenses/rust/`. Verify that it lists
  115 crates and rustc 1.100.0 and 1.99.1, that `LIBRARY.txt` has the five
  dependencies the HTML lacks, that a second run changes nothing, and that gitleaks passes.
- [x] 3.3 Add the Dockerfile stage that expands the standard library's notices. Add image tests that
  the SBOMs' required crates and the binaries' rustc commits equal `crates.json`, and that the
  expanded files are readable at their recorded hashes. Verify that each fails with one record
  changed, and passes as committed.
- [x] 3.4 List the Rust notices in `docker/licenses/README.md` and `docs/docker.md`, with the
  command that regenerates them when a Python package moves. Verify that the command runs as
  written.

## 4. Ship the header notices the review found

- [x] 4.1 Commit `docker/licenses/source-notices.txt` and `docker/licenses/reviewed-parts.txt` as in
  design.md decisions 7 and 8, with the review's method and limits in `docker/licenses/README.md`.
  Add image tests that the running parts equal the record and that the notices are in the image at
  their recorded hash. Verify that each fails with one record changed and passes as committed, and
  that each notice's text is found in a source file of the hash given for it.
- [x] 4.2 In `docs/docker.md`, list the header notices and the review's limit under "What's inside",
  and under "Moving a pin" say to repeat the review when a recorded part moves. Verify that the docs
  tests pass.

## 5. Record the decisions and lift the ban

- [x] 5.1 Replace `docs/docker.md`'s opening push ban with the spec's "Keep the image private": the
  boundary and its four readers for images, indexes and RFC files, no copy to anyone else until
  source can be given, no public registry, and all 59 RFCs kept with RFC 793's risk accepted. Verify
  it against that requirement's four scenarios, and that the docs tests pass.
- [x] 5.2 Update `docs/roadmap.md`: the Terms bullet with the boundary and without the ban, change 2
  as done with what the review found, the check of every read grant on a registry or bucket,
  inherited ones included, in changes 3 and 5, and the check of TLP 6.0's status in change 7. Verify
  that no text there still says the private push waits, apart from step 7's history.
- [x] 5.3 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill: the
  filter and the new stage, `docker/licenses/` and the script, and a `New` key decision for the
  private boundary and the notices that enforce it, linking this change's design. Verify that no
  other row, Last reviewed or the check line changed.
- [x] 5.4 Add to `CHANGELOG.md` under [Unreleased]: Added, the notices of compiled-in parts;
  Changed, the image may go to the owner's private registries and buckets; Removed, `libgomp`;
  Fixed, the statement about Ollama's license. Verify that the docs tests pass.

## 6. Integration

- [x] 6.1 Run the whole suite with the install tests on 3.14 and 3.12, pre-commit on all files,
  `npm run check`, the `image` job's commands and `openspec validate settle-terms --strict`. Verify
  that all pass and that nothing was pushed or uploaded to a registry or bucket.

## Workflow follow-up

- After apply, the owner reviews the code and CI runs on the pull request. Changes before archive are
  made in the active change.
- The archive is the last step on the same branch, and makes the change complete. Its commit
  repoints ARCHITECTURE.md's new decision link to this change's archived design.
- The owner merges while CI still passes, so the code, specs and archive land as one commit on main.
  The ban ends with that merge.
