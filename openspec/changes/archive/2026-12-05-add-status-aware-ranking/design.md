# Design

## Context

See proposal.md for why. Today:

- `retriever.retrieve(index_path, question, limit, service, method, hybrid_settings)` is the only
  retrieval used by `query()`, `rfc-search` and both scoring scripts. `METHOD` is `"vector"`, and
  `hybrid` fuses the first `FUSION_DEPTH` (20) of vector and keyword search.
- `keyword_index.build_index` writes `metadata`, `chunks`, `chunks_fts` and `chunk_vectors` to a
  temporary file and renames it into place. A missing `chunk_vectors` table raises
  `IndexUnavailableError`.
- `rfc_downloader` checks the `Request for Comments:` line of the header. `rfc_parser` removes page
  furniture and finds sections, and reads nothing else from the header.
- Every corpus RFC that is obsolete is named in the `Obsoletes:` header of a newer corpus RFC. Lists
  wrap: RFC 9110's header continues its list on the next line, indented. `Updates:` lines sit beside
  them in the same header block.
- `score_retrieval.py` scores at depth 20 and reports hit@1, hit@5, MRR and the trap rate. The golden
  set's obsolete sections serve the trap rate. `score_answers.py` records `retrieval_method` in each
  run file and reports stale citations.

With vector search, all 9 `stale-trap` questions have an obsolete RFC in their first 5 results (29
of 45 passages), against a trap rate of 1/9.

## Goals / Non-Goals

**Goals:**
- One setting, measured once, with the rule fixed before measuring.
- Status-aware ranking combines with any method, so step 4 can measure it with hybrid too.

**Non-Goals:**
- Mapping version names such as "TLS 1.2" to RFC numbers. `tls12-first-message` stays a miss.
- Marking an obsolete citation in an answer. That belongs with step 4's grounding work.
- Pulling in current passages from beyond the first 20.

## Decisions

### 1. Status comes from the `Obsoletes:` header, parsed at ingestion

A new pure function, `rfc_parser.parse_obsoletes(text) -> set[int]`, reads the header block before
the title: the `Obsoletes:` field, then each following line that is indented further and carries on
the list, until another field or a blank line. It takes every number in the list, and ignores
`Updates:` and anything after the list on the same line, such as the author's name in the right-hand
column. Ingestion runs it on each corpus RFC's text and keeps a pair (obsolete, obsoleted by) only
when both RFCs are in the corpus.

*Alternatives:* a hand-written `obsoleted_by` field in `corpus.toml`, which nothing would check, or
rfc-editor.org's `rfc-index.xml`, a second download and format for the same facts.

### 2. The index stores the pairs, and an index without them is rejected

`build_index` gains a table, `obsolete_rfcs (rfc INTEGER, obsoleted_by INTEGER, PRIMARY KEY (rfc,
obsoleted_by))`, written in the same temporary file as everything else. A function,
`keyword_index.obsolete_rfcs(path) -> dict[int, frozenset[int]]`, reads it. A missing table raises
`IndexUnavailableError` with the usual `rfc-ingest` message, as a missing `chunk_vectors` table does.
Keeping every replacing RFC, rather than a flag, costs nothing and is what a later "obsoleted by"
marker would need.

### 3. Demotion is a stable partition of a window of 20

```
  method results 1..20          21..
  +--------------------------+  +------+
  | C O O C O C ... (20)     |  | ...  |   C = current or named, O = obsolete
  +--------------------------+  +------+
              | stable partition
              v
  | C C C ... C O O ... O    |  | ...  |   then cut to the limit
```

`retrieve()` asks the method for `max(limit, STATUS_WINDOW)` results, with `STATUS_WINDOW = 20`,
partitions the first 20, appends the rest unchanged and cuts to the limit. For limits of 20 or less,
the reordered window is the same whatever the limit, so a deeper retrieval still extends a shallower
one. Above 20, results past the window keep the method's order. Scoring searches 20 deep, so it sees
the whole window.

