# Design

## Context

See proposal.md for why. The current state that shapes the approach:

- **The judge client.** `scripts/judge_answers.py` (about 1,070 lines) sends each fact to Ollama's
  `/api/chat` with the verdict schema in `format`, at temperature 0 with `num_ctx` 4096 and
  `num_predict` 200. `_post_chat` is its only network call, and the tests replace it.
  `model_digest`, from `scripts/score_answers.py`, confirms the model is pulled and returns its
  digest before the first fact.
- **The default judge.** `DEFAULT_JUDGE` is `None`, so `--judge-model` is required. The judged file's
  first line records `judge_model`, `judge_model_digest` and `ollama_base_url`. `compare` prints the
  digest's first 12 characters.
- **The bar.** `AGREEMENT_BAR` is 85/100 and `RECALL_BAR` 80/100, in `Comparison.passes`. On the
  v0.4.0 rescore sheet (51 stated, 184 missing, 24 contradicted) that means at least 221 of 259 facts
  agreed and at least 20 of 24 contradictions caught.
- **The sheet still matches the golden set.** `grades` on the v0.4.0 rescore sheet checks every
  fact's wording against `eval/golden.toml`, so a passing `grades` run shows the sheet can be
  compared.
- **The candidates, checked against each provider's own docs on 2026-12-12:**

  | Order | Model ID | Status | Structured output | Reasoning |
  |---|---|---|---|---|
  | 1 | `mistral-large-4-0` (v26.10) | GA | `json_schema`, strict | Always on; `reasoning_effort` `low`, `medium` or `high`, default `high` |
  | 2 | `qwen4-max`, no dated snapshot | GA, Singapore and other regions | `json_schema`, strict | `enable_thinking` default `true`; temperature default 1.0 when thinking |
  | 3 | `deepseek-v4-pro` (reports DeepSeek-V4-Pro-0813) | Current | `json_object` only, needs "json" and an example in the prompt | On by default; temperature has no effect when thinking |

  Mistral's model page called the model GA, where a third-party guide said public preview. Mistral's
  release note of 2026-10-29 says `reasoning_effort` no longer accepts `none`.

## Goals / Non-Goals

**Goals:**

- Run any of the three candidates as a judge, with the same judge prompt and verdict rules as an
  Ollama judge.
- Record enough in each judged file to tell which model, at which reported version and with which
  reply format, gave its verdicts.
- Calibrate in a fixed order with a fixed setup per candidate, so nothing is tuned to pass.

**Non-Goals:**

- Running several judges and combining their verdicts.
- Judging in parallel. Each fact is still one request after another.
- Any judge for the package itself. The judge stays in `scripts/`.
- Calibrating the gap fact's wording on its own. The v0.4.0 rescore sheet grades gap facts like any
  other fact, so they count in the bar, but they aren't reported separately.

## Decisions

### 1. Each candidate runs as its vendor ships it

A hosted judge's request sets no temperature, no reasoning effort and no token limit. Mistral reasons
at `high`, and Qwen and DeepSeek think. The owner chose this on 2026-12-12, before any run.

- The setup is fixed before calibration, so it can't be tuned to make a judge pass.
- The local judges failed by reading facts into short answers. A model that reasons first is likelier
  to check what the answer itself says.
- **No token limit**, because reasoning tokens count against it on these APIs, and Qwen's
  structured-output guide says not to set one. A verdict and one sentence are short anyway.
- **Alternative: the least reasoning each allows** (Mistral `low`, Qwen and DeepSeek with thinking
  off, at temperature 0). It's closer to how the local judges ran, and cheaper. But Mistral can't turn
  reasoning off, so the three wouldn't run alike, and none of them would be repeatable anyway.
- **Alternative: try the default, then the least reasoning, for each model.** That's two judges per
  model on the same grades, which is the best-of-several choice the fixed order exists to avoid.

### 2. Every hosted judge is calibrated twice

A hosted judge is judged twice on the v0.4.0 rescore run, and passes only if both runs pass. The
owner chose this on 2026-12-12, in place of the proposal's rule of two runs only when temperature 0
can't be set.

- None of the three can be made repeatable: Mistral always reasons, and the others think with
  temperature unset. Even at temperature 0, a hosted API doesn't promise the same reply twice.
- The calibration results report how many of the 259 verdicts changed between the two runs. That
  shows how far one judged run of a candidate answer can be trusted.
- The second run is made only after the first passes. A failed first run ends that candidate.

### 3. A provider table in a new module beside the judge

