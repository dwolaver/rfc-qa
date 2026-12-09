# Proposal

## Why

The golden set has grown from 40 questions to 100, with a new `partial` kind and split or trimmed
facts, so the v0.4.0 baseline's scores can't be compared with anything measured on the new set. The
rest of roadmap step 4 (the embeddings comparison, the cloud model, abstention) is measured on the
new set, and needs a starting point on it. This change rescores v0.4.0 on the new set, which
finishes step 4's first change.

The package code hasn't changed since the `v0.4.0` tag, so the rescore measures the same system. But
it can't run at the tag, as the spec requires today: the tag's scoring scripts can't read the new
set's format (partial questions, gaps, five facts), which came after the release. It runs instead
from the commit that merged the new set, whose `src/` is the tag's.

## What Changes

- **The rescore run:** an answer run and retrieval scores of the 100-question set, from a clean
  worktree of `main` at the merge of the new set (`d834f70`), with the default retrieval
  (`vector+status`) and `llama3.2`. The run file is committed in `eval/baselines/v0.4.0/`, beside
  the original run.
- **The grading sheet:** made with `sheet --from` the v0.4.0 sheet, so the verdicts of facts whose
  wording and answer are unchanged carry over, and graded by hand by the repository owner. At least
  211 of the 274 graded facts need grading: 63 facts keep their wording from the v0.4.0 sheet, and
  they carry over only where the answer is the same, word for word.
- **The baseline report:** a "v0.4.0, rescored on 100 questions" section in `docs/baselines.md`,
  above the v0.4.0 section, which stays unchanged. It records what the other sections record, with
  the partial kind and its gap facts by kind, and names the commit it ran on and the tag whose code
  it measures. It has no comparison table: it says its scores aren't comparable with the v0.4.0
  section's, because the golden set differs. The next baseline compares with it.
- **Run lengths:** `docs/evaluation.md` gives the measured time of the 100-question answer run, in
  place of the scaled estimate, and drops the judge's estimated run length, which was never
  measured.
- **Documentation:** `docs/roadmap.md` marks step 4's first change complete, and `CHANGELOG.md` gets
  an entry.

Out of scope: any change to the code, the golden set or the model; grading with a judge; and
measuring a judge's run length.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `evaluation-baselines`: a release can be rescored when the golden set changes, from a later commit
  whose package code is the tag's. A rescored baseline says its scores aren't comparable with the
  earlier section's, instead of comparing totals, and the next baseline compares with it.

## Impact

- **Code:** none. `src/` is unchanged since `v0.4.0`, and the scripts already score and grade the new
  format.
- **Data:** a new run file and grading sheet in `eval/baselines/v0.4.0/`. Their recorded paths name
  no home directory.
- **Docs:** `docs/baselines.md`, `docs/evaluation.md`, `docs/roadmap.md` and `CHANGELOG.md`.
- **Dependencies:** none. The run needs Ollama with `llama3.2` (`a80c4f17acd5`) and
  `nomic-embed-text` (`0a109f422b47`) locally, and the index the v0.4.0 baseline used, or one built
  the same way. CI doesn't run it.
- **Owner's time:** grading at least 211 facts by hand, within the 300-fact budget per baseline.
