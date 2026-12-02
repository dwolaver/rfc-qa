# Tasks

## 1. Key facts in the golden set

- [x] 1.1 On the branch `score-answer-correctness`, teach `scripts/score_retrieval.py` to load `key_facts`:
  - **Shape:** each fact has `fact`, `rfc`, `section` and `quote`, held on `Question` as a tuple of key facts, empty by default.
  - **Rejected with an error naming the question:** unknown keys, an empty statement or quote, a fact on an `out-of-corpus` question, and a fact whose section isn't one of its question's expected sections.
  - **Retrieval scores:** unchanged.
  - **Tests:** each scenario in the `retrieval-evaluation` delta, with small golden files.
  - Verify with `pytest tests/scripts/`
- [x] 1.2 Add the key-fact quote check to the shared label check:
  - **The check:** each fact's quote, with whitespace collapsed, must appear in the collapsed text of some chunk of its section.
  - **On failure:** `score_retrieval.py` and `score_answers.py` report each failing fact with its question, score nothing, and exit 1.
  - **Tests:** a quote across a line break passes, a quote absent from its section fails, and both scripts stop with status 1.
  - Verify with `pytest tests/scripts/`
- [x] 1.3 Extend the structure test of `eval/golden.toml`: every answerable question lists one to three key facts. Verify with `pytest tests/scripts/` (it fails until 2.1 is done)

## 2. Drafting and reviewing the key facts

- [x] 2.1 Draft one to three key facts for each of the 33 answerable questions in `eval/golden.toml`:
  - **Source:** read from the expected sections' text in the index, not from memory.
  - **Wording:** each fact is a statement a correct answer must make, worded so that leaving it out and contradicting it are both clear.
  - **Quotes:** each quote is copied from one line of the fact's section.
  - **Version-specific questions:** facts describe the old version.
  - Verify with `python -m scripts.score_retrieval`, which runs the quote check and must give the same scores as before, and with `pytest tests/scripts/`
- [x] 2.2 Pause for the repository owner to review every key fact: the statement, its section and its quote. Make their corrections, and repeat the verification from 2.1

## 3. Judging a run

- [x] 3.1 Create `scripts/judge_answers.py` with the verdict and outcome rules as functions:
  - **Parsing a reply:** `stated`, `missing`, `contradicted` with a non-empty reason, or `judge-error`.
  - **Which questions are judged:** only answerable questions whose citation outcome is `correct` or `wrong-cite`. The others are `not attempted`, and `out-of-corpus` is left out.
  - **Question outcomes:** `wrong`, `judge-error`, `correct`, `partial` and `incomplete`, in that order of precedence.
  - **Totals:** outcome shares overall and by kind, leaving out `judge-error` questions, plus fact totals.
  - **Report:** the per-question table, then the totals.
  - **Tests:** each scenario in the `answer-evaluation` delta for verdicts, outcomes and the report.
  - Verify with `pytest tests/scripts/test_judge_answers.py`
- [x] 3.2 Add the judge call:
  - **The call:** one `/api/chat` request per fact, with the system prompt from the design and a user message holding the question, answer, fact and quote, using `format` set to the verdict schema, temperature 0 and a small `num_predict`.
  - **Configuration:** read the Ollama address and timeout from the query configuration.
  - **Errors:** a connection failure or a missing model raises an error that stops the run.
  - **Network access:** goes through one function that tests replace.
  - **Tests:**
    - the request body;
    - each reply form, including invalid JSON, an unknown verdict and an empty reason;
    - a timeout;
    - a 404 for a missing model.
  - Verify with `pytest tests/scripts/test_judge_answers.py`
- [x] 3.3 Add the `judge` subcommand, run as `python -m scripts.judge_answers judge RUN`:
  - **Flags:** `--judge-model`, `--output`, `--golden`, `--data-dir`, `--config-dir` and `-v`.
  - **Before judging:** load the golden set, run the label check, read the run file's first line, and look up the judge model's digest.
  - **The judged file:** has the header fields from the design, including the golden set's SHA-256, and one line per question, written and flushed as it finishes. Its default path is next to the run, `<run stem>.judged-<model>.jsonl`.
  - **Question IDs not in the golden set:** reported and skipped.
  - **Exit status:**
    - 1 when the judge is unavailable at the start, with no call made;
    - 1 when it becomes unavailable partway, keeping the earlier lines;
    - 0 otherwise.
  - **Tests:** use a hand-written run file and a small index, with the judge call and the model list replaced.
  - Verify with `pytest tests/scripts/test_judge_answers.py`

## 4. Calibration

