# Design

## Context

See proposal.md for why. What shapes the approach:

- **The image** is step 7's: `linux/amd64`, CPU only, about 580 MB compressed, mostly the weights.
  Its supervisor loads the model and embeds once before the server listens on port 8000, and it
  gives the server 35 seconds to finish on a stop. Cloud Run gives 10, which step 8 accepted.
- **A question's work outlives its response.** The server answers in a worker thread and gives the
  visitor `TIMED_OUT` after 30 seconds, but a thread can't be cancelled. With the shipped
  configuration the thread can hold its slot for 436 seconds: two Ollama calls of up to 120 s, three
  Anthropic tries of up to 60 s, and two waits of up to 8 s. A trickling reply can hold it longer,
  since a timeout limits each wait on the connection, not the call.
- **The server sees no visitor address.** uvicorn trusts forwarding headers only from `127.0.0.1`,
  so behind Cloud Run the client it sees is Google's front end. Reading the right header is change
  4's, and depends on what this change finds.
- **The owner's Google Cloud** has a paid billing account with a $10 budget email on all projects,
  and an organization whose policies already stop default service accounts getting Editor and stop
  service account keys being made. Its grants go to the owner alone. Nothing of this project exists
  in it yet.
- **The `container-image` spec's boundary** says who may read a registry the image goes to, and that
  every grant is checked first, inherited and default ones included.

## Goals / Non-Goals

**Goals:**

- An answer, measured on Cloud Run, for each unknown the proposal lists, or a record of why it
  couldn't be measured.
- A guide that someone else can follow with a project of their own.
- A project that change 5 can build on: the registry, the runtime account, the key's secret and the
  spend cap stay. Nothing is left running.

**Non-Goals:**

- Fixing what the measurements find. A fix goes to a change of its own.
- Load testing. The service has one instance and the limits of step 8's guardrails.
- Any check of the visitor's country or limit per visitor.

## Decisions

### 1. The fixture image only (owner's choice)

Every measurement here works with the fixture image. Its size is almost all the weights, and the
fixture index is smaller than the real one's 32 MB, which only makes a cold start slightly quicker.
The real index first goes to a registry with CD, in change 5, from the private bucket.

*Alternative:* the real image too. It would add one realistic cited answer on Cloud Run, and would
make this change the first push of the real index and the RFC files.

### 2. `gcloud` commands, not Terraform (owner's choice)

This settles the question the archived `scope-cloud-cd` change left open, and change 5 inherits it.
CD will run `gcloud` from Actions anyway, and commands in a guide can be read, reviewed and run one
at a time. Terraform would need a state bucket, which describes the resources, so it's one more
place to guard.

*Alternative:* Terraform, which finds drift and tears down in one step. Deleting the project does
the same for this one.

### 3. A project of its own, with three services (owner's choice)

A project made from the command line, in the owner's organization, in `us-central1`. Only Cloud
Run, Artifact Registry and Secret Manager are turned on. Every service turned on can bring a service
agent, and an agent for any other service mustn't read the registry. So:

- **Cloud Build stays off.** Its service account gets read access to the registry across the
  project. The image is built on the owner's machine and pushed, and `gcloud run deploy --source`
  isn't used.
- **Container Scanning stays off.** Its agent reads every image pushed.
- **The whole list of turned-on services is checked** against an allowed list: the three, and each
  service Google turns on with them, recorded by name. Checking only for the two above would miss
  any other service's agent.
- **The grants are checked after the last service is turned on,** just before the first push: the
  repository's IAM policy, the policy of every ancestor that `gcloud projects get-ancestors` lists
  (the project, any folder and the organization), and the service agents that exist. Policy Analyzer
  would show effective access in one step, but it needs the Cloud Asset API, a fourth service.

*Alternative:* the account's existing default project, which came with about 20 services turned on,
each with an agent to rule out.

### 4. A runtime account of its own

The organization's policy already keeps the Compute Engine default account from getting Editor. A
service account made for the service still narrows what the container can do to reading the key's
secret. If the default account exists, the grants check lists it too.

### 5. Private by IAM, reached through the proxy

The service requires an identity token, and only the owner has the invoker role. A refused request
without a token doesn't show who else could invoke it, so the service's IAM policy and its
ancestors' are read too, for `allUsers`, `allAuthenticatedUsers`, groups and other accounts.
`gcloud run services proxy` signs the owner's requests and serves the service on `localhost`, so
the page works in a browser too.

*Alternatives:* internal ingress, which needs a VPC network and the Compute API; or a public service
before change 4's guardrails exist, which step 8 rules out.

### 6. A public probe, then deleted (owner's choice)

The probe is `tests/fake_anthropic.py`, on the image's Python base pinned by digest, built locally
and pushed to the same repository. The image tests' behaviour stays as it is. Markers in the
question, like `SLOW` today, add:

| Marker | Reply |
| --- | --- |
| `HANG` | Never replies |
| `TRICKLE` | 200, then a byte at a time, slower than the client's read timeout trips, for longer than the slot's 436 s |
| `WAIT` | 429 with a long `Retry-After` |

`GET /tries` lists when each `POST /v1/messages` arrived and what it was given. `GET /headers`
returns the headers of the request it answers, so the address test sees what any Cloud Run
container is given.

