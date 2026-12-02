# Proposal

## Why

Citation scoring shows which sections an answer cites, but not whether what it says is true. The
first scored run shows the two often disagree, in both directions. `http1-status-codes` cites the
right section and answers "Yes". `rfc8446-client-first-msg` answers correctly but cites the wrong
section. `rfc5246-replaced` blames POODLE, which its sources never mention. Step 3 changes chunk
size, and the choice of a cloud model comes before step 6. Both change what the model is given, and
neither can be judged on citations alone.

This is the fourth of step 2's changes. `score-answer-citations` scored citations and abstention and
saved each run. This change grades the answers in those saved runs. The v0.2.0 baseline report
comes next and records all three kinds of score.

## What Changes

- **Key facts:**
  - Each answerable golden question gets one to three key facts: short statements a correct answer
    makes.
  - Each fact names one of the question's expected sections and quotes the line that supports it.
  - Claude drafts the facts and the repository owner reviews them, as the labels were reviewed.
  - Out-of-corpus questions get none.
- **A judge for saved runs:** a new script, `scripts/judge_answers.py`, reads a run file that
  `score_answers.py` saved. For each fact of each answered question, it asks a judge model whether
  the answer states the fact, leaves it out, or contradicts it. It writes the verdicts, with the
  judge's one-sentence reasons, to a judged file next to the run.
- **Correctness outcomes:**
  - Each judged question is `correct` when every fact is stated, `partial` when some are,
    `incomplete` when none are, and `wrong` when any fact is contradicted.
  - Questions the model didn't answer are `not attempted` and aren't judged.
  - The report also gives fact totals: facts stated, missing and contradicted out of all judged.
- **Calibration against hand grades:**
  - The script writes a grading sheet for a run. The owner grades each fact by hand, and the sheet
    is committed with the run it grades.
  - The script compares a judged file with the sheet and reports agreement, a confusion table and
    each disagreement.
  - A judge passes when it agrees on at least 85% of facts and catches at least 80% of the facts the
    owner marked as contradicted.
  - This change chooses the default judge that way.
- **A stronger label check:** before any scoring, each key fact's quote must appear in its section's
  text in the index, as well as each section having a chunk.

## Capabilities

### New Capabilities

None. Judging and calibration belong to answer evaluation.

### Modified Capabilities

- `retrieval-evaluation`: the golden set gains key facts on answerable questions. The structure check
  covers them, and the label check confirms each fact's quote is in the index. Retrieval scoring
  ignores them otherwise.
- `answer-evaluation`: judges a saved run's answers against the key facts, reports correctness,
  writes a grading sheet, and compares a judge with hand grades.

## Impact

- **Code:**
  - `scripts/score_retrieval.py` loads and checks key facts.
  - New `scripts/judge_answers.py` and its tests.
  - `score_answers.py` is unchanged, except that it runs the stronger label check through the code
    it shares.
  - The library (`rfc_qa`) gains one read-only index function, `read_section_texts`, which the quote
    check needs. Nothing else in it changes.
- **Data:**
  - `eval/golden.toml` gains about 33 sets of key facts.
  - A new `eval/calibration/` folder holds the run used for calibration and its hand grades.
- **Running it:**
  - The judge runs locally through Ollama, like answer scoring, and never in CI. Its tests replace
    the model call.
  - Candidate judge models of roughly 12–14B (about 9 GB each) must be pulled. They fit next to
    llama3.2 on the 24 GB GPU.
- **Documentation:** `docs/evaluation.md` covers key facts, judging, and calibration. `README.md` and
  `CHANGELOG.md` are updated.
