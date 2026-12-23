# Cloud Run

[Back to README](../README.md)

This guide sets up Google Cloud Run and GitHub once, by hand, with `gcloud` and `gh`, so that each
release then deploys the [Docker image](docker.md) itself, and it takes it all down again. Two
services run the image: `rfc-qa-smoke`, which proves each new image first, and `rfc-qa`, the public
service, with its [visitor guards](api.md#visitor-guards) on. Both are private until the public
deploy: only the owner and the deploy may call them. The image and its index follow the same rules as
anywhere else: they go only to a registry and a bucket in the owner's account, and the only readers
there are the four that [Docker](docker.md) lists. So every grant is checked before the first upload
and push.

Every command names its project with `--project`, so none changes `gcloud`'s defaults. Set these
first, with the owner's values:

```bash
PROJECT_ID=...         # a new, unused project ID, such as rfc-qa- and six random characters
INPUTS_PROJECT_ID=...  # a second one, for the bucket of the index and its RFCs
ORG_ID=...             # gcloud organizations list
BILLING_ACCOUNT=...    # gcloud billing accounts list
GITHUB_REPO=...        # the repository, as owner/name
GITHUB_USER=...        # the owner's GitHub login
REGION=us-central1
BUCKET="$INPUTS_PROJECT_ID-inputs"
DEPLOY="rfc-qa-deploy@$PROJECT_ID.iam.gserviceaccount.com"
```

## The project

A project of its own, used for nothing else. Create it and link billing:

```bash
gcloud projects create "$PROJECT_ID" --name="RFC QA" --organization="$ORG_ID"
gcloud billing projects link "$PROJECT_ID" --billing-account="$BILLING_ACCOUNT"
```

Turn on the five services the deploy needs. The Security Token Service, `sts`, is what lets a
GitHub workflow trade its own token for a short-lived Google one, so that no key is stored:

```bash
gcloud services enable run.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com iam.googleapis.com sts.googleapis.com --project="$PROJECT_ID"
```

A new project starts with 23 services already on, such as the BigQuery family, Dataform and Dataplex.
Each service can bring a service agent, and an agent for a service the deploy doesn't use mustn't be
able to read the registry. So turn off every default except Logging, Monitoring, Service Management
and Service Usage. `cloudapis.googleapis.com` depends on the rest, so it goes first. Don't use
`--force`: without it, Google refuses to turn off a service that another one needs.

```bash
for s in cloudapis analyticshub apptopology bigquery bigqueryconnection bigquerydatapolicy \
  bigquerydatatransfer bigquerymigration bigqueryreservation bigquerystorage cloudtrace dataform \
  dataplex datastore sql-component storage-api storage-component storage telemetry; do
  gcloud services disable "$s.googleapis.com" --project="$PROJECT_ID" || echo "kept: $s"
done
gcloud services list --enabled --project="$PROJECT_ID"
```

Cloud Run needs `storage-api` and `storage-component`, so those two are refused. Google also turns
on `containerregistry` and `pubsub` with Cloud Run and Artifact Registry, and `iamcredentials` with
IAM. That leaves 14 services:

- `run`, `artifactregistry`, `secretmanager`, `iam` and `sts`;
- `containerregistry`, `pubsub` and `iamcredentials`, turned on with them;
- `storage-api` and `storage-component`, which Cloud Run needs;
- `logging`, `monitoring`, `servicemanagement` and `serviceusage`.

Cloud Storage itself, `storage`, stays off here: the bucket of the index and its RFCs lives in
[a project of its own](#the-inputs-project-and-its-bucket). If the list shows anything else, find
out why before going on. It must never show `cloudbuild` or `containerscanning`. Cloud Build's
account can read every repository in the project, and Container Scanning's agent reads every image
pushed. Build the image outside Google Cloud, on your own machine
or GitHub's runner, and push it, and never use `gcloud run deploy --source`.

## The spend cap

In the console, under **Billing → Budgets & alerts**, make a budget with **Spend cap enforcement**,
scoped to this project and the Cloud Run service, at $10. A cap covers one project and one service.
Once Cloud Run's estimated spend reaches it, new requests are refused for the rest of the month,
unless the cap is lifted by hand.

When it was tried, with the cap set below the month's spend:

- The "service paused" email came 2 minutes later, and the service stopped 3 minutes after that.
  Spend that only reached the cap stopped nothing for 20 minutes, since billing data lags.
- Every request then got Google's own 503 page, "The service you requested is not available yet.
  Please try again in 30 seconds.", with or without a token, and none was in the request log. The
  service still reported `Ready`, so only a request shows the pause.
- Lifting the cap is a request in the console. The service answered again about 6 minutes after
  it, with a cold start, and the cap could be set again once the request completed.
- The cap counted spend that Cloud Run's free tier should cover, so expect it to measure usage at
  list price. It also sends emails at 50, 80 and 100 % of the cap.

## The inputs' project and its bucket

Each release's image is built with the index and the RFC files it was built from. They can't come
from the repository, which is public, so they wait in a private bucket, and the deploy downloads
them. The Dockerfile refuses any file that doesn't match `docker/index.sha256` and
`docker/rfcs.sha256`.

The bucket has a project of its own because, in the service's project, the Container Registry
agent's role can read objects in any bucket. That agent serves neither the registry nor the runtime
the image uses, so it mustn't be able to read the index. A project that holds only the bucket has no
such agent:

```bash
gcloud projects create "$INPUTS_PROJECT_ID" --name="RFC QA inputs" --organization="$ORG_ID"
gcloud billing projects link "$INPUTS_PROJECT_ID" --billing-account="$BILLING_ACCOUNT"
for s in cloudapis analyticshub apptopology bigqueryconnection bigquerydatapolicy \
  bigquerydatatransfer bigquerymigration bigqueryreservation bigquerystorage bigquery cloudtrace \
  dataform dataplex datastore sql-component storage-api storage-component telemetry; do
  gcloud services disable "$s.googleapis.com" --project="$INPUTS_PROJECT_ID" || echo "kept: $s"
done
gcloud services enable storage.googleapis.com --project="$INPUTS_PROJECT_ID"
gcloud services list --enabled --project="$INPUTS_PROJECT_ID"
```

BigQuery comes after the services that depend on it, which Google requires before it turns it off.
The list should show five services: `storage`, `logging`, `monitoring`, `servicemanagement` and
`serviceusage`. Turning on `storage` doesn't bring back `storage-api` or `storage-component`.

Then the bucket: in the same region, with access set on the bucket alone, public access refused,
and no older versions kept:

```bash
gcloud storage buckets create "gs://$BUCKET" --project="$INPUTS_PROJECT_ID" --location="$REGION" \
  --uniform-bucket-level-access --public-access-prevention
```

[Check the grants](#checking-the-grants) before the upload. Then upload the index and exactly the
RFC files `docker/rfcs.sha256` lists, from the data directory that built them:

```bash
DATA=~/.local/share/rfc-qa
gcloud storage cp "$DATA/index.db" "gs://$BUCKET/index/index.db"
grep -v '^#' docker/rfcs.sha256 | awk -v dir="$DATA/rfcs" '{ print dir "/" $2 }' \
  | gcloud storage cp -I "gs://$BUCKET/index/rfcs/"
```

To check what's there, download it and compare it with the lists, then check that the bucket refuses
a request without credentials:

```bash
CHECK=$(mktemp -d) && gcloud storage cp -r "gs://$BUCKET/index/*" "$CHECK/"
grep -q "^$(sha256sum < "$CHECK/index.db" | cut -d' ' -f1) " docker/index.sha256 && echo "index.db: listed"
(cd "$CHECK/rfcs" && grep -v '^#' "$OLDPWD/docker/rfcs.sha256" | sha256sum -c --quiet && ls | wc -l)
rm -r "$CHECK"
curl -s -o /dev/null -w "%{http_code}\n" "https://storage.googleapis.com/$BUCKET/index/index.db"   # 403
```

Upload again whenever a new index is listed in `docker/index.sha256`: a release whose lists don't
match the bucket fails at its build, before it pushes anything.

## The registry, the runtime accounts and the keys

A Docker repository in the same region, and an account for each service to run as, so that neither
service can read the other's key:

```bash
gcloud artifacts repositories create rfc-qa --repository-format=docker --location="$REGION" \
  --description="rfc-qa images" --project="$PROJECT_ID"
gcloud iam service-accounts create rfc-qa-run --display-name="rfc-qa runtime" \
  --project="$PROJECT_ID"
gcloud iam service-accounts create rfc-qa-smoke-run --display-name="rfc-qa smoke runtime" \
  --project="$PROJECT_ID"
```

Each service has its own Anthropic key, in a workspace of its own:

- **The smoke key,** for `rfc-qa-smoke`, in a workspace with a $1 monthly limit. It answers one
  question a release.
- **The public key,** for `rfc-qa`, in [the public workspace](#the-public-keys-workspace).

Create each key in the [Claude Console](https://platform.claude.com), in its workspace. Anthropic's
Admin API can read, rename and deactivate keys, but not create them. Each goes into Secret Manager
from a prompt, so it's in no command, file or shell history. Run each line in your own terminal,
paste the key and press Enter. Nothing is shown while you paste, and `printf %s` keeps the newline
out of the secret.

```bash
read -rs KEY && printf %s "$KEY" | gcloud secrets create anthropic-api-key \
  --replication-policy=user-managed --locations="$REGION" \
  --data-file=- --project="$PROJECT_ID"; unset KEY
read -rs KEY && printf %s "$KEY" | gcloud secrets create anthropic-public-key \
  --replication-policy=user-managed --locations="$REGION" \
  --data-file=- --project="$PROJECT_ID"; unset KEY
```

Then let each runtime account read its own key's secret, and nothing else. A new account can take a
few seconds to be known everywhere, so if this says the account doesn't exist, wait and try again.

```bash
gcloud secrets add-iam-policy-binding anthropic-api-key --project="$PROJECT_ID" \
  --member="serviceAccount:rfc-qa-smoke-run@$PROJECT_ID.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor
gcloud secrets add-iam-policy-binding anthropic-public-key --project="$PROJECT_ID" \
  --member="serviceAccount:rfc-qa-run@$PROJECT_ID.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor
```

## The deploy's account and federation

The deploy runs as an account of its own, `rfc-qa-deploy`, which can push and delete images in the
one repository, read the bucket, deploy and invoke the two services, and run them as their
accounts. It can't read a key's value or change who may invoke a service:

```bash
gcloud iam service-accounts create rfc-qa-deploy --display-name="rfc-qa deploys from GitHub" \
  --project="$PROJECT_ID"
gcloud artifacts repositories add-iam-policy-binding rfc-qa --location="$REGION" \
  --project="$PROJECT_ID" --member="serviceAccount:$DEPLOY" --role=roles/artifactregistry.repoAdmin
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" \
  --member="serviceAccount:$DEPLOY" --role=roles/storage.objectViewer
for role in roles/run.developer roles/run.invoker; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$DEPLOY" \
    --role="$role" --condition=None
done
for account in rfc-qa-run rfc-qa-smoke-run; do
  gcloud iam service-accounts add-iam-policy-binding "$account@$PROJECT_ID.iam.gserviceaccount.com" \
    --project="$PROJECT_ID" --member="serviceAccount:$DEPLOY" --role=roles/iam.serviceAccountUser
done
```

The Cloud Run roles are on the project because the first deploy creates the services. The project
runs nothing else.

No key for that account is ever made. Workload Identity Federation lets the deploy workflow trade
the token GitHub gives each run for a short-lived Google one, and only a run in this repository's
`release` environment, for a tag, may. The condition names the repository by its ID, which stays the
same if the repository is renamed or another takes its name:

```bash
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format="value(projectNumber)")
REPO_ID=$(gh api "repos/$GITHUB_REPO" --jq .id)
gcloud iam workload-identity-pools create github --location=global \
  --display-name="GitHub Actions" --project="$PROJECT_ID"
gcloud iam workload-identity-pools providers create-oidc rfc-qa --location=global \
  --workload-identity-pool=github --project="$PROJECT_ID" \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id,attribute.environment=assertion.environment,attribute.ref_type=assertion.ref_type" \
  --attribute-condition="assertion.repository_id == '$REPO_ID' && assertion.environment == 'release' && assertion.ref_type == 'tag'"
gcloud iam service-accounts add-iam-policy-binding "$DEPLOY" --project="$PROJECT_ID" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/attribute.repository_id/$REPO_ID"
```

## The release environment and the tag rule

The deploy runs in a GitHub environment, `release`, which waits for the owner's approval and admits
only `v*` tags. Its secrets are the identifiers the workflow needs. None is a credential, but the
repository is public and so is every workflow's log, and GitHub masks a secret's value wherever it
appears there.

```bash
USER_ID=$(gh api "users/$GITHUB_USER" --jq .id)
gh api -X PUT "repos/$GITHUB_REPO/environments/release" --input - <<EOF
{"reviewers": [{"type": "User", "id": $USER_ID}], "prevent_self_review": false,
 "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}
EOF
gh api -X POST "repos/$GITHUB_REPO/environments/release/deployment-branch-policies" \
  -f name='v*' -f type=tag
gh secret set GCP_PROJECT_ID --env release --repo "$GITHUB_REPO" --body "$PROJECT_ID"
gh secret set GCP_PROJECT_NUMBER --env release --repo "$GITHUB_REPO" --body "$PROJECT_NUMBER"
gh secret set GCP_INPUTS_BUCKET --env release --repo "$GITHUB_REPO" --body "$BUCKET"
gh secret set GCP_DEPLOY_ACCOUNT --env release --repo "$GITHUB_REPO" --body "$DEPLOY"
gh secret set GCP_WIF_PROVIDER --env release --repo "$GITHUB_REPO" --body \
  "$(gcloud iam workload-identity-pools providers describe rfc-qa --location=global \
  --workload-identity-pool=github --project="$PROJECT_ID" --format='value(name)')"
```

Then a ruleset, so that only the owner can create, move or delete a `v*` tag. GitHub's settings page
offers only roles, teams and apps as the ones who may bypass a ruleset; its API also takes a user:

```bash
gh api -X POST "repos/$GITHUB_REPO/rulesets" --input - <<EOF
{"name": "Release tags", "target": "tag", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}},
 "rules": [{"type": "creation"}, {"type": "update"}, {"type": "deletion"}],
 "bypass_actors": [{"actor_id": $USER_ID, "actor_type": "User", "bypass_mode": "always"}]}
EOF
gh api "repos/$GITHUB_REPO/environments/release" --jq '{reviewers: .protection_rules, policy: .deployment_branch_policy}'
gh api "repos/$GITHUB_REPO/rulesets" --jq '.[] | select(.target == "tag") | .id' \
  | xargs -I{} gh api "repos/$GITHUB_REPO/rulesets/{}" --jq '{conditions, rules, bypass_actors}'
```

## Checking the grants

Before the first upload or push, and again before any after a service is turned on, read every
policy that can grant access to a secret, the repository or the bucket. That means their own
policies, the accounts' policies, and the policy of each ancestor that `get-ancestors` lists for
either project: the project, any folder, and the organization.

```bash
for secret in anthropic-api-key anthropic-public-key; do
  gcloud secrets get-iam-policy "$secret" --project="$PROJECT_ID"
done
gcloud artifacts repositories get-iam-policy rfc-qa --location="$REGION" --project="$PROJECT_ID"
gcloud storage buckets get-iam-policy "gs://$BUCKET"
for project in "$PROJECT_ID" "$INPUTS_PROJECT_ID"; do
  gcloud projects get-ancestors "$project" --format="value(type,id)" | while read -r TYPE ID; do
    echo "== $TYPE $ID"
    case "$TYPE" in
      project)      gcloud projects get-iam-policy "$ID" ;;
      folder)       gcloud resource-manager folders get-iam-policy "$ID" ;;
      organization) gcloud organizations get-iam-policy "$ID" ;;
    esac
  done
  gcloud iam service-accounts list --project="$project"
done
for account in rfc-qa-run rfc-qa-smoke-run rfc-qa-deploy; do
  gcloud iam service-accounts get-iam-policy "$account@$PROJECT_ID.iam.gserviceaccount.com" \
    --project="$PROJECT_ID"
done
```

For each role these policies grant, see whether it can read a secret, an image or an object:

```bash
gcloud iam roles describe ROLE --format="value(includedPermissions)" | tr ';' '\n' \
  | grep -E '^secretmanager\.versions\.access|^artifactregistry\.(repositories\.downloadArtifacts|dockerimages\.get|files\.download)|^storage\.objects\.get'
```

What a correct setup shows:

- **The secrets' policies** grant Secret Accessor to one account each: `anthropic-api-key` to
  `rfc-qa-smoke-run`, `anthropic-public-key` to `rfc-qa-run`.
- **The repository's policy** grants Repository Administrator to `rfc-qa-deploy` alone.
- **The bucket's policy** grants Object Viewer to `rfc-qa-deploy`, and the bucket roles Google adds
  for the inputs' project's owners, editors and viewers, of whom there is only you.
- **The service's project's policy** grants Owner to you; Cloud Run Developer and Cloud Run Invoker
  to `rfc-qa-deploy`; and a service agent role to each of Artifact Registry, Container Registry,
  Pub/Sub and Cloud Run. Only Owner can read the secrets. The Artifact Registry and Cloud Run agents
  can read images, as the registry's and the runtime's agents. The Container Registry agent can read
  objects in this project's buckets, of which there are none, and an Artifact Registry repository
  keeps its images outside them. The Pub/Sub agent's role reads nothing.
- **The inputs' project's policy** grants Owner to you, and no role that can read objects to any
  service agent.
- **The organization's policy, and any folder's,** grant roles to you alone.
- **The accounts' policies:** `rfc-qa-run` and `rfc-qa-smoke-run` grant Service Account User to
  `rfc-qa-deploy`, and `rfc-qa-deploy` grants Workload Identity User to the repository's principal
  set alone.
- **Service accounts:** in the service's project, the three above and the Compute Engine default
  account, which Google creates with Cloud Run. Check that the default account has no role in the
  project's policy. An organization that enforces
  `iam.automaticIamGrantsForDefaultServiceAccounts` keeps it from getting Editor. If it has Editor,
  remove that role before going on. The inputs' project has no service account.

If any grant goes to someone else, stop: nothing is uploaded or pushed while anyone else can read
the bucket or the registry.

## A release

Pushing a `v*` tag on `main`, as [Releasing](releasing.md) describes, starts the deploy workflow,
`.github/workflows/deploy.yml`, which waits for the owner's approval in the `release` environment.
Once approved it:

1. Stops unless the tag's commit is on `main`.
2. Signs in through federation, then stops before changing anything if `rfc-qa`'s ingress isn't
   open to all: a deploy doesn't undo a shutdown.
3. Downloads the index and its RFCs, builds the image on GitHub's runner, and pushes it under the
   tag's name. A file that doesn't match the hash lists fails the build here.
4. Deploys `rfc-qa-smoke` by digest, with the guards off and the smoke key, and asks it one
   question, which must be answered with a citation.
5. Deploys `rfc-qa` by the same digest, with `RFC_QA_PUBLIC=1` and the public key, as a revision
   with no traffic, tagged `candidate`. Through the tag's own address it checks that `/ready`
   reports every guard on, and that a forged leading entry gets the same status as none, in one
   `X-Forwarded-For` header and in two.
6. Moves all of `rfc-qa`'s traffic to the new revision, and removes the tag.
7. Deletes all but the newest three images, never an image a serving revision runs.

Cloud Run can't create a service with no traffic, so the deploy that creates `rfc-qa` gives its
first revision the traffic and checks it the same way. Only the owner and the deploy can invoke it
then. If that first check fails, the run says that `rfc-qa` holds an unchecked revision.

When a check fails, the revision already serving keeps all the traffic, the candidate's tag is
removed, and no image is deleted. The log shows each check's outcome, but never an answer, an address
or a URL, and the identifiers are masked.

Both services run with these settings. Each is shown here as the deploy passes it:

- **`--max-instances=1` and `--cpu-throttling`** keep one instance a revision at most, given CPU
  only while a request is being served, so an idle service costs nothing. While a candidate is
  checked, it may run one instance beside the serving revision's.
- **`--no-cpu-boost`** turns off the extra CPU Cloud Run otherwise gives an instance while it
  starts. It made no difference to [the cold start](#the-cold-start).
- **The startup check** gives `/health` up to 120 seconds, as the image tests do. Cloud Run sends no
  traffic until it answers, and a revision that never does fails its deploy.
- **`--service-account`** is the service's own runtime account.
- **`--set-secrets`** gives the service's key from Secret Manager when the container starts, by name
  and `latest` version, so a rotated key needs no change. It's never in the service's settings.
- **Neither `--allow-unauthenticated` nor `--no-allow-unauthenticated`, nor `--ingress`:** the
  deploy never changes who may invoke a service or how it's reached, and its account couldn't.
  A service the deploy creates starts with an empty policy of its own, which the check below
  confirms.

The deploy lets each instance take up to 160 requests at once. The server still limits how many
questions it answers at a time.

Check who can invoke each service. Each service's own policy should be empty. Then read the policy
of each ancestor, with the loop in [Checking the grants](#checking-the-grants), and run the role
check on every role they grant, with `run.routes.invoke` in place of the permissions there. Only
your Owner role, `rfc-qa-deploy`'s Cloud Run Invoker and Cloud Run's service agent, in the project's
policy, should have it. Nothing granted on a folder or the organization should.

```bash
for service in rfc-qa rfc-qa-smoke; do
  gcloud run services get-iam-policy "$service" --region="$REGION" --project="$PROJECT_ID"
  curl -s -o /dev/null -w "%{http_code}\n" "$(gcloud run services describe "$service" \
    --region="$REGION" --project="$PROJECT_ID" --format='value(status.url)')/health"   # 403
done
gcloud iam roles describe ROLE --format="value(includedPermissions)" | tr ';' '\n' \
  | grep -x run.routes.invoke
```

To move `rfc-qa` back to an earlier revision, list its revisions and give one all the traffic:

```bash
gcloud run revisions list --service=rfc-qa --region="$REGION" --project="$PROJECT_ID"
gcloud run services update-traffic rfc-qa --to-revisions=REVISION=100 \
  --region="$REGION" --project="$PROJECT_ID"
```

## Pushing an image by hand

A release's image is pushed by the deploy. To push another, such as the probe
[below](#the-key-and-stand-ins), build it as [Docker](docker.md#building-it) says, on your own
machine. Let Docker sign in to the one registry host with your `gcloud` login. This adds only that
host to `~/.docker/config.json`:

```bash
gcloud auth configure-docker "$REGION-docker.pkg.dev"
REPO="$REGION-docker.pkg.dev/$PROJECT_ID/rfc-qa"
```

Check the grants again, as [above](#checking-the-grants), then tag and push, and read the digest the
list shows, to deploy by:

```bash
docker tag IMAGE "$REPO/NAME:TAG"
docker push "$REPO/NAME:TAG"
gcloud artifacts docker images list "$REPO/NAME" --include-tags
```

A tag pushed from your machine names an image index of two manifests: the `linux/amd64` image, and a
provenance attestation that BuildKit adds. The attestation records the base image's digest, the
build contexts by name, and the Git remote and commit. It holds no local path or key. Build from a
clean commit, so the commit it records is what was built. The deploy builds with
`--provenance=false`, so each release's image is one manifest, and deleting it leaves nothing behind.

## Reaching it

`gcloud run services proxy` signs your requests and serves a service on this machine. With a
`gcloud` installed from apt, it needs the `google-cloud-cli-cloud-run-proxy` package first.

```bash
gcloud run services proxy rfc-qa --region="$REGION" --project="$PROJECT_ID" --port=8091
```

Then open `http://127.0.0.1:8091`, or use it as [the HTTP API](api.md) describes. Each question is
a paid call with the service's key. Stop the proxy with Ctrl-C when you're done. Through the proxy,
Cloud Run sees your own address, so `rfc-qa`'s guards apply to you as to any visitor.

## Checking the guards from your address

GitHub doesn't promise where its runners are, so the deploy can't check what depends on where the
visitor is. Check it yourself, from an address in the United States or Canada, when the deploy is
first proven and at each release. With the proxy above running:

```bash
python3 scripts/check_deploy.py http://127.0.0.1:8091 limits
```

It checks that `/ready` reports every guard on, then asks one question six times: the first must
be answered with a citation, the next four each answered with a 200, and the sixth must get 429
`RATE_LIMITED` with `Retry-After`. It costs five answers with the public key. When your address
already has questions counted in the last minute, it says so and fails; wait a minute and run it
again.

The same script runs the deploy's own checks, as `smoke` and `guards`, and any of them can be run
through the proxy.

## The key and stand-ins

The Anthropic SDK sends the key in an `Authorization: Bearer` header to whatever address
`ANTHROPIC_BASE_URL` gives. So a service pointed anywhere but Anthropic must never have the real
key, and must run as an account that can't read its secret.

The fault runs use a stand-in: `tests/fake_anthropic.py`, built from
[`docker/probe/Dockerfile`](../docker/probe/Dockerfile) and deployed publicly as `rfc-qa-probe`, since
the SDK can't send an identity token. A second service, `rfc-qa-faults`, runs the same image as
`rfc-qa`, pointed at the probe, with a dummy key in a plain variable. Both run as an account of their
own with no grants at all. Neither is part of a release, and both were deleted once measured.

Build the probe from the repository's root, check the grants again, and push it beside the image,
as in [Pushing an image by hand](#pushing-an-image-by-hand):

```bash
docker build --platform linux/amd64 --build-context fake=tests --tag rfc-qa-probe docker/probe
docker tag rfc-qa-probe "$REPO/rfc-qa-probe:latest"
docker push "$REPO/rfc-qa-probe:latest"
gcloud artifacts docker images list "$REPO/rfc-qa-probe" --include-tags
```

Then make the second account and deploy the probe by the digest the list shows for `latest`:

```bash
gcloud iam service-accounts create rfc-qa-faults-run --display-name="rfc-qa faults runtime, no grants" \
  --project="$PROJECT_ID"
gcloud run deploy rfc-qa-probe --region="$REGION" --project="$PROJECT_ID" \
  --image="$REPO/rfc-qa-probe@sha256:..." --allow-unauthenticated \
  --max-instances=1 --cpu-throttling --cpu=1 --memory=512Mi --timeout=3600 \
  --service-account="rfc-qa-faults-run@$PROJECT_ID.iam.gserviceaccount.com"
```

Then deploy `rfc-qa-faults` by the release's image digest, with the settings of
[a release](#a-release), `--no-allow-unauthenticated`, the faults' account, and
`--set-env-vars=ANTHROPIC_BASE_URL=<the probe's address>,ANTHROPIC_API_KEY=dummy-not-a-real-key` in
place of `--set-secrets`. No command switches `rfc-qa` or `rfc-qa-smoke` to the probe, so no revision
can send a real key there.

Wait a minute or two after the probe is made public before using it. Until the `allUsers` grant
takes effect, Cloud Run tries to verify the dummy bearer token, refuses it with 401, and
`rfc-qa-faults` answers 503.

## The public key's workspace

The public service answers with a key of its own, in an Anthropic workspace of its own, so its
spending has a limit separate from the smoke key's. The workspace was made in the Claude Console in
December 2026, named `rfc-qa-public`. It holds one key, which the owner created there by hand, since
Anthropic's Admin API can't create keys, and which is kept only in the secret `anthropic-public-key`.
Until a deploy gives it to `rfc-qa`, nothing spends from the workspace.

| Setting | Value | Where it's set and checked |
| --- | --- | --- |
| Spend limit | $5 a month | The workspace's limits in the console |
| Notifications | Emails to the owner at $2 and $4 of spending | The workspace's limits; the console takes whole dollars only |
| Rate limit | 10 requests a minute for Claude Haiku 5.5, the only model the service calls | The console's rate limits, with the workspace chosen rather than all workspaces: it lists each model's limits on input tokens, output tokens and requests. The other models and the token limits keep their defaults |

Past 10 requests a minute, Anthropic answers 429 rather than spending faster. The server tries again
when the wait it asks for is at most 8 seconds, within the question's deadline, and otherwise the
question fails with `MODEL_UNAVAILABLE`. The server's own [visitor limits](api.md#visitor-guards)
allow each visitor 5 questions a minute and 30 a day. The $5 bounds whatever a key in the workspace
is used for, the other models included.

To check it, open the workspace in the console and compare each setting with the table. Its keys
page should list one active key. To stop the public service spending at once, deactivate that key
there; a deploy never makes or restores one.

## Taking it down

First stop new deploys: delete the `release` environment, so that no tag can start one. Then delete
the services, then their images. A package holds every version of an image, including any untagged
attestation pushed with it:

```bash
gh api -X DELETE "repos/$GITHUB_REPO/environments/release"
for service in rfc-qa rfc-qa-smoke; do
  gcloud run services delete "$service" --region="$REGION" --project="$PROJECT_ID"
done
gcloud artifacts packages delete rfc-qa --repository=rfc-qa --location="$REGION" --project="$PROJECT_ID"
```

Do the same for `rfc-qa-faults`, `rfc-qa-probe` and the `rfc-qa-probe` package if they exist. Then
delete the index from the bucket, and the deploy's federation and accounts:

```bash
gcloud storage rm -r "gs://$BUCKET/index"
gcloud iam workload-identity-pools delete github --location=global --project="$PROJECT_ID"
for account in rfc-qa-deploy rfc-qa-faults-run; do
  gcloud iam service-accounts delete "$account@$PROJECT_ID.iam.gserviceaccount.com" \
    --project="$PROJECT_ID"
done
```

A deleted pool is kept for 30 days, during which its name can't be used again; `undelete` brings it
back. That leaves the project, the empty repository, the two runtime accounts, which can do nothing
without the services, the two secrets, the spend cap and the empty bucket in the inputs' project. Check that nothing runs and nothing is stored:

```bash
gcloud run services list --region="$REGION" --project="$PROJECT_ID"
gcloud artifacts packages list --repository=rfc-qa --location="$REGION" --project="$PROJECT_ID"
gcloud storage ls -r "gs://$BUCKET"
```

To remove everything instead, delete both projects. Their services, images, bucket, accounts and
secrets go with them, and billing stops at once. Google keeps each for 30 days, during which it can
be restored, and its ID can never be used again. Delete the spend cap's budget in the console
afterwards, the tag ruleset and the `release` environment on GitHub, and the smoke key's and the
public key's workspaces in the Claude Console if they aren't needed elsewhere.

```bash
gcloud projects delete "$PROJECT_ID"
gcloud projects delete "$INPUTS_PROJECT_ID"
```

## What was measured

Measured in December 2026 on the private service, at 2 vCPU and 2 GiB in the second-generation
environment. The designs of `first-private-deploy` and `deploy-to-cloud-run`, among the
[archived changes](../openspec/changes/archive/), have the method and the raw numbers. Cloud Run
may change, so check again before relying on any of this.

### The visitor's address

Cloud Run appends the address it got the request from as the last entry of both `X-Forwarded-For`
and `Forwarded`, after a comma with no space, and passes on whatever the visitor sent before it.
So only the last entry can be trusted: a visitor can put anything in the others. The request log's
`remoteIp` is that last entry. Cloud Run adds no `X-Real-IP` or `Via`.

A request with two `X-Forwarded-For` headers reaches the container as one: the first deploy's
check sent two, and the server, which refuses a question with two, answered it. Each deploy now
checks that two headers carrying a forged entry get the same status as none.

### The cold start

An idle instance stays up for 15 minutes, then is stopped, and the next request starts a new one.
From that request to an answer took 38 to 53 seconds, with startup CPU boost on or off:

- Ollama and the embedding model are ready after 6 to 9 seconds, and uvicorn after 9 to 11.
- The startup check runs every 10 seconds, so it passes 10 to 20 seconds in.
- The first `/ready` then took 25 to 27 seconds, and once more than its 30-second deadline, so it
  answered 503 with the answer model's check `timed_out`. Boost didn't shorten it.
- The question after it took 2 to 6 seconds.

So a visitor's first question after a quiet spell may time out, unless something has warmed the
instance first. Memory stayed at 35 to 39 % of the 2 GiB. The supervisor gave Ollama 3 threads, one
more than the vCPUs, since the CPU quota Cloud Run sets is a little above them.

### Work after the 504

A question the visitor stops waiting for, at the 30-second deadline, keeps its slot until the
model call ends. On Cloud Run that work goes on while the instance has no request: tries and retry
waits came on time, so a call that hangs freed its slot after 182 seconds, three tries of 60. But
the SDK's timeout limits each wait for data, not the whole call. A reply that trickles a byte every
20 seconds held the slot for 624 seconds, past the 436-second bound the server then logged at
startup. So the call to Anthropic now has a deadline of its own, 30 seconds for the whole call, and
the bound is 270 seconds.

Cloud Run's front end holds back a response with a `Content-Length` until it's complete, and passes
a chunked one on as it comes.

### The request log

Cloud Run logs every request, and the server can't turn that off. Each entry has the time, the
method, the full URL with any query string, the status, the sizes, the latency, the user agent, a
referrer when one is sent, and the visitor's address. The server's own line for a question has its
length, timings, token counts and outcome, but not the question, the address or the user agent.
Both stay 30 days in the project's `_Default` log bucket.

### The deploy

The deploy was proven with three release candidates:

- **`v0.8.0-rc.1`** created both services, so its first revision of `rfc-qa` took the traffic
  unchecked, and failed only the first form of the two-header check, as
  [above](#the-visitors-address).
- **`v0.8.0-rc.2`** was the first deploy to an existing `rfc-qa`. Its first run failed the smoke
  question with 504 `TIMED_OUT`: retrieval took 1.6 seconds, then Anthropic didn't answer within the
  call's 30-second deadline. Nothing past the smoke service changed. Run again, it passed every
  check: the candidate was checked at its tag's address, with the service's ID token, and then given
  the traffic. The whole run took under 3 minutes, a minute of it building and pushing the image.
  With three images in the registry, pruning deleted none.
- **`v0.8.0-rc.3`**, pushed with `rfc-qa`'s ingress set to internal, stopped at the shutdown check
  12 seconds into the job, before downloading anything, and left both services and the registry
  as they were.

So a slow answer from Anthropic can fail a deploy at the smoke check. The public service is left as
it was, and running the deploy again is enough.

From the owner's address through the proxy, `limits` took 7 seconds: each of the five answers took
1.1 to 1.4 seconds, and the sixth question got 429 `RATE_LIMITED` in 2.5 milliseconds, without a
call to the model.

Each run's log has a warning from `gcloud` that the Cloud Resource Manager API is disabled. It isn't
among the 14 services [the project](#the-project) keeps on, and nothing in the deploy needs it.
