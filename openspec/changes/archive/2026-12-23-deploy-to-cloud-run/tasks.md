# Tasks

## 1. The deploy's checks

- [x] 1.1 Choose the checks' question, as design decision 7 and its open question say: a short
  golden-set question that the 2026-12-16 index answers with a citation. Verify with one answer
  through the local `rfc-serve`, with the owner's approval for that paid call.
- [x] 1.2 Add `scripts/check_deploy.py BASE_URL {smoke,guards,limits}`, using only the standard
  library, with the checks of design decision 7. It sends `RFC_QA_ID_TOKEN` as a bearer token when
  set, prints one line per check with its outcome and status, and exits nonzero on any failure.
  Verify with tests in `tests/scripts/test_check_deploy.py` against a local stand-in server:
  - each check passing;
  - each way each check fails, including an answer without a citation, a guard reported off, a
    forged entry that changes the status in one header or in two, and a 429 before the sixth
    question;
  - two `X-Forwarded-For` headers reach the stand-in as two;
  - the forged entry's kind follows the first status;
  - the token is sent only when set;
  - no answer text, address or URL is printed.

## 2. Pruning the registry

- [x] 2.1 Add `scripts/prune_images.py`, which reads the registry's images as JSON on stdin and the
  digests in use as arguments, and prints the digests to delete, as design decision 8 says. Verify
  with tests that it deletes nothing at three images or fewer, the oldest beyond three otherwise, and
  never a digest in use, even when it is among the oldest. Also verify that bad JSON exits nonzero
  and prints nothing.

## 3. The workflow

- [x] 3.1 Add `.github/workflows/deploy.yml` with design decisions 1, 5, 6 and 9:
  - the trigger, the environment, the permissions, the concurrency and the timeout;
  - the check that the tag is on `main`;
  - federation through `google-github-actions/auth` and `setup-gcloud`, with one ID token per
    service, its audience that service's URL;
  - the shutdown check before the build;
  - the download, the build and the push;
  - the smoke deploy and its check;
  - the public deploy as a candidate with no traffic, or with traffic when it creates the service,
    whose failed check says that the service holds an unchecked revision;
  - the guard checks, the promotion, the tag's removal and the pruning.

  Name each action by full commit SHA with its version in a comment, and take every identifier
  from the environment's secrets. Verify with `actionlint` if it's available, and with the test in
  3.2.
- [x] 3.2 Add `tests/test_deploy_workflow.py`, which reads the workflow as text. Verify that it
  fails when:
  - an action isn't pinned by a 40-character SHA;
  - a trigger other than `v*` tags is added;
  - the job isn't bound to `release`;
  - a permission beyond `contents: read` and `id-token: write` is asked;
  - a deploy command passes `--allow-unauthenticated`, `--no-allow-unauthenticated` or `--ingress`;
  - the shutdown check comes after the build;
  - an identifier is written in the file rather than taken from a secret.

  Also verify that it passes on the workflow as written.

## 4. Docs

- [x] 4.1 Update `docs/cloud-run.md`:
  - **The project:** turn on `sts` and say why.
  - **Checking the grants:** extend it to the inputs' project and its bucket, both runtime
    accounts, `rfc-qa-deploy` and the federation pool.
  - **New sections for CD's setup:**
    - the inputs' project, its bucket and the upload, and why the bucket isn't in the service's
      project;
    - a runtime account for each service, each reading only its own key;
    - the deploy account and its grants;
    - federation;
    - the public key's secret, made from a key the owner creates in the console;
    - the `release` environment and its secrets;
    - the tag ruleset, with the owner as its only bypass actor.
  - **Two services:** the deploy section describes the smoke service and the public service.
  - **The owner's checks:** a section on checking the guards from the owner's address through the
    proxy.
  - **The teardown:** both services, the bucket's objects, the pool and the deploy account, and
    deleting the inputs' project.
  - **The public workspace:** replace "CD creates the public service's key" with the key the owner
    creates by hand, since the Admin API can't create keys.

  Verify that the docs tests pass, and that no command names the owner's project, account,
  repository or key.
- [x] 4.2 Update `docs/releasing.md`: pushing the tag starts the deploy, which waits for the owner's
  approval in `release`. A release candidate tag, such as `v0.8.0-rc.1`, deploys without a GitHub
  release. Verify that the docs tests pass.
- [x] 4.3 Update `docs/roadmap.md`:
  - change 6 becomes CD to Cloud Run, with the guard checks split between the runner and the
    owner's address;
  - a new change 7 is the Azure Container Apps proof, added to the same workflow;
  - going public becomes change 8 and the release change 9;
  - update every reference to the old numbers.

  Verify that the docs tests pass.
- [x] 4.4 Update `ARCHITECTURE.md`:
  - **The private deploy overview:** CD from a release tag.
  - **A workflow section on deploying a release:** the steps of design decision 6.
  - **Command lines:** the two scripts.
  - **New key decisions, as `New`, linking this change's design:**
    - a release tag deploys through an approved environment and federation, with no stored
      credential;
    - the public revision is checked with no traffic before it serves;
    - the guard checks that depend on location run from the owner's address.

  Verify that no existing row, Last reviewed date or the check line changed.
