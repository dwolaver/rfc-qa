# Cloud Run

[Back to README](../README.md)

This guide deploys the [Docker image](docker.md) to Google Cloud Run by hand, with `gcloud`, and
takes it down again. The service is private: only the owner may call it, through `gcloud run services
proxy`. Its image follows the same rules as anywhere else: it goes only to a registry in the owner's
account, and the only readers there are the four that [Docker](docker.md) lists. So every grant is
checked before the first push.

Every command names its project with `--project`, so none changes `gcloud`'s defaults. Set these
first, with the owner's values:

```bash
PROJECT_ID=...        # a new, unused project ID, such as rfc-qa- and six random characters
ORG_ID=...            # gcloud organizations list
BILLING_ACCOUNT=...   # gcloud billing accounts list
REGION=us-central1
```

## The project

A project of its own, used for nothing else. Create it and link billing:

```bash
gcloud projects create "$PROJECT_ID" --name="RFC QA" --organization="$ORG_ID"
gcloud billing projects link "$PROJECT_ID" --billing-account="$BILLING_ACCOUNT"
```

Turn on the four services the deploy needs:

```bash
gcloud services enable run.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com iam.googleapis.com --project="$PROJECT_ID"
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
IAM. That leaves 13 services:

- `run`, `artifactregistry`, `secretmanager` and `iam`;
- `containerregistry`, `pubsub` and `iamcredentials`, turned on with them;
- `storage-api` and `storage-component`, which Cloud Run needs;
- `logging`, `monitoring`, `servicemanagement` and `serviceusage`.

If the list shows anything else, find out why before going on. It must never show `cloudbuild` or
`containerscanning`. Cloud Build's account can read every repository in the project, and Container
Scanning's agent reads every image pushed. Build the image on your own machine and push it, and
never use `gcloud run deploy --source`.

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

## The registry, the runtime account and the key

A Docker repository in the same region, and a service account for the service to run as:

```bash
gcloud artifacts repositories create rfc-qa --repository-format=docker --location="$REGION" \
  --description="rfc-qa images" --project="$PROJECT_ID"
gcloud iam service-accounts create rfc-qa-run --display-name="rfc-qa runtime" \
  --project="$PROJECT_ID"
```

The Anthropic key goes into Secret Manager from a prompt, so it's in no command, file or shell
history. Run this in your own terminal, paste the key and press Enter. Nothing is shown while you
paste. `printf %s` keeps the newline out of the secret.

```bash
read -rs KEY && printf %s "$KEY" | gcloud secrets create anthropic-api-key \
  --replication-policy=user-managed --locations="$REGION" \
  --data-file=- --project="$PROJECT_ID"; unset KEY
```

Then let the runtime account read that secret, and nothing else. A new account can take a few
seconds to be known everywhere, so if this says the account doesn't exist, wait and try again.

```bash
gcloud secrets add-iam-policy-binding anthropic-api-key --project="$PROJECT_ID" \
  --member="serviceAccount:rfc-qa-run@$PROJECT_ID.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor
```

## Checking the grants

Before the first push, and again before any push after a service is turned on, read every policy
that can grant access to the secret or the repository. That means the secret's and the repository's
own policies, and the policy of each ancestor that `get-ancestors` lists: the project, any folder,
and the organization.

```bash
gcloud secrets get-iam-policy anthropic-api-key --project="$PROJECT_ID"
gcloud artifacts repositories get-iam-policy rfc-qa --location="$REGION" --project="$PROJECT_ID"
gcloud projects get-ancestors "$PROJECT_ID" --format="value(type,id)" | while read -r TYPE ID; do
  echo "== $TYPE $ID"
  case "$TYPE" in
    project)      gcloud projects get-iam-policy "$ID" ;;
    folder)       gcloud resource-manager folders get-iam-policy "$ID" ;;
    organization) gcloud organizations get-iam-policy "$ID" ;;
  esac
done
gcloud iam service-accounts list --project="$PROJECT_ID"
```

For each role these policies grant, see whether it can read the secret or an image:

```bash
gcloud iam roles describe ROLE --format="value(includedPermissions)" | tr ';' '\n' \
  | grep -E '^secretmanager\.versions\.access|^artifactregistry\.(repositories\.downloadArtifacts|dockerimages\.get|files\.download)'