The partition is a pure function, `demote_obsolete(results, obsolete, named) -> list`, beside
`fuse()`.

*Alternatives:* a soft penalty on the score, which needs a grid of factors and behaves differently
from question to question because cosine similarities are bunched. Filtering, which would empty the
results of every version-specific question.

### 4. The named RFCs are found by one pattern over the question

`named_rfcs(question) -> frozenset[int]` matches `RFCs?` in any case, an optional space or hyphen, a
number, and then any further numbers joined by a comma, `and`, `or`, `/` or `&`, each optionally
preceded by `RFC` again. A bare number is never a name. The exemption only protects named RFCs: they
keep their place among the current results, and nothing is moved up.

### 5. The switch is a parameter with one product default

`retrieve()` gains `status_aware: bool | None = None`, where `None` means `STATUS_AWARE`, the
product's default. `method_name(method, status_aware)` returns the method's name with `+status` when
the step is on, and replaces the bare `METHOD` wherever a name is recorded: the scoring report's
first line and `retrieval_method` in answer run files. Older run files are still read.

`STATUS_AWARE` starts as `False`. Group 5 of the tasks sets it to `True` only if the rule passes.
`rfc-search` and `score_retrieval.py` take `--status-aware` and `--no-status-aware`
(`argparse.BooleanOptionalAction`), defaulting to `STATUS_AWARE`.

### 6. Stale exposure uses the index's status, not the golden set's labels

A `stale-trap` question is exposed when any of its first 5 results comes from an RFC that the index
records as obsolete, named or not. The labels list only the obsolete sections that match the question,
but any obsolete passage can mislead the model, so exposure counts them all. `rfc5246-replaced` names
RFC 5246, so it will most likely stay exposed: the measure counts what the model sees, not what the
rule intended.

### 7. The rule, fixed now

Measured with the default method, `vector`, on the rebuilt index, with the step on against the step
off. Status-aware ranking becomes the default only if all three hold with it on:

| Measure | Off (expected) | Pass if on |
|---|---|---|
| Stale exposure | 9/9 | at most 4/9 |
| Version-specific hit@5 | 7/8 | at least 6/8 |
| Overall hit@5 | 22/33 | at least 21/33 |

If the rebuilt index's scores with the step off differ from the expected column, the rule still
compares on against those thresholds, and the difference is reported. The run, with both settings
and hybrid with the step on for information, is committed under `eval/experiments/`. Hybrid with the
step on doesn't take part in the rule.

### 8. An answer run, without correctness

After the default is settled, one `llama3.2` answer run with the default ranking reports citations,
abstention and stale citations (4/9 at the last run), as `add-vector-search` did. Correctness is
measured at step 3's release baseline, as decided in `add-hybrid-search`.

## Risks / Trade-offs

- [A question names an obsolete RFC but wants the current answer, like `rfc5246-replaced`] → It
  stays exposed and is counted. Its expected section isn't in the first 20 today, so ranking can't
  fix it either way.
- [A version-specific question names a version, not an RFC] → `tls12-first-message` loses RFC 5246
  further down. It is already a miss at rank 6, so version-specific hit@5 doesn't change.
- [The best passage for a direct or multi-section question is in an obsolete RFC] → None is today.
  Overall hit@5 in the rule catches it.
- [Fewer than 5 current passages in the window] → Obsolete ones fill the remaining places, which is
  better than an empty slot.
- [The rebuild re-embeds every chunk] → It takes as long as the last `rfc-ingest`. The vectors don't
  change, so vector ranks stay those of `add-vector-search`.
- [Header layouts vary across 30 years of RFCs] → Tests cover a one-line list, a wrapped list, a
  list beside the author column, and `Updates:` next to it, using lines from corpus RFCs.

## Migration Plan

Run `rfc-ingest` after upgrading. Querying an older index raises `IndexUnavailableError` with that
instruction while `STATUS_AWARE` is on. With it off, an older index still works for retrieval, but
retrieval scoring needs the status to report stale exposure.
