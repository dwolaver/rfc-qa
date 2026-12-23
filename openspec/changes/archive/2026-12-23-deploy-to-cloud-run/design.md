# Design

## Context

Change 3 left the project ready to deploy again. It holds:
- the empty registry `rfc-qa`;
- the runtime account `rfc-qa-run`, which reads the smoke key's secret;
- the secret `anthropic-api-key`, holding the smoke key;
- the $10 spend cap.

It also turned off the `storage` service, keeping `storage-api` and `storage-component`, which Cloud
Run needs. `iamcredentials` is on, turned on with IAM. The guide records that the Container Registry
service agent's project role can read objects in the project's buckets.

Change 3 measured these facts about Cloud Run:
- It appends the visitor's address as the last `X-Forwarded-For` entry.
- A cold start takes 38 to 53 s.
- An idle service costs nothing.
- The spend cap pauses the service about 5 minutes after it's reached.

The Dockerfile already checks an index and its RFC files against `docker/index.sha256` and
`docker/rfcs.sha256`. It takes them from the build contexts `index` and `rfcs`, so a build on any
machine with the right files gives the same checked image.

The scoping design (`openspec/changes/archive/2026-12-17-scope-cloud-cd/design.md`, decisions 1 and
8) settled the outline:
- a release tag triggers the deploy;
- an approved environment and OIDC, with no stored credential;
- actions pinned by SHA;
- the inputs from a private bucket, checked against committed hashes;
- built once and copied by digest, with three images kept;
- a smoke service before the public one;
- a deploy never undoes a shutdown;
- merged before archive.

Change 5 committed the country list, so the bucket no longer holds it. See proposal.md for why this
change is Cloud Run only.

## Goals / Non-Goals

**Goals:**
- A pushed release tag, once the owner approves it, ends with both services on one new digest, or
  fails with the public service as it was.
- Every check change 5 left to CD runs on Cloud Run: on every deploy where the check doesn't
  depend on where its caller is, and from the owner's address where it does.
- Nothing in the public repository or its logs identifies the project or carries RFC text.

**Non-Goals:**
- Rolling back to an older image. The owner can move traffic back by hand, as the guide says.
- Deploying from a branch or a pull request, or a staging environment beyond the smoke service.
- Monitoring the running service, which is step 9.
- Changing the package, the image or CI.

## Decisions

### 1. One workflow, one job, gated by a release environment

`.github/workflows/deploy.yml` runs on `push: tags: ['v*']`, in a single job bound to the environment
`release`:
- **The environment:** the owner is its required reviewer, and its deployment policy admits only `v*`
  tags. Self-review is allowed, since the owner is the only maintainer.
- **The tag ruleset:** a repository ruleset on `refs/tags/v*` restricts creating, updating and
  deleting such tags. Its only bypass actor is the owner, named as a user. GitHub's settings page
  offers only roles, teams and apps, but its rulesets API accepts `actor_type: User`, so the ruleset
  is created through the API. If GitHub refuses a user on a personal repository, the fallback is
  the repository admin role, with a check that no collaborator holds admin. That changes the spec's
  bypass scenario, so it's settled in this change before the merge. Either way, a bypassed tag still
  needs the owner's approval in `release`.
- **The first step:** it checks out with full history and stops unless the tag's commit is an
  ancestor of `origin/main`. A ruleset can't require that.
- **Concurrency:** one group, `deploy`, without cancelling, so two tags never deploy at once.

The job runs on `ubuntu-24.04` with a 60-minute timeout. Its permissions are `contents: read` and
`id-token: write` only.

*Alternatives:* deploying on publishing a GitHub release. That ties the deploy to a second manual
step and to the release's notes, and the rc tag that proves this change has no release. A
`workflow_dispatch` trigger would let any ref deploy, which the environment's tag policy would then
have to catch.

### 2. Federation admits one repository's release environment

