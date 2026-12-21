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
- A project that change 6 can build on: the registry, the runtime account, the key's secret and the
  spend cap stay. Nothing is left running.

**Non-Goals:**

- Fixing what the measurements find. A fix goes to a change of its own.
- Load testing. The service has one instance and the limits of step 8's guardrails.
- Any check of the visitor's country or limit per visitor.

## Decisions

### 1. The fixture image only (owner's choice)

Every measurement here works with the fixture image. Its size is almost all the weights, and the
fixture index is smaller than the real one's 32 MB, which only makes a cold start slightly quicker.
The real index first goes to a registry with CD, in change 6, from the private bucket.

*Alternative:* the real image too. It would add one realistic cited answer on Cloud Run, and would
make this change the first push of the real index and the RFC files.

### 2. `gcloud` commands, not Terraform (owner's choice)

This settles the question the archived `scope-cloud-cd` change left open, and change 6 inherits it.
CD will run `gcloud` from Actions anyway, and commands in a guide can be read, reviewed and run one
at a time. Terraform would need a state bucket, which describes the resources, so it's one more
place to guard.

*Alternative:* Terraform, which finds drift and tears down in one step. Deleting the project does
the same for this one.

### 3. A project of its own, with three services (owner's choice)

A project made from the command line, in the owner's organization, in `us-central1`. Cloud Run,
Artifact Registry and Secret Manager are turned on, and IAM, which creating the runtime account
needs. Every other service that can be is turned off. Every service turned on can bring a service agent, and an agent for any other service mustn't
read the registry. So:

- **A new project's defaults are turned off.** A project made with `gcloud projects create` starts
  with 23 services on, before any is asked for: the BigQuery family, Dataform, Dataplex, Datastore,
  Storage, Trace, Logging, Monitoring and others. One of them, `cloudapis.googleapis.com` (Google
  Cloud APIs), has no API of its own and depends on the rest, so it's turned off first. Each other
  default is then turned off without `--force`, so Google refuses the ones another service needs and
  names that service. Logging and Monitoring stay on because the measurements read Cloud Run's logs
  and metrics; Service Management and Service Usage stay on because every project needs them.

- **Cloud Build stays off.** Its service account gets read access to the registry across the
  project. The image is built on the owner's machine and pushed, and `gcloud run deploy --source`
  isn't used.
- **Container Scanning stays off.** Its agent reads every image pushed.
- **The whole list of turned-on services is checked** against an allowed list: the three, each
  service Google turns on with them or refuses to turn off while they're on, recorded by name, IAM,
  and the four kept on above. Checking only for the two above would miss any other service's agent.
- **The grants are checked after the last service is turned on,** just before the first push: the
  repository's IAM policy, the policy of every ancestor that `gcloud projects get-ancestors` lists
  (the project, any folder and the organization), and the service agents that exist. Policy Analyzer
  would show effective access in one step, but it needs the Cloud Asset API, a fourth service.

*Alternative:* the account's existing default project. It came with the same defaults, so the
choice doesn't save turning them off, but it would still hold whatever else has been made in it.

### 4. A runtime account of its own

The organization's policy already keeps the Compute Engine default account from getting Editor. A
service account made for the service still narrows what the container can do to reading the key's
secret. If the default account exists, the grants check lists it too.

### 5. Private by IAM, reached through the proxy

The service requires an identity token, and only the owner holds a role that can invoke it, apart
from Cloud Run's own service agent. Google grants that agent `roles/run.serviceAgent` on the
project, which includes `run.routes.invoke`, and Cloud Run stops working without it. It's the
runtime provider's agent, one of the readers the image's rules already allow. A refused request
without a token doesn't show who else could invoke it, so the service's IAM policy and its
ancestors' are read too, for `allUsers`, `allAuthenticatedUsers`, groups and other accounts.
`gcloud run services proxy` signs the owner's requests and serves the service on `localhost`, so
the page works in a browser too.

*Alternatives:* internal ingress, which needs a VPC network and the Compute API; or a public service
before change 5's guardrails exist, which step 8 rules out.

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
since change 8's is public. The probe holds no key, index or RFC text, makes no paid call, and runs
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
request log. Each batch is run by the owner's decision. The same key serves change 6's private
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

*Decided 2026-12-20 (task 5.3): it's needed.* A chunked trickle held a slot for 624 s on Cloud Run,
past the 436 s bound. No slot waited for the next request: an idle instance sent its tries and
freed its slot on time. The fix is step 8's new change 4 in `docs/roadmap.md`, before the link is
guarded, and the later changes move up one.

### 11. Where the findings go

