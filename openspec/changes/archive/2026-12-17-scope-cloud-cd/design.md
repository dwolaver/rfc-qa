# Design

## Context

See proposal.md, "Why". This design keeps the research of 2026-12-17, because each of step 8's
changes needs part of it. It separates what was measured, what a source says and what is still
unverified. Nothing was deployed, and no paid call was made. None of it is legal advice.

What constrains step 8 today:

- The image is `linux/amd64`, about 566 MB compressed before the page and index, uses about 700 MB
  of memory, and its supervisor gives the server 35 seconds to stop.
- `rfc-serve` sees no visitor address behind a proxy, has no per-visitor limit, logs each question
  as typed, and serves `/docs`, which loads scripts from jsDelivr at a floating major version.
- The repository is public, so its logs, artifacts and caches are too. Its one ruleset covers `main`
  only, it has no deploy environment, and its actions aren't pinned by SHA.
- Its OIDC subjects use GitHub's [immutable format][oidc], with the owner's and the repository's
  IDs, so trust policies in the older format won't match.
- The index exists on the owner's machine. Its hash and its RFCs' hashes are committed.

### Measured: the SDK's retries

`rfc-serve` ran on loopback with the real index, a fake Ollama and a fake Anthropic, with
`--timeout 4 --max-in-flight 1` and SDK 2.22.0.

| Anthropic replies | Visitor gets | Tries a question | `/readyz` afterward |
| --- | --- | --- | --- |
| 400, the customer's spend limit | 503 at once | 1 | 200, ready |
| 429, the tier's cap, no `Retry-After` | 503 after about 2 s | 3 | 200, ready |
| 429, `Retry-After: 120` | 504, then `BUSY` for the next visitor | 1, then waiting | 503, busy |

The replies' statuses follow [Anthropic's documentation][limits]. The SDK obeys `Retry-After` up to
4,294,967 seconds.

A waiting thread didn't hold up a stop: the server ended 0.2 seconds after SIGTERM.

### Measured: a US-only list

From DB-IP Lite's country database of December 2026:

- The US is 65,422 IPv4 and 33,763 IPv6 merged ranges, about 1.6 MB packed.
- Puerto Rico, Guam, the US Virgin Islands, American Samoa and the Northern Mariana Islands have
  codes of their own.
- Private and loopback addresses have no country.
- About 69% of the IPv4 addresses that GitHub publishes for Linux and Windows runners are in the
  US. The rest are mostly NL, IE and CA. Each range was classified by its first address, so this is
  an estimate.

### Measured: the 59 RFCs

By the notice in each file:

| RFCs | Notice | Reading |
| --- | --- | --- |
| 45 | The Trust's Legal Provisions | Whole, unmodified copies are expressly allowed |
| 6: 2246, 2581, 2616, 2818, 2988, 3168 | RFC 2026's full statement | Copying is expressly allowed |
| 4: 4346, 5077, 5246, 5280 | BCP 78 | The [FAQ][faq] allows whole copies |
| 3: 1122, 1323, 2018 | "Distribution of this memo is unlimited" | Allowed, though less explicitly |
| 1: 793 | None | The FAQ gives no definitive advice on RFCs from before 1986 |

The RFC Editor's index puts 57 in the IETF stream and 793 and 1122 in Legacy. None is an
Independent Submission. 19 carry the legend about material from before November 2008, which limits
modification, and none carries a blanket ban on derivative works.

### Cost

From the v0.5.0 baseline's tokens, at $0.10 and $0.50 per million:

- A typical question costs about $0.00034, so $5 buys about 15,000.
- The largest, at the prompt budget's bound, costs about $0.0012, so $5 buys about 4,100.
- With no guardrail, eight busy slots at under 2 seconds an answer could spend about $136 a day.

## Goals / Non-Goals

**Goals:**

- One record of step 8's decisions, the evidence for them and what each change must still prove.
- An order in which nothing is pushed before its terms are settled, and nothing is public before
  its guardrails are proven.

**Non-Goals:**

- The design of any one change: names, schemas, flags and values not given here are that change's.
- Lifting `container-image`'s rule against a push. Change 2 does.
- Availability beyond one region and one instance, or failover.

## Decisions

### 1. Cloud Run is public, and Azure Container Apps is a proof

Cloud Run scales to zero and has a [spend cap][cap]. The cap works on late estimates at list price,
before credits, the owner pays any overshoot, and it doesn't cover Artifact Registry, Logging,
Storage or Secret Manager. Azure's pay-as-you-go has [no spending limit][azure-limit], and its
[budgets stop nothing][azure-budget].

