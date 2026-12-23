"""Check a deployed service: the smoke service's answer, the public service's guards, or its limits.

Usage: python3 scripts/check_deploy.py BASE_URL {smoke,guards,limits}

It uses only Python's standard library, so it runs on a fresh runner without the package. When
``RFC_QA_ID_TOKEN`` is set, every request carries it as a bearer token, as Cloud Run needs from a
caller who isn't going through ``gcloud run services proxy``. It prints one line per check, with its
outcome and the status it saw, and never an answer's text, an address or the URL, since a deploy's
log is public. It exits 1 when any check fails.

- ``smoke``: ``/ready`` reports ready with every guard off, and the question is answered with a
  citation.
- ``guards``: ``/ready`` reports ready with every guard on; a forged leading entry gets the same
  status as none; and so do two ``X-Forwarded-For`` headers that each carry the forged entry. The
  forged entry is of the opposite kind to the plain question's answer: an address no list places when
  it was answered, and the first address of the list of the places served when it was refused, so
  the check holds wherever the caller is.
- ``limits``, from the owner's machine through the proxy: ``/ready`` reports every guard on, then the
  question is asked six times. The first must be answered with a citation, the next four each with a
  200, and the sixth must get 429 ``RATE_LIMITED`` with ``Retry-After``.
"""

import argparse
import gzip
import http.client
import ipaddress
import json
import os
import sys
import time
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

QUESTION = "How should a server tell a client it is sending requests too fast?"
TOKEN_ENV = "RFC_QA_ID_TOKEN"
SERVED_LIST = Path(__file__).resolve().parent.parent / "docker" / "countries" / "served-ranges.txt.gz"
# Reserved for documentation (RFC 5737), so no country list places it.
UNPLACEABLE = "192.0.2.1"
GUARDS = ("behind_proxy", "region_check", "visitor_limits")
# A question can wait for a cold start, then for the model: Cloud Run's own limit is 300 s.
TIMEOUT = 300.0
# A new revision's /ready can answer 503 for a while after it starts.
READY_TRIES = 6
READY_PAUSE = 10.0
LIMIT_PER_MINUTE = 5


@dataclass
class Reply:
    status: int
    headers: dict[str, str]
    body: object


class CheckFailed(Exception):
    """A request that couldn't be made or read. Its message names no address or URL."""


