# Design

## Context

See proposal.md for why. The current state that shapes the approach:

- **The prompt.** `SYSTEM_PROMPT` in `src/rfc_qa/generation/answer_generator.py` is shared by the
  Anthropic and Ollama answer steps:

  ```
  You answer questions about IETF RFCs using only the passages provided.
  Rules:
  - Use only facts stated in the passages. Do not use outside knowledge.
  - If the passages do not answer the question, set found to false, and leave answer and citations empty.
  - Otherwise set found to true, answer briefly, and list the label of every passage you used in
    citations, such as "P1".
  ```

  The answer schema has `found`, `answer` and `citations`, all required. `generate_answer` treats a
  found answer with no valid citations, or a blank one, as not found and marks it rejected.
- **The golden set.** Of the 80 answerable questions, 16 are `partial`. Each has a `gap`, and its
  last key fact is a gap fact: "The answer says the RFCs don't answer ...". The key facts total 274,
  gap facts included. There are also 20 `out-of-corpus` questions.
- **The judged file.** `scripts.judge_answers judge` writes one line per question with its `kind`,
  its `outcome` (`correct`, `partial`, `wrong` or `not attempted`) and a verdict for each fact. A
  partial question's gap fact is its last fact. A declined question has no verdicts.
- **Two Haiku runs exist, with today's prompt,** both judged by `mistral-large-4-0`:
  - change 7's, `eval/experiments/compare-cloud-models/anthropic-claude-haiku-5-5.jsonl`, with the
    owner's hand-check grades beside it
  - change 8's, `eval/experiments/switch-answer-model/claude-haiku-5-5.jsonl`, through the package

  Their requests matched setting for setting, and their retrieval ranks and prompt tokens were the
  same on all 100 questions.
- **Haiku varies from run to run.** 63 of the 100 answers differed between the two runs, and facts
  stated moved from 131 to 147. The set of declined questions was stable: 16 answerable and 20
  out-of-corpus in each.
- **What the two runs show on `partial` questions:** the gap was stated in 9 and 10 of 16. Of the 16
  answerable declines in each run, 12 were retrieval misses, where no expected section was in the
  first 5 passages, and 4 or 5 had an expected passage retrieved. The gap facts of
  `cert-revocation-ocsp` and `problem-details-multiple-errors` were judged contradicted in both
  runs.
- **The sign test.** `scripts.candidate_test.two_sided_sign_test_p` gives an exact two-sided sign
  test's p-value, as used by `scripts/compare_answer_models.py`.

## Goals / Non-Goals

**Goals:**

- Choose the prompt by a rule fixed before any candidate run, with Haiku's variation in mind.
- Keep every caller's view of a response unchanged except for the answer's text.

**Non-Goals:**

- A statistical claim that the new prompt is better. The bar is a judgment call that a change of the
  size wanted would clear and noise rarely would.
- Tuning more than one wording, or tuning per question kind.
- A reusable tool for comparing prompts. Decision 5 explains why.

## Decisions

### 1. The candidate prompt

One rule is reworded and one is added. The rest of the prompt is unchanged:

```
 You answer questions about IETF RFCs using only the passages provided.
 Rules:
 - Use only facts stated in the passages. Do not use outside knowledge.
-- If the passages do not answer the question, set found to false, and leave answer and citations empty.
+- If the passages do not answer any part of the question, set found to false, and leave answer and
+  citations empty.
+- If they answer only part of it, set found to true, answer that part, and say which part the
+  passages don't answer.
 - Otherwise set found to true, answer briefly, and list the label of every passage you used in
   citations, such as "P1".
```

- **The decline rule keeps its form.** It changes only from "the question" to "any part of the
  question", so a question with no support is still declined, with the same schema fields.
- **"Say which part the passages don't answer"** matches the wording Haiku already uses when it
  states a gap, and the wording the judge already counts as stating it.
- **The partial rule sits before "Otherwise".** "Otherwise" then still covers a fully answered
  question. Its instruction to cite every passage used doesn't, read literally, cover a partial
  answer, though `generate_answer` rejects a found answer with no valid citation. This was found in
  review, after the runs. Haiku cited every found answer in the three candidate runs, 213 of 213,
  with none rejected, so the tested wording ships unchanged. A citation instruction for partial
  answers is left to the next change to the prompt, or to the first run that shows rejected partial
  answers.

**Alternative: name the gap with a fixed phrase,** such as "The indexed RFCs don't cover ...". A
fixed phrase would be easy to detect, but it reads awkwardly inside an answer, and nothing needs to
detect it while the gap stays in prose (Decision 2).

**Alternative: try several wordings and keep the best.** With three runs per wording, picking the
best of several would mostly pick the luckiest. One wording, fixed now, keeps the rule honest.

### 2. The gap stays in the answer's prose

Neither the schema nor `QueryResponse` changes. A partly answered question is `found`, and the
answer itself says what's missing.

- **It changes nothing for callers.** `rfc-query`, `query()` and answer scoring read a found answer
  as before.
- **The judge already scores it.** A gap fact is judged on the answer's text.
- **Alternative: an `unanswered` field in the schema and the response.** It would let a page show
  the gap apart from the answer, but it adds a field to the public response before any caller needs
  it, and a strict-schema change for every provider. Step 6's page can add it if it turns out to
  need one.

### 3. The runs