```

What a correct setup shows:

- **The secret's policy** grants Secret Accessor to `rfc-qa-run` only.
- **The repository's policy** is empty.
- **The project's policy** grants Owner to you, and a service agent role to each of Artifact
  Registry, Container Registry, Pub/Sub and Cloud Run. Only Owner can read the secret. The Artifact
  Registry and Cloud Run agents can read images, as the registry's and the runtime's agents. The
  Container Registry agent can read objects in the project's buckets, but an Artifact Registry
  repository keeps its images outside them. The Pub/Sub agent's role reads nothing.
- **The organization's policy, and any folder's,** grant roles to you alone.
- **Service accounts:** `rfc-qa-run`, and the Compute Engine default account, which Google creates
  with Cloud Run. Check that the default account has no role in the project's policy. An
  organization that enforces `iam.automaticIamGrantsForDefaultServiceAccounts` keeps it from getting
  Editor. If it has Editor, remove that role before going on.

If any grant goes to someone else, stop: nothing is pushed while anyone else can read the registry.

## Pushing the image

Build the image as [Docker](docker.md#building-it) says, on your own machine. Let Docker sign in to
the one registry host with your `gcloud` login. This adds only that host to `~/.docker/config.json`:

```bash
gcloud auth configure-docker "$REGION-docker.pkg.dev"
```

Check the grants again, as [above](#checking-the-grants), then tag and push:

```bash
REPO="$REGION-docker.pkg.dev/$PROJECT_ID/rfc-qa"
docker tag rfc-qa:fixture "$REPO/rfc-qa:fixture"
docker push "$REPO/rfc-qa:fixture"
gcloud artifacts docker images list "$REPO" --include-tags
```

Each tag names an image index of two manifests: the `linux/amd64` image, and a provenance attestation
that BuildKit adds. The attestation records the base image's digest, the build contexts by name, and
the Git remote and commit. It holds no local path or key. Build from a clean commit, so the commit it
records is what was built.

## Deploying the service

Deploy by digest, so the service runs exactly what was pushed. Use the digest the list above shows
for the tag:

```bash
gcloud run deploy rfc-qa --region="$REGION" --project="$PROJECT_ID" \
  --image="$REPO/rfc-qa@sha256:..." \
  --no-allow-unauthenticated --max-instances=1 --cpu-throttling --no-cpu-boost \
  --execution-environment=gen2 --cpu=2 --memory=2Gi --port=8000 \
  --startup-probe=httpGet.path=/health,httpGet.port=8000,periodSeconds=10,failureThreshold=12,timeoutSeconds=2 \
  --service-account="rfc-qa-run@$PROJECT_ID.iam.gserviceaccount.com" \
  --set-secrets=ANTHROPIC_API_KEY=anthropic-api-key:1
```

- **`--no-allow-unauthenticated`** makes Cloud Run refuse any request without an identity token
  from someone allowed to invoke it, before it reaches the container.
- **`--max-instances=1` and `--cpu-throttling`** keep one instance at most, given CPU only while a
  request is being served, so an idle service costs nothing.
- **`--no-cpu-boost`** turns off the extra CPU Cloud Run otherwise gives an instance while it
  starts. It made no difference to [the cold start](#the-cold-start).
- **The startup check** gives `/health` up to 120 seconds, as the image tests do. Cloud Run sends no
  traffic until it answers, and a revision that never does fails its deploy.
- **`--set-secrets`** gives the key from Secret Manager when the container starts, by name and
  version. It's never in the service's settings.

The deploy lets each instance take up to 160 requests at once. The server still limits how many
questions it answers at a time.

Check who can invoke it. The service's own policy should be empty. Then read the policy of each
ancestor, with the loop in [Checking the grants](#checking-the-grants), and run the role check on
every role they grant, with `run.routes.invoke` in place of the permissions there. Only your Owner
role and Cloud Run's service agent, in the project's policy, should have it. Nothing granted on a
folder or the organization should.

```bash
gcloud run services get-iam-policy rfc-qa --region="$REGION" --project="$PROJECT_ID"
gcloud iam roles describe ROLE --format="value(includedPermissions)" | tr ';' '\n' \
  | grep -x run.routes.invoke
curl -s -o /dev/null -w "%{http_code}\n" "$(gcloud run services describe rfc-qa \
  --region="$REGION" --project="$PROJECT_ID" --format='value(status.url)')/health"   # 403
