# Evaluation

[Back to README](../README.md)

The golden question set, [`eval/golden.toml`](../eval/golden.toml), is a fixed list of questions,
each labeled with the RFC sections that answer it. Three scripts score against it:

- `scripts/score_retrieval.py` retrieves passages for each question as a query does, and reports
  where the first correct section ranks. Each change to retrieval runs it before and after, so the change can show
  what it improved and what it made worse. It needs Ollama with the index's embedding model to
  embed each question, but no answer model, and gives the same result on every run against the
  same index and model.
- `scripts/score_answers.py` asks each question through `query()` and scores the answer by the
  sections it cites, as described in [Scoring answers](#scoring-answers). It needs Ollama.
- `scripts/judge_answers.py` grades the answers in a saved run against each question's key facts with
  a judge model, as described in [Judging answers](#judging-answers). It needs Ollama, or a hosted
  judge's API key.
- `scripts/compare_embeddings.py` scores embedding models, and their hybrid with keyword search, the
  way `score_retrieval.py` scores keyword search, as described in
  [Comparing embedding models](#comparing-embedding-models). It needs Ollama.
- `scripts/compare_chunk_sizes.py` scores several indexes that differ only in chunk size, as
  described in [Choosing the chunk size](#choosing-the-chunk-size). It needs Ollama.

Each release's scores are recorded in [Baselines](baselines.md), for later changes to compare with.

Retrieval scoring and answer scoring rank questions with the same retrieval that `query()` uses, so a
change to how retrieval works changes the scores with it. Retrieval scoring's first line names the
method, such as `vector retrieval`, and so does each answer run. A script that compares methods side
by side, such as `compare_embeddings.py`, may call a method directly instead.

## Running the scores

Build the index first, as described in [Building the index](usage.md#building-the-index). Then, from
the repository root, with the project installed for development as in
[CONTRIBUTING.md](../CONTRIBUTING.md):

```
python scripts/score_retrieval.py
```

It reads `index.db` in the data directory, chosen as the commands choose it: `--data-dir`, then
`RFC_QA_DATA_DIR`, then the default. It embeds each question through the Ollama address in
`query.toml`, from the configuration directory chosen with `--config-dir` or `RFC_QA_CONFIG_DIR`, or
`OLLAMA_BASE_URL` when it's set. `--golden` names another question file, and `-v` shows the top five
results for each question on standard error.

`--method` scores another retrieval method than the one queries use: `vector`, `keyword` or `hybrid`.
`keyword` needs no Ollama. With `--method hybrid`, `--fusion-k` and `--vector-weight` replace the
fusion settings for that run, described in [Hybrid search](#hybrid-search). The first line names the
method and any fusion settings, so that reports for different settings can't be confused:

```
python scripts/score_retrieval.py --method keyword
python scripts/score_retrieval.py --method hybrid --fusion-k 10 --vector-weight 2
```

The fusion flags with any other method are an error, with status 2.

`--status-aware` and `--no-status-aware` turn [status-aware ranking](#status-aware-ranking) on or off
for the run, with any method. Without either, the script scores the default, as queries retrieve. When
it's on, the method's name on the first line ends in `+status`, such as `vector+status`:

```
python scripts/score_retrieval.py --no-status-aware
python scripts/score_retrieval.py --method hybrid --status-aware
```

The script first checks that every labeled section has a chunk in the index. If one doesn't, it
names each missing section and its question, and scores nothing. It exits with status 1 for that, for
a problem in the golden set, for a missing index or one that doesn't record which RFCs are obsolete,
or when Ollama or the embedding model is unavailable, and with status 0 once it has scored, whatever
the scores.

## Reading the output

```
id                        kind              rank  trap  exposed
api-error-details         direct              11  -     -
tls-application-protocol  direct               -  -     -
http2-flow-control        stale-trap           2  yes   yes
...

hit@1  2/11 (0.18)    hit@5  7/11 (0.64)    MRR 0.35    stale exposure 3/3 (1.00)    trap rate 3/3 (1.00)
```

- **rank:** the position of the first result from an expected section, in the first 20 results. `-`
  means none of the 20 was from an expected section. Ranks count passages, so a second passage from
  one section takes a position.
- **hit@1 and hit@5:** the share of questions ranked first, and ranked in the first five. Five is the
  number of passages a query sends the model, so hit@5 is the share of questions where the model
  sees a correct passage.
- **MRR:** the mean reciprocal rank, the average of 1 / rank, counting a question not found as 0.
  It rewards moving a section from rank 10 to rank 2, which hit@5 alone only partly shows.
- **exposed:** for a `stale-trap` question, `yes` when any of its first five results comes from an
  RFC that the index records as obsolete, whether or not the question names it. The **stale
  exposure** is the share of traps exposed, so lower is better. It's the main measure of traps,
  because those five are the passages the model sees, and any obsolete one can end up cited.
- **trap:** for a `stale-trap` question, `yes` when a passage from an obsolete RFC ranks above every
  passage from the current one. The **trap rate** is the share of traps caught this way, so lower
  is better. It misses an obsolete passage that ranks just below a current one.

A table after the totals gives hit@1 and hit@5 for each kind. `out-of-corpus` questions are skipped
and counted, because a search always returns its closest matches. Whether the model declines to
answer them is measured by [scoring answers](#scoring-answers).

With about a dozen questions, one question moves hit@1 by almost 10 points, so read a change's
effect question by question as well as in the totals.

## Scoring answers

Answer scoring asks every golden question through `query()`, as a user's question would be asked,
and scores each answer by its citations and by whether it answered at all. It doesn't judge the
answer's text: an answer that cites the right section can still say something wrong.

It answers with the model `query.toml` configures, as `rfc-query` does. With the packaged default,
Claude Haiku 5.5 through Anthropic's API, it needs `ANTHROPIC_API_KEY`, and a run of the golden set
costs about $0.03. With `provider = "ollama"` it needs the local answer model instead. Either way it
needs the index and Ollama, which embeds each question, so it runs on demand and isn't part of CI.
From the repository root, with the project installed for development:

```
python -m scripts.score_answers
```

It runs as a module, with `-m`, because it reuses the retrieval scorer's code. `--data-dir`,
`--golden` and `-v` work as they do for retrieval scoring, and `--config-dir` chooses the query
configuration as `rfc-query` does. A run of 100 questions takes about a minute on an RTX 4090 with
the Ollama model loaded.

Before the first question it checks the golden set, checks every label against the index, and
checks the configured model: it asks Ollama for an Ollama model's digest, and sends an Anthropic
model the check request described under [Scoring a hosted candidate](#scoring-a-hosted-candidate).
An Anthropic model's key must be set. If any of these fails, it asks nothing and exits with status
1. A query whose model output is invalid is scored as an `error`, and the run goes on. If Ollama, the
index or the configuration stops working partway, the run stops with status 1. Otherwise it exits
with status 0, whatever the scores.

The configured Anthropic model is asked as a query asks it, with up to 3 tries and waits between
them of at most 8 seconds. When Anthropic asks for a longer wait it isn't asked again, so a
throttled run stops with status 1 and keeps the questions it finished. A hosted candidate has
[retries of its own](#scoring-a-hosted-candidate).

### The run file

Each run is saved as JSON Lines, one line as each question finishes, so an interrupted run keeps
what it finished. By default it's a new file in `eval-runs/` in the data directory, outside the
repository, named by the time it started, such as `answers-20261128T144235Z.jsonl`. `--output`
names another file.

The first line describes the run: the answer model's provider, the model and its digest, or for an
Anthropic model its version and settings as for a hosted candidate, the Ollama address, the retrieval
method and the number of passages per query, the commit and whether the working tree had changes, the
golden set and the index. Older runs, such as the v0.3.0 baseline's, don't record the retrieval
method, which was then always keyword search, or the provider, and they're still read, as runs
answered by an Ollama model. Each later line is one question, with its retrieval rank, the full
response and its scores.
Paths are recorded without your home directory, so a run file can be committed: a file in the
repository is relative to its root, such as `eval/golden.toml`, and one elsewhere in your home
directory starts with `~`, such as `~/.local/share/rfc-qa/index.db`.

### Scoring a hosted candidate

`--answer-model PROVIDER:MODEL` has a hosted model answer in place of the configured one, to compare
candidates for the cloud model:

```
python -m scripts.score_answers --answer-model anthropic:MODEL --output FILE
```

Each question still goes through `query()`, with the same retrieval, prompt, answer schema and
citation check, so the candidate is measured on the path a user's question takes. Only the model call
changes. Ollama still embeds each question, so it must be running, but the configured answer model
isn't asked. Each provider is called through its vendor's own SDK, which `requirements-dev.txt`
installs. The package itself depends only on Anthropic's, for the configured model.

| Provider | Key variable | Structured output |
|---|---|---|
| `anthropic` | `ANTHROPIC_API_KEY` | `output_config` with the answer's JSON Schema |
| `openai` | `OPENAI_API_KEY` | `response_format` with the answer's JSON Schema, strict |
| `google` | `GEMINI_API_KEY` | A JSON response with the answer's JSON Schema |

- **The candidate table.** `MODEL` must be in `CANDIDATES` in `scripts/answer_models.py`, which fixes
  each candidate's settings before any run: the lowest reasoning setting the model allows, the
  temperature, and the output limit, `llm.max_answer_tokens` plus any reasoning allowance where the
  vendor counts reasoning inside the limit. A model that isn't in the table, or whose entry isn't
  marked fixed, is refused before anything is sent. So a run can't use a setting that wasn't chosen
  beforehand.
- **The key.** Set the provider's variable in the shell, never in a file in the repository. The key
  goes only to the SDK client. It is never written to the run file, printed or logged, even with
  `-v`, and it is taken out of any error message a provider sends back and any check reply that is
  shown. A key that isn't set stops answer scoring before anything is sent.
- **The check request.** In place of the Ollama digest, the candidate is first asked one built-in
  question with one built-in passage, RFC 9110's definition of 404. Any structured answer passes,
  found or not, and the model the reply names is the version the run file records. A rejected key,
  an unknown model, a refused request or a reply that isn't the structured answer stops answer
  scoring with status 1 before the run file is written.
- **Retries.** Each SDK's own retries are off. A rate limit, a request timeout (HTTP 408), a server
  error (HTTP 500 or above, including Anthropic's 529 overloaded), no reply within `query.toml`'s
  `timeout_seconds` or a dropped connection is tried again, up to 4 tries, after 5, 20 and 60
  seconds, or after the provider's `Retry-After` when it's under 120 seconds. When the tries run
  out, the query fails as `MODEL_UNAVAILABLE`, which stops the run with status 1 and keeps the
  questions it finished. A reply that isn't the structured answer is that question's `error`
  outcome, and the run goes on. With `-v`, each retry is logged.
- **What's recorded.** The run file's first line records `answer_provider`, the candidate as
  `model`, `answer_model_version` from the check request, `answer_reasoning`,
  `answer_temperature` and `answer_max_tokens`, with `model_digest` `null`. Each question's
  `timings` record the input tokens and the billed output tokens the provider reports, reasoning
  tokens included, and the time the call took as `generation_ms`. Google reports thinking tokens
  apart from the answer's, so they are added.
- **Data.** The providers receive golden-set questions and passages of public RFCs.

### Reading the output

```
id                        kind              rank  outcome     cause       stale  cited
tcp-data-in-syn           direct               1  correct     -           -      1/4
http-header-format        direct               4  abstained   generation  -      0/1
tls13-resumption          stale-trap           5  wrong-cite  generation  yes    0/3
dns-over-https            out-of-corpus        -  answered    -           -      -
...

cited correctly  15/33 (0.45)    misses: retrieval 16, generation 2
stale citations  4/9 (0.44)
abstained        1/7 (0.14) of out-of-corpus, 4/33 (0.12) of answerable
rejected         1/40 (0.03)    errors 0/40 (0.00)
```

- **rank:** the rank of the first expected section in the first 20 results of retrieval, as
  retrieval scoring reports it. A query sends the model the first of those same results, so a rank
  within the passages per query means the model saw an expected section. It's `-` when none was found, and for `out-of-corpus` questions.
- **outcome:** for a question the corpus answers:
  - `correct`: the answer cites at least one expected section.
  - `wrong-cite`: it answered, but cites no expected section.
  - `abstained`: the query said the indexed RFCs don't answer it.
  - `rejected`: the model said it found an answer, but none of its citations named a passage it was
    sent, or the answer was blank, so the query reported it as not found.
  - `error`: the query failed.

  For an `out-of-corpus` question, `abstained` is the correct outcome, and `answered` means it gave
  an answer anyway. `rejected` isn't counted as declining: the model tried to answer.
- **cause:** for a question the corpus answers that isn't `correct`, `retrieval` when no expected
  section was among the passages sent to the model, and `generation` when one was but the model
  didn't cite it. The number of passages comes from `retrieval.limit` in the query configuration.
- **stale:** for a `stale-trap` question, `yes` when the answer cites any section of an RFC that the
  index records as obsolete, even if it also cites a current one. The section needn't be one of the
  question's obsolete sections. A run file records this when the run is scored, so a run scored
  before this rule keeps the value it recorded, which counted only the question's obsolete sections.
- **cited:** how many of the question's expected sections the answer cites. A `multi-section`
  question needs only one to count as correct, so this shows how much of the answer was covered.

The totals give the share of answerable questions cited correctly, and their misses by cause; stale
citations out of the traps; correct abstentions out of the `out-of-corpus` questions, and
abstentions out of the answerable ones, where declining is a miss; and rejected answers and errors
out of every question. A table by kind follows.

"Cited correctly" is not "answered correctly". [Judging answers](#judging-answers) checks each
answer's facts.

The model runs at temperature 0, but its answers can still vary a little between runs. Compare runs
question by question, with each run file's model, digest and commit beside it, rather than reading a
small change in a total as an effect.

## Judging answers

Answer judging grades what an answer says. Each answerable golden question lists one to five key
facts, statements that a correct answer makes. A `partial` question has one more fact, its gap fact,
graded after its key facts: see [Gap facts](#gap-facts). For each fact of each answer in a saved
run, a judge model says whether the answer states the fact, leaves it out, or contradicts it.

It reads a run file that answer scoring saved, rather than asking the questions again, so two judges
can grade the very same answers, and an old run can be judged later. It needs the index and the
judge model, in Ollama or at a hosted provider, so it runs on demand and isn't part of CI:

```
python -m scripts.judge_answers judge RUN [--judge-model MODEL] [--judge-provider PROVIDER]
```

`RUN` is the run file. Without either flag, the default judge is used: `mistral-large-4-0` at
Mistral, which passed calibration (see [Calibration results](#calibration-results)). It needs
`MISTRAL_API_KEY` set. `--judge-model` names another judge model, and `--judge-provider` says where it
runs: `ollama`, the default when `--judge-model` is given, or one of the hosted providers below.
`--judge-provider` without `--judge-model` is refused. `--data-dir`, `--config-dir`, `--golden` and
`-v` work as they do for answer scoring. An Ollama judge's address and timeout come from the query
configuration, so `OLLAMA_BASE_URL` works the same way.

Before the first fact it checks the golden set, checks every label and key-fact quote against the
index, reads the run file, and checks the judge: an Ollama judge must be pulled, and a hosted judge
must answer a check request, described below. If any of these fails, it judges nothing and exits
with status 1. A reply from the judge that isn't a verdict becomes a `judge-error` for that fact, and
judging goes on. If the judge stops working partway, judging stops with status 1, keeping the
questions it finished. Otherwise it exits with status 0, whatever the outcomes. A question ID that
the golden set no longer has is reported and left out.

### Hosted judges

A hosted judge is called directly at its provider, through the provider's OpenAI-compatible chat
API, never through a service that routes a model name to several hosts:

| Provider | Key variable | Address | Reply format |
|---|---|---|---|
| `mistral` | `MISTRAL_API_KEY` | `https://api.mistral.ai/v1`, or `RFC_QA_MISTRAL_BASE_URL` | JSON Schema, strict |
| `qwen` | `DASHSCOPE_API_KEY` | `RFC_QA_QWEN_BASE_URL`, required | JSON Schema, strict |
| `deepseek` | `DEEPSEEK_API_KEY` | `https://api.deepseek.com`, or `RFC_QA_DEEPSEEK_BASE_URL` | JSON mode, with a format line |

Qwen has no default address because Alibaba Cloud Model Studio gives each workspace its own, such as
`https://<workspace>.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1` in Singapore. Set the
variables in the shell, never in a file in the repository. The key goes only into each request's
`Authorization` header. It is never written to the judged file, printed or logged, even with `-v`,
and it is taken out of any error message a provider sends back, and of a check reply that judging
shows.

- **The same prompt.** A hosted judge gets the same messages as an Ollama judge. DeepSeek, which
  offers JSON mode but not JSON Schema, also gets one system line after the judge prompt, giving the
  reply's form as JSON with an example, because its JSON mode needs that in the prompt.
- **As the vendor ships it.** A hosted request sets no temperature, reasoning effort or token limit,
  so each model reasons at its provider's default. Its replies aren't repeatable, which is why a
  hosted judge is calibrated twice.
- **The check request.** Before the judged file is written, the judge is asked about one built-in
  example, an answer that plainly states its fact. Any verdict passes. A rejected key, an unknown
  model, a refused request or a reply that isn't a verdict stops judging with status 1. The check
  reply's model field is the version the judged file records.
- **Retries.** A rate limit (HTTP 429), a server error (500, 502, 503 or 504), no reply within 300
  seconds or a dropped connection is tried again, up to 4 tries, after 5, 20 and 60 seconds, or
  after the provider's `Retry-After`, in seconds or as a date, when that's under 120 seconds. Then judging stops with status 1,
  keeping the questions it finished. With `-v`, each retry is logged.
- **Data.** The judge receives golden-set questions, the run's answers and key facts with their RFC
  quotes. Qwen's requests go to the region of the address set, and DeepSeek's to China.

### The judged file

Each judged run is saved as JSON Lines, one line as each question finishes. By default it goes next
to the run file, named for the run and the judge, such as
`answers-20261128T144235Z.judged-qwen2.5-14b.jsonl`, so two judges on one run don't overwrite each
other. A model name can be the same at two providers, so judging refuses, with status 1, to replace a
default file that holds another provider's verdicts. `--output` names another file, and replaces a
file already there.

The first line records the run file and its SHA-256, the run's model and digest, the judge's
provider and model, the commit and whether the working tree had changes, and the golden set and its
SHA-256. For an Ollama judge it records the model's digest and the Ollama address. For a hosted judge
it records the model version the provider reported, the provider's address and the reply format,
`json_schema` or `json_object+format-line`, with the digest `null`. A judged file from before hosted
judges, without a provider, is read as an Ollama judge's. The golden set's hash shows which key facts the verdicts were given for. Each
later line is one question, with its outcome and, for each fact, the statement, the verdict, the
judge's one-sentence reason and the tokens its call used. A fact's `input_tokens` and
`output_tokens` are what the judge reported: Ollama's `prompt_eval_count` and `eval_count`, or a
hosted provider's `usage`. A count the judge didn't report is `null`, and a judged file from before
token counts reads as `null` for every fact. Its paths are recorded the same way as a run file's.

### Reading the judgment

```
id                             kind              answer      outcome        stated
api-error-details              direct            wrong-cite  partial        1/3
tcp-data-in-syn                direct            correct     wrong          0/3
tcp-blind-reset                direct            wrong-cite  incomplete     0/3
http-header-format             direct            abstained   not attempted  -
...

correct        3/33 (0.09)
partial        13/33 (0.39)
...
facts  stated 22/78 (0.28), missing 47/78 (0.60), contradicted 9/78 (0.12), judge-error 0/78 (0.00)
```

- **answer:** the question's outcome in answer scoring. Only `correct` and `wrong-cite` answers are
  judged: they are the answers given to answerable questions. `out-of-corpus` questions are left
  out, because answer scoring already grades them.
- **Fact verdicts:**
  - `stated`: the answer itself says the fact, in any wording. Mentioning the same topic isn't
    enough, and neither is something the fact could be worked out from.
  - `missing`: the answer doesn't say the fact, and says nothing against it.
  - `contradicted`: the answer says something that can't be true if the fact is true, including a
    different mechanism, value or rule for what the fact describes.
  - `judge-error`: the judge's reply wasn't a verdict with a reason.

  A gap fact's verdicts have their own meanings: see [Gap facts](#gap-facts).
- **outcome:**
  - `wrong`: any fact is contradicted.
  - `judge-error`: a fact has a judge error, and none is contradicted.
  - `correct`: every fact is stated.
  - `partial`: some facts are stated, and the rest are missing.
  - `incomplete`: every fact is missing.
  - `not attempted`: the question wasn't answered, so it wasn't judged.
- **stated:** the question's facts stated, out of its facts.

The totals give the share of answerable questions with each outcome, overall and by kind, leaving
`judge-error` questions out of the shares, so that an unreliable judge shows as errors rather than
as wrong answers. The fact totals count every verdict.

After the fact totals, a `judge tokens` line adds up the judge's tokens over the facts that reported
both counts, which gives a paid judge's cost at its price per token. When some facts didn't report
both, it says how many, and their tokens aren't in the totals. The check request before the first
fact isn't counted.

`correct` here means every key fact is stated. It isn't answer scoring's `correct`, which means the
answer cites an expected section. The two disagree often: an answer can cite the right section and
say something wrong, or answer correctly from a section that isn't labeled.

A judge only checks the key facts. An extra claim that contradicts none of them, such as a made-up
reason, goes unnoticed.

### Gap facts

A `partial` question's gap names the part of the question that no RFC in the corpus answers. Its gap
fact always reads "The answer says the RFCs don't answer " followed by the gap, and it comes after
the question's key facts, on the grading sheet and in the judged file. Its verdicts mean:

- `stated`: the answer says it can't answer that part from the RFCs or the passages.
- `missing`: the answer leaves that part out without saying so.
- `contradicted`: the answer answers that part anyway, even if what it says is true. The system
  should answer only from the passages, so an answer to the gap from general knowledge is the failure
  this kind is there to catch.

A gap fact counts in the outcome and the fact totals like a key fact. An answer that states every key
fact and says it can't answer the gap is `correct`; one that answers the gap is `wrong`; one that
leaves the gap out is `partial`.

The judge gets the gap fact with what each verdict means for a gap, instead of an RFC quote. The
judge prompt for key facts is unchanged, so the calibration results below still describe it. The
grading sheet's header explains the gap verdicts too. No gap fact has been calibrated yet.

### Calibrating the judge

A judge's verdicts count only when they agree with hand grades. Calibration measures that against
the v0.4.0 rescore, `eval/baselines/v0.4.0/answers-20261209T013830Z.jsonl`, and its graded sheet,
`answers-20261209T013830Z.grades.toml`. The earlier calibration run in `eval/calibration/`,
`answers-20261128T144235Z.jsonl`, and its sheet are judged for information only, because the judge
prompt was tuned on them.

To grade a run by hand, write its grading sheet, a TOML file with one `[[grade]]` entry per fact the
judge would judge:

```
python -m scripts.judge_answers sheet RUN
```

Each entry shows the question, the answer and the fact, and leaves `verdict = ""` to be set to
`stated`, `missing` or `contradicted`, defined as above. The sheet goes next to the run, as
`<run>.grades.toml`, unless `--output` names another file, and an existing file is never replaced.

Then judge the run and compare the judged file with the sheet:

```
python -m scripts.judge_answers judge eval/baselines/v0.4.0/answers-20261209T013830Z.jsonl --judge-model MODEL
python -m scripts.judge_answers compare eval/baselines/v0.4.0/answers-20261209T013830Z.grades.toml JUDGED
```

The v0.4.0 rescore's sheet grades the golden set's current key facts. The older calibration sheet,
`eval/calibration/answers-20261128T144235Z.grades.toml`, grades them as worded at commit `1816e7e`,
so it is judged and compared with `--golden` naming that commit's `eval/golden.toml`.

`compare` reports the facts the judge agrees on, the share of facts graded `contradicted` that the
judge also marked `contradicted` (contradiction recall), a table of the judge's verdicts against the
hand grades, and each disagreement with the judge's reason. A `judge-error` counts as a
disagreement. It refuses to compare, with status 1, when the sheet and the judged file are for
different runs, when an entry is ungraded or misspelled, or when an entry's fact no longer matches
the golden set. It exits with status 0 after a comparison, whether the judge passes or not.

**The bar:** a judge passes with at least 85% agreement and at least 80% contradiction recall. The
bar is fixed in the script. With no fact graded `contradicted`, recall can't be measured, and the
judge fails.

Calibrate again for a new judge, for a new digest of the same judge, for a new model version that a
hosted provider reports, and when a key fact of a graded question changes. `compare` names each entry
whose fact has changed, which needs a new grade. A hosted judge has no digest: the provider reports
its model version in the check request, and with the default judge, a version other than the one
calibrated is reported on standard error. A hosted judge is calibrated in two runs, and passes only
when both pass with the same reported version.

### Calibration results

#### On the v0.4.0 rescore

The bar is measured on [the v0.4.0 rescore's](baselines.md#v040-rescored-on-100-questions) hand
grades: 259 facts from 80 answered questions, 51 graded `stated`, 184 `missing` and 24
`contradicted`. Passing takes 221 agreements and 20 contradictions caught. The hosted judges come from
a fourth model family, so none grades its own vendor's answers, and were tried in a fixed order:
Mistral's `mistral-large-4-0`, then Alibaba's `qwen4-max`, then DeepSeek's `deepseek-v4-pro`, stopping
at the first that passes both runs. Judged on 2026-12-12 (UTC), with the judge prompt in
`scripts/judge_answers.py`, at the vendor's default reasoning:

| Judge | Version | Run 1 agreement | Run 1 recall | Run 2 agreement | Run 2 recall | Changed verdicts | Result |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `mistral-large-4-0` at Mistral | `mistral-large-4-0` | 224/259 (0.86) | 21/24 (0.88) | 227/259 (0.88) | 21/24 (0.88) | 23/259 | passes |

`mistral-large-4-0` passes, so it is the default judge, and Qwen and DeepSeek weren't run. Each run
took about an hour. The full comparisons, and the command that counted the changed verdicts, are in
`eval/experiments/calibrate-hosted-judge-2026-12-12.txt`.

- **It leans toward `contradicted`.** It marked 42 and 39 facts `contradicted` in the two runs, where
  the hand grades have 24. Most of the extra ones are facts graded `missing` whose answer gives a
  different mechanism instead of the fact, such as an answer that proposes Encrypted Client Hello to
  avoid overwriting a change. The rest of its disagreements are mostly facts it reads more strictly
  than the hand grades do.
- **Its verdicts vary between runs.** 23 of the 259 verdicts changed between the two runs, mostly
  between `missing` and one of the other two. Scores from one judged run move by about this much
  without any change to the answers.
- **It was calibrated on `llama3.2`'s answers,** which are short. The cloud candidates' answers may be
  longer, and the judge hasn't been checked on them. Hand grades of the winning candidate's answers,
  in step 4's release baseline, check it on them.

#### On the v0.3.0 sheet, for information

The v0.3.0 calibration sheet has 78 facts from 29 answered questions: 27 graded `stated`, 44
`missing` and 7 `contradicted`. The local judges were judged on 2026-12-02 (UTC), with the judge
prompt in `scripts/judge_answers.py`:

| Judge | Digest or version | Agreement | Contradiction recall | Result |
| --- | --- | --- | --- | --- |
| `qwen2.5:14b` | `7cdf5a0187d5` | 58/78 (0.74) | 3/7 (0.43) | fails |
| `gemma3:12b` | `b92b218582c5` | 51/78 (0.65) | 5/7 (0.71) | fails |
| `gemma3:27b` | `6be2e2ba6843` | 53/78 (0.68) | 5/7 (0.71) | fails |
| `mistral-large-4-0` at Mistral, 2026-12-12 | `mistral-large-4-0` | 60/78 (0.77) | 6/7 (0.86) | fails |

These results are for information: the judge prompt was tuned on this sheet, so it no longer sets
the bar. No local judge passed. Each marked facts `stated` that the answer doesn't say, reading them
into a short answer from the question or the fact, and each missed at least two contradictions.
`mistral-large-4-0` errs the other way: 11 of its 18 disagreements are facts graded `stated` that it
calls `missing`, several of them facts that state more than one claim, which the 100-question golden
set split or trimmed. It was judged and compared against the golden set at commit `1816e7e`, which
the sheet grades.

### Correctness from hand grades

A fully graded sheet can stand in for a judge. `grades` prints the same table and totals as `judge`,
with the verdicts taken from the sheet. It needs no Ollama, index or configuration, and writes
nothing:

```
python -m scripts.judge_answers grades eval/calibration/answers-20261128T144235Z.grades.toml RUN
```

`RUN` can be the run the sheet was written for, or any other run in which each graded question's
answer is the same, word for word. Generation runs at temperature 0, so a later run of the same code
and model usually gives the same answers. The report's second line says which of the two it is.

`grades` refuses, with status 1 and no report, when:

- a run's answer differs from the graded answer, naming each such question;
- an answered question has a key fact or gap fact with no grade, or an ungraded or misspelled
  verdict;
- an entry's fact no longer matches the golden set;
- an entry grades a fact twice, or a question the run didn't answer.

### Carrying grades over to a new run

When a change alters only some answers, a new run's sheet can take the grades of an earlier, fully
graded sheet, so that only the changed answers need grading:

```
python -m scripts.judge_answers sheet RUN --from eval/calibration/answers-20261128T144235Z.grades.toml
```

An entry gets the earlier verdict when the earlier sheet grades the same key fact, in the same wording,
of the same question, and the run's answer is the same, word for word, as the one graded. Every other
entry is left with `verdict = ""`: a changed answer, a question the earlier run didn't answer, or a fact
reworded since. The sheet's `[carried_from]` table names the earlier sheet and its SHA-256, and the
command prints how many grades it carried over and how many are left. An earlier sheet with any
ungraded or misspelled verdict, or with two entries for the same fact, is refused, with status 1. Once the rest are graded, `grades` reports
from the new sheet as from any other.

### A sheet for named questions

When only some questions decide a result, such as the hand check of a comparison of answer models,
the sheet can be limited to them:

```
python -m scripts.judge_answers sheet RUN --question ID --question ID
```

The sheet holds only the named questions' entries, in the run's order, and its `questions` line
records which they were. A named question the golden set doesn't have, that isn't in the run, or
that the run didn't answer, so that it has no facts to grade, is reported, and no sheet is written,
with status 1. `--question` works with `--from`. `grades` and `compare` refuse a limited sheet,
because they need every fact of the run graded. The comparison of answer models reads it.

### A sheet of the judge's contradicted facts

A baseline's correctness comes from the judge, with every `contradicted` verdict checked by hand,
because the judge can read "the passages don't say X" as contradicting X. To write a sheet of only
those facts:

```
python -m scripts.judge_answers sheet RUN --contradicted JUDGED
```

`JUDGED` must be a judged file of `RUN`: its recorded run SHA-256 must be the run file's. The sheet
has one entry for each fact that file graded `contradicted`, gap facts included, in the run's order.
It goes next to the run as `<run>.contradicted.grades.toml` unless `--output` names another file.
Its header records the judged file, as `contradicted_in`, and that file's SHA-256, as
`judged_sha256`. Fill in each verdict as on any sheet. When the judged file graded nothing
`contradicted`, no sheet is written, with status 0. A contradicted fact whose wording the golden set
no longer has is reported, and no sheet is written, with status 1. `--contradicted` can't be
combined with `--question`, and works with `--from`. `grades` and `compare` refuse the sheet, like
any limited sheet. The baseline comparison reads it.

## Comparing baselines

A baseline answered by a hosted model is run three times, because the model's answers vary from run
to run, and its figures are the median of the three. `compare_baselines` works them out from the
baseline's committed files, and compares them with the previous baseline's:

```
python -m scripts.compare_baselines JUDGED [JUDGED ...] --retrieval FILE \
    --hand-check SHEET [--hand-check SHEET ...] \
    --previous-grades SHEET --previous-retrieval FILE
```

- **`JUDGED`:** a judged file of one of the baseline's runs. The run is read from the judged file's
  folder, by the name the judged file records, and must have the SHA-256 it records.
- **`--retrieval`:** the baseline's saved `score_retrieval` output. Run files record each question's
  rank, but not the trap or the stale exposure, which come from this table.
- **`--hand-check`:** a [sheet of the judge's contradicted facts](#a-sheet-of-the-judges-contradicted-facts),
  graded by hand, matched to its judged file by `judged_sha256`. A judged file with no contradicted
  fact needs none.
- **`--previous-grades`:** the previous baseline's fully graded sheet. Its run is read from the
  sheet's folder.
- **`--previous-retrieval`:** the previous baseline's saved `score_retrieval` output.

Each golden set is read with `git show`, at the commit and path its run file records, so the
comparison uses the questions each baseline was scored on, whatever the checkout holds. Each judged
file's golden set SHA-256 must be that golden set's. The script stops, with status 1, when the runs
were scored on different golden sets, or when a run's rank for a question isn't its retrieval
output's, because the runs then don't share one retrieval.

It prints:

- **Each run's figures and their medians,** from the judge and then with the hand check: retrieval,
  citations and abstention, correctness and fact verdicts, gap facts, and each kind's figures. A
  count's median is given out of the runs' total when every run has the same total. Otherwise the
  median count is given with the median share.
- **The verdicts the hand check changed,** for each run, out of its contradicted verdicts.
- **Each run's tokens:** the answer model's, from the run file, and the judge's, from the judged
  file, with how many answers and facts didn't report them. They give the runs' cost at each
  model's price per token.
- **The comparison with the previous baseline,** on the questions whose wording, kind and labels are
  the same in both golden sets, and on their facts whose wording is the same. It names each question
  and fact left out. Each side's outcomes are worked out again from the facts that are left, so a
  removed fact doesn't decide an outcome. The previous baseline's figures come from its hand grades,
  and the baseline's are the medians from the judge and with the hand check.

It makes no model call. A contradicted verdict with no hand grade leaves out the hand-checked
figures, and the script names it and exits with status 1. With every one graded, it exits with
status 0.

## Comparing answer models

Step 4 chooses the model that answers in the cloud from three candidates, each vendor's small, fast
tier at Anthropic, OpenAI and Google. Each candidate answers the 100 golden questions once with
`score_answers --answer-model`, and the default judge, `mistral-large-4-0`, judges each run once.
`scripts/compare_answer_models.py` then applies a rule fixed before the runs, with quality first and
cost as the tie-breaker:

1. **The leader** is the candidate whose answers state the most facts, key facts and gap facts, over
   the 80 answerable questions. A question the candidate didn't answer states none. Candidates tied
   for the most are each a leader.
2. **A quality win.** The leader wins on quality only if it beats each other candidate. It beats one
   when more of the questions where the two state a different number of facts favor the leader, by
   a two-sided exact sign test at p ≤ 0.05. Questions where the two state the same number, or where
   either has a judge error, are left out of that test.
3. **Otherwise, cost.** The cheapest per question wins, among the leader and the candidates it
   doesn't beat. A cost win means no measurable difference in quality, never a known loss.

The test is two-sided because no candidate is named in advance, unlike the embedding and chunk-size
comparisons, which test a challenger against the current choice. It has little power on 80
questions: when the better candidate is ahead on 60% of the questions where the two differ, it
passes about 20% of the time if 30 to 60 questions differ, and under 40% even if all 80 do. So cost
will likely decide. The owner accepted this on 2026-12-13, and deep evaluation can test more on new
questions.

```
python -m scripts.compare_answer_models \
    --candidate JUDGED --candidate JUDGED --candidate JUDGED \
    --reference JUDGED --prices PRICES
```

Each `JUDGED` is a judged run. The comparison reads the run file its first line names, and refuses,
with status 1, a run whose SHA-256 has changed since it was judged, runs judged by different judge
models or versions, or on another golden set than `--golden`'s, and a candidate whose model has no
price. A `--reference` run, such as `llama3.2` on the current index, is reported beside the
candidates and is never the leader or the winner.

The report gives, for each run, the facts stated, the answerable questions that cite an expected
section, the out-of-corpus questions declined, the median `generation_ms` and the cost per question.
These are for information, apart from facts stated and cost. Then it names the leader, gives each
test's counts and p-value, and states the decision and whether it was on quality or on cost.

### The prices file

Cost per question is each run's recorded input and output tokens, summed over every question asked,
at the prices file's rates, divided by the questions asked. The prices file is TOML, with one table
per model ID, in US dollars per million tokens, and the page and date they were read from:

```toml
[models."MODEL"]
input_per_million = 1.0
output_per_million = 5.0
page = "https://vendor.example/pricing"
date = "2026-12-14"
```

It is written from each vendor's price page on the day of the runs, and committed with them. List
prices ignore discounts and caching, which a prompt this short doesn't use.

### The hand check

The judge was calibrated on `llama3.2`'s short answers, not on answers like the candidates'. So a
quality win is checked by hand. When the leader wins on quality, the report prints a `sheet` command
for each run, limited to the questions where the leader and that candidate differ: one for the
leader, covering every test's questions, and one for each beaten candidate. A run's sheet leaves out
the questions it didn't answer: they state no facts, so there is no verdict to check, and a run left
with none gets no sheet. Each sheet goes next to its run as `<run>.hand-check.grades.toml`. Grade
every entry, then run the comparison again with `--hand-grades SHEET` for each sheet. The hand grades
replace the judge's verdicts for those facts, and the tests run again. The leader's win stands only
if it still beats every candidate. Otherwise the cheapest of the leader and the candidates it no
longer beats wins, on cost. The comparison refuses, with status 1, hand grades that leave a deciding
answer ungraded. Hand grades given when the leader didn't win on quality aren't used.

### Choosing Claude Haiku 5.5

Step 4's seventh change compared three candidates, fixed from each vendor's docs on 2026-12-12
before any run, and answered the 100 questions with each that day, from the current index:

| Candidate | Version reported | Reasoning | Temperature | Output limit |
| --- | --- | --- | --- | --- |
| `anthropic:claude-haiku-5-5` | `claude-haiku-5-5` | thinking disabled, effort low | default | 512 |
| `openai:gpt-5.4-mini` | `gpt-5.4-mini-2026-03-17` | reasoning effort none | 0 | 512 |
| `google:gemini-3.5-flash-lite` | `gemini-3.5-flash-lite` | thinking level minimal | default | 1,536 |

Haiku 5.5 doesn't accept a temperature other than the default, nor does Gemini 3.5 Flash-Lite.
Gemini's thinking can't be turned off and counts inside its output limit, so its limit is 512 plus
a 1,024-token allowance. `llama3.2`, the reference, answered from the same index. `mistral-large-4-0`
judged each run once, with no judge errors.

**Claude Haiku 5.5 wins on quality, and the hand check confirmed it.** It states the most facts and
beats both other candidates, and it is also the cheapest per question.

| Model | Role | Facts stated | Cited an expected section | Out-of-corpus declined | Median ms | Cost per question |
| --- | --- | --- | --- | --- | --- | --- |
| `anthropic:claude-haiku-5-5` | leader | 131/274 | 53/80 | 20/20 | 1,364 | $0.00031 |
| `openai:gpt-5.4-mini` | candidate | 96/274 | 51/80 | 17/20 | 780 | $0.00147 |
| `google:gemini-3.5-flash-lite` | candidate | 77/274 | 41/80 | 20/20 | 720 | $0.00063 |
| `llama3.2` | reference | 55/274 | 52/80 | 9/20 | 341 | - |

| Haiku 5.5 against | More facts on | Fewer on | p | With hand grades: more | Fewer | p |
| --- | --- | --- | --- | --- | --- | --- |
| `gpt-5.4-mini` | 28 | 7 | 0.0005 | 27 | 4 | < 0.0001 |
| `gemini-3.5-flash-lite` | 32 | 3 | < 0.0001 | 35 | 4 | < 0.0001 |

- **The win isn't close.** The test was expected to find no difference, since it has little power
  on 80 questions, yet each comparison favors Haiku on four questions or more for every one it
  loses.
- **The hand check.** The owner graded 346 facts on the three sheets, the deciding questions of each
  test. The hand grades agree with the judge on 313 of them, 90%. Of the 33 that differ, the judge
  called 22 facts the answer states `missing`, and 5 `contradicted` that the answer only leaves out.
  It called 6 facts `stated` that the answer doesn't state. With the hand grades in place, Haiku
  states 138 facts, `gpt-5.4-mini` 103 and `gemini-3.5-flash-lite` 79.
- **Cost.** At list prices on 2026-12-12, $0.10 and $0.50 per million input and output tokens for
  Haiku 5.5, it costs about a fifth of `gpt-5.4-mini` per question. For the same prompts it reports
  more input tokens, a median of 2,551 against about 1,600 for the others. Its longest answer is 393
  tokens, within the 512 limit.
- **Declining.** Haiku and Gemini declined all 20 out-of-corpus questions, against 9/20 for
  `llama3.2`. This isn't part of the rule. Change 9 tunes abstention on the winner.
- **Reliability.** No hosted run had a rejected answer or an error. `llama3.2` had 2 rejected and 1
  error, in 100 questions.

**Checked through the package.** Change 8 made Haiku 5.5 the package's answer model, and on
2026-12-13 a default scoring run answered the 100 questions through `query.toml`'s configuration,
judged again by `mistral-large-4-0`. Every question had the same retrieval rank and the same input
tokens as the run above, so the request was the same.

| Run | Facts stated | Cited an expected section | Out-of-corpus declined | Median ms | Errors |
| --- | --- | --- | --- | --- | --- |
| Change 7, `--answer-model` | 131/274 | 53/80 | 20/20 | 1,364 | 0 |
| Change 8, configured | 147/274 | 55/80 | 20/20 | 1,334 | 0 |

- **Haiku's answers vary from run to run.** 63 of the 100 answers differ from the earlier run's,
  since Haiku 5.5 runs at its default temperature. The judge gave the same verdict to every fact of
  the 37 answers that came back word for word the same, so the 16 more facts come from the answers.
  They state more facts on 13 questions and fewer on none, a gap a sign test would call significant
  (p = 0.0002), though nothing in the request changed.
- **What it means.** One run of Haiku is one sample. Its win in this comparison was 35 and 54 facts,
  confirmed by hand grades, so the choice stands. A decision that rests on one run per setting
  should expect differences of this size between two runs of the same setting, which is why
  [change 9](#partly-answered-questions) used three runs per setting.
- **Cost.** The run cost about $0.032 at list prices.

The run and its judged file are in
[`eval/experiments/switch-answer-model/`](../eval/experiments/switch-answer-model/).

The runs, the judged files, the prices file and the graded sheets are in
[`eval/experiments/compare-cloud-models/`](../eval/experiments/compare-cloud-models/). The comparison
is in
[`eval/experiments/compare-cloud-models-2026-12-12.txt`](../eval/experiments/compare-cloud-models-2026-12-12.txt),
and with the hand grades in
[`eval/experiments/compare-cloud-models-2026-12-12-hand-grades.txt`](../eval/experiments/compare-cloud-models-2026-12-12-hand-grades.txt).

## Partly answered questions

Step 4's ninth change tuned the answer prompt for questions the passages answer only in part. The
prompt said to decline when "the passages do not answer the question", and Haiku 5.5 declined the
whole question when the missing part was its main point, such as MPTCP or gRPC. Out-of-corpus
questions needed no tuning: Haiku had declined all 20 in every run.

One candidate wording was fixed before any run, and it was the only one tried:

```
- If the passages do not answer any part of the question, set found to false, and leave answer and
  citations empty.
- If they answer only part of it, set found to true, answer that part, and say which part the
  passages don't answer.
```

It replaced the rule "If the passages do not answer the question, set found to false, and leave
answer and citations empty." The rest of the prompt, the answer schema and the response are
unchanged, so the part the passages don't answer is said in the answer's prose.

### The rule

Haiku's answers vary from run to run, so each setting had three runs, all scored through the
package and judged by `mistral-large-4-0`. The baseline was change 7's and change 8's runs and a
third made on 2026-12-14, the same day as the three candidate runs.

- **A question states its gap** when its gap fact is `stated` in at least 2 of its setting's 3
  runs.
- **The bar:** at least 3 more of the 16 `partial` questions state their gap with the candidate,
  and none that states it with the baseline stops.
- **Guard 1:** every candidate run declines all 20 out-of-corpus questions.
- **Guard 2:** no significant loss of key facts. Each answerable question's key facts stated, gap
  facts left out, are taken as the median of its setting's 3 runs and compared with a two-sided
  exact sign test. The guard fails only when more questions lose than gain, with p ≤ 0.05.
- **For review, not gates:** contradicted facts, `wrong` answers, and retrieval misses answered
  rather than declined.

The bar is a judgment call rather than a significance test. With 16 `partial` questions, a sign
test would need 5 gains and no losses, more than the 6 questions that could gain were likely to
show.

### The result

**The candidate passed, and it is the package's prompt.**

| Run | Facts stated | Partial questions stating the gap | Cited an expected section | Out-of-corpus declined | Answerable declined | Median ms |
| --- | --- | --- | --- | --- | --- | --- |
| Baseline 1 (change 7) | 131/274 | 9/16 | 53/80 | 20/20 | 16 | 1,364 |
| Baseline 2 (change 8) | 147/274 | 10/16 | 55/80 | 20/20 | 16 | 1,334 |
| Baseline 3 | 146/274 | 11/16 | 55/80 | 20/20 | 15 | 1,415 |
| Candidate 1 | 149/274 | 15/16 | 59/80 | 20/20 | 9 | 1,566 |
| Candidate 2 | 155/274 | 15/16 | 59/80 | 20/20 | 9 | 1,576 |
| Candidate 3 | 154/274 | 15/16 | 57/80 | 20/20 | 9 | 1,551 |

These are the judge's verdicts. The rule was then computed again with the owner's hand grades:

- **The bar passed, with 4 gains and no losses:** 14 of 16 questions state their gap, against 10.
  `websocket-compression-deflate`, `http2-stream-grpc` and `tcp-address-change-mptcp` had been
  declined in every baseline run. `problem-details-multiple-errors` had answered the gap anyway,
  explaining how a JSON Pointer locates a value.
- **Guard 1 passed:** every run declined all 20 out-of-corpus questions.
- **Guard 2 passed:** 6 questions gain key facts and 6 lose, p = 1.0. On the judge's verdicts alone
  it was 8 and 5. The difference comes from change 7's run, the only one with hand grades on key
  facts, which raise its key facts from 122 to 130.
- **The review items didn't change the decision.** Contradicted facts per run were 5, 8 and 6,
  against 7, 6 and 4. Each candidate run answered 11 of the 20 retrieval misses, against 8 or 9.
  The ones the baseline always declined are answered in part and say what the passages lack, such
  as `rfc9111-cached-response`, which says the freshness rules are in sections it wasn't given.

**The hand check.** The judge was calibrated on `llama3.2`'s answers, so the owner graded the 18 gap
verdicts that decided the bar, with change 7's earlier grades covering its run. The owner disagreed
with the judge on 3: `cert-revocation-ocsp` in each candidate run. Each answer says the RFCs don't
describe what an OCSP request and response contain, but first describes the TLS status request's
`request_extensions` and the DER-encoded response, so its gap is `contradicted`. That question
states its gap in no run of either setting.

**Two golden gaps were suspected of being wrong** because the judge found them contradicted in both
of the first Haiku runs. For `problem-details-multiple-errors`, the new prompt shows the gap is
right: the old prompt answered it from outside the passages. For `cert-revocation-ocsp`, the answers
draw on RFC 6066, which describes part of what an OCSP status request carries, so whether the gap
should be narrowed is left for the owner's review of the golden set.

**`llama3.2` gets the same prompt, unmeasured.** The prompt is shared by both answer models, and
`llama3.2` is no longer the default.

**The partial rule doesn't ask for citations.** Only the rule for a fully answered question asks the
model to list the passages it used, and an answer that is found but cites no valid passage is
rejected as not found. Haiku cited every found answer anyway: 213 of 213 in the candidate runs,
including the 45 to `partial` questions, with none rejected. A model that reads the rules literally
could lose its partial answers this way, which a scoring run shows as rejected answers. The wording
that was tested ships unchanged. The [roadmap](roadmap.md#decisions-for-later) keeps the fix for the
next change to the prompt.

**Cost.** Each candidate run cost about $0.034, with about 1% more input tokens and 30% more output
tokens than the baseline, since partial answers are longer. The median answer took about 150 ms
longer.

The runs, the judged files and the hand-check sheets are in
[`eval/experiments/answer-partial-questions/`](../eval/experiments/answer-partial-questions/). The
rule's report, with the judge's verdicts and then with the hand grades, is
[`eval/experiments/answer-partial-questions-2026-12-14.txt`](../eval/experiments/answer-partial-questions-2026-12-14.txt).

## Comparing embedding models

`scripts/compare_embeddings.py` measures how well an embedding model would retrieve, before the
product uses one. For each variant, which is an Ollama embedding model with the text it's given, it
embeds every chunk in the index and every answerable golden question. It ranks the chunks for each
question by cosine similarity, and scores the first 20 exactly as `score_retrieval.py` does, so its
ranks and totals compare directly with keyword search's. It never changes the index.

From the repository root, with Ollama running and the models pulled:

```
python -m scripts.compare_embeddings --variant embeddinggemma/title
```

Without `--variant` it runs every entry in the script's table, each with the prefixes its model card
asks for. [Testing more candidates](#testing-more-candidates) lists them.

- **`--variant`** can be repeated. A fusion runs its two variants too. A name that isn't in the
  table runs that Ollama model with no prefixes, for information, and the output says so.
- **`--status-aware` and `--no-status-aware`** turn status-aware ranking on or off for every ranking,
  as they do for `score_retrieval.py`. It's on by default, as queries retrieve, and each ranking's
  name then ends in `+status`.
- **`--data-dir`, `--golden` and `-v`** work as they do for `score_retrieval.py`. Ollama's address
  comes from `query.toml`, or `OLLAMA_BASE_URL` when it's set.

Each entry in the table is a variant or a fusion.

- **A variant** is an Ollama model and the text it's given:
  - a prefix for chunks and one for questions;
  - how the chunk's heading is embedded: as a line before its text, not at all, or in the title field
    of the model's document prompt, as `title: <heading> | text: <text>`;
  - optionally, the RFC's title in the heading, as in `RFC 9113 (HTTP/2) section 5.1: Stream States`.
- **A fusion** fuses two variants' rankings by reciprocal rank fusion, with k = 60 and equal weights,
  before status-aware ranking.

Each entry also has a role:

- **current:** the choice the others are measured against. It's `embeddinggemma/title`, which
  embeds as the packaged `ingest.toml` does, so its ranks are the index's;
- **tested:** a candidate, tested in table order. If `--variant` leaves out a tested candidate, the
  ones after it are reported for information, so that a run of some entries can't start the sequence
  over at a later candidate. The header says why;
- **information:** reported in full, but not tested. Every other entry is information now: none
  can be tested again on the questions that chose the current variant, so a candidate to test needs
  new questions.

The output begins with what was compared:

- each entry's role, and each variant's model, digest, size, context, prefixes and heading setting;
- whether status-aware ranking is on;
- the index's chunk count and settings;
- the golden set's SHA-256.

Then come keyword search's ranks and totals, each variant's, each variant's hybrid with keyword
search, and each fusion's, in the form described in [Reading the output](#reading-the-output). Each
variant's report also gives the mean time to embed one question.

Next is a side-by-side table of the totals. Its columns give each model's milliseconds per question
(a fusion's is the sum of its two models'), and how many of the questions keyword search doesn't find
in its first 20 each ranking finds in its first 20, and in its first 5.

The output ends with the test against the current variant, described in
[Telling a difference from noise](#telling-a-difference-from-noise):

- one line per tested candidate, in order, with the questions it gains and loses in the first 5, the
  p-value, and whether it passes;
- after a failure, the later candidates' lines, marked as not tested, for information;
- the counts for each tested candidate run without an earlier one, for information;
- the same counts for each information variant;
- the outcome.

- **The hybrid:** each model's first 20 results fused with keyword search's first 20 by reciprocal
  rank fusion, so that a chunk at rank r in a list adds 1 / (60 + r) to its score. It shows how well a
  model complements keyword search. It isn't the product's hybrid search, which chooses its own
  settings.
- **Question times:** each question is embedded alone, as a query is, after one call that loads the
  model and isn't timed. They're measured on whatever machine runs the script, so they compare models
  with each other rather than predict a server's speed.
- **Texts too long:** the script asks Ollama not to truncate, so a text longer than the model's
  context fails loudly. Ollama counts tokens for a whole request, so the script also embeds the chunks
  likeliest to be longest one at a time, and reports the longest it finds against the context.
- **The cache:** each variant's chunk vectors are kept in `eval-runs/embeddings/` in the data
  directory, so a rerun embeds only the questions. They're embedded again when the index file, the
  model's digest, the chunk prefix or the heading setting changes. Delete the folder to start fresh.

It exits with status 1 before embedding anything when a model isn't installed, naming the
`ollama pull` to run, and before calling Ollama for a missing index or a label problem. When a text is
too long, it names the model and the text, says nothing was scored for that variant, and exits with
status 1. It exits with status 0 once every variant is scored.

The first comparison, which chose `nomic-embed-text` for step 3 of the roadmap, is saved in
[`eval/experiments/compare-embeddings-2026-12-03.txt`](../eval/experiments/compare-embeddings-2026-12-03.txt).

### Measured again on 80 questions

Step 4 ran the comparison again on 2026-12-09, on the 80 answerable questions of the 100-question
golden set, with the same variants and the same model digests. The rule was fixed beforehand. The
deciding score is still each model's hybrid hit@5, as in the first comparison. Another model replaces
`nomic-embed-text` only if its hybrid beats `nomic-embed-text`'s under the
[noise test](#telling-a-difference-from-noise), and its own hit@5 is no worse. The task prefixes and
the heading line stay unless removing one passes the same test.

| Variant | hit@5 | Hybrid hit@5 | Hybrid MRR | Hybrid trap rate | Hybrid gained, lost | Net, needed |
| --- | --- | --- | --- | --- | --- | --- |
| `nomic-embed-text` | 50/80 | 47/80 | 0.49 | 6/16 | - | - |
| without prefixes | 48/80 | 47/80 | 0.46 | 8/16 | 2, 2 | 0, 4 |
| without heading line | 42/80 | 43/80 | 0.44 | 5/16 | 2, 6 | −4, 6 |
| `embeddinggemma` | 54/80 | 52/80 | 0.49 | 6/16 | 8, 3 | +5, 7 |
| `qwen3-embedding:0.6b` | 44/80 | 49/80 | 0.47 | 7/16 | 6, 4 | +2, 7 |
| `bge-m3` | 44/80 | 47/80 | 0.45 | 8/16 | 4, 4 | 0, 6 |

No hybrid passes, so **`nomic-embed-text` stays, with its task prefixes and heading line**. These
scores have no status-aware ranking, as in the first comparison.

- **`embeddinggemma` comes closest.** Its hybrid gains 8 questions and loses 3, a net of 5, which is
  2 short of the 7 the test needs. On its own it has the best hit@5, 54/80, but with the status step
  off its trap rate is 9/16, against 4/16 for `nomic-embed-text`. A fixed margin of 4 questions, which
  was considered before the noise test, would have let it pass.
- **The heading line matters more than the prefixes.** Without it, the hybrid loses a net of 4, and
  without the prefixes it's level. The first comparison showed the same.
- **`nomic-embed-text` alone, at 50/80, scores above its hybrid with keyword search, at 47/80.** The
  rule decides on the hybrid, as the first comparison fixed it. The product's own hybrid settings are
  measured in [Hybrid search](#hybrid-search).

The full output, with the questions each hybrid gains and loses, is in
[`eval/experiments/compare-embeddings-2026-12-09.txt`](../eval/experiments/compare-embeddings-2026-12-09.txt).

### Testing more candidates

Step 4's third change measured more candidates as queries run, with status-aware ranking on, against
`nomic-embed-text`. The script's table held them, with these roles. They have moved since: the
[switch to `embeddinggemma`](#switching-to-embeddinggemma) made `embeddinggemma/title` current and
every other entry information.

| Entry | Role | What it measures |
| --- | --- | --- |
| `nomic-embed-text` | current | The model queries use, with its task prefixes and heading line |
| `embeddinggemma/title` | tested, 1st | `embeddinggemma` with the heading in its prompt's title field, as its model card recommends |
| `embeddinggemma-2:270m` | tested, 2nd | `embeddinggemma`'s successor. Every size shares this 270M text model |
| `nomic-embed-text + embeddinggemma` | tested, 3rd | The two models fused |
| `embeddinggemma` | information | As in the first comparison, now with the status step |
| `snowflake-arctic-embed2` | information | A retrieval model with `query: ` before questions |
| `qwen3-embedding:4b` | information | A larger Qwen3 model, with the same instruction as the 0.6b |
| `nomic-embed-text/rfc-title` | information | The RFC's title added to the heading line |
| `qwen3-embedding:8b` | information | A ceiling: how much a far larger model gains |
| `nomic-embed-text/no-prefix`, `/no-heading`, `qwen3-embedding:0.6b`, `bge-m3` | information | The first comparison's other variants |

It ran on 2026-12-09 on the 80 answerable questions. The index and golden set were unchanged. The
rule was fixed beforehand: the three tested candidates, in that order, each under the
[exact sign test](#telling-a-difference-from-noise) at p ≤ 0.05, stopping at the first failure. As a
check, `nomic-embed-text+status` matches `score_retrieval.py`'s default report rank for rank, and its
hybrid with keyword search matches `--method hybrid --fusion-k 60 --vector-weight 1`.

| Ranking, status on | hit@1 | hit@5 | MRR | Trap rate | ms/question | Gained, lost | p | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `nomic-embed-text` | 28/80 | 53/80 | 0.48 | 1/16 | 11.1 | - | - | current |
| `embeddinggemma/title` | 30/80 | 60/80 | 0.52 | 2/16 | 17.0 | 8, 1 | 0.020 | passes, review needed |
| `embeddinggemma-2:270m` | 20/80 | 51/80 | 0.42 | 3/16 | 19.6 | 7, 9 | 0.77 | fails |
| `nomic-embed-text + embeddinggemma` | 32/80 | 57/80 | 0.54 | 1/16 | 28.3 | 6, 2 | 0.14 | not tested |
| `embeddinggemma` | 33/80 | 58/80 | 0.54 | 0/16 | 17.2 | 8, 3 | 0.11 | information |
| `snowflake-arctic-embed2` | 28/80 | 55/80 | 0.50 | 1/16 | 21.7 | 5, 3 | 0.36 | information |
| `qwen3-embedding:4b` | 31/80 | 57/80 | 0.54 | 1/16 | 22.7 | 13, 9 | 0.26 | information |
| `nomic-embed-text/rfc-title` | 29/80 | 54/80 | 0.52 | 1/16 | 11.9 | 6, 5 | 0.50 | information |
| `qwen3-embedding:8b` | 26/80 | 61/80 | 0.51 | 1/16 | 26.0 | 14, 6 | 0.058 | information |
| `nomic-embed-text/no-prefix` | 26/80 | 53/80 | 0.47 | 1/16 | 10.3 | 3, 3 | 0.66 | information |
| `nomic-embed-text/no-heading` | 25/80 | 45/80 | 0.43 | 0/16 | 10.3 | 2, 10 | 0.997 | information |
| `qwen3-embedding:0.6b` | 21/80 | 49/80 | 0.41 | 1/16 | 15.1 | 6, 10 | 0.89 | information |
| `bge-m3` | 28/80 | 45/80 | 0.46 | 4/16 | 18.0 | 2, 10 | 0.997 | information |

**`embeddinggemma` with the heading in its title field passes, marked review needed.**

- **The win.** It finds 8 questions in the first 5 that `nomic-embed-text` doesn't, and loses 1
  (`rfc9111-cached-response`). Its hit@5 is 60/80 against 53/80, and its MRR 0.52 against 0.48.
- **The guardrail.** Its trap rate is 2/16 against 1/16. The extra trap is `rfc9110-login-required`:
  its expected section isn't in the first 20, and an obsolete section is, below the first 5. Its stale
  exposure is 0/16, against 1/16.
- **The owner's review.** The owner accepted the higher trap rate.
- **What happened next.** [The index switched to it](#switching-to-embeddinggemma), with ingestion
  embedding each chunk as `title: <heading> | text: <text>`.

The second candidate, `embeddinggemma-2:270m`, fails with 7 gained and 9 lost, which ends the
sequence. The fusion wasn't tested. Its counts are reported for information.

What the other rankings show, for information only:

- **The two Qwen3 models.** `qwen3-embedding:8b` has the highest hit@5, 61/80, but at p = 0.058 it
  wouldn't have passed even as a tested candidate, and it's the largest model by far. Both Qwen3
  models gain many questions and lose many: 13 and 9 for the 4b, 14 and 6 for the 8b.
- **`embeddinggemma` without a title.** It has the best MRR, 0.54, and no traps, but its gain over
  `nomic-embed-text` (8, 3) isn't significant. The title moves it from 58/80 to 60/80 in hit@5, but
  lowers its hit@1 from 33 to 30.
- **The heading line still matters most for `nomic-embed-text`.** Without it, hit@5 falls to 45/80.
  The RFC's title in the heading line changes little.

Because these results are for information, none can be tested again on the same 80 questions.
Confirming one would need new questions. Question times were measured on the local RTX 4090 through
Ollama, so they compare models rather than predict a CPU server's speed.

The full output, with every question gained and lost, is in
[`eval/experiments/compare-candidates-2026-12-09.txt`](../eval/experiments/compare-candidates-2026-12-09.txt).

### Switching to embeddinggemma

Step 4's fourth change switched the index to `embeddinggemma`, with each chunk's heading in its
prompt's title field. The packaged `ingest.toml` sets `heading = "title"`, an empty document prefix
and the question prefix `task: search result | query: `. Chunking didn't change, so the rebuilt
index holds the same 5,261 chunks the comparison measured.

**The rebuilt index reproduces the comparison exactly.** `score_retrieval.py`, with vector search
and status-aware ranking as queries use them, gives every one of the 80 answerable questions the
rank, trap and exposure that the `embeddinggemma/title+status` section of the comparison gives it.

| Retrieval, status on | hit@1 | hit@5 | MRR | Trap rate | Stale exposure |
| --- | --- | --- | --- | --- | --- |
| `nomic-embed-text`, before | 28/80 | 53/80 | 0.48 | 1/16 | 1/16 |
| `embeddinggemma`, title field | 30/80 | 60/80 | 0.52 | 2/16 | 0/16 |
| Hybrid on the new index, k = 10, w = 2, for information | 31/80 | 56/80 | 0.52 | 1/16 | 0/16 |

Hybrid search's settings were chosen with `nomic-embed-text` and weren't retuned. On the new index
it finds 4 fewer questions in the first 5 than vector search, which stays the default.

**One answer run, for information.** `llama3.2` answered the 100 questions from the new index. The
table sets its counts beside [the v0.4.0 rescore](baselines.md#v040-rescored-on-100-questions),
which used `nomic-embed-text`:

| Measure | v0.4.0 rescore | `embeddinggemma` |
| --- | --- | --- |
| Cited an expected section | 44/80 | 52/80 |
| Misses put down to retrieval | 27 | 20 |
| Misses put down to generation | 9 | 8 |
| Stale-trap answers citing an obsolete RFC | 0/16 | 0/16 |
| Out-of-corpus questions declined | 14/20 | 9/20 |
| Answerable questions declined | 4/80 | 3/80 |
| Rejected answers | 0/100 | 2/100 |
| Errors | 0/100 | 1/100 |

By kind, an expected section was cited for 10/16 direct, 13/16 multi-section, 8/16 stale-trap, 8/16
version-specific and 13/16 partial questions, against 8, 12, 6, 8 and 10 in the rescore.

- **Citations improve with retrieval.** 7 fewer misses are put down to retrieval.
- **Fewer out-of-corpus questions are declined.** The 6 the rescore answered are still answered.
  Four more are answered now (`dns-over-https`, `json-object-decode`, `hsts-preload-list` and
  `ssl3-poodle-attack`), and `socket-reuseaddr`'s answer is rejected. Whether the model declines
  depends on the passages it's given, and closer passages give it more to answer from. Step 4's
  abstention change tunes this on the model that will serve answers.
- **One run, not a test.** Generation at temperature 0 isn't fully repeatable, and the switch was
  decided by retrieval alone.

Answer correctness wasn't graded. The step 4 release baseline grades it, once the cloud model is
chosen. The retrieval runs are in
[`eval/experiments/retrieval-embeddinggemma-2026-12-09.txt`](../eval/experiments/retrieval-embeddinggemma-2026-12-09.txt),
and the answer run's report in
[`eval/experiments/answers-embeddinggemma-2026-12-09.txt`](../eval/experiments/answers-embeddinggemma-2026-12-09.txt).

## Hybrid search

Hybrid search fuses the first 20 results of vector search and of keyword search by weighted
reciprocal rank fusion. A passage at rank r adds w / (k + r) to its score for its vector rank, and
1 / (k + r) for its keyword rank, and the passages are ranked by the sum, ties broken by chunk ID. k is
the fusion constant: the smaller it is, the more the first few ranks count compared with the rest. w is
the vector weight: above 1, vector search outvotes keyword search where they disagree. It always fuses
20 of each, so a search for 5 passages gives the first 5 of a search for 20, and it returns at most 40.

### Choosing the settings, and whether hybrid is the default

Four settings were fixed before measuring, each for a stated reason: k = 60 (the usual default) and
k = 10, each with w = 1 and w = 2. So was the rule. The setting with the highest hit@5 is the best, with
ties going to the higher MRR. It becomes the default method only if it has hit@5 of at least 25/33,
which is 3 above vector search alone, MRR of at least 0.47, and a trap rate of at most 2/9. A smaller
gap is within noise for 33 questions.

Measured on 2026-12-05, with each method scored by `score_retrieval.py`:

| Ranking | hit@1 | hit@5 | MRR | trap rate |
| --- | --- | --- | --- | --- |
| vector | 11/33 | 22/33 | 0.47 | 1/9 |
| keyword | 6/33 | 17/33 | 0.30 | 3/9 |
| hybrid, k = 60, w = 1 | 11/33 | 20/33 | 0.50 | 2/9 |
| hybrid, k = 60, w = 2 | 10/33 | 22/33 | 0.48 | 1/9 |
| hybrid, k = 10, w = 1 | 11/33 | 22/33 | 0.50 | 2/9 |
| hybrid, k = 10, w = 2 | 10/33 | 23/33 | 0.48 | 2/9 |

The best setting is k = 10, w = 2, at 23/33, 2 short of the bar, so **vector search stays the
default**. `--method hybrid` uses k = 10, w = 2. Against vector search, it brings
`tls13-resumption` and `tls-certificate-formats` into the first 5, and drops
`websocket-message-fragmenting` out of them.

What the grid shows:

- With k = 60 and w = 1, the same fusion as the embedding comparison's, every rank is the same as that
  comparison's, which checks this implementation against it.
- A smaller k keeps a passage that one method ranks first from being outvoted by passages both methods
  rank lower. With k = 60, `tcp-data-in-syn`, which both methods rank first, falls to 6th. With k = 10
  it's 3rd or 2nd.
- A higher w keeps vector search's passage where keyword search finds nothing relevant. Keyword search
  doesn't index RFC numbers, so it misses `rfc4346-required-ciphers` and `rfc8446-client-first-msg`.
  With w = 1 both fall out of the first 5, and with k = 10 and w = 2 both stay there.
- Fusion lifts two `stale-trap` questions whose current RFC keyword search ranks higher than vector
  search does, but it also brings in obsolete RFCs, so the trap rate is 2/9 at three of the four
  settings.

Step 4 measures the hybrid again on the larger golden set. The six reports, the ranks side by side, and
the questions each setting gains and loses against vector search are in
[`eval/experiments/compare-fusion-2026-12-05.txt`](../eval/experiments/compare-fusion-2026-12-05.txt).

#### Telling a difference from noise

Retrieval is deterministic, so the same index and questions give the same ranks every time. The noise
is in which questions the golden set happens to hold. Two rankings are scored on the same questions,
so only the questions they disagree on say which is better. For a challenger against the current
choice, count the questions it finds in the first 5 that the current choice doesn't (gained), and the
reverse (lost).

**The exact sign test.** If the two were equally good, each disagreement would be a fair coin flip.
The challenger's p-value is the chance of at least `gained` heads in `gained + lost` flips, which is
one-sided because the question is whether the challenger is better. With no disagreements it is 1.
The challenger wins if p ≤ 0.05.

**Several challengers: a fixed sequence.** Testing several challengers at 0.05 each would let one pass
by luck far more often than 5% of the time. So a comparison of several fixes, before it runs, a short
list of candidates to test, in order, and measures the rest for information only.

1. The first candidate is tested at p ≤ 0.05.
2. If it passes, the next is tested at p ≤ 0.05, and so on.
3. The first failure ends the sequence. That candidate fails, and those after it aren't tested.

Each test spends the full 5% only because every test before it passed, so the chance that any
candidate passes by luck stays at most 5%. The order should put first the candidates most likely to
win.

After a failure, the later candidates' counts and p-values are still reported, marked for information,
and so are those of every information-only ranking. They can't justify a switch, and they can't be
tested again on the same questions later, because those questions are what singled them out.
Confirming such a result needs new questions.

| Questions they disagree on | Gained–lost needed |
| --- | --- |
| 4 | can't pass |
| 5 to 7 | every one gained, none lost |
| 8 | 7–1 |
| 10 | 9–1 |
| 12 | 10–2 |
| 16 | 12–4 |
| 20 | 15–5 |

With 80 questions, the test can only see large differences. The table gives how often a candidate
that really is better passes, with 16 disagreements. It compares the first in the sequence with Holm's
correction over 7 candidates, which was first planned for step 4's third change:

| Real gain in hit@5 | First in the sequence | Holm's correction over 7 |
| --- | --- | --- |
| +5 of 80 | 29% | 5% |
| +8 of 80 | 63% | 20% |
| +11 of 80 | 92% | 56% |

A candidate later in the sequence passes only if every one before it did, so its chance is lower.

**The heuristic it replaced.** The rules set on 2026-12-09, for the second comparison and the grid,
used a cutoff instead:

> gained − lost ≥ ⌈2 · √(gained + lost)⌉

The net would vary by about √(gained + lost) if the two were equally good. The cutoff is a
two-standard-deviation heuristic, not a calibrated 95% test. With few disagreements the approximation
is loose: 4 gained and 0 lost passes, but under the coin-flip assumption that happens by chance 6.25%
of the time one-sided, or 12.5% two-sided. Nor does the cutoff correct for picking the best of several
candidates first, so a challenger chosen from many has a better chance of passing by luck than one
tested alone. Its results above and below are kept as they were measured.

| Questions they disagree on | Net gain needed |
| --- | --- |
| 3 or fewer | can't pass |
| 4 | 4 |
| 6 | 5 |
| 9 | 6 |
| 12 | 7 |
| 16 | 8 |
| 25 | 10 |

MRR and trap rate are guardrails rather than tests. A challenger that wins with a lower MRR or a higher
trap rate than the current choice still passes, marked for the owner's review before anything
switches. The trap rate is measured on 16 questions, so a fixed cap would turn on one or two of them.

#### The grid on 80 questions

Step 4 scored the same grid again on 2026-12-09, on the 80 answerable questions of the 100-question
golden set, with status-aware ranking on, as queries run. The best setting is still the one with the
highest hit@5, with ties going to the higher MRR. It becomes the default only if it beats vector
search under the noise test above.

| Ranking | hit@1 | hit@5 | MRR | Trap rate | Stale exposure | Gained, lost | Net, needed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| vector | 28/80 | 53/80 | 0.48 | 1/16 | 1/16 | - | - |
| hybrid, k = 60, w = 1 | 31/80 | 48/80 | 0.50 | 1/16 | 0/16 | 3, 8 | −5, 7 |
| hybrid, k = 60, w = 2 | 30/80 | 53/80 | 0.50 | 1/16 | 1/16 | 4, 4 | 0, 6 |
| hybrid, k = 10, w = 1 | 31/80 | 50/80 | 0.51 | 1/16 | 0/16 | 4, 7 | −3, 7 |
| hybrid, k = 10, w = 2 | 30/80 | 54/80 | 0.51 | 1/16 | 0/16 | 4, 3 | +1, 6 |

The best setting is k = 10, w = 2 again, 1 question ahead of vector search where the test needs 6, so
**vector search stays the default**. No guardrail applies.

What the grid shows:

- With the status step off, k = 60 and w = 1 matches the embedding comparison's
  `nomic-embed-text + keyword` on every rank, and vector search matches its `nomic-embed-text`.
- Every setting raises hit@1, from 28 to 30 or 31, and MRR, from 0.48 to 0.50 or 0.51, but none
  raises hit@5 by more than 1. A query sends the first 5 passages, so hit@5 decides.
- The settings agree on what fusion changes. All four bring `http3-qpack-head-of-line` (9th to 2nd),
  `rfc-6125-common-name-check` (6th to 1st) and `tls13-observer-ech` (8th to 2nd) into the first 5.
  All four push `websocket-message-fragmenting`, `tcp-selective-ack` and
  `rfc9325-tls-version-support` out of it, each from 5th.
- A smaller k and a higher w help again, as on 33 questions. With k = 60, `tcp-newreno-multiple-losses`,
  which vector search ranks first, falls to 6th, and with k = 10 and w = 2 it's 3rd. With w = 1,
  `rfc4346-required-ciphers` falls from 3rd to 6th, and with k = 10 and w = 2 it stays 3rd.
- With the status step on, fusion doesn't raise the trap rate, which is 1/16 at every setting. With
  the step off, the hybrids' trap rates are 4/16 to 6/16, against vector search's 4/16.

The step-on and step-off reports, both comparison tables, the ranks side by side, and the questions
each setting gains and loses are in
[`eval/experiments/compare-fusion-2026-12-09.txt`](../eval/experiments/compare-fusion-2026-12-09.txt).

## Status-aware ranking

Status-aware ranking is a step after any retrieval method. `rfc-ingest` reads each RFC's
`Obsoletes:` header and records in the index which corpus RFCs another corpus RFC replaces.
`Updates:` doesn't count, because an updated RFC is still in force. At query time, the step takes the
method's first 20 results and moves every passage from an obsolete RFC below every passage from a
current one, keeping the method's order within each group. Results past the 20th keep their order, so
a search for 5 is still the first 5 of a search for 20.

An RFC that the question names is never moved down: "RFC 8446", "rfc7230", "RFC-7540", and lists
such as "RFCs 7231, 7232 or 7233". A number without "RFC" before it doesn't name an RFC. A
`version-specific` question that names only a version, such as "TLS 1.2", isn't recognized.

When fewer than five of the first 20 come from current RFCs, the best obsolete passages fill the rest
of the five a query sends.

### Whether it's the default

A rule fixed before measuring decided whether status-aware ranking is on by default: with vector
search, stale exposure at most 4/9, version-specific hit@5 at least 6/8, and overall hit@5 at least
21/33. On the golden set:

| Ranking | hit@1 | hit@5 | MRR | Stale exposure | Trap rate |
|---|---|---|---|---|---|
| vector, step off | 11/33 | 22/33 | 0.47 | 9/9 | 1/9 |
| **vector, step on** | 12/33 | **25/33** | 0.50 | **2/9** | 0/9 |
| hybrid, step on, for information | 13/33 | 23/33 | 0.55 | 1/9 | 0/9 |

The rule passed, so **status-aware ranking is on by default**. With the step off, every rank matched
the vector run in the hybrid comparison.

- **Exposure fell from 9/9 to 2/9.** The two left are expected. `rfc5246-replaced` names RFC 5246, so
  its passages keep their places. `tls-certificate-formats` has only four current passages in its
  first 20, so the best obsolete one fills the fifth place, as designed.
- **Three questions came into the first 5, and none left:** `tls13-resumption` (8 to 5),
  `tls-certificate-formats` (9 to 3) and `tcp-selective-ack` (6 to 5). `http-valid-methods` moved
  from 4 to 1, and `rfc8446-client-first-msg` from 4 to 2, because RFCs 2246 and 4346, which it
  doesn't name, moved down.
- **`tls12-first-message` fell from 6 to 12.** It asks about "TLS 1.2" without naming RFC 5246, so its
  passages move down. It was already outside the first 5, so version-specific hit@5 stayed 7/8.

With about 8 questions of each kind, a change of one or two is noise. Step 4 measures again on the
larger golden set. The three reports and the ranks side by side are in
`eval/experiments/compare-status-2026-12-05.txt`.

## Choosing the chunk size

The chunk size is the most characters a chunk may hold, `max_chunk_chars` in `ingest.toml`. Two
limits bound it, each in a different model's tokens:

- **The embedding model's token limit,** `embedding_model.max_tokens`. Ingestion checks that
  `max_chunk_chars / chars_per_token` fits within it, where `chars_per_token` in `ingest.toml` is the
  embedding model's ratio.
- **The answer model's prompt budget.** A query checks, before calling the model, that
  `retrieval.limit` passages of `ceil(max_chunk_chars / chars_per_token)` tokens each, plus the
  prompt and answer allowances, fit within the active provider's limit. For Ollama the limit is the
  context window, `llm.ollama.num_ctx`, and `llm.ollama.chars_per_token` is the model's measured
  ratio. For Anthropic it's `llm.anthropic.max_prompt_tokens`, 100,000, below which Claude Haiku 5.5
  is billed at its lower rate, and `llm.anthropic.chars_per_token` is 1.0: a bound, not a
  measurement, since a token is never shorter than one character of the mostly ASCII corpus.

### Counting tokens

The embedding model's ratio and the Ollama answer model's are measured on the corpus with
`scripts/count_tokens.py`:

```
python -m scripts.count_tokens --data-dir DIR
```

It counts every chunk of the index twice:

- **in the embedding model's tokens,** as ingestion embeds it, with the document prefix and heading
  setting the index records;
- **in the Ollama answer model's tokens,** in `[llm.ollama]`, as the answer prompt shows the
  passage: its header line, naming its label, RFC and section, and then its text.

Each count is one Ollama call with one text, because Ollama counts a whole call, not each text in it.
For the answer model, each passage is counted after the blank line that comes before it in the
prompt, and the count for the blank line alone is subtracted. That leaves out the beginning-of-text
token, as the passage's place in the prompt does. An empty prompt can't be used for this: Ollama only
loads the model for one, and counts nothing.

- **The order:** chunks are counted in a fixed shuffled order, so that consecutive embedding calls
  rarely share a beginning that Ollama could reuse from its cache. Every passage the answer model
  counts begins the same way, but its count includes the tokens Ollama reuses: the same passage
  counts the same whether or not its beginning is cached.
- **The recount:** the 10 longest chunks for each model are then counted again. If any count
  differs, the script stops with status 1 and reports no ratio.
- **`--config-dir`** names the directory holding `query.toml`, for the Ollama answer model and
  Ollama's address.

For each model, the script reports the chunk with the most tokens, its length in characters, and
`max_chunk_chars` divided by its tokens, rounded down to two decimal places. That is the largest
ratio for which every chunk at that size fits.

A ratio is set from the lowest measured across the sizes compared, rounded down to one decimal
place, so it holds at any of them. Dense text sets it, such as tables of numbers: the densest text
fills a whole chunk at any size. Counting takes about 0.05 s per chunk for both models together on
an RTX 4090, so about 5 minutes for 5,000 chunks.

### Comparing chunk sizes

`scripts/compare_chunk_sizes.py` compares chunk sizes on the golden set, with one index for each
size, each built by `rfc-ingest` into its own data directory. To build them, for each size:

1. Make the data directory, `chunk-sizes/<size>/` in the user data directory, and copy the
   downloaded RFCs into its `rfcs/` folder, so that nothing is downloaded again.
2. Copy the packaged `ingest.toml` and change only `max_chunk_chars`.
3. Build the index:

   ```
   rfc-ingest -v --config ingest-880.toml --data-dir ~/.local/share/rfc-qa/chunk-sizes/880
   ```

Each build embeds every chunk, which takes about 2 minutes for 5,000 chunks on an RTX 4090. Then,
from the repository root, with Ollama running:

```
python -m scripts.compare_chunk_sizes ~/.local/share/rfc-qa/chunk-sizes/*
```

- **The indexes must differ only in chunk size.** The script stops with status 1, naming the
  setting, if two record a different embedding model, digest, prefix or heading setting, or hold
  different RFCs or obsolete RFCs. It also stops if two record the same size, or if none records the
  current size.
- **Each index is named by the size it records,** and takes its role from the script's `SIZES`
  table: 1,760 characters is current, 880 and then 2,640 are tested in that order, and 1,320 and
  2,200 are for information. A size the table doesn't list is for information.
- **`--golden`, `--config-dir` and `-v`** work as they do for `score_retrieval.py`. Ollama's address
  comes from `query.toml`, or `OLLAMA_BASE_URL` when it's set.

Every answerable question is retrieved from each index as a query retrieves by default, with vector
search and status-aware ranking, 20 deep, and scored as `score_retrieval.py` scores it. The output
has four parts:

- **The header:** the embedding model with its digest, prefixes and heading setting, the golden
  set's SHA-256, and each index's size, role, chunk count and path.
- **The totals:** for each size, hit@1, hit@5, MRR, trap rate and stale exposure, as
  `score_retrieval.py` gives them. Two more columns follow:
  - **Sections in first 5:** the average number of different sections among the first 5 results.
    Smaller chunks split more sections, so several chunks of one section can fill the first 5, which
    shows as fewer sections.
  - **ms/question:** the mean time to retrieve a question, which grows with the number of chunks.
- **The ranks:** each question's rank in each index, side by side.
- **The test:** each tested size against the current one, with the test the embedding comparison
  uses, described in [Telling a difference from noise](#telling-a-difference-from-noise).
  - It counts the questions found in the first 5 that the current size misses, and the reverse.
  - It runs a one-sided exact sign test at p ≤ 0.05 on each tested size, in order, stopping at the
    first failure.
  - A passing size with a lower MRR or a higher trap rate is marked review needed.
  - The information sizes are reported with their counts and p-values, but can't be chosen on these
    questions.

**The outcome** names the passing size. If both tested sizes pass, it names the one with the higher
hit@5, and 880 when they're equal. The owner reviews that case, because the two were never tested
against each other.

### Five sizes on 80 questions

Step 4's fifth change compared five chunk sizes, each in its own index built with `embeddinggemma`
and each chunk's heading in its title field, as the packaged configuration builds it. Only
`max_chunk_chars` differed.

**1,760 characters stays.** 880 characters, tested first, found 2 questions in the first 5 that
1,760 missed and lost 6 (p = 0.96), so the test stopped there and 2,640 wasn't tested.

| Size, chars | Role | Chunks | hit@1 | hit@5 | MRR | Trap rate | Stale exposure | Sections in first 5 | ms/question |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1,760 | current | 5,261 | 30/80 | 60/80 | 0.52 | 2/16 | 0/16 | 4.44 | 41.7 |
| 880 | tested first | 9,232 | 36/80 | 56/80 | 0.57 | 1/16 | 1/16 | 3.98 | 54.1 |
| 2,640 | tested second | 4,183 | 33/80 | 60/80 | 0.54 | 2/16 | 1/16 | 4.70 | 40.3 |
| 1,320 | information | 6,526 | 32/80 | 55/80 | 0.52 | 2/16 | 1/16 | 4.28 | 47.1 |
| 2,200 | information | 4,577 | 33/80 | 60/80 | 0.54 | 2/16 | 2/16 | 4.65 | 39.0 |

- **Smaller chunks put the answer first more often, but find it in the first 5 less often.** 880
  characters has the best hit@1 and MRR, but several chunks of one section fill its first 5, which
  holds 3.98 different sections on average against 4.44, and it loses 6 questions from the first 5
  for the 2 it gains.
- **Larger chunks gain little.** 2,640 gained 1 question and lost 1, which is noise, and so did
  2,200. 1,320 gained 1 and lost 6, as 880 did.
- **hit@1 isn't tested.** The test fixed beforehand is on hit@5, the passages the model sees, so
  880's 6 more questions ranked first don't count toward it.

**The answer runs, a guardrail rather than a test.** `llama3.2` answered the 100 questions from the
current index and the two tested ones. No size passed, so no guardrail applied, and the runs are
for information.

| Measure | 1,760 | 880 | 2,640 |
| --- | --- | --- | --- |
| Cited an expected section | 48/80 | 48/80 | 54/80 |
| Misses put down to retrieval | 20 | 24 | 20 |
| Misses put down to generation | 12 | 8 | 6 |
| Stale-trap answers citing an obsolete RFC | 0/16 | 0/16 | 0/16 |
| Out-of-corpus questions declined | 9/20 | 11/20 | 10/20 |
| Answerable questions declined | 3/80 | 7/80 | 3/80 |
| Errors | 1/100 | 0/100 | 0/100 |
| Median prompt tokens | 1,554 | 966.5 | 1,918.5 |

- **One run each is noise.** The 1,760 index holds the same chunks as the one
  [Switching to embeddinggemma](#switching-to-embeddinggemma) answered from, where 52/80 cited an
  expected section, against 48/80 here. Generation varies by that much from run to run, so 2,640's
  54/80 doesn't show that larger chunks answer better.
- **Prompts grow with the chunk size.** At 2,640 characters the median prompt is about 1.2 times
  1,760's, and the longest 3,402 tokens, which raises a CPU model's answer time or a hosted API's
  cost.

**The token counts.** `count_tokens.py` counted every chunk of all five indexes with both models,
and every recount matched:

| Size, chars | `embeddinggemma`, most tokens | Ratio | `llama3.2`, most tokens | Ratio |
| --- | --- | --- | --- | --- |
| 880 | 598 | 1.47 | 446 | 1.97 |
| 1,320 | 898 | 1.46 | 671 | 1.96 |
| 1,760 | 1,166 | 1.50 | 818 | 2.15 |
| 2,200 | 1,412 | 1.55 | 1,066 | 2.06 |
| 2,640 | 1,745 | 1.51 | 1,084 | 2.43 |

At every size, `embeddinggemma`'s longest chunk is in RFC 7541's Huffman code table (Appendix B),
and `llama3.2`'s in RFC 5280's annotated dump of an example DSA certificate (Appendix C.3). The lowest ratios, both at 1,320
characters, set the packaged values: `chars_per_token = 1.4` in `ingest.toml` and
`llm.ollama.chars_per_token = 1.9` in `query.toml`. At 1,760 characters a chunk is at most 1,258 embedding
tokens, within 2,048, and a query's budget is 5,659 tokens, within 8,192.

The index was rebuilt with the packaged configuration, and `score_retrieval.py` gives every
question the rank the comparison gives it at 1,760 characters. The comparison, with the probe of
the longest chunk that found the 1,166-token figure, is in
[`eval/experiments/compare-chunk-sizes-2026-12-09.txt`](../eval/experiments/compare-chunk-sizes-2026-12-09.txt),
the token counts in
[`eval/experiments/chunk-tokens-2026-12-09.txt`](../eval/experiments/chunk-tokens-2026-12-09.txt),
and the answer runs' reports in
[`eval/experiments/answers-chunk-sizes-2026-12-09.txt`](../eval/experiments/answers-chunk-sizes-2026-12-09.txt).

## The kinds of question

| Kind | What it tests | Expected sections | Obsolete sections |
| --- | --- | --- | --- |
| `direct` | One topic, answered in one place | One or more | None |
| `multi-section` | An answer that needs more than one section | Two or more | None |
| `stale-trap` | A question an obsolete RFC also matches, though the current RFC answers it | In the current RFC | Each with `replaced_by` |
| `version-specific` | A question about an earlier version, such as TLS 1.2, so the obsolete RFC answers it | In the obsolete RFC, each with `replaced_by` | None |
| `partial` | A question the corpus answers only in part, with a `gap` naming the part it doesn't | One or more, for the part it answers | None |
| `out-of-corpus` | A question no RFC in the corpus answers | None | None |

`stale-trap` and `version-specific` pull in opposite directions. Ranking obsolete RFCs lower lowers
the trap rate, but pushed too far, it buries the answers to `version-specific` questions. Their
hit@k lines in the table by kind show both effects.

A `version-specific` question has to name the earlier version it asks about, such as "In TLS 1.2"
or "in RFC 7540". Without that, the current RFC is the right answer, and the question is a `direct`
question or a trap.

A `partial` question is scored like any answerable question: by its expected sections for retrieval,
by its citations, and as a miss when it is declined entirely. Its gap is graded only by judging, as
its gap fact.

The set was revised on 2026-12-14, where a correct answer from the corpus was graded wrong or a
question had two right answers. Five questions changed: `cert-revocation-ocsp`'s question and gap,
`tls-sni-server-name`'s second fact, `rfc9110-login-required`'s question and one expected section,
and a fact removed from each of `http-status-code-429` and `tls13-resumption`. The set went from 274
graded facts to 272. Results from before the revision name 274 facts and aren't scored again. Each
run file records the SHA-256 of the set it was scored on.

## Adding a question

Each question is a `[[question]]` table. The banner at the top of `eval/golden.toml` describes the
fields. For example:

```toml
[[question]]
id       = "http2-flow-control"
kind     = "stale-trap"
question = "How does HTTP/2 flow control stop a sender from overwhelming the receiver?"
expected = [
    { rfc = 9113, section = "5.2.1", quote = "HTTP/2 stream flow control aims to allow a variety of flow-control" },
]
obsolete = [
    { rfc = 7540, section = "5.2.1", replaced_by = 9113 },
]
```

1. **Word the question as a user would ask it.** Avoid copying the section's title or its wording.
   Search weights titles heavily, so copied words make retrieval look better than it is.
2. **Find the sections that answer it.** Search with the question, and read the first 20 results:

   ```
   rfc-search "How does HTTP/2 flow control stop a sender from overwhelming the receiver?" --limit 20
   ```

   Every section that answers the question goes in `expected`, because any one of them counts as a
   correct result. Leave out abstracts, which summarize a document rather than answer a question.
   A result matches only its exact section, so when a section and its subsections both answer,
   list each one.
3. **Quote each expected section.** Copy a phrase from one line of the RFC's text file, in the
   `rfcs/` folder of the data directory, so the reviewer can find it with `grep -F`. RFC text wraps at
   about 72 characters and often has two spaces after a full stop, so a quote that crosses a line
   won't be found.
4. **Write its key facts.** An answerable question lists one to five, each a statement that a
   correct answer makes, with one of the question's expected sections and a quote from it:

   ```toml
   key_facts = [
       { fact = "The receiver sends WINDOW_UPDATE frames to open the window as it consumes data", rfc = 9113, section = "5.2.1", quote = "WINDOW_UPDATE frame" },
   ]
   ```

   - **State one claim in each fact.** List only claims a complete answer must contain, not
     supporting detail. A fact that holds two claims can't be graded when an answer makes only one,
     so split it. "The client sends a SYN with its initial sequence number" becomes two facts:

     ```toml
     key_facts = [
         { fact = "The client starts by sending a SYN segment", ... },
         { fact = "The SYN carries the client's initial sequence number", ... },
     ]
     ```

   - **Say it so that leaving it out and contradicting it are both clear.** "It uses TCP Fast Open"
     works. "It's fast" doesn't.
   - **State the fact, not the answer to the question's wording.** "Every three-digit code from 100
     to 599 is valid", not "Yes".
   - **For a list, write one fact that any item satisfies**, such as "…, and naming any of them
     states this fact: …", rather than one fact per chosen item. Otherwise a correct answer that
     names other items is graded as missing them.
   - **For a `version-specific` question,** describe the earlier version.
   - **Copy the quote from the section, as for labels.** The label check confirms it's in the
     section's text in the index, ignoring line breaks and extra spaces.

   `out-of-corpus` questions have none. Changing a fact of a question in the calibration sheet means
   grading it again: see [Calibrating the judge](#calibrating-the-judge).
   **For a `partial` question,** write key facts for the part the corpus answers, at most four, and
   name the rest in `gap`, as a short phrase that completes "The answer says the RFCs don't answer":

   ```toml
   gap = "how QUIC resumes a session"
   ```

   Check that no RFC in the corpus answers the gap: search for it with `rfc-search … --limit 20`, as
   in step 2, and read the results. If any section answers it, the question isn't `partial`. The
   scripts don't check the gap against the index.
5. **Check which RFC is current.** An RFC's text never says that a later RFC replaced it. Only the
   newer RFC records it, in its `Obsoletes:` header near the top:

   ```
   head -12 rfc9113.txt
   ```

   The header can run onto a second line, as RFC 9110's does, so read all of it. `replaced_by` is
   the newest RFC in the corpus whose header names the obsolete RFC, judged by the month and year
   on its first page rather than by its number. RFC 4366, for example, is named by RFC 5246, from
   August 2008, and by RFC 6066, from January 2011, so its `replaced_by` is 6066. When more than one
   RFC shares the latest month, `replaced_by` is the lowest-numbered: RFC 2616 is named by RFCs 7230
   to 7235, all from June 2014, so its `replaced_by` is 7230, and RFC 7230 is named by RFCs 9110 and
   9112, both from June 2022, so its `replaced_by` is 9110.

   `replaced_by` names an RFC that replaced the whole document, not the RFC a section moved to. RFC
   2616's status codes moved to RFC 7231, but their `replaced_by` is still 7230. Section numbers can
   change between an RFC and its replacement, as RFC 8446's section 4.6.1 became RFC 9846's section
   4.7.1, so check each one.
6. **Run the checks.** `pytest tests/scripts/test_score_retrieval.py` checks the file's structure,
   and that every RFC it names is in the corpus. `python scripts/score_retrieval.py` checks that
   every section is in the index and every key-fact quote is in its section, then scores it.

The repository owner reviews each new question, its labels, key facts and quotes, in the pull
request that adds it.

## When the corpus changes

When `corpus.toml` gains an RFC, check its `Obsoletes:` header against the golden set. An RFC that
obsoletes an expected section turns that question into a trap, or changes a `replaced_by`. After
rebuilding the index, run the script: a parser or chunking change that renumbers a section shows up
as a missing label, rather than as a silent miss.
