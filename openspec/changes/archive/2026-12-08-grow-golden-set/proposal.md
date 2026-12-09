# Proposal

## Why

Step 4 measures every later change on the golden set, and at 40 questions a difference of one or
two is noise: about 8 questions of each kind, and 7 out-of-corpus questions, too few to measure
abstention. The format now holds what the larger set needs (#46): up to five one-claim facts and
the `partial` kind. This change writes the questions.

## What Changes

- **60 new questions, for 100 in all,** so that a count of questions reads as a percentage. The
  targets by kind:

  | Kind | Now | Target | New |
  | --- | --- | --- | --- |
  | `direct` | 8 | 16 | 8 |
  | `multi-section` | 8 | 16 | 8 |
  | `stale-trap` | 9 | 16 | 7 |
  | `version-specific` | 8 | 16 | 8 |
  | `partial` | 0 | 16 | 16 |
  | `out-of-corpus` | 7 | 20 | 13 |

  The repository owner writes each question, and it is reviewed before it goes in. New questions
  cover RFCs the set doesn't use yet, such as caching, HTTP/3, congestion control, DTLS and X.509.
  Out-of-corpus questions mix far topics, near ones and how-to questions.
- **`rfc5246-replaced` is reworded** to "Why was TLS 1.2 replaced?", so that it names the version
  rather than the RFC and status-aware ranking doesn't exempt it.
- **Four disputed facts are split** into one-claim facts: `tcp-three-way-handshake` fact 1,
  `http-problem-details-format` fact 3, `websocket-open-close` fact 1 and `cookies-management` fact
  3. These caused the disputed grades in the v0.4.0 baseline. A re-check of every fact also splits
  or trims the others that state more than one claim or carry a qualifier a grader could fail on.
- **Docs** state the new counts where they give them.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The golden set's format and checks are unchanged; this change only adds and revises questions.
The change sets `skip_specs: true`.

## Impact

- **Data:** `eval/golden.toml`, from 40 questions and 88 key facts to 100 questions and at most 300
  facts, the owner's grading budget for a baseline.
- **Docs:** `ARCHITECTURE.md` (the golden set's counts), `docs/evaluation.md` (the length of a run)
  and `CHANGELOG.md`.
- **Scores:** every score on the golden set changes meaning. Baselines recorded on the 40-question
  set stay as recorded. The calibration sheet and the v0.4.0 grades keep matching every fact this
  change doesn't revise; the split and trimmed facts and the reworded question need grading
  again: 34 new or reworded facts in 15 of the original questions.
- **Out of scope:** rescoring v0.4.0 on the new set. A follow-up change does it, with a new
  `evaluation-baselines` requirement for a rescored release, run from a later commit whose package
  code matches the release tag.
- **Code and dependencies:** none.
