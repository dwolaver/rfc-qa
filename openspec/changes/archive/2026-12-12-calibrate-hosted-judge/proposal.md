# Proposal

## Why

Step 4's next change chooses the hosted model that will answer in the cloud. The owner decided on
2026-12-11 to compare three candidates, one each from Anthropic, OpenAI and Google, through each
vendor's own API. Comparing them on whether their answers are right needs key facts graded for every
candidate. That is about 260 facts per run, about 780 for three, where the owner's grading budget is
about 300 per baseline. A judge model would grade them, but no local judge has passed calibration:
`qwen2.5:14b`, `gemma3:12b` and `gemma3:27b` all marked facts `stated` that the answers don't say.
So this change calibrates a hosted judge first, as its own change, before the model is chosen.

The judge has to be fair to all three candidates.

- **No judge grades its own vendor's answers.** A judge from Anthropic, OpenAI or Google could
  favor its own family's answers, and calibration can't show that, because the calibration answers
  are `llama3.2`'s.
- **Every candidate is graded by the same judge.** Two judges splitting the work would mix a
  difference between the judges into the difference between the candidates.

Only a judge from a fourth family meets both rules. It also can't be from Meta, whose `llama3.2`
wrote the calibration answers and stays the reference answer model.

A passing judge is worth more than this one choice. Abstention and grounding tuning (change 8, once
this change is added) and every deep evaluation run after step 4 can use it too.

## What Changes

- **Judging can call a hosted judge model**, besides one in Ollama. The judge is only used on saved
  evaluation runs and never answers users, so it goes through one OpenAI-compatible client in
  `scripts/`, with an address and a key per provider. Each judged run first sends the judge one check
  request, which also gives the model version to record. Each provider is called directly, never
  through an aggregator that could send the same model name to different hosts.
- **Three judge candidates, tried in a fixed order, stopping at the first that passes:**

  | Order | Family | Model, checked against each provider's docs on 2026-12-12 | Structured output |
  |---|---|---|---|
  | 1 | Mistral | `mistral-large-4-0`, on Mistral's API | `json_schema`, strict |
  | 2 | Qwen | `qwen4-max`, on Alibaba Cloud Model Studio, Singapore | `json_schema`, strict |
  | 3 | DeepSeek, only if 1 and 2 fail | `deepseek-v4-pro` | JSON mode only, reported |

  Each runs as its vendor ships it, with its default reasoning and no temperature set, a setup fixed
  before any run.

  Keeping the best of several judges tried on the same grades would flatter it, as keeping the best
  of several rankings would. A fixed order and the first pass keep the bar honest.
- **The bar is the one fixed in code, measured on the 259-fact v0.4.0 rescore sheet**
  (`eval/baselines/v0.4.0/answers-20261209T013830Z.grades.toml`: 51 stated, 184 missing, 24
  contradicted). The judge prompt was revised once against the 78 v0.3.0 calibration grades, so
  those are reported for information only. The prompt isn't changed in this change, except that
  DeepSeek, whose JSON mode needs it, gets one more line giving the reply's form.
  - A judge passes at 85% agreement or more and at least 20 of the 24 contradictions caught.
  - No hosted judge gives the same reply twice for certain, so each is calibrated twice and must
    pass both times, with the same reported model version.
- **A passing judge becomes `DEFAULT_JUDGE`.** A judged file records the judge's provider and the
  model version the provider reports, where an Ollama judge records its digest.
- **If no candidate passes,** `DEFAULT_JUDGE` stays `None`. The model choice then decides on the
  automatic answer measures, and change 9's baseline hand-grades the winner.
- **The roadmap gains this change as step 4's change 6.** The cloud model becomes change 7,
  abstention and grounding change 8, and the release change 9. Change 4's line that reads as if
  abstention came before the cloud model is reworded.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `answer-evaluation`: judging can use a hosted judge model through an OpenAI-compatible API, with
  its key from the environment; a judged file records a hosted judge's provider and reported model
  version in place of a digest; the default judge is one that passed against the v0.4.0 rescore's
  hand grades.

## Impact

- **Code:** `scripts/judge_answers.py` (a hosted judge client beside the Ollama one, checking the
  judge before the first fact, recording the judge, `DEFAULT_JUDGE`), and its tests, with a fake
  provider. The package itself doesn't change, and gains no runtime dependency.
- **Secrets:** each provider's API key is read from an environment variable, never from a file in
  the repository, and is never written to a judged file or a log. CI never calls a provider.
- **Cost:** one calibration run is about 260 judge calls. With each vendor's default reasoning that
  is about $1 to $4 a run, and under about $20 for every run of all three candidates.
- **Data:** the judge receives golden-set questions, `llama3.2`'s answers and key facts, all from
  public RFCs. Qwen's calls go to Alibaba Cloud's international region, and DeepSeek's, if tried,
  to China.
- **Docs:** `docs/evaluation.md` (calibration results), `docs/roadmap.md` (step 4's changes),
  `ARCHITECTURE.md` (the judge's key decision) and `CHANGELOG.md`.
- **Out of scope:** choosing the answer model, which is the next change, and any change to the
  judge prompt or the bar.