The tables under "Measured" below are filled in during apply, with the date. The guide keeps what
later changes rely on: the address entry, the cold start, work after the 504, the request log and
the spend cap. The design keeps the method and the raw numbers.

## Measured

Filled in during apply.

### The spend cap (task 3.2, 2026-12-20)

- **Scope:** the owner moved the cap to Cloud Run in this project at $10, and the console shows it
  that way. The form had refused a wider scope: "Spend caps are currently limited to one single
  eligible project and service".
- **Launch stage:** the console shows none, and Google's how-to page for spend caps carries no
  Preview label. Firebase's page and Cloud Billing's July 2026 release notes call spend caps Preview.
- **What the how-to page says reaching the cap does:** new usage of the service is paused for the
  rest of the month unless the cap is lifted by hand, and requests already running finish. Every
  cap resets on the first day of the next month. Task 6.2 checks this.

### The secret and the repository's readers (tasks 3.3 and 3.4, 2026-12-20)

- **IAM:** creating the runtime account needs `iam.googleapis.com`, which a new project's defaults
  don't include. Google turned on `iamcredentials` with it. The project then has 13 services on.
- **The secret** is kept in `us-central1` only. Its own policy grants Secret Accessor to the runtime
  account alone. The project's policy grants Owner to the owner and a service agent role to each of
  Artifact Registry, Container Registry, Pub/Sub and Cloud Run. Of these roles only Owner includes
  `secretmanager.versions.access`. The organization's policy grants roles to the owner only, none
  of which reads a secret or an image.
- **The repository's policy** is empty. Reading its images needs a project role: the owner's, the
  Artifact Registry service agent's (`downloadArtifacts`) or the Cloud Run service agent's (image
  pulls). The Container Registry agent has `storage.objects.get` across the project, but a Docker
  repository in Artifact Registry keeps nothing in the project's buckets. The Pub/Sub agent's role
  reads nothing.
- **Service accounts:** the runtime account and the Compute Engine default account, which Google
  made when Cloud Run was turned on. The organization's policy kept the default account from getting
  Editor: it has no role anywhere, and no one is granted the right to act as either account.

### Reaching the spend cap (task 6.2, 2026-12-21)

The month's Cloud Run usage in this project was $0.19 when the owner first lowered the cap. Times
are UTC. A watcher sent `/health` through the proxy once a minute.

| Time | What happened |
| --- | --- |
| Earlier | Cap set to $0.22 at $0.19 of usage: the 80 % email came at once |
| 14:39 to 14:45 | Six minutes of `/health` load, to pass a $0.21 cap; usage reached $0.21, but nothing stopped |
| 15:07 | Cap set to $0.10, below the $0.20 spent: the console accepted it |
| 15:09 | The "service paused" email |
| 15:11:08 | The last 200 |
| 15:11:39 | The service's log: "Billing disabled. Shutting down instance." |
| 15:12:08 | Every request from here on got Google's 503 page |
| About 15:15 | The owner asked in the console to lift the cap |
| 15:20:13 | The last 503 |
| 15:21:14 | The next request started a new instance and got a 200, after a 20 s cold start |
| Later | Once the lift completed, the owner set the cap back to $10, and the console reads $10 |

- **About 5 minutes** from a cap below usage to a stopped service, and 2 minutes to the email.
  Usage that only reached the cap stopped nothing in 20 minutes, since billing data lags.
- **What a visitor sees:** Google's own 503 page, "The service you requested is not available yet.
  Please try again in 30 seconds.", though it stays down until the cap is lifted. A request
  without a token gets the same 503 in place of its 403, so the front end refuses everyone before
  IAM. None of these requests is in the request log.
- **What doesn't show it:** the service still reports `Ready`, its settings are unchanged, and the
  Cloud Run API stays on.
- **Free usage seems to count:** the cap counted $0.20 of Cloud Run usage this month, far inside
  Cloud Run's free tier. So the cap appears to measure usage before the free tier is taken off, and
  a $10 cap allows $10 at list price.
- **Lifting it** is a request in the console. The service answered again about 6 minutes after it,
  with a new instance. Until the request completes, the cap can't be set again.

### Probes and billing (task 5.5, 2026-12-21)

The idle hour from 00:45 to 01:45 UTC, with no request, read from Cloud Monitoring's
`container/billable_instance_time` in 10-minute windows: 2 s in all. An instance left from the last
cold start stayed idle until 00:59, was stopped, and the 2 s fall in the window of its shutdown.
After that no instance ran, and nothing probed the service: the startup check runs only while an
instance starts. With `--cpu-throttling`, an idle instance is billed nothing.

### Anthropic's wait at 10 requests a minute (task 5.7, 2026-12-21)

