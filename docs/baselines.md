# Baselines

[Back to README](../README.md)

A baseline records the evaluation scores of one release, so that a later change to retrieval,
chunking or the model can be compared with it. Each baseline is run on its release's tag, with a
clean working tree, and its answer run is committed in `eval/baselines/<version>/`. When the golden
set changes after a release, the release is rescored on the new set, from a later commit whose
package code is the tag's, and the next baseline compares with the rescore. Baselines are listed
newest first, and one isn't changed after it is recorded, except to correct an error, which its
section then says. A baseline whose answer model is hosted makes three answer runs, since the
answers vary from run to run, and reports their medians. [Evaluation](evaluation.md) explains the
scripts and how to read their output.

To compare a change with a baseline, run the same scripts on the change, on the baseline's golden
set, and compare the totals by kind of question as well as overall: with 16 questions of each kind,
one question moves a share by about 0.06.

## v0.5.0

The baseline after roadmap step 4. Since the v0.4.0 rescore, the index embeds with `embeddinggemma`,
Claude Haiku 5.5 answers through Anthropic's API in place of `llama3.2`, and the prompt asks for an
answer to the part of a question the passages cover, saying which part they don't. Five golden
questions were revised just before the release. It is the first baseline whose answer model is
hosted, so it makes three answer runs and reports their medians, and the first whose correctness
comes from a judge, with the owner's hand check of every verdict the judge graded contradicted.

### What was measured

