# Tasks

## 1. The configuration's new shape

- [x] 1.1 Rewrite `src/rfc_qa/config/query.toml` in the layout of design Decision 1: `[retrieval]`,
  `[ollama]`, `[llm]` with `provider = "anthropic"`, `[llm.anthropic]` and `[llm.ollama]`. Comment
  each section and setting as the packaging spec requires, including why `chars_per_token` is a
  bound for Anthropic and why the prompt limit is 100,000. Verify that the file parses with
  `tomllib`, and that `tests/` checks its comments as before.
- [x] 1.2 In `src/rfc_qa/query.py`, load the new layout:
  - `QueryConfig` gains `ollama`, `provider` and `anthropic`.
  - `model` stays the Ollama `ModelSettings`, built from `[llm.ollama]`, `[ollama]` and `[llm]`.
  - `embedding_service` reads `ollama`.
  - Both provider tables are validated on every load, and `effort` must be `low`, `medium` or `high`.

  Verify with tests for the spec's "Configure the model and retrieval" scenarios: Anthropic by
  default, an unknown provider, an invalid unused table, a missing `llm.anthropic.chars_per_token`,
  and `OLLAMA_BASE_URL` replacing `ollama.base_url`.
- [x] 1.3 Move every reader of `config.model.base_url` and `config.model.timeout_seconds` to
  `config.ollama`: `rfc-search`, `scripts/count_tokens.py`, `scripts/compare_embeddings.py`,
  `scripts/compare_chunk_sizes.py`, `scripts/score_retrieval.py` and `scripts/score_answers.py`'s
  `ollama_base_url`. `count_tokens.py` counts with the model in `[llm.ollama]`, and says so in its
  docstring and output. Verify with `git grep "model.base_url\|model.timeout_seconds"` finding no
  reader outside `ModelSettings`, and with their existing tests passing on test configurations
  updated to the new layout.
- [x] 1.4 Update `docs/configuration.md`'s query settings for the new layout, the provider switch,
  the bound and the prompt limit, and `OLLAMA_BASE_URL` now replacing `ollama.base_url`. Update ARCHITECTURE.md's `query.toml` table, its `OLLAMA_BASE_URL` row and its
  description of config loading. Verify with `pytest tests/test_docs.py`.

## 2. The dependency

- [x] 2.1 Add `anthropic>=2.20,<3` to `pyproject.toml`'s dependencies (design Decision 6), keeping
  `anthropic==2.20.0` in `requirements-dev.txt`. Verify that `pip install -e .` succeeds in the venv,
  and that `RFC_QA_INSTALL_TESTS=1 pytest tests/test_install.py` installs the wheel with the SDK and
  passes.

## 3. The Anthropic backend

- [x] 3.1 Add `src/rfc_qa/generation/anthropic_model.py` with `AnthropicModel` (design Decision 2):
  - the client built with `max_retries=2` and the configured timeout, through one function the tests
    replace
  - the request of Decision 2, with the strict answer schema built in the package
  - the reply read into `ModelReply`, with no load time
  - `version` taken from `response.model`

  Verify with a test that, for the same messages, schema and limit, its request equals
  `scripts.answer_models.anthropic_request` for the `claude-haiku-5-5` candidate. Further tests with
  a fake client check that the text, the token counts and the version are read.
- [x] 3.2 Map the failures as in design Decision 3, with a package `redact`, a `__repr__` that names
  only the model, and exceptions raised `from None`. Verify with fake-client tests for:
  - 401, 403, 404, and a 400 naming the model
  - 429 and 529 after the retries, a timeout, and a dropped connection
  - `stop_reason` `max_tokens` and `refusal`, and a reply with no text

  Further tests check the error code each failure becomes, its message, and that the key isn't in
  any message, even when the provider's error repeats it.
- [x] 3.3 Describe `anthropic_model.py` in ARCHITECTURE.md's module reference, beside
  `answer_generator.py`. Verify with `pytest tests/test_docs.py`.

## 4. `query()` answers with the configured provider

- [x] 4.1 In `src/rfc_qa/query.py`, build the configured step, `OllamaModel` or `AnthropicModel` with
  the key from `ANTHROPIC_API_KEY`, after the budget check and before retrieval. A missing key raises
  `ConfigError`, which becomes `CONFIG_INVALID`. A supplied `answer_model` still takes precedence.

  Verify with tests for the spec's "Answer with Claude through Anthropic's API" and "Read Anthropic's
  key from the environment only" scenarios:
  - the default configuration answers through a fake Anthropic client
  - `provider = "ollama"` never builds the Anthropic client and needs no key
  - a missing key fails before retrieval and sends nothing
- [x] 4.2 Give `_budget_error` the active provider's ratio and limit (design Decision 4). Keep the
  prompt-size check in `OllamaModel` only. Verify with tests for the spec's "Keep the prompt within
  the context window" scenarios, including Anthropic's 9,824 tokens against 100,000 and a
  `retrieval.limit` that exceeds it.
- [x] 4.3 Verify timings for an Anthropic answer, with a test for the spec's "Anthropic answer"
  scenario: prompt and answer tokens from the reply, the call's time as the generation time, no load
  time and no cold start.
