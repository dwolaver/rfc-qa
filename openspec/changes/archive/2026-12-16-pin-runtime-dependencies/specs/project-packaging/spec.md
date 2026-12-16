# Spec Delta

## ADDED Requirements

### Requirement: Lock the runtime dependencies

The repository SHALL hold one lock that gives an exact version for every package that the installed
project and its `api` extra need, directly or indirectly, on each supported Python version. Each
version SHALL be within the range the project declares. The development requirements SHALL install
from the lock and SHALL NOT pin any of its packages again. Installing from the lock SHALL need only
pip.

#### Scenario: Development install

- **WHEN** the development requirements are installed into a fresh environment on Python 3.12 or 3.14
- **THEN** every package the project and its `api` extra need is installed at the lock's version

#### Scenario: Same versions later

- **WHEN** the development requirements are installed again after a newer release of a locked package has been published
- **THEN** the locked version is installed, not the newer one

#### Scenario: One place for each runtime pin

- **WHEN** a locked package's version is changed in the lock
- **THEN** no other requirements file has to change for the development requirements to install

### Requirement: Refresh the lock deliberately

The contributor documentation SHALL give the command that regenerates the lock and the one that
upgrades a single package. Regenerating SHALL keep every locked version that still satisfies the
declared ranges. The release steps SHALL include upgrading the lock.

#### Scenario: Regenerated without an upgrade

- **WHEN** the lock is regenerated and no declared dependency has changed
- **THEN** the lock is unchanged

#### Scenario: One package upgraded

- **WHEN** the documented single-package command upgrades a package whose new release needs no other package to change
- **THEN** only that package's version changes in the lock

#### Scenario: Release

- **WHEN** a maintainer follows the release steps
- **THEN** they upgrade the lock on the release branch, before the architecture drift check

### Requirement: Keep version ranges in the installed package

The package's metadata SHALL declare its dependencies as it supports them, by name or by range, and
SHALL NOT carry the lock's exact versions, so that installing the library doesn't force them on
another environment.

#### Scenario: Wheel installed by itself

- **WHEN** a built wheel is installed into a fresh environment without the lock
- **THEN** the installer chooses versions from the declared dependencies, and may choose newer ones than the lock's
