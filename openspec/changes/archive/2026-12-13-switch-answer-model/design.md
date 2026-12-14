# Design

## Context

See proposal.md for why. The current state that shapes the approach:

- **One configuration section for the model and for Ollama.** `load_query_config` reads `[llm]`
  into `ModelSettings`: `model`, `base_url`, `num_ctx`, `max_answer_tokens` and `timeout_seconds`,
  plus `chars_per_token` on `QueryConfig`. `QueryConfig.embedding_service` builds the question's
  `EmbeddingService` from the same `base_url` and timeout. `rfc-search` and four scripts also read
  `config.model.base_url` and `timeout_seconds` to reach Ollama: `count_tokens`,
  `compare_embeddings`, `compare_chunk_sizes` and `score_retrieval`.
- **The model call is a step.** Change 7 added the `AnswerModel` protocol: `answer(messages, schema,
  max_tokens) -> ModelReply`. `OllamaModel` is its one implementation in the package, and
  `query(answer_model=...)` takes another. `generate_answer` sends `_ANSWER_SCHEMA` and
  `settings.max_answer_tokens`, then parses and checks the reply. A step raises
  `ModelUnavailableError` or `ModelResponseError`, which `query()` maps to `MODEL_UNAVAILABLE` and
  `MODEL_INVALID_RESPONSE`.
- **The budget.** `_budget_error` checks `limit x ceil(max_chunk_chars / chars_per_token) + 512 +
  max_answer_tokens <= num_ctx` before retrieval. `OllamaModel` also rejects a reply whose
  `prompt_eval_count` reached `num_ctx`.
- **Change 7's Anthropic backend.** `scripts/answer_models.py` sends `claude-haiku-5-5` with
  `thinking: {type: disabled}`, `output_config: {effort: low, format: json_schema}`, the strict form
  of the answer schema (`additionalProperties: false`), the system and user messages, and
  `max_tokens` 512. It retries on the judge's schedule (5, 20 and 60 seconds), with the SDK's retries
  off, and redacts the key from provider messages. `score_answers.py` checks a candidate with one
  check request and records its settings with `recorded_settings`.
- **Logging.** `configure_logging` attaches a handler to the `rfc_qa` logger only, so other
  libraries' records, the SDK's included, never reach the stream.
- **The index.** It has 5,261 chunks of at most 1,760 characters. Only 19 contain any non-ASCII
  character, 607 in all.

## Goals / Non-Goals

**Goals:**

- The package sends Anthropic exactly the request change 7 measured, and a test proves it against
  `scripts/answer_models.py` with no call.
- Switching between Anthropic and Ollama is one line in `query.toml`, and either section is always
  valid.
- The budget code doesn't branch on the provider.

**Non-Goals:**

- Changing `scripts/answer_models.py`. It stays the comparison's record.
- Holding one client across queries. `query()` builds its backend per call, as it does now. The HTTP
  API in step 5 can keep one if its measurements call for it.
- Prompt caching. The system prompt is far below Haiku's smallest cacheable prefix.

## Decisions

### 1. `[ollama]` beside `[llm]`, with a table per provider

```toml
[retrieval]
limit = 5

[ollama]
base_url        = "http://localhost:11434"
timeout_seconds = 120

[llm]
provider          = "anthropic"
max_answer_tokens = 512

[llm.anthropic]
model             = "claude-haiku-5-5"
effort            = "low"
timeout_seconds   = 60
chars_per_token   = 1.0
max_prompt_tokens = 100000

[llm.ollama]
model           = "llama3.2"
num_ctx         = 8192
chars_per_token = 1.9
```

`QueryConfig` gains:

- `ollama`: the address and timeout.
- `provider`.
- `anthropic`: the model, effort, timeout, ratio and prompt limit.
- `model`: the existing `ModelSettings`, built from `[llm.ollama]` with `[ollama]`'s address and
  timeout and `[llm]`'s `max_answer_tokens`.

`embedding_service` reads `ollama`. Every reader of `config.model.base_url` or `timeout_seconds`
moves to `config.ollama`.

Both provider tables are validated on every load:

- **Provider:** anything other than `anthropic` or `ollama` fails, naming the two.
- **Effort:** must be one of `low`, `medium` or `high`. Those are the levels at which Haiku 5.5
  accepts thinking turned off.

The model, effort and limits are the configuration's. The key never is.

**Alternatives:**

- **One flat `[llm]` with a provider field.** Rejected: half its fields would be silently ignored
  for each provider.
