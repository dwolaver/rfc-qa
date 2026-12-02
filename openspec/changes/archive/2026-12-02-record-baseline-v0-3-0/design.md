# Design

## Context

See proposal.md for why this change is needed, and why correctness comes from hand grades.

- `scripts/judge_answers.py` already has the pieces for a correctness report:
  - `select_questions` picks a run's answerable questions;
  - `question_outcome` turns verdicts into an outcome;
  - `summarize`, `format_header`, `format_row` and `format_totals` print the report.

  Today only `judge` feeds them, with a judge model's verdicts.
- A grading sheet's `[[grade]]` entries carry the question ID, the fact's position, the answer text,
  the fact's wording and the verdict. `compare` already checks entries against the golden set's
  current wording.
- The hand grades in `eval/calibration/` cover 78 facts. These are every key fact of the 29
  answerable questions that the calibration run answered. The other 4 answerable questions
  abstained.
- Answer scoring writes run files with a timestamped name, to `eval-runs/` in the data directory
  unless `--output` names another file. The header records the commit and whether the working tree
  had changes.

## Goals / Non-Goals

**Goals:**

- Get the baseline's correctness numbers from the same code that prints a judge's report, so the
  two can be compared when a judge passes later.
- Make the baseline reproducible from what the report records.

**Non-Goals:**

- Adding judge scores to this baseline, even labeled as unvalidated.
- Checking key-fact quotes against the index in `grades`. Hand grades don't depend on the index, and
  `score_answers.py` already checks the quotes when it makes the run.

## Decisions

### A `grades` command in `judge_answers.py`, not a new script

`python -m scripts.judge_answers grades SHEET RUN [--golden PATH]`. The arguments are in the same
order as `compare`'s, sheet first. It builds the same per-question results as `judge` does, from the
sheet's verdicts, with no reasons. Then it prints the same table and totals.

The heading names the run and the sheet instead of a judge model. The command needs no Ollama, no
index and no configuration. It writes nothing, because the sheet and the run are already committed.

Alternatives considered:
- **A separate script.** It would duplicate the run reading, question selection and report
  formatting that already live in `judge_answers.py`.
- **Working the numbers out by hand for the report.** That's error-prone, and it leaves later
  baselines with no command to repeat.

### Match grades to a run by answer text, not by the run's hash

`compare` requires the sheet's `run_sha256` to equal the judged file's. That's right there, because
a judged file is always made from one run file. The baseline run is a different file from the graded
run: different start time, commit and timings, but the same answers. Each sheet entry already holds
the answer it graded.

So `grades` accepts any run in which each answered, judged question's answer equals, character for
character, the answer in that question's sheet entries. When the hash matches, it says so. When it
doesn't but every answer matches, it says the answers match the graded run's. Any difference is
reported by question ID, and nothing else is printed.

Alternatives considered:
- **Requiring the same hash.** The baseline would then have to be the calibration run. That run was
  made on an earlier commit with a changed working tree, so it isn't a clean baseline.
- **Making a new sheet for the baseline run and copying the grades across.** That's a second graded
  file that says the same thing, and a by-hand step that could go wrong.

### Every judged fact must be graded

`grades` refuses a sheet unless every key fact of every answered, non-`out-of-corpus` question has
an entry, with the fact's current wording and a valid verdict. It also refuses entries for a
question the run didn't answer. A report on part of a run would give shares that look complete but
aren't. Questions that weren't answered are `not attempted`, as in `judge`'s report.

### One document for all baselines, and runs under `eval/baselines/`

- **`docs/baselines.md`** holds a section per baseline, newest first. The documentation spec puts
  one topic in one document in `docs/` and has the README link to each. One growing document keeps
  that list short, and puts baselines side by side for comparison.
- **`eval/baselines/v0.3.0/`** holds the baseline run, beside the golden set and the calibration
  files it depends on. The hand grades stay in `eval/calibration/`, and the report names them there,
  so they aren't copied.

The report gives each kind of score's totals in its text, and each script's full output in a
collapsed block. The text says what the scores show: retrieval causes most misses, out-of-corpus
questions are rarely declined, and few answers state every key fact.

### Make the run from a clean worktree of the release tag

The baseline run must be on the `v0.3.0` tag (`7834c2a`) and record `working_tree_changed: false`,
and this branch has uncommitted planning files. So make the run in a `git worktree` checked out at
the tag, with
`PYTHONPATH=<worktree>/src`. That way the worktree's own package is imported, rather than the
editable install in the main checkout, and `--output` points into this branch's
`eval/baselines/v0.3.0/`. Retrieval scoring runs in the same worktree.

The clean run made at `1816e7e` while planning isn't reused, because it doesn't record the tag's
commit. It is still the evidence that the hand grades apply: `grades` checks the new run's answers
against them anyway.

## Risks / Trade-offs

- **[Risk] Ollama or llama3.2 gives different answers on the day the run is made**, so the hand
  grades no longer apply. → `grades` refuses and names the questions that changed. The baseline
  would then need those answers graded again before the baseline can be recorded.
- **[Risk] One person's grades are the only correctness measure.** → The report says the grades are
  the owner's, links to the grading rules in the sheet, and keeps the full comparison of each
  candidate judge in `docs/evaluation.md`.
- **[Trade-off] A later baseline whose answers change can't use these grades.** → It needs new hand
  grades of the changed answers, or a judge that passes calibration. The report says so.
- **[Risk] The index isn't committed, so a rerun could use a different one.** → The report records
  the index's build settings and the commit, which pins `corpus.toml`. A rebuild from the same
  commit gives the same index.