The setup:
- a workload identity pool `github`;
- an OIDC provider `rfc-qa` trusting `token.actions.githubusercontent.com`;
- an attribute condition requiring the repository's immutable ID, `environment == 'release'` and
  `ref_type == 'tag'`.

A principal set on the repository's ID is granted Workload Identity User on `rfc-qa-deploy`. The
exchange needs the Security Token Service, `sts.googleapis.com`, which joins the allowed services.
The workflow uses `google-github-actions/auth` to get an access token for gcloud and docker. Cloud
Run accepts an ID token only for the service it was issued for, so the workflow gets one ID token for
each service, right after deploying it, with that service's URL as its audience and the account's
email among its claims, from a further `auth` step. The candidate's checks use the public service's
token at the candidate's tag URL.

*Alternative:* direct federation to the resources without a service account. It works for some
roles, but Cloud Run's deploy needs to act as each runtime account, and an account makes the
grants easy to read in one place.

### 3. The deploy account's grants

| Role | On | For |
| --- | --- | --- |
| Artifact Registry Repository Administrator | the repository `rfc-qa` | push, list, and delete old images; it can't set the repository's policy |
| Storage Object Viewer | the bucket, in the inputs' project | download the inputs |
| Cloud Run Developer | the project | create and update the two services, read their ingress; it can't set IAM policies |
| Cloud Run Invoker | the project | the checks on both services |
| Service Account User | `rfc-qa-run` and `rfc-qa-smoke-run` | deploy revisions that run as them |

Cloud Run roles go on the project because the first deploy creates the services. The project runs
nothing else, so that's no wider in practice. Nothing grants Secret Manager: a deploy names a
secret's version, and the service's runtime account reads it when an instance starts.

Each service runs as its own account, which reads only its own key:

| Service | Runs as | Reads |
| --- | --- | --- |
| `rfc-qa` | `rfc-qa-run` | `anthropic-public-key` |
| `rfc-qa-smoke` | `rfc-qa-smoke-run`, new | `anthropic-api-key`, the smoke key |

`rfc-qa-run`'s read grant on `anthropic-api-key` moves to `rfc-qa-smoke-run`, so code running in
the public container can't read the smoke key, nor the smoke container the public one.

*Alternative:* one account reading both secrets. That's one account fewer, but it lets either
service read the other's key.

*Alternative:* the Writer role on the registry and pruning by hand. Deleting needs the repository
administrator role, which still can't change who may read the registry.

### 4. The bucket, in a project of its own

In the service's project, the Container Registry service agent's project role can read objects in
any bucket. That agent belongs to neither the registry nor the runtime the image's boundary allows.
So the bucket lives in a second project, the inputs' project. It is in the same organization and
billing account, and holds nothing else.

**The inputs' project:**
- It has only Cloud Storage, `storage.googleapis.com`, turned on, beyond what Google turns on with
  it or refuses to turn off, and Logging, Monitoring, Service Management and Service Usage.
- A new project's other default services are turned off, as the guide does for the main project.
- No Cloud Run, no registry, and so no service agent with a role on its objects. The grant check
  reads its policy to prove that.
- The service's project keeps Cloud Storage off. Only the Security Token Service joins its allowed
  services.

**The bucket:**
- It is in `us-central1`, with uniform access and public access prevention enforced, and no
  versioning.
- Only `rfc-qa-deploy` holds a role on it. The owner reads it through the project's Owner role.
- Its objects are `index/index.db` and `index/rfcs/rfcN.txt`, the files the hashes name.
- The owner uploads them from their machine with `gcloud storage cp`, and replaces them when a new
  index is listed in `docker/index.sha256`.

*Alternative:* the bucket in the service's project, with an IAM deny policy against every reader but
the owner and the deploy account. That needs a deny-admin role at the organization, and it's not
certain that deny policies bind Google's own service agents. A project of its own needs neither.

A change to the index is a commit to the hash lists plus an upload. A tag whose lists don't match
the bucket fails at the build, before anything is pushed.

### 5. Build on the runner, push once, deploy by digest

