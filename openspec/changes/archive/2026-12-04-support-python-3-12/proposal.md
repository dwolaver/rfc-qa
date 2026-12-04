# Proposal

## Why

The project requires Python 3.14, which is the newest release. Many systems still ship 3.12 or 3.13,
so anyone on one of them has to install a new Python before they can try the project. Nothing the
project does needs 3.14. Only two `except` clauses use syntax that 3.14 added, and its dependencies
support older versions too. Supporting 3.12 and later widens who can install it, and costs one more
CI run on each pull request.

## What Changes

- **The supported versions become 3.12 and later:** `requires-python = ">=3.12"`. pip refuses to
  install the project on 3.11 or earlier.
- **Code that needs a newer Python is rewritten:**
  - The two `except A, B:` clauses get their parentheses back.
  - Anything else that fails on 3.12 is fixed in the same way, found by running the full test suite
    on 3.12.
- **The checks judge the code against 3.12:**
  - ruff takes its target version from `requires-python`, so it reports syntax 3.12 can't parse.
  - mypy is set to `python_version = "3.12"`, so it reports standard-library APIs that 3.12 lacks.
  - Both apply on whatever Python the checks run on, including 3.14 locally.
- **CI's `test` job runs on 3.12 and 3.14,** the oldest and newest supported versions, and fails if
  either fails. The `quality` job still runs once.
- **Documentation** says Python 3.12 or later where it says 3.14 today: the README,
  `CONTRIBUTING.md` and `docs/usage.md`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `project-packaging`: the project declares the Python versions it supports, 3.12 and later.
- `continuous-integration`: the test suite runs on the oldest and newest supported versions.
- `code-quality`: lint and type checks judge syntax and the standard library against the minimum
  supported version.

## Impact

- **Code:** `pyproject.toml`, `.github/workflows/ci.yml`, and any module that uses syntax or APIs
  added after 3.12. Known so far: `scripts/score_answers.py` and
  `src/rfc_qa/ingestion/rfc_downloader.py`.
- **Dependencies:** none added. The pinned versions in `requirements.txt` and `requirements-dev.txt`
  must install on 3.12, which is checked rather than assumed.
- **Development:** Python 3.14 stays the version used locally. Running the tests on 3.12 locally
  needs a 3.12 interpreter, such as one `uv python install 3.12` downloads.
- **Documentation:** the README, `CONTRIBUTING.md`, `docs/usage.md` and `CHANGELOG.md`.
  `ARCHITECTURE.md` is regenerated at each release, so it picks up the new version then.