Each release creates Azure's registry and app, admits only the runner's address, asks one question,
deletes both and checks that they're gone. Its identity is confined to one empty, permanent resource
group, and it has its own key. A failed proof doesn't block the public deploy.

*Alternatives:* AWS, which the owner doesn't need: App Runner is [closed to new customers][runner],
and ECS Express adds a load balancer's standing cost. Azure as a standby, at about
[$5.07 a month][acr] for a registry and a second set of guardrails, or as failover: the owner wants
only proof that it deploys.

### 2. US only, checked in the app, at the `run.app` address

Anthropic's [usage policy][aup] prohibits giving end users access against its
[supported regions][regions], which count where a person physically is. The owner narrowed this to
the US, with territories excluded.

- The app checks the routes that call the answer model and refuses an address it can't place.
- The list holds both IPv4 and IPv6, comes from DB-IP Lite (CC BY 4.0, credited on the page), is
  checked by hash and is refreshed at each release.
- The check is off by default, since local and CI addresses have no country. The public deploy
  turns it on, and readiness says whether it's on.
- uvicorn's `--forwarded-allow-ips '*'` isn't used: it takes the leftmost address, which the visitor
  writes. The app takes the entry Cloud Run appends, which change 3 identifies.

*Alternatives:* a Cloudflare Worker, the fallback if change 3 can't identify that entry. It adds a
platform and an origin secret, and `workers.dev` [rejects default Python clients][workers]. A load
balancer with Cloud Armor costs about $24 a month and a domain. A custom domain by Cloud Run's
domain mapping is [Preview and not recommended for production][mapping].

### 3. Guardrails in layers

| Layer | Value | What it's for |
| --- | --- | --- |
| Public workspace's spend limit | $5 a month | The bound on public model calls |
| That workspace's rate limit | 10 requests a minute | Slows draining the month |
| Per visitor, in the app | 5 a minute, 30 a day | Fairness only: it resets on scale to zero |
| Cloud Run instances | At most 1 | Bounds compute and keeps the counts in one place |
| Cloud Run's spend cap | $10 a month | Compute. The free CPU alone is $4.32 at list price |
| Smoke and Azure keys | $1 a month each | Tests can't use the public budget |
| Prepaid credit | $10 at a time, no auto-reload | Bounds the whole account |

A bad month is about $17 and a bad year about $204, plus the cap's lag and small uncapped items.
Answers without the RFCs stay off.

At 10 requests a minute the month lasts about a day of sustained abuse at typical sizes, but only
about 7 hours at the largest.

**Alerts,** on before the link is public:

- The public key's workspace [emails the owner][notify] at $2.50 and $4. At that rate, $2.50 leaves
  about 12 hours at typical sizes and about 3 at the largest.
- Cloud Run's cap [emails][cap] the billing administrators and project owners at 50%, 80% and 100%.
  Neither the thresholds nor the recipients can be changed.

**Abuse.** The owner stops it by hand, in one of two ways, both in change 6's runbook:

- Disable the public key. Answers stop with `MODEL_UNAVAILABLE` and the page stays up.
- Set the public service's ingress to [internal][ingress]. All of it goes offline.

With only a question's length logged (decision 5), abuse shows by volume, cost or someone's report,
never by content, so a breach of Gemma's use policy can't be seen in the log. The owner accepted
this on 2026-12-17, rather than keep what visitors type.

*Alternative:* leave abuse handling for later. The roadmap requires it before the link is public.

### 4. Cap the SDK's wait before setting any rate limit

A low rate limit produces the 429 that held the slot above. Change 1 caps the wait, so that the
bound `rfc-serve` states is its own.

### 5. Log a question's length only

The question as typed helped while only the owner ran the server. In public it keeps what visitors
type. Length only becomes the default. The terms page says what is logged, including what Cloud
Run's own request log keeps.

### 6. A smaller public surface

`/docs` is off in the image. The health checks get paths that don't end in `z`, because Cloud Run
[reserves some that do][known].

### 7. The RFCs: keep all 59, and push only to private registries

The index and the whole RFC files ship together, as step 7 built them. The owner accepts RFC 793's
small risk. Removing it would need a new index and baseline.

