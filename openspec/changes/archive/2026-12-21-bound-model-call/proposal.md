# Proposal

## Why

The Anthropic SDK's timeout limits each wait on a connection, not the whole call. So a reply that
trickles holds its question's slot for as long as it trickles. Change 3 measured this on Cloud Run:
a reply that sent a byte every 20 seconds held a slot for 624 s, past the 436 s bound the server
states at startup. A few such replies could keep the public service busy for many minutes. And an
answer that ends after the visitor's 504 is thrown away. Step 8 needs every slot freed within a
known time before the link is guarded and made public, so this is change 4, before change 5.

## What Changes

- **A deadline on the whole Anthropic call:** `llm.anthropic.deadline_seconds` in `query.toml`, 30 s
  in the packaged configuration. It covers every try and every wait between tries. When it passes,
  the call is stopped and its connection closed, and the question fails with `MODEL_UNAVAILABLE`.
  The message names the setting. It applies wherever the configured Anthropic model answers: the
  server, the CLI, the evaluations that use the pipeline, and answers without the RFCs.
- **Each try waits 15 s, not 60:** `llm.anthropic.timeout_seconds` drops to 15, so that a hung
  connection gets a real retry inside the deadline. The slowest answer on record took 5.5 s.
- **The stated bound becomes 270 s:** twice the Ollama timeout, plus the deadline. The startup
  line's caveat now covers only the local Ollama calls, which keep their per-read timeouts.
- **The image tests prove it** with the real SDK against the fake Anthropic's chunked trickle: the
  question fails, and its slot is free again, at the deadline.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `answer-generation`: a deadline on the whole call to Anthropic's API, configured and checked
  with the other settings, and a failure that names it. Retries happen only within the deadline.
- `http-api`: the bound stated at startup is twice the Ollama timeout plus the Anthropic deadline,
  270 s with the packaged configuration, and the caveat about trickling replies covers only Ollama.

## Impact

- **Code:** `src/rfc_qa/generation/anthropic_model.py` makes the call under the deadline;
  `src/rfc_qa/query.py` reads and checks the setting; `src/rfc_qa/api/limits.py` works out the new
  bound; `src/rfc_qa/config/query.toml` gains the setting and the shorter try.
- **Tests:** the fakes that replace the SDK's client, the bound's tests, and an image test of a
  trickling reply.
- **Docs:** `ARCHITECTURE.md`, `CHANGELOG.md`, and `docs/roadmap.md` when the change is done.
- **No new dependency.** The SDK's async client is part of the `anthropic` package already pinned.
- **Out of scope:** the Ollama calls, and `scripts/answer_models.py`, whose own clients compare
  hosted models outside the pipeline.
