# Design

## Context

See proposal.md for why. The set has 40 questions and 88 key facts. Of the 59 RFCs in the corpus,
32 appear in no question's expected or obsolete sections, among them every RFC on caching (9111),
HTTP/3 (9114, 9204), header compression (7541), congestion control (5681, 2581, 6582, 9438), the
retransmission timer (6298, 2988), DTLS (9147), X.509 (5280) and TLS recommendations (9325, 7525).
Of the 8 `version-specific` questions, only one names a version ("TLS 1.2"); the rest name an RFC,
which status-aware ranking exempts from moving obsolete passages down.

The rfc_qa package is unchanged since v0.4.0. Only the evaluation scripts, data and docs changed.

## Goals / Non-Goals

**Goals:**

- Reach the targets by kind with questions spread over the uncovered RFCs.
- Keep each fact one claim, and the set within 300 facts.

**Non-Goals:**

- Rescoring v0.4.0 (a follow-up change).
- Changing the format, the scripts or the corpus.

## Decisions

### 1. One question at a time, from a coverage plan

The owner drafts each question for an RFC and kind that Claude suggests, Claude reviews it, and
once they agree it goes into `eval/golden.toml`. Claude then suggests the next. Claude keeps the
plan below and the tally by kind, so the owner doesn't have to track coverage.

Each review checks: the quote is on one line of the RFC's text; `rfc-search … --limit 20` finds no
other section that answers the question; the kind is right and `replaced_by` matches the corpus's
`Obsoletes:` headers; the wording isn't copied from the section's title; each fact states one claim;
for `partial`, `rfc-search` finds no section that answers the gap; and `score_retrieval.py` passes.

*Alternative:* the owner writes a batch, then it is reviewed. Problems found late cost more rework,
and the coverage drifts.

### 2. The coverage plan

Suggestions follow this plan, which the owner may change at any point. Slots move between RFCs
when a question doesn't work out.

| Kind | RFCs, in order of suggestion |
| --- | --- |
| `stale-trap` (7) | 9111 over 7234 (caching); 9110 over 7232 (conditional requests); 9110 over 7233 (ranges); 9110 over 7235 (authentication); 5681 over 2581 (congestion control); 6298 over 2988 (retransmission timer); 9325 over 7525 (TLS recommendations). Spares: 9438 over 8312, 7323 over 1323, 9525 over 6125 |
| `version-specific` (8) | Named by version: TLS 1.0 (2246) twice, TLS 1.1 (4346), TLS 1.2 (5246) twice, the original HTTP/2 (7540). Named by RFC: 6125, 2581 |
| `direct` (8) | 9114 (HTTP/3), 7541 (HPACK), 7838 (Alt-Svc), 8288 (Web Linking), 6585 (429), 3168 (ECN), 8985 (RACK-TLP), 6582 (NewReno) |
| `multi-section` (8) | 9111, 9147 (DTLS 1.3), 5280 (X.509), 9204 (QPACK), 1122, 8996, 6066, 5280 again (7323 moved to 8422, whose topics RFC 1323 also covers, then to 5280 because RFC 9846 obsoletes 8422) |
| `partial` (16) | 6265 with SameSite; 9114 with QUIC loss recovery; 6455 with permessage-deflate; 9846 with Encrypted Client Hello; 5280 with OCSP; 7838 with HTTPS DNS records; 9457 with JSON Pointer (JSON Schema is in its Appendix A); 9147 with SRTP packet protection (keying is near RFC 9846's exporters); 9113 with gRPC; 9293 with Multipath TCP; 5961 with SYN cookies; 7413 with Linux's system-wide setting (its Appendix A gives the socket API); chosen in review: 9525 with Certificate Transparency, 9438 with BBR, 8288 with the preload relation, 9651 with Client Hints |
| `out-of-corpus` (13) | The owner's choice, mixing far topics, near ones (QUIC transport, HSTS, DNS over TLS, SSL 3.0; BBR and MPTCP are now `partial` gaps) and how-to questions |

Version-specific questions mostly name a version, because 7 of the 8 existing ones name an RFC,
and a version name is the case status-aware ranking doesn't exempt. Each `partial` gap above is
outside the corpus as far as the plan knows; the review checks it with `rfc-search`.

### 3. Revisions keep fact positions where they can

The reworded `rfc5246-replaced` keeps its ID, its sections and its facts. A split fact becomes two
facts in its place, so later facts of that question move down one position. Grades carry over by
question and wording, so only the new facts need grading. The calibration sheet and the v0.4.0
grades are left as recorded: they describe the set at their own SHA-256.

### 4. About 3.5 facts per answerable question

47 new answerable questions and the splits fit in the 300-fact budget at up to about 4.4 facts
each, so the five-fact limit binds before the budget. Aiming for about 3.5 leaves room for grading
time and for the follow-up rescore.

## Risks / Trade-offs

- [A suggested RFC has no question that works for its kind] → move the slot to a spare or another
  uncovered RFC, and say so in the review.
- [A `partial` gap turns out to be answered in the corpus] → the question becomes answerable of
  another kind, or its gap changes, decided in its review.
- [The owner's time] → one question at a time keeps each review short, and the plan removes the
  coverage bookkeeping.
