## Context

See proposal.md, "Why". The IETF's current terms are the Trust Legal Provisions 5.0, effective
2015-03-25, read on 2026-12-17 with the IETF Trust's FAQ:

- **Section 3.c.i** allows anyone to copy, publish, display and distribute an RFC "in full and
  without modification".
- **Section 3.c.iii** allows unmodified portions, each credited to the IETF and naming its RFC. Where
  more than one-fifth of an RFC is reproduced, its legends, notices and authors must be included.
- **Section 3.d** grants no right to modify an RFC outside the IETF, and none to distribute portions
  without the required notices.
- **Section 2.c** leaves RFCs published before 2015 under the copyright policy in force when each was
  published.

What the project holds today:

- **The index** has every line of each of the 59 RFCs, split into chunks, in order and unmodified
  apart from trailing spaces and blank lines. It has no notices or authors. Its RFCs are exactly the
  59 files in the data directory's `rfcs/`, 6.9 MB, which ingestion downloaded unchanged from the RFC
  Editor.
- **The API and the page** show no passage text: only the model's answer and citations, each with
  the RFC's number, its section and a link to the RFC Editor.
- **The repository** holds four fixture excerpts, of RFCs 793, 1122, 2616 and 9110, and quotes in
  `eval/golden.toml`. No RFC is more than 13.1% reproduced there.

## Goals / Non-Goals

**Goals:**

- Ship the notices and authors with the index, by shipping whole RFCs, which the terms allow without
  conditions.
- Credit the IETF wherever RFC text or answers drawn from it appear.

**Non-Goals:**

- Changing the index, its chunks or its hash. No score moves, so no new baseline.
- Serving the RFC files over HTTP. Visitors follow links to the RFC Editor.
- What a push or a public deploy needs about the RFCs' terms, which stays with step 8.
- The model outputs committed in `eval/`, whose providers' terms are another question.

## Decisions

### 1. Ship whole RFC files, not notices inside the index

Each RFC file goes in the image as ingestion downloaded it. A whole, unmodified RFC is the one copy
the terms allow with no further condition, and it carries its own notices and authors.

Considered: storing each RFC's notice and authors as index metadata. That changes the index and its
hash, so it would need scoring again, and it depends on parsing notices and author lists out of
first pages that vary by era. Some of the oldest RFCs have no notice to parse.

### 2. A named build context for the files, checked against a committed list

The build takes the files from `--build-context rfcs=DIR`, normally the data directory's `rfcs/`,
as it takes the index. `docker/rfcs.sha256` lists each file's SHA-256 and name, in `sha256sum`'s
format. The `index-list` context that already overrides `docker/index.sha256` may also hold an
`rfcs.sha256` that overrides it, which is how CI gives the fixtures' hashes.

`scripts/check_image_index.py` checks both, since it already opens the index: each file is
`rfcN.txt`, each hash is listed under its own name, and the set of numbers equals the index's
distinct `rfc_number`s. Like the index stage, an empty `rfcs` stage makes a build without the
context fail with a message saying how to give it.

Considered: one context for the whole data directory. It also holds other indexes and eval runs, so
the build would read more than it needs, and its layout would become part of the build.

### 3. The files at `/usr/share/doc/rfc-qa/rfcs/`

They're documents, not licences, so they go under `/usr/share/doc`, root-owned and mode 444, with
`docker/rfcs/README.md` beside them. The README says that the files are the RFCs the index was built
from, unmodified as the RFC Editor published them; that they're credited to the IETF; and that each
stays under the copyright notice it carries, if any. It claims no terms beyond that.

### 4. The page's credit sits with its notice

One sentence after "Answers are written by a language model…" in `web/src/App.tsx`, which is
visible without a question: the passages come from RFCs published by the IETF, and each RFC is under
its own copyright notice, which the linked RFC carries. It links to nothing new, so the page still
loads nothing from other origins.

### 5. Notices files beside the excerpts

`tests/ingestion/fixtures/NOTICES.md` and `eval/RFC-NOTICES.md` list each RFC their folder quotes,
with the copyright statement's lines as the RFC prints them, or "No copyright notice." for RFCs that
print none. Only those lines are copied, which credits each RFC without adding more of its text.
`tests/test_docs.py` checks that every fixture's RFC and every RFC in `golden.toml` is listed. The
README's license section drops "under the IETF Trust's terms in BCP 78" and links to both files.

### 6. Docs and roadmap

- `docs/docker.md` replaces its "Still open" note: an image with the real index may be built locally,
  to score, and is never pushed to any registry until step 8's decision. It shows the build with
  `--build-context rfcs=…`.
- `docs/roadmap.md` adds this change as step 7's fourth change, so the release becomes the fifth, and
  scores the real-index image built locally. "Decisions for later" replaces the RFC-text item with a
  by-step-8 item: the RFCs' terms for a push or a public deploy. The Go-module notices stay beside
  it.

## Risks / Trade-offs

- [The corpus changes and the list goes stale] → The build fails, naming the file or RFC. The list
  is updated with `docker/index.sha256`, in the change that lists a new index.
- [The CI image ships excerpts as `rfcN.txt`, which aren't whole RFCs] → The CI image never leaves
  CI. Its list comes from `docker/fixture-index.sh`, which labels them as fixture excerpts.
- [The credit or notices overstate what the terms grant] → They name the source and the notices and
  claim no licence. The owner reviews the wording before it's merged.

## Migration Plan

None: the image is never pushed, so the next local build picks up the files. CI passes the new
context in the same change.
