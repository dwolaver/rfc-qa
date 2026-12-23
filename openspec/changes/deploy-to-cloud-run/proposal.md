# Proposal

## Why

Step 8 ends with a public link, and the roadmap has a release deploy it, not hands. Change 3 deployed
the fixture image by hand, and change 5 built the guards that the public service needs, proven in
tests only. This change, the sixth of step 8, deploys each release to Cloud Run automatically. It
also proves the guards on the platform before change 9 opens the link. The Azure proof that the
scoping design put in the same change is now change 7, so that this one stays small enough to review
and an Azure failure never holds it up.

## What Changes

- **A deploy on each release tag:** a new workflow runs when a `v*` tag is pushed, and waits for the
  owner's approval in a `release` environment that admits only those tags. A tag ruleset lets only
  the owner create, move or delete them, and the workflow stops unless the tagged commit is on
  `main`. The owner is the ruleset's only bypass actor. Its actions are pinned by commit SHA.
- **No stored cloud credential:** the workflow signs in to Google Cloud through Workload Identity
  Federation. Only this repository's `release` environment, on a tag, may act as a new deploy
  account, `rfc-qa-deploy`. That account can push and delete images in the one registry, read the
  one bucket, deploy and invoke the two services, and run them as their runtime accounts. It can't
  read a key or change who may invoke a service.
- **The index from a private bucket:** the owner uploads the real index and its 59 RFC files to a
  bucket in a project of its own, which runs nothing else. So no service agent of the main project
  can read them. The workflow downloads them and builds the image on GitHub's runner. The
  Dockerfile already fails unless they match the hashes committed in `docker/index.sha256` and
  `docker/rfcs.sha256`. This is the real index's first push.
- **Built once, deployed by digest:** the image is pushed once, and both services run that digest.
  After a successful deploy the workflow deletes all but the newest three images.
- **Smoke first:** `rfc-qa-smoke`, IAM only, with the guards off and the smoke key, must answer one
  question with a citation before the public service changes.
- **Then the public service, checked before it serves:** `rfc-qa` runs with `RFC_QA_PUBLIC=1` and
  the public key. The new revision gets no traffic until the runner has checked it through its tag's
  address. `/ready` must report all three guards on, and a forged leading entry must get the same
  status as no forged entry, both in one `X-Forwarded-For` header and in two. Only then does it take
  the traffic. The one exception is the first deploy. Cloud Run can't create a service with no
  traffic, so that revision takes the traffic first and is checked before the deploy succeeds.
  Only the owner and the deploy account can invoke it then, and visitors can't reach the service
  until change 9 opens it.
- **A deploy doesn't undo a shutdown:** the workflow never changes who may invoke a service or its
  ingress. It stops before changing anything when the public service's ingress isn't open. The keys
  are made by hand, so it never makes or restores one.
- **The checks that need a US address run on the owner's machine:** a script, run through
  `gcloud run services proxy`, checks that a question from the owner's address is answered and that
  the sixth in a minute gets 429 `RATE_LIMITED`. The owner runs it when proving this change and
  again at the release. GitHub doesn't promise where its runners are, so the runner can't make
  these checks.
- **The public key, by hand:** Anthropic's Admin API can't create keys, so the owner creates the
  public key in the `rfc-qa-public` workspace and puts it in a second secret. The guide's claim that
  CD creates it is corrected.
- **A runtime account for each service:** `rfc-qa` runs as `rfc-qa-run`, which reads only the public
  key's secret. `rfc-qa-smoke` runs as a new `rfc-qa-smoke-run`, which reads only the smoke key's
  secret. So neither service can read the other's key.
- **Public logs stay clean:** the repository is public, and so are its workflow logs. The project's
  ID and number, the federation provider, the deploy account and the bucket are the environment's
  secrets, so GitHub masks them. The checks print outcomes, never an answer's text, an address or
  a URL.

## Capabilities

### New Capabilities

- `continuous-deployment`: how a release reaches Cloud Run: the tag and the approval that start it,
  the federated identity and its grants, the inputs from the bucket in its own project, the build
  and the registry's
  three images, the smoke service, the public service's checked candidate and its promotion, what a
  deploy leaves alone, and the checks the owner runs from their own address.

### Modified Capabilities

- `cloud-deployment`: two services instead of one; the project's services gain the Security Token
  Service; the deploy account joins who may invoke the services; each service runs as its own
  account, which reads only its own key's secret; each revision keeps at most one instance, with a
  second only
  while a new public revision is checked; the guide covers CD's setup, the owner's checks and the
  wider teardown; and the public workspace holds the one key the owner creates, kept only in its
  secret.

## Impact

- **Workflow:** a new `.github/workflows/deploy.yml`. CI's workflows are unchanged and keep their
  tags; pinning them by SHA is left to a change of its own.
- **Scripts:** a new `scripts/check_deploy.py`, using only the standard library, with the smoke, guard
  and limit checks; and a small script that chooses which images to delete. Both have tests, and a
  test checks the workflow's trigger, environment, permissions and pins.
- **Docs:** `docs/cloud-run.md` (CD's setup, a release, the owner's checks, the teardown, and the
  public key corrected), `docs/releasing.md` (pushing the tag starts the deploy), `docs/roadmap.md`
  (the Azure split and the new numbering), `ARCHITECTURE.md` and `CHANGELOG.md`.
- **No code change** to the package or the image, and **no new dependency**.
- **Cloud and GitHub setup:** the owner approves each batch before it runs:
  - turning on the Security Token Service;
  - the inputs' project, its bucket and the uploads;
  - the smoke service's runtime account, and moving the smoke key's read grant to it;
  - the deploy account, its grants and federation;
  - the public key's secret;
  - the `release` environment and its secrets;
  - the tag ruleset.

  The owner creates the public key in the Claude Console.
- **Cost:** a deploy makes one answer with the smoke key, and at most three with the public key. The
  owner's check makes about six. Together that's a few cents. Storage for three images in the
  registry and one index in the bucket costs well under a dollar a month, and idle services cost
  nothing.
- **Merged before archive:** a deploy can be proven only once the workflow is on `main`. So the
  owner merges first, then pushes `v0.8.0-rc.1`. The archive follows the proven deploy, and the
  pull request carries the `merge-before-archive` label.
- **Out of scope:**
  - the Azure proof (change 7);
  - the terms page, the recorded demo and the runbook (change 8);
  - opening public access and the release itself (change 9);
  - pinning CI's actions by SHA.
