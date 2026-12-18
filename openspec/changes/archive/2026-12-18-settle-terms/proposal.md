# Proposal

## Why

Step 8's scope (the archived `scope-cloud-cd` change) allows no image, index or RFC file in any
registry or bucket until this change records the decision on the RFCs and reviews the notices of
what Ollama compiles in. The review found that Ollama's archive already carries nearly all its Go
notices, and that other compiled-in parts of the image lack theirs. It also found notices that are
only in source files' headers. Those are added before a push is allowed for the first private deploy.

## What Changes

- **The image carries the notices of compiled-in parts that didn't bring their own:**
  - the Rust crates linked into `pydantic_core` and `jiter`, and each one's Rust standard library
    with the crates vendored in it;
  - the software incorporated in CPython, its copy of expat included;
  - the third-party code in `mongo-driver`, a Go module linked into Ollama;
  - the notices that a recorded review found in the headers of compiled-in source files, HACL*'s
    among them, word for word with each one's source and hash.
- **The promise is the review's, and no wider:** license and notice files, plus the header notices
  that review found. The image doesn't claim that no other notice exists.
- **The image stops shipping `libgomp`,** a GPL library that Ollama's archive holds without its
  license, and that nothing in the image was found to use.
- **Tests fail when a part moves past its notices,** and the guide says to repeat the review then.
- **"Private" gets a definition.** The image, the index and the RFC files may go only to registries
  and buckets in the owner's accounts, readable only by the owner, the owner's deploy workflow, the
  runtimes that run the image for the owner and the providers' service agents for those registries
  and runtimes. Nobody else is given a copy of the image until the source that its GPL and LGPL
  parts require can be given with it.
- **The decision on the RFCs is recorded:** all 59 stay, the index ships with the whole files, and
  the owner accepts RFC 793's small risk. TLP 6.0 wasn't published as final on 2026-12-18. Its draft
  applies only to later documents, so it isn't waited for.
- **The ban on pushing to a private registry ends** when this change merges. A public registry stays
  forbidden.
- **Two statements are corrected:** Ollama's archive does include Ollama's license, inside
  `GO_LICENSE`, and its Go modules' notices weren't all missing.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `container-image`: "Carry the licences and terms of its parts" covers compiled-in parts, as far
  as the recorded review went, and leaves out `libgomp`, and "Keep the image private" replaces the ban on every push with the definition of
  private.

## Impact

- **Changed:** `Dockerfile`, `docker/licenses/`, `.gitattributes`, `tests/test_image.py`,
  `docs/docker.md`, `docs/roadmap.md`, `ARCHITECTURE.md` and `CHANGELOG.md`.
- **New:** committed notices files, and a development script that generates the Rust ones. The
  script isn't in the image.
- **Image size:** a few MB more of notices, and 235 KB less of `libgomp`.
- **Not changed:** the index, retrieval, answers, the API, the page, every pin, and CI's rule that
  its checks never push, upload or cache the image. No score moves, so no new baseline.
- **Not in this change:** any push or upload; creating or checking registries and buckets (changes 3
  and 5); the terms page (change 6); archiving the corresponding source of the GPL parts, which is
  needed only before someone else is given a copy.
