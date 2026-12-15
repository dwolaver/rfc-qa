# Design

## Context

See proposal.md for the motivation.

- `query()` builds each `Citation` from a retrieved `Chunk`, which has the RFC and section numbers
  but no URL and no status.
- The index already records status in `obsolete_rfcs`, and `keyword_index.obsolete_rfcs(path)` reads
  it. Retrieval reads it for status-aware ranking, and `/readyz` checks it.
- The API copies each `Citation` field by field into a Pydantic `CitationBody`.
- Answer scoring saves the response with `dataclasses.asdict`, so a new field reaches run files by
  itself.
- A section number is one of four shapes in today's index: dotted numbers, a capital letter with
  optional dotted numbers, or the parser's two names for unnumbered sections, `abstract` and
  `security`.

### What was measured while planning, on 2026-12-15

Each of the index's 3,264 sections was checked against its RFC's HTML page at the RFC Editor, for
all 59 RFCs:

| Sections | Count | Where the link opens |
| --- | ---: | --- |
| Numbered or appendix, with the anchor | 3,077 | At the section. Its heading follows the anchor in every case |
| Numbered, anchor missing from the page | 126 | At the top of the document |
| `abstract` or `security`, linked with no fragment | 61 | At the top of the document |

- **The 126 are all in three early RFCs:** 108 in RFC 1122, 17 in RFC 1323 and 1 in RFC 793. The
  IETF Datatracker's HTML lacks the same anchors.
- **In the v0.5.0 baseline's three runs,** 12 of 168, 11 of 161 and 10 of 169 citations would open
  at the top of the document. In each run 7 of those are missing anchors and the rest are abstracts.
- **In those runs, 15 citations each are to obsolete RFCs,** all in 9 answers to questions that name
  the RFC. A mark therefore usually means "replaced since", not "a wrong source".
- **The index's status is right for this corpus:** for all 59 RFCs, the RFCs it records as
  obsoleting each one are exactly those in the RFC Editor's `rfc-index.xml`.
- **Reading the status costs about 0.2 ms** at the median on the full index, and 16 ms at worst in
  300 reads.

## Goals / Non-Goals

**Goals:**

- One place works out both fields, so the library, the command and the API can't disagree.
- The model is sent exactly what it is sent today.
- The existing index works without a rebuild.
- A link is always safe to put in an `href`.

**Non-Goals:**

- An exact landing for every section of the early RFCs.
- Checking links at ingestion, at query time or in CI.
- Status from outside the corpus, or the Historic and Updated statuses.

## Decisions

### Two required fields on `Citation`

`url: str` and `obsolete: bool` are added after the existing five, with no defaults, and
`CitationBody` gains the same two.

- **Why required:** a default `obsolete=False` would let a code path that forgot the lookup report a
  stale source as current.
- **Cost:** code that constructs a `Citation` changes. In this repository that is `query._citation`
  and one test helper.
- **Alternatives:**
  - computing them in the API would leave the library and `rfc-query` without them, against the
    roadmap;
  - putting them on `Chunk` would carry presentation into ingestion, the index and the prompt's
    input;
  - properties on `Citation` would be left out by `asdict`, and can't know the status.

### The RFC Editor's HTML page, by a rule

A pure function in `rfc_qa.query`, `citation_url(rfc_number, section_number)`, returns
`https://www.rfc-editor.org/rfc/rfc<n>.html`, with:

- `#section-<s>` when `s` fully matches `[0-9]+(\.[0-9]+)*`;
- `#appendix-<s>` when it fully matches `[A-Z](\.[0-9]+)*`;
- no fragment otherwise.

The patterns use `[0-9]`, since `\d` also matches other scripts' digits, and `fullmatch`, since `$`
also matches before a final newline. Nothing else from the index can then reach the URL.

A fragment the page lacks does no harm: the browser opens the document at the top.

- **Alternatives:**
  - The `.txt` file that ingestion downloads has no anchors at all.
  - The Datatracker has the same gaps, and isn't the publisher.
  - A table of the sections without anchors would only remove fragments that already open at the
    top, and would need maintaining with the corpus.
  - Recording real anchors at ingestion needs 59 more downloads, a new index schema and a rebuild,
    and still can't link the 126.
  - `#section-abstract` exists for the 16 newer RFCs' abstracts and none of the other 41. An
    abstract is at the top of its document anyway, so it needs no rule.

### The index's status, read before the model is called

`_answer` calls `keyword_index.obsolete_rfcs(index_path)` after retrieval returns passages and
before `generate_answer`, inside the existing `try`, and passes each cited chunk's membership to
`_citation`.

- **Why there:** a failure maps to `INDEX_UNAVAILABLE` as today and costs no paid call. Reading
  after the model answered could throw away an answer already paid for.
- **Why not reuse retrieval's read:** `retrieve` returns a list of results to the query,
  `rfc-search` and the scripts. Changing that shared interface to save 0.2 ms isn't worth it. The
  read also doesn't depend on whether status-aware ranking is on.
- **Independent of the question:** naming an RFC keeps its rank, but doesn't make it current.
- **Timings:** the read is in `total_ms` and not in `retrieval_ms`, which keeps its meaning.

### A boolean, not the replacing RFCs

The roadmap asks whether the RFC is obsolete. The list of replacements can mislead by itself: the
index records RFC 2616 as obsoleted by RFCs 7230 to 7235, which are all obsolete too. Naming a
replacement well means following the chain to current RFCs, which can be a later additive field if
step 6's page needs it.

### How `rfc-query` prints them

```
Sources:
  RFC 2616 section 10.4.5: 404 Not Found (rfc2616-s10.4.5-p0) [obsolete]
    https://www.rfc-editor.org/rfc/rfc2616.html#section-10.4.5
  RFC 9110 section 15.5.5: 404 Not Found (rfc9110-s15.5.5-p0)
    https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5
```

The first line keeps its form, so the mark is a suffix. The link has its own line so that a terminal
can open it and it can be copied whole. The output has no color, as today.

Two cited chunks of one section stay two citations with one link. Grouping them is the page's
choice, in step 6.

## Risks / Trade-offs

- [A link to one of the 126 sections opens at the top] → Documented in `docs/api.md`, so the page
  doesn't promise more. The section's number and title are beside the link.
- [The RFC Editor changes its paths or anchors] → The rule is one function with exact-value tests.
  Nothing is stored, so a fix needs no rebuild.
- [A corpus change adds an RFC that is obsoleted only by one outside it, which would be marked
  current] → The field is documented as the corpus's view. None of today's 59 is in that position.
- [The index is replaced by `rfc-ingest` between retrieval and the status read] → The window is
  short, each read sees a whole index, and at worst one answer's marks come from the
  newer one.
- [A reader takes the mark to mean the answer is wrong] → The field and the suffix say only
  "obsolete". Step 6 words it for visitors, under its existing decision.
- [Scripts that parse `rfc-query`'s source lines see an extra line] → The changelog records it under
  Changed.

## Migration Plan

None for data: the index, configuration and committed run files stay valid. Reverting the change
restores the old output.
