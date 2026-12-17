# continuous-integration Specification

## Purpose

Automatically verifies proposed and merged changes, so that `main` only accepts changes whose
tests pass and every contributor gets the same repeatable result.

## Requirements


### Requirement: Run checks on proposed and merged changes

The repository SHALL run its automated checks on every pull request that targets `main`,
including each new push to that pull request, and on every push to `main`.

#### Scenario: Pull request opened against main

- **WHEN** a pull request targeting `main` is opened
- **THEN** the automated checks run against the proposed change

#### Scenario: Pull request updated

- **WHEN** a new commit is pushed to an open pull request targeting `main`
- **THEN** the automated checks run again against the updated change

#### Scenario: Change merged to main

- **WHEN** a commit lands on `main`
- **THEN** the automated checks run against that commit

### Requirement: Verify the test suite from a clean environment

The automated checks SHALL install the project and only its declared dependencies into a clean
environment, then run the test suite, once on the oldest Python version the project supports and
once on the newest. The checks SHALL fail when the project can't be installed, when any test fails
or when the tests cannot be collected or run, on either version.

#### Scenario: All tests pass

- **WHEN** the test suite passes on the proposed change on both versions
- **THEN** the automated checks report success

#### Scenario: A test fails

- **WHEN** any test in the suite fails
- **THEN** the automated checks report failure

#### Scenario: Fails only on the oldest version

- **WHEN** the test suite passes on the newest supported version but a test fails, or a module can't be imported, on the oldest
- **THEN** the automated checks report failure, naming the version that failed

#### Scenario: Undeclared dependency

- **WHEN** the test suite needs a package that the project does not declare
- **THEN** the automated checks report failure

#### Scenario: Project can't be installed

- **WHEN** the project's package definition is invalid or names a command whose target doesn't exist
- **THEN** the automated checks report failure

### Requirement: Keep checks independent of external services

The automated checks SHALL NOT depend on network access to external document sources. Tests
that require such access SHALL be skipped rather than run or failed.

#### Scenario: Network integration test in CI

- **WHEN** the automated checks run the test suite
- **THEN** tests gated behind network access are reported as skipped and do not affect the result

### Requirement: Limit the checks' repository access

The automated checks SHALL run with read-only access to repository contents.

#### Scenario: Checks run on a pull request

- **WHEN** the automated checks run
- **THEN** they can read the repository but cannot modify it

### Requirement: Block merges that fail the checks

Changes SHALL NOT merge to `main` unless they arrive through a pull request and the automated
checks have passed.

#### Scenario: Failing pull request

- **WHEN** the automated checks fail on a pull request targeting `main`
- **THEN** the pull request cannot be merged

#### Scenario: Passing pull request

- **WHEN** the automated checks pass on a pull request targeting `main`
- **THEN** the pull request can be merged

#### Scenario: Direct push to main

- **WHEN** a contributor pushes a commit directly to `main`
- **THEN** the push is rejected

### Requirement: Require changes to be archived before merge

A required check SHALL run on every pull request targeting `main`, separately from the test suite.
It SHALL fail when the pull request adds or modifies a file in an active OpenSpec change, and pass
otherwise. Files under the archive, and deletions from active changes, SHALL NOT count.

#### Scenario: Active change in a pull request

- **WHEN** a pull request adds or modifies files in `openspec/changes/<name>/`
- **THEN** the check fails and names the files, and the pull request cannot be merged

#### Scenario: Change archived on the branch

- **WHEN** a change on the branch is moved to `openspec/changes/archive/`
- **THEN** the check passes for that change, and the pull request can be merged if the other required checks pass

#### Scenario: Archive-only pull request

- **WHEN** a pull request only moves an already merged change into the archive
- **THEN** the check passes

#### Scenario: Pull request with no OpenSpec change

- **WHEN** a pull request changes nothing under `openspec/changes/`
- **THEN** the check passes

#### Scenario: Unrelated active change on main

- **WHEN** `main` already holds an active change that a pull request does not touch
- **THEN** the check passes for that pull request

#### Scenario: Result is separate from the tests

- **WHEN** the check fails on a pull request whose tests pass
- **THEN** the test check still reports success

### Requirement: Allow a labeled exception

A pull request with the `merge-before-archive` label SHALL pass the archive check, for changes with
work that can only happen after merge. Adding or removing the label SHALL update the check's result
without a new commit. The label SHALL NOT affect any other required check.

#### Scenario: Label added