The IETF Trust passed its rights to the [IETF IPMC][ipmc] in February 2026. The IPMC's
[TLP 6.0 draft][tlp6] says it changes no licensing terms for the IETF stream (1.3) and leaves earlier
documents under the terms they were published with (2.c). It's a draft that gives three effective
dates. RFC 9846, the newest here, names the Trust's provisions in its own notice.

Change 2 records this in the spec and the guide, after reviewing the notices of Ollama's Go modules.
Until it merges, no image, index or RFC file is uploaded to a registry or bucket. That includes a
fixture image, since the Go notices gate any push.

### 8. CD on a release tag

```
  release tag --> approved environment --> build once, test
                                                |
                      +-------------------------+-------------------+
                      v                                             v
            smoke service: IAM only, check off              Azure proof:
            one cited answer                                runner's IP only, check off
                      | pass                                one cited answer, delete
                      v
            public service: check on
            readiness says so
```

- A tag ruleset and an environment that accepts only release tags. The environment matters for
  OIDC too: a job with one has the environment in its subject in place of the tag.
- Actions in the deploy workflow are pinned by SHA, and no cloud credential is stored in GitHub.
- The index, its RFCs and the country list come from a private bucket and are checked against
  committed hashes. None goes to an artifact, a cache or a log.
- The image is copied by digest, not rebuilt. The registry keeps three.
- The smoke service exists because a runner outside the US would be refused by the public one. A
  bypass token would be a hole in the check.

### 9. Accept Cloud Run's 10 seconds to stop

Cloud Run gives [10 seconds][contract] after SIGTERM, and no setting was found. It lets requests
finish on scale-in and signals a busy container only in exceptional cases, and a typical answer
takes under 2 seconds. Azure's grace is [configurable][aca] and is set to 45.

### 10. Anthropic's own API, on amd64

The measured requests are Anthropic's API, so Bedrock and Vertex would need measuring again. Both
clouds run amd64, so there's no Arm build.

### 11. A short terms page

It binds visitors to Gemma's use restrictions and links its terms and policy, as [Gemma's terms][gemma]
require of a hosted service. It says that a language model writes the answers and that they must be
checked, as Anthropic's policy and [commercial terms][commercial] require, that questions are
answered in the US only and what is logged, and that access may be limited or withdrawn for abuse.
It credits DB-IP.

### 12. End on 2027-12-31, or when the model is retired

Claude Haiku 5.5 retires [not sooner than 2027-10-07][retire], with at least 60 days' notice. If
that comes first, the service ends then, rather than measuring another model.

- A teardown workflow is run by hand, with the date in the owner's calendar. GitHub turns off
  scheduled workflows after 60 days without activity in a public repository.
- A demo is recorded before launch, so the README has something to show afterward.
- Both cloud accounts are pay-as-you-go from the start: Google's trial
  [stops everything at 90 days][gcp-free], and Azure's [at 30][azure-free].
- Anthropic's credit [expires after a year and isn't refunded][credit], hence small purchases.

## What each change carries

| Change | Decisions | Must prove or settle |
| --- | --- | --- |
| 1. Harden the server | 4, 5, 6 | The slot's bound holds with a long `Retry-After` |
| 2. Settle the terms | 7 | The Go modules' notices, and whether TLP 6.0 is final |
| 3. First private deploy | 1, 9 | The unverified list below, on the platform |
| 4. Guard the link | 2, 3 | Forged headers don't change the visitor's address. Both alerts are set up |
| 5. CD | 1, 8 | A prerelease tag deploys privately, the proof leaves nothing, and a deploy doesn't undo a shutdown. It merges before archive |
| 6. Prepare to go public | 3, 11, 12 | The terms page, demo, and runbook for teardown and abuse, with both ways to stop tried |
| 7. Release v0.8.0, go public | All | Guardrails proven on the deployed release, then access opened and the link added |

The link is added in change 7 rather than 6, because it can't work until the release has deployed.

## Still unverified

| What | Why it matters | Settled in |
| --- | --- | --- |
| Which `X-Forwarded-For` entry Cloud Run appends without a load balancer. Secondary sources say the rightmost | The US check and the visitor limits rest on it | 3 |
| Whether `/healthz` and `/readyz` are among the reserved paths, for probes and from outside | Deploys and smoke tests | 3 |
| What happens to a thread still working after a 504, with CPU only during requests | A held slot may thaw late, or never | 3 |
| Whether probes work with request-based billing. The billing page's wording is unclear | Idle cost | 3 |
| Cold start, and the CPU limit as the supervisor reads it | The 30 second deadline and Ollama's threads | 3 |
| The spend cap's launch stage, and whether free usage counts toward it | It may trip early or change | 3 |
| How long Cloud Run's logs keep visitors' addresses | The terms page | 3 |
| What Azure does with work after a 504 | Only if Azure ever serves visitors, which isn't planned | Not planned |
| Whether TLP 6.0 was adopted, and as drafted | Decision 7's record | 2 |

