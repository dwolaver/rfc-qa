## ADDED Requirements

### Requirement: Limit and watch the public key's workspace

The answer model's key for the public service SHALL belong to an Anthropic workspace of its own,
with a spend limit of $5 a month and a rate limit of 10 requests a minute, that emails the owner
when its spending reaches $2.50 and $4. The workspace SHALL hold no key until CD creates the
public service's.

#### Scenario: Workspace set up

- **WHEN** the owner opens the public workspace's settings in Anthropic's console
- **THEN** they show the $5 monthly spend limit, the rate limit of 10 requests a minute, and notifications at $2.50 and $4

#### Scenario: Before CD

- **WHEN** the public workspace is created in this change
- **THEN** it has no key, so nothing can spend from it yet

## MODIFIED Requirements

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