- **WHEN** the `merge-before-archive` label is added to a pull request with an active change
- **THEN** the archive check runs again and passes

#### Scenario: Label removed

- **WHEN** the label is removed from a pull request with an active change
- **THEN** the archive check runs again and fails

#### Scenario: Tests fail with the label

- **WHEN** a pull request has the label and its tests fail
- **THEN** the pull request cannot be merged

### Requirement: Run the code quality checks

The automated checks SHALL run the project's lint, format and type checks on every Python file in the
repository, using the same hook configuration and tool versions as the pre-commit hook. They SHALL
report the result as a check separate from the test suite, and SHALL fail when any of the code quality
checks fails. Changes SHALL NOT merge to `main` unless this check has passed.

#### Scenario: Hook skipped locally

- **WHEN** a commit that fails the format check is pushed to a pull request, after the developer skipped or never installed the pre-commit hook
- **THEN** the code quality check fails on the pull request, and the pull request can't merge

#### Scenario: Clean pull request

- **WHEN** every Python file passes the lint, format and type checks
- **THEN** the code quality check passes

#### Scenario: Reported separately from the tests

- **WHEN** the code quality check fails and the test suite passes
- **THEN** the pull request shows the code quality check as failed and the test check as passed

### Requirement: Scan pull request commits for secrets

The automated checks SHALL scan every commit a pull request adds, and every commit pushed to `main`,
for secrets, with the same scanner version as the pre-commit hook. They SHALL report the result as a
check separate from the test suite and the code quality checks, and SHALL fail when any of those
commits contains a secret. Changes SHALL NOT merge to `main` unless this check has passed.

#### Scenario: Secret added and then removed in a pull request

- **WHEN** one commit of a pull request adds a secret and a later commit of the same pull request deletes it
- **THEN** the secret scan fails and names the commit that added it

#### Scenario: Hook skipped locally

- **WHEN** a commit containing a secret is pushed to a pull request, after the developer skipped or never installed the pre-commit hook
- **THEN** the secret scan fails on the pull request, and the pull request can't merge

#### Scenario: Pull request without secrets

- **WHEN** no commit in a pull request contains a secret
- **THEN** the secret scan passes

### Requirement: Verify a regular install outside the checkout

The automated checks SHALL build a wheel from the proposed change, install it as a regular install
into a fresh environment, and run `rfc-ingest`, `rfc-search` and `rfc-query` from a directory outside
the repository, without selecting a configuration or data directory. They SHALL also install the
wheel with its `api` extra, start `rfc-serve` from a directory outside the repository, and ask it a
question. They SHALL fail when a command can't run without the checkout. This check SHALL NOT need
network access to document sources or a model.

#### Scenario: Package data missing from the wheel

- **WHEN** a packaged configuration file is left out of the built wheel
- **THEN** the automated checks report failure

#### Scenario: Code reads the checkout

- **WHEN** a command's default refers to a file in the repository instead of the installed package or the user data directory
- **THEN** the automated checks report failure

#### Scenario: Commands work from a regular install

- **WHEN** the installed commands build an index from RFC files already in the data directory, search it, and run a query with no model reachable
- **THEN** ingestion and search succeed, the query fails with the model-unavailable error rather than a configuration or missing-index error, and the automated checks report success

#### Scenario: Server works from a regular install

- **WHEN** the installed `rfc-serve` runs on that index with no answer model key set, and is asked a question
- **THEN** `/healthz` returns 200, the question gets status 500 with code `CONFIG_INVALID`, the request log's line holds the message naming the missing key rather than a missing configuration directory or index, nothing is sent to a provider, and the automated checks report success

#### Scenario: Server's extra missing from the wheel's metadata

- **WHEN** the wheel's `api` extra doesn't install the server's dependencies
- **THEN** `rfc-serve` can't serve, and the automated checks report failure

### Requirement: Run the page's code quality checks

The automated checks SHALL install the page's dependencies from its lockfile, with the pinned Node
version, and run its lint, format and type checks. They SHALL report the result as a check separate
from the Python checks, fail when any of them fails, and changes SHALL NOT merge to `main` unless it
has passed.

#### Scenario: Page lint finding

- **WHEN** a pull request adds a lint finding to the page and every Python check passes
- **THEN** the page's code quality check fails, the Python checks pass, and the pull request can't merge

#### Scenario: Lockfile out of step

- **WHEN** a pull request changes the page's package list without updating its lockfile
- **THEN** the page's code quality check fails at the install

