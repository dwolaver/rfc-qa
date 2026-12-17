## ADDED Requirements

### Requirement: Build and test the image

The automated checks SHALL build the image with an index they make from the test fixtures, using
the image's Ollama and weights, and test it running with no internet and a fake answer model. The
check SHALL be separate from the others and need no secret or paid call. Changes SHALL NOT merge
to `main` unless it has passed.

#### Scenario: Image works

- **WHEN** the image builds and the container starts, answers with a citation and stops as specified
- **THEN** the check passes

#### Scenario: Image broken

- **WHEN** the build fails, or the container can't start, answer or stop as specified
- **THEN** the check fails and the pull request can't merge

#### Scenario: Pull request from a fork

- **WHEN** a pull request from a fork runs the check
- **THEN** it runs in full without any secret

### Requirement: Never publish the image from the checks

The automated checks SHALL NOT push, upload or cache the image, its layers, the weights or an
index built from RFC text.

#### Scenario: Check finished

- **WHEN** the image check ends, passing or failing
- **THEN** the run has pushed no image and left no artifact or cache holding any of those
