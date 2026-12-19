# Proposal

## Why

Step 8's public deploy rests on things Cloud Run does that nobody here has measured: which
`X-Forwarded-For` entry it appends, what becomes of a question's work after the 504 when CPU is
given only during requests, how long a cold start takes, and whether `/health` and `/ready` reach
the container. The archived `scope-cloud-cd` change listed them as unverified, and `harden-server`
handed on four more. Changes 4 and 5 build on the answers, so this change deploys by hand, privately,
and measures them first.

## What Changes

- **A Google Cloud project of its own for rfc-qa,** in the owner's organization, in `us-central1`,
  with only Cloud Run, Artifact Registry and Secret Manager turned on. Cloud Build and Container
  Scanning stay off: their service agents could read the registry, which the image's boundary
  doesn't allow.
- **The fixture image is pushed** to a private Artifact Registry repository, after every grant that
  allows reading it is checked, as the `container-image` spec requires. The real index isn't pushed:
  its first push is CD's, in change 5.
- **rfc-qa runs privately on Cloud Run:** only the owner may invoke it, through `gcloud run services
  proxy`. It runs at most one instance, with CPU only during requests, as a runtime service account
  of its own that can read only the key's secret. The key is the smoke key, from a $1-a-month
  workspace, kept in Secret Manager. The project's Cloud Run has a $10 spend cap.
- **A probe, public while measuring, then deleted.** `tests/fake_anthropic.py` learns to hang, to
  trickle, to ask for a long wait, to log when each try arrives, and to return the headers it was
  sent. It runs as its own Cloud Run service, which rfc-qa reaches through `ANTHROPIC_BASE_URL` with
  a dummy key. It holds no key, no index and no RFC text.
- **What's measured, and recorded in the design:**
  - the `X-Forwarded-For` entry Cloud Run appends, with forged headers, and IPv6 if available;
  - `/health` and `/ready` from a probe and from outside;
  - work and a paid retry after the 504, and a hung or trickling model call, which settles whether a
    hard deadline is needed;
  - whether probes are billed while idle;
  - the cold start, and the CPU limit the supervisor reads;
  - the spend cap's launch stage, what reaching it does, and whether free usage counts;
  - what Cloud Run's request log keeps about visitors, and for how long;
  - the wait Anthropic asks for at 10 requests a minute, if the deploy meets one.
- **A guide, `docs/cloud-run.md`,** gives the commands to create the project, check its grants, push,
  deploy, reach the service and tear it down.
- **A finding that calls for a code fix,** such as a hard deadline, is recorded and goes to a change
  of its own. Reading the visitor's address is change 4's.

## Capabilities

### New Capabilities

- `cloud-deployment`: how the service is deployed on Cloud Run: its project, who may invoke it, its
  runtime identity and key, its platform settings and spend cap, and the guide that sets it up and
  tears it down.

### Modified Capabilities

None. The probe's behaviours are test tooling, and the image and the server don't change.

## Impact

- **New:** `docs/cloud-run.md`, the probe's `Dockerfile`, and the `cloud-deployment` spec.
- **Changed:** `tests/fake_anthropic.py`, whose new behaviours leave the image tests' unchanged;
  `docs/roadmap.md`; `README.md`; `CHANGELOG.md`; and `ARCHITECTURE.md` as far as it describes
  deployment.
- **Cloud:** a project with a private registry, one private service, and a probe that's deleted
  after measuring. A few dollars at most, within the $10 cap and the smoke workspace's $1.
- **Not changed:** the image, the server, the API, the page, the index, and CI, which still never
  pushes or deploys.
- **Not in this change:** Azure (change 5), the real index in any registry or bucket (change 5),
  the US check and visitor limits (change 4), CD (change 5), and the terms page (change 6).