```

## Reaching it

`gcloud run services proxy` signs your requests and serves the service on this machine. With a
`gcloud` installed from apt, it needs the `google-cloud-cli-cloud-run-proxy` package first.

```bash
gcloud run services proxy rfc-qa --region="$REGION" --project="$PROJECT_ID" --port=8091
```

Then open `http://127.0.0.1:8091`, or use it as [the HTTP API](api.md) describes. Each question is
a paid call with the key in the secret. Stop the proxy with Ctrl-C when you're done.

## The key and stand-ins

The Anthropic SDK sends the key in an `Authorization: Bearer` header to whatever address
`ANTHROPIC_BASE_URL` gives. So a service pointed anywhere but Anthropic must never have the real
key, and must run as an account that can't read its secret.

The fault runs use a stand-in: `tests/fake_anthropic.py`, built from
[`docker/probe/Dockerfile`](../docker/probe/Dockerfile) and deployed publicly as `rfc-qa-probe`, since
the SDK can't send an identity token. A second service, `rfc-qa-faults`, runs the same image as
`rfc-qa`, pointed at the probe, with a dummy key in a plain variable. Both run as a second account
with no grants at all:

Build the probe from the repository's root, check the grants again, and push it beside the image:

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

Then deploy `rfc-qa-faults` with the same command as `rfc-qa`, but with the second account, and with
`--set-env-vars=ANTHROPIC_BASE_URL=<the probe's address>,ANTHROPIC_API_KEY=dummy-not-a-real-key` in
place of `--set-secrets`. No command switches `rfc-qa` itself to the probe, so no revision can send
the real key there.

Wait a minute or two after the probe is made public before using it. Until the `allUsers` grant
takes effect, Cloud Run tries to verify the dummy bearer token, refuses it with 401, and
`rfc-qa-faults` answers 503.

## The public key's workspace

The public service will answer with a key of its own, in an Anthropic workspace of its own, so its
spending has a limit separate from the smoke key's. The workspace was made in the Claude Console in
December 2026, named `rfc-qa-public`. It holds no key: CD creates the public service's key when it
first deploys it, so until then nothing can spend from the workspace.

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
page should be empty until CD's first public deploy.

## Taking it down

Delete the services, then their images. A package holds every version of an image, including the
untagged attestation that comes with each push:

```bash
gcloud run services delete rfc-qa --region="$REGION" --project="$PROJECT_ID"
gcloud artifacts packages delete rfc-qa --repository=rfc-qa --location="$REGION" --project="$PROJECT_ID"
```

Do the same for `rfc-qa-faults`, `rfc-qa-probe` and the `rfc-qa-probe` package, and delete the
fault runs' account:

```bash
gcloud iam service-accounts delete "rfc-qa-faults-run@$PROJECT_ID.iam.gserviceaccount.com" \
  --project="$PROJECT_ID"
```

That leaves the project, the empty repository, `rfc-qa-run`, the secret and the spend cap, ready
to deploy again. Check that nothing runs and nothing is stored:

```bash
gcloud run services list --region="$REGION" --project="$PROJECT_ID"
gcloud artifacts packages list --repository=rfc-qa --location="$REGION" --project="$PROJECT_ID"
```

To remove everything instead, delete the project. Its services, images, accounts and secret go with
it, and billing stops at once. Google keeps it for 30 days, during which it can be restored, and its
ID can never be used again. Delete the spend cap's budget in the console afterwards, and the smoke
key's and the public key's workspaces in the Claude Console if they aren't needed elsewhere.

```bash
gcloud projects delete "$PROJECT_ID"
```

## What was measured

Measured in December 2026 on the private service, at 2 vCPU and 2 GiB in the second-generation
environment. The design of `first-private-deploy`, among the
[archived changes](../openspec/changes/archive/), has the method and the raw numbers. Cloud Run may
change, so check again before relying on any of this.

### The visitor's address

Cloud Run appends the address it got the request from as the last entry of both `X-Forwarded-For`
and `Forwarded`, after a comma with no space, and passes on whatever the visitor sent before it.
So only the last entry can be trusted: a visitor can put anything in the others. The request log's
`remoteIp` is that last entry. Cloud Run adds no `X-Real-IP` or `Via`.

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
