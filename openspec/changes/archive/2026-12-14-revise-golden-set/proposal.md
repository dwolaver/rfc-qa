# Proposal

## Why

The v0.5.0 release ends roadmap step 4, and its baseline measures the golden set as of the release
tag. A golden-set fix after the tag would need another rescore, so known problems are fixed first.

Six Haiku runs from changes 7 to 9, and a check of which fact quotes reach the passages sent, found
five questions where the golden set, not the answer model or retrieval, is at fault:

- **`cert-revocation-ocsp`'s gap is too wide.** It says the RFCs don't answer what an OCSP request
  and response contain, but RFC 6066, in the corpus, describes the TLS status request's
  `request_extensions` and says the response is a DER-encoded `OCSPResponse`. Haiku answered from
  those passages in all six runs, and the owner graded the gap `contradicted` each time. What the
  corpus really lacks is what an OCSP response says about the certificate.
- **`tls-sni-server-name` fact 2 conflicts with another current RFC.** It gives RFC 9325's rule,
  that a server should end the handshake when it doesn't recognize the name. RFC 6066 §3, also
  current and always retrieved first, lets the server either end the handshake or continue it.
  Answers that give 6066's rule were judged `contradicted` in 5 of 6 runs.
- **`rfc9110-login-required` has two right answers.** "How does a server tell a client that it
  needs to log in?" fits RFC 6585's 511 (Network Authentication Required), which all six runs
  answered with, as well as the 401 its facts describe.
- **`http-status-code-429` fact 4 is a gap written as a key fact.** "RFC 6585 doesn't define how the
  server identifies the user or counts requests" isn't something a complete answer needs, and no
  run stated it, though its passage was always retrieved first.
- **`tls13-resumption` fact 4 isn't needed either.** "TLS 1.2's session IDs and session tickets are
  obsolete in TLS 1.3" isn't part of how a TLS 1.3 client resumes, and no run stated it, though its
  passage was retrieved.

## What Changes

- **`cert-revocation-ocsp`:** the question asks what an OCSP response says about the certificate,
  instead of what a request and a response contain, and the gap becomes what an OCSP response says
  about the certificate's status. Its key facts stay.
- **`tls-sni-server-name`:** fact 2 is attributed to RFC 9325, as a recommendation. Its section and
  quote stay.
- **`rfc9110-login-required`:** the question asks how an HTTP server tells a client that it must
  send credentials to access a resource. RFC 9110 §11.4, which answers the reworded question
  directly, joins its expected sections. Its facts and stale-trap labels stay.
- **`http-status-code-429`:** fact 4 is removed.
- **`tls13-resumption`:** fact 4 is removed. RFC 9846 section 2.2 stays an expected section.
- The set keeps its 100 questions. Its graded facts go from 274 to 272.
- A `CHANGELOG.md` entry, and a note in the evaluation guide that runs scored before this change
  used the earlier set.

Not in this change:

- **The two weaker candidates,** `http3-discovery-https-records` fact 3 and
  `problem-details-multiple-errors` fact 3, which are true and which a thorough answer can state.
- **Judge behavior.** The judge sometimes reads "the passages don't specify X" as contradicting X.
  That is the judge's error, not the golden set's, and the v0.5.0 baseline's hand check covers it.
- **How the baseline compares with the v0.4.0 rescore.** The `record-baseline-v0-5-0` change does
  that, on the questions and facts this change leaves as they were.
- **Earlier results.** Runs and reports from before this change keep the golden set's hash they
  recorded, and aren't scored again.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The golden set is evaluation data, and its format and the scripts that read it don't change.
The change sets `skip_specs: true`.

## Impact

- **Data:** `eval/golden.toml`, five questions, and with it the golden set's SHA-256.
- **Docs:** `CHANGELOG.md` and `docs/evaluation.md`.
- **Code and tests:** no code. Two tests in `tests/scripts/test_judge_answers.py` stop reading
  the live golden set, because the committed v0.4.0 rescore sheet keeps the earlier wording.
- **Runs:** no paid runs. The checks use local retrieval through Ollama.
- **Order:** this change merges before the `release/v0.5.0` branch, so the tag carries the revised
  set.