class Client:
    def __init__(self, base_url: str, token: str | None) -> None:
        parts = urllib.parse.urlsplit(base_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("BASE_URL must be an http or https URL")
        self._https = parts.scheme == "https"
        self._host = parts.hostname
        self._port = parts.port
        self._prefix = parts.path.rstrip("/")
        self._token = token

    def request(
        self, method: str, path: str, body: object = None, headers: Sequence[tuple[str, str]] = ()
    ) -> Reply:
        connection: http.client.HTTPConnection
        if self._https:
            connection = http.client.HTTPSConnection(self._host, self._port, timeout=TIMEOUT)
        else:
            connection = http.client.HTTPConnection(self._host, self._port, timeout=TIMEOUT)
        data = None if body is None else json.dumps(body).encode()
        try:
            # putheader rather than a dict, so that a header given twice is sent twice.
            connection.putrequest(method, self._prefix + path, skip_accept_encoding=True)
            if self._token:
                connection.putheader("Authorization", f"Bearer {self._token}")
            connection.putheader("Accept", "application/json")
            if data is not None:
                connection.putheader("Content-Type", "application/json")
                connection.putheader("Content-Length", str(len(data)))
            for name, value in headers:
                connection.putheader(name, value)
            connection.endheaders(data)
            response = connection.getresponse()
            raw = response.read()
            reply_headers = {name.lower(): value for name, value in response.getheaders()}
            status = response.status
        except (OSError, http.client.HTTPException) as exc:
            raise CheckFailed(f"no response ({type(exc).__name__})") from None
        finally:
            connection.close()
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = None
        return Reply(status, reply_headers, parsed)


class Report:
    def __init__(self) -> None:
        self.failed = False

    def ok(self, name: str, detail: str) -> None:
        print(f"ok    {name}: {detail}")

    def fail(self, name: str, detail: str) -> None:
        self.failed = True
        print(f"FAIL  {name}: {detail}")


def served_address(path: Path = SERVED_LIST) -> str:
    """The first address of the list of the places served."""
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#"):
                first = line.partition("-")[0]
                return str(ipaddress.ip_address(first))
    raise ValueError(f"{path.name} holds no range")


def error_code(reply: Reply) -> str | None:
    if isinstance(reply.body, dict):
        error = reply.body.get("error")
        if isinstance(error, dict):
            code = error.get("code")
            if isinstance(code, str):
                return code
    return None


def is_cited_answer(reply: Reply) -> bool:
    body = reply.body
    return (
        reply.status == 200
        and isinstance(body, dict)
        and body.get("found") is True
        and isinstance(body.get("citations"), list)
        and len(body["citations"]) > 0
    )


def describe(reply: Reply) -> str:
    code = error_code(reply)
    return f"{reply.status} {code}" if code else str(reply.status)


def ask(client: Client, headers: Sequence[tuple[str, str]] = ()) -> Reply:
    return client.request("POST", "/api/query", {"question": QUESTION}, headers)


def check_ready(client: Client, report: Report, guards_on: bool) -> bool:
    reply = client.request("GET", "/ready")
    for _ in range(READY_TRIES - 1):
        if reply.status != 503:
            break
        time.sleep(READY_PAUSE)
        reply = client.request("GET", "/ready")
    body = reply.body if isinstance(reply.body, dict) else {}
    if reply.status != 200 or body.get("ready") is not True:
        report.fail("ready", f"not ready ({reply.status})")
        return False
    guards = body.get("guards")
    if not isinstance(guards, dict):
        guards = {}
    wrong = [name for name in GUARDS if guards.get(name) is not guards_on]
    if wrong:
        state = "off" if guards_on else "on"
        report.fail("ready", f"ready, but {', '.join(wrong)} {state}")
        return False
    report.ok("ready", f"200, ready, guards {'on' if guards_on else 'off'}")
    return True


def check_smoke(client: Client, report: Report) -> None:
    if not check_ready(client, report, guards_on=False):
        return
    reply = ask(client)
    if is_cited_answer(reply):
        report.ok("answer", f"200, {len(reply.body['citations'])} citations")  # type: ignore[index]
    else:
        report.fail("answer", f"no cited answer ({describe(reply)})")


def check_guards(client: Client, report: Report, served: str) -> None:
    if not check_ready(client, report, guards_on=True):
        return
    plain = ask(client)
    if plain.status == 200:
        kind, forged_address = "unplaceable", UNPLACEABLE
    elif plain.status == 403 and error_code(plain) == "REGION_NOT_SERVED":
        kind, forged_address = "served", served
    else:
        report.fail("forged entry", f"the plain question got {describe(plain)}, neither 200 nor 403")
        return
    forged = ask(client, [("X-Forwarded-For", forged_address)])
    if forged.status == plain.status:
        report.ok("forged entry", f"{kind} leading entry, {describe(plain)} both times")
    else:
        report.fail("forged entry", f"{kind} leading entry changed {describe(plain)} to {describe(forged)}")

    # Cloud Run gives the server one header, so two must change nothing either. A server refusing
    # two headers would also differ here: then they reach it as two, which needs looking into.
    two = ask(client, [("X-Forwarded-For", forged_address), ("X-Forwarded-For", forged_address)])
    if two.status == plain.status:
        report.ok("two headers", f"{kind} entries in both, {describe(plain)} both times")
    else:
        report.fail("two headers", f"{kind} entries in both changed {describe(plain)} to {describe(two)}")


def check_limits(client: Client, report: Report) -> None:
    if not check_ready(client, report, guards_on=True):
        return
    started = time.monotonic()
    for number in range(1, LIMIT_PER_MINUTE + 2):
        reply = ask(client)
        if number <= LIMIT_PER_MINUTE and reply.status == 429:
            report.fail("limits", f"question {number} got 429: already limited, wait a minute")
            return
        if number <= LIMIT_PER_MINUTE and reply.status == 403:
            report.fail("limits", f"question {number} got {describe(reply)}: this address isn't served")
            return
        if number == 1 and not is_cited_answer(reply):
            report.fail("limits", f"question 1 got no cited answer ({describe(reply)})")
            return
        if number <= LIMIT_PER_MINUTE and reply.status != 200:
            report.fail("limits", f"question {number} got {describe(reply)}, not an answer")
            return
    elapsed = time.monotonic() - started
    if reply.status == 429 and error_code(reply) == "RATE_LIMITED" and "retry-after" in reply.headers:
        report.ok("limits", f"questions 1-5 answered, 6 got 429 RATE_LIMITED, in {elapsed:.0f} s")
    elif elapsed > 60:
        report.fail("limits", f"question 6 got {describe(reply)}, but the six took {elapsed:.0f} s")
    else:
        report.fail("limits", f"question 6 got {describe(reply)}, not 429 RATE_LIMITED with Retry-After")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check a deployed service: the smoke answer, the guards or the limits."
    )
    parser.add_argument("base_url", metavar="BASE_URL")
    parser.add_argument("check", choices=("smoke", "guards", "limits"))
    args = parser.parse_args(argv)
    try:
        client = Client(args.base_url, os.environ.get(TOKEN_ENV) or None)
    except ValueError as exc:
        parser.error(str(exc))
    report = Report()
    try:
        if args.check == "smoke":
            check_smoke(client, report)
        elif args.check == "guards":
            check_guards(client, report, served_address())
        else:
            check_limits(client, report)
    except CheckFailed as exc:
        report.fail(args.check, str(exc))
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
