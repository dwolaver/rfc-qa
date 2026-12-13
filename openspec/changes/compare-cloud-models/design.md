# Design

## Context

See proposal.md for why. The current state that shapes the approach:

- **One model call.** `query()` checks the prompt budget, retrieves, and calls
  `generate_answer(question, chunks, config.model)`. `generate_answer` builds the messages with
  `build_messages`, posts them to Ollama's `/api/chat` with `_ANSWER_SCHEMA` in `format`, at
  temperature 0 with `num_ctx` and `num_predict` from `query.toml`, then parses `{found, answer,
  citations}`, checks the citations, and returns a `GenerationResult` with Ollama's token counts and
  durations. `_post_chat` is the only network call. `ModelUnavailableError` and `ModelResponseError`
  become `MODEL_UNAVAILABLE` and `MODEL_INVALID_RESPONSE` in `query()`.
- **Ollama stays in the path.** The question is embedded with `embeddinggemma` through Ollama
  whatever model answers, so a hosted candidate still needs Ollama running.
- **Answer scoring asks through `query()`.** `scripts/score_answers.py` calls `query()` for each
  golden question, after `model_digest` confirms the Ollama model is pulled. The run file's first line
  records `model`, `model_digest` and `ollama_base_url`. Each later line holds the full response,
  whose `timings` already carry `prompt_tokens`, `answer_tokens` and `generation_ms`.
- **The judge and its client.** `mistral-large-4-0` is `DEFAULT_JUDGE`. `scripts/hosted_judge.py`
  has the retry schedule (5, 20 and 60 seconds, `Retry-After` under 120) and `redact`. A judged
  file's lines carry each fact's verdict and the question's `answer_outcome`, and its first line names
  the run file and its SHA-256.
- **The sign test.** `scripts/candidate_test.py` has a one-sided exact sign test for a challenger
  named in advance.
- **Development dependencies** are pinned in `requirements-dev.txt`, which CI installs.

## Goals / Non-Goals

**Goals:**

- Measure each candidate through `query()`, so the comparison measures the path a user's question
  takes, with nothing in the package that only a candidate needs.
- Make the choice mechanical: every input to the rule is in committed files, and a script applies the
  rule.
- Keep the seam small enough that change 8 can put the winner behind it with a provider setting.

**Non-Goals:**

- A provider setting in `query.toml`, or any hosted backend in `src/`. That is change 8.
- Running candidates in parallel, or asking each question more than once.
- Changing the prompt, the answer schema, the retrieval or the judge.
- Deciding on out-of-corpus declining. Abstention is tuned on the winner in change 9.

## Decisions

### 1. The model call becomes a step `query()` can be given

`answer_generator.py` gains a small protocol for the model call: it takes the messages, the answer
schema and the answer limit, and returns a `ModelReply` with the reply's text and what the provider
reported (input and output tokens, the time taken, and the load time where there is one). The Ollama
call becomes the protocol's one implementation in the package, keeping its request, its errors and
its check that the prompt didn't reach `num_ctx`. `generate_answer` takes the step as an optional
argument, defaulting to Ollama with `config.model`, and parses and checks the reply as now.

`query()` gains a keyword-only `answer_model` argument, passed through to `generate_answer`. It is
for evaluation and isn't part of the command line. A supplied model raises the package's own
`ModelUnavailableError` and `ModelResponseError`, so `query()` maps its failures as it maps
Ollama's.

- **The prompt budget check stays as it is.** It uses `query.toml`'s `num_ctx` and
  `chars_per_token`, set for `llama3.2`'s 8,192-token window. Every candidate's window is far larger,
  and the same passages fit `llama3.2`'s, so the check never stops a candidate. Change 8 sets these
  for the winner.
- **Alternatives:** a provider setting in `query.toml` with three backends in `src/`, removed again
  in change 8 (rejected: the package would ship two backends that are about to go); or a script
  that copies the pipeline around the model call (rejected: it would measure a copy of `query()`,
  which could drift from it).

### 2. Three backends in one module in `scripts/`