None met. The seven real calls, one for task 4.3 and six for task 5.4, each got a 200 within
5.8 s, with no 429. Nothing was forced.

### The cold start (task 5.4, 2026-12-21)

Startup CPU boost off, at 2 vCPU and 2 GiB in the second-generation environment, with the fixture
image. Each run came after 20 idle minutes, when no instance was left. It sent `/ready` through the
proxy, then one question: "How does TCP open a connection with a three-way handshake?". Times are
from the request to `/ready`, on the client and in the log.

| Run | Ollama ready | Startup check passed | `/ready` | Answer | Answered after |
| --- | --- | --- | --- | --- | --- |
| 1 | 8.7 s | 20.2 s, third try | 503 at 50.5 s: `answer_model` `timed_out` | 2.0 s, generation 1.7 s | 52.6 s |
| 2 | 7.3 s | 20.1 s, third try | 200 at 47.0 s | 5.5 s, generation 5.3 s | 52.7 s |
| 3 | 6.6 s | 10.2 s, second try | 200 at 36.6 s | 1.8 s, generation 1.5 s | 38.5 s |

Then three more runs the same way with startup CPU boost on, revision `rfc-qa-00003-8b7`:

| Run | Ollama ready | Startup check passed | `/ready` | Answer | Answered after |
| --- | --- | --- | --- | --- | --- |
| 1 | 6.5 s | 10.1 s, second try | 200 at 37.4 s | 2.2 s, generation 1.9 s | 39.7 s |
| 2 | 6.9 s | 20.1 s, third try | 200 at 47.4 s | 5.7 s, generation 5.2 s | 53.2 s |
| 3 | 7.1 s | 20.2 s, third try | 200 at 45.9 s | 2.5 s, generation 2.3 s | 48.4 s |

- **From idle to an answer took 38 to 53 s, with boost on or off.** The instance starts within 0.1 s of the request.
  Ollama and the embedding model are ready by 7 to 9 s, and uvicorn by 9 to 11 s. The startup check
  runs every 10 s, so passing it adds up to 10 s more.
- **The first readiness check is slow.** After the startup check passed it took 26 s, 26 s, and in
  run 1 more than the 30 s deadline, which reported the answer model's check as `timed_out`. With
  boost on it took 25 to 27 s, so it isn't short of CPU. On a warm instance it takes 0.08 s. It took
  12 s on the instance a deploy started, which had been up for 40 s before its first `/ready`. Each run's
  question came after the checks, so it found the server warm, and the server's line has
  `cold_start: false`. How long a visitor's first question takes on a cold instance, with no
  `/ready` before it, wasn't measured.
- **The supervisor's thread count:** 3 at 2 vCPU with boost off, and 4 with boost on (5 on the
  instance the first deploy started). The supervisor rounds the cgroup's CPU quota up, so the quota
  Cloud Run sets is somewhat above the vCPU count.
- **Memory:** 35 to 39 % of the 2 GiB limit, about 0.7 to 0.8 GiB, at most 39 % in any minute.
- **An idle instance stays 15 minutes,** then is stopped (`SIGTERM`), and the next request starts a
  new one. Each cold run billed 36 to 54 s of instance time, and the 10-minute windows with an idle
  instance billed none.

### The request log (task 5.6, 2026-12-20)

- **Cloud Run's request log** (`run.googleapis.com/requests`) keeps for each request: the time, the
  method, the full URL with any query string, the status, the request and response sizes, the
  latency, the protocol, the user agent, a referrer when one is sent, the trace and span IDs, the
  instance ID, and `remoteIp`, the visitor's address. The server can't turn it off.
- **The server's own line** (stderr, read as structured JSON) has the request ID, method, path,
  status, outcome, timings, token counts, error code and detail, and the question's length, but not
  the question, the address or the user agent. It has no `severity` field, so Cloud Logging files
  it as `DEFAULT`. Uvicorn's access log is off, so no other line names an address.
- **For how long:** both go to the `_Default` bucket, which keeps them for 30 days, unlocked, with
  no other sink. Audit logs go to `_Required`, which Google keeps for 400 days.

### Work after the 504 (task 5.2, 2026-12-20)

Run through the proxy against `rfc-qa-faults`, with the probe at its defaults. After each 504 nothing
reached `rfc-qa-faults` for 300 s (TRICKLE: 720 s), so its instance had no request and so no CPU
beyond the throttled share; then a `/health` request, and 150 s more of watching.