- [x] 4.4 Verify that the key stays out of `rfc-query`'s output, with a test that runs it with `-v`,
  a fake client and a known key, through a success, a refused key and a server error, and checks
  that neither standard output nor standard error contains the key.
- [x] 4.5 Update the documents a user reads first:
  - **`README.md`:** the approach line naming the answer model, and the quick start's
    `ANTHROPIC_API_KEY` and the Ollama models still needed. Say that each question and its passages
    are sent to Anthropic, and that `provider = "ollama"` answers locally.
  - **`docs/usage.md` and `docs/library.md`:** the key, the new failure messages, and the timings
    with no cold start for Anthropic.

  Verify with `pytest tests/test_docs.py`.
- [x] 4.6 Update ARCHITECTURE.md's query flow, its diagram's budget and model steps, its error-code
  table (`MODEL_UNAVAILABLE`, `MODEL_INVALID_RESPONSE` and `CONFIG_INVALID` for Anthropic) and its
  description of `query()`. Verify with `pytest tests/test_docs.py`.

## 5. Answer scoring and the other scripts

- [x] 5.1 In `scripts/score_answers.py`, without `--answer-model`, build the configured step with
  `query()`'s function (design Decision 5). For an `AnthropicModel`:
  - send the check request, with `check_answer_model` generalised to any step with a `version`
  - record `answer_provider`, `answer_model_version`, `answer_reasoning`, `answer_temperature` and
    `answer_max_tokens`, with no digest
  - pass the step to `query()`

  An `OllamaModel` run behaves as before. Verify with tests for the answer-evaluation spec's
  scenarios: the configured Anthropic model recorded, checked, its key rejected, its key not set, and
  its tokens recorded. Also verify that an Ollama-configured run's first line is unchanged.
- [x] 5.2 Update `docs/evaluation.md`:
  - a default scoring run now answers with the configured model, and with Anthropic it costs about
    $0.03 and needs the key
  - `count_tokens.py` counts with the Ollama answer model
  - the context budget's description uses the active provider's ratio and limit

  Verify with `pytest tests/test_docs.py`.

## 6. The record

- [x] 6.1 In `docs/roadmap.md`, mark change 8 complete with its outcome. Replace "measured with
  `scripts/count_tokens.py`" with the bound and the prompt limit and why, and say that it works from
  any cloud through Anthropic's own API, with Bedrock or Vertex left to step 8. Verify with
  `pytest tests/test_docs.py` and by reading step 4 through.
- [x] 6.2 In ARCHITECTURE.md's key decisions:
  - **Add, with status New:** the package answers through Anthropic's SDK by default, with an
    `[ollama]` section and a table per provider, a 1.0 bound and a 100,000-token prompt limit, the
    SDK's two retries, and refusals as invalid responses. Link this change's design.
  - **Set to Review needed, each saying what changed:** the decisions on calling Ollama's
    `/api/chat` with `requests`, the `P1` labels (whose assumption names `llama3.2`), the prompt
    budget, the cold start, and one Ollama serving both models.

  Leave Current, Last reviewed and the check line unchanged. Verify with `pytest tests/test_docs.py`.
- [x] 6.3 Add to `CHANGELOG.md` under `[Unreleased]`, Changed:
  - **Breaking:** `rfc-query` and `query()` answer with Claude Haiku 5.5 by default, which needs
    `ANTHROPIC_API_KEY`, with `provider = "ollama"` to answer locally.
  - **Breaking:** `query.toml`'s new layout.
  - A default scoring run answers with the configured model.

  Verify that the entries sit under the existing headings.

## 7. The check on the real API

- [x] 7.1 With the owner's approval at the time, run `scripts/score_answers.py` on the package
  default with `ANTHROPIC_API_KEY` set, then the judge on that run. Compare with change 7's Haiku
  run: facts stated, out-of-corpus questions declined, errors and median latency. Expect about 131 of
  274 facts and 20 of 20 declined. Report a large gap to the owner before going on. Save the run and
  the judged file under `eval/experiments/switch-answer-model/`, and add a short note with the
  comparison to `docs/evaluation.md`'s Haiku section. Verify that `grep` finds no home directory or
  key in the committed files.

## 8. Final checks

- [x] 8.1 Run `RFC_QA_INSTALL_TESTS=1 pytest`, `pre-commit run --all-files` with the venv on `PATH`,
  and `openspec validate switch-answer-model --strict`. Verify that all pass, that no CI workflow
  sets `ANTHROPIC_API_KEY` or calls a provider, and that no committed file names a home directory or
  holds a key.

## Workflow follow-up

- Work on the branch `switch-answer-model`. Open a pull request with the check run's result in its
  description. The `test`, `quality` and `secrets` checks must pass, and `archive-check` is expected
  to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes are
  made in this change, before the archive.
- Archive the change on the same branch as the last step, which syncs its delta specs into
  `answer-generation` and `answer-evaluation` and makes the change complete. In the same commit,
  repoint ARCHITECTURE.md's link to this change's design to the archived design.
- The repository owner then merges as long as CI still passes, so the code, spec and archive land as
  one commit on `main`.