The workflow mirrors CI's image job:
- it builds the `base` stage, then the image, with the contexts `index` and `rfcs` pointing at the
  downloaded files;
- it tags the image `$REPO/rfc-qa:<tag>` and pushes it;
- it reads the pushed digest.

Every deploy after that names `rfc-qa@sha256:…`. No image tests run on the real-index image:
- the same commit's CI already built and tested the Dockerfile with the fixture index;
- the smoke service's cited answer is the real-index check;
- the test suite's expectations are the fixture's.

### 6. The order: shutdown check, smoke, candidate, promote, prune

```
  tag on main? --no--> fail
       |
  rfc-qa exists with ingress != all? --yes--> fail: a deploy doesn't undo a shutdown
       |
  download, build, push            (a hash mismatch fails here)
       |
  deploy rfc-qa-smoke (traffic)    guards off, smoke key
  check_deploy.py smoke            /ready ready; one question answered with a citation
       |
  deploy rfc-qa --no-traffic --tag=candidate     RFC_QA_PUBLIC=1, public key
  check_deploy.py guards <candidate URL>
       |
  update-traffic: candidate's revision 100%, remove the tag
       |
  prune the registry to the newest 3
```

The shutdown check comes first, so a shut-down service costs no build. The first deploy creates
`rfc-qa`, which can't be created with no traffic. The workflow creates it with traffic and checks it
the same way: it's IAM only, so no visitor can reach it in between.

Both services keep change 3's flags:
- `--max-instances=1 --cpu-throttling --no-cpu-boost`;
- gen2, 2 vCPU and 2 GiB;
- the startup check on `/health`;
- `--service-account`, set to each service's own runtime account from decision 3.

The deploy passes neither `--allow-unauthenticated` nor `--no-allow-unauthenticated`, nor
`--ingress`, so a deploy never touches them. Cloud Run Developer can't set an IAM policy anyway.
Keys are named `secret:latest`, so a key the owner rotates needs no workflow change.

*Alternative:* deploying the public service with traffic and redeploying the old digest on failure.
A failed check would then have served visitors for minutes once the link is public. The candidate
costs at most one extra instance during the check.

### 7. The checks: one standard-library script, two callers

`scripts/check_deploy.py BASE_URL CHECK` uses only Python's standard library, so the runner needn't
install the package. An identity token, when given in `RFC_QA_ID_TOKEN`, goes in an `Authorization`
header. Through the proxy, none is needed. It prints one line per check, with the outcome and the
status, never an answer's text, an address or the URL. Its checks:

- **`smoke`:** `/ready` reports ready. One fixed question from the golden set is answered with at
  least one citation.
- **`guards`:**
  - `/ready` reports ready with `behind_proxy`, `region_check` and `visitor_limits` all true.
  - The forged entry: the question is asked plainly, and its status noted. It's asked again with a
    leading `X-Forwarded-For` of the opposite kind: if the first was answered, `192.0.2.1`, which no
    country list places; if it was refused, the first address of the committed served list. Both
    statuses must match.
  - Two headers: the question is asked a third time with two `X-Forwarded-For` headers, sent with
    `http.client` so both reach the wire, each carrying that same forged entry. The status must
    match the plain question's too. Cloud Run passes the server one header with its own entry last,
    as rc.1 showed (see Risks), so the visitor's text must change nothing. Were two headers ever to
    reach the server, it would refuse the question, and the check would fail and need looking into.
  - That holds wherever the runner is, and costs at most three answers on the public key.
- **`limits`**, for the owner's machine:
  - `/ready` first, so that a cold start isn't counted in the minute.
  - Then the question six times, one after another. The first must be answered with a citation,
    the next four must each be answered with a 200, and the sixth must be 429 `RATE_LIMITED` with
    `Retry-After`.
  - A 429 before the sixth fails with "already limited: wait a minute".
  - It costs five answers.

