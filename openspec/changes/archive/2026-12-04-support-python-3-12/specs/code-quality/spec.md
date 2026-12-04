# Spec Delta

## ADDED Requirements

### Requirement: Check the code against the minimum Python version

The lint and type checks SHALL judge the project's Python code against the minimum Python version
the project supports, whichever Python version they run on. Syntax that the minimum version can't
parse SHALL fail the lint check, and use of a standard-library name that the minimum version doesn't
have SHALL fail the type check.

#### Scenario: Syntax newer than the minimum

- **WHEN** a module catches several exceptions with `except A, B:`, which Python 3.14 added, and the checks run on Python 3.14
- **THEN** the lint check reports the file and line, and fails

#### Scenario: Standard-library name newer than the minimum

- **WHEN** a module calls a standard-library function added in Python 3.13, such as `copy.replace`, and the checks run on Python 3.14
- **THEN** the type check reports the file and line, and fails
