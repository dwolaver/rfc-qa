# Tasks

## 1. Declaring 3.12 and checking against it

- [x] 1.1 Set `requires-python = ">=3.12"` in `pyproject.toml`, and add `python_version = "3.12"` to `[tool.mypy]` with a comment saying why. Put the parentheses back on the `except` clauses in `scripts/score_answers.py` and `src/rfc_qa/ingestion/rfc_downloader.py`, by hand, because `ruff format` leaves a file it can't parse alone. Verify that `ruff check`, `ruff format --check` and `mypy` pass on 3.14. Then confirm both `code-quality` scenarios and revert each probe afterwards: a temporary `except TypeError, ValueError:` must fail `ruff check` as invalid syntax, and a temporary `copy.replace` call must fail `mypy`
- [x] 1.2 Add a test to `tests/test_packaging.py` that the built package's metadata declares `Requires-Python: >=3.12`. Verify with `pytest tests/test_packaging.py`

## 2. Running on 3.12

- [x] 2.1 Install Python 3.12 with `uv python install 3.12`, create a virtual environment from it in the scratch directory outside the repository, and install `requirements-dev.txt` there. Verify that every pinned dependency installs. If one doesn't, stop and report it before moving any pin
- [x] 2.2 Run `pytest` and `RFC_QA_INSTALL_TESTS=1 pytest` in that environment, and fix anything that fails on 3.12 in a way that keeps the behavior on 3.14. Verify that both pass with only the usual gated skips. If a fix needs more than a small change, stop and report it
- [x] 2.3 Confirm the "Install on an unsupported version" scenario: in a scratch virtual environment on Python 3.11, also from `uv python install`, `pip install .` must refuse and report that 3.12 or later is required. Record the message

## 3. CI

- [x] 3.1 Give the `test` job in `.github/workflows/ci.yml` a matrix of `["3.12", "3.14"]`, with `fail-fast: false`, and use it in `actions/setup-python`. The `quality` job stays on 3.14. Verify that the file loads with `yaml.safe_load` and that the matrix gives the jobs `test (3.12)` and `test (3.14)`

## 4. Documentation

- [x] 4.1 Change "Python 3.14" to "Python 3.12 or later" in `README.md`, `CONTRIBUTING.md` and `docs/usage.md`. Make `CONTRIBUTING.md`'s venv command `python3 -m venv venv`, with a note that `python3` must be 3.12 or later, and say that CI tests on 3.12 and 3.14. Verify with `pytest tests/test_docs.py`, and that no document but `ARCHITECTURE.md` and the archived changes still names 3.14 as required
- [x] 4.2 Add an entry under `[Unreleased]` in `CHANGELOG.md`, under Changed: the project now supports Python 3.12 and later, not only 3.14, and is tested on 3.12 and 3.14. Verify with `pytest tests/test_docs.py`

## 5. Integration

- [x] 5.1 Run `pytest`, with and without `RFC_QA_INSTALL_TESTS=1`, on 3.14 and in the 3.12 environment, and `pre-commit run --all-files`. Verify that all pass, and that no committed file names a home directory

## Workflow follow-up

- Open a pull request from `support-python-3-12`. The `test (3.12)`, `test (3.14)`, `quality` and `secrets` checks must pass, and `archive-check` is expected to fail until the archive.
- The pull request can't merge until the repository owner updates the "Default Branch Rules" ruleset to require `test (3.12)` and `test (3.14)` in place of `test`. The ruleset otherwise waits for a `test` check that no longer reports. The owner does this before merging, not after, so no `merge-before-archive` label is needed.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are made on this branch, in the active change, before the archive, and the checks must pass again.
- Archive the change on this branch as the last step, which updates the `project-packaging`, `continuous-integration` and `code-quality` specs and makes the change complete.
- The repository owner merges once CI still passes, so that the code, spec and archive land as one commit on `main`.
