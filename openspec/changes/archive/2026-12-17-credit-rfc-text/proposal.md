# Proposal

## Why

The index holds the full text of 59 RFCs, split into chunks, without the copyright notices that each
RFC carries. The IETF's terms allow copying a whole, unmodified RFC for any purpose, and allow copying
unmodified portions of one when they are credited to the IETF and the RFC. Once more than a fifth of
an RFC is copied, its notices and authors must go with it. The index copies all of each RFC, so an
image holding it should hold the notices too. The repository also has RFC excerpts, in the test
fixtures and the golden set's quotes, whose credit is incomplete. Step 7 stopped short of an image
holding the real index until this was settled, so this change comes before v0.7.0.

## What Changes

- **The image ships the RFCs the index was built from,** each one whole and unmodified, as the
  RFC Editor published it, with its notices and authors. They go in
  `/usr/share/doc/rfc-qa/rfcs/`, beside a README that credits the IETF and says each RFC stays under
  the notice it carries.
- **The build checks those files.** They come from a named build context, like the index. Each
  file's SHA-256 must be in a committed list, and the files must be exactly the RFCs the index
  holds. The list holds hashes only: no RFC text is committed. CI builds with the fixtures and their
  own list, as it does for the index.
- **The page credits the source,** beside its notice that answers can be wrong: the passages come
  from RFCs published by the IETF, and each RFC is under its own copyright notice, which its linked
  text carries.
- **The repository credits its excerpts.** The README stops saying the fixtures are under BCP 78,
  which may not cover every one of them. A notices file beside the fixtures, and one beside the
  golden set, list each RFC they quote with the copyright statement it carries, or say it carries
  none.
- **The docs and roadmap** stop treating the RFCs' text as an open decision for step 7. An image with
  the real index may be built on the owner's machine, to score v0.7.0, but not pushed to any
  registry. What a push or a public deploy needs about the RFCs' terms, and the notices of Ollama's
  Go modules, stay in "Decisions for later", by step 8.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `container-image`: the image ships the RFCs its index was built from, checked at build time, and
  the documentation's statement about privacy changes from "no real index in any image" to "never
  pushed until step 8's decision".
- `web-page`: the page credits the IETF as the source of the RFCs.
- `documentation`: the repository states the terms of the RFC text it holds.

## Impact

- **Changed:** `Dockerfile`, `.dockerignore`, `scripts/check_image_index.py` and its tests,
  `docker/fixture-index.sh`, `.github/workflows/ci.yml` (one more build context), `tests/test_image.py`,
  `web/src/App.tsx` and its tests, `README.md`, `docs/docker.md`, `docs/roadmap.md`,
  `ARCHITECTURE.md` and `CHANGELOG.md`.
- **New:** `docker/rfcs.sha256`, the list of the 59 RFC files' hashes; `docker/rfcs/README.md`, the
  credit shipped with them; `tests/ingestion/fixtures/NOTICES.md` and `eval/RFC-NOTICES.md`.
- **Image size:** about 7 MB more, for the 59 RFCs.
- **Not changed:** the index, retrieval, answers, the API and the golden set's questions. No score
  moves, so no new baseline.
- **Not in this change:** building and scoring the real-index image, which is v0.7.0's change; the
  RFCs' terms for a push or a public deploy, and the site's terms of use, which stay with step 8.