It's public for two reasons. The Anthropic SDK sends an API key, not an identity token, so a probe
that required one would need a code change. And the address test should be made on a public service,
since change 7's is public. The probe holds no key, index or RFC text, makes no paid call, and runs
at most one instance with CPU only during requests. It's deleted when the measurements are done.

### 7. A second service for fault runs

Fault runs use a service of their own, `rfc-qa-faults`, from the same image, with
`ANTHROPIC_BASE_URL` pointing at the probe and a dummy key in a plain variable. It runs as a second
runtime account with no grants, so it can't read the key's secret either: under `rfc-qa`'s account,
the dummy variable would keep the key out of its settings but not out of its reach. `rfc-qa` keeps
the smoke key and Anthropic's address throughout. No command switches one service between the two,
so no revision can send the real key to the probe.

*Alternative:* one service, with revisions switched between the two. Each switch would be a chance
to send the key to a public service.

### 8. The smoke key, in a $1 workspace (owner's choice)

The owner creates the workspace, its $1 monthly limit and the key in Anthropic's console. The key
goes into Secret Manager from a prompt (`--data-file=-`), so it's in no command, file or shell
history. Real calls are few: a cited answer, the time from a cold start to an answer, and the
request log. Each batch is run by the owner's decision. The same key serves change 5's private
smoke service.

### 9. A spend cap on the project's Cloud Run

The console says spend caps are "currently limited to one single eligible project and service", so
the cap is on Cloud Run in this project, at $10. Artifact Registry and Secret Manager are outside it, and cost cents. The budget email
on all projects is the account-wide warning. A cap that already exists elsewhere is moved to this
project rather than a second one added, since the limit may be one cap per billing account.

What reaching the cap does is tried last, after every other finding is recorded: the cap is set to
the lowest amount the console allows, and what stops and when is recorded. Then it's set back to $10.

### 10. How each unknown is measured

| Unknown | How | Repeats |
| --- | --- | --- |
| The `X-Forwarded-For` entry Cloud Run appends | `curl` the probe's `/headers` with no forwarding header, a forged `X-Forwarded-For`, a forged `Forwarded`, and both. Compare with `remoteIp` in the request log. Over IPv6 too, if the owner's network has it | Once each |
| `/health` and `/ready` | The startup check on `/health`, then both from outside through the proxy, and a request without a token | Once |
| Work and a paid retry after the 504 | Ask `rfc-qa-faults` a `HANG` question, then leave it idle. Read `/tries` for when tries 2 and 3 arrive, then send another request and read it again | 3 |
| A trickling call | Ask a `TRICKLE` question, and read the probe's `/count` for how long it stays in flight, idle and then busy | Once |
| A long wait asked for | Ask a `WAIT` question, and check it fails at once with one try | Once |
| Probes billed while idle | Cloud Monitoring's billable instance time over an idle hour | Once |
| Cold start | From an idle service, time a request to `/ready`'s 200 and to the first answer, on the client and in the log | 3 |
| The CPU limit the supervisor reads | Its thread-count line, at 2 vCPU in the second-generation environment | Once |
| What the request log keeps, and for how long | One request's log entry, and the `_Default` bucket's retention | Once |
| The spend cap | Its launch stage in the console, whether free usage counts, and what reaching it does | Last |
| Anthropic's wait at 10 requests a minute | Recorded only if a real call meets a 429. Not forced | - |

**Whether a hard deadline is needed:** it is if a held slot can outlast the 436 s bound, or can
stay held until the next request gives it CPU. Either finding goes to a change of its own.

### 11. Where the findings go

The tables under "Measured" below are filled in during apply, with the date. The guide keeps what
later changes rely on: the address entry, the cold start, work after the 504, the request log and
the spend cap. The design keeps the method and the raw numbers.

## Measured

Filled in during apply.

## Risks / Trade-offs

- [Turning on a service adds an agent after the check] → The check runs after the last service is
  turned on, just before the first push, and again before the guide is finished.
- [The probe is public] → It holds nothing private and makes no paid call. It runs one instance at
  most, under the spend cap, and is deleted at the end.
- [The real key reaches the probe] → Fault runs have their own service with a dummy key, as an
  account that can't read the secret, and the spec forbids a real key wherever `ANTHROPIC_BASE_URL`
  isn't Anthropic's.
- [A fake behaves unlike Anthropic] → It reproduces what's on the wire: status, headers and timing.
  The retries are the SDK's own. The one real path is checked with the smoke key.
- [Throttled CPU makes timings noisy] → The timings are repeated and reported as a range.
- [Reaching the spend cap stops more than Cloud Run] → It's tried last, after the findings are
  recorded, and the guide says how it was undone.
- [Cloud Run changes later] → Findings are dated. Change 4 tests forged headers again before it
  relies on the address.

## Migration Plan

Nothing has been deployed before. Undoing the change is deleting the services. Deleting the project
removes everything, and the guide gives both.

## Open Questions

- The CPU and memory to settle on. The measurements start at 2 vCPU and 2 GiB, and the guide records
  what was used.
- Whether startup CPU boost is worth its cost. The cold start is timed with it off, and with it on
  if the first times are long.
