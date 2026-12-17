## ADDED Requirements

### Requirement: State the terms of RFC text in the repository

Each folder of the repository that holds RFC text SHALL have a notices file listing each RFC it
quotes, with the copyright statement that RFC carries or a statement that it carries none. The
README SHALL say that this text isn't under the project's license and SHALL link to those files,
without naming terms that don't cover every RFC quoted.

#### Scenario: RFC quoted

- **WHEN** a fixture or a golden-set quote comes from an RFC
- **THEN** that RFC is in its folder's notices file, and the documentation test fails until it is

#### Scenario: README read

- **WHEN** a reader looks for the license of the RFC excerpts
- **THEN** the README says they're credited to the IETF and their RFCs and links to the notices files
