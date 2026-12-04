# Design

## Context

The project is developed on Python 3.14.4, the only interpreter installed here, and `pyproject.toml`
says `requires-python = ">=3.14"`. Several things follow from that one setting:

- ruff takes its target version from `requires-python`. With a 3.14 target, the formatter removed
  the parentheses from two multi-exception clauses: `scripts/score_answers.py` line 293 and
  `src/rfc_qa/ingestion/rfc_downloader.py` line 60.
- mypy sets no `python_version`, so it checks against the Python it runs on.
- CI's `test` and `quality` jobs both install 3.14.
- The README, `CONTRIBUTING.md` and `docs/usage.md` all say 3.14.

A search found no other API that 3.13 or 3.14 added, such as `copy.replace` or
`warnings.deprecated`. Some 3.14 behavior can't be found by searching, though. With deferred
annotations (PEP 649), an annotation that names a class defined later in the module isn't evaluated
at import on 3.14, but it is on 3.12.

## Goals / Non-Goals

**Goals:**

- Install and pass the whole test suite on 3.12 and 3.14.
- Make use of a newer feature fail the checks before it reaches CI, on the 3.14 used for
  development.

**Non-Goals:**

- **Testing 3.13 in CI.** The owner chose the oldest and newest versions only.
- **Supporting 3.11 or earlier.** The owner chose 3.12 as the minimum. 3.11 would also need its own
  CI run, and it reaches the end of its security support a year before 3.12.
- **Changing the pinned tool or dependency versions**, unless one doesn't install on 3.12.
- **A Docker image or other packaging.** That's roadmap step 5.

## Decisions

- **A CI matrix for `test` only:** `strategy.matrix.python-version: ["3.12", "3.14"]`, with
  `fail-fast: false` so that a failure on one version still shows the result on the other. GitHub
  names each run with its version, such as `test (3.12)`. The `quality` job stays a single run on
  3.14, since ruff and mypy judge against 3.12 there anyway.

- **The repository's "Default Branch Rules" ruleset names the checks it requires**: `test`,
  `quality`, `secrets` and `archive-check`. A matrix renames `test` to `test (3.12)` and
  `test (3.14)`, so the ruleset would wait forever for a `test` check that no longer reports. The
  owner updates the ruleset to require both, which the workflow follow-up says to do before merge. Keeping
  one check called `test`, with a summary job that depends on the matrix, was considered. It hides
  which version failed behind one more job, for a setting that changes once.

- **mypy gets `python_version = "3.12"`** in `[tool.mypy]`. mypy then reads typeshed's 3.12 stubs and
  reports names that 3.12 lacks, as the check in this change's scenario showed. It still runs on
  3.14.

- **ruff stays without a `target-version`.** It reads `>=3.12` from `requires-python`, as the
  earlier code-quality change decided. `ruff check` then reports the 3.14 form of the two `except`
  clauses as invalid syntax. `ruff format` leaves a file it can't parse alone, so the parentheses go
  back by hand.

- **3.12 is installed locally with `uv python install 3.12`**, into uv's own directory. A scratch
  virtual environment outside the repository installs `requirements-dev.txt` on it and runs the full
  suite, including the install tests. The project doesn't adopt uv: CI uses `actions/setup-python`,
  and contributors can use any 3.12.

- **Documentation names the range, not one version**: "Python 3.12 or later". `CONTRIBUTING.md`'s
  `python3.14 -m venv venv` becomes `python3 -m venv venv`, with a note that `python3` must be 3.12
  or later.

## Risks / Trade-offs

- [The full suite on 3.12 finds something no search can, such as an annotation evaluated at import,
  or a standard-library behavior that changed] → Each failure is fixed in the code if the fix is
  small and keeps behavior on 3.14. If a failure needs more than that, apply pauses and asks.
- [A pinned dependency has no 3.12 wheel, or requires a newer Python] → The install on 3.12 shows it
  at once. Moving a pin is surfaced to the owner rather than done silently.
- [Two `test` runs double CI time for tests, about 30 seconds] → Accepted. The `quality` and
  `secrets` jobs don't double.
- [A contributor's local mypy run doesn't match CI because the configuration pins `python_version`]
  → It's pinned in `pyproject.toml`, which both read.

## Migration Plan

- Merge only after the owner updates the "Default Branch Rules" ruleset to require `test (3.12)` and
  `test (3.14)` in place of `test`. Until then the pull request waits on the old check.
- To roll back, revert the pull request and restore the ruleset's `test` requirement.