- **Keeping `base_url` in `[llm]`.** Rejected: the Ollama address would sit under Claude's
  settings.
- **Validating only the active provider.** Rejected: a broken Ollama table would go unnoticed until
  someone switched to it.

### 2. An `AnthropicModel` step in `rfc_qa/generation/`

A new module `rfc_qa/generation/anthropic_model.py` holds `AnthropicModel`, a second implementation
of `AnswerModel`. It builds `anthropic.Anthropic(api_key=..., max_retries=2, timeout=...)` when it
is created, and sends one `messages.create` with:

- the model
- `max_tokens` set to the answer limit
- the system prompt, and the user message
- `thinking: {type: disabled}`
- `output_config: {effort, format: {type: json_schema, schema: strict answer schema}}`

It sends no temperature. The strict schema is `_ANSWER_SCHEMA` with `additionalProperties: false`,
built in the package, because the package can't import `scripts/`.

The reply's text blocks become `ModelReply.text`:

- `usage.input_tokens` gives `prompt_tokens`, and `usage.output_tokens` gives `answer_tokens`.
- The wall time of the call gives `generation_ms`.
- `model_load_ms` is `None`, so there is no cold start.
- `response.model` is kept as `version`, for answer scoring.

A function in `query.py` builds the configured step: `OllamaModel(config.model)`, or
`AnthropicModel` with the key from `ANTHROPIC_API_KEY`. A supplied `answer_model` still takes
precedence. `query()` builds the step after the budget check and before retrieval, so a missing key
fails before anything is retrieved or sent.

**Alternatives:**

- **Moving `scripts/answer_models.HostedModel` into the package.** Rejected: it carries three
  vendors and the judge's long retry schedule.
- **Anthropic's OpenAI-compatible endpoint.** Rejected in change 7: Anthropic calls it not
  production-ready, and it ignores the settings that were measured.
- **Calling the HTTP API with `requests`.** Rejected: the SDK is what the comparison measured, and
  its retries and error types come with it.

### 3. Failures and the key

| What happens | Raised | Code |
|---|---|---|
| `ANTHROPIC_API_KEY` unset or empty | `ConfigError` | `CONFIG_INVALID` |
| `AuthenticationError` or `PermissionDeniedError` (401, 403) | `ModelUnavailableError`, naming the variable | `MODEL_UNAVAILABLE` |
| `NotFoundError`, or a 400 whose message names the model | `ModelUnavailableError`, naming the model | `MODEL_UNAVAILABLE` |
| `RateLimitError`, `InternalServerError` (including 529), `APITimeoutError` or `APIConnectionError`, after the SDK's retries | `ModelUnavailableError`, describing the last problem | `MODEL_UNAVAILABLE` |
| Any other `APIStatusError` | `ModelUnavailableError` with the status | `MODEL_UNAVAILABLE` |
| `stop_reason == "max_tokens"` | `ModelResponseError`: the answer reached the N-token limit | `MODEL_INVALID_RESPONSE` |
| `stop_reason == "refusal"` | `ModelResponseError`: the model declined to answer | `MODEL_INVALID_RESPONSE` |
| No text block | `ModelResponseError` with the stop reason | `MODEL_INVALID_RESPONSE` |

How the key is kept out of output:

- Every message built from a provider error goes through a package `redact`, which shows `***` for
  the key, and is cut to 300 characters.
- `AnthropicModel.__repr__` names only the model, and the key is kept on a private attribute.
- Exceptions are raised `from None`, so the SDK's exception, whose request may carry headers, isn't
  chained into a traceback.
- `-v` shows only `rfc_qa` records, as now. No record includes the request.

**Retries.** The SDK's `max_retries=2` makes three tries, with short exponential backoff that
honours `retry-after`, on 408, 409, 429, 5xx (529 included), timeouts and connection errors. That
fits one person waiting for one answer. The scripts' 85-second schedule suits a batch.

**Refusal as an invalid response.** A refusal comes from a safety classifier, and Haiku 5.5 has no
server-side fallback. It is unlikely on RFC questions, but possible on one about attack techniques.
It isn't "not found", which means the passages lack an answer. A new error code was rejected
because a released value can never be reused. Step 5 can add one if the page needs it.

### 4. The budget takes the active provider's ratio and limit

`_budget_error` receives the active provider's `chars_per_token` and limit, and the limit's setting
name for the message:

- for Anthropic, `1.0` and `max_prompt_tokens`
- for Ollama, `1.9` and `num_ctx`

