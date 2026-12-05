## MODIFIED Requirements

### Requirement: Write down the release procedure

`docs/releasing.md` SHALL list the steps of a release in order: checking `ARCHITECTURE.md` for drift,
turning `[Unreleased]` into the version's changelog section, setting the version, the pull request and
its review, and, after the merge, the tag and the GitHub release.

#### Scenario: Preparing a release

- **WHEN** the maintainer prepares a release
- **THEN** `docs/releasing.md` gives each step and the command for it, in order