| Run | Reply | Tries reached the probe at | The slot was freed |
| --- | --- | --- | --- |
| `HANG` 1 | 504 `TIMED_OUT` at 30.2 s | 0.3, 61.1, 122.2 s, all while idle | at 182.2 s, while idle: a `late` line, `MODEL_UNAVAILABLE` |
| `HANG` 2 | 504 at 30.3 s | 0.4, 61.0, 122.0 s, all while idle | at 181.8 s, while idle |
| `HANG` 3 | 504 at 30.3 s | 0.4, 61.2, 122.2 s, all while idle | at 182.0 s, while idle |
| `TRICKLE`, with a length | 504 at 30.1 s | 0.2, 61.0, 122.0 s, all while idle | at 181.9 s, while idle |
| `TRICKLE`, chunked | 504 at 30.1 s | 21.9 s, one try | at 624.3 s, while idle: a `late` line, answered after 602.6 s of generation |
| `WAIT` | 503 `MODEL_UNAVAILABLE` at 0.4 s | 0.3 s, one try | at once |

- **An idle instance kept working.** Each try came on time, 60 s apart with a retry wait under a
  second, and the slot was freed about 182 s after the question, long before the next request.
  The request after it found nothing left to do. Three tries of 60 s each make the 182 s, well
  inside the 436 s bound.
- **The first trickle wasn't a trickle on Cloud Run.** Cloud Run's front end holds back a response
  that declares its `Content-Length` until the body is complete: `curl` to the probe got no body
  byte in 70 s. So each try looked to the SDK like a hang and timed out at 60 s. The probe kept each
  trickle in flight for its full 600 s regardless, since the front end didn't pass the caller's
  disconnect on. The fake now sends a trickle chunked, with no length, and the front end passes
  each byte on as it comes: through Cloud Run, bytes arrived at 0.2, 20.2 and 40.2 s.
- **A chunked trickle held the slot for 624 s,** past the 436 s bound, with one try and no request
  reaching `rfc-qa-faults` until 780 s. The first try came at 21.9 s because the instance had gone
  cold and loaded the embedding model first.
- **The SDK's timeout is per read.** Against the fake on the owner's machine, trickling for 45 s
  with a byte every 5 s, an SDK client with a 20 s timeout and no retries got its answer after
  45 s. So a reply from Anthropic that trickles holds the slot for as long as it trickles.

### The visitor's address (task 5.1, 2026-12-20)

`curl` over IPv4 to the probe's `/headers`, with each set of headers below. The owner's network had
no IPv6 route, so there was no IPv6 run. In every case the request log's `remoteIp` was the owner's
address, the entry Cloud Run appended, and never a forged one.

| Sent | `X-Forwarded-For` the container got | `Forwarded` the container got |
| --- | --- | --- |
| Nothing | `<client>` | `for="<client>";proto=https` |
| `X-Forwarded-For: 203.0.113.7` | `203.0.113.7,<client>` | `for="<client>";proto=https` |
| `Forwarded: for=203.0.113.8;proto=https` | `<client>` | `for=203.0.113.8;proto=https,for="<client>";proto=https` |
| Both, the first with two entries | `203.0.113.7, 198.51.100.9,<client>` | `for=203.0.113.8,for="<client>";proto=https` |

- **Cloud Run appends the client's address as the last entry** of both headers, after a comma with
  no space, and keeps whatever the client sent before it. Only the last entry can be trusted; the
  first can be anything a visitor likes.
- **The other headers it adds:** `X-Forwarded-Proto: https`, `X-Cloud-Trace-Context` and
  `traceparent`. No `X-Real-IP` or `Via`.

### The probe and the fault service (task 4.4, 2026-12-20)

- **What runs:** `rfc-qa-probe`, public (`allUsers` holds `roles/run.invoker`), at most one
  instance, 1 vCPU and 512 MiB, a request timeout of 3,600 s so a trickle can outlast the slot's
  436 s; and `rfc-qa-faults`, private, with `rfc-qa`'s image and limits, `ANTHROPIC_BASE_URL` set to
  the probe and a dummy key in a plain variable. Both run as `rfc-qa-faults-run`, which appears in
  no policy: not the project's, the organization's, the secret's or the repository's, and no one may
  act as it. `rfc-qa`'s only key is the secret reference; neither other service has one.
- **The SDK sends the key as `Authorization: Bearer`** (anthropic 2.22.0), not as `x-api-key`. So
  Cloud Run's front end sees it before the container does.
- **The first call to the probe failed.** It came about 55 s after the probe was made public, and
  Cloud Run refused it with 401, "The access token could not be verified": until the `allUsers`
  grant takes effect, Cloud Run checks a bearer token it's given. `rfc-qa-faults` turned that into
  503 `MODEL_UNAVAILABLE` after 20 s. A minute later the same token passed, and the question got the
  fake's answer with a citation, in 0.35 s, with the try on the probe's `/tries`. A public service
  needs a minute or two after its grant before it's tested.

