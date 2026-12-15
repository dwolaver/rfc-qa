# Tasks

Work on a branch `add-answer-without-rfcs` from an up-to-date `main`. No test calls a provider, and
task 5.2 is the only paid call. Nothing here grades an answer or changes judging, scoring, the
evaluation scripts, the golden set or the baselines.

## 1. The model steps

- [x] 1.1 In `src/rfc_qa/generation/answer_generator.py`, add `MemoryModel` and `PlainReply`, and
  `OllamaModel.answer_plain` (design: "A second protocol and a second method"), leaving `answer`'s
  request unchanged. In `tests/generation/test_answer_generator.py`, test:
  - the exact body: one user message, temperature 0, the context window and limit, no `format`;
  - `length` and `stop` as done reasons;
  - blank text, a full context window and an unreachable Ollama;
  - that `answer`'s body is unchanged.

  Verify with `pytest tests/generation/test_answer_generator.py` and `mypy`.
- [x] 1.2 In `src/rfc_qa/generation/anthropic_model.py`, add `AnthropicModel.answer_plain`, and
  update the module's docstring, which says there is one request. In
  `tests/generation/test_anthropic_model.py`, test with fake clients and the mock transport:
  - the exact request: no `system`, no `format`, no temperature, thinking off and the effort;
  - `max_tokens` with and without text, a refusal and no text;
  - a retry, each kind of failure and the key redacted;
  - that `request` and `answer` behave as before, a cut-off query answer still failing.

  Verify with `pytest tests/generation/test_anthropic_model.py` and `mypy`.

## 2. The library

- [x] 2.1 Add `src/rfc_qa/memory_answer.py` with `MemoryAnswer` and `answer_without_rfcs` (design:
  "A separate function in its own module"), and widen `configured_model`'s return type. In a new
  `tests/test_memory_answer.py`, test every scenario of `specs/memory-answers/spec.md`, including no
  index, no request to the fake Ollama under Anthropic, an edited configuration, a supplied model
  and logging that never holds the key. Verify with `pytest tests/test_memory_answer.py
  tests/test_query.py tests/test_logging.py` and `mypy`.
- [x] 2.2 In `docs/library.md`, describe `answer_without_rfcs`: what is sent, the result, the
  cut-off mark, that each call may be paid, and that the answer is for information, has no sources,
  isn't checked and may be wrong. In "Handling errors", `query()` is no longer the only function
  that returns its failures. In `docs/usage.md`, leave the query's cut-off failure as it is. Verify
  with `pytest tests/test_docs.py`.

## 3. The API's state and route

