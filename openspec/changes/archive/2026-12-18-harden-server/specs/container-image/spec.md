# Spec Delta

## ADDED Requirements

### Requirement: Keep the public surface small

The container SHALL run the server with the API's pages off and with questions not logged.

#### Scenario: API pages

- **WHEN** `/docs` and `/redoc` are requested from the container
- **THEN** each returns 404, and `/openapi.json` returns 200

#### Scenario: Question not in the log

- **WHEN** the container answers a question holding a marker
- **THEN** its log has the request's line with the question's length, and the marker is nowhere in it

#### Scenario: SDK's log asked for

- **WHEN** the container runs with `ANTHROPIC_LOG=debug` and answers a question holding a marker
- **THEN** the marker is nowhere in its log

## MODIFIED Requirements

### Requirement: Serve only when the model is loaded

The container SHALL start Ollama, check that it reports the digest the index records, and embed
once with the index's settings before it starts the server. It SHALL keep the model loaded. It
SHALL exit with a nonzero status when any of these steps fails.

#### Scenario: Ready to answer

- **WHEN** `/health` first returns 200
- **THEN** Ollama lists the embedding model as loaded, with no expiry

#### Scenario: Digest differs

- **WHEN** Ollama reports another digest at startup
- **THEN** the container exits with a nonzero status without serving

### Requirement: Keep the key to the run

The answer model's key SHALL be given only when the container runs. It SHALL NOT be a build
argument or be stored in the image, and SHALL NOT be passed to Ollama.

#### Scenario: Image inspected

- **WHEN** the image's history and configuration are inspected
- **THEN** neither names a key variable or holds a key

#### Scenario: Ollama's environment

- **WHEN** the container runs with a key
- **THEN** Ollama's environment doesn't hold it

#### Scenario: No key given

- **WHEN** the container runs without a key
- **THEN** `/health` returns 200 and `/ready` returns 503
