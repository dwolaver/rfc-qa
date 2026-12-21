# Design

## Context

See proposal.md, "Why". Step 8's scoping design (archived as `2026-12-17-scope-cloud-cd`) fixed the
policy: US only with territories excluded, DB-IP Lite's data, 5 a minute and 30 a day per visitor,
the workspace's limits and emails, and the order of the changes. While planning this change the
owner added Canada, which Anthropic also supports. This design is how the server, the image and the
owner carry it out.

What constrains it today:

- **Cloud Run's headers:** change 3 measured that Cloud Run appends the address it got the request
  from as the last entry of `X-Forwarded-For` and `Forwarded`, after a comma with no space, and
  passes on whatever the visitor wrote before it. Only a single forged header was tried.
- **uvicorn rewrites the client by default:** `rfc-serve` calls `uvicorn.run` with its defaults,
  `proxy_headers=True` and `forwarded_allow_ips` from `FORWARDED_ALLOW_IPS` or `127.0.0.1`. So a
  connection from loopback that carries `X-Forwarded-For` already gets its client rewritten by
  uvicorn's own rule.
- **The question route:** `POST /api/query` validates the body, checks `server.slots.locked()` for
  `BUSY`, then takes a slot with `await server.slots.acquire()`. The memory route does the same.
  There's no `await` between the check and the acquire on an unlocked semaphore, so nothing else
  runs in between.
- **What runs in the image:** the entrypoint starts `rfc-serve` with fixed flags. Answers without
  the RFCs are off there.
- **The scoping design's list:** it planned the country list like the index, kept out of the
  repository, checked by hash and refreshed at each release. The owner chose, while planning this
  change, a list committed to the repository and refreshed when they choose, since the check is
  there for the audience and a list some months old barely changes who gets in.

## Goals / Non-Goals

**Goals:**

- Guards a visitor can't get around by writing headers, as far as change 3's measurements go.
- One switch in the image, with each guard still testable on its own in `rfc-serve`.
- No new dependency, and no state outside the process.

**Non-Goals:**

- Proving the guards on Cloud Run. CD does that (change 6), as Migration Plan says.
- Limiting by anything but the address: no cookies, accounts or tokens.
- Keeping counts across restarts or instances. The service runs one instance, and the limits are for
  fairness. The workspace's limits bound the spending.

## Decisions

### 1. The address: the last entry of a single `X-Forwarded-For` header, read by the app

With `--behind-proxy`, a small module, `rfc_qa.api.visitors`, takes the visitor's address from the
request's `X-Forwarded-For`:

- **Exactly one header.** A request with two or more has no address. Change 3 only measured how
  Cloud Run treats one header. With two, if Cloud Run appended to the first and passed the second
  on, the visitor's own text would come last. Refusing that case costs nothing: no browser sends
  two.
- **The last comma-separated entry,** stripped of spaces, parsed with `ipaddress.ip_address`. An
  entry with a port, brackets or anything else isn't an address. Cloud Run's entry has none.
- **`Forwarded` is never read,** nor any other header.
- **IPv4-mapped IPv6 becomes IPv4,** so `::ffff:203.0.113.7` is checked and counted as
  `203.0.113.7`.

`rfc-serve` also starts uvicorn with `proxy_headers=False`. Without the flag the address is then
always the connection's, and only this rule ever reads the header.

*Alternatives:* uvicorn's `--forwarded-allow-ips '*'` takes the leftmost untrusted entry, which the
visitor writes, as the scoping design found. Trusting `Forwarded` as well would be a second source
to keep consistent, measured only once.

### 2. The list: merged ranges in a gzipped text file, searched by bisection