- [x] 4.1 Add the `sheet` subcommand:
  - **Contents:** a TOML grading sheet naming its run file, with one `[[grade]]` entry per fact that `judge` would judge. Each entry holds the question ID, the fact position, the question, answer and fact text, and `verdict = ""`.
  - **Tests:**
    - the entries for a run that mixes answered, abstained and `out-of-corpus` questions;
    - that the sheet parses as TOML with the answer text intact, including quotes and line breaks.
  - Verify with `pytest tests/scripts/test_judge_answers.py`
- [x] 4.2 Add the `compare` subcommand:
  - **Refuses with status 1:**
    - a sheet and judged file for different runs;
    - an ungraded or misspelled verdict;
    - a sheet entry whose fact text no longer matches the golden set.
  - **Report:** agreement out of all facts, the verdict table with a judge-error row, contradiction recall as a rate and a count, each disagreement with the judge's reason, and pass or fail against the fixed bar (85% agreement, 80% recall). Recall with no graded contradictions is not measurable and fails.
  - **Exit status:** 0 after a comparison, whether the judge passes or not.
  - **Tests:** each `compare` scenario in the `answer-evaluation` delta, including both bar scenarios.
  - Verify with `pytest tests/scripts/test_judge_answers.py` and `pre-commit run --all-files`
- [x] 4.3 Copy the first run, `answers-20261128T144235Z.jsonl`, into `eval/calibration/`, and write its grading sheet beside it with `sheet`. Verify that the sheet has one entry per judged fact
- [x] 4.4 Pause for the repository owner to grade every entry in the sheet. Verify with `compare`'s check for ungraded entries, run against any judged file of that run

## 5. Choosing the judge

- [x] 5.1 After asking the repository owner, pull `qwen2.5:14b` and `gemma3:12b`. Judge the calibration run with each and compare each with the hand grades. Verify that both judged files have every fact and record their judge digest
- [x] 5.2 If neither passes, after asking the repository owner, pull one larger candidate that fits in 24 GB (such as `gemma3:27b`) and compare it the same way. If none passes:
  - leave the script with no default, so `--judge-model` is required;
  - record in `docs/evaluation.md` that no judge has passed yet.
  - **Outcome:** `gemma3:27b` failed too, so no judge has passed. The candidate models were removed afterwards.
- [x] 5.3 If a judge passed, set the default judge to the passing judge with the best agreement, and record its name, digest, agreement, contradiction recall and the date in `docs/evaluation.md`. None passed, so instead:
  - `DEFAULT_JUDGE` stays `None`, and `judge` without `--judge-model` exits with status 1.
  - `docs/evaluation.md` records each candidate's digest, agreement and contradiction recall, and the date.
  - Keep each candidate's comparison for the pull request description.

## 6. Documentation

- [x] 6.1 Add to `docs/evaluation.md`:
  - **Key facts:** the field, how to write one, and that every fact needs a quote from an expected section.
  - **The judge:**
    - that it needs Ollama and the judge model and isn't run in CI;
    - the three subcommands, their flags and where files go;
    - each verdict and outcome;
    - that `correct` here means every key fact stated, unlike citation scoring's `correct`.
  - **Calibration:**
    - the grading sheet;
    - the bar;
    - when to calibrate again: a new judge, a new judge digest, or changed key facts.
  - Verify that each documented command runs as written, and that `pytest tests/test_docs.py` passes
- [x] 6.2 Update the Evaluation row in `README.md` to include judging answers against key facts. Verify with `pytest tests/test_docs.py`
- [x] 6.3 Add an entry under `[Unreleased]` in `CHANGELOG.md`, under Added:
  - key facts for each answerable golden question;
  - a script that grades a saved run's answers against them with a local judge model, reports answers as correct, partial, incomplete or wrong, and compares the judge with hand grades;
  - the committed calibration run and its hand grades.

  Under Changed: the label check now also confirms each key fact's quote is in the index. Verify with `pytest tests/test_docs.py`

## 7. Integration

- [x] 7.1 Run `pytest`, with and without `RFC_QA_INSTALL_TESTS=1`, and `pre-commit run --all-files`. Verify that all pass, and that the built wheel contains no file from `eval/` or `scripts/`

## Workflow follow-up

- Open a pull request from `score-answer-correctness`, with the judge's report and both comparisons from 5.3 in its description. The `test`, `quality` and `secrets` checks must pass, and `archive-check` is expected to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are made on this branch, in the active change, before the archive, and the checks must pass again.
- Archive the change on this branch as the last step, which updates the `retrieval-evaluation` and `answer-evaluation` specs and makes the change complete.
- The repository owner merges once CI still passes, so that the code, spec and archive land as one commit on `main`.