- [x] 4.5 Add to `CHANGELOG.md` under [Unreleased]:
  - **Added:** the deploy workflow on release tags, `scripts/check_deploy.py` and
    `scripts/prune_images.py`.
  - **Changed:** the Cloud Run guide's CD setup, and its note that the public key is made by hand.

  Verify that the docs tests pass.

## 5. Cloud and GitHub setup

Each task runs only with the owner's approval, one batch at a time, and records nothing that
identifies the project in the repository.

- [x] 5.1 Turn on `sts.googleapis.com` in the service's project. Verify that its services list
  holds only the allowed services, without Cloud Storage, Cloud Build or Container Scanning.
- [x] 5.2 Create the inputs' project of design decision 4 in the same organization and billing
  account, and turn off every default service but Cloud Storage's and those the spec allows. Run the
  guide's grant check on it, then create the bucket and upload the 2026-12-16 index and its RFC
  files. Verify:
  - the services list holds only the allowed services;
  - the project's policy grants no service agent a role that can read objects;
  - the objects' SHA-256 match `docker/index.sha256` and `docker/rfcs.sha256`;
  - the bucket refuses an unauthenticated read.
- [x] 5.3 Create `rfc-qa-smoke-run`, grant it read on `anthropic-api-key`, and remove
  `rfc-qa-run`'s read grant on that secret. Verify that the secret's policy names
  `rfc-qa-smoke-run` only.
- [x] 5.4 Create `rfc-qa-deploy`, its grants from design decision 3, and the pool, the provider and
  the binding from decision 2. Verify by reading each policy that the account holds only those
  roles, and that the provider's condition names the repository's ID, `release` and tags.
- [x] 5.5 The owner creates the public key in `rfc-qa-public` and stores it in the secret
  `anthropic-public-key` with `read -rs`. Then grant `rfc-qa-run` read on it. Verify that the
  workspace lists one active key and that the secret's policy names `rfc-qa-run` only.
- [x] 5.6 Create the `release` environment, with the owner as required reviewer, a deployment policy
  of `v*` tags and the identifiers as secrets. Create the tag ruleset on `refs/tags/v*` through the
  API, with the owner as a `User` bypass actor and no other. Verify with `gh api` that the
  environment's policy and reviewer, and the ruleset's target, rules and bypass list, are as design
  decision 1 says. If GitHub refuses the user, stop and update the spec's bypass scenario to the
  fallback of decision 1 before going on.
- [x] 5.7 Run the guide's whole grant check again, both projects included. Verify:
  - each reader of the registry, the bucket and the secrets is one the image's boundary allows;
  - each runtime account reads only its own key;
  - only the owner and `rfc-qa-deploy` can invoke the services.

## 6. Integration

- [x] 6.1 Run the whole suite with the install tests, pre-commit on all files, `npm run check` and
  `openspec validate deploy-to-cloud-run --strict`. Confirm that no new dependency was added and the
  lock is unchanged. Verify that all pass.

## 7. The proof, after merge

- [x] 7.0 `v0.8.0-rc.1` created both services, and failed only the two-header check: Cloud Run gave
  the server one header. Change that check to expect the plain question's status with the forged
  entry in both headers, as the design's Risks say, in a pull request of its own before the next
  deploy. Verify with the tests of task 1.2.
- [x] 7.1 The owner pushes `v0.8.0-rc.2` on `main` and approves the deploy. Verify that:
  - the run passes, with `rfc-qa`'s new revision checked as the candidate and then given the
    traffic;
  - both services run the pushed digest;
  - `rfc-qa`'s `/ready` reports the three guards on;
  - each service's IAM policy is as before;
  - the log shows no identifier unmasked and no answer text.
- [x] 7.2 The owner runs `scripts/check_deploy.py limits` through `gcloud run services proxy rfc-qa`.
  Verify that the first question is answered with a citation and the sixth gets 429 `RATE_LIMITED`.
- [x] 7.3 Set `rfc-qa`'s ingress to internal, push `v0.8.0-rc.3` and approve it. Verify that it
  fails at the shutdown check, before building, and leaves both services unchanged. Then set ingress
  back to all.
- [x] 7.4 Record what the proof found in `docs/cloud-run.md`'s measurements, including what Cloud
  Run does with two `X-Forwarded-For` headers, and in this design. Verify that the docs tests pass.

## Workflow follow-up

- The plan is reviewed on this change's pull request before apply. Apply then runs on the same
  branch, so the pull request grows to hold the code.
- After apply, the owner reviews the code and CI runs on the pull request. Changes before group 7
  are made in the active change.
- This change departs from the normal flow, because a deploy can be proven only once the workflow
  is on `main`. The pull request carries the `merge-before-archive` label, and the owner merges it
  once groups 1 to 6 are done and CI passes.
- Group 7 then runs on `main`'s workflow. Its results and the archive go on a new branch, whose
  pull request is the last step. The archive's commit repoints ARCHITECTURE.md's links to this
  change's archived design. The owner merges it while CI passes.
