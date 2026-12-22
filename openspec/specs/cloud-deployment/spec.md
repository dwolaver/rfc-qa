# cloud-deployment Specification

## Purpose

How the RFC QA service is deployed on Google Cloud Run: the project it lives in, who may call it, the
identity and key it runs with, its limits and health check, its spend cap, and the guide that sets it
up and takes it down.

## Requirements

### Requirement: Deploy in a project of its own

The service SHALL be deployed in a Google Cloud project used for nothing else, in the owner's
organization, in the `us-central1` region. The project SHALL have no service turned on beyond Cloud
Run, Artifact Registry, Secret Manager, IAM, those Google turns on with them or refuses to turn off
while they're on, Logging, Monitoring, Service Management and Service Usage. Every other service a new
project starts with SHALL be turned off. Cloud Build and Container Scanning SHALL stay off.

#### Scenario: The project's services are listed

- **WHEN** the services turned on in the project are listed
- **THEN** each is on the allowed list: Cloud Run, Artifact Registry, Secret Manager, IAM, Logging, Monitoring, Service Management, Service Usage, or a service recorded by name as turned on with the first four or needed by them
- **AND** neither Cloud Build nor Container Scanning is among them

#### Scenario: A new project's default services

- **WHEN** the project is new and its services are listed before any is turned on
- **THEN** each default service that isn't on the allowed list is turned off without forcing, so that a refusal names the service that needs it

#### Scenario: Building the image for a push

- **WHEN** the image is built to be pushed to the project's registry
- **THEN** it's built outside Google Cloud and pushed, and not built by a Google Cloud service

### Requirement: Accept only the owner until the public deploy

Until the public deploy, the service SHALL accept a request only from a caller with a role that can
invoke it. Only the owner SHALL hold such a role, apart from Cloud Run's own service agent, whose
project role Google grants and Cloud Run needs.

#### Scenario: A request without credentials

- **WHEN** someone requests the service's address without an identity token
- **THEN** Cloud Run refuses the request, and it never reaches the container

#### Scenario: Reading who may invoke it

- **WHEN** the service's IAM policy and the policy of each of its project's ancestors are read
- **THEN** only the owner and Cloud Run's service agent hold a role that can invoke the service, and no public group, other person, group or service account does

#### Scenario: The owner asks a question

- **WHEN** the owner reaches the service through `gcloud run services proxy` and asks a question
- **THEN** the question is answered with its sources

### Requirement: Run as an identity of its own

The service SHALL run as a service account created for it, which SHALL be granted nothing beyond
reading the answer model's key.

#### Scenario: The runtime account's grants

- **WHEN** the key's secret's IAM policy and the policy of each of the project's ancestors, any folder and the organization included, are read
- **THEN** the runtime account appears only as a reader of the key's secret

### Requirement: Give the key from Secret Manager when the container runs

The answer model's key SHALL be kept in Secret Manager and given to the container as an environment
variable when it starts. Only the owner and the runtime account SHALL be able to read the secret.
The key's value SHALL NOT appear in a deploy command, in the service's configuration or in the
guide.

#### Scenario: Reading the service's configuration

- **WHEN** the service's configuration is described
- **THEN** `ANTHROPIC_API_KEY` refers to the secret by name and version, and no key appears

#### Scenario: A revision that calls a stand-in

- **WHEN** a revision's `ANTHROPIC_BASE_URL` points anywhere other than Anthropic's API
- **THEN** that revision is given a dummy key, never a real one, and runs as an account that can't read the key's secret

### Requirement: Bound the instances and the CPU

The service SHALL run at most one instance, and SHALL be given CPU only while it's handling
requests.

#### Scenario: Reading the service's limits

- **WHEN** the service's configuration is described
- **THEN** its maximum instance count is 1 and CPU is allocated only during requests

### Requirement: Serve only once healthy

Cloud Run SHALL check the container's `/health` on port 8000 before sending it requests, so that a
revision gets traffic only once its model is loaded.

#### Scenario: A new revision starts

- **WHEN** a revision is deployed
- **THEN** it receives requests only after `/health` returns 200

#### Scenario: A revision never becomes healthy

- **WHEN** a revision's container doesn't answer `/health` within the startup check's time
- **THEN** the deploy fails and the revision already serving keeps its traffic

### Requirement: Cap the service's spending

The project's Cloud Run SHALL have a spend cap of $10 a month.

#### Scenario: Reading the spend caps

- **WHEN** the billing account's spend caps are read
- **THEN** one covers Cloud Run in the service's project, at $10 a month

### Requirement: Guide the deploy and its teardown

`docs/cloud-run.md` SHALL give, in order, the commands that create the project, check every grant
that allows reading the registry before a push, push the image, deploy the service, reach it and
tear it all down. It SHALL say what the deploy found Cloud Run does, and how the public key's
workspace is set up and checked.

#### Scenario: Following the guide

- **WHEN** someone follows the guide with a project ID of their own
- **THEN** each command runs as written once that ID is set, and no command names the owner's project, account or key

#### Scenario: Before a push

- **WHEN** the guide reaches the push
- **THEN** it first lists the grants that allow reading the registry, those of the project and every ancestor included, and says to stop unless each is to a reader the image's boundary allows

#### Scenario: Reading what the platform does

- **WHEN** someone plans a change that depends on Cloud Run's behaviour
- **THEN** the guide says which `X-Forwarded-For` entry Cloud Run appends, how long a cold start took, what becomes of work after the 504 with CPU only during requests, what the request log keeps about visitors, and what the spend cap does when reached

#### Scenario: Checking the public workspace

- **WHEN** someone reads the guide's section on the public key's workspace
- **THEN** it gives the workspace's spend limit, rate limit and email thresholds, where in Anthropic's console each is set and checked, and that the workspace holds no key until CD creates one

### Requirement: Limit and watch the public key's workspace

The answer model's key for the public service SHALL belong to an Anthropic workspace of its own,
with a spend limit of $5 a month and a rate limit of 10 requests a minute, that emails the owner
when its spending reaches $2 and $4. The workspace SHALL hold no key until CD creates the
public service's.

#### Scenario: Workspace set up

- **WHEN** the owner opens the public workspace's settings in Anthropic's console
- **THEN** they show the $5 monthly spend limit, the rate limit of 10 requests a minute, and notifications at $2 and $4

#### Scenario: Before CD

- **WHEN** the public workspace is created in this change
- **THEN** it has no key, so nothing can spend from it yet
