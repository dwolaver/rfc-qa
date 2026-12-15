# Proposal

## Why

An answer with citations doesn't show what the same model would have said on its own, so a reader
can't see what the system adds. The owner wants to see that difference on questions of their own,
for information, before step 6 needs to know whether the page offers it.

This is the last of roadmap step 5's three changes. It builds the comparison switched off. Shipping
or disabling it is a later decision.

## What Changes

Decided by the owner:

- **An answer without the RFCs:** the configured model answers an earlier question from memory,
  given only the question, with no system prompt and no passages.
- **For found answers only.** The request names the earlier answer by its ID and carries no question
  text. A declined, rejected or failed question can't be asked again this way.
- **A total limit per server run** on these secondary queries. When it is used up, the server makes
  no more until it restarts.
- **For information only.** An answer from memory is never graded, by a judge or by hand, and
  nothing about judging changes in this step.
- **No golden-set run.** The server is how the difference is seen, on the owner's questions, so
  answers from memory to declined questions aren't seen.
- **Shipping is decided later,** from the owner's own look at the answers.

Proposed, for review:

- **Off by default.** `rfc-serve --memory-answers N` turns it on and sets the limit, and the
  application factory takes the same number. At the default, 0, there is no route, nothing is
  remembered and the schema is unchanged. It is a startup setting because `query.toml` is read
  again for every question, which could change the limit during a run.
- **What counts toward the limit:** each call started, including one that fails or times out. An
  unknown or expired ID, a `BUSY` refusal, a saved answer and a second click that waits for a call
  in flight don't count.
- **One saved memory answer per ID.** When the feature is on, the server remembers found answers'
  IDs and questions for 15 minutes, at most 1,000 of them, in memory only. A failed call can be
  tried again, and counts again.
- **The same protections as a question:** the deadline, the slots shared with questions, fixed error
  messages, a request ID of its own and a request log line.
- **Plain text, the same 512-token limit.** A reply cut off at the limit is returned and marked,
  rather than failed, because without "answer briefly" that may be common.
- **Described as ungraded.** The API's and library's docs say that an answer from memory has no
  sources, isn't checked and may be wrong.
- **The roadmap is corrected:**
  - the ID limits this path but doesn't prevent open chat, because the visitor chose the question
  - "One golden-set run through it measures the difference" is removed: the answers are for
    information
  - "ship or disable the answer without the RFCs" becomes a decision due by step 6

No breaking changes. `query()`, what it sends the model and `rfc-query` stay as they are.

Out of scope:

- The decision to ship, and the page's button and labels (step 6).
- Rate limits, a spending cap and abuse (step 8). The limit here resets on restart, is each
  process's own, and doesn't limit `POST /api/query`, which still makes a paid call per question.
- Sharing remembered IDs across restarts or replicas.
- A command-line way to ask without the RFCs.
- Grading or measuring answers from memory, and any change to judging, scoring, the evaluation
  scripts, the golden set or the baselines.
- Separating retrieval's effect from the prompt's. The comparison is with and without the system.
- A version bump.

## Capabilities

### New Capabilities

- `memory-answers`: the configured model's answer to a question alone, what is sent for it, and its
  cut-off and failure results, for either provider.

### Modified Capabilities

- `answer-generation`: the rules to retrieve, answer only from passages, and send the package's
  prompt and answer schema are scoped to the query's answer.
- `http-api`: the optional route, its limit, remembered IDs and errors; the rules on independent
  questions, the request log, the schema and `rfc-serve`'s flags allow for it.

## Impact

- **Code:** a plain-text call beside the existing one in both providers' model steps, a library
  function that uses it, and `src/rfc_qa/api/`. The `AnswerModel` protocol stays as it is, so code
  that supplies its own model, the evaluation scripts included, works unchanged.
- **API:** none when off. When on, one new route and its error codes. A quoted ID then lets its
  holder get an answer to that question for 15 minutes, which `docs/api.md` must say.
- **Privacy:** when on, questions are also held in the server's memory for up to 15 minutes.
- **Baselines:** v0.5.0 still describes the answers, because `query()` sends the same request.
- **Cost:** a click costs at most about $0.0005 at list prices, barring billed retries. Checking
  that the provider accepts the plain request takes at least one real call, made only with the
  owner's approval at the time.
- **Dependencies and index:** none.
- **Documentation:** `docs/api.md`, `docs/library.md`, `docs/roadmap.md`, `ARCHITECTURE.md` and
  the changelog.