| Setting | Runs | Where they come from |
|---|---|---|
| Baseline, today's prompt | 3 | change 7's run, change 8's run, and one new run made the same day as the candidate runs |
| Candidate | 3 | new runs with the candidate prompt |

- **Every run** is a default `scripts.score_answers` run on the packaged configuration, which
  answers with `claude-haiku-5-5`, judged by the default judge, `mistral-large-4-0`.
- **The new baseline run comes first,** on the branch before the prompt changes. It guards against
  a drift in the model or the judge between changes 7 and 8 and today.
- **Three runs per setting** because one Haiku run is one sample of a varying result. Three gives a
  majority for each question without a tie.
- **New runs are saved in `eval/experiments/answer-partial-questions/`,** as `baseline-3.jsonl` and
  `candidate-1.jsonl` to `candidate-3.jsonl`, each with its judged file beside it.
- **Each batch of paid runs needs the owner's approval at the time:** first the baseline run, then
  the three candidate runs.

### 4. The decision rule

All of it is computed from the six judged files. A question's verdict in a run is read from that
run's judged file.

- **A `partial` question states its gap in a run** when its gap fact's verdict is `stated`. A
  declined question doesn't state it.
- **A question states its gap in a setting** when it does so in at least 2 of the setting's 3 runs.
- **The bar:** at least 3 more of the 16 `partial` questions state their gap with the candidate than
  with the baseline, and none that states it with the baseline fails to with the candidate. So at
  least 3 gain and none lose.
- **Guard 1:** each of the three candidate runs declines all 20 `out-of-corpus` questions.
- **Guard 2:** no significant loss of key facts.
  - For each of the 80 answerable questions, count its key facts judged `stated` in each run,
    leaving out gap facts. A declined question counts 0. Take the median of the setting's three
    runs.
  - Compare the medians question by question with an exact two-sided sign test, leaving out
    questions where they are equal.
  - The guard fails when more questions lose than gain and p ≤ 0.05.
  - Gap facts are left out because the bar already counts them. The guard is about the supported
    part of each answer.
- **The candidate passes** when it clears the bar and both guards.
- **For the owner's review, not gates:** contradicted facts, answers judged `wrong`, and
  questions among the 12 retrieval misses that a candidate run now answers rather than declines.
  Each is reported for both settings.
- **A judge error** on a fact is retried by judging that run again. An error that persists counts
  as not stated and is named in the report.

**Alternative: a significance test on gap facts.** With 16 `partial` questions, a sign test needs
at least 5 gains and no losses to reach p ≤ 0.05 one-sided. That is a bigger effect than the 6 or 7
questions available to gain can reasonably show. The fixed bar, with the two guards tested properly,
was chosen instead.

### 5. The rule is computed once, not by a new script

The rule is computed by a short program run outside the repository, using
`scripts.candidate_test.two_sided_sign_test_p`. Its report is saved as
`eval/experiments/answer-partial-questions-<date>.txt`. It lists, for each `partial` question, its
gap verdict in each of the six runs. For each answerable question it lists the median key facts
stated in each setting. Anyone can recompute the rule from the report and the judged files.

**Alternative: a `scripts/compare_prompts.py` with tests and a spec requirement.** The rule is used
once, for one prompt change. A later prompt change can turn it into a script if it needs the same
rule.

### 6. The hand check

The judge was calibrated on `llama3.2`'s answers. As in change 7, the owner hand-grades the verdicts
that decide the result:

- for each question that gains, the candidate runs' `stated` gap verdicts, and the baseline runs'
  gap verdicts on answers that didn't state the gap. A declined answer needs no grading. Change 7's
  run already has hand grades.
- for each question that loses, the same, the other way round.

`scripts.judge_answers sheet <run> --question <id>` writes each sheet. The hand grades replace the
judge's verdicts, and the rule is computed again. If the two disagree, the hand grades decide.
That is about 6 to 15 facts.

### 7. If the candidate fails

- The prompt goes back to today's wording.
- The delta spec is removed, and `.openspec.yaml` gets `skip_specs: true`, since no behavior
  changes.
- The runs, the report and the result are still recorded, as the chunk-size change recorded "1,760
  stays".
- No second wording is tried in this change.

### 8. The Ollama path

`llama3.2` gets the same prompt, unmeasured. The prompt is shared, and a separate one for Ollama
would add a configuration path to keep up for a model that is no longer the default.
`docs/evaluation.md` says so.

## Risks / Trade-offs

- **[Three runs per setting can still be fooled by noise]** → The bar asks for 3 gains and no
  losses, each a majority of three runs. The report shows every run's verdict, so a narrow pass can
  be seen to be one.
- **[The new rule may make Haiku answer questions it should decline,** for example a retrieval miss
  where a passage touches on the subject] → Guard 1 holds out-of-corpus abstention at 20 of 20.
  Answers to retrieval misses are reported for review.
- **[The model may add a gap statement to fully answered questions]** → It costs no key facts, and
  guard 2 would catch a loss. Reading the answers that changed shows whether it happens.
- **[A wrong golden gap could count against the candidate]** → The two suspect gaps count the same
  way in both settings, so they don't favor either. They are named in the report and in the
  owner's review notes.
- **[The judge was calibrated on another model]** → The hand check confirms the deciding verdicts.
- **[Cost]** → Four Haiku runs cost about $0.12. Four judge runs take about 220 Mistral calls and
  25 minutes each.

## Migration Plan

Nothing to migrate. The response's shape is unchanged. To roll back, restore the previous prompt.
