# Spec Delta

## ADDED Requirements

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

The repository SHALL hold a copy of the server's OpenAPI schema, and the page's API types SHALL be
generated from that copy. The Python tests SHALL fail when the copy differs from the schema the
server publishes, and the page's code quality check SHALL fail when the committed types differ from
those the copy generates.

#### Scenario: API changed without updating the copy

- **WHEN** a pull request adds a field to the answer body and doesn't update the schema copy
- **THEN** the Python tests fail, naming the copy and how to write it again

#### Scenario: Copy updated without the types

- **WHEN** a pull request updates the schema copy and doesn't generate the page's types again
- **THEN** the page's code quality check fails, naming the types file

#### Scenario: Copy and types up to date

- **WHEN** the copy matches the server's schema and the types match the copy
- **THEN** both checks pass
