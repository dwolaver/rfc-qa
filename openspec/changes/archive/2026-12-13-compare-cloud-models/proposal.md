# Proposal

## Why

Step 4 has to choose the model that answers in the cloud before abstention can be tuned on it and a
release can be measured. A GPU node is ruled out by cost, and the owner chose a hosted API over a
small CPU model, so the local `llama3.2` won't answer in the cloud. The owner decided on 2026-12-11
to compare three candidates, one each from Anthropic, OpenAI and Google, each called through its
vendor's own SDK, so that what is measured is what would be served. Change 6 calibrated a judge
from a fourth family, `mistral-large-4-0`, which can now grade every candidate's answers the same
way.

Choosing the model and putting it in the package are kept apart. This change compares the
candidates without adding any of their SDKs to the package. The next change puts only the winner's
backend in the package, so the package never holds a backend that is going to be removed.

## What Changes

- **The query entry point can answer with a model the caller supplies,** in place of the Ollama
  model in the query configuration. Retrieval, the prompt, the answer schema and the citation check
  stay the package's own, so a candidate is measured through the same path a user's question takes.
  The package gains no dependency, and the command line doesn't change.
- **Answer scoring can name a candidate** with `--answer-model PROVIDER:MODEL`, for `anthropic`,
  `openai` or `google`. The three backends live in `scripts/`, each through its vendor's SDK, which
  is a development requirement only. Each reads its key from an environment variable, sends a check
  request before the first question, retries a busy provider, and keeps the key out of every file,
  message and log. A run file records the answer model's provider and the version the provider
  reports, where an Ollama run records its digest.
- **The candidates are fixed before any run:**
  - Each vendor's small, fast tier, with the model IDs checked against each vendor's docs on the day
    of the runs.
  - Each at the lowest reasoning setting its vendor allows, off where possible, and at temperature 0
    where the model accepts it at that setting.
  - The package's prompt and answer schema, through each vendor's own structured output, and the
    same 512-token answer limit.

  Other settings are left to deep evaluation.
- **The winner is chosen by a rule fixed before the runs,** with quality first and cost as the
  tie-breaker:
  - Each candidate answers the 100 golden questions once, and `mistral-large-4-0` judges each run
    once.
  - The leader is the candidate with the most key facts stated.
  - It wins on quality only if it beats each other candidate by a two-sided exact sign test at
    p ≤ 0.05, on the facts stated per question over the 80 answerable questions.
  - Otherwise, the cheapest per question wins among the leader and the candidates it didn't beat.
    Cost is each run's reported token counts at each vendor's list prices on the day.

  The test has little power on 80 questions, about 0.3 when the better candidate is ahead on 60% of
  the questions where the two differ. So cost will likely decide, and a cost win means no measurable
  difference in quality, never a known loss.
- **A quality win is checked by hand.** The judge was calibrated on `llama3.2`'s short answers, not
  on answers like the candidates'. If quality picks the leader, the owner grades the facts of the
  questions where the leader and a beaten candidate differ, and the test is run again with those
  grades in place of the judge's. The leader's win stands only if it still passes.
- **Reported for information, not as part of the rule:** cited expected sections, out-of-corpus
  questions declined, latency, and `llama3.2` re-run on the current index as a reference.
- **The roadmap splits the cloud model into two changes:** 7, compare the cloud models, and 8,
  switch the package to the winner. Abstention and grounding becomes change 9, and the release
  change 10.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `answer-generation`: the query entry point can answer with a model the caller supplies, keeping
  its retrieval, prompt and citation check.
- `answer-evaluation`: answer scoring can use a hosted candidate model, with its key from the
  environment, and records its provider and reported version; a comparison chooses among candidate
  runs by the fixed rule; a grading sheet can be limited to named questions, for the hand check.

## Impact

- **Code:** `src/rfc_qa/generation/answer_generator.py` and `src/rfc_qa/query.py` (the model call
  becomes a step a caller can supply), `scripts/score_answers.py` (`--answer-model`, recording the
  answer model), new backends for the three vendors in `scripts/`, a comparison script, and
  `scripts/judge_answers.py` (a sheet limited to named questions). Their tests use fake SDK clients.
- **Dependencies:** the three vendor SDKs, pinned in `requirements-dev.txt` only. The package's
  dependencies don't change.
- **Secrets:** three new API keys, each read from an environment variable and never written to a
  file in the repository, a run file or a log. CI never calls a provider.
- **Cost:** each candidate's run is about 100 calls of about 2,500 tokens in and 200 out, and each
  judged run is about 260 judge calls. All runs together should cost a few dollars.
- **Data:** the providers receive golden-set questions and passages of public RFCs.
- **Docs:** `docs/evaluation.md` (comparing answer models, and the results), `docs/roadmap.md`,
  `ARCHITECTURE.md` (the model call, the scripts, a key decision) and `CHANGELOG.md`.
- **Out of scope:** putting the winner in the package and its configuration, which is change 8;
  abstention and grounding; any change to the prompt, the answer schema or the judge.