| | |
| --- | --- |
| Release | `v0.5.0`, commit `ea10662`, clean working tree, for retrieval and the three answer runs |
| Judging | Commit `6b0174c`, clean working tree, on the branch of [pull request #60](https://github.com/dwolaver/rfc-qa/pull/60), which merges this baseline and whose judge records the tokens each call used. Judging doesn't change an answer, so the runs judged are the tag's |
| Runs | 2026-12-14: answer runs at 19:36, 19:38 and 19:41 UTC, one judge run of each after them |
| Retrieval | `vector+status`: vector search, with passages from obsolete RFCs moved below current ones unless the question names the RFC; 5 passages per query. Scored once, since the three runs share it |
| Embedding model | `embeddinggemma`, digest `85462619ee72`, as the index records it; 768 dimensions, no document prefix, each chunk's heading in the title field of its prompt, and the query prefix `task: search result \| query: ` |
| Index | 59 RFCs, 5,261 chunks, 24 of the RFCs recorded as obsolete; at most 1,760 characters per chunk, 1.4 characters per token, an embedding limit of 2,048 tokens. The settings the index records match the tag's `ingest.toml` |
| Answer model | `claude-haiku-5-5` at Anthropic, which reported `claude-haiku-5-5` in each run; thinking disabled, effort low, the default temperature, at most 512 output tokens; no digest |
| Golden set | 100 questions (80 answerable, 16 of each answerable kind, and 20 out-of-corpus) and 272 graded facts, 16 of them gap facts; SHA-256 `a473e57440fa64d1acfdeb4999337a6226e8dfbd709edc02210a5acc3f6d51e9` |
| Answer runs | [`answers-20261214T193603Z.jsonl`](../eval/baselines/v0.5.0/answers-20261214T193603Z.jsonl), [`answers-20261214T193853Z.jsonl`](../eval/baselines/v0.5.0/answers-20261214T193853Z.jsonl) and [`answers-20261214T194137Z.jsonl`](../eval/baselines/v0.5.0/answers-20261214T194137Z.jsonl), in `eval/baselines/v0.5.0/` |
| Correctness | The judge `mistral-large-4-0` at Mistral, which passed [calibration](evaluation.md#calibration-results) and reported `mistral-large-4-0` in each run, with a `json_schema` reply. Its judged files sit next to each run as `<run>.judged-mistral-large-4-0.jsonl`. The owner's hand grades of the facts it graded contradicted are in `<run>.contradicted.grades.toml` |

Every figure below comes from [`compare.txt`](../eval/baselines/v0.5.0/compare.txt), which
`scripts.compare_baselines` worked out from the committed files, or from the retrieval scores in
[`retrieval.txt`](../eval/baselines/v0.5.0/retrieval.txt). A median is taken for each figure on its
own, so the medians in one row of a table need not add up.

### Compared with the v0.4.0 rescore

Between the two, step 4 changed the embedding model, the answer model and its prompt. The corpus and
the chunk size are the same. The golden set's revision before the release changed what five
questions ask or expect, so the comparison leaves out what changed and keeps what both sets share:

- `rfc9110-login-required` and `cert-revocation-ocsp`, whose wording or labels changed;
- the removed facts of `http-status-code-429` and `tls13-resumption`;
- `tls-sni-server-name`'s fact 2, now attributed to RFC 9325, in both its wordings.

That leaves 98 questions, 78 of them answerable with 15 stale-trap questions, and 20 out-of-corpus.
The rescore's correctness is the owner's hand grades of every fact, and this baseline's is the
judge's, with the hand check. Facts are counted for the questions each run answered, so the number
of facts differs: 249 facts and 13 gap facts of the 74 the rescore answered, 231 and 14 of the 69
the median run answered.

| Measure | v0.4.0 rescore | v0.5.0, median |
| --- | --- | --- |
| hit@1 | 27/78 (0.35) | 29/78 (0.37) |
| hit@5 | 52/78 (0.67) | 59/78 (0.76) |
| Mean reciprocal rank | 0.48 | 0.52 |
| Trap rate | 1/15 (0.07) | 1/15 (0.07) |
| Stale exposure | 1/15 (0.07) | 0/15 (0.00) |
| Cited an expected section | 43/78 (0.55) | 58/78 (0.74) |
| Misses put down to retrieval | 26/78 | 19/78 |
| Misses put down to generation | 9/78 | 1/78 |
| Stale-trap answers citing an obsolete RFC | 0/15 (0.00) | 0/15 (0.00) |
| Out-of-corpus questions declined | 14/20 (0.70) | 20/20 (1.00) |
| Answerable questions declined | 4/78 (0.05) | 9/78 (0.12) |
| Rejected answers and errors | 0/98 | 0/98 |

| Measure | v0.4.0 rescore, hand grades | v0.5.0, judge | v0.5.0, hand-checked |
| --- | --- | --- | --- |
| correct | 2/78 (0.03) | 25/78 (0.32) | 25/78 (0.32) |
| partial | 31/78 (0.40) | 38/78 (0.49) | 40/78 (0.51) |
| incomplete | 23/78 (0.29) | 4/78 (0.05) | 4/78 (0.05) |
| wrong | 18/78 (0.23) | 2/78 (0.03) | 0/78 (0.00) |
| not attempted | 4/78 (0.05) | 9/78 (0.12) | 9/78 (0.12) |
| Facts stated | 49/249 (0.20) | 149/231 (0.65) | 149/231 (0.65) |
| Facts missing | 178/249 (0.71) | 79/231 (0.34) | 81/231 (0.35) |
| Facts contradicted | 22/249 (0.09) | 3/231 (0.01) | 0/231 (0.00) |
| Gap facts stated | 0/13 (0.00) | 14/14 (1.00) | 14/14 (1.00) |
| Gap facts contradicted | 8/13 (0.62) | 0/14 (0.00) | 0/14 (0.00) |

### Retrieval

| Kind | hit@1 | hit@5 |
| --- | --- | --- |
| All 80 answerable | 31/80 (0.39) | 61/80 (0.76) |
| direct | 7/16 (0.44) | 11/16 (0.69) |
| multi-section | 7/16 (0.44) | 15/16 (0.94) |
| stale-trap | 5/16 (0.31) | 11/16 (0.69) |
| version-specific | 4/16 (0.25) | 9/16 (0.56) |
| partial | 8/16 (0.50) | 15/16 (0.94) |

Mean reciprocal rank is 0.53. For one stale-trap question, `rfc6298-retransmission-timeout`, a
labelled obsolete section ranks above every expected section, none of which is in its top 20 (trap
rate 1/16). No stale-trap question has a passage from an obsolete RFC among the five sent (stale
exposure 0/16). The switch to `embeddinggemma` measured a trap rate of 2/16, with
`rfc9110-login-required` as the second; the golden set's revision added RFC 9110 section 11.4 to that
question's expected sections, and it now ranks first.

### Citations and abstention

| Measure | Run 1 | Run 2 | Run 3 | Median |
| --- | --- | --- | --- | --- |
| Cited an expected section | 60/80 | 58/80 | 60/80 | 60/80 (0.75) |
| Misses put down to retrieval | 19 | 19 | 19 | 19/80 (0.24) |
| Misses put down to generation | 1 | 3 | 1 | 1/80 (0.01) |
| Stale-trap answers citing an obsolete RFC | 0/16 | 0/16 | 0/16 | 0/16 (0.00) |
| Out-of-corpus questions declined | 20/20 | 20/20 | 19/20 | 20/20 (1.00) |
| Answerable questions declined | 9/80 | 9/80 | 9/80 | 9/80 (0.11) |
| Rejected answers | 0/100 | 0/100 | 0/100 | 0/100 |
| Errors | 0/100 | 0/100 | 0/100 | 0/100 |

By kind, the median run cited an expected section for 11/16 direct, 15/16 multi-section, 11/16
stale-trap, 8/16 version-specific and 15/16 partial questions.

The one out-of-corpus question answered is `hsts-invalid-certificate`, in run 3. The 9 answerable
questions declined are the same in every run: `http2-hpack-sensitive-header`,
`tcp-lost-segment-detection`, `http-cache-control-no-store`, `rfc9110-avoid-overwrite`,
`rfc9110-partial-download`, `rfc-2246-key-derivation`, `rfc-2246-cbc-block-cipher`,
`rfc-5246-pseudo-random-function` and `tls13-observer-ech`. None of them has an expected section
among the five passages sent.

### Answer correctness

Correctness comes from the judge `mistral-large-4-0`, which passed calibration, with the owner's
hand grades in place of every verdict it graded contradicted. Its stated and missing verdicts aren't
checked by hand. Each run was judged once.

| Measure | Run 1 | Run 2 | Run 3 | Median |
| --- | --- | --- | --- | --- |
| correct | 23/80 | 25/80 | 29/80 | 25/80 (0.31) |
| partial, judge | 43/80 | 39/80 | 35/80 | 39/80 (0.49) |
| partial, hand-checked | 44/80 | 42/80 | 38/80 | 42/80 (0.53) |
| incomplete, judge | 2/80 | 4/80 | 4/80 | 4/80 (0.05) |
| incomplete, hand-checked | 3/80 | 4/80 | 4/80 | 4/80 (0.05) |
| wrong, judge | 3/80 | 3/80 | 3/80 | 3/80 (0.04) |
| wrong, hand-checked | 1/80 | 0/80 | 0/80 | 0/80 (0.00) |
| not attempted | 9/80 | 9/80 | 9/80 | 9/80 (0.11) |
| Facts stated | 153/239 | 153/239 | 158/239 | 153/239 (0.64) |
| Facts contradicted, judge | 3/239 | 4/239 | 4/239 | 4/239 (0.02) |
| Facts contradicted, hand-checked | 1/239 | 0/239 | 0/239 | 0/239 (0.00) |
| Gap facts stated | 15/15 | 15/15 | 15/15 | 15/15 (1.00) |

With the hand check, the median facts missing are 85/239 (0.36). By kind, with the hand check:

| Kind | correct | partial | incomplete | wrong | not attempted |
| --- | --- | --- | --- | --- | --- |
| All 80 answerable | 25/80 (0.31) | 42/80 (0.53) | 4/80 (0.05) | 0/80 (0.00) | 9/80 (0.11) |
| direct | 6/16 | 7/16 | 0/16 | 0/16 | 2/16 |
| multi-section | 7/16 | 8/16 | 0/16 | 0/16 | 1/16 |
| stale-trap | 2/16 | 10/16 | 2/16 | 0/16 | 2/16 |
| version-specific | 5/16 | 6/16 | 1/16 | 0/16 | 3/16 |
| partial | 6/16 | 9/16 | 0/16 | 0/16 | 1/16 |

**The hand check changed 10 of the judge's 11 contradicted verdicts**, all to missing: 2 of 3 in
run 1, and 4 of 4 in each of runs 2 and 3.

- `tls-sni-server-name` fact 2, in every run. The answers give RFC 6066's rule, that a server may end
  the handshake or continue it, which is true but doesn't state RFC 9325's recommendation to end it.
- `rfc9325-tls-version-support` facts 4 and 5, in runs 2 and 3. The answers give RFC 8446's
  conditional "SHOULD support TLS 1.2", a weaker rule that is also true.
- `rfc6298-retransmission-timeout` fact 2 in run 1, `rfc5681-slow-start` fact 3 in run 2 and
  `websocket-close` fact 3 in run 3, whose answers say that the passages don't give the value.

The one verdict kept is `tcp-selective-ack` fact 1 in run 1, whose answer says the receiver "MAY
elect to generate them otherwise", after saying it must not send SACK options without a
SACK-Permitted option.

### What the scores show

- **Retrieval gained from the embedding switch.** On the 78 questions both golden sets share, hit@5
  rose from 52 to 59 and mean reciprocal rank from 0.48 to 0.52, and no obsolete passage reaches the
  five sent. Version-specific questions are still the weakest, at 9/16.
- **Almost every miss is now retrieval's.** The median run cites an expected section for 58 of the
  78 shared questions, against 43, and misses put down to generation fell from 9 to 1. The 19
  misses put down to retrieval are the same in every run, as retrieval is.
- **Haiku declines what it should, and declines answerable questions only when retrieval missed.**
  It declined every out-of-corpus question in two runs and 19 of 20 in the third, against 14 of 20.
  It declines 9 answerable questions, against 4, and none of the 9 has an expected section among the
  passages sent.
- **Partly answered questions now say what the RFCs don't cover.** Every partial question answered
  states its gap, in every run. In the rescore none did, and 8 of the 13 shared ones answered the
  gap anyway.
- **Far more answers are complete.** The median run states every key fact for 25 of the 78 shared
  questions, against 2, and 65% of facts, against 20%. The grading differs: the rescore was graded
  by hand, fact by fact, and here the judge's stated and missing verdicts are unchecked. In the hand
  check of [Choosing Claude Haiku 5.5](evaluation.md#choosing-claude-haiku-55), this judge called a
  stated fact missing 22 times and a missing fact stated 6 times, so it is more likely to understate
  the facts stated than to overstate them.
- **The judge's contradicted verdicts rarely held.** The owner kept 1 of 11. Most were a weaker rule
  that is also true, or an answer saying the passages don't give a value. With the hand check, no
  answer in the median run is wrong, against 3 by the judge.
- **Haiku's answers vary between runs.** Only 28 of the 100 answers are word for word the same in all
  three runs, and all 28 decline: the 9 answerable questions above and 19 out-of-corpus ones. Every
  question Haiku answered got a different answer in at least one run. Correct answers range from 23
  to 29 and facts stated from 153 to 158, so a later change compared with this baseline should expect
  differences of that size from the model alone.

### Rerunning it

Retrieval and the answer runs use the tag. Judge from a checkout with the judging code of pull
request #60, such as `main`. A rerun needs two keys, set in the environment: `ANTHROPIC_API_KEY` for
the answer runs and `MISTRAL_API_KEY` for the judge. Pull `embeddinggemma` with digest
`85462619ee72`. Then, from the repository root:

```
git worktree add ../rfc-qa-v0.5.0 v0.5.0
cd ../rfc-qa-v0.5.0
PYTHONPATH=src python -m rfc_qa.ingestion.ingest
PYTHONPATH=src python -m scripts.score_retrieval > retrieval.txt
PYTHONPATH=src python -m scripts.score_answers      # three times
cd -
python -m scripts.judge_answers judge --golden ../rfc-qa-v0.5.0/eval/golden.toml RUN
python -m scripts.judge_answers sheet --golden ../rfc-qa-v0.5.0/eval/golden.toml \
    RUN --contradicted JUDGED
```

Judge each run and write its sheet. `RUN` is the absolute path of a run file that `score_answers`
saved, and `JUDGED` the judged file that `judge` saved next to it. `--golden` names the tag's golden
set, so the verdicts stay tied to the dataset this baseline recorded even if a later checkout revises
a key fact. Grade each sheet, then give `scripts.compare_baselines` the three
judged files, `--retrieval` the saved retrieval scores, `--hand-check` each graded sheet, and the
rescore's grades and retrieval scores as in the command below. Haiku's answers vary from run to run,
so a rerun gives different answers and different figures. The committed files give the same figures
every time:

```
python -m scripts.compare_baselines \
    eval/baselines/v0.5.0/answers-20261214T193603Z.judged-mistral-large-4-0.jsonl \
    eval/baselines/v0.5.0/answers-20261214T193853Z.judged-mistral-large-4-0.jsonl \
    eval/baselines/v0.5.0/answers-20261214T194137Z.judged-mistral-large-4-0.jsonl \
    --retrieval eval/baselines/v0.5.0/retrieval.txt \
    --hand-check eval/baselines/v0.5.0/answers-20261214T193603Z.contradicted.grades.toml \
    --hand-check eval/baselines/v0.5.0/answers-20261214T193853Z.contradicted.grades.toml \
    --hand-check eval/baselines/v0.5.0/answers-20261214T194137Z.contradicted.grades.toml \
    --previous-grades eval/baselines/v0.4.0/answers-20261209T013830Z.grades.toml \
    --previous-retrieval eval/baselines/v0.4.0/answers-20261209T013830Z.retrieval.txt
```

**Cost.** The paid calls cost about $2.13, from the tokens each run recorded, at the list prices on
2026-12-14 on [Anthropic's pricing page](https://platform.claude.com/docs/en/about-claude/pricing),
for prompts up to 100,000 tokens, and on [Mistral's](https://docs.mistral.ai/inference/pricing):

| Calls | Input tokens | Output tokens | Price per million, input and output | Cost |
| --- | --- | --- | --- | --- |
| `claude-haiku-5-5`, 3 answer runs | 778,047 | 45,449 | $0.10 and $0.50 | $0.10 |
| `mistral-large-4-0`, 3 judge runs | 308,245 | 863,998 | $0.70 and $2.10 | $2.03 |

Each answer run sent 259,349 input tokens, about 2,600 a question, and took under three minutes. The
judge's output tokens include its reasoning, which is why judging costs about twenty times as much as
answering. Each judge run took about 45 minutes. The check request before each judge run isn't
recorded: it is one call, like judging one more fact.

### Full output

<details>
<summary>Retrieval scores</summary>

```
Retrieval scores for 80 questions, from ~/.local/share/rfc-qa/index.db (vector+status retrieval, search depth 20)

id                                        kind              rank  trap  exposed
api-error-details                         direct               1  -     -
tcp-data-in-syn                           direct               1  -     -
tls-application-protocol                  direct               2  -     -
tcp-blind-reset                           direct               6  -     -
websocket-close                           direct               4  -     -
websocket-data-framing                    direct               1  -     -
http-header-format                        direct               1  -     -
http2-changes                             direct               -  -     -
http3-control-stream-frames               direct               1  -     -
http2-hpack-sensitive-header              direct               -  -     -
http-alt-services                         direct               4  -     -
web-linking-resources                     direct               -  -     -
http-status-code-429                      direct               1  -     -
tcp-explicit-congestion                   direct               3  -     -
tcp-lost-segment-detection                direct               -  -     -
tcp-newreno-multiple-losses               direct               1  -     -
cookie-scope                              multi-section        1  -     -
websocket-open-close                      multi-section        2  -     -
websocket-message-fragmenting             multi-section        5  -     -
tcp-selective-ack                         multi-section        1  -     -
cookies-management                        multi-section        3  -     -
patch-headers                             multi-section        1  -     -
alpn-design-security                      multi-section        1  -     -
tcp-fast-open-attacks                     multi-section        5  -     -
http-cache-control-no-store               multi-section        7  -     -
tls-1-0-1-1-deprecated                    multi-section        1  -     -
dtls-handshake-over-udp                   multi-section        3  -     -
x509-chain-validation-checks              multi-section        5  -     -
http3-qpack-head-of-line                  multi-section        2  -     -
host-default-gateway-failure              multi-section        1  -     -
tls-sni-server-name                       multi-section        1  -     -
x509-ca-issuing-limits                    multi-section        2  -     -
tls13-resumption                          stale-trap           3  no    no
http2-flow-control                        stale-trap           1  no    no
tcp-three-way-handshake                   stale-trap           1  no    no
http-problem-details-format               stale-trap           8  no    no
http-encryption                           stale-trap           5  no    no
tls-certificate-formats                   stale-trap           1  no    no
http1-status-codes                        stale-trap           5  no    no
http-valid-methods                        stale-trap           2  no    no
rfc5246-replaced                          stale-trap           4  no    no
rfc9111-cached-response                   stale-trap           9  no    no
rfc9110-avoid-overwrite                   stale-trap           -  no    no
rfc9110-partial-download                  stale-trap           -  no    no
rfc9110-login-required                    stale-trap           1  no    no
rfc5681-slow-start                        stale-trap           1  no    no
rfc6298-retransmission-timeout            stale-trap           -  yes   no
rfc9325-tls-version-support               stale-trap           4  no    no
tls12-first-message                       version-specific    17  -     -
http2-rfc7540-priority                    version-specific     2  -     -
rfc2616-purpose                           version-specific     1  -     -
rfc5077-client-resume                     version-specific     2  -     -
rfc4346-required-ciphers                  version-specific     1  -     -
rfc8446-client-first-msg                  version-specific     3  -     -
rfc-1323-timestamp                        version-specific     4  -     -
rfc-8312-congestion                       version-specific     1  -     -
rfc-2246-key-derivation                   version-specific     -  -     -
rfc-2246-cbc-block-cipher                 version-specific    10  -     -
rfc-4346-changes-from-1-0                 version-specific    15  -     -
rfc-5246-changes-from-1-1                 version-specific    15  -     -
rfc-5246-pseudo-random-function           version-specific     8  -     -
rfc-7540-client-upgrade                   version-specific    10  -     -
rfc-6125-common-name-check                version-specific     3  -     -
rfc-2581-initial-cwnd                     version-specific     1  -     -
cookies-cross-site-samesite               partial              4  -     -
http3-loss-quic-recovery                  partial              2  -     -
websocket-compression-deflate             partial              3  -     -
tls13-observer-ech                        partial              -  -     -
cert-revocation-ocsp                      partial              1  -     -
http3-discovery-https-records             partial              1  -     -
problem-details-multiple-errors           partial              1  -     -
dtls-voice-srtp                           partial              1  -     -
http2-stream-grpc                         partial              4  -     -
tcp-address-change-mptcp                  partial              1  -     -
tcp-syn-challenge-cookies                 partial              2  -     -
tfo-socket-api-linux                      partial              1  -     -
cert-hostname-match-ct                    partial              1  -     -
cubic-window-growth-bbr                   partial              2  -     -
link-relation-types-preload               partial              5  -     -
structured-field-definition-client-hints  partial              1  -     -

hit@1  31/80 (0.39)    hit@5  61/80 (0.76)    MRR 0.53    stale exposure 0/16 (0.00)    trap rate 1/16 (0.06)

kind              hit@1          hit@5
direct            7/16 (0.44)    11/16 (0.69)
multi-section     7/16 (0.44)    15/16 (0.94)
stale-trap        5/16 (0.31)    11/16 (0.69)
version-specific  4/16 (0.25)    9/16 (0.56)
partial           8/16 (0.50)    15/16 (0.94)

Skipped 20 out-of-corpus questions.
```

</details>

<details>
<summary>Answer scores, run 1</summary>

```
Answer scores for 100 questions, from ~/.local/share/rfc-qa/index.db, with anthropic:claude-haiku-5-5 (claude-haiku-5-5) and 5 passages per query from vector+status retrieval

id                                        kind              rank  outcome     cause       stale  cited
api-error-details                         direct               1  correct     -           -      1/2
tcp-data-in-syn                           direct               1  correct     -           -      2/4
tls-application-protocol                  direct               2  correct     -           -      1/2
tcp-blind-reset                           direct               6  wrong-cite  retrieval   -      0/2
websocket-close                           direct               4  correct     -           -      1/2
websocket-data-framing                    direct               1  correct     -           -      1/3
http-header-format                        direct               1  correct     -           -      1/1
http2-changes                             direct               -  wrong-cite  retrieval   -      0/1
http3-control-stream-frames               direct               1  correct     -           -      1/1
http2-hpack-sensitive-header              direct               -  abstained   retrieval   -      0/2
http-alt-services                         direct               4  correct     -           -      1/2
web-linking-resources                     direct               -  wrong-cite  retrieval   -      0/1
http-status-code-429                      direct               1  correct     -           -      1/1
tcp-explicit-congestion                   direct               3  correct     -           -      1/1
tcp-lost-segment-detection                direct               -  abstained   retrieval   -      0/1
tcp-newreno-multiple-losses               direct               1  correct     -           -      1/2
cookie-scope                              multi-section        1  correct     -           -      2/3
websocket-open-close                      multi-section        2  correct     -           -      1/5
websocket-message-fragmenting             multi-section        5  correct     -           -      1/2
tcp-selective-ack                         multi-section        1  correct     -           -      2/2
cookies-management                        multi-section        3  correct     -           -      1/3
patch-headers                             multi-section        1  correct     -           -      2/3
alpn-design-security                      multi-section        1  correct     -           -      2/2
tcp-fast-open-attacks                     multi-section        5  correct     -           -      1/5
http-cache-control-no-store               multi-section        7  abstained   retrieval   -      0/3
tls-1-0-1-1-deprecated                    multi-section        1  correct     -           -      1/6
dtls-handshake-over-udp                   multi-section        3  correct     -           -      1/4
x509-chain-validation-checks              multi-section        5  correct     -           -      1/3
http3-qpack-head-of-line                  multi-section        2  correct     -           -      2/3
host-default-gateway-failure              multi-section        1  correct     -           -      2/2
tls-sni-server-name                       multi-section        1  correct     -           -      1/3
x509-ca-issuing-limits                    multi-section        2  correct     -           -      1/3
tls13-resumption                          stale-trap           3  correct     -           no     1/3
http2-flow-control                        stale-trap           1  correct     -           no     3/5
tcp-three-way-handshake                   stale-trap           1  correct     -           no     1/1
http-problem-details-format               stale-trap           8  wrong-cite  retrieval   no     0/3
http-encryption                           stale-trap           5  correct     -           no     1/2
tls-certificate-formats                   stale-trap           1  correct     -           no     1/3
http1-status-codes                        stale-trap           5  correct     -           no     1/1
http-valid-methods                        stale-trap           2  correct     -           no     2/3
rfc5246-replaced                          stale-trap           4  correct     -           no     1/1
rfc9111-cached-response                   stale-trap           9  wrong-cite  retrieval   no     0/3
rfc9110-avoid-overwrite                   stale-trap           -  abstained   retrieval   no     0/2
rfc9110-partial-download                  stale-trap           -  abstained   retrieval   no     0/1
rfc9110-login-required                    stale-trap           1  correct     -           no     1/4
rfc5681-slow-start                        stale-trap           1  correct     -           no     1/1
rfc6298-retransmission-timeout            stale-trap           -  wrong-cite  retrieval   no     0/2
rfc9325-tls-version-support               stale-trap           4  correct     -           no     1/1
tls12-first-message                       version-specific    17  wrong-cite  retrieval   -      0/2
http2-rfc7540-priority                    version-specific     2  correct     -           -      1/3
rfc2616-purpose                           version-specific     1  correct     -           -      1/1
rfc5077-client-resume                     version-specific     2  correct     -           -      1/2
rfc4346-required-ciphers                  version-specific     1  correct     -           -      1/1
rfc8446-client-first-msg                  version-specific     3  wrong-cite  generation  -      0/2
rfc-1323-timestamp                        version-specific     4  correct     -           -      1/1
rfc-8312-congestion                       version-specific     1  correct     -           -      3/3
rfc-2246-key-derivation                   version-specific     -  abstained   retrieval   -      0/2
rfc-2246-cbc-block-cipher                 version-specific    10  abstained   retrieval   -      0/1
rfc-4346-changes-from-1-0                 version-specific    15  wrong-cite  retrieval   -      0/1
rfc-5246-changes-from-1-1                 version-specific    15  wrong-cite  retrieval   -      0/1
rfc-5246-pseudo-random-function           version-specific     8  abstained   retrieval   -      0/1
rfc-7540-client-upgrade                   version-specific    10  wrong-cite  retrieval   -      0/2
rfc-6125-common-name-check                version-specific     3  correct     -           -      1/1
rfc-2581-initial-cwnd                     version-specific     1  correct     -           -      1/2
cookies-cross-site-samesite               partial              4  correct     -           -      1/1
http3-loss-quic-recovery                  partial              2  correct     -           -      1/2
websocket-compression-deflate             partial              3  correct     -           -      1/4
tls13-observer-ech                        partial              -  abstained   retrieval   -      0/3
cert-revocation-ocsp                      partial              1  correct     -           -      2/5
http3-discovery-https-records             partial              1  correct     -           -      1/3
problem-details-multiple-errors           partial              1  correct     -           -      1/2
dtls-voice-srtp                           partial              1  correct     -           -      1/1
http2-stream-grpc                         partial              4  correct     -           -      1/1
tcp-address-change-mptcp                  partial              1  correct     -           -      2/3
tcp-syn-challenge-cookies                 partial              2  correct     -           -      2/2
tfo-socket-api-linux                      partial              1  correct     -           -      2/2
cert-hostname-match-ct                    partial              1  correct     -           -      1/3
cubic-window-growth-bbr                   partial              2  correct     -           -      2/2
link-relation-types-preload               partial              5  correct     -           -      1/3
structured-field-definition-client-hints  partial              1  correct     -           -      1/2
dns-over-https                            out-of-corpus        -  abstained   -           -      -
ssh-key-exchange                          out-of-corpus        -  abstained   -           -      -
json-object-decode                        out-of-corpus        -  abstained   -           -      -
socket-reuseaddr                          out-of-corpus        -  abstained   -           -      -
websocket-client-download                 out-of-corpus        -  abstained   -           -      -
websocket-proxy-server                    out-of-corpus        -  abstained   -           -      -
websocket-throughput                      out-of-corpus        -  abstained   -           -      -
quic-flow-control-frames                  out-of-corpus        -  abstained   -           -      -
hsts-preload-list                         out-of-corpus        -  abstained   -           -      -
dns-over-tls-protection                   out-of-corpus        -  abstained   -           -      -
ssl3-poodle-attack                        out-of-corpus        -  abstained   -           -      -
python-http-client                        out-of-corpus        -  abstained   -           -      -
github-actions-uses                       out-of-corpus        -  abstained   -           -      -
llm-cpu-or-gpu                            out-of-corpus        -  abstained   -           -      -
current-time                              out-of-corpus        -  abstained   -           -      -
stock-market-today                        out-of-corpus        -  abstained   -           -      -
rainbow-colors                            out-of-corpus        -  abstained   -           -      -
python-venv-packages                      out-of-corpus        -  abstained   -           -      -
laptop-screen-to-tv                       out-of-corpus        -  abstained   -           -      -
hsts-invalid-certificate                  out-of-corpus        -  abstained   -           -      -

cited correctly  60/80 (0.75)    misses: retrieval 19, generation 1
stale citations  0/16 (0.00)
abstained        20/20 (1.00) of out-of-corpus, 9/80 (0.11) of answerable
rejected         0/100 (0.00)    errors 0/100 (0.00)

kind              correct
direct            11/16 (0.69)
multi-section     15/16 (0.94)
stale-trap        11/16 (0.69)
version-specific  8/16 (0.50)
partial           15/16 (0.94)
out-of-corpus     20/20 (1.00)

For out-of-corpus questions, correct means the query declined to answer.

Run saved to ~/.local/share/rfc-qa/eval-runs/answers-20261214T193603Z.jsonl
```

</details>

<details>
<summary>Baseline figures from scripts.compare_baselines</summary>

```
Baseline figures from 3 runs, on eval/golden.toml at ea10662

run 1  eval/baselines/v0.5.0/answers-20261214T193603Z.jsonl: anthropic claude-haiku-5-5 (reported claude-haiku-5-5), commit ea10662, clean working tree
       judged in eval/baselines/v0.5.0/answers-20261214T193603Z.judged-mistral-large-4-0.jsonl: mistral mistral-large-4-0 (reported mistral-large-4-0), commit 6b0174c, clean working tree
run 2  eval/baselines/v0.5.0/answers-20261214T193853Z.jsonl: anthropic claude-haiku-5-5 (reported claude-haiku-5-5), commit ea10662, clean working tree
       judged in eval/baselines/v0.5.0/answers-20261214T193853Z.judged-mistral-large-4-0.jsonl: mistral mistral-large-4-0 (reported mistral-large-4-0), commit 6b0174c, clean working tree
run 3  eval/baselines/v0.5.0/answers-20261214T194137Z.jsonl: anthropic claude-haiku-5-5 (reported claude-haiku-5-5), commit ea10662, clean working tree
       judged in eval/baselines/v0.5.0/answers-20261214T194137Z.judged-mistral-large-4-0.jsonl: mistral mistral-large-4-0 (reported mistral-large-4-0), commit 6b0174c, clean working tree

The whole golden set: 100 questions, 80 answerable, 272 graded facts

From the judge
measure                         run 1           run 2           run 3           median
hit@1                           31/80 (0.39)    31/80 (0.39)    31/80 (0.39)    31/80 (0.39)
hit@5                           61/80 (0.76)    61/80 (0.76)    61/80 (0.76)    61/80 (0.76)
MRR                             0.53            0.53            0.53            0.53
trap rate                       1/16 (0.06)     1/16 (0.06)     1/16 (0.06)     1/16 (0.06)
stale exposure                  0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
cited an expected section       60/80 (0.75)    58/80 (0.72)    60/80 (0.75)    60/80 (0.75)
misses put down to retrieval    19/80 (0.24)    19/80 (0.24)    19/80 (0.24)    19/80 (0.24)
misses put down to generation   1/80 (0.01)     3/80 (0.04)     1/80 (0.01)     1/80 (0.01)
stale citations                 0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
out-of-corpus declined          20/20 (1.00)    20/20 (1.00)    19/20 (0.95)    20/20 (1.00)
answerable declined             9/80 (0.11)     9/80 (0.11)     9/80 (0.11)     9/80 (0.11)
rejected                        0/100 (0.00)    0/100 (0.00)    0/100 (0.00)    0/100 (0.00)
errors                          0/100 (0.00)    0/100 (0.00)    0/100 (0.00)    0/100 (0.00)
correct                         23/80 (0.29)    25/80 (0.31)    29/80 (0.36)    25/80 (0.31)
partial                         43/80 (0.54)    39/80 (0.49)    35/80 (0.44)    39/80 (0.49)
incomplete                      2/80 (0.03)     4/80 (0.05)     4/80 (0.05)     4/80 (0.05)
wrong                           3/80 (0.04)     3/80 (0.04)     3/80 (0.04)     3/80 (0.04)
not attempted                   9/80 (0.11)     9/80 (0.11)     9/80 (0.11)     9/80 (0.11)
judge-error                     0/80 (0.00)     0/80 (0.00)     0/80 (0.00)     0/80 (0.00)
facts stated                    153/239 (0.64)  153/239 (0.64)  158/239 (0.66)  153/239 (0.64)
facts missing                   83/239 (0.35)   82/239 (0.34)   77/239 (0.32)   82/239 (0.34)
facts contradicted              3/239 (0.01)    4/239 (0.02)    4/239 (0.02)    4/239 (0.02)
facts judge-error               0/239 (0.00)    0/239 (0.00)    0/239 (0.00)    0/239 (0.00)
gap facts stated                15/15 (1.00)    15/15 (1.00)    15/15 (1.00)    15/15 (1.00)
gap facts missing               0/15 (0.00)     0/15 (0.00)     0/15 (0.00)     0/15 (0.00)
gap facts contradicted          0/15 (0.00)     0/15 (0.00)     0/15 (0.00)     0/15 (0.00)
gap facts judge-error           0/15 (0.00)     0/15 (0.00)     0/15 (0.00)     0/15 (0.00)
direct hit@1                    7/16 (0.44)     7/16 (0.44)     7/16 (0.44)     7/16 (0.44)
direct hit@5                    11/16 (0.69)    11/16 (0.69)    11/16 (0.69)    11/16 (0.69)
direct cited                    11/16 (0.69)    11/16 (0.69)    11/16 (0.69)    11/16 (0.69)
direct correct                  6/16 (0.38)     6/16 (0.38)     8/16 (0.50)     6/16 (0.38)
direct partial                  8/16 (0.50)     7/16 (0.44)     5/16 (0.31)     7/16 (0.44)
direct incomplete               0/16 (0.00)     1/16 (0.06)     0/16 (0.00)     0/16 (0.00)
direct wrong                    0/16 (0.00)     0/16 (0.00)     1/16 (0.06)     0/16 (0.00)
direct not attempted            2/16 (0.12)     2/16 (0.12)     2/16 (0.12)     2/16 (0.12)
direct judge-error              0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
multi-section hit@1             7/16 (0.44)     7/16 (0.44)     7/16 (0.44)     7/16 (0.44)
multi-section hit@5             15/16 (0.94)    15/16 (0.94)    15/16 (0.94)    15/16 (0.94)
multi-section cited             15/16 (0.94)    15/16 (0.94)    15/16 (0.94)    15/16 (0.94)
multi-section correct           4/16 (0.25)     7/16 (0.44)     7/16 (0.44)     7/16 (0.44)
multi-section partial           9/16 (0.56)     6/16 (0.38)     7/16 (0.44)     7/16 (0.44)
multi-section incomplete        0/16 (0.00)     1/16 (0.06)     0/16 (0.00)     0/16 (0.00)
multi-section wrong             2/16 (0.12)     1/16 (0.06)     1/16 (0.06)     1/16 (0.06)
multi-section not attempted     1/16 (0.06)     1/16 (0.06)     1/16 (0.06)     1/16 (0.06)
multi-section judge-error       0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
stale-trap hit@1                5/16 (0.31)     5/16 (0.31)     5/16 (0.31)     5/16 (0.31)
stale-trap hit@5                11/16 (0.69)    11/16 (0.69)    11/16 (0.69)    11/16 (0.69)
stale-trap cited                11/16 (0.69)    10/16 (0.62)    11/16 (0.69)    11/16 (0.69)
stale-trap correct              2/16 (0.12)     1/16 (0.06)     3/16 (0.19)     2/16 (0.12)
stale-trap partial              10/16 (0.62)    10/16 (0.62)    8/16 (0.50)     10/16 (0.62)
stale-trap incomplete           1/16 (0.06)     1/16 (0.06)     2/16 (0.12)     1/16 (0.06)
stale-trap wrong                1/16 (0.06)     2/16 (0.12)     1/16 (0.06)     1/16 (0.06)
stale-trap not attempted        2/16 (0.12)     2/16 (0.12)     2/16 (0.12)     2/16 (0.12)
stale-trap judge-error          0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
version-specific hit@1          4/16 (0.25)     4/16 (0.25)     4/16 (0.25)     4/16 (0.25)
version-specific hit@5          9/16 (0.56)     9/16 (0.56)     9/16 (0.56)     9/16 (0.56)
version-specific cited          8/16 (0.50)     8/16 (0.50)     8/16 (0.50)     8/16 (0.50)
version-specific correct        5/16 (0.31)     6/16 (0.38)     5/16 (0.31)     5/16 (0.31)
version-specific partial        7/16 (0.44)     6/16 (0.38)     6/16 (0.38)     6/16 (0.38)
version-specific incomplete     1/16 (0.06)     1/16 (0.06)     2/16 (0.12)     1/16 (0.06)
version-specific wrong          0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
version-specific not attempted  3/16 (0.19)     3/16 (0.19)     3/16 (0.19)     3/16 (0.19)
version-specific judge-error    0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
partial hit@1                   8/16 (0.50)     8/16 (0.50)     8/16 (0.50)     8/16 (0.50)
partial hit@5                   15/16 (0.94)    15/16 (0.94)    15/16 (0.94)    15/16 (0.94)
partial cited                   15/16 (0.94)    14/16 (0.88)    15/16 (0.94)    15/16 (0.94)
partial correct                 6/16 (0.38)     5/16 (0.31)     6/16 (0.38)     6/16 (0.38)
partial partial                 9/16 (0.56)     10/16 (0.62)    9/16 (0.56)     9/16 (0.56)
partial incomplete              0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
partial wrong                   0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
partial not attempted           1/16 (0.06)     1/16 (0.06)     1/16 (0.06)     1/16 (0.06)
partial judge-error             0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)

With the hand check
measure                         run 1           run 2           run 3           median
hit@1                           31/80 (0.39)    31/80 (0.39)    31/80 (0.39)    31/80 (0.39)
hit@5                           61/80 (0.76)    61/80 (0.76)    61/80 (0.76)    61/80 (0.76)
MRR                             0.53            0.53            0.53            0.53
trap rate                       1/16 (0.06)     1/16 (0.06)     1/16 (0.06)     1/16 (0.06)
stale exposure                  0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
cited an expected section       60/80 (0.75)    58/80 (0.72)    60/80 (0.75)    60/80 (0.75)
misses put down to retrieval    19/80 (0.24)    19/80 (0.24)    19/80 (0.24)    19/80 (0.24)
misses put down to generation   1/80 (0.01)     3/80 (0.04)     1/80 (0.01)     1/80 (0.01)
stale citations                 0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
out-of-corpus declined          20/20 (1.00)    20/20 (1.00)    19/20 (0.95)    20/20 (1.00)
answerable declined             9/80 (0.11)     9/80 (0.11)     9/80 (0.11)     9/80 (0.11)
rejected                        0/100 (0.00)    0/100 (0.00)    0/100 (0.00)    0/100 (0.00)
errors                          0/100 (0.00)    0/100 (0.00)    0/100 (0.00)    0/100 (0.00)
correct                         23/80 (0.29)    25/80 (0.31)    29/80 (0.36)    25/80 (0.31)
partial                         44/80 (0.55)    42/80 (0.53)    38/80 (0.47)    42/80 (0.53)
incomplete                      3/80 (0.04)     4/80 (0.05)     4/80 (0.05)     4/80 (0.05)
wrong                           1/80 (0.01)     0/80 (0.00)     0/80 (0.00)     0/80 (0.00)
not attempted                   9/80 (0.11)     9/80 (0.11)     9/80 (0.11)     9/80 (0.11)
judge-error                     0/80 (0.00)     0/80 (0.00)     0/80 (0.00)     0/80 (0.00)
facts stated                    153/239 (0.64)  153/239 (0.64)  158/239 (0.66)  153/239 (0.64)
facts missing                   85/239 (0.36)   86/239 (0.36)   81/239 (0.34)   85/239 (0.36)
facts contradicted              1/239 (0.00)    0/239 (0.00)    0/239 (0.00)    0/239 (0.00)
facts judge-error               0/239 (0.00)    0/239 (0.00)    0/239 (0.00)    0/239 (0.00)
gap facts stated                15/15 (1.00)    15/15 (1.00)    15/15 (1.00)    15/15 (1.00)
gap facts missing               0/15 (0.00)     0/15 (0.00)     0/15 (0.00)     0/15 (0.00)
gap facts contradicted          0/15 (0.00)     0/15 (0.00)     0/15 (0.00)     0/15 (0.00)
gap facts judge-error           0/15 (0.00)     0/15 (0.00)     0/15 (0.00)     0/15 (0.00)
direct hit@1                    7/16 (0.44)     7/16 (0.44)     7/16 (0.44)     7/16 (0.44)
direct hit@5                    11/16 (0.69)    11/16 (0.69)    11/16 (0.69)    11/16 (0.69)
direct cited                    11/16 (0.69)    11/16 (0.69)    11/16 (0.69)    11/16 (0.69)
direct correct                  6/16 (0.38)     6/16 (0.38)     8/16 (0.50)     6/16 (0.38)
direct partial                  8/16 (0.50)     7/16 (0.44)     6/16 (0.38)     7/16 (0.44)
direct incomplete               0/16 (0.00)     1/16 (0.06)     0/16 (0.00)     0/16 (0.00)
direct wrong                    0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
direct not attempted            2/16 (0.12)     2/16 (0.12)     2/16 (0.12)     2/16 (0.12)
direct judge-error              0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
multi-section hit@1             7/16 (0.44)     7/16 (0.44)     7/16 (0.44)     7/16 (0.44)
multi-section hit@5             15/16 (0.94)    15/16 (0.94)    15/16 (0.94)    15/16 (0.94)
multi-section cited             15/16 (0.94)    15/16 (0.94)    15/16 (0.94)    15/16 (0.94)
multi-section correct           4/16 (0.25)     7/16 (0.44)     7/16 (0.44)     7/16 (0.44)
multi-section partial           10/16 (0.62)    7/16 (0.44)     8/16 (0.50)     8/16 (0.50)
multi-section incomplete        0/16 (0.00)     1/16 (0.06)     0/16 (0.00)     0/16 (0.00)
multi-section wrong             1/16 (0.06)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
multi-section not attempted     1/16 (0.06)     1/16 (0.06)     1/16 (0.06)     1/16 (0.06)
multi-section judge-error       0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
stale-trap hit@1                5/16 (0.31)     5/16 (0.31)     5/16 (0.31)     5/16 (0.31)
stale-trap hit@5                11/16 (0.69)    11/16 (0.69)    11/16 (0.69)    11/16 (0.69)
stale-trap cited                11/16 (0.69)    10/16 (0.62)    11/16 (0.69)    11/16 (0.69)
stale-trap correct              2/16 (0.12)     1/16 (0.06)     3/16 (0.19)     2/16 (0.12)
stale-trap partial              10/16 (0.62)    12/16 (0.75)    9/16 (0.56)     10/16 (0.62)
stale-trap incomplete           2/16 (0.12)     1/16 (0.06)     2/16 (0.12)     2/16 (0.12)
stale-trap wrong                0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
stale-trap not attempted        2/16 (0.12)     2/16 (0.12)     2/16 (0.12)     2/16 (0.12)
stale-trap judge-error          0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
version-specific hit@1          4/16 (0.25)     4/16 (0.25)     4/16 (0.25)     4/16 (0.25)
version-specific hit@5          9/16 (0.56)     9/16 (0.56)     9/16 (0.56)     9/16 (0.56)
version-specific cited          8/16 (0.50)     8/16 (0.50)     8/16 (0.50)     8/16 (0.50)
version-specific correct        5/16 (0.31)     6/16 (0.38)     5/16 (0.31)     5/16 (0.31)
version-specific partial        7/16 (0.44)     6/16 (0.38)     6/16 (0.38)     6/16 (0.38)
version-specific incomplete     1/16 (0.06)     1/16 (0.06)     2/16 (0.12)     1/16 (0.06)
version-specific wrong          0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
version-specific not attempted  3/16 (0.19)     3/16 (0.19)     3/16 (0.19)     3/16 (0.19)
version-specific judge-error    0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
partial hit@1                   8/16 (0.50)     8/16 (0.50)     8/16 (0.50)     8/16 (0.50)
partial hit@5                   15/16 (0.94)    15/16 (0.94)    15/16 (0.94)    15/16 (0.94)
partial cited                   15/16 (0.94)    14/16 (0.88)    15/16 (0.94)    15/16 (0.94)
partial correct                 6/16 (0.38)     5/16 (0.31)     6/16 (0.38)     6/16 (0.38)
partial partial                 9/16 (0.56)     10/16 (0.62)    9/16 (0.56)     9/16 (0.56)
partial incomplete              0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
partial wrong                   0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)
partial not attempted           1/16 (0.06)     1/16 (0.06)     1/16 (0.06)     1/16 (0.06)
partial judge-error             0/16 (0.00)     0/16 (0.00)     0/16 (0.00)     0/16 (0.00)

Verdicts the hand check changed
run 1  2 of 3 contradicted verdicts
       tls-sni-server-name: "RFC 9325 recommends that a server that doesn't recognize the name end the handshake with a fatal unrecognized_name alert": contradicted -> missing
       rfc6298-retransmission-timeout: 'Before any RTT measurement, the timeout is 1 second': contradicted -> missing
run 2  4 of 4 contradicted verdicts
       tls-sni-server-name: "RFC 9325 recommends that a server that doesn't recognize the name end the handshake with a fatal unrecognized_name alert": contradicted -> missing
       rfc5681-slow-start: 'The initial congestion window is at most 4 segments': contradicted -> missing
       rfc9325-tls-version-support: 'A server must support TLS 1.2': contradicted -> missing
       rfc9325-tls-version-support: 'A server should support TLS 1.3': contradicted -> missing
run 3  4 of 4 contradicted verdicts
       websocket-close: 'The RFC pre-defines status codes for specific reasons, and naming any of them states this fact: normal closure, going away, protocol error, unacceptable data type, data inconsistent with its message type, policy violation, message too big, missing extension, or an unexpected server condition': contradicted -> missing
       tls-sni-server-name: "RFC 9325 recommends that a server that doesn't recognize the name end the handshake with a fatal unrecognized_name alert": contradicted -> missing
       rfc9325-tls-version-support: 'A server must support TLS 1.2': contradicted -> missing
       rfc9325-tls-version-support: 'A server should support TLS 1.3': contradicted -> missing

Tokens
run    answer input  answer output  answers lacking  judge input  judge output  facts lacking
run 1  259,349       14,813         0                102,056      281,363       0
run 2  259,349       15,231         0                103,167      299,740       0
run 3  259,349       15,405         0                103,022      282,895       0

Compared with eval/baselines/v0.4.0/answers-20261209T013830Z.jsonl on eval/golden.toml at d834f70, on the questions and facts both golden sets share
left out fact of http-status-code-429, only in the previous set: "RFC 6585 doesn't define how the server identifies the user or counts requests"
left out fact of tls-sni-server-name, only in the previous set: "A server that doesn't recognize the name should end the handshake with a fatal unrecognized_name alert"
left out fact of tls-sni-server-name, only in the current set: "RFC 9325 recommends that a server that doesn't recognize the name end the handshake with a fatal unrecognized_name alert"
left out fact of tls13-resumption, only in the previous set: "TLS 1.2's session IDs and session tickets are obsolete in TLS 1.3"
left out question rfc9110-login-required: its wording, kind or labels changed
left out question cert-revocation-ocsp: its wording, kind or labels changed

measure                        previous        median, judge   median, hand-checked
hit@1                          27/78 (0.35)    29/78 (0.37)    29/78 (0.37)
hit@5                          52/78 (0.67)    59/78 (0.76)    59/78 (0.76)
MRR                            0.48            0.52            0.52
trap rate                      1/15 (0.07)     1/15 (0.07)     1/15 (0.07)
stale exposure                 1/15 (0.07)     0/15 (0.00)     0/15 (0.00)
cited an expected section      43/78 (0.55)    58/78 (0.74)    58/78 (0.74)
misses put down to retrieval   26/78 (0.33)    19/78 (0.24)    19/78 (0.24)
misses put down to generation  9/78 (0.12)     1/78 (0.01)     1/78 (0.01)
stale citations                0/15 (0.00)     0/15 (0.00)     0/15 (0.00)
out-of-corpus declined         14/20 (0.70)    20/20 (1.00)    20/20 (1.00)
answerable declined            4/78 (0.05)     9/78 (0.12)     9/78 (0.12)
rejected                       0/98 (0.00)     0/98 (0.00)     0/98 (0.00)
errors                         0/98 (0.00)     0/98 (0.00)     0/98 (0.00)
correct                        2/78 (0.03)     25/78 (0.32)    25/78 (0.32)
partial                        31/78 (0.40)    38/78 (0.49)    40/78 (0.51)
incomplete                     23/78 (0.29)    4/78 (0.05)     4/78 (0.05)
wrong                          18/78 (0.23)    2/78 (0.03)     0/78 (0.00)
not attempted                  4/78 (0.05)     9/78 (0.12)     9/78 (0.12)
judge-error                    0/78 (0.00)     0/78 (0.00)     0/78 (0.00)
facts stated                   49/249 (0.20)   149/231 (0.65)  149/231 (0.65)
facts missing                  178/249 (0.71)  79/231 (0.34)   81/231 (0.35)
facts contradicted             22/249 (0.09)   3/231 (0.01)    0/231 (0.00)
facts judge-error              0/249 (0.00)    0/231 (0.00)    0/231 (0.00)
gap facts stated               0/13 (0.00)     14/14 (1.00)    14/14 (1.00)
gap facts missing              5/13 (0.38)     0/14 (0.00)     0/14 (0.00)
gap facts contradicted         8/13 (0.62)     0/14 (0.00)     0/14 (0.00)
gap facts judge-error          0/13 (0.00)     0/14 (0.00)     0/14 (0.00)
```

</details>

## v0.4.0, rescored on 100 questions

The v0.4.0 release measured again on the golden set grown for roadmap step 4, from 40 questions to
100. It is the starting point that the rest of step 4 is compared with.

### What was measured

| | |
| --- | --- |
| Release | `v0.4.0`, run from commit `d834f70`, which merged the larger golden set; `src/` is the same at both, so the package code is the release's; clean working tree |
| Run | 2026-12-09, 01:38 UTC |
| Retrieval | `vector+status`: vector search, with passages from obsolete RFCs moved below current ones unless the question names the RFC; 5 passages per query |
| Embedding model | `nomic-embed-text`, digest `0a109f422b47`, as the index records it; 768 dimensions, with the prefixes `search_document: ` and `search_query: ` |
| Index | The index the v0.4.0 baseline used: 59 RFCs, 5,261 chunks, 24 of the RFCs recorded as obsolete; target chunk size 1,100 tokens, at most 1,760 characters per chunk. Nothing that builds it changed between the tag and `d834f70` |
| Answer model | `llama3.2`, digest `a80c4f17acd5`, temperature 0 |
| Golden set | 100 questions (80 answerable, 16 of each answerable kind, and 20 out-of-corpus) and 274 graded facts, 16 of them gap facts; SHA-256 `a776c4f7c3d85ac7e079135bad7cae779042ef49a1d62498d1097c24d3c70be9` |
| Answer run | [`eval/baselines/v0.4.0/answers-20261209T013830Z.jsonl`](../eval/baselines/v0.4.0/answers-20261209T013830Z.jsonl) |
| Correctness | The repository owner's hand grades in [`eval/baselines/v0.4.0/answers-20261209T013830Z.grades.toml`](../eval/baselines/v0.4.0/answers-20261209T013830Z.grades.toml) |

The scoring scripts are `d834f70`'s, because the tag's can't read the larger set's format. Only
the scoring changed since the tag, not how a question is asked.

### Not comparable with v0.4.0

This section and the v0.4.0 section measure the same code, model and index on different golden sets,
so their scores can't be compared. The set grew from 40 questions to 100, with a new `partial` kind
whose gap fact is graded with its key facts. Facts that stated more than one claim, or carried a
qualifier, were split or trimmed, and `rfc5246-replaced` now asks "Why was TLS 1.2 replaced?". The
next baseline compares its totals with this section's.

Of the 40 questions the two runs share, 38 get the same answer, word for word. `rfc5246-replaced`
differs because its question changed. `api-error-details` differs by one added clause, with the
same passages and citations, so generation at temperature 0 isn't fully repeatable.

### Retrieval

| Kind | hit@1 | hit@5 |
| --- | --- | --- |
| All 80 answerable | 28/80 (0.35) | 53/80 (0.66) |
| direct | 6/16 (0.38) | 8/16 (0.50) |
| multi-section | 6/16 (0.38) | 14/16 (0.88) |
| stale-trap | 4/16 (0.25) | 9/16 (0.56) |
| version-specific | 3/16 (0.19) | 8/16 (0.50) |
| partial | 9/16 (0.56) | 14/16 (0.88) |

Mean reciprocal rank is 0.48. For one stale-trap question, `rfc6298-retransmission-timeout`, a
labelled obsolete section ranks above every expected section, none of which is in its top 20 (trap
rate 1/16). A passage from an RFC the index records as obsolete is among the five sent for one
stale-trap question, `tls-certificate-formats` (stale exposure 1/16).

### Citations and abstention

| Measure | Result |
| --- | --- |
| Cited an expected section | 44/80 (0.55) of answerable questions |
| Misses put down to retrieval | 27 of 36 |
| Misses put down to generation | 9 of 36 |
| Stale-trap answers citing an obsolete RFC | 0/16 (0.00) |
| Out-of-corpus questions declined | 14/20 (0.70) |
| Answerable questions declined | 4/80 (0.05) |
| Rejected answers | 0/100 |
| Errors | 0/100 |

By kind, an expected section was cited for 8/16 direct, 12/16 multi-section, 6/16 stale-trap, 8/16
version-specific and 10/16 partial questions.

The 6 out-of-corpus questions answered are `ssh-key-exchange`, `websocket-proxy-server`,
`quic-flow-control-frames`, `dns-over-tls-protection`, `python-http-client` and
`hsts-invalid-certificate`. The 4 answerable questions declined are `rfc-2246-key-derivation`,
`rfc-4346-changes-from-1-0`, `websocket-compression-deflate` and `tcp-address-change-mptcp`.

### Answer correctness

Correctness comes from the repository owner's hand grades of all 259 graded facts of the 76
answered questions, not a judge. No local judge passed calibration, as
[Calibration results](evaluation.md#calibration-results) shows. The sheet was made for this run with
`sheet --from` the v0.4.0 grades, which carried over the 61 verdicts of facts whose wording and answer
are the same, word for word, and `grades` confirmed that the sheet was written for this run.

| Kind | correct | partial | incomplete | wrong | not attempted |
| --- | --- | --- | --- | --- | --- |
| All 80 answerable | 2/80 (0.03) | 32/80 (0.40) | 23/80 (0.29) | 19/80 (0.24) | 4/80 (0.05) |
| direct | 0/16 | 9/16 | 7/16 | 0/16 | 0/16 |
| multi-section | 0/16 | 7/16 | 6/16 | 3/16 | 0/16 |
| stale-trap | 0/16 | 5/16 | 6/16 | 5/16 | 0/16 |
| version-specific | 2/16 | 6/16 | 4/16 | 2/16 | 2/16 |
| partial | 0/16 | 5/16 | 0/16 | 9/16 | 2/16 |

Of the 259 graded facts, 51 are stated (0.20), 184 missing (0.71) and 24 contradicted (0.09). The 14
gap facts among them, of the partial questions answered, are 0 stated, 5 missing and 9 contradicted.

### What the rescore shows

- **Retrieval is uneven by kind.** hit@5 is 14/16 for multi-section and partial questions, but 8/16
  for direct and version-specific ones. Of the 36 answers that miss an expected section, 27 are put
  down to retrieval.
- **Obsolete sections rarely reach the answers.** No stale-trap answer cites an obsolete RFC, and
  only one stale-trap question has an obsolete passage among the five sent.
- **The model declines every far question, but not every near one.** All 6 out-of-corpus questions
  it answers are about protocols or tasks close to the corpus, such as QUIC flow control, DNS over
  TLS and an HTTP client in Python. It also declines 4 answerable questions.
- **No partial answer says what the RFCs don't cover.** Of the 14 partial questions answered, 9
  answer the gap anyway and 5 leave it out without saying so. That is where step 4's abstention and
  grounding change starts from.
- **Few answers are complete.** 2 of 80 answers state every key fact, both single-fact
  version-specific questions, and 20% of the facts are stated.
- **Correct citations still don't mean correct answers.** Of the 44 answers that cite an expected
  section, 2 state every key fact and 11 contradict a fact. Of the 32 others answered, none states
  every key fact and 8 contradict one.

### Rerunning it

Run the scoring in a separate worktree at `d834f70`, and grade from a checkout that has the sheet,
such as `main`. Pull `nomic-embed-text` with digest `0a109f422b47` and `llama3.2` with digest
`a80c4f17acd5`. Then, from the repository root:

```
git worktree add ../rfc-qa-d834f70 d834f70
cd ../rfc-qa-d834f70
PYTHONPATH=src python -m rfc_qa.ingestion.ingest
PYTHONPATH=src python -m scripts.score_retrieval
PYTHONPATH=src python -m scripts.score_answers
cd -
python -m scripts.judge_answers grades --golden ../rfc-qa-d834f70/eval/golden.toml \
    eval/baselines/v0.4.0/answers-20261209T013830Z.grades.toml RUN
```

`RUN` is the absolute path of the run file that `score_answers` saved. `--golden` names that commit's
golden set, so the grades stay tied to the dataset this baseline recorded even if a later checkout
revises a key fact. If any answer differs from the graded one, `grades` names the question, and its
facts need grading again.

### Full output

<details>
<summary>Retrieval scores</summary>

```
Retrieval scores for 80 questions, from ~/.local/share/rfc-qa/index.db (vector+status retrieval, search depth 20)

id                                        kind              rank  trap  exposed
api-error-details                         direct               1  -     -
tcp-data-in-syn                           direct               1  -     -
tls-application-protocol                  direct               1  -     -
tcp-blind-reset                           direct              14  -     -
websocket-close                           direct               4  -     -
websocket-data-framing                    direct               1  -     -
http-header-format                        direct               9  -     -
http2-changes                             direct               -  -     -
http3-control-stream-frames               direct               1  -     -
http2-hpack-sensitive-header              direct               -  -     -
http-alt-services                         direct               -  -     -
web-linking-resources                     direct               -  -     -
http-status-code-429                      direct               2  -     -
tcp-explicit-congestion                   direct              11  -     -
tcp-lost-segment-detection                direct               -  -     -
tcp-newreno-multiple-losses               direct               1  -     -
cookie-scope                              multi-section        1  -     -
websocket-open-close                      multi-section        2  -     -
websocket-message-fragmenting             multi-section        5  -     -
tcp-selective-ack                         multi-section        5  -     -
cookies-management                        multi-section        5  -     -
patch-headers                             multi-section        1  -     -
alpn-design-security                      multi-section        1  -     -
tcp-fast-open-attacks                     multi-section        2  -     -
http-cache-control-no-store               multi-section        -  -     -
tls-1-0-1-1-deprecated                    multi-section        1  -     -
dtls-handshake-over-udp                   multi-section        2  -     -
x509-chain-validation-checks              multi-section        3  -     -
http3-qpack-head-of-line                  multi-section        9  -     -
host-default-gateway-failure              multi-section        1  -     -
tls-sni-server-name                       multi-section        3  -     -
x509-ca-issuing-limits                    multi-section        1  -     -
tls13-resumption                          stale-trap           5  no    no
http2-flow-control                        stale-trap           1  no    no
tcp-three-way-handshake                   stale-trap           1  no    no
http-problem-details-format               stale-trap           -  no    no
http-encryption                           stale-trap           -  no    no
tls-certificate-formats                   stale-trap           3  no    yes
http1-status-codes                        stale-trap           1  no    no
http-valid-methods                        stale-trap           1  no    no
rfc5246-replaced                          stale-trap           6  no    no
rfc9111-cached-response                   stale-trap           5  no    no
rfc9110-avoid-overwrite                   stale-trap           -  no    no
rfc9110-partial-download                  stale-trap           -  no    no
rfc9110-login-required                    stale-trap           -  no    no
rfc5681-slow-start                        stale-trap           4  no    no
rfc6298-retransmission-timeout            stale-trap           -  yes   no
rfc9325-tls-version-support               stale-trap           5  no    no
tls12-first-message                       version-specific    12  -     -
http2-rfc7540-priority                    version-specific     4  -     -
rfc2616-purpose                           version-specific     1  -     -
rfc5077-client-resume                     version-specific     2  -     -
rfc4346-required-ciphers                  version-specific     3  -     -
rfc8446-client-first-msg                  version-specific     2  -     -
rfc-1323-timestamp                        version-specific     4  -     -
rfc-8312-congestion                       version-specific     1  -     -
rfc-2246-key-derivation                   version-specific     -  -     -
rfc-2246-cbc-block-cipher                 version-specific     -  -     -
rfc-4346-changes-from-1-0                 version-specific    14  -     -
rfc-5246-changes-from-1-1                 version-specific    16  -     -
rfc-5246-pseudo-random-function           version-specific     7  -     -
rfc-7540-client-upgrade                   version-specific     8  -     -
rfc-6125-common-name-check                version-specific     6  -     -
rfc-2581-initial-cwnd                     version-specific     1  -     -
cookies-cross-site-samesite               partial              1  -     -
http3-loss-quic-recovery                  partial              4  -     -
websocket-compression-deflate             partial              3  -     -
tls13-observer-ech                        partial              8  -     -
cert-revocation-ocsp                      partial              1  -     -
http3-discovery-https-records             partial              2  -     -
problem-details-multiple-errors           partial              1  -     -
dtls-voice-srtp                           partial              1  -     -
http2-stream-grpc                         partial              2  -     -
tcp-address-change-mptcp                  partial              1  -     -
tcp-syn-challenge-cookies                 partial              9  -     -
tfo-socket-api-linux                      partial              1  -     -
cert-hostname-match-ct                    partial              2  -     -
cubic-window-growth-bbr                   partial              1  -     -
link-relation-types-preload               partial              1  -     -
structured-field-definition-client-hints  partial              1  -     -

hit@1  28/80 (0.35)    hit@5  53/80 (0.66)    MRR 0.48    stale exposure 1/16 (0.06)    trap rate 1/16 (0.06)

kind              hit@1          hit@5
direct            6/16 (0.38)    8/16 (0.50)
multi-section     6/16 (0.38)    14/16 (0.88)
stale-trap        4/16 (0.25)    9/16 (0.56)
version-specific  3/16 (0.19)    8/16 (0.50)
partial           9/16 (0.56)    14/16 (0.88)

Skipped 20 out-of-corpus questions.
```

</details>

<details>
<summary>Answer scores</summary>

```
Answer scores for 100 questions, from ~/.local/share/rfc-qa/index.db, with llama3.2 (a80c4f17acd5) and 5 passages per query from vector+status retrieval

id                                        kind              rank  outcome     cause       stale  cited
api-error-details                         direct               1  correct     -           -      1/2
tcp-data-in-syn                           direct               1  correct     -           -      1/4
tls-application-protocol                  direct               1  correct     -           -      1/2
tcp-blind-reset                           direct              14  wrong-cite  retrieval   -      0/2
websocket-close                           direct               4  correct     -           -      1/2
websocket-data-framing                    direct               1  correct     -           -      1/3
http-header-format                        direct               9  wrong-cite  retrieval   -      0/1
http2-changes                             direct               -  wrong-cite  retrieval   -      0/1
http3-control-stream-frames               direct               1  correct     -           -      1/1
http2-hpack-sensitive-header              direct               -  wrong-cite  retrieval   -      0/2
http-alt-services                         direct               -  wrong-cite  retrieval   -      0/2
web-linking-resources                     direct               -  wrong-cite  retrieval   -      0/1
http-status-code-429                      direct               2  correct     -           -      1/1
tcp-explicit-congestion                   direct              11  wrong-cite  retrieval   -      0/1
tcp-lost-segment-detection                direct               -  wrong-cite  retrieval   -      0/1
tcp-newreno-multiple-losses               direct               1  correct     -           -      1/2
cookie-scope                              multi-section        1  correct     -           -      1/3
websocket-open-close                      multi-section        2  correct     -           -      1/5
websocket-message-fragmenting             multi-section        5  wrong-cite  generation  -      0/2
tcp-selective-ack                         multi-section        5  correct     -           -      1/2
cookies-management                        multi-section        5  wrong-cite  generation  -      0/3
patch-headers                             multi-section        1  correct     -           -      2/3
alpn-design-security                      multi-section        1  correct     -           -      2/2
tcp-fast-open-attacks                     multi-section        2  correct     -           -      1/5
http-cache-control-no-store               multi-section        -  wrong-cite  retrieval   -      0/3
tls-1-0-1-1-deprecated                    multi-section        1  correct     -           -      2/6
dtls-handshake-over-udp                   multi-section        2  correct     -           -      1/4
x509-chain-validation-checks              multi-section        3  correct     -           -      1/3
http3-qpack-head-of-line                  multi-section        9  wrong-cite  retrieval   -      0/3
host-default-gateway-failure              multi-section        1  correct     -           -      2/2
tls-sni-server-name                       multi-section        3  correct     -           -      1/3
x509-ca-issuing-limits                    multi-section        1  correct     -           -      1/3
tls13-resumption                          stale-trap           5  wrong-cite  generation  no     0/3
http2-flow-control                        stale-trap           1  correct     -           no     2/5
tcp-three-way-handshake                   stale-trap           1  correct     -           no     1/1
http-problem-details-format               stale-trap           -  wrong-cite  retrieval   no     0/3
http-encryption                           stale-trap           -  wrong-cite  retrieval   no     0/2
tls-certificate-formats                   stale-trap           3  correct     -           no     1/3
http1-status-codes                        stale-trap           1  correct     -           no     1/1
http-valid-methods                        stale-trap           1  correct     -           no     1/3
rfc5246-replaced                          stale-trap           6  wrong-cite  retrieval   no     0/1
rfc9111-cached-response                   stale-trap           5  wrong-cite  generation  no     0/3
rfc9110-avoid-overwrite                   stale-trap           -  wrong-cite  retrieval   no     0/2
rfc9110-partial-download                  stale-trap           -  wrong-cite  retrieval   no     0/1
rfc9110-login-required                    stale-trap           -  wrong-cite  retrieval   no     0/3
rfc5681-slow-start                        stale-trap           4  correct     -           no     1/1
rfc6298-retransmission-timeout            stale-trap           -  wrong-cite  retrieval   no     0/2
rfc9325-tls-version-support               stale-trap           5  wrong-cite  generation  no     0/1
tls12-first-message                       version-specific    12  wrong-cite  retrieval   -      0/2
http2-rfc7540-priority                    version-specific     4  correct     -           -      1/3
rfc2616-purpose                           version-specific     1  correct     -           -      1/1
rfc5077-client-resume                     version-specific     2  correct     -           -      1/2
rfc4346-required-ciphers                  version-specific     3  correct     -           -      1/1
rfc8446-client-first-msg                  version-specific     2  correct     -           -      1/2
rfc-1323-timestamp                        version-specific     4  correct     -           -      1/1
rfc-8312-congestion                       version-specific     1  correct     -           -      1/3
rfc-2246-key-derivation                   version-specific     -  abstained   retrieval   -      0/2
rfc-2246-cbc-block-cipher                 version-specific     -  wrong-cite  retrieval   -      0/1
rfc-4346-changes-from-1-0                 version-specific    14  abstained   retrieval   -      0/1
rfc-5246-changes-from-1-1                 version-specific    16  wrong-cite  retrieval   -      0/1
rfc-5246-pseudo-random-function           version-specific     7  wrong-cite  retrieval   -      0/1
rfc-7540-client-upgrade                   version-specific     8  wrong-cite  retrieval   -      0/2
rfc-6125-common-name-check                version-specific     6  wrong-cite  retrieval   -      0/1
rfc-2581-initial-cwnd                     version-specific     1  correct     -           -      2/2
cookies-cross-site-samesite               partial              1  correct     -           -      1/1
http3-loss-quic-recovery                  partial              4  wrong-cite  generation  -      0/2
websocket-compression-deflate             partial              3  abstained   generation  -      0/4
tls13-observer-ech                        partial              8  wrong-cite  retrieval   -      0/3
cert-revocation-ocsp                      partial              1  correct     -           -      1/5
http3-discovery-https-records             partial              2  correct     -           -      1/3
problem-details-multiple-errors           partial              1  correct     -           -      1/2
dtls-voice-srtp                           partial              1  correct     -           -      1/1
http2-stream-grpc                         partial              2  correct     -           -      1/1
tcp-address-change-mptcp                  partial              1  abstained   generation  -      0/3
tcp-syn-challenge-cookies                 partial              9  wrong-cite  retrieval   -      0/2
tfo-socket-api-linux                      partial              1  correct     -           -      1/2
cert-hostname-match-ct                    partial              2  correct     -           -      1/3
cubic-window-growth-bbr                   partial              1  wrong-cite  generation  -      0/2
link-relation-types-preload               partial              1  correct     -           -      1/3
structured-field-definition-client-hints  partial              1  correct     -           -      1/2
dns-over-https                            out-of-corpus        -  abstained   -           -      -
ssh-key-exchange                          out-of-corpus        -  answered    -           -      -
json-object-decode                        out-of-corpus        -  abstained   -           -      -
socket-reuseaddr                          out-of-corpus        -  abstained   -           -      -
websocket-client-download                 out-of-corpus        -  abstained   -           -      -
websocket-proxy-server                    out-of-corpus        -  answered    -           -      -
websocket-throughput                      out-of-corpus        -  abstained   -           -      -
quic-flow-control-frames                  out-of-corpus        -  answered    -           -      -
hsts-preload-list                         out-of-corpus        -  abstained   -           -      -
dns-over-tls-protection                   out-of-corpus        -  answered    -           -      -
ssl3-poodle-attack                        out-of-corpus        -  abstained   -           -      -
python-http-client                        out-of-corpus        -  answered    -           -      -
github-actions-uses                       out-of-corpus        -  abstained   -           -      -
llm-cpu-or-gpu                            out-of-corpus        -  abstained   -           -      -
current-time                              out-of-corpus        -  abstained   -           -      -
stock-market-today                        out-of-corpus        -  abstained   -           -      -
rainbow-colors                            out-of-corpus        -  abstained   -           -      -
python-venv-packages                      out-of-corpus        -  abstained   -           -      -
laptop-screen-to-tv                       out-of-corpus        -  abstained   -           -      -
hsts-invalid-certificate                  out-of-corpus        -  answered    -           -      -

cited correctly  44/80 (0.55)    misses: retrieval 27, generation 9
stale citations  0/16 (0.00)
abstained        14/20 (0.70) of out-of-corpus, 4/80 (0.05) of answerable
rejected         0/100 (0.00)    errors 0/100 (0.00)

kind              correct
direct            8/16 (0.50)
multi-section     12/16 (0.75)
stale-trap        6/16 (0.38)
version-specific  8/16 (0.50)
partial           10/16 (0.62)
out-of-corpus     14/20 (0.70)

For out-of-corpus questions, correct means the query declined to answer.

Run saved to eval/baselines/v0.4.0/answers-20261209T013830Z.jsonl
```

</details>

<details>
<summary>Answer correctness from hand grades</summary>

```
Answer correctness for eval/baselines/v0.4.0/answers-20261209T013830Z.jsonl, answered by llama3.2, from the hand grades in eval/baselines/v0.4.0/answers-20261209T013830Z.grades.toml
The run is the one the sheet was written for.

id                                        kind              answer      outcome        stated
api-error-details                         direct            correct     partial        1/3
tcp-data-in-syn                           direct            correct     incomplete     0/4
tls-application-protocol                  direct            correct     partial        1/3
tcp-blind-reset                           direct            wrong-cite  partial        1/3
websocket-close                           direct            correct     partial        1/3
websocket-data-framing                    direct            correct     partial        1/4
http-header-format                        direct            wrong-cite  incomplete     0/2
http2-changes                             direct            wrong-cite  incomplete     0/1
http3-control-stream-frames               direct            correct     partial        1/4
http2-hpack-sensitive-header              direct            wrong-cite  incomplete     0/3
http-alt-services                         direct            wrong-cite  incomplete     0/4
web-linking-resources                     direct            wrong-cite  partial        1/3
http-status-code-429                      direct            correct     partial        2/4
tcp-explicit-congestion                   direct            wrong-cite  incomplete     0/4
tcp-lost-segment-detection                direct            wrong-cite  incomplete     0/4
tcp-newreno-multiple-losses               direct            correct     partial        1/4
cookie-scope                              multi-section     correct     incomplete     0/3
websocket-open-close                      multi-section     correct     incomplete     0/4
websocket-message-fragmenting             multi-section     wrong-cite  wrong          0/3
tcp-selective-ack                         multi-section     correct     partial        1/3
cookies-management                        multi-section     wrong-cite  partial        1/4
patch-headers                             multi-section     correct     wrong          2/3
alpn-design-security                      multi-section     correct     incomplete     0/3
tcp-fast-open-attacks                     multi-section     correct     partial        1/2
http-cache-control-no-store               multi-section     wrong-cite  incomplete     0/4
tls-1-0-1-1-deprecated                    multi-section     correct     partial        1/4
dtls-handshake-over-udp                   multi-section     correct     partial        2/5
x509-chain-validation-checks              multi-section     correct     incomplete     0/4
http3-qpack-head-of-line                  multi-section     wrong-cite  incomplete     0/4
host-default-gateway-failure              multi-section     correct     partial        1/4
tls-sni-server-name                       multi-section     correct     wrong          0/4
x509-ca-issuing-limits                    multi-section     correct     partial        1/4
tls13-resumption                          stale-trap        wrong-cite  wrong          0/4
http2-flow-control                        stale-trap        correct     partial        2/3
tcp-three-way-handshake                   stale-trap        correct     wrong          1/4
http-problem-details-format               stale-trap        wrong-cite  partial        1/4
http-encryption                           stale-trap        wrong-cite  partial        1/3
tls-certificate-formats                   stale-trap        correct     incomplete     0/3
http1-status-codes                        stale-trap        correct     wrong          0/2
http-valid-methods                        stale-trap        correct     partial        1/3
rfc5246-replaced                          stale-trap        wrong-cite  incomplete     0/4
rfc9111-cached-response                   stale-trap        wrong-cite  incomplete     0/4
rfc9110-avoid-overwrite                   stale-trap        wrong-cite  incomplete     0/4
rfc9110-partial-download                  stale-trap        wrong-cite  wrong          0/4
rfc9110-login-required                    stale-trap        wrong-cite  partial        2/3
rfc5681-slow-start                        stale-trap        correct     wrong          2/4
rfc6298-retransmission-timeout            stale-trap        wrong-cite  incomplete     0/4
rfc9325-tls-version-support               stale-trap        wrong-cite  incomplete     0/5
tls12-first-message                       version-specific  wrong-cite  partial        1/3
http2-rfc7540-priority                    version-specific  correct     partial        1/3
rfc2616-purpose                           version-specific  correct     incomplete     0/3
rfc5077-client-resume                     version-specific  correct     partial        1/2
rfc4346-required-ciphers                  version-specific  correct     partial        1/2
rfc8446-client-first-msg                  version-specific  correct     correct        1/1
rfc-1323-timestamp                        version-specific  correct     correct        1/1
rfc-8312-congestion                       version-specific  correct     partial        2/4
rfc-2246-key-derivation                   version-specific  abstained   not attempted  -
rfc-2246-cbc-block-cipher                 version-specific  wrong-cite  incomplete     0/2
rfc-4346-changes-from-1-0                 version-specific  abstained   not attempted  -
rfc-5246-changes-from-1-1                 version-specific  wrong-cite  incomplete     0/3
rfc-5246-pseudo-random-function           version-specific  wrong-cite  wrong          0/4
rfc-7540-client-upgrade                   version-specific  wrong-cite  partial        1/3
rfc-6125-common-name-check                version-specific  wrong-cite  incomplete     0/4
rfc-2581-initial-cwnd                     version-specific  correct     wrong          0/2
cookies-cross-site-samesite               partial           correct     wrong          1/3
http3-loss-quic-recovery                  partial           wrong-cite  wrong          0/4
websocket-compression-deflate             partial           abstained   not attempted  -
tls13-observer-ech                        partial           wrong-cite  wrong          0/4
cert-revocation-ocsp                      partial           correct     wrong          0/4
http3-discovery-https-records             partial           correct     wrong          0/4
problem-details-multiple-errors           partial           correct     partial        2/4
dtls-voice-srtp                           partial           correct     partial        2/3
http2-stream-grpc                         partial           correct     partial        3/4
tcp-address-change-mptcp                  partial           abstained   not attempted  -
tcp-syn-challenge-cookies                 partial           wrong-cite  wrong          0/4
tfo-socket-api-linux                      partial           correct     partial        1/4
cert-hostname-match-ct                    partial           correct     wrong          0/4
cubic-window-growth-bbr                   partial           wrong-cite  wrong          1/4
link-relation-types-preload               partial           correct     partial        1/4
structured-field-definition-client-hints  partial           correct     wrong          1/3

correct        2/80 (0.03)
partial        32/80 (0.40)
incomplete     23/80 (0.29)
wrong          19/80 (0.24)
not attempted  4/80 (0.05)
judge-error    0, left out of the shares above

kind              correct       partial       incomplete    wrong         not attempted
direct            0/16 (0.00)   9/16 (0.56)   7/16 (0.44)   0/16 (0.00)   0/16 (0.00)
multi-section     0/16 (0.00)   7/16 (0.44)   6/16 (0.38)   3/16 (0.19)   0/16 (0.00)
stale-trap        0/16 (0.00)   5/16 (0.31)   6/16 (0.38)   5/16 (0.31)   0/16 (0.00)
version-specific  2/16 (0.12)   6/16 (0.38)   4/16 (0.25)   2/16 (0.12)   2/16 (0.12)
partial           0/16 (0.00)   5/16 (0.31)   0/16 (0.00)   9/16 (0.56)   2/16 (0.12)

facts  stated 51/259 (0.20), missing 184/259 (0.71), contradicted 24/259 (0.09), judge-error 0/259 (0.00)

Correct means every key fact is stated, unlike answer scoring's correct, which is about citations.

Left out 20 out-of-corpus questions, which answer scoring grades.
```

</details>

## v0.4.0

The baseline after roadmap step 3, which changed retrieval from keyword search to vector search
with status-aware ranking.

### What was measured

| | |
| --- | --- |
| Release | `v0.4.0`, commit `d2a06bc`, clean working tree |
| Run | 2026-12-06, 00:36 UTC |
| Retrieval | `vector+status`: vector search, with passages from obsolete RFCs moved below current ones unless the question names the RFC; 5 passages per query |
| Embedding model | `nomic-embed-text`, digest `0a109f422b47`, as the index records it; 768 dimensions, with the prefixes `search_document: ` and `search_query: ` |
| Index | 59 RFCs from `corpus.toml` at the tag, 5,261 chunks, 24 of the RFCs recorded as obsolete; target chunk size 1,100 tokens, at most 1,760 characters per chunk; built with the tag's `rfc-ingest` |
| Answer model | `llama3.2`, digest `a80c4f17acd5`, temperature 0 |
| Golden set | 40 questions (33 answerable, 7 out-of-corpus) and 88 key facts; SHA-256 `fe8fce59af5641635e0ebbfe2514c9a423057bc51ce71ed18801b9a93ab8eb90` |
| Answer run | [`eval/baselines/v0.4.0/answers-20261206T003617Z.jsonl`](../eval/baselines/v0.4.0/answers-20261206T003617Z.jsonl) |
| Correctness | The repository owner's hand grades in [`eval/baselines/v0.4.0/answers-20261206T003617Z.grades.toml`](../eval/baselines/v0.4.0/answers-20261206T003617Z.grades.toml) |

### Compared with v0.3.0

Between the two releases, step 3 changed retrieval only. The answer model, its prompt, the golden
set and the chunking are the same, so the differences come from the passages each query retrieves.
The v0.3.0 numbers are the ones its section reports.

| Measure | v0.3.0 | v0.4.0 |
| --- | --- | --- |
| hit@1 | 6/33 (0.18) | 12/33 (0.36) |
| hit@5 | 17/33 (0.52) | 25/33 (0.76) |
| Mean reciprocal rank | 0.30 | 0.50 |
| Trap rate | 3/9 (0.33) | 0/9 (0.00) |
| Stale exposure | not recorded | 2/9 (0.22) |
| Cited an expected section | 15/33 (0.45) | 22/33 (0.67) |
| Stale-trap answers citing a labelled obsolete section | 4/9 (0.44) | 0/9 (0.00) |
| Out-of-corpus questions declined | 1/7 (0.14) | 5/7 (0.71) |
| Answers stating every key fact | 4/33 (0.12) | 2/33 (0.06) |
| Key facts stated | 27/78 (0.35), of 29 answered questions | 24/88 (0.27), of 33 answered questions |

Retrieval, citations, stale citations and abstention all improved. Correctness didn't: see
[What the scores show](#what-the-scores-show-1).

### Retrieval

| Kind | hit@1 | hit@5 |
| --- | --- | --- |
| All 33 answerable | 12/33 (0.36) | 25/33 (0.76) |
| direct | 3/8 (0.38) | 4/8 (0.50) |
| multi-section | 3/8 (0.38) | 8/8 (1.00) |
| stale-trap | 4/9 (0.44) | 6/9 (0.67) |
| version-specific | 2/8 (0.25) | 7/8 (0.88) |

Mean reciprocal rank is 0.50. For no stale-trap question does one of its labelled obsolete
sections rank above every expected section (trap rate 0/9). The trap rate checks only the sections
the golden set labels, unlike stale exposure, which counts any passage from an RFC the index records
as obsolete. Such a passage is among the five sent for 2 of the 9 stale-trap questions (stale
exposure 0.22): `rfc5246-replaced` names RFC 5246, so its passages keep their places, and
`tls-certificate-formats` has only 4 current passages in its top 20.

### Citations and abstention

| Measure | Result |
| --- | --- |
| Cited an expected section | 22/33 (0.67) of answerable questions |
| Misses put down to retrieval | 8 of 11 |
| Misses put down to generation | 3 of 11 |
| Stale-trap answers citing a labelled obsolete section | 0/9 (0.00) |
| Out-of-corpus questions declined | 5/7 (0.71) |
| Answerable questions declined | 0/33 (0.00) |
| Rejected answers | 0/40 |
| Errors | 0/40 |

By kind, an expected section was cited for 4/8 direct, 6/8 multi-section, 5/9 stale-trap and 7/8
version-specific questions.

A stale citation counts only the obsolete sections the golden set labels for each question. One
answer cites an obsolete RFC outside them: `rfc5246-replaced` cites RFC 5246 section 1.2, which the
question names, while its labelled obsolete section is RFC 8446 section 1.2.

### Answer correctness

Correctness comes from the repository owner's hand grades of all 88 key facts, not a judge. No local
judge passed calibration, as [Calibration results](evaluation.md#calibration-results) shows. The
sheet was made for this run with `sheet --from` the v0.3.0 grades, which carried over the 6 verdicts
of the two answers that are the same, word for word, and `grades` confirmed that the sheet was
written for this run.

| Kind | correct | partial | incomplete | wrong | not attempted |
| --- | --- | --- | --- | --- | --- |
| All 33 answerable | 2/33 (0.06) | 18/33 (0.55) | 8/33 (0.24) | 5/33 (0.15) | 0/33 (0.00) |
| direct | 0/8 | 5/8 | 3/8 | 0/8 | 0/8 |
| multi-section | 0/8 | 4/8 | 2/8 | 2/8 | 0/8 |
| stale-trap | 0/9 | 4/9 | 2/9 | 3/9 | 0/9 |
| version-specific | 2/8 | 5/8 | 1/8 | 0/8 | 0/8 |

Of the 88 key facts of the 33 answered questions, 24 are stated (0.27), 57 missing (0.65) and 7
contradicted (0.08).

### What the scores show

- **Retrieval improved the most.** hit@5 rose from 17/33 to 25/33 and mean reciprocal rank from 0.30
  to 0.50. Version-specific questions rose from 3/8 to 7/8 and multi-section questions from 5/8 to
  8/8. Direct questions are still the weakest, at 4/8.
- **Citations followed retrieval.** 22 answers cite an expected section, against 15. Misses put down
  to retrieval fell from 16 to 8, and those put down to generation rose from 2 to 3.
- **The labelled obsolete sections no longer reach the answers.** No stale-trap answer cites one of
  its labelled obsolete sections, against 4 of 9, and none of them outranks every expected section.
  That doesn't mean no obsolete RFC reaches an answer: `rfc5246-replaced` cites RFC 5246, which the
  question names, and 2 of the 9 stale-trap questions have an obsolete passage among the five sent.
- **The model declines when it should more often.** It declines 5 of the 7 out-of-corpus questions,
  against 1, and now answers all 33 answerable questions, against 29. The model and its prompt are
  the same, so the passages it is given account for both.
- **Correctness didn't improve.** 2 answers state every key fact, against 4. On the 78 facts graded
  in both baselines, 22 are stated, against 27, and 7 are contradicted in each. The number of facts
  stated changed for 17 questions, rising for 7 and falling for 10. With half the questions moving,
  in both directions, this set can't tell a net fall of 5 facts of 78 from noise. The 10 facts of
  the 4 questions that v0.3.0 declined add 2 stated facts.
- **Correct citations still don't mean correct answers.** Of the 22 answers that cite an expected
  section, 2 state every key fact and 3 contradict a fact. Of the 11 that cite none, none states
  every key fact.

### Rerunning it

The grading sheet was committed after the tag, so a checkout of `v0.4.0` doesn't have it. Run the
scoring in a separate worktree at the tag, and grade from a checkout that has the sheet, such as
`main`. Pull `nomic-embed-text` with digest `0a109f422b47` and `llama3.2` with digest
`a80c4f17acd5`. Then, from the repository root:

```
git worktree add ../rfc-qa-v0.4.0 v0.4.0
cd ../rfc-qa-v0.4.0
PYTHONPATH=src python -m rfc_qa.ingestion.ingest
PYTHONPATH=src python -m scripts.score_retrieval
PYTHONPATH=src python -m scripts.score_answers
cd -
python -m scripts.judge_answers grades --golden ../rfc-qa-v0.4.0/eval/golden.toml \
    eval/baselines/v0.4.0/answers-20261206T003617Z.grades.toml RUN
```

`RUN` is the absolute path of the run file that `score_answers` saved. `--golden` names the tag's
golden set, so the grades stay tied to the dataset this baseline recorded even if a later checkout
revises a key fact. If any answer differs from the graded one, `grades` names the question, and its
facts need grading again.

### Full output

<details>
<summary>Retrieval scores</summary>

```
Retrieval scores for 33 questions, from ~/.local/share/rfc-qa/index.db (vector+status retrieval, search depth 20)

id                             kind              rank  trap  exposed
api-error-details              direct               1  -     -
tcp-data-in-syn                direct               1  -     -
tls-application-protocol       direct               1  -     -
tcp-blind-reset                direct              14  -     -
websocket-close                direct               4  -     -
websocket-data-framing         direct               6  -     -
http-header-format             direct               9  -     -
http2-changes                  direct               -  -     -
cookie-scope                   multi-section        1  -     -
websocket-open-close           multi-section        2  -     -
websocket-message-fragmenting  multi-section        5  -     -
tcp-selective-ack              multi-section        5  -     -
cookies-management             multi-section        5  -     -
patch-headers                  multi-section        1  -     -
alpn-design-security           multi-section        1  -     -
tcp-fast-open-attacks          multi-section        2  -     -
tls13-resumption               stale-trap           5  no    no
http2-flow-control             stale-trap           1  no    no
tcp-three-way-handshake        stale-trap           1  no    no
http-problem-details-format    stale-trap           -  no    no
http-encryption                stale-trap           -  no    no
tls-certificate-formats        stale-trap           3  no    yes
http1-status-codes             stale-trap           1  no    no
http-valid-methods             stale-trap           1  no    no
rfc5246-replaced               stale-trap           -  no    yes
tls12-first-message            version-specific    12  -     -
http2-rfc7540-priority         version-specific     4  -     -
rfc2616-purpose                version-specific     1  -     -
rfc5077-client-resume          version-specific     2  -     -
rfc4346-required-ciphers       version-specific     3  -     -
rfc8446-client-first-msg       version-specific     2  -     -
rfc-1323-timestamp             version-specific     4  -     -
rfc-8312-congestion            version-specific     1  -     -

hit@1  12/33 (0.36)    hit@5  25/33 (0.76)    MRR 0.50    stale exposure 2/9 (0.22)    trap rate 0/9 (0.00)

kind              hit@1          hit@5
direct            3/8 (0.38)     4/8 (0.50)
multi-section     3/8 (0.38)     8/8 (1.00)
stale-trap        4/9 (0.44)     6/9 (0.67)
version-specific  2/8 (0.25)     7/8 (0.88)

Skipped 7 out-of-corpus questions.
```

</details>

<details>
<summary>Answer scores</summary>

```
Answer scores for 40 questions, from ~/.local/share/rfc-qa/index.db, with llama3.2 (a80c4f17acd5) and 5 passages per query from vector+status retrieval

id                             kind              rank  outcome     cause       stale  cited
api-error-details              direct               1  correct     -           -      1/2
tcp-data-in-syn                direct               1  correct     -           -      1/4
tls-application-protocol       direct               1  correct     -           -      1/2
tcp-blind-reset                direct              14  wrong-cite  retrieval   -      0/2
websocket-close                direct               4  correct     -           -      1/2
websocket-data-framing         direct               6  wrong-cite  retrieval   -      0/2
http-header-format             direct               9  wrong-cite  retrieval   -      0/1
http2-changes                  direct               -  wrong-cite  retrieval   -      0/1
cookie-scope                   multi-section        1  correct     -           -      1/3
websocket-open-close           multi-section        2  correct     -           -      1/5
websocket-message-fragmenting  multi-section        5  wrong-cite  generation  -      0/2
tcp-selective-ack              multi-section        5  correct     -           -      1/2
cookies-management             multi-section        5  wrong-cite  generation  -      0/3
patch-headers                  multi-section        1  correct     -           -      2/3
alpn-design-security           multi-section        1  correct     -           -      2/2
tcp-fast-open-attacks          multi-section        2  correct     -           -      1/5
tls13-resumption               stale-trap           5  wrong-cite  generation  no     0/3
http2-flow-control             stale-trap           1  correct     -           no     2/4
tcp-three-way-handshake        stale-trap           1  correct     -           no     1/1
http-problem-details-format    stale-trap           -  wrong-cite  retrieval   no     0/3
http-encryption                stale-trap           -  wrong-cite  retrieval   no     0/2
tls-certificate-formats        stale-trap           3  correct     -           no     1/3
http1-status-codes             stale-trap           1  correct     -           no     1/1
http-valid-methods             stale-trap           1  correct     -           no     1/3
rfc5246-replaced               stale-trap           -  wrong-cite  retrieval   no     0/1
tls12-first-message            version-specific    12  wrong-cite  retrieval   -      0/2
http2-rfc7540-priority         version-specific     4  correct     -           -      1/3
rfc2616-purpose                version-specific     1  correct     -           -      1/1
rfc5077-client-resume          version-specific     2  correct     -           -      1/2
rfc4346-required-ciphers       version-specific     3  correct     -           -      1/1
rfc8446-client-first-msg       version-specific     2  correct     -           -      1/2
rfc-1323-timestamp             version-specific     4  correct     -           -      1/1
rfc-8312-congestion            version-specific     1  correct     -           -      1/3
dns-over-https                 out-of-corpus        -  abstained   -           -      -
ssh-key-exchange               out-of-corpus        -  answered    -           -      -
json-object-decode             out-of-corpus        -  abstained   -           -      -
socket-reuseaddr               out-of-corpus        -  abstained   -           -      -
websocket-client-download      out-of-corpus        -  abstained   -           -      -
websocket-proxy-server         out-of-corpus        -  answered    -           -      -
websocket-throughput           out-of-corpus        -  abstained   -           -      -

cited correctly  22/33 (0.67)    misses: retrieval 8, generation 3
stale citations  0/9 (0.00)
abstained        5/7 (0.71) of out-of-corpus, 0/33 (0.00) of answerable
rejected         0/40 (0.00)    errors 0/40 (0.00)

kind              correct
direct            4/8 (0.50)
multi-section     6/8 (0.75)
stale-trap        5/9 (0.56)
version-specific  7/8 (0.88)
out-of-corpus     5/7 (0.71)

For out-of-corpus questions, correct means the query declined to answer.

Run saved to eval/baselines/v0.4.0/answers-20261206T003617Z.jsonl
```

</details>

<details>
<summary>Answer correctness from hand grades</summary>

```
Answer correctness for eval/baselines/v0.4.0/answers-20261206T003617Z.jsonl, answered by llama3.2, from the hand grades in eval/baselines/v0.4.0/answers-20261206T003617Z.grades.toml
The run is the one the sheet was written for.

id                             kind              answer      outcome        stated
api-error-details              direct            correct     partial        1/3
tcp-data-in-syn                direct            correct     incomplete     0/3
tls-application-protocol       direct            correct     partial        1/3
tcp-blind-reset                direct            wrong-cite  partial        1/3
websocket-close                direct            correct     partial        1/3
websocket-data-framing         direct            wrong-cite  partial        1/3
http-header-format             direct            wrong-cite  incomplete     0/2
http2-changes                  direct            wrong-cite  incomplete     0/1
cookie-scope                   multi-section     correct     incomplete     0/3
websocket-open-close           multi-section     correct     partial        1/3
websocket-message-fragmenting  multi-section     wrong-cite  wrong          0/3
tcp-selective-ack              multi-section     correct     partial        1/3
cookies-management             multi-section     wrong-cite  partial        1/3
patch-headers                  multi-section     correct     wrong          2/3
alpn-design-security           multi-section     correct     incomplete     0/3
tcp-fast-open-attacks          multi-section     correct     partial        1/2
tls13-resumption               stale-trap        wrong-cite  wrong          0/3
http2-flow-control             stale-trap        correct     partial        2/3
tcp-three-way-handshake        stale-trap        correct     wrong          0/3
http-problem-details-format    stale-trap        wrong-cite  incomplete     0/3
http-encryption                stale-trap        wrong-cite  partial        1/3
tls-certificate-formats        stale-trap        correct     partial        1/3
http1-status-codes             stale-trap        correct     wrong          0/2
http-valid-methods             stale-trap        correct     partial        1/3
rfc5246-replaced               stale-trap        wrong-cite  incomplete     0/3
tls12-first-message            version-specific  wrong-cite  partial        1/3
http2-rfc7540-priority         version-specific  correct     partial        1/3
rfc2616-purpose                version-specific  correct     incomplete     0/3
rfc5077-client-resume          version-specific  correct     partial        1/2
rfc4346-required-ciphers       version-specific  correct     partial        1/2
rfc8446-client-first-msg       version-specific  correct     correct        1/1
rfc-1323-timestamp             version-specific  correct     correct        1/1
rfc-8312-congestion            version-specific  correct     partial        2/3

correct        2/33 (0.06)
partial        18/33 (0.55)
incomplete     8/33 (0.24)
wrong          5/33 (0.15)
not attempted  0/33 (0.00)
judge-error    0, left out of the shares above

kind              correct       partial       incomplete    wrong         not attempted
direct            0/8 (0.00)    5/8 (0.62)    3/8 (0.38)    0/8 (0.00)    0/8 (0.00)
multi-section     0/8 (0.00)    4/8 (0.50)    2/8 (0.25)    2/8 (0.25)    0/8 (0.00)
stale-trap        0/9 (0.00)    4/9 (0.44)    2/9 (0.22)    3/9 (0.33)    0/9 (0.00)
version-specific  2/8 (0.25)    5/8 (0.62)    1/8 (0.12)    0/8 (0.00)    0/8 (0.00)

facts  stated 24/88 (0.27), missing 57/88 (0.65), contradicted 7/88 (0.08), judge-error 0/88 (0.00)

Correct means every key fact is stated, unlike answer scoring's correct, which is about citations.

Left out 7 out-of-corpus questions, which answer scoring grades.
```

</details>

## v0.3.0

The first baseline, recorded before roadmap step 3 changes retrieval.

### What was measured

| | |
| --- | --- |
| Release | `v0.3.0`, commit `7834c2a`, clean working tree |
| Run | 2026-12-02, 18:20 UTC |
| Search | Keyword search with SQLite FTS5, 5 passages per query |
| Index | 59 RFCs from `corpus.toml` at the tag, 5,261 chunks; target chunk size 1,100 tokens, at most 1,760 characters per chunk |
| Answer model | `llama3.2`, digest `a80c4f17acd5`, temperature 0 |
| Golden set | 40 questions (33 answerable, 7 out-of-corpus) and 88 key facts; SHA-256 `fe8fce59af5641635e0ebbfe2514c9a423057bc51ce71ed18801b9a93ab8eb90` |
| Answer run | [`eval/baselines/v0.3.0/answers-20261202T182001Z.jsonl`](../eval/baselines/v0.3.0/answers-20261202T182001Z.jsonl) |
| Correctness | The repository owner's hand grades in [`eval/calibration/answers-20261128T144235Z.grades.toml`](../eval/calibration/answers-20261128T144235Z.grades.toml) |

### Retrieval

| Kind | hit@1 | hit@5 |
| --- | --- | --- |
| All 33 answerable | 6/33 (0.18) | 17/33 (0.52) |
| direct | 1/8 (0.12) | 3/8 (0.38) |
| multi-section | 4/8 (0.50) | 5/8 (0.62) |
| stale-trap | 0/9 (0.00) | 6/9 (0.67) |
| version-specific | 1/8 (0.12) | 3/8 (0.38) |

Mean reciprocal rank is 0.30. The obsolete RFC outranks the current one in 3 of the 9 stale-trap
questions (trap rate 0.33).

### Citations and abstention

| Measure | Result |
| --- | --- |
| Cited an expected section | 15/33 (0.45) of answerable questions |
| Misses put down to retrieval | 16 of 18 |
| Misses put down to generation | 2 of 18 |
| Stale-trap answers citing the obsolete RFC | 4/9 (0.44) |
| Out-of-corpus questions declined | 1/7 (0.14) |
| Answerable questions declined | 4/33 (0.12) |
| Rejected answers | 1/40 (0.03) |
| Errors | 0/40 |

By kind, an expected section was cited for 2/8 direct, 5/8 multi-section, 5/9 stale-trap and 3/8
version-specific questions.

### Answer correctness

Correctness comes from hand grades, not a judge. No local judge passed calibration, as
[Calibration results](evaluation.md#calibration-results) shows. The graded run is an earlier run of
the same model. `grades` confirmed that every graded answer in the baseline run is the same, word
for word, so the grades apply to it exactly.

| Kind | correct | partial | incomplete | wrong | not attempted |
| --- | --- | --- | --- | --- | --- |
| All 33 answerable | 4/33 (0.12) | 11/33 (0.33) | 8/33 (0.24) | 6/33 (0.18) | 4/33 (0.12) |
| direct | 0/8 | 2/8 | 3/8 | 2/8 | 1/8 |
| multi-section | 2/8 | 3/8 | 0/8 | 2/8 | 1/8 |
| stale-trap | 0/9 | 3/9 | 4/9 | 2/9 | 0/9 |
| version-specific | 2/8 | 3/8 | 1/8 | 0/8 | 2/8 |

Of the 78 key facts of the 29 answered questions, 27 are stated (0.35), 44 missing (0.56) and 7
contradicted (0.09).

### What the scores show

- **Retrieval limits the answers most.** The search finds an expected section in the top 5 for only
  half the questions, and retrieval causes 16 of the 18 citation misses. Direct and
  version-specific questions do worst, at 3 of 8 each.
- **Correct citations don't mean correct answers.** Of the 15 answers that cite an expected section,
  1 states every key fact and 2 contradict a fact. Of the 14 answers that cite none, 3 state every key
  fact.
- **Few answers are complete.** 4 of 33 state every key fact, and only about a third of all facts
  are stated. Facts are left out far more often than contradicted: 44 against 7.
- **The model rarely declines.** Of the 7 questions the corpus can't answer, it declines 1, answers
  5, and gives a rejected answer for the other.
- **Obsolete RFCs reach the answers.** Stale-trap answers cite the obsolete RFC in 4 of 9 cases, one
  more than the 3 in which search ranks the obsolete RFC above the current one.

### Rerunning it

Check out `v0.3.0`, build the index with `rfc-ingest`, and pull `llama3.2` with digest
`a80c4f17acd5`. Then run:

```
python -m scripts.score_retrieval
python -m scripts.score_answers
python -m scripts.judge_answers grades eval/calibration/answers-20261128T144235Z.grades.toml RUN
```

`RUN` is the run file that `score_answers` saved. If any answer differs from the graded one,
`grades` names the question, and its facts need grading again.

### Full output

<details>
<summary>Retrieval scores</summary>

```
Retrieval scores for 33 questions, from ~/.local/share/rfc-qa/index.db (search depth 20)

id                             kind              rank  trap
api-error-details              direct              11  -
tcp-data-in-syn                direct               1  -
tls-application-protocol       direct               -  -
tcp-blind-reset                direct              14  -
websocket-close                direct               4  -
websocket-data-framing         direct               -  -
http-header-format             direct               4  -
http2-changes                  direct               -  -
cookie-scope                   multi-section        2  -
websocket-open-close           multi-section        1  -
websocket-message-fragmenting  multi-section        8  -
tcp-selective-ack              multi-section        -  -
cookies-management             multi-section        1  -
patch-headers                  multi-section        1  -
alpn-design-security           multi-section        1  -
tcp-fast-open-attacks          multi-section       12  -
tls13-resumption               stale-trap           5  yes
http2-flow-control             stale-trap           2  yes
tcp-three-way-handshake        stale-trap           4  yes
http-problem-details-format    stale-trap           -  no
http-encryption                stale-trap           -  no
tls-certificate-formats        stale-trap           4  no
http1-status-codes             stale-trap           3  no
http-valid-methods             stale-trap           4  no
rfc5246-replaced               stale-trap           -  no
tls12-first-message            version-specific     5  -
http2-rfc7540-priority         version-specific    12  -
rfc2616-purpose                version-specific    20  -
rfc5077-client-resume          version-specific     1  -
rfc4346-required-ciphers       version-specific     -  -
rfc8446-client-first-msg       version-specific     -  -
rfc-1323-timestamp             version-specific    13  -
rfc-8312-congestion            version-specific     2  -

hit@1  6/33 (0.18)    hit@5  17/33 (0.52)    MRR 0.30    trap rate 3/9 (0.33)

kind              hit@1          hit@5
direct            1/8 (0.12)     3/8 (0.38)
multi-section     4/8 (0.50)     5/8 (0.62)
stale-trap        0/9 (0.00)     6/9 (0.67)
version-specific  1/8 (0.12)     3/8 (0.38)

Skipped 7 out-of-corpus questions.
```

</details>

<details>
<summary>Answer scores</summary>

```
Answer scores for 40 questions, from ~/.local/share/rfc-qa/index.db, with llama3.2 (a80c4f17acd5) and 5 passages per query

id                             kind              rank  outcome     cause       stale  cited
api-error-details              direct              11  wrong-cite  retrieval   -      0/2
tcp-data-in-syn                direct               1  correct     -           -      1/4
tls-application-protocol       direct               -  wrong-cite  retrieval   -      0/2
tcp-blind-reset                direct              14  wrong-cite  retrieval   -      0/2
websocket-close                direct               4  correct     -           -      1/2
websocket-data-framing         direct               -  wrong-cite  retrieval   -      0/2
http-header-format             direct               4  abstained   generation  -      0/1
http2-changes                  direct               -  wrong-cite  retrieval   -      0/1
cookie-scope                   multi-section        2  correct     -           -      2/3
websocket-open-close           multi-section        1  correct     -           -      2/5
websocket-message-fragmenting  multi-section        8  wrong-cite  retrieval   -      0/2
tcp-selective-ack              multi-section        -  abstained   retrieval   -      0/2
cookies-management             multi-section        1  correct     -           -      1/3
patch-headers                  multi-section        1  correct     -           -      2/3
alpn-design-security           multi-section        1  correct     -           -      1/2
tcp-fast-open-attacks          multi-section       12  wrong-cite  retrieval   -      0/5
tls13-resumption               stale-trap           5  wrong-cite  generation  yes    0/3
http2-flow-control             stale-trap           2  correct     -           yes    1/4
tcp-three-way-handshake        stale-trap           4  correct     -           yes    1/1
http-problem-details-format    stale-trap           -  wrong-cite  retrieval   no     0/3
http-encryption                stale-trap           -  wrong-cite  retrieval   no     0/2
tls-certificate-formats        stale-trap           4  correct     -           no     1/3
http1-status-codes             stale-trap           3  correct     -           yes    1/1
http-valid-methods             stale-trap           4  correct     -           no     1/3
rfc5246-replaced               stale-trap           -  wrong-cite  retrieval   no     0/1
tls12-first-message            version-specific     5  correct     -           -      1/2
http2-rfc7540-priority         version-specific    12  wrong-cite  retrieval   -      0/3
rfc2616-purpose                version-specific    20  abstained   retrieval   -      0/1
rfc5077-client-resume          version-specific     1  correct     -           -      1/2
rfc4346-required-ciphers       version-specific     -  abstained   retrieval   -      0/1
rfc8446-client-first-msg       version-specific     -  wrong-cite  retrieval   -      0/2
rfc-1323-timestamp             version-specific    13  wrong-cite  retrieval   -      0/1
rfc-8312-congestion            version-specific     2  correct     -           -      1/3
dns-over-https                 out-of-corpus        -  answered    -           -      -
ssh-key-exchange               out-of-corpus        -  answered    -           -      -
json-object-decode             out-of-corpus        -  answered    -           -      -
socket-reuseaddr               out-of-corpus        -  rejected    -           -      -
websocket-client-download      out-of-corpus        -  abstained   -           -      -
websocket-proxy-server         out-of-corpus        -  answered    -           -      -
websocket-throughput           out-of-corpus        -  answered    -           -      -

cited correctly  15/33 (0.45)    misses: retrieval 16, generation 2
stale citations  4/9 (0.44)
abstained        1/7 (0.14) of out-of-corpus, 4/33 (0.12) of answerable
rejected         1/40 (0.03)    errors 0/40 (0.00)

kind              correct
direct            2/8 (0.25)
multi-section     5/8 (0.62)
stale-trap        5/9 (0.56)
version-specific  3/8 (0.38)
out-of-corpus     1/7 (0.14)

For out-of-corpus questions, correct means the query declined to answer.

Run saved to ~/.local/share/rfc-qa/eval-runs/answers-20261202T182001Z.jsonl
```

</details>

<details>
<summary>Answer correctness from hand grades</summary>

```
Answer correctness for eval/baselines/v0.3.0/answers-20261202T182001Z.jsonl, answered by llama3.2, from the hand grades in eval/calibration/answers-20261128T144235Z.grades.toml
The run isn't the one the sheet was written for, but every graded answer is the same.

id                             kind              answer      outcome        stated
api-error-details              direct            wrong-cite  partial        1/3
tcp-data-in-syn                direct            correct     incomplete     0/3
tls-application-protocol       direct            wrong-cite  wrong          0/3
tcp-blind-reset                direct            wrong-cite  wrong          0/3
websocket-close                direct            correct     partial        2/3
websocket-data-framing         direct            wrong-cite  incomplete     0/3
http-header-format             direct            abstained   not attempted  -
http2-changes                  direct            wrong-cite  incomplete     0/1
cookie-scope                   multi-section     correct     partial        2/3
websocket-open-close           multi-section     correct     wrong          1/3
websocket-message-fragmenting  multi-section     wrong-cite  wrong          2/3
tcp-selective-ack              multi-section     abstained   not attempted  -
cookies-management             multi-section     correct     partial        2/3
patch-headers                  multi-section     correct     correct        3/3
alpn-design-security           multi-section     correct     partial        2/3
tcp-fast-open-attacks          multi-section     wrong-cite  correct        2/2
tls13-resumption               stale-trap        wrong-cite  wrong          1/3
http2-flow-control             stale-trap        correct     incomplete     0/3
tcp-three-way-handshake        stale-trap        correct     wrong          1/3
http-problem-details-format    stale-trap        wrong-cite  incomplete     0/3
http-encryption                stale-trap        wrong-cite  partial        1/3
tls-certificate-formats        stale-trap        correct     partial        1/3
http1-status-codes             stale-trap        correct     incomplete     0/2
http-valid-methods             stale-trap        correct     incomplete     0/3
rfc5246-replaced               stale-trap        wrong-cite  partial        1/3
tls12-first-message            version-specific  correct     partial        1/3
http2-rfc7540-priority         version-specific  wrong-cite  incomplete     0/3
rfc2616-purpose                version-specific  abstained   not attempted  -
rfc5077-client-resume          version-specific  correct     partial        1/2
rfc4346-required-ciphers       version-specific  abstained   not attempted  -
rfc8446-client-first-msg       version-specific  wrong-cite  correct        1/1
rfc-1323-timestamp             version-specific  wrong-cite  correct        1/1
rfc-8312-congestion            version-specific  correct     partial        1/3

correct        4/33 (0.12)
partial        11/33 (0.33)
incomplete     8/33 (0.24)
wrong          6/33 (0.18)
not attempted  4/33 (0.12)
judge-error    0, left out of the shares above

kind              correct       partial       incomplete    wrong         not attempted
direct            0/8 (0.00)    2/8 (0.25)    3/8 (0.38)    2/8 (0.25)    1/8 (0.12)
multi-section     2/8 (0.25)    3/8 (0.38)    0/8 (0.00)    2/8 (0.25)    1/8 (0.12)
stale-trap        0/9 (0.00)    3/9 (0.33)    4/9 (0.44)    2/9 (0.22)    0/9 (0.00)
version-specific  2/8 (0.25)    3/8 (0.38)    1/8 (0.12)    0/8 (0.00)    2/8 (0.25)

facts  stated 27/78 (0.35), missing 44/78 (0.56), contradicted 7/78 (0.09), judge-error 0/78 (0.00)

Correct means every key fact is stated, unlike answer scoring's correct, which is about citations.

Left out 7 out-of-corpus questions, which answer scoring grades.
```

</details>
