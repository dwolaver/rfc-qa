# continuous-deployment Specification

## Purpose

How a release reaches Google Cloud Run without hands: what starts a deploy and who approves it, the
identity it acts as, where its inputs come from, the order in which the services change, what each
check proves, and what a deploy never touches.

## Requirements

### Requirement: Deploy only a release tag the owner approves

A deploy SHALL start only when a tag matching `v*` is pushed, and SHALL wait for the owner's
approval in an environment that admits only such tags. Only the owner SHALL be able to create, move
or delete such a tag. A deploy SHALL stop before changing anything unless the tagged commit is on
`main`.

#### Scenario: A release tag is pushed

- **WHEN** the owner pushes a `v*` tag on a commit of `main`
- **THEN** the deploy waits for the owner's approval, and runs only once it's given

#### Scenario: Anything else

- **WHEN** a branch is pushed, a pull request is opened or a tag not matching `v*` is pushed
- **THEN** no deploy starts

#### Scenario: A tag off main

- **WHEN** a `v*` tag names a commit that isn't on `main`
- **THEN** the deploy fails before it builds, pushes or deploys anything

#### Scenario: Someone else's tag

- **WHEN** anyone but the owner tries to create, move or delete a `v*` tag
- **THEN** GitHub refuses it

#### Scenario: Reading the tag ruleset's bypass list

- **WHEN** the ruleset on `v*` tags is read
- **THEN** its only bypass actor is the owner, and no role, team, app or key can bypass it

### Requirement: Act through a federated identity with narrow grants

A deploy SHALL reach Google Cloud by exchanging its run's token through Workload Identity Federation,
and SHALL use no stored cloud credential. Only this repository's release environment, on a tag,
SHALL be able to act as the deploy account.

#### Scenario: Reading the repository's secrets

- **WHEN** the repository's and its environments' secrets are listed
- **THEN** none is a cloud key or token; the environment's secrets hold only identifiers

#### Scenario: A run outside the release environment

- **WHEN** a workflow run from another environment, a branch or another repository asks for the deploy account's token
- **THEN** Google refuses the exchange

### Requirement: Grant the deploy account only what a deploy needs

The deploy account SHALL be able to push and delete images in the service's registry, read the
inputs' bucket, deploy and invoke the two services, and run each as its runtime account. It SHALL
NOT be able to read a secret's value or change who may invoke a service.

#### Scenario: Reading the deploy account's grants

- **WHEN** every policy that can grant the deploy account a role is read, including each ancestor's
- **THEN** its roles are those listed, on the registry, the bucket, the project's Cloud Run and the two runtime accounts, and none grants reading a secret's value or setting an IAM policy

### Requirement: Build from the private bucket's checked inputs

A deploy SHALL take the index and its RFC files from a private bucket in a Google Cloud project that
holds nothing else, and SHALL build the image on the workflow's runner with them. The build SHALL
fail unless they match the hashes committed in the repository.

#### Scenario: Inputs that match

- **WHEN** the bucket's index and RFC files match `docker/index.sha256` and `docker/rfcs.sha256`
- **THEN** the image is built with them

#### Scenario: An input that doesn't match

- **WHEN** the bucket's index or any of its RFC files differs from the committed hashes
- **THEN** the build fails and nothing is pushed or deployed

#### Scenario: Reading the bucket's readers

- **WHEN** the bucket's policy and each of its ancestors' are read
- **THEN** only the owner and the deploy account can read its objects, no service agent holds a role that can, and the bucket refuses public access

#### Scenario: Reading the inputs' project

- **WHEN** the services turned on in the bucket's project are listed
- **THEN** Cloud Storage is the only one beyond those Google turns on with it or refuses to turn off, Logging, Monitoring, Service Management and Service Usage, and nothing runs there

### Requirement: Push once and deploy by digest

A deploy SHALL push the image once and SHALL deploy both services by that image's digest. After a
deploy succeeds, the registry SHALL keep only the three newest images, and never delete an image
that a revision with traffic runs.

#### Scenario: The services after a deploy

- **WHEN** both services' serving revisions are described after a deploy
- **THEN** each runs the same image, named by digest

#### Scenario: A fourth image

- **WHEN** a deploy succeeds and the registry holds more than three images
- **THEN** the oldest are deleted until three remain, but never an image that a revision with traffic runs

