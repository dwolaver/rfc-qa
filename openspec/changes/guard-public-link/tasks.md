# Tasks

## 1. The visitor's address

- [ ] 1.1 Add `rfc_qa.api.visitors`, importable without FastAPI, with the address rule of design
  decision 1: the last entry of exactly one `X-Forwarded-For` header, IPv4-mapped addresses as
  IPv4, and no address otherwise. Verify with unit tests of every scenario in "Take the visitor's
  address from the proxy's entry", using the header shapes change 3 measured on Cloud Run, forged
  entries, a forged `Forwarded`, two headers, an entry with a port and an empty header.
- [ ] 1.2 Start uvicorn with `proxy_headers=False` in `rfc-serve`. Verify with a test that a
  loopback request carrying `X-Forwarded-For`, with `FORWARDED_ALLOW_IPS='*'` set, keeps the
  connection's address when `--behind-proxy` is off.

## 2. The list of the places served

- [ ] 2.1 Add `scripts/build_country_list.py`, which builds the list of design decision 2 from
  DB-IP Lite's country CSV, gzipped or not, for the codes it's given. Verify with tests on a small
  CSV: with `US,CA` both are kept and a `PR` range is left out; ranges that touch are merged, in
  both families; the source line names DB-IP Lite, the month, CC BY 4.0 and the codes; and no codes,
  or a CSV with no range for them, exits nonzero and writes nothing.
- [ ] 2.2 Add the list's reader to `rfc_qa.api.visitors`: it loads a plain or gzipped list, both
  families into sorted arrays, and finds an address by bisection, and refuses an empty list or a
  bad line. Verify with unit tests of the first, last and next address of a range in each family,
  private and loopback addresses, a gzipped list, and each bad list.
- [ ] 2.3 The owner downloads this month's DB-IP Lite country CSV, agreeing to its licence terms;
  then build
  `docker/countries/served-ranges.txt.gz` with the script for `US` and `CA`, and add
  `docker/countries/README.md`, crediting DB-IP, linking CC BY 4.0, naming the month and giving the
  refresh commands. Verify that the list has US and Canadian ranges in both families and none for
  Puerto Rico, that the reader loads it in under a second, and that the README's commands rebuild
  the same file.

## 3. The limits

- [ ] 3.1 Add `VisitorLimits` to `rfc_qa.api.visitors`, with the windows, key, table and
  `Retry-After` of design decision 3, and the limits as constants in `rfc_qa.api.limits`. Verify
  with unit tests on a fake clock: the sixth question in 60 s and the 31st in 24 hours are over,
  `Retry-After` rounds up to when the blocking time leaves, an IPv6 /64 is one visitor and two IPv4
  addresses in a /24 are two, visitors without an address share one count, and at 10,000 visitors a
  new one drops the one whose last question is oldest.

## 4. The server

- [ ] 4.1 Add `REGION_NOT_SERVED` and `RATE_LIMITED` to `ErrorCode` with their statuses and fixed
  messages, and give `create_app` `behind_proxy`, `region_list` and `visitor_limits`. Make
  `POST /api/query` check in the order of design decision 4, and the memory route check the address
  only.
  Log outcomes `refused` and `limited` with no address. Verify with API tests of every scenario in
  "Answer questions only from the places served" and "Limit each visitor's questions": each guard
  alone and all three together, neither model called on a refusal, the open routes, what counts, and
  the request log's lines.
- [ ] 4.2 Add `guards` to `Readiness`, as design decision 7 gives, and add `--behind-proxy`,
  `--region-list FILE` and `--visitor-limits` to `rfc-serve`, with the list loaded before the
  application is imported and the startup line of "Say at startup which guards are on". Verify with
  tests: `/ready` reports each guard without changing `ready`; a missing, empty or bad list exits
  with status 2 naming the flag; and the startup line, with all guards on and with none.
- [ ] 4.3 Regenerate `web/openapi.json` with `python -m scripts.export_openapi` and the page's
  types with `npm run gen:api`, and add page tests that a 403 `REGION_NOT_SERVED` and a 429
  `RATE_LIMITED` show their messages and request IDs. Verify that the schema lists both codes with
  the guards off and that `npm run check` passes.
