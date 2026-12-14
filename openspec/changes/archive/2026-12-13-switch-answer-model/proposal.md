# Proposal

## Why

Change 7 compared three hosted models and chose Claude Haiku 5.5. It stated 131 of 274 key facts
against 96 for `gpt-5.4-mini` and 77 for `gemini-3.5-flash-lite`, beat both by the sign test, and the
owner's hand grades confirmed the win. It is also the cheapest per question. The package still
answers with the local `llama3.2`, which stated 55. Abstention (change 9) and the release baseline
(change 10) are tuned and measured on the model that serves answers, so the package switches first.

Change 7 kept the candidates' backends in `scripts/` so that the package would never hold a backend
it was going to remove. This change puts only the winner's backend in the package.

## What Changes

- **BREAKING: `query()` and `rfc-query` answer with Claude Haiku 5.5 by default.** The packaged
  `query.toml` sets `llm.provider = "anthropic"`. A query needs `ANTHROPIC_API_KEY` set and network
  access to Anthropic's API, as well as Ollama, which still embeds every question. Without the key, a
  query fails with the configuration error code before anything is sent.
- **Ollama stays an answer provider.** `llm.provider = "ollama"` answers with `llama3.2` as before,
  for local runs and tests.
- **BREAKING: `query.toml` changes shape.**
  - A new `[ollama]` section holds Ollama's address and timeout. They are used to embed each question,
    and to answer when the provider is Ollama. `OLLAMA_BASE_URL` replaces `ollama.base_url`.
  - `[llm]` keeps `provider` and `max_answer_tokens`.
  - `[llm.anthropic]` holds the model, its effort, a timeout, a characters-per-token bound and a
    prompt limit.
  - `[llm.ollama]` holds the model, `num_ctx` and its measured characters per token.
  - Both provider sections are checked whichever is in use, so switching is one line.

  An earlier `query.toml` isn't converted or recognized. It fails like any invalid configuration.
- **The settings are the ones change 7 measured:** thinking off, effort low, no temperature, the
  package's prompt and answer schema through Anthropic's structured output, and the 512-token answer
  limit.
- **The prompt budget uses a bound for Anthropic, not a measurement.** Each passage counts as one
  token per character, against a 100,000-token prompt limit, the size above which Haiku's input price
  rises from $0.10 to $0.50 per million tokens. Five passages need about 9,800 tokens.
- **Anthropic's failures map onto the existing error codes:**
  - A missing key gives `CONFIG_INVALID`.
  - A rejected key, an unknown model, or an API still busy or unreachable after the SDK's two
    retries gives `MODEL_UNAVAILABLE`.
  - An answer cut off at the token limit, or a refusal, gives `MODEL_INVALID_RESPONSE`, each with
    its own message.

  The key never appears in a response, a message, a log or a `repr`.
- **Answer scoring records the configured provider.** A run without `--answer-model` now answers
  with the configured model. For Anthropic, it sends the check request first and records the reported
  version, settings and token counts, as for a candidate. Such a run is paid, about $0.03 for the 100
  questions.
- **`scripts/count_tokens.py` counts with the Ollama answer model** in `[llm.ollama]`, because
  Claude's tokenizer isn't reachable through Ollama.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `answer-generation`:
  - The configuration names an answer provider, Anthropic by default or Ollama, with a section for
    each and Ollama's address in its own section.
  - The prompt budget uses the active provider's ratio and limit.
  - Anthropic's key, retries, refusals and cut-off answers are handled.
  - Timings report no model load or cold start for a hosted model.
- `answer-evaluation`:
  - Answer scoring with the configured model works for either provider.
  - The check request, key handling and token records that a hosted candidate has apply to a
    configured Anthropic model too.

## Impact

- **Code:**
  - `src/rfc_qa/query.py`: config loading, the budget, choosing the backend.
  - `src/rfc_qa/generation/`: a new Anthropic backend beside `OllamaModel`.
  - `src/rfc_qa/config/query.toml`.
  - The scripts that read the Ollama address from the query configuration: `score_answers`,
    `count_tokens`, `compare_embeddings`, `compare_chunk_sizes` and `score_retrieval`.
  - `rfc-search`.
  - The tests use a fake SDK client. `scripts/answer_models.py` doesn't change.
- **Dependencies:** `anthropic>=2.20,<3` becomes a package dependency. `requirements-dev.txt` keeps
  its exact pin.
- **Secrets:** `ANTHROPIC_API_KEY` is read from the environment only. CI never calls Anthropic.
- **Data:** each question and its retrieved passages, from public RFCs, are sent to Anthropic.
- **Cost:** about $0.0003 per question at list prices on 2026-12-12. The check at the end is one paid
  scoring run and one judge run, with the owner's approval at the time.
- **Clouds:** Anthropic's own API, reachable from any cloud with the key as a secret. Claude through
  Bedrock or Vertex is left to step 8, which chooses the two providers.
- **Docs:**
  - `README.md`: setup needs the key; questions and passages go to Anthropic.
  - `docs/configuration.md`, `docs/library.md`, `docs/usage.md` and `docs/evaluation.md`.
  - `docs/roadmap.md`: the bound in place of a measurement, and the clouds.
  - `ARCHITECTURE.md`: the configuration, the backend, the error codes and a key decision.
  - `CHANGELOG.md`: Changed, breaking.
- **Out of scope:**
  - Abstention and grounding, which is change 9.
  - Bedrock and Vertex.
  - Any change to the prompt, the answer schema, retrieval or the judge.
  - A new error code for refusals.
  - A version bump, which comes with the release in change 10.