The sum is unchanged. Only `OllamaModel` checks a reply's prompt size against its window: Anthropic
rejects an oversized prompt with an error rather than cutting it.

Why a bound and not a measurement:

- **The ratio has no decision to inform.** At one token per character, five passages need 9,824
  tokens against the 100,000-token limit. A measurement could only move that further from the
  limit.
- **The bound is safe for this text.** A token is at least one character for ASCII text, which is
  all but 607 characters of the index.
- **Measuring would cost.** It would take 5,261 `count_tokens` calls with the key, and a new mode in
  `count_tokens.py`.

The limit is 100,000, not Haiku's 1M context, because above it every input token is billed at $0.50
per million in place of $0.10. A large `retrieval.limit` then fails as a configuration error rather
than quietly costing five times as much.

**Alternatives:**

- **No budget for Anthropic.** Rejected: a bad limit would show up only in the bill.
- **The 1M window as the limit.** Rejected: it guards nothing that can happen.

### 5. Answer scoring uses the configured step

Without `--answer-model`, `score_answers.py` builds the configured step with the same function
`query()` uses. When it is an `AnthropicModel`:

- it sends the check request, with `check_answer_model` generalised from `HostedModel` to any step
  with a `version`
- it records `answer_provider: "anthropic"`, `answer_model_version`, `answer_reasoning` (`thinking`
  and `effort`), `answer_temperature: null` and `answer_max_tokens`, with no digest
- it passes the step to `query()` as `answer_model`, so the version recorded is the one that
  answered

When the step is an `OllamaModel`, it behaves as now, with the digest.

`ollama_base_url` is still recorded, because the question is still embedded through Ollama.

The check request costs one call. It is the same question and passage the candidates were checked
with.

### 6. The dependency and the model ID

`pyproject.toml` gains `anthropic>=2.20,<3`. The package's other dependencies have no exact pins.
The floor is the version the comparison ran, and the ceiling avoids the next major version.
`httpx2` comes with the SDK. `requirements-dev.txt` keeps `anthropic==2.20.0`, so CI and the
scripts run the measured version.

The comparison recorded the reported version `claude-haiku-5-5`, the same as the ID. Anthropic
offers no dated snapshot for it, so the ID is the pin. Answer scoring records the reported version
on every run, which would show a change.

### 7. Proving the request, then one paid run

**A test, with no call.** For the same messages, schema and limit, `AnthropicModel`'s request
keyword arguments equal `scripts.answer_models.anthropic_request` for the `claude-haiku-5-5`
candidate. If the two ever drift, this test fails.

**One paid run, with the owner's approval at the time.** Answer scoring on the package default, then
the judge, about $0.03 for the answers plus the judge's calls. Haiku 5.5 takes no temperature, so
answers vary between runs. The run is expected near change 7's: about 131 of 274 facts stated, and
20 of 20 out-of-corpus questions declined. A large gap would mean something other than the request
differs, and would be investigated before archiving. The run file is committed under
`eval/experiments/switch-answer-model/` as the first run on the package default.

## Risks / Trade-offs

- **[A query needs the network, a key and Anthropic's availability]** → `provider = "ollama"` is the
  fallback, one line away. Every failure is a clear `MODEL_UNAVAILABLE` or `CONFIG_INVALID`.
- **[Questions and passages go to Anthropic]** → The README says so. The passages are public RFCs.
  The questions are the user's own.
- **[Haiku's answers vary between runs]** → Scoring runs record the version, and comparisons use the
  sign test over questions, not single answers. The proof that the request is unchanged is the test
  in Decision 7, which is deterministic.
- **[A burst of 529s stops a scoring run after three tries]** → The run file keeps every question
  answered. A rerun costs cents. The longer schedule stays for `--answer-model` runs, which are the
  comparisons.
- **[The SDK logs a request]** → It logs only through its own logger, which `-v` doesn't show. A test
  runs `rfc-query -v` with a fake client and a known key, and checks that neither output contains
  it.
- **[A public link could run up a bill]** → Not reachable before step 8, whose guardrails (rate
  limits, a spending cap) come before the link.
- **[A refusal on a legitimate question]** → It is reported as a distinct message, and change 9 or
  step 5 can decide whether to show it differently.

## Migration Plan

- **No compatibility handling.** An earlier `query.toml` fails like any invalid configuration,
  naming the first missing value. The owner ruled compatibility out at this stage.
- **Rollback:** set `provider = "ollama"`, or revert the merge commit. No index or data format
  changes, so the index needs no rebuild.