`scripts/answer_models.py` holds a table of the three providers and one backend each, through the
vendor's SDK:

| Provider | Key variable | Structured output |
|---|---|---|
| `anthropic` | `ANTHROPIC_API_KEY` | its structured-output feature, or a forced tool call whose input is the answer schema where the model lacks it |
| `openai` | `OPENAI_API_KEY` | `json_schema`, strict |
| `google` | `GEMINI_API_KEY` | JSON response with the answer schema |

Each backend sends `build_messages`'s system and user messages in its SDK's own form, with the answer
schema made strict where the API needs it (`additionalProperties: false`). The exact parameters are
checked against each SDK's docs when the backends are written.

The SDKs are pinned in `requirements-dev.txt` only. Each client is built through one function the
tests replace with a fake client, so CI never calls a provider and needs no key.

- **Alternative:** each vendor's OpenAI-compatible endpoint through `requests`, as the judge does
  (rejected: the owner chose native SDKs on 2026-12-11, because a compatibility layer can differ from
  the API that would serve, and Anthropic's doesn't honor every setting).

### 3. The candidates are fixed in a table before any run

`CANDIDATES` in `scripts/answer_models.py` fixes, for each provider:

- the model ID, the vendor's small, fast tier, checked against the vendor's model list on the day;
- the lowest reasoning setting the model allows, as the SDK parameter that sets it, or none where
  reasoning is off by default;
- the temperature, 0 where the model accepts it at that reasoning setting, otherwise none, so the
  vendor's default applies;
- the output limit: 512 tokens. Where the vendor counts reasoning tokens inside the output limit and
  reasoning can't be turned off, the limit adds a fixed reasoning allowance, recorded in the table, so
  the answer keeps its 512.

The table is filled in and committed before the first candidate run, with the date and the docs
checked. `--answer-model PROVIDER:MODEL` must name a model in the table, so a run can't use a setting
that wasn't fixed beforehand.

### 4. Answer scoring names the candidate

`score_answers` gains `--answer-model PROVIDER:MODEL`. Without it nothing changes. With it:

- the provider's key comes from its variable, or answer scoring stops before anything else;
- `model_digest` is skipped, and the check request below runs instead;
- each question goes through `query(..., answer_model=backend)`.

The run file's first line gains `answer_provider` (`ollama` for every Ollama run), and for a
candidate `answer_model_version`, `answer_reasoning`, `answer_temperature` and `answer_max_tokens`,
with `model_digest` null. A run file without `answer_provider` is read as an Ollama run.

### 5. A check request before the first question

The check sends one built-in question with one built-in passage, the 404 definition from RFC 9110, and
needs a reply that parses as `{found, answer, citations}`. Any parsed answer passes, found or not. The
reply's model field is the version recorded. A rejected key, an unknown model or a refused request
stops the run before the run file is written, as the judge's check does.

### 6. Retries, errors and the key

Each SDK's own retries are turned off, and the backend retries itself, as the judge client does:
rate limits, server errors, timeouts and dropped connections are tried up to 4 times, after 5, 20 and
60 seconds, or after `Retry-After` when the SDK exposes it and it is under 120 seconds. When the tries
run out, the backend raises `ModelUnavailableError`, which stops the run. A refused key, an unknown
model or another refused request raises `ModelUnavailableError` at once. A reply that isn't the
structured answer raises `ModelResponseError`, which is that question's `error` outcome.

The timeout is `query.toml`'s `timeout_seconds`, 120. Every message built from a provider's error has
the key taken out with `hosted_judge.redact` before it is cut to length. The key is passed only to
the SDK client.

- **Alternative:** each SDK's built-in retries (rejected: their schedules and limits differ between
  vendors, and one schedule in our code is testable with a fake client).

### 7. Tokens and time

Each backend fills `prompt_tokens` and `answer_tokens` in the response's timings with the input
tokens and the billed output tokens the provider reports, reasoning tokens included. Where a vendor
reports reasoning tokens apart from the output, they are added. `generation_ms` is the time the
successful call took, and `model_load_ms` is null. These already appear in each run file line, so
cost and latency need no new field.