#### Scenario: A failed deploy

- **WHEN** a deploy fails
- **THEN** no image is deleted

### Requirement: Prove the image on the smoke service first

A deploy SHALL first deploy the image to a smoke service, invokable only by the owner and the deploy
account, with the guards off and the smoke key. The smoke service SHALL answer one question with at
least one citation before the public service changes.

#### Scenario: A cited answer

- **WHEN** the smoke service answers the deploy's question with a citation
- **THEN** the deploy goes on to the public service

#### Scenario: No cited answer

- **WHEN** the smoke service fails to start, fails to answer or answers without a citation
- **THEN** the deploy fails, and the public service is unchanged

### Requirement: Check the public revision before it takes traffic

A deploy SHALL deploy the public service with `RFC_QA_PUBLIC=1` and the public key as a revision
with no traffic, check it through its own address, and only then move all traffic to it. Only the
first deploy, which creates the service while just the owner and the deploy account may invoke it,
SHALL give its revision traffic before the check, and SHALL check it the same way before reporting
success.

#### Scenario: Readiness reports the guards

- **WHEN** the new revision's `/ready` is read
- **THEN** it reports ready, with all three guards on

#### Scenario: Two X-Forwarded-For headers

- **WHEN** the runner asks the question again with two `X-Forwarded-For` headers, each carrying the forged entry of the opposite kind
- **THEN** it gets the same status as the question without a header

#### Scenario: A forged leading entry

- **WHEN** the runner asks a question without an `X-Forwarded-For` header, then asks again with a forged entry of the opposite kind: a served address if the first was refused, an unplaceable one if it was answered
- **THEN** the second gets the same status as the first

#### Scenario: A check fails

- **WHEN** any check of the new revision fails
- **THEN** the deploy fails, and the revision already serving keeps all the traffic

#### Scenario: The first deploy

- **WHEN** a deploy creates the public service, which Cloud Run can't create without traffic
- **THEN** the service is invokable by only the owner and the deploy account while it's checked, and a failed check fails the deploy, which says the service holds an unchecked revision

### Requirement: Leave a shutdown as found

A deploy SHALL NOT change who may invoke either service, or either service's ingress, and SHALL NOT
create, restore or change an answer model's key. When the public service exists with its ingress
not open to all, a deploy SHALL stop before changing anything.

#### Scenario: The public service is shut down

- **WHEN** a deploy starts while the public service's ingress is internal
- **THEN** it fails before it builds, pushes or deploys, saying that a deploy doesn't undo a shutdown

#### Scenario: Who may invoke after a deploy

- **WHEN** each service's IAM policy is read before and after a deploy
- **THEN** the two are the same

### Requirement: Check the guards from the owner's address

The repository SHALL hold a check, run through `gcloud run services proxy` from the owner's machine,
that a question from the owner's address is answered and that the sixth in a minute gets 429
`RATE_LIMITED` with `Retry-After`. The owner SHALL run it when the deploy is first proven and again at each
release.

#### Scenario: From a served address

- **WHEN** the owner runs the check from an address in the US or Canada
- **THEN** the first question is answered with a citation, the next four are each answered with a 200, and the sixth gets 429 `RATE_LIMITED` with `Retry-After`

#### Scenario: Already limited

- **WHEN** the owner's address already has questions counted in the last minute
- **THEN** the check says so and fails, rather than reporting a wrong limit

### Requirement: Keep identifiers and answers out of public logs

A deploy's log SHALL NOT show the project's ID or number, the federation provider, the deploy
account, the bucket, a service's address, an answer's text or a visitor's address. Each identifier
SHALL be one of the release environment's secrets, so that GitHub masks it.

#### Scenario: Reading a deploy's log

- **WHEN** a deploy's log is read on GitHub
- **THEN** each check shows its outcome only, and every identifier appears masked or not at all

### Requirement: Pin every action by commit

The deploy workflow SHALL name each action it uses by full commit SHA, with the version in a comment,
and SHALL ask only to read the repository's contents and to get an identity token.

#### Scenario: Reading the workflow

- **WHEN** the workflow's `uses:` lines and permissions are read
- **THEN** each action is named by a 40-character commit SHA, and the only permissions are `contents: read` and `id-token: write`