### The first answer (task 4.3, 2026-12-20)

- **One question through the proxy,** the image tests' TCP handshake question, with the smoke key:
  200 in 2.9 s at the client, `found` true, one citation (RFC 793 §3.9, from the fixture index).
  The server's timings: 2,849 ms in all, 347 ms retrieval, 2,491 ms generation, 915 prompt and 178
  answer tokens, not a cold start.
- **The logs:** the server's line reaches Cloud Logging as a structured entry from stderr, with the
  question's length and not its text. Cloud Run's request log has the status, a latency of 2.86 s
  and, as `remoteIp`, the owner's public address, since the proxy runs on the owner's machine.

### The private service (task 4.2, 2026-12-20)

- **The deploy** made revision `rfc-qa-00001-k7x` with every setting asked for. Two defaults came
  with it: startup CPU boost is on, and each instance accepts up to 160 requests at once. The
  server's own cap on questions in flight still applies.
- **Who can invoke it:** the service's own policy is empty. In the project's policy, `roles/owner`
  (the owner) and `roles/run.serviceAgent` (Cloud Run's agent) include `run.routes.invoke`; none of
  the other roles granted there or in the organization's policy does.
- **Without a token** `/health` and `/ready` are refused with 403. With the owner's identity token,
  `/health` took 0.3 s and `/ready` 12 s, all its checks ok.
- **Through `gcloud run services proxy`** (the `google-cloud-cli-cloud-run-proxy` package, for a
  `gcloud` installed from apt), `/health`, `/ready` and the page returned 200. The proxy forwards to
  the service's older address, `rfc-qa-<hash>-uc.a.run.app`, which the service answers as well as
  the `<project number>.us-central1.run.app` one the deploy printed.

### The first push (task 4.1, 2026-12-20)

- **What went up:** the fixture image (tag `fixture`, index digest `sha256:056ea328…`) and the probe
  (tag `latest`, `sha256:f16bf3e0…`), built locally for `linux/amd64` and pushed after the grants
  were checked again. `gcloud auth configure-docker` added the one registry host,
  `us-central1-docker.pkg.dev`, to Docker's credential helpers.
- **Each tag is an image index of two manifests:** the `linux/amd64` image and a provenance
  attestation, which BuildKit adds by default. The attestation records the base image's digest, the
  build contexts by name, the Git remote's public URL and the commit. It holds no local path,
  account name or key. The commit was `HEAD`, though the tree had uncommitted changes, so the
  recorded revision isn't exactly what was built. A build from a clean commit, as CD's will be,
  doesn't have that gap.

### The project's services (task 3.1, 2026-12-19)

- **A new project's defaults:** 23 services, on before any was asked for: `analyticshub`,
  `apptopology`, `bigquery`, `bigqueryconnection`, `bigquerydatapolicy`, `bigquerydatatransfer`,
  `bigquerymigration`, `bigqueryreservation`, `bigquerystorage`, `cloudapis`, `cloudtrace`,
  `dataform`, `dataplex`, `datastore`, `logging`, `monitoring`, `servicemanagement`,
  `serviceusage`, `sql-component`, `storage-api`, `storage-component`, `storage` and `telemetry`.
- **Turned on with the three:** `containerregistry` and `pubsub`.
- **Turning off the defaults:** each was refused at first because `cloudapis` depends on it. Once
  `cloudapis` was off, all but two turned off without `--force`. Google refused `storage-api`
  (needed by `run` and `containerregistry`) and `storage-component` (needed by `run`).
- **What stays on, 11 services:** `run`, `artifactregistry`, `secretmanager`, `containerregistry`,
  `pubsub`, `storage-api`, `storage-component`, `logging`, `monitoring`, `servicemanagement` and
  `serviceusage`. Neither `cloudbuild` nor `containerscanning` is among them.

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
- [Cloud Run changes later] → Findings are dated. Change 5 tests forged headers again before it
  relies on the address.

## Migration Plan

Nothing has been deployed before. Undoing the change is deleting the services. Deleting the project
removes everything, and the guide gives both.

## Open Questions

- The CPU and memory to settle on. The measurements start at 2 vCPU and 2 GiB, and the guide records
  what was used.
- Whether startup CPU boost is worth its cost. The cold start is timed with it off, and with it on
  if the first times are long.

  *Answered 2026-12-21 (task 5.4): it isn't.* The first times were long, so both were timed, and boost
  changed none of them: 38 to 53 s to an answer either way. The guide's deploy turns it off.