### 8. A comparison script applies the rule

`scripts/compare_answer_models.py` takes `--candidate JUDGED` for each candidate, `--reference
JUDGED` for runs reported for information, `--prices FILE`, and `--hand-grades SHEET` for the hand
check. It reads each judged file and the run file its first line names, checking the run's SHA-256.

- **Facts stated per question** come from the judged file, over the 80 answerable questions. A
  question the candidate didn't answer counts as none stated.
- **The leader and the test** follow the spec. `candidate_test.py` gains a two-sided exact sign test
  beside the one-sided one: twice the chance of the larger count or more, at most 1.
- **Cost per question** is the run's input and output tokens at the prices file's rates, summed over
  all 100 questions and divided by the number asked.
- **The prices file** is TOML, one entry per model ID with the input and output price per million
  tokens, the page they came from and the date. It is committed with the runs.
- **The report** prints each candidate's and reference's facts stated, citations of an expected
  section, out-of-corpus questions declined, median `generation_ms` and cost per question; each test's
  gained, lost and p-value; and the decision, saying whether it was on quality or on cost.

### 9. The hand check uses sheets limited to the deciding questions

`judge_answers sheet RUN --question ID` (repeatable) writes a sheet holding only the named questions'
entries, and records them in the sheet's header. When the leader wins on quality, the comparison
prints, for each test, the questions where the two differ, and the `sheet` commands that write them
for both runs. With `--hand-grades`, each sheet's verdicts replace the judge's for its run's facts, the
tests run again, and the report shows both results. `grades` and `compare` refuse a limited sheet,
because they need every fact graded.

### 10. Run order and what's committed

1. Fill in `CANDIDATES` from the docs, with the date.
2. Run `llama3.2` on the current index as the reference, then each candidate, each once.
3. Judge each run once with the default judge.
4. Write the prices file from each vendor's price page on the day of the runs.
5. Run the comparison. If the leader wins on quality, write the limited sheets for the owner, then run
   the comparison again with the hand grades.

The run files, judged files, prices file and any hand-graded sheets go in
`eval/experiments/compare-cloud-models/`, and each comparison's output in
`eval/experiments/compare-cloud-models-<date>.txt`.

## Risks / Trade-offs

- **[The test is likely to find no difference.]** On 80 questions it detects a 60/40 split about 30%
  of the time, so cost will likely decide. → The owner accepted this on 2026-12-13. A cost win means
  no measurable difference, never a known loss, and deep evaluation can test more on new questions.
- **[The judge was calibrated on `llama3.2`'s short answers.]** → A quality win is checked by hand on
  the deciding questions. A cost win rests on the judge, and change 10's baseline hand-grades the
  winner's answers.
- **[The prompt was written for `llama3.2`.]** Some candidates may do better with another prompt. →
  Every candidate gets the same prompt, which keeps the comparison fair. Prompt changes are for deep
  evaluation.
- **[A candidate that never declines isn't penalized by the rule.]** Facts stated count only
  answerable questions. → Out-of-corpus declines are reported beside the result, and change 9 tunes
  abstention on the winner.
- **[A model ID can be an alias that moves.]** → Each run records the version the provider reports,
  and change 8 pins the winner to that version where the vendor offers one.
- **[Structured output differs between vendors.]** A vendor whose schema enforcement is looser may
  return more invalid replies. → Each is an `error` outcome with no facts stated, which is what serving
  that model would give.
- **[The lowest reasoning setting may differ in kind between vendors.]** → The table records each
  setting, and other settings are for deep evaluation.
- **[Cost from list prices ignores discounts and caching.]** The prompt is too short to be cached,
  and list prices are what a small deployment pays.
- **[Keys.]** Three new keys. → Read from the environment only, kept out of files, output and logs,
  never in CI.

## Migration Plan

None for users. `query()` gains a keyword-only argument with a default, so every caller works
unchanged, and the command line doesn't change. Run files gain `answer_provider`, and older files are
read as Ollama runs. To roll back, revert the change.