- [ ] 4.4 Add the link "IP Geolocation by DB-IP" to `https://db-ip.com` beside the page's credit
  to the IETF, opening in a new tab without access to the page, as "Credit DB-IP for where visitors
  are placed" gives. Verify with a page test of its text, target and `rel`, that the browser test
  still sees no request to another origin, and that `npm run check` passes.
- [ ] 4.5 Document the three flags, the two codes, the order of checks, the readiness field and the
  request log's outcomes in `docs/api.md`. Verify that the docs tests pass.

## 5. The image

- [ ] 5.1 Make `scripts/container_entrypoint.py` read `RFC_QA_PUBLIC` as design decision 9 gives.
  Verify with unit tests that `1` adds the three flags with the image's list, that unset, empty and
  `0` add none, and that any other value exits nonzero naming the variable before Ollama starts.
- [ ] 5.2 Make the `Dockerfile` copy `docker/countries/` read-only to `/srv/rfc-qa/countries/`, add
  `!docker/countries/` to the `.dockerignore` allowlist, and add DB-IP's credit and the licence's
  link to `docker/licenses/`. Verify that the image holds the
  committed list unchanged and that its licence files credit DB-IP.
- [ ] 5.3 Add image tests with `RFC_QA_PUBLIC=1`, taking their addresses from the committed list as
  design decision 9 gives: a question whose `X-Forwarded-For` ends in a served address is answered;
  one that begins with it and ends in a gap between ranges gets 403 `REGION_NOT_SERVED`; the sixth
  in a minute gets 429 `RATE_LIMITED`; and `/ready` shows the guards on. Add tests that without the
  variable an unserved address is answered and `/ready` shows them off, and that
  `RFC_QA_PUBLIC=true` makes the container exit. Verify that the image tests pass with the `image`
  job's commands.
- [ ] 5.4 Document the switch and where the list and its refresh are in `docs/docker.md`. Verify
  that the docs tests pass.

## 6. The public workspace

- [ ] 6.1 The owner creates the public key's workspace in Anthropic's console, with a $5 monthly
  spend limit, 10 requests a minute, notifications at $2.50 and $4, and no key. Add its section to
  `docs/cloud-run.md`, as "Checking the public workspace" gives, naming no workspace ID. Verify by
  the owner's confirmation of each setting, and that the docs tests pass.

## 7. Project documents

- [ ] 7.1 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill: the
  question workflow's checks, the new flags and readiness field, `rfc_qa.api.visitors`, the two
  codes and the image's switch. Add as `New` key decisions that the visitor's address is the last
  entry of a single `X-Forwarded-For` header, that the guards are in the app, off by default and
  turned on by one switch in the image, and that the list of the US and Canada is committed and
  refreshed when the owner chooses, linking this change's design. Verify that no existing row, Last
  reviewed or the check line changed.
- [ ] 7.2 Add to `CHANGELOG.md` under [Unreleased]: Added, the three `rfc-serve` flags, the two
  error codes, readiness's `guards`, the image's `RFC_QA_PUBLIC` switch, and the committed list of
  the US and Canada with its script; Changed, that uvicorn no longer trusts `X-Forwarded-For` from
  loopback. Verify that the docs tests pass.
- [ ] 7.3 Update `docs/roadmap.md`: step 8 serves the US and Canada, in its scope, in the terms
  page's description and in change 5; mark change 5 done; and add to change 6 the checks on Cloud
  Run from this design's Migration Plan. Verify that the docs tests pass.

## 8. Integration

- [ ] 8.1 Run the whole suite with the install tests, pre-commit on all files, `npm run check`, the
  `image` job's commands and `openspec validate guard-public-link --strict`. Confirm that no new
  dependency was added and that the lock is unchanged. Verify that all pass.

## Workflow follow-up

- The plan is reviewed on this change's pull request before apply. Apply then runs on the same
  branch, so the pull request grows to hold the code.
- After apply, the owner reviews the code and CI runs on the pull request. Changes before archive
  are made in the active change.
- The archive is the last step on the same branch. Its commit repoints ARCHITECTURE.md's links to
  this change's archived design.
- The owner merges while CI still passes, so the code, specs and archive land as one commit on
  main.
