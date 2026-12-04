# Spec Delta

## MODIFIED Requirements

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