`scripts/hosted_judge.py` holds the providers, the request and reply handling and the retries.
`judge_answers.py` builds the messages, reads the verdicts and sends the check request, calling the
module for a hosted judge and keeping its Ollama path unchanged. The module imports nothing from the
judge script, so the prompt and verdict rules stay in one place without an import cycle. The judge
script is already about 1,070 lines, and the hosted client has its own network seam, `_post`, which
the tests replace.

| Provider | Default address | Address variable | Key variable | Reply format |
|---|---|---|---|---|
| `mistral` | `https://api.mistral.ai/v1` | `RFC_QA_MISTRAL_BASE_URL` | `MISTRAL_API_KEY` | `json_schema`, strict |
| `qwen` | none | `RFC_QA_QWEN_BASE_URL` | `DASHSCOPE_API_KEY` | `json_schema`, strict |
| `deepseek` | `https://api.deepseek.com` | `RFC_QA_DEEPSEEK_BASE_URL` | `DEEPSEEK_API_KEY` | `json_object`, with a format line |

- **Qwen has no default address.** Model Studio's docs give a per-workspace Singapore address,
  `https://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1`, so the owner sets it.
  A default would send requests to a region nobody chose.
- **The key variables are the vendors' own names**, so a key already set for the vendor's tools works.
  The address variables carry the project's prefix, as `RFC_QA_DATA_DIR` does.
- **Requests use `requests`, already a dependency,** against `<address>/chat/completions` with a
  bearer key. The OpenAI SDK would add a dependency for one call shape.
- **Strict schemas need `additionalProperties: false`,** so the hosted request sends a copy of
  `_VERDICT_SCHEMA` with it added. The Ollama request doesn't change.
- **Not through an aggregator**, as the proposal says: each address is the vendor's own.

### 4. DeepSeek alone gets a format line

DeepSeek's JSON mode needs the word "json" and an example in the prompt. Its request gets one more
system message after the judge prompt:
`Reply with JSON only, in this form: {"verdict": "stated", "reason": "One sentence."}`.
The owner chose this on 2026-12-12.

- The judge prompt's grading wording, and every other provider's messages, stay as they are. The
  results say that DeepSeek's requests had the line.
- The spec scenario "Same request as an Ollama judge" allows this one line for a provider without
  JSON Schema.
- **Alternative: drop DeepSeek.** If Mistral and Qwen both failed, there would be no judge to try.
- **Alternative: DeepSeek through Alibaba's `json_schema`.** That would be DeepSeek's model on
  another vendor's hosting, which the direct-call rule excludes.

### 5. The judge is named by a provider and a model

`judge` gains `--judge-provider`, one of `ollama`, `mistral`, `qwen` or `deepseek`.

- With neither flag, the default judge is used, provider and model.
- `--judge-model` alone means Ollama, so every documented command still works.
- `--judge-provider` without `--judge-model` is refused.

`DEFAULT_JUDGE` becomes a `Judge(provider, model, version)`, or `None`. `version` is the reported
model version it was calibrated with: a digest for Ollama, or the provider's `model` field.

- **Alternative: `provider:model` in one flag.** Ollama names already use `:` (`qwen2.5:14b`) and can
  use `/`, so there's no safe separator.

### 6. A check request before the first fact

Before writing the judged file, a hosted judge gets one request about a fixed example: a two-line
answer that plainly states its fact. Any verdict passes, since the check is about the reply, not the
grade.

- **It confirms everything that would otherwise fail on the first fact:** the key, the model, the
  reply format and that the reply parses.
- **Its reply's `model` field is the version recorded** in the judged file's first line, which is
  written before any fact.
- **It isn't `GET /models`**, which most providers offer but which neither tests the reply format nor
  reports the served version.