The question is short and cheap to answer, chosen from the golden set's questions that the 2026-12-16
index answers with a citation: `http-status-code-429`, "How should a server tell a client it is
sending requests too fast?". All three v0.5.0 baseline runs cited its RFC first, and one answer
through the local `rfc-serve` came back with 2 citations, from about 2,000 prompt tokens and 160
answer tokens.

*Alternative:* the runner learns its own address from an outside service and checks everything. That
adds a lookup and a dependency, and from an unserved runner the limit still can't be checked.

### 8. Pruning chooses by script

`scripts/prune_images.py` reads `gcloud artifacts docker images list --format=json` on stdin, plus
the digests the two services' revisions with traffic run. It prints the digests to delete: all but
the three newest by creation time, never one in use. The deploy builds with `--provenance=false`,
so each push is one manifest rather than an index with an attestation beside it, and deleting a
version deletes the whole image, leaving no untagged child behind. Keeping the choice in a script
lets tests cover it. Artifact
Registry's cleanup policies run on Google's schedule, not at once, and can't see which digests serve
traffic.

### 9. Identifiers are environment secrets; logs show outcomes

The `release` environment holds these as secrets:
- the project's ID and number;
- the federation provider's full name;
- the deploy account's email;
- the bucket's name.

GitHub masks any secret's value wherever it appears in a log, and the run.app address holds the
project number, so the services' URLs are masked too. Commands run with `--quiet` and
`--format=value(...)` where output is needed, and the script prints no answer text. The deploy's
image carries no provenance attestation (decision 8); the tag it's pushed under names the release.

### 10. The grant check stays on the owner's machine

Reading every ancestor's policy needs roles at the organization, which the deploy account shouldn't
hold. So the guide's grant check, extended to the inputs' project, its bucket, both runtime
accounts, the deploy account and the federation pool, is run by the owner:
- before the first upload;
- before the proving tag;
- again whenever a service is turned on.

The roadmap's "CD checks every read grant" is met by the change, not by each run.

### 11. Proven after merge, with a release candidate tag

The workflow can run only from `main`'s history, so the owner merges first, with the
`merge-before-archive` label. Then:
1. The owner pushes `v0.8.0-rc.1` and approves the deploy. It created both services, and failed
   only the first form of the two-header check (see Risks). After the fix, `v0.8.0-rc.2` must pass
   every check, and, as the first deploy to an existing `rfc-qa`, prove the candidate and its
   promotion.
2. The owner runs `check_deploy.py limits` through the proxy.
3. Setting `rfc-qa`'s ingress to internal and pushing `v0.8.0-rc.3` must stop at the shutdown check,
   before building. Then the owner sets ingress back to all; the service stays IAM only.
4. The results go into the guide's measurements and this design, in the archive's pull request.

What it found, on 2026-12-23:
- `v0.8.0-rc.2`'s first run failed the smoke question with 504 `TIMED_OUT`. The server's log line
  had retrieval at 1,603 ms, then `MODEL_UNAVAILABLE`, Anthropic not answering within the 30-second
  deadline after one try, on a warm instance. `rfc-qa` was untouched. The run, started again,
  passed: the smoke answer had 2 citations; the candidate reported every guard on, and both forms
  of the forged entry got 200, as the runner's address is unplaceable; then the candidate took all
  the traffic and lost its tag. Both services ran the pushed digest, both IAM policies stayed empty,
  and the log showed no identifier unmasked and no answer text. The run took 2 min 51 s: 53 s
  building, 14 s pushing, 31 s and 17 s deploying the two services. The registry held three images,
  rc.1's, rc.2's and the failed run's build, so pruning deleted none.
- `limits` through the proxy: `/ready` reported the guards on; questions 1 to 5 were answered,
  each in 1.1 to 1.4 s with 2,002 prompt tokens and 146 to 164 answer tokens; the sixth got 429
  `RATE_LIMITED` in 2.5 ms. It took 7 s, and five answers with the public key.
