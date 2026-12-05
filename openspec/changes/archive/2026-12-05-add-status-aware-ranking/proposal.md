# Proposal

## Why

Every `stale-trap` question sends the model at least one passage from an obsolete RFC: with vector
search, 9 of 9 do, and 29 of their 45 passages are obsolete. That matches the 4 of 9 stale citations
in the last answer run. The trap rate can't show it, because it counts a trap only when an obsolete
passage ranks above every expected one, and it is already 1/9. Step 3's fifth change ranks obsolete
RFCs below current ones, and measures that with a new score, stale exposure, under a rule fixed
before measuring.

## What Changes

- **Ingestion records which RFCs are obsolete.** It reads each RFC's `Obsoletes:` header, including
  its continuation lines, and stores in the index which corpus RFCs another corpus RFC obsoletes.
  `Updates:` doesn't count, because an updated RFC is still in force. An index built earlier is
  rejected, with a message to run `rfc-ingest` again.
- **Status-aware ranking, a step after any retrieval method.** Within the first 20 results, it moves
  every passage from an obsolete RFC below every passage from a current one, and keeps each group's
  order. An RFC that the question names, such as `RFC 8446` or `RFCs 7230 and 7231`, is never moved
  down. The step can be turned on or off, and a deeper retrieval still extends a shallower one.
- **Stale exposure, a new retrieval score:** the `stale-trap` questions with any obsolete passage in
  the first 5 results. It becomes the main measure of traps, with the trap rate still reported.
- **`rfc-search --status-aware` and `--no-status-aware`**, and the same flags for retrieval scoring,
  so that both can compare ranking with and without the step. The method's recorded name says when
  the step was on.
- **The rule, fixed before measuring:** status-aware ranking is turned on by default only if, with
  the default method, stale exposure is at most 4/9 (today 9/9), version-specific hit@5 at least 6/8
  (today 7/8), and overall hit@5 at least 21/33 (today 22/33). Otherwise it ships off by default, as
  an option.
- **An answer run** with the default ranking reports stale citations alongside citations and
  abstention. Answer correctness is still measured at step 3's release baseline.
- **The roadmap** marks step 3's change 5 complete and records its outcome.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rfc-ingestion`: ingestion reads each RFC's `Obsoletes:` header and records which corpus RFCs are
  obsolete in the index.
- `passage-retrieval`: status-aware ranking after any method, the exemption for named RFCs, turning
  it on or off, and rejecting an index without status.
- `retrieval-evaluation`: stale exposure, and scoring with status-aware ranking on or off.
- `project-packaging`: `rfc-search` turns status-aware ranking on or off.

## Impact

- **Code:**
  - `src/rfc_qa/ingestion/rfc_parser.py` and `ingest.py`
  - `src/rfc_qa/retrieval/keyword_index.py`, `retriever.py` and `search_command.py`
  - `scripts/score_retrieval.py`
- **Dependencies:** none.
- **Users:** the index must be rebuilt with `rfc-ingest`, which embeds every chunk again through
  Ollama. If the rule passes, queries stop sending obsolete passages unless the question names the
  RFC or there aren't five current ones in the first 20.
- **Evaluation:**
  - a committed comparison with the step on and off under `eval/experiments/`
  - an answer run with the default ranking
- **Documentation:**
  - `docs/usage.md` and `docs/evaluation.md`
  - `docs/roadmap.md`
  - `ARCHITECTURE.md`
  - `CHANGELOG.md`
