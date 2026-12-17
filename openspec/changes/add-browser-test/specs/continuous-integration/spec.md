## MODIFIED Requirements

### Requirement: Build and test the image

The automated checks SHALL build the image with an index they make from the test fixtures, using
the image's Ollama and weights, and test it running with no internet and a fake answer model. The
tests SHALL include a browser that loads the page from the running container, asks a question as a
visitor would, and sees an answer with a source linked to the RFC it cites. The browser SHALL have
no internet either. The check SHALL be separate from the others and need no secret or paid call.
Changes SHALL NOT merge to `main` unless it has passed.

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