- `v0.8.0-rc.3`, with ingress internal, failed at the shutdown check 12 s into the job, saying the
  service is shut down, with every later step skipped. Both services kept their revisions and the
  registry its three images. Ingress went back to all, and an anonymous request got 403 again.
- Every run's log has `gcloud`'s warning that the Cloud Resource Manager API is disabled. It's not
  among the project's services, and nothing needs it.

## Risks / Trade-offs

- [Cloud Run joins two `X-Forwarded-For` headers into one before the container sees them] → The
  two-header check then fails on the first deploy, and the candidate never takes traffic. Record
  what Cloud Run does, and drop or change the check in this change, before archive. Don't loosen
  the server. **It happened:** at `v0.8.0-rc.1`, a question with two headers, each carrying a
  served address, was answered rather than refused, so the server saw one header. The check was
  first written to expect a 403; it now sends the forged entry in both headers and expects the
  plain question's status, which tests what matters, that the visitor's text decides nothing. The
  server is unchanged.
- [The candidate's ID token is refused at its tag URL] → Cloud Run accepts the service's URL as the
  audience for its tagged URLs. If it doesn't, add the tag URL as a custom audience while applying.
  This is checked on the first proving deploy. **It held:** `v0.8.0-rc.2`'s candidate accepted the
  token at its tag's URL.
- [Five answers take longer than a minute] → Warm answers take a few seconds, and `limits` warms
  the instance first. If the sixth isn't limited because the first left the window, the check says
  so, rather than passing. On Cloud Run the six took 7 seconds.
- [The real index is pushed beyond the owner's machine for the first time] → It goes only to a
  bucket in a project of its own that only the owner and the deploy account can read, and to a
  registry that only they and the boundary's service agents can read. The grant check runs before
  the upload.
- [The first deploy gives an unchecked revision traffic] → Only the owner and the deploy account
  can invoke the service then, and public access opens only in change 9, after checked deploys. A
  failed first check fails the deploy and says the service holds an unchecked revision.
- [Logs of a public repository] → Identifiers are masked secrets, and the script prints outcomes
  only. Read the first run's log for anything unmasked before the proof is recorded. The logs of
  rc.1 and rc.2 named no identifier and held no answer text.
- [A slow answer from Anthropic fails the smoke check] → The deploy stops before the public service
  changes, and the owner runs it again. A retry inside the check would hide a real slowdown. **It
  happened** at `v0.8.0-rc.2`'s first run, and the run passed when started again.
- [GitHub-hosted runners are shared machines] → The runner holds a short-lived token and the
  index only during the job. The token can't read keys or change access.
- [The candidate briefly makes two instances] → Spend is bounded by the cap and the minutes a check
  takes. The spec allows the second only while checking.
- [A tag pushed while the bucket holds an index not yet listed] → The build fails before any push.
  The fix is the upload or the hash list, then a new tag.

## Migration Plan

Before merge, each step runs only with the owner's approval:
1. Turn on `sts` in the service's project, and check the services list.
2. Create the inputs' project, turn its default services off but Cloud Storage's, run the grant
   check, then create the bucket and upload the index and its RFC files.
3. Create `rfc-qa-smoke-run`, and move the read grant on `anthropic-api-key` from `rfc-qa-run` to
   it.
4. Create `rfc-qa-deploy` and its grants, and the pool, the provider and its binding.
5. The owner creates the public key in `rfc-qa-public`, and puts it into the secret
   `anthropic-public-key` with `read -rs`. Then grant `rfc-qa-run` read on it.
6. Create the `release` environment with the owner as its reviewer, its tag policy and its secrets,
   and the tag ruleset with the owner as its only bypass actor.
7. Run the grant check again.

After merge comes decision 11's proof. To roll back, move traffic to an earlier revision with
`gcloud run services update-traffic`. To stop deploys, disable the workflow or remove the
environment. Taking it all down follows the guide.

## Open Questions

- None left. Which golden-set question the checks ask was settled during apply: see decision 7.
