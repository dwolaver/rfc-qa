# Design

## Context

See [proposal.md](proposal.md) for why. What shapes the approach:

- `scripts/score_answers.py` already records each hosted answer's tokens, and every run file records
  `retrieval_rank`, the citation outcome, `cited_expected` and `stale_citation` for each question. It
  doesn't record the trap or the stale exposure: only `score_retrieval`'s printed table has them.
- `scripts/judge_answers.py` writes a judged file whose first line records the commit, whether the
  working tree changed, the run's SHA-256 and the golden set's. Its fact entries hold the statement,
  verdict and reason only. `hosted_judge.chat` returns the reply's content and reported model, and
  `_read_reply` ignores `usage`. The Ollama path ignores `prompt_eval_count` and `eval_count`.
- A grading sheet is TOML with `run`, `run_sha256` and `[[grade]]` entries. `sheet --question` writes
  a limited sheet with a `questions` list in its header, which `grades` and `compare` refuse through
  `limited_sheet_error`.
- The v0.4.0 rescore's run file records the commit `d834f70` and the golden set's path, not its
  SHA-256. Its hand grades are `answers-20261209T013830Z.grades.toml`. Its per-question retrieval
  table exists only in the rescore section's full output in `docs/baselines.md`.
- Pull requests are squash-merged, so a branch commit isn't in `main`'s history after the merge. The
  calibration judged files already record branch commits, such as `c256b78`, which the pull request
  on GitHub still holds.
- `git diff v0.5.0 HEAD -- src` is empty, and this change doesn't touch `src/`.

## Goals / Non-Goals

**Goals:**

- Every figure the v0.5.0 section reports comes out of one committed command over committed files.
- The cost of the judge's calls is known from recorded tokens, for this baseline and every later run.
- The owner's hand check costs about 15 to 20 grades, not a full sheet of about 245 facts a run.

**Non-Goals:**

- A general baseline framework. `compare_baselines.py` handles a hosted baseline beside one earlier
  baseline with hand grades, which is what v0.5.0 needs.
- Recording tokens for `check_hosted_judge`'s single check call. It is one call a run and isn't
  in the judged file.
- Turning the recorded tokens into money inside the scripts. Prices change, so the section works the
  cost out at the day's list prices.

## Decisions

### 1. Record tokens on each fact verdict

`hosted_judge.chat` returns a small result with the content, the reported model and the input and
output tokens from the reply's `usage` (`prompt_tokens` and `completion_tokens`, the
OpenAI-compatible names Mistral uses). The Ollama path reads `prompt_eval_count` and `eval_count`.
`FactVerdict` gains `input_tokens` and `output_tokens`, null by default, so `question_record` writes
them through `dataclasses.asdict` with no new code. `read_judged` reads them when present and leaves
them null for older judged files. After `format_totals`, judging prints the input and output totals
and how many facts reported none.

- *Per question instead of per fact:* rejected. Per fact keeps one call's figures together, and a
  question total is a sum anyway.
- *A separate token file:* rejected. It could drift from the judged file it describes.

### 2. The hand-check sheet is a limited grading sheet

`sheet RUN --contradicted JUDGED` selects the `(question, fact position)` pairs the judged file graded
`contradicted` and passes them to the existing `format_sheet`, so the owner fills in the same format
with the same header. The sheet's header adds `contradicted_in` (the judged file's recorded path) and
`judged_sha256`. `limited_sheet_error` refuses a sheet that has either `questions` or
`contradicted_in`. The judged file must record the run's SHA-256. With nothing contradicted, no sheet
is written, so the folder holds a sheet only for a run that needs one.

The check covers gap facts graded `contradicted` too. For a gap, `contradicted` means the answer
answered the part no RFC answers. That changes a question's outcome as much as a contradicted key
fact, and the judge's reasons can be just as wrong.

- *A full sheet for each run:* rejected: about 245 entries a run against 4 to 7 contradicted facts.
- *Checking `missing` verdicts as well:* rejected. The audit found the bias in `contradicted`
  verdicts. Calibration measured the rest.
- *A new file format:* rejected. The grading code and the owner both know this one.

### 3. A comparison script over committed files

`scripts/compare_baselines.py` takes:

- the v0.5.0 judged files. Each names its run file, which is read from the same folder.
- the hand-check sheets, matched to their judged file by `judged_sha256`. A judged file with
  contradicted facts and no matching sheet stops the hand-checked figures, as the spec says.
- the v0.5.0 retrieval output, `eval/baselines/v0.5.0/retrieval.txt`, which `score_retrieval`'s
  printed table was saved to.
- the previous baseline's grading sheet, which names its run file, and its retrieval output.

Each golden set is read with `git show <commit>:<path>` at the commit and path its run file records,
so neither golden set has to be copied. Run files don't record the golden set's SHA-256, but judged
files do, so the script checks that every judged file's `golden_sha256` is that of the golden set its
run records. The previous baseline's side has no judged file, and its sheet's grades are matched by
fact wording.

The script prints:

- each run's totals and the median of the three, from the judge and with the hand check;
- how many verdicts the hand check changed;
- the comparison on the common part.