`scripts/build_country_list.py` reads DB-IP Lite's country CSV, whose
[format page](https://db-ip.com/db/format/ip-to-country-lite/csv.html) gives three fields per row,
`ip_start,ip_end,country`, such as `8.8.8.0,8.8.8.255,US`, with IPv4 and IPv6 together, gzipped or
not. It keeps the codes it's given, here `US` and `CA`, merges
ranges that touch, and writes `docker/countries/served-ranges.txt.gz`:

```
# DB-IP Lite country 2026-12 (CC BY 4.0, https://db-ip.com): CA, US
3.0.0.0-3.15.255.255
...
2600::-2600:3ff:ffff:ffff:ffff:ffff:ffff:ffff
```

DB-IP gives the US territories codes of their own (PR, GU, VI, AS, MP), so keeping `US` excludes
them. Serving another country is one more code and a rebuilt file, with no code change, apart from
the refusal's message, which names the countries. `rfc-serve --region-list FILE` reads the list,
plain or gzipped, at startup into two sorted arrays of integers per family, the starts and the
ends, and checks an address with `bisect`. About 100,000 ranges take a few megabytes
of memory and well under a second to load. The source line is kept for the startup line. Any bad
line, or no range at all, ends the start with a usage error.

**Committed, about 1 MB gzipped,** beside `docker/countries/README.md`, which credits DB-IP, links
CC BY 4.0, names the month, and gives the two commands that refresh it: download the month's CSV,
a public file that needs no account, and run the script. A refresh is a commit like any other. The
list is gzipped because its text, about 3 MB, would be read by nobody in a diff, and the source line
inside says what it is.

*Alternatives:* the scoping design's hash-checked list outside the repository, which the owner
judged more than an audience check needs. A binary format would load faster but couldn't be read
when unpacked. DB-IP's MMDB file would need a reader library. A CIDR list would need about twice
the lines for the same ranges.

### 3. The limits: two sliding windows in one bounded table

With `--visitor-limits`, a `VisitorLimits` object keeps, in an `OrderedDict` of at most 10,000
visitors, each visitor's times of counted questions, at most 30 of them, on the monotonic clock:

-  **The key** is the IPv4 address, or the IPv6 address with its last 64 bits cleared. Visitors with
  no address share one key. This only happens with the region check off, since that check refuses
  them first.
- **Checking** drops the visitor's times older than 24 hours. The visitor is over a limit with 5
  times in the last 60 seconds or 30 in the last 24 hours. `Retry-After` is the seconds, rounded up,
  until the visitor is under both: the later of the times at which the blocking question leaves
  each window that's full, so a visitor over both limits isn't told to come back after a minute.
- **Counting** appends the current time and moves the visitor to the end. A full table first drops
  its first entry, the visitor whose last question is oldest.
- **When:** the route checks the limit, then `BUSY`, then counts and takes the slot, with no `await`
  between the check and the count. Two questions from one visitor can't both pass the fifth place.

The limits are constants in `rfc_qa.api.limits`, like the other server limits, with no flag to
change them. They apply to `POST /api/query` only, as the owner decided. The memory route isn't
limited: it's off in the image, and `--memory-answers N` already bounds its calls for the whole
server run, whoever asks.

*Alternatives:* a token bucket allows bursts the windows don't, and its `Retry-After` is less
obvious to explain. Fixed calendar windows reset all at once at midnight, which invites a burst
then. A store outside the process, such as Redis, would add a service for counts the scoping
design accepted could reset.

### 4. The order of checks on a question

```
POST /api/query
  1. body valid?              no  -> 400 INVALID_QUERY       (counts nothing)
  2. region check on and the
     address not in the list? yes -> 403 REGION_NOT_SERVED   (counts nothing)
  3. limits on and over?      yes -> 429 RATE_LIMITED        (counts nothing)
  4. every slot taken?        yes -> 503 BUSY                (counts nothing)
  5. count, take the slot, answer as before
```

The region check comes first, so a visitor elsewhere learns nothing about limits. The memory
route gets step 2 only, since it can call the answer model.

### 5. Flags, the factory and the startup line

- `rfc-serve` gets `--behind-proxy`, `--region-list FILE` and `--visitor-limits`, off by default.
  `create_app` takes the same three: `behind_proxy: bool`, `region_list: RegionList | None` and
  `visitor_limits: bool`. `rfc-serve` loads the list before importing the application, as it reads
  the bound, so a bad list fails fast without FastAPI.
- One startup line says which guards are on, with the list's source line and the limits, as the
  spec gives.
- `--region-list` without `--behind-proxy` is allowed. Locally every address is loopback, so every
  question would be refused, but a test may want exactly that. The image turns on all three.

### 6. The error codes are always in the schema

`REGION_NOT_SERVED` and `RATE_LIMITED` join `ErrorCode` with fixed messages in `app.py`. The memory
route's own codes are kept out of `ErrorCode` while that route is off, but these two may answer
`POST /api/query`, so they belong to its schema whether the guards are on or not. The committed
schema copy in `web/` and its generated types are regenerated. The page shows any error body's
message and ID, so it needs no new logic. Its tests gain a 403 and a 429.

### 7. Readiness names each guard

`Readiness` gains `guards`, an object with `behind_proxy`, `region_check` and `visitor_limits`, each
a boolean. It doesn't affect `ready`. A check that the guards are on with a 503 when they're off
would make the smoke service, which has them off, never ready. CD reads the field and checks it is
all true on the public service.

*Alternative:* one boolean. Three are clearer when `rfc-serve` is run with some guards only.

### 8. The request log: two outcomes, no address

A refused question logs outcome `refused`, status 403 and `REGION_NOT_SERVED`. A limited one logs
outcome `limited`, status 429 and `RATE_LIMITED`, the same outcome word the memory route's limit
uses, with its own code. Neither logs the address, its country or its block. Cloud Run's own request
log keeps the address for 30 days, as the guide already says, and the terms page in change 7 says so
too.

### 9. The image: one switch, and the committed list

-  **The entrypoint** reads `RFC_QA_PUBLIC`. `1` adds `--behind-proxy`,
  `--region-list /srv/rfc-qa/countries/served-ranges.txt.gz` and `--visitor-limits`. Unset, empty or
  `0` adds none. Anything else exits nonzero before Ollama starts, so a typo such as `true` can't
  leave a public service unguarded.
- **The Dockerfile** copies `docker/countries/` read-only to `/srv/rfc-qa/countries/`, and
  `.dockerignore`, an allowlist, gains `!docker/countries/` so the build context holds it. CI builds
  the same list, so the image tests run the real one.
- **The image tests** take their addresses from the list itself: the first address of its first
  IPv4 and IPv6 ranges is served, and an address in a gap between two ranges isn't. A refresh can't
  break them.
- **Licences:** `docker/licenses/dbip/` holds DB-IP's attribution and a link to CC BY 4.0, which
  requires a credit and a link to the licence rather than its text.
- **The page's credit:** DB-IP asks web applications for a link back "on pages that display or use
  results from the database". The question page shows the refusal, so it carries the link "IP
  Geolocation by DB-IP", the wording DB-IP offers, beside its credit to the IETF. The terms page in
  change 7 credits DB-IP again.
- **The download:** DB-IP's download page asks for agreement to its licence terms, so the owner
  downloads the CSV, and the script builds the list from that file.

### 10. The public workspace

The owner creates it in Anthropic's console, with the limits and notification thresholds the spec
gives, and no key. The guide gets a section saying where each setting is and how to check it. The
change's proof is the owner's confirmation of each setting. No API call is made.

## Risks / Trade-offs

- [Cloud Run treats two `X-Forwarded-For` headers in a way no one measured] → Such a request has no
  address and is refused. CD sends one as part of its check.
-  [A VPN gets past the check, or a wrong record refuses a visitor in a place served] → Accepted by
  the scoping design. It's a reasonable control, not a guarantee.
- [Visitors behind one address, such as a school's, share one limit] → Accepted. 30 a day is enough
  for trying the service, and the limits are for fairness.
- [One visitor holds many /64s, or rotates IPv4 addresses] → The workspace's 10 requests a minute
  and $5 a month still bound the spending. The per-visitor limits only stop casual overuse.
- [Filling the 10,000-visitor table to evict a visitor's counts] → Takes 10,000 addresses that pass
  the region check, each spending a question, which the workspace's rate limit slows to 10 a minute.
-  [The list ages] → Accepted for an audience check: DB-IP's ranges for the two countries change
  little from month to month. The note gives the refresh, and any commit that refreshes it ships
  with the next deploy.
- [The repository grows by about 1 MB at each refresh] → Refreshes are occasional, and the
  repository is 25 MB.
- [A restart resets every count] → Accepted, as for scale to zero. One instance runs.
- [Loading the list slows the cold start] → Well under a second against 38 to 53 s. The image test
  measures it.

## Migration Plan

- Nothing is deployed. The image's default, `RFC_QA_PUBLIC` unset, keeps today's behaviour, so the
  smoke service and the Azure proof in change 6 need nothing new.
- CD's public deploy sets `RFC_QA_PUBLIC=1`, checks that `/ready`'s `guards` are all true, and
  proves on Cloud Run: a question from the owner's US address is answered; a forged leading entry
  changes nothing; two `X-Forwarded-For` headers are refused; and the sixth question in a minute
  gets 429. Change 6's tasks carry these.
- To roll back, the deploy drops the variable, or a release reverts the change. The new codes stay
  in the schema, unused.
