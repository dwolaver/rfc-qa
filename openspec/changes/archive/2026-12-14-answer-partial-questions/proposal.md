# Proposal

## Why

The answer prompt tells the model to decline when "the passages do not answer the question". For a
question the passages answer only in part, Claude Haiku 5.5 reads that as an instruction to decline
the whole question when the missing part is the question's main point. Examples are MPTCP for
`tcp-address-change-mptcp`, gRPC for `http2-stream-grpc` and permessage-deflate for
`websocket-compression-deflate`. In the two Haiku runs so far, of changes 7 and 8, the answer stated
its gap for only 9 and 10 of the 16 `partial` questions. Four or five answerable questions were
declined even though their expected passage was retrieved.

Change 8 put Haiku in the package, so the prompt can now be tuned on the model that serves answers.
Out-of-corpus abstention, the roadmap's original concern from the v0.3.0 baseline, is already
solved: both Haiku runs declined 20 of 20. What is left is the partly supported question.

## What Changes

- **The answer prompt gets a rule for partly answered questions.** One rule is reworded and one is
  added. The candidate wording is fixed in the design before any run:
  - the model declines only when the passages answer no part of the question
  - when they answer part of it, the model answers that part and says which part the passages don't
    answer
- **Only the prompt changes.** The answer schema (`found`, `answer`, `citations`), the response and
  the not-found message stay as they are. The statement of what the passages don't cover is part of
  the answer's prose.
- **The prompt is chosen by a rule fixed before the runs:**
  - one same-day baseline run with today's prompt, then three runs with the candidate prompt, each
    scored and judged by `mistral-large-4-0`
  - the bar: at least 3 more `partial` questions state their gap than in the baseline, and none
    fewer
  - two guards: every candidate run declines all 20 out-of-corpus questions, and the key facts
    stated show no significant loss
  - the design gives the exact rule
- **If the candidate fails,** the prompt is reverted and the result recorded, as the chunk-size
  change recorded "1,760 stays". No second wording is tried in this change.
- **Docs:**
  - the roadmap's change 9 is renamed to what it now covers and marked complete
  - the grounding check moves to deep evaluation's notes
  - the result goes in `docs/evaluation.md`
  - the change is recorded in ARCHITECTURE.md and `CHANGELOG.md`

Not in this change:

- **A grounding check**, that is, verifying that each sentence of an answer is supported by the
  passages it cites. It becomes a note under deep evaluation.
- **A structured field for the unanswered part**, such as `unanswered` in the schema or the
  response. The web UI's step can add one if it needs to show the gap apart from the answer.
- **The two golden gaps that may be wrong**, `cert-revocation-ocsp` and
  `problem-details-multiple-errors`, whose gap facts were judged contradicted in both Haiku runs.
  They are noted for the owner's review.
- **Measuring the Ollama path.** `llama3.2` gets the same prompt, unmeasured.
- **A version bump**, which stays with change 10, the release.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `answer-generation`: the model is told to answer the supported part of a partly answered
  question, and to say which part the passages don't answer, instead of declining the whole
  question.

## Impact

- **Code:** `SYSTEM_PROMPT` in `src/rfc_qa/generation/answer_generator.py`, and a test for its new
  rule. Both Anthropic and Ollama answers use it.
- **Interfaces:** none. The response's shape, the error codes and the configuration stay as they
  are. Answers to partly answered questions change in content: some that were not found are now
  found, with a statement of what's missing.
- **Evaluation:**
  - four answer runs and their judged files in `eval/experiments/answer-partial-questions/`
  - a report of the decision rule in `eval/experiments/`
  - a section in `docs/evaluation.md`
  - the owner's hand grades of the deciding gap facts
- **Cost:** each Haiku scoring run is about $0.03, and each judge run is about 220 Mistral calls,
  roughly 25 minutes. Each batch of paid runs needs the owner's approval at the time.
- **Dependencies:** none.
