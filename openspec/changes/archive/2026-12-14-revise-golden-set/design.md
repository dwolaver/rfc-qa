# Design

## Context

See proposal.md for why. The current state that shapes the approach:

- **The golden set** is `eval/golden.toml`: 100 questions, 80 answerable (16 of each answerable
  kind) and 20 out-of-corpus, with 274 graded facts, 16 of them gap facts. Its header describes the
  fields. A key fact's quote is copied from one line of its section, and its section is one of the
  question's expected sections.
- **Every run file records the golden set's SHA-256.** `judge_answers` and the baselines read it, so
  a run scored on the earlier set stays tied to that set.
- **The evidence** comes from six Claude Haiku 5.5 runs: changes 7, 8 and 9's three baseline runs,
  and change 9's three candidate runs, all judged by `mistral-large-4-0`. Retrieving each question's
  5 passages again showed that 114 of the 258 key-fact quotes reach the passages sent. Most facts
  that are never stated are retrieval or brevity, not golden-set problems. The five questions here
  are the exceptions.
- **The v0.4.0 rescore** is the previous baseline, on the current set. The owner chose to compare
  the v0.5.0 baseline with it on the questions and facts this change leaves as they were, rather
  than rescore v0.4.0 again.

## Goals / Non-Goals

**Goals:**

- Fix the five questions so that a correct answer from the corpus is graded correct.
- Leave every other question and fact exactly as it is, so the baseline comparison keeps as much of
  the set as possible.

**Non-Goals:**

- Rewording a question to help retrieval. `rfc9110-login-required` is reworded because the question
  has two right answers, not because retrieval misses its sections.
- Fixing the judge, or the retrieval misses the audit found.

## Decisions

### 1. The five edits

| Question | Field | Now | After |
|---|---|---|---|
| `cert-revocation-ocsp` | `question` | How does a client find out whether a certificate has been revoked, and what do an OCSP request and response contain? | How does a client find out whether a certificate has been revoked, and what does an OCSP response say about the certificate? |
| `cert-revocation-ocsp` | `gap` | what an OCSP request and response contain | what an OCSP response says about the certificate's status |
| `tls-sni-server-name` | fact 2 | A server that doesn't recognize the name should end the handshake with a fatal unrecognized_name alert | RFC 9325 recommends that a server that doesn't recognize the name end the handshake with a fatal unrecognized_name alert |
| `rfc9110-login-required` | `question` | How does a server tell a client that it needs to log in? | How does an HTTP server tell a client that it must send credentials to access a resource? |
| `rfc9110-login-required` | `expected` | RFC 9110 §§11.6.1, 15.5.2, 11.3 | RFC 9110 §11.4 added, quoting "more than one round trip), an origin server SHOULD send a 401" |
| `http-status-code-429` | fact 4 | RFC 6585 doesn't define how the server identifies the user or counts requests | removed |
| `tls13-resumption` | fact 4 | TLS 1.2's session IDs and session tickets are obsolete in TLS 1.3 | removed |

Apart from the one added expected section, every ID, kind, expected section, `obsolete` label,
quote and remaining fact stays as it is.

- **`cert-revocation-ocsp`.** The corpus has RFC 6066's status request, but not RFC 6960, which
  defines what an OCSP response reports: good, revoked or unknown, and the times the status is
  valid between. An answer that describes the TLS status request and says the response's status
  isn't covered now states the gap. The gap still completes "The answer says the RFCs don't
  answer ...". The question changes with the gap, so they ask about the same thing.
- **`tls-sni-server-name`.** Attributing the rule keeps it a fact an answer can state. An answer
  that gives only RFC 6066's either/or rule doesn't contradict a recommendation of RFC 9325, so it's
  `missing`, as the owner's hand-grading conventions treat a weaker rule that is also true.
- **`rfc9110-login-required`.** "Credentials" and "a resource" rule out 511, which is about
  network access through an intercepting proxy. "HTTP server" keeps the question about HTTP. It
  stays `stale-trap`: RFC 7235, which 9110 obsoletes, also defines 401.
- **RFC 9110 §11.4 joins `rfc9110-login-required`'s expected sections.** The check for other
  answering sections found that it answers the reworded question directly: a server that gets a
  request without valid credentials "SHOULD send a 401 (Unauthorized) response that contains a
  WWW-Authenticate header field". Its RFC 7235 counterpart, §2.1, which has the same sentence, is
  already in the `obsolete` list, so the labels need nothing else. Without it, a top passage that
  answers the question would be scored a miss.
- **The two removed facts.** Both are true, but neither is something a complete answer needs. That
  is the owner's rule for trimming facts. `tls13-resumption`'s RFC 9846 section 2.2 stays an
  expected section, because it describes resumption too.

**Alternative: drop `tls-sni-server-name` fact 2.** It would avoid the conflict, but RFC 9325's
recommendation is a real rule that applies to the name, which the question asks about.

### 2. The checks

Each edited question gets the checks new questions get:

- every quote is still on one line of its RFC, with `grep -F` on the downloaded text
- `rfc-search` with `--limit 20` on the reworded questions, looking for other sections that answer
  them, and for 511 on `rfc9110-login-required`
- the kind is still right
- `scripts/score_retrieval.py` loads and scores the whole set

Retrieval ranks for the two reworded questions are recorded in the PR for information. They are not
a criterion: the wording was chosen before they were looked at. RFC 9110 §11.4 was added because it
answers the reworded question, which the check for other answering sections is there to find, not
because of its rank.

### 3. Earlier results stay as they are

Results in `docs/evaluation.md`, `docs/baselines.md` and `eval/experiments/` were scored on the
earlier set, and each run file records that set's SHA-256. They aren't scored again or edited. One
note in the evaluation guide says when the set was revised, and that results from before name 274
facts.

Two tests ran `grades` on the committed v0.4.0 rescore sheet against the live golden set, to check
how a run's answer model is named. The sheet keeps the earlier wording of two facts, so `grades`
rejects it on the revised set. The tests change rather than the sheet: one checks the committed
run's header directly, and the other uses the test file's own run, sheet and golden set. Neither
depends on the live set, so a later revision won't break them either. The rerun notes in
`docs/baselines.md` already pass `--golden` from a checkout at the recorded commit.

## Risks / Trade-offs

- [The reworded `rfc9110-login-required` may still be missed by retrieval] → That is a retrieval
  result, which the baseline reports. The rewording fixes the question's ambiguity, not its rank.
- [`cert-revocation-ocsp`'s answers could still answer the narrower gap, from outside the passages]
  → Then the gap is `contradicted`, which is what the gap fact is there to catch.
- [Leaving out two questions and three facts from the baseline comparison] → The comparison keeps
  78 of 80 answerable questions, and its section lists what was left out.