- **When the default judge is used,** a version different from `DEFAULT_JUDGE.version` is reported
  before the first fact (the spec's warning), and judging goes on.

The cost is one request per judged run.

### 7. Retries, timeouts and errors

| Reply | What happens |
|---|---|
| 429, 500, 502, 503 or 504, a timeout or a dropped connection | Tried up to 4 times, waiting 5, 20 and 60 seconds, or the `Retry-After` value, in seconds or as an HTTP date, when it's shorter than 120 |
| 401 or 403 | Stops: the key was rejected, or the plan doesn't include the model |
| 404, or 400 whose error text mentions the model | Stops: the provider doesn't have the model |
| Any other non-200 | Stops, with the provider's error message |
| 200 that isn't a verdict | `judge-error` for that fact, as for Ollama |

A reasoning model at Mistral replies with `content` as a list of chunks: a `thinking` chunk with its
reasoning, then `text` chunks with the reply. Only the `text` chunks are read, so the reasoning
never reaches the verdict parser or the judged file. The first check request on 2026-12-12 found
this.

- **The timeout is 300 seconds per request,** in the module. Reasoning at `high` can take a minute.
  The query configuration's timeout is set for `llama3.2`'s answers.
- **Stopping keeps the questions already saved,** as an Ollama judge does, since `run_judge` already
  catches `JudgingError`.
- **A provider's error text has the key taken out** before it is shown, in case a provider repeats
  the key it was sent, and before it is cut to length, so no part of the key is left. A check reply
  that isn't a verdict is shown the same way.
- **A default judged file isn't replaced when another provider's judge wrote it.** The default name
  comes from the model alone, as before, so the committed judged files keep their names. Two
  providers can serve the same model name, so judging refuses, before the check request, when the
  default file's first line names another provider. A first line that names none is an Ollama
  judge's. A file named with `--output` is replaced, as before.

### 8. What the judged file records

A hosted judge's first line has:

- `judge_provider` and `judge_model`;
- `judge_model_version`, from the check request;
- `judge_base_url` and `judge_reply_format` (`json_schema` or `json_object+format-line`);
- `judge_model_digest` as `null`.

An Ollama judge's line gains `judge_provider: "ollama"` and is otherwise unchanged. A file without
`judge_provider` is read as an Ollama judge's. `compare` prints the version where it printed the
digest.

### 9. The key never leaves the request

The key goes only into the `Authorization` header.

- Error messages are built from the status code and the provider's error text, never from the
  request.
- Debug logging names the provider, model and fact, as the Ollama path does.
- A test runs a hosted judge with `-v` and a recognizable fake key, and checks that the key appears
  in no output, log record or judged file.

### 10. Calibration order and what's committed

For Mistral, then Qwen, then DeepSeek, stopping at the first that passes:

1. Judge the v0.4.0 rescore run, `eval/baselines/v0.4.0/answers-20261209T013830Z.jsonl`, and compare
   with its sheet.
2. If it passes, judge it again to a second file and compare that too.
3. Judge the v0.3.0 calibration run once, for information.

- **The judged files are committed** beside the runs they judge, as the local judges' are in
  `eval/calibration/`. The second v0.4.0 run is named `<run>.judged-<model>.2.jsonl` with `--output`.
- **The passing judge becomes `DEFAULT_JUDGE`,** with the version both runs reported. If the two runs
  reported different versions, it isn't made the default: the calibration didn't measure one model.

## Risks / Trade-offs

- **[The judge is calibrated on `llama3.2`'s short answers, but will grade three larger models'
  longer answers.]** → This is accepted, because no hand-graded set of long answers exists yet.
  Change 9's release baseline hand-grades the winner's answers, and comparing them with the judge's
  verdicts shows whether the judge holds on long answers. The docs say so.
- **[`qwen4-max` has no dated snapshot, so Alibaba can change the model behind the name.]** → The
  judged file records the reported version, and judging with the default judge warns when it changes.
  Mistral is pinned to `mistral-large-4-0`.
- **[24 contradictions is a small sample.]** Passing needs 20, and one verdict more or less can decide
  it. → The bar was fixed before any hosted judge ran, and two runs must both pass.
- **[Reasoning at `high` is slow.]** A judged run of 259 facts may take one to three hours. → Each
  question is saved as it finishes, so a stopped run keeps its work. Calibration is a one-off run.
- **[DeepSeek's JSON mode can return blank content.]** → A blank reply is a `judge-error`, which counts
  as a disagreement. The check request catches a judge that does it every time.
- **[Cost is higher than the proposal's figure.]** With reasoning at the default, a run of 259 facts
  is about $1 to $4, depending on reasoning length. Two runs, a v0.3.0 run and the check requests for
  all three candidates come to under about $20 at most. → The proposal's cost line is updated.
- **[Data leaves the machine.]** → Only public RFC text, `llama3.2`'s answers and golden-set questions
  are sent. Qwen's requests go to Singapore, and DeepSeek's, if it runs, to China, as the proposal
  says.

## Migration Plan

Nothing to migrate.

- Judged files from before this change are read as Ollama judges'.
- Every existing command works unchanged.

To roll back, revert the change. `DEFAULT_JUDGE` goes back to `None`, and the committed judged files
stay readable.
