# Proposal

## Why

Step 8 puts a paid, public service on the internet, and the roadmap leaves 13 decisions to it, plus a
14th outside that list: serving through Bedrock or Vertex. The owner made them on 2026-12-17. The
roadmap should record them, and the order of the work, before any of it starts.

## What Changes

The roadmap gets a section for step 8 with these decisions. [The design](design.md) gives the reason
and the evidence for each.

- **Providers.** Google Cloud Run serves the public link at its `run.app` address. Azure Container
  Apps is a proof: each release is deployed there, tested and torn down, and is never public. There's
  no AWS, Arm, Bedrock or Vertex.
- **Who may ask.** Only visitors in the US, territories excluded, by a check in the app on the routes
  that call the answer model. The page and the list of RFCs stay readable everywhere.
- **Budget and guardrails.** $5 a month for public questions, about $17 in a bad month overall. A
  workspace spend limit and rate limit, per-visitor limits, one instance and a cap on Cloud Run.
  Answers without the RFCs stay off.
- **Alerts and abuse.** Spend alerts are on before the link is public. On abuse, the owner disables
  the public key or closes the service's ingress. Abuse is noticed by volume, cost or a report, never
  by a question's content, which isn't logged.
- **The server in public.** The SDK's wait between tries is capped, the request log keeps a
  question's length only, `/docs` is off, and health paths don't end in `z`.
- **Terms.** All 59 RFCs stay, with RFC 793's small risk accepted by the owner. Images go only to
  private registries, once the notices of Ollama's Go modules are reviewed. The site gets a short
  terms page, which binds visitors to Gemma's use restrictions and says that access may be limited or
  withdrawn for abuse.
- **CD.** A release tag deploys, through an approved environment and OIDC. The index comes from a
  private bucket. One build is promoted by digest, and a private smoke service is tested before the
  public one changes.
- **End of life.** The service ends on 2027-12-31, or earlier if its answer model is retired first.

Step 8 becomes seven changes, in this order:

1. Harden the server.
2. Settle the terms.
3. The first private deploy.
4. Guard the link.
5. CD.
6. Prepare to go public.
7. Release v0.8.0, then open the link and add it to the README.

The roadmap also hands two findings on:

- **To step 9:** a service that has spent its budget, or whose key is disabled, still reports ready.
  Step 8's emails warn of the spending, but monitoring has to show that it can't answer.
- **To step 10:** a hosted MCP server would get around the US check.

Out of scope: building any of it, creating cloud resources, changing GitHub's settings, and lifting
the rule against pushing an image, which change 2 does.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. This change records a plan, and no behavior changes, so it sets `skip_specs: true`. Each of
step 8's changes specifies the behavior it builds. In particular, `container-image`'s "Keep the image
private" stands until change 2 changes it.

## Impact

- **Documentation:** `docs/roadmap.md`, `CHANGELOG.md`, and the sentences in `docs/api.md` and
  `docs/docker.md` that point at decisions that are no longer open. The README's diagram doesn't
  change.
- **`ARCHITECTURE.md`:** none. It describes only what the code implements.
- **Code, dependencies, CI and cloud resources:** none.
