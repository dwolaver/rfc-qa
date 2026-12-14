# Proposal

## Why

v0.5.0 is released, and finishes roadmap step 4: `embeddinggemma` retrieval, a hosted judge, Claude
Haiku 5.5 as the answer model and partial answers. It needs a baseline, so that step 5 and later
changes are compared with a fixed point, and so that step 4 is compared with the v0.4.0 rescore.

Three things the baselines spec doesn't cover yet stand in the way:

- **The answer model is hosted.** It has no digest, and its answers vary from run to run: about 10%
  of facts stated between two runs of the same setting. One run is one sample.
- **Correctness comes from a judge.** `mistral-large-4-0` passed calibration on `llama3.2`'s
  answers, but the audit before the release found it reads "the passages don't say X" as
  contradicting X in 1 to 5 facts a run.
- **The golden set changed after the rescore.** `revise-golden-set` changed two questions and three
  facts, so the rescore's totals don't match the set this baseline uses.

The judge's calls also cost money that nothing measures: judged files record no tokens, so a paid
batch's cost can't be stated before or after it runs.

## What Changes

- **Judge tokens:** judging records each fact's input and output tokens, as the judge reports them,
  in the judged file, and prints the run's totals.
- **A hand-check sheet:** `judge_answers sheet --contradicted JUDGED` writes a sheet with an entry
  only for each fact that judged file graded `contradicted`, for the owner to check by hand.
- **A comparison script:** `scripts/compare_baselines.py` reports a baseline's runs, each run's
  totals and their medians, from the judge and with the hand check applied. It compares them with
  the previous baseline's hand grades on the questions and facts both golden sets share.
- **The baseline runs:** retrieval scores once and three Haiku answer runs, from a clean worktree at
  the `v0.5.0` tag, each judged by `mistral-large-4-0`, with the files committed in
  `eval/baselines/v0.5.0/`.
- **The hand check:** the owner grades every fact the judge graded `contradicted` in the three runs.
- **The baseline report:** a "v0.5.0" section in `docs/baselines.md`, above the v0.4.0 rescore,
  with the judge's figures and the hand-checked figures, the comparison with the rescore on the
  shared questions and facts, and what a rerun needs, including its keys and cost.
- **Documentation:** `docs/evaluation.md` describes token recording, the hand-check sheet and the
  comparison script. `docs/roadmap.md` marks step 4's last change complete. `CHANGELOG.md` and
  `ARCHITECTURE.md` are updated.

Out of scope:

- Changing the judge, its prompt or its calibration.
- Changing the answer model, the prompt or retrieval.
- Rescoring v0.4.0 again.
- Fixing the judge bias the audit found. The hand check measures it, and the section reports it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `evaluation-baselines`:
  - A baseline records a hosted answer model by its provider, reported version and settings, in
    place of a digest. It runs the model three times and reports each figure's median.
  - Its correctness can come from a calibrated hosted judge, named by its version, with the owner's
    hand check of every `contradicted` verdict, reporting both.
  - When the golden set changed since the previous baseline, the comparison covers only the questions
    and facts both sets share, worked out again on both sides by a committed script.
  - The section says what a rerun needs: keys, cost and run-to-run variation.
- `answer-evaluation`:
  - A judged file records each fact's input and output tokens, and judging prints their totals.
  - A grading sheet can hold only the facts a judged file graded `contradicted`.

## Impact

- **Code:** `scripts/judge_answers.py` and `scripts/hosted_judge.py` read and record the judge's
  token counts, and `sheet` gains `--contradicted`. `scripts/compare_baselines.py` is new, with
  tests. `src/` doesn't change.
- **Data:**
  - In `eval/baselines/v0.5.0/`: three run files, their judged files, the owner's hand-check
    sheets, the retrieval output and the comparison script's output.
  - In `eval/baselines/v0.4.0/`: the rescore's retrieval table, copied from `docs/baselines.md`.
  - The recorded paths name no home directory.
- **Docs:** `docs/baselines.md`, `docs/evaluation.md`, `docs/roadmap.md`, `CHANGELOG.md` and
  `ARCHITECTURE.md`.
- **Paid calls:** three Haiku runs and three judge runs of about 245 calls each. Each batch needs
  the owner's approval at the time, with an estimate that covers the judge. CI makes no paid call.
- **Keys:** `ANTHROPIC_API_KEY` for the answer runs and `MISTRAL_API_KEY` for judging.
- **Owner's time:** hand-checking every `contradicted` verdict: 4 to 7 facts a run in change 9's
  runs with the same prompt, so about 15 to 20 for the three runs.
