# Proposal

## Why

Step 8 puts a public link to the service in the README. Before it does, the service must answer
questions only from visitors in the US and Canada, where its intended audience is, which also keeps
it within the regions Anthropic's usage policy supports. It must also stop one visitor from using up
the month's $5 of public questions, and warn the owner as spending rises. Change 3 found the one
address the service can trust on Cloud Run: the last `X-Forwarded-For` entry, which Cloud Run
appends. Change 4 bounded every model call. This change, the fifth of step 8, builds the guards on
both, before CD (change 6) deploys the public service.

## What Changes

- **The visitor's address:** `rfc-serve` can take it from the last `X-Forwarded-For` entry, the one
  Cloud Run appends, and ignore what the visitor wrote before it. By default it keeps using the
  connection's address.
- **The US and Canada only:** `rfc-serve` can check each question's address against a list of the
  addresses it serves, IPv4 and IPv6, built from DB-IP Lite's country data: the US, without its
  territories, and Canada. A visitor elsewhere, or at an address the list can't place, gets 403
  `REGION_NOT_SERVED`, a code
  that stays right if more countries are served later. The page, the list
  of RFCs and the health checks stay open to everyone.
- **Per-visitor limits:** `rfc-serve` can limit each visitor to 5 questions in a sliding minute and
  30 in a sliding 24 hours, counting an IPv4 address alone and an IPv6 address by its /64. A
  question counts once it takes a slot, whatever its outcome. Past a limit the visitor gets 429
  `RATE_LIMITED` with `Retry-After`. The counts are kept in memory only, for at most 10,000
  visitors.
- **The schema:** `REGION_NOT_SERVED` and `RATE_LIMITED` join the API's error codes for good,
  whether the guards are on or off. The page shows their messages as it shows any error's, and
  links "IP Geolocation by DB-IP" beside its credit to the IETF, as DB-IP's licence asks.
- **One switch in the image:** `RFC_QA_PUBLIC=1` turns on all three guards at once, with the
  list the image holds. Without it they're off, as for the smoke service and the Azure proof.
  `/ready` and the startup log say whether they're on.
- **The list in the repository:** a script builds the list from DB-IP Lite's CSV for the country
  codes it's given. The list of the US and Canada, about 1 MB gzipped, is committed beside a note
  that credits DB-IP under CC BY 4.0 and says how to refresh it, whenever the owner chooses. The
  image copies it like any other file.
- **Alerts:** the owner creates the public key's Anthropic workspace, with a $5 monthly limit,
  10 requests a minute and emails at $2.50 and $4, and no key yet. The guide records it. Cloud
  Run's cap already emails at 50%, 80% and 100%.

Nothing here is deployed. The guards are proven by unit, API and image tests, with the header
shapes change 3 measured on Cloud Run, forged entries included. CD proves them on the platform.

## Capabilities

### New Capabilities

-  `visitor-access`: who may ask a question and how often: the visitor's address behind a proxy, the
  check of where a visitor is, the per-visitor limits, their flags, and what a refused visitor gets.

### Modified Capabilities

- `http-api`: two new error codes and their statuses, request log outcomes for refused and limited
  questions, and readiness that says whether the guards are on.
- `container-image`: the switch that turns the guards on, and the list with its credit.
- `cloud-deployment`: the public key's workspace, with its limits and spending emails, and the
  guide's section on it.
- `web-page`: a link crediting DB-IP beside the credit to the IETF, which DB-IP's licence asks of a
  page that uses its data.

## Impact

- **Code:** a new module in `src/rfc_qa/api/` for the address, the list and the limits;
  `src/rfc_qa/api/app.py` checks questions and reports readiness; `src/rfc_qa/api/command.py` adds
  the flags; `scripts/container_entrypoint.py` reads the switch; a new script builds the list.
- **Image:** `Dockerfile` copies the committed list and its note; its licence files credit DB-IP.
- **Data:** the list and its note, committed. DB-IP Lite is CC BY 4.0, which allows that with a
  credit.
- **Page:** the committed copy of the schema and the types generated from it gain the two codes,
  and the page gains the link crediting DB-IP.
- **Tests:** unit tests of the address, the list and the limits; API tests of each guard; image
  tests with the switch on and off.
- **Docs:** `docs/api.md`, `docs/docker.md`, `docs/cloud-run.md`, `ARCHITECTURE.md`,
  `CHANGELOG.md` and `docs/roadmap.md`.
- **No new dependency.** The lookup uses Python's `ipaddress` and `bisect`.
- **Owner's action:** creating the public workspace in Anthropic's console. No cloud resource
  changes, and no paid call.
- **Out of scope:** the deploy (change 6), the terms page and its credit to DB-IP (change 7), and
  answers without the RFCs, which stay off in the image.
