# Baselines

[Back to README](../README.md)

A baseline records the evaluation scores of one release, so that a later change to retrieval,
chunking or the model can be compared with it. Each baseline is run on its release's tag, with a
clean working tree, and its answer run is committed in `eval/baselines/<version>/`. Baselines are
listed newest first, and one isn't changed after it is recorded, except to correct an error, which
its section then says. [Evaluation](evaluation.md) explains the scripts and how to read their
output.

To compare a change with a baseline, run the same scripts on the change and compare the totals by
kind of question as well as overall: with 8 or 9 questions of each kind, one question moves a share
by more than 0.10.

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