## Risks / Trade-offs

- [A VPN, or a wrong country record, gets past or is wrongly refused by the check] → Accepted. It's a
  reasonable control, not a guarantee of compliance.
- [The country list ages between releases over the year] → Refreshed at each release. Change 4
  documents a refresh without one.
- [Visitors behind one address share a limit, and one visitor has many IPv6 addresses] → Change 4
  chooses the IPv6 prefix it counts by and bounds the table.
- [Cloud Run can pass its instance limit for a while, as during a deploy] → The workspace's limits
  don't depend on the instance count.
- [Draining takes about 7 hours at the largest prompts] → Change 4 considers an input-token rate
  limit beside the request limit, and the workspace emails at half the budget.
- [An email isn't seen in time] → Each limit still stops its own spending, until the next month or
  until the owner lifts it. At the workspace's spend limit, answers stop with `MODEL_UNAVAILABLE`
  and the page stays up. At Cloud Run's cap, Google [pauses the service][cap], so the page goes
  offline too.
- [Lifting Cloud Run's cap by hand leaves it off for the rest of the month] → The runbook says
  to raise the target when lifting it, or to leave the service paused. Change 6 writes that down.
- [Abuse can't be seen by content] → Accepted, under decision 3.
- [A deploy could reopen a service the owner shut] → Change 5's deploy leaves ingress and the key as
  it finds them.
- [A spent budget or a disabled key still reports ready] → The emails warn of spending from launch.
  Step 9's monitoring shows that the service can't answer.
- [Evaluation runs and the service draw on one prepaid balance] → Check the balance before either.
- [Losing the Google account loses CD's copy of the index] → The original stays on the owner's
  machine.
- [A hosted MCP server reaches the API from a US address, whoever uses it] → Step 10 decides it with
  where that server runs.

## Open Questions

Neither changes this change's tasks.

- Which tool creates the cloud resources, command-line scripts or Terraform. Change 3 decides.
- The value of the cap on the SDK's wait. Change 1 decides.

[acr]: https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20'Container%20Registry'%20and%20skuName%20eq%20'Basic'%20and%20armRegionName%20eq%20'eastus'
[aca]: https://learn.microsoft.com/en-us/azure/templates/microsoft.app/containerapps
[aup]: https://www.anthropic.com/legal/aup
[azure-budget]: https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/tutorial-acm-create-budgets
[azure-free]: https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/avoid-charges-free-account
[azure-limit]: https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/spending-limit
[cap]: https://docs.cloud.google.com/billing/docs/how-to/budgets-spend-caps
[commercial]: https://www.anthropic.com/legal/commercial-terms
[contract]: https://docs.cloud.google.com/run/docs/container-contract
[credit]: https://support.claude.com/en/articles/8977456-how-do-i-pay-for-my-claude-api-usage
[faq]: https://trustee.ietf.org/about/faq/
[gcp-free]: https://docs.cloud.google.com/free/docs/free-cloud-features
[gemma]: https://gemma.ai/resources/terms/
[ingress]: https://docs.cloud.google.com/run/docs/securing/ingress
[ipmc]: https://www.ietf-ipm.org/
[known]: https://docs.cloud.google.com/run/docs/known-issues
[limits]: https://platform.claude.com/docs/en/api/rate-limits
[mapping]: https://docs.cloud.google.com/run/docs/mapping-custom-domains
[notify]: https://support.claude.com/en/articles/9796807-creating-and-managing-workspaces
[oidc]: https://github.blog/changelog/2026-04-23-immutable-subject-claims-for-github-actions-oidc-tokens
[regions]: https://www.anthropic.com/supported-countries
[retire]: https://platform.claude.com/docs/en/about-claude/model-deprecations
[runner]: https://docs.aws.amazon.com/apprunner/latest/dg/apprunner-availability-change.html
[tlp6]: https://www.ietf-ipm.org/uploads/IETF-IPMC-IETF-Technical-License-Provisions-6.0-DRAFT-JULY-19-2026-clean.pdf
[workers]: https://developers.cloudflare.com/workers/configuration/routing/workers-dev/
