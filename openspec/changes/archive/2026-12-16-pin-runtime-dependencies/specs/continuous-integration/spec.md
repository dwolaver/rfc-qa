# Spec Delta

## ADDED Requirements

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