- [x] 3.1 Add the time, size and default-limit constants to `src/rfc_qa/api/limits.py`, and
  `RecentAnswers` in `src/rfc_qa/api/recent.py` (design: "The state lives in one object on the event
  loop"). In a new `tests/test_recent_answers.py`, test on an event loop with shortened limits:
  - expiry with no later request, and no extension by use;
  - the oldest discarded at the size limit, with its timer cancelled;
  - the saved answer discarded with its entry.

  Verify with `pytest tests/test_recent_answers.py`.
- [x] 3.2 Add `memory_answers` and `memory_model` to both `create_app`s, refusing an invalid limit.
  When it is above 0, create the state and have `ask` remember found answers it returns. In
  `tests/test_api.py`, test the refused and accepted values, that nothing is remembered when off,
  and that declined, rejected, failed, timed-out and late answers never are. Verify with
  `pytest tests/test_api.py`.
- [x] 3.3 Register `POST /api/query/{id}/without-rfcs` when enabled, with the checks in the design's
  order, `MemoryAnswerBody`, `MemoryErrorBody` and its two codes. In `tests/test_api.py`, test every
  scenario of the route's requirements in `specs/http-api/spec.md`, using held fake models for:
  - two clicks on one ID, and two IDs racing for the last call;
  - a joiner with its own deadline, and a call saved after the deadline;
  - an entry discarded while its call runs;
  - the limit and busy together, and questions answered after the limit;
  - a body and query string naming another question;
  - failures and bugs that leak no detail.

  Verify with `pytest tests/test_api.py`.
- [x] 3.4 Let `log_request` take timings without a `QueryResponse`, and log the route's outcomes
  (design: "The log counts each paid call once"). Test each outcome, the null figures for saved and
  shared results, the late line for the starter alone, and that a question's line is unchanged.
  Verify with `pytest tests/test_api.py`.
- [x] 3.5 Test the schema: save `main`'s `/openapi.json` to a scratch file and check that the branch
  gives the same with the feature off. Add tests that it has no trace of the route, bodies or codes
  when off, and that when on it adds them and leaves `POST /api/query`, `AnswerBody` and `ErrorBody`
  as they were. Verify with `pytest tests/test_api.py` and the comparison.
- [x] 3.6 In `docs/api.md`, add a section on answers without the RFCs:
  - the request, an example body, and that the configuration is read at the click;
  - the two errors, the 15 minutes and 1,000 answers, what counts and what resets the limit;
  - that the limit doesn't cover `/api/query`;
  - that the text is for information, unchecked and to be shown as text, never as HTML;
  - the new log outcomes, and that questions are held in memory while the feature is on.

  Where it says a visitor can quote an ID, add that while the feature is on the ID gives access to
  an answer to that question for 15 minutes. Verify with `pytest tests/test_docs.py`.

## 4. The command

- [x] 4.1 Add `--memory-answers` to `rfc-serve`, whole numbers of 0 or more, default 0, and pass it
  to `create_app`. Test the default, a value, refused values with status 2, `--help` without the
  extra, and that an edited `query.toml` doesn't change the limit. Verify with
  `pytest tests/test_api.py`.
- [x] 4.2 In `docs/api.md`, add the flag to the table, and how to compare by hand: start with a
  small limit, ask, then post to the ID's route, with `curl` or the page at `/docs`. Say that the
  key is needed by the server's process for as long as it runs, so to stop it afterwards. Verify
  with `pytest tests/test_docs.py`, and by running the documented `curl` commands in task 5.1.

## 5. Integration and project records

- [x] 5.1 Check end to end with no paid call: run `rfc-serve` on the real index with a scratch
  configuration whose provider is `ollama` with `llama3.2`, `--memory-answers 1` and no provider key
  in its environment. By `curl`, get a found answer, its answer without the RFCs, the saved one
  again, the limit's error for a second ID, and with the server restarted without the flag, 404
  `NOT_FOUND`. Stop the server, and report the output to the owner.
- [x] 5.2 With the owner's approval at the time, make one real call of `answer_without_rfcs` to
  Anthropic, with a scratch configuration whose `max_answer_tokens` is 32 and a question that needs
  more. The key goes to that one process only, and is never exported. Verify that the plain request
  is accepted and the result is marked cut off, and report the text and tokens to the owner. Don't
  grade it. If the request is refused, stop and revise the design.
- [x] 5.3 Check that the measured system is untouched: with a fake model, the messages, schema and
  request of `query()` for all 100 golden questions are byte-identical to `main`'s, and
  `git diff --exit-code main -- scripts eval tests/scripts docs/evaluation.md docs/baselines.md` is
  clean.
- [x] 5.4 Update `docs/roadmap.md`:
  - mark change 3 and step 5 complete, saying that it ships switched off, for information;
  - say that the ID and the limit narrow this path but don't prevent open chat;
  - remove "One golden-set run through it measures the difference";
  - under "Decisions for later", add "By step 6: ship or disable the answer without the RFCs".

  Mark step 5 complete in both roadmap diagrams, here and in `README.md`, and update the README's
  line for `docs/api.md`. Verify with `pytest tests/test_docs.py`.
- [x] 5.5 Add the changelog entry under `[Unreleased]`, in Added: answers without the RFCs in the
  library and, switched off by default, the API, with the flag, the limit and that they are for
  information. Verify with `pytest tests/test_docs.py`.
- [x] 5.6 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill:
  - the overview, the HTTP workflow and its diagram, with the new route and state;
  - the public and internal interfaces: the function, result, protocol, methods, state, models,
    constants, flag, codes and log outcomes;
  - a key decision with status `New` and Last reviewed `-`, linking this change's design: a separate
    path, off by default, with a per-process limit and memory. Its assumptions are one process, a
    server that isn't public, and that the answers are for information only;
  - set the row "`rfc-serve`'s API calls `query()` unchanged" to `Review needed`, with the reason
    that an optional route now calls the model without `query()`.

  Reword no existing row and leave the check line unchanged. Verify every name the edits add against
  the code, and run `pytest tests/test_docs.py`.
- [x] 5.7 Run `RFC_QA_INSTALL_TESTS=1 pytest` on Python 3.12 and 3.14, `pre-commit run --all-files`
  and `openspec validate add-answer-without-rfcs --strict`, and check that no changed file names a
  home directory or holds a key. Verify that all pass.

## Workflow follow-up

- Open a pull request from `add-answer-without-rfcs`, when the owner asks. The `test`, `quality` and
  `secrets` checks must pass, and `archive-check` is expected to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes
  are made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete. The
  archive syncs the delta specs: `memory-answers`, `answer-generation` and `http-api`. In the same
  commit, it repoints ARCHITECTURE.md's link to this change's design to the archived design.
- The repository owner then merges as long as CI still passes, so the code, spec and archive land as
  one commit on `main`.
- Whether to ship or disable the feature is the owner's decision by step 6, and doesn't hold up the
  archive or the merge.
