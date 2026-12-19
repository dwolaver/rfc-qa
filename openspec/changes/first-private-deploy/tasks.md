# Tasks

Commands that create, push, deploy or make a paid call are run only with the owner's approval, each
batch at a time. No task names the owner's project ID, project number, account or key in a file in
the repository.

## 1. The owner's steps in the consoles

- [ ] 1.1 The owner creates the smoke workspace in Anthropic's console with a $1 monthly spend limit,
  and a key in it. Verify in the console that the workspace shows the limit and the key exists. The
  key isn't pasted anywhere yet.
- [ ] 1.2 The owner confirms that the budget email covers all projects at $10. Verify in the
  console's Budgets & alerts.

## 2. The probe

- [ ] 2.1 Extend `tests/fake_anthropic.py` as design decision 6 says: the `HANG`, `TRICKLE` and
  `WAIT` markers, `GET /tries` and `GET /headers`, with their durations settable for tests, and the
  docstring updated. Verify that new tests run each marker against it locally with short durations,
  and that the image tests' behaviour is unchanged.
- [ ] 2.2 Add `docker/probe/Dockerfile`: the fake on the image's Python base, pinned by the same
  digest, listening on Cloud Run's port. Add a test that the two digests match. Verify that the probe
  builds for `linux/amd64` and answers `/ready` locally.

## 3. The project and its grants

- [ ] 3.1 Create the project with `gcloud` in the owner's organization, link billing, and turn on
  only Cloud Run, Artifact Registry and Secret Manager. Record by name each service Google turns on
  with them. Verify that the whole list of turned-on services matches that allowed list, with
  nothing else, and so with neither Cloud Build nor Container Scanning.
- [ ] 3.2 The owner moves the existing spend cap to Cloud Run in this project at $10, or makes a new
  one if it can't be moved. Verify in the console. Record the cap's launch stage.
- [ ] 3.3 Create a Docker repository in `us-central1`, the runtime service account, and the key's
  secret, with the key entered by the owner at a prompt (`--data-file=-`). Grant the runtime account
  access to the secret only. Verify, from the secret's IAM policy and the policy of each ancestor
  that `gcloud projects get-ancestors` lists, that no grant lets anyone but the owner and the runtime
  account read it, a service agent included.
- [ ] 3.4 Check every grant that allows reading the repository: the repository's IAM policy, the
  policy of each ancestor that `gcloud projects get-ancestors` lists (the project, any folder and the
  organization), and the service agents and default service accounts that exist. Verify that each
  grant is to one of the image's four allowed readers, and record what was found. Stop if any isn't.
- [ ] 3.5 Start `docs/cloud-run.md`: what it's for, then the commands of 3.1 to 3.4, with the
  project ID as a variable. Link it from the README and from `docs/docker.md`. Verify that the docs
  tests pass.

## 4. The first push and the private service

- [ ] 4.1 Build the fixture image with the `image` job's commands and the probe from 2.2. Point
  Docker's credential helper at the one registry host, check the grants again as in 3.4, then push
  both. Verify that the repository lists both by digest.
- [ ] 4.2 Deploy `rfc-qa` as the spec says: IAM only, at most one instance, CPU only during
  requests, second-generation environment, 2 vCPU and 2 GiB, port 8000, a startup check on
  `/health`, the runtime account, and the key from the secret. Verify, from the service's IAM policy
  and each ancestor's, that only the owner holds a role that can invoke it, with no
  `allUsers`, `allAuthenticatedUsers`, group or other account. Verify that a request without a
  token is refused, and that `/health` and `/ready` return 200 through `gcloud run services proxy`.
- [ ] 4.3 With the owner's approval, ask one question through the proxy. Verify that it's answered
  with a source, and record the time.
- [ ] 4.4 Create a second runtime account, for `rfc-qa-faults`, with no grants. Deploy the probe
  publicly and `rfc-qa-faults` privately as that account, with the probe's address and a dummy key,
  as design decision 7 says. Verify that `rfc-qa-faults` gives the fake's answer, that neither
  service's configuration holds the real key, and, from the policies read in 3.3, that the second
  account can't read the key's secret.