### Requirement: Run the page's tests and build it

The automated checks SHALL run the page's tests and build it for production, as a check separate from
the page's code quality check and from the Python checks. The check SHALL fail when a test fails or
the build fails, and changes SHALL NOT merge to `main` unless it has passed. It SHALL NOT need a
running server or a model.

#### Scenario: Page test fails

- **WHEN** a test of the page fails
- **THEN** the page's test check fails, and the pull request can't merge

#### Scenario: Build fails

- **WHEN** the page's tests pass but its production build fails
- **THEN** the page's test check fails

### Requirement: Check the page's API types against the server's schema

The repository SHALL hold a copy of the server's OpenAPI schema as the server publishes it with
answers without the RFCs enabled, and the page's API types SHALL be generated from that copy. The
Python tests SHALL fail when the copy differs from that schema, and the page's code quality check
SHALL fail when the committed types differ from those the copy generates.

#### Scenario: API changed without updating the copy

- **WHEN** a pull request adds a field to the answer body and doesn't update the schema copy
- **THEN** the Python tests fail, naming the copy and how to write it again

#### Scenario: Route for answers without the RFCs changed without updating the copy

- **WHEN** a pull request adds a field to the body of an answer without the RFCs and doesn't update the schema copy
- **THEN** the Python tests fail, naming the copy and how to write it again

#### Scenario: Copy updated without the types

- **WHEN** a pull request updates the schema copy and doesn't generate the page's types again
- **THEN** the page's code quality check fails, naming the types file

#### Scenario: Copy and types up to date

- **WHEN** the copy matches the server's schema with answers without the RFCs enabled, and the types match the copy
- **THEN** both checks pass

### Requirement: Test on the locked dependencies

The automated test suite SHALL run in an environment installed from the runtime lock, and SHALL fail
when the lock is incomplete, inexact or outside the declared ranges, or when an installed runtime
package's version differs from it. The install tests are the exception: they SHALL resolve the built
wheel's dependencies from its declared ranges.

#### Scenario: Dependency declared without locking it

- **WHEN** a pull request declares a new runtime dependency and doesn't regenerate the lock
- **THEN** the test check fails, naming the package that isn't locked

#### Scenario: Indirect dependency missing

- **WHEN** a package that a locked package needs is missing from the lock, so the installer picks its version
- **THEN** the test check fails, naming that package

#### Scenario: Version that isn't exact

- **WHEN** a lock entry gives a range instead of one version
- **THEN** the test check fails, naming the entry

#### Scenario: Range raised past the lock

- **WHEN** a pull request raises a declared minimum above the locked version
- **THEN** the test check fails, either at the install or in the test naming the dependency

#### Scenario: Environment out of step

- **WHEN** the tests run in an environment that holds another version of a locked runtime package
- **THEN** the tests fail, naming the package

#### Scenario: Install tests

- **WHEN** the install tests install the built wheel
- **THEN** its dependencies are resolved from the declared ranges, without the lock

### Requirement: Build and test the image

The automated checks SHALL build the image with an index they make from the test fixtures, using
the image's Ollama and weights, and test it running with no internet and a fake answer model,
including from a browser, also with no internet, that asks a question on the served page. The
check SHALL be separate from the others and need no secret or paid call. Changes SHALL NOT merge to
`main` unless it has passed.

#### Scenario: Image works

- **WHEN** the image builds and the container starts, answers with a citation and stops as specified
- **THEN** the check passes

#### Scenario: Image broken

- **WHEN** the build fails, or the container can't start, answer or stop as specified
- **THEN** the check fails and the pull request can't merge

#### Scenario: Pull request from a fork

- **WHEN** a pull request from a fork runs the check
- **THEN** it runs in full without any secret

#### Scenario: Visitor sees a linked source

- **WHEN** the browser opens the page the container serves, types a question and asks it
- **THEN** the page shows the answer and, under Sources, a link to the RFC Editor's page for the
  cited RFC and section, which opens in a new tab

#### Scenario: Page broken in a browser

- **WHEN** the page shows no answer or no linked source, logs an error in the browser console, or
  requests anything from an origin other than the container's
- **THEN** the check fails and the pull request can't merge

### Requirement: Never publish the image from the checks

The automated checks SHALL NOT push, upload or cache the image, its layers, the weights or an
index built from RFC text.

#### Scenario: Check finished

- **WHEN** the image check ends, passing or failing
- **THEN** the run has pushed no image and left no artifact or cache holding any of those
