# Contributing

[Back to README](README.md)

This guide covers setting up the project, running the tests and checks, and how a change reaches
`main`. To report a security problem, follow [SECURITY.md](SECURITY.md) instead of opening an issue.

## Setting up

The project supports Python 3.12 or later, and is developed on 3.14. To install the dependencies and
the project's commands, and run the tests, with a `python3` that is 3.12 or later:

```
python3 -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

`requirements-dev.txt` installs the project in editable mode, which provides the `rfc-ingest`,
`rfc-query` and `rfc-search` commands. After pulling a change to `pyproject.toml`, run the `pip
install` line again. The code lives in the `rfc_qa` package in `src/`, with a subpackage each for
ingestion, retrieval and generation. The default configuration is in `src/rfc_qa/config/`, and
generated data goes in the user data directory, as described in [Building the
index](docs/usage.md#building-the-index). The commands find both from any directory.

The package is only imported as installed, never from the checkout. The commands, the tests and
module runs such as `python -m rfc_qa.query` all need an install, editable or regular.

## Dependencies

`pyproject.toml` declares the ranges the package supports. `requirements.txt` locks every package
that the package and its `api` extra need to an exact version, and `requirements-dev.txt` installs
from it, so the tests run the same versions everywhere. The exception is the install tests, which
install the wheel from the ranges, as a user would.

Installing needs only pip. After pulling a change to `requirements.txt`, run
`pip install -r requirements-dev.txt` again: a test fails while a runtime package is installed at
another version, or is missing from the lock.

Changing the lock needs [uv](https://docs.astral.sh/uv/). Don't edit the file by hand. After
changing a dependency in `pyproject.toml`, regenerate it, which keeps every version that still fits:

```
uv pip compile pyproject.toml --extra api --universal --python-version 3.12 --no-annotate \
  --custom-compile-command "see CONTRIBUTING.md" -o requirements.txt
```

To upgrade one package, such as for a security fix, name it with `--upgrade-package`, here
`urllib3`:

```
uv pip compile pyproject.toml --extra api --universal --python-version 3.12 --no-annotate \
  --custom-compile-command "see CONTRIBUTING.md" -o requirements.txt --upgrade-package urllib3
```

Then install it and run the tests. Each [release](docs/releasing.md) upgrades the whole lock.

## Running the tests

The network integration test is skipped unless `RFC_DOWNLOADER_NETWORK_TESTS=1` is set. The
real-model test is skipped unless `OLLAMA_TESTS=1` is set. It needs Ollama with `llama3.2`, and an
index in the default data directory, or in the one `RFC_QA_DATA_DIR` names. The install tests are
skipped unless `RFC_QA_INSTALL_TESTS=1` is set. They build a wheel, install it with its dependencies
into a fresh virtual environment, and run the commands from an empty directory, including
`rfc-serve` with the `api` extra, so they need access to PyPI. CI runs them.

The image tests in `tests/test_image.py` are skipped unless `RFC_QA_IMAGE` names an image built from
the Dockerfile. They need Docker, and an image built with the fixture index as CI's `image` job builds
it: [Docker](docs/docker.md#testing-the-image) gives the commands. One of them loads the page in
Chromium, from an image the test builds from `docker/browser/` on Microsoft's pinned Playwright
image. It joins the same internal network, and its first build pulls about 1 GB.

## Lint, format, type and secret checks

The code is linted and formatted with [ruff](https://docs.astral.sh/ruff/) and type-checked with
[mypy](https://mypy-lang.org/), both configured in `pyproject.toml`. A pre-commit hook runs these
checks before each commit, along with a [gitleaks](https://github.com/gitleaks/gitleaks) scan of the
staged changes for secrets. Install it once per clone:

```
pre-commit install
```

The hook runs the tools from the virtual environment, so activate it before committing. To run the
checks on every file, and to fix what ruff can fix:

```
pre-commit run --all-files
ruff format
ruff check --fix
```

The hook only reports problems, and never changes files. mypy runs in strict mode for the `rfc_qa`
package in `src/` and `scripts/`, so every function there needs complete annotations. Tests don't need
annotations, but mypy still checks the bodies of test functions, including `None` handling. A
`# type: ignore` has to name the error it suppresses, such as `# type: ignore[arg-type]`, and mypy
reports one that isn't needed.

pre-commit builds gitleaks from the version pinned in `.pre-commit-config.yaml` the first time the hook
runs, which takes a few seconds and needs network access once. Nothing else needs installing. A
finding stops the commit and shows the file, line and kind of secret, with the value redacted.

If a finding is a real secret, follow [What to do about a leaked secret](SECURITY.md#what-to-do-about-a-leaked-secret).
If a finding has been reviewed and isn't a secret, add the fingerprint from the report, exactly as
printed, as a line in `.gitleaksignore` at the repository root. Only that finding is ignored.

## The web page's checks

The web page in `web/` has its own tools: [ESLint](https://eslint.org/),
[Prettier](https://prettier.io/), TypeScript and [Vitest](https://vitest.dev/), pinned in
`web/package.json` and `web/package-lock.json`, with Node 26 pinned in `web/.nvmrc`. The pre-commit
hook doesn't run them, so that a Python change never needs Node. Run them all, as CI does, from
`web/`:

```
nvm install
npm ci
npm run check
```

`npm run format` fixes the format. [The web page](docs/web.md#working-on-the-page) lists each command.

The page's types are generated from `web/openapi.json`, a copy of the API's schema. After a change to
the API's bodies, run both of these, or the Python tests and the `web-quality` check fail:

```
python -m scripts.export_openapi
cd web && npm run gen:api
```

## How a change reaches main

Changes reach `main` through pull requests. On each pull request and each push to `main`, GitHub
Actions runs six checks, without network access to external document sources:

- `test` runs the tests, once on Python 3.12 and once on 3.14, the oldest and newest supported
  versions. Each run is its own check, `test (3.12)` and `test (3.14)`.
- `quality` runs the same lint, format and type checks as the pre-commit hook. They judge the code
  against Python 3.12, so syntax or a standard-library function that 3.12 lacks fails them, even on
  3.14.
- `web-quality` installs the web page's packages from the lockfile, then lints, checks the format
  and type-checks the page, and checks its API types against `web/openapi.json`.
- `web-test` runs the web page's tests and builds it for production.
- `image` builds the container image with an index it makes from the test fixtures, using the
  image's own Ollama and weights, then runs `tests/test_image.py` against it on a Docker network
  with no internet, beside a fake Anthropic. One of those tests is a visitor in Chromium, from an
  image built from `docker/browser/`. It needs no key and makes no paid call, so it runs in
  full on a pull request from a fork. It never publishes the image: nothing it builds leaves the
  runner. It downloads about 3.2 GB each run. [Docker](docs/docker.md) describes the image.
- `secrets` scans every commit the pull request adds, or every commit pushed, with the same gitleaks
  version as the hook. A secret added in one commit and deleted in a later one still fails it.

A pull request can't merge until all six pass, so skipping the hook doesn't get unchecked code or a
secret onto `main`.

Each change adds its entry to [CHANGELOG.md](CHANGELOG.md) under `[Unreleased]`, in the same pull
request, saying what changed for users and contributors. Its OpenSpec task list includes a task for
it.

Each change is reviewed, then archived on its branch, then merged, so that the code, spec and
archive land as one commit. The `archive-check` check enforces this by failing while a pull request
adds or modifies files in an active OpenSpec change, so it's expected to fail during review. If a
change has work that can only happen after merge, the `merge-before-archive` label passes this
check. It doesn't affect any other check, so the tests must still pass.