- [ ] 4.5 Add 4.1 to 4.4 to the guide: the push, the deploy, reaching the service, and the warning
  about the key and stand-ins. Verify that the docs tests pass.

## 5. The measurements

Each task records its results, with the date, under "Measured" in design.md.

- [ ] 5.1 The visitor's address, by design decision 10. Verify that the entry Cloud Run appends is
  named, and that forged headers were tried.
- [ ] 5.2 Work after the 504: three `HANG` runs, then a `TRICKLE` and a `WAIT` run. Verify that the
  arrival times of each try, idle and after the next request, are recorded.
- [ ] 5.3 Decide from 5.2 whether a hard deadline is needed, by design decision 10's rule. If it is,
  add the fix as a change of its own to `docs/roadmap.md`, before change 4. Verify that the decision
  and its reason are recorded.
- [ ] 5.4 Cold start: three runs from an idle service, with the owner's approval for each answer. Also
  record the supervisor's thread count and the memory used. Verify that the times to `/ready` and to
  the first answer are recorded as a range.
- [ ] 5.5 Probes and billing: an idle hour's billable instance time. Verify that it's recorded.
- [ ] 5.6 The request log: one entry's fields and the log bucket's retention. Verify that what it
  keeps about a visitor, and for how long, is recorded.
- [ ] 5.7 Anthropic's wait at 10 requests a minute: record it if a real call met a 429, or that none
  did. Verify that the row is filled in.
- [ ] 5.8 Add to the guide what change 4 to 7 rely on: the address entry, the cold start, work after
  the 504, and the request log. Verify that the docs tests pass.

## 6. The spend cap and the cleanup

- [ ] 6.1 Delete the probe and `rfc-qa-faults`, and both services' images from the repository.
  Verify that the services list shows only `rfc-qa`.
- [ ] 6.2 Try the spend cap, as design decision 9 says: set it to the lowest amount the console
  allows, record what stops and when, then set it back to $10. Verify that it reads $10 again and
  that the finding is recorded.
- [ ] 6.3 Delete `rfc-qa` and the fixture image. Keep the project, the repository, the runtime
  account, the secret and the cap for change 5. Verify that no service runs and the repository is
  empty.
- [ ] 6.4 Finish the guide: what reaching the spend cap does, the teardown just done, and deleting
  the whole project. Verify that the docs tests pass, and that no file names the owner's project ID,
  project number or account.

## 7. Project documents

- [ ] 7.1 Update `docs/roadmap.md`: mark change 3 done in step 8, with the findings that change 4 and
  change 5 depend on. Verify that each "still unverified" row the scoping change gave change 3 is
  answered there or in the guide.
- [ ] 7.2 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill: where
  the service is deployed, and the guide. Add as `New` a key decision that the service runs on Cloud
  Run in a project of its own, private by IAM until the public deploy, linking this change's design.
  Verify that no other row, Last reviewed or the check line changed.
- [ ] 7.3 Add to `CHANGELOG.md` under [Unreleased]: Added, the guide to deploying on Cloud Run.
  Verify that the docs tests pass.

## 8. Integration

- [ ] 8.1 Run the whole suite with the install tests, pre-commit on all files, `npm run check`, the
  `image` job's commands and `openspec validate first-private-deploy --strict`. Confirm that `src/`,
  the `Dockerfile`, `query.toml` and the lock are unchanged. Verify that all pass.

## Workflow follow-up

- The plan is reviewed on this change's pull request before apply. Apply then runs on the same
  branch, so the pull request grows to hold the guide, the probe and the findings.
- After apply, the owner reviews the code and CI runs on the pull request. Changes before archive
  are made in the active change.
- The archive is the last step on the same branch. Its commit repoints ARCHITECTURE.md's links to
  this change's archived design.
- The owner merges while CI still passes, so the code, specs and archive land as one commit on
  main.
- The project, the repository, the runtime account, the secret and the spend cap stay for change 5.
