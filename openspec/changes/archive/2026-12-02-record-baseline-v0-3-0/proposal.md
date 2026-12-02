# Proposal

## Why

Step 3 of the roadmap is about to change retrieval, and later steps change the chunk size and the
model. Each needs a fixed starting point to compare with, and none has been recorded. This is the
last of step 2's changes. The golden set, retrieval scoring, answer scoring and the judge are done.
This change runs them on the v0.3.0 release, which shipped all of that, and commits the results as
the v0.3.0 baseline.

Answer correctness was meant to come from a judge model labeled as unvalidated, because no local
judge passed calibration. A better source turned up. A fresh run on `1816e7e`, with a clean working
tree, gave the same answers, citations and outcomes as the calibration run, for all 40 questions,
because generation runs at temperature 0. Between `1816e7e` and the `v0.3.0` tag, only the
version, the changelog, the install line and `ARCHITECTURE.md` changed. So the owner's 78 hand grades are an exact correctness
score for this code. The repository owner chose to report correctness from them. No judge scores
appear in the baseline.

The baseline is named for v0.3.0, not v0.2.0, because it can only run on v0.3.0. v0.2.0 has no
golden set or scoring scripts, and answer scoring needs `QueryResponse.answer_rejected`, which came
after v0.2.0. Running on the tag means `git checkout v0.3.0` reproduces it. Search, prompts and
generation are the same in both releases, so the baseline also describes the system before step 3.

## What Changes

- **Correctness from hand grades:** `scripts/judge_answers.py` gains a `grades` command. It reads a
  grading sheet and a run file, and prints the same correctness report that `judge` prints, from the
  hand grades instead of a judge.
  - It accepts a run other than the one graded only when every graded answer is the same, word for
    word.
  - It refuses a sheet that doesn't cover every key fact of every answered question.
  - It refuses a sheet whose facts no longer match the golden set.
  - It needs no Ollama.
- **The baseline run:** a run file from a clean checkout of the `v0.3.0` tag, committed in
  `eval/baselines/v0.3.0/`.
- **The baseline report:** a new document, `docs/baselines.md`, with a section for v0.3.0. It
  records:
  - what was measured: the commit, the model and its digest, the index's build settings, the golden
    set and its hash, and the number of passages per query;
  - the three kinds of score: retrieval, citations and abstention, and correctness from the hand
    grades;
  - what the scores show.

  Later baselines are added to the same document, newest first.
- **Documentation:**
  - `docs/evaluation.md` describes `grades` and links to the baselines.
  - The README links to the new document, and its roadmap shows step 2 as complete, as does
    `docs/roadmap.md`.
  - `CHANGELOG.md` gets an entry.

Out of scope: a judge for future correctness scores, any change to search, prompts or the model,
and a release. The baseline describes the released v0.3.0, so no version number changes.

## Capabilities

### New Capabilities

- `evaluation-baselines`: committed baselines of the evaluation scores, so that later changes can be
  compared with them. Covers what a baseline records, where its run is kept, and where correctness
  comes from.

### Modified Capabilities

- `answer-evaluation`: adds reporting answer correctness from hand grades, with the checks that keep
  those grades matched to the answers they grade.

## Impact

- **Code:** `scripts/judge_answers.py` (the new `grades` command) and its tests. The package in
  `src/` is unchanged.
- **Data:** a new `eval/baselines/v0.3.0/` with the baseline run file. Its recorded paths name no
  home directory.
- **Docs:** new `docs/baselines.md`; updates to `docs/evaluation.md`, `docs/roadmap.md`, `README.md`
  and `CHANGELOG.md`. The documentation test requires the README to link to the new document.
- **Dependencies:** none. Producing the baseline needs Ollama and llama3.2 (`a80c4f17acd5`) locally;
  CI doesn't run it.
