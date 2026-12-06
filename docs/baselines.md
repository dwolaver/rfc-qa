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
[What the scores show](#what-the-scores-show).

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