The common part is the questions whose question, kind and labels match in both golden sets, and
within them the facts whose wording matches, gaps included. The script lists the questions and facts
it left out. Retrieval measures (hit@1, hit@5, MRR) come from `retrieval_rank`. The script checks
that all three runs and the retrieval output agree on each question's rank, and stops if they don't.
The citation measures and out-of-corpus declines come from the run files' recorded outcomes. A
question's correctness outcome is worked out again from its common facts' verdicts with
`question_outcome`, so a removed fact can't leave an outcome behind. The trap rate and stale
exposure come from the retrieval outputs' `trap` and `exposed` columns.

The v0.4.0 retrieval output is copied verbatim from the rescore section's full output into
`eval/baselines/v0.4.0/answers-20261209T013830Z.retrieval.txt`. A test checks that it still matches
that block of `docs/baselines.md`, so the two can't drift.

- *Parsing `docs/baselines.md` directly:* rejected. The v0.5.0 section is written from the script's
  output, so the script would read a section that doesn't exist yet. Parsing prose is also fragile.
- *Working the comparison out by hand in the section:* rejected by the spec. A figure should be
  checkable by running one command.
- *Extending `compare_answer_models.py`:* rejected. It compares candidates on one golden set, with a
  sign test and a cost tie-break. None of that applies here, and the golden-set diff doesn't apply
  there.

### 4. Answer runs at the tag, judge runs from a pushed branch commit

The three answer runs and the retrieval scoring are made in a clean worktree at `v0.5.0`, so their
headers record the tag's commit. The tag's `score_answers` already records Haiku's tokens.

The judge runs need this change's token recording, which the tag doesn't have. They are made in a
second clean worktree at a commit on this branch that holds the finished, reviewed judging code,
pushed before the first judge run. The judged files record that commit. Before archiving, a task
confirms that `git diff <judging commit> HEAD -- scripts/judge_answers.py scripts/hosted_judge.py` is
empty, so the merged code judges the same way. The section names the pull request that holds the
commit, and its rerun notes say to judge from any `main` checkout that has the section.

- *merge-before-archive, with the code merged first and the runs in a second pull request:* rejected.
  It doubles the owner's review and merge work, and the config allows it only for work that can only
  happen after a merge. A pushed branch commit is a clean, recorded commit, as the calibration
  runs used.
- *Judging at the tag without token recording:* rejected. The cost of the judge's calls would stay
  unknown.
- *A separate change for token recording:* rejected. The owner asked for it in this change.

### 5. Three runs, medians, retrieval once

Retrieval is deterministic for a given index and embedding model, so it is scored once and the three
runs' `retrieval_rank` is checked against it (decision 3). Each answer and correctness figure is the
median of three, and each run's totals are listed, so the spread is visible. Three runs is the least
that gives a median. Haiku's run-to-run variation, about 10% of facts stated, is the reason for more
than one. The comparison with v0.4.0 uses the median.

- *Five runs:* rejected for now. It costs two more paid batches and two more hand checks. The
  section reports the spread, so a later baseline can choose more if three turn out too noisy.

### 6. Paid batches and their cost

There are two batches, each approved by the owner at the time:

- **Batch 1:** the three Haiku runs, then the first judge run. Its recorded tokens give a measured
  cost a run for both models.
- **Batch 2:** the other two judge runs, approved with batch 1's measured cost.

The estimate for batch 1 covers both models. Haiku costs about $0.034 a run: change 9's
`candidate-3` recorded 259,294 input and 15,366 output tokens, at $0.10 and $0.50 per million. The
judge makes about 245 calls a run, each holding the question, the answer and one fact, but no judge
call has recorded its tokens yet. Before batch 1, `count_tokens`-style counts of a few judge
prompts and Mistral's list price on the run day give the estimate. Batch 1's first judge run
then replaces it with measured tokens. The section's cost comes from the recorded tokens at the list prices on the run day, with
where those prices came from.

### 7. Section layout

`## v0.5.0` goes above the v0.4.0 rescore, with the same subsections in the same order:

- "What was measured", with the two commits and a hosted model's fields;
- "Compared with the v0.4.0 rescore", listing what was left out;
- "Retrieval";
- "Citations and abstention";
- "Answer correctness", with the judge's and the hand-checked figures and the verdicts changed;
- "What the scores show";
- "Rerunning it", with keys by name, cost and variation;
- "Full output", with the retrieval table, one run's answer table and the script's output.

## Risks / Trade-offs

- [The hand check covers only `contradicted` verdicts, so a wrong `stated` or `missing` stays] →
  Calibration measured the judge against 259 hand-graded facts. The section says which verdicts were
  checked.
- [The v0.4.0 side's correctness is hand-graded. The v0.5.0 side's is judged, then hand-checked] →
  The section says so beside the comparison and gives both sets of v0.5.0 figures, so the size of
  the grading difference shows.
- [The judging commit isn't in `main`'s history after the squash merge] → The pull request keeps it on
  GitHub, and the diff check in decision 4 shows that `main`'s judging code is the same.
- [Retrieval ranks differ between runs, for example from GPU nondeterminism in the embeddings] → The
  script stops and names the questions. The section then reports ranks per run and doesn't claim one
  retrieval score.
- [Mistral reports another model version partway through the three judge runs] → Judging already
  warns when the default judge's version changes. The section names the version each judged file
  recorded, and a changed version is treated as uncalibrated, as the judging spec says.
- [The copied v0.4.0 retrieval output drifts from the docs] → A test compares the file with the docs
  block.
- [A run stops partway through, for example on a provider error] → The run is redone in full, inside
  the approved batch, and the stopped file isn't committed. A judge run keeps its saved questions and
  is redone in full the same way.
