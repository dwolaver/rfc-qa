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
  a judge model, as described in [Judging answers](#judging-answers). It needs Ollama.
- `scripts/compare_embeddings.py` scores embedding models, and their hybrid with keyword search, the
  way `score_retrieval.py` scores keyword search, as described in
  [Comparing embedding models](#comparing-embedding-models). It needs Ollama.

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

It needs the index, Ollama and the configured model, so it runs locally on demand and isn't part of
CI. From the repository root, with the project installed for development:

```
python -m scripts.score_answers
```

It runs as a module, with `-m`, because it reuses the retrieval scorer's code. `--data-dir`,
`--golden` and `-v` work as they do for retrieval scoring, and `--config-dir` chooses the query
configuration as `rfc-query` does. A run of 100 questions takes about a minute on an RTX 4090 once
the model is loaded.

Before the first question it checks the golden set, checks every label against the index, and asks
Ollama for the configured model. If any of these fails, it asks nothing and exits with status 1. A
query whose model output is invalid is scored as an `error`, and the run goes on. If Ollama, the
index or the configuration stops working partway, the run stops with status 1. Otherwise it exits
with status 0, whatever the scores.

### The run file

Each run is saved as JSON Lines, one line as each question finishes, so an interrupted run keeps
what it finished. By default it's a new file in `eval-runs/` in the data directory, outside the
repository, named by the time it started, such as `answers-20261128T144235Z.jsonl`. `--output`
names another file.

The first line describes the run: the model and its digest, the Ollama address, the retrieval
method and the number of passages per query, the commit and whether the working tree had changes,
the golden set and the index. Older runs, such as the v0.3.0 baseline's, don't record the
retrieval method, which was then always keyword search, and they're still read. Each later line is one question, with its retrieval
rank, the full response and its scores.
Paths are recorded without your home directory, so a run file can be committed: a file in the
repository is relative to its root, such as `eval/golden.toml`, and one elsewhere in your home
directory starts with `~`, such as `~/.local/share/rfc-qa/index.db`.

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
can grade the very same answers, and an old run can be judged later. It needs the index, Ollama and
the judge model, so it runs locally on demand and isn't part of CI:

```
python -m scripts.judge_answers judge RUN --judge-model MODEL
```

`RUN` is the run file. `--judge-model` names the judge model in Ollama. It's required, because no
local judge has passed calibration yet: see [Calibrating the judge](#calibrating-the-judge).
`--data-dir`, `--config-dir`, `--golden` and `-v` work as they do for answer scoring. The Ollama
address and timeout come from the query configuration, so `OLLAMA_BASE_URL` works the same way.

Before the first fact it checks the golden set, checks every label and key-fact quote against the
index, reads the run file, and asks Ollama for the judge model. If any of these fails, it judges
nothing and exits with status 1. A reply from the judge that isn't a verdict becomes a `judge-error`
for that fact, and judging goes on. If Ollama stops working partway, judging stops with status 1,
keeping the questions it finished. Otherwise it exits with status 0, whatever the outcomes. A
question ID that the golden set no longer has is reported and left out.

### The judged file

Each judged run is saved as JSON Lines, one line as each question finishes. By default it goes next
to the run file, named for the run and the judge, such as
`answers-20261128T144235Z.judged-qwen2.5-14b.jsonl`, so two judges on one run don't overwrite each
other. `--output` names another file.

The first line records the run file and its SHA-256, the run's model and digest, the judge model and
its digest, the Ollama address, the commit and whether the working tree had changes, and the golden
set and its SHA-256. The golden set's hash shows which key facts the verdicts were given for. Each
later line is one question, with its outcome and, for each fact, the statement, the verdict and the
judge's one-sentence reason. Its paths are recorded the same way as a run file's.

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
the run committed in `eval/calibration/`, `answers-20261128T144235Z.jsonl`, and its graded sheet,
`answers-20261128T144235Z.grades.toml`.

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
python -m scripts.judge_answers judge eval/calibration/answers-20261128T144235Z.jsonl --judge-model MODEL
python -m scripts.judge_answers compare eval/calibration/answers-20261128T144235Z.grades.toml JUDGED
```

`compare` reports the facts the judge agrees on, the share of facts graded `contradicted` that the
judge also marked `contradicted` (contradiction recall), a table of the judge's verdicts against the
hand grades, and each disagreement with the judge's reason. A `judge-error` counts as a
disagreement. It refuses to compare, with status 1, when the sheet and the judged file are for
different runs, when an entry is ungraded or misspelled, or when an entry's fact no longer matches
the golden set. It exits with status 0 after a comparison, whether the judge passes or not.

**The bar:** a judge passes with at least 85% agreement and at least 80% contradiction recall. The
bar is fixed in the script. With no fact graded `contradicted`, recall can't be measured, and the
judge fails.

Calibrate again for a new judge, for a new digest of the same judge, and when a key fact of a graded
question changes. `compare` names each entry whose fact has changed, which needs a new grade.

### Calibration results

The calibration sheet has 78 facts from 29 answered questions: 27 graded `stated`, 44 `missing` and
7 `contradicted`. Judged on 2026-12-02 (UTC), with the judge prompt in `scripts/judge_answers.py`:

| Judge | Digest | Agreement | Contradiction recall | Result |
| --- | --- | --- | --- | --- |
| `qwen2.5:14b` | `7cdf5a0187d5` | 58/78 (0.74) | 3/7 (0.43) | fails |
| `gemma3:12b` | `b92b218582c5` | 51/78 (0.65) | 5/7 (0.71) | fails |
| `gemma3:27b` | `6be2e2ba6843` | 53/78 (0.68) | 5/7 (0.71) | fails |

No local judge has passed, so the script has no default judge, and correctness scores from these
judges are unvalidated. Each judge marked facts `stated` that the answer doesn't say, reading them
into a short answer from the question or the fact, and each missed at least two contradictions. Try
a stronger judge, such as the cloud model chosen for step 4, the same way.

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

## Comparing embedding models

`scripts/compare_embeddings.py` measures how well an embedding model would retrieve, before the
product uses one. For each variant, which is an Ollama embedding model with the text it's given, it
embeds every chunk in the index and every answerable golden question. It ranks the chunks for each
question by cosine similarity, and scores the first 20 exactly as `score_retrieval.py` does, so its
ranks and totals compare directly with keyword search's. It never changes the index.

From the repository root, with Ollama running and the models pulled:

```
python -m scripts.compare_embeddings --variant nomic-embed-text
```

Without `--variant` it runs every variant in the script's table: `nomic-embed-text` with and without
its task prefixes and section heading line, `embeddinggemma`, `qwen3-embedding:0.6b` and `bge-m3`,
each with the prefixes its model card asks for. `--variant` can be repeated. A name that isn't in the
table runs that Ollama model with no prefixes, and the output says so. `--data-dir`, `--golden` and
`-v` work as they do for `score_retrieval.py`, and Ollama's address comes from `query.toml`, or
`OLLAMA_BASE_URL` when it's set.

The output begins with what was compared: each variant's model, digest, size, context and prefixes,
the index's chunk count and settings, and the golden set's SHA-256. Then come keyword search's ranks
and totals, each variant's, and each hybrid's, in the form described in
[Reading the output](#reading-the-output). A side-by-side table of the totals ends it, with a column
for how many of the questions keyword search doesn't find in its first 20 each ranking finds in its
first 20, and in its first 5.

- **The hybrid:** each model's first 20 results fused with keyword search's first 20 by reciprocal
  rank fusion, so that a chunk at rank r in a list adds 1 / (60 + r) to its score. It shows how well a
  model complements keyword search. It isn't the product's hybrid search, which chooses its own
  settings.
- **Texts too long:** the script asks Ollama not to truncate, so a text longer than the model's
  context fails loudly. Ollama counts tokens for a whole request, so the script also embeds the chunks
  likeliest to be longest one at a time, and reports the longest it finds against the context.
- **The cache:** each variant's chunk vectors are kept in `eval-runs/embeddings/` in the data
  directory, so a rerun embeds only the questions. They're embedded again when the index file, the
  model's digest, the chunk prefix or the heading rule changes. Delete the folder to start fresh.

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
reverse (lost). The challenger wins only if

> gained − lost ≥ ⌈2 · √(gained + lost)⌉

If the two were equally good, each disagreement would be a coin flip, and the net would vary by about
√(gained + lost). The cutoff is a two-standard-deviation heuristic, not a calibrated 95% test. With few
disagreements the approximation is loose: 4 gained and 0 lost passes, but under the coin-flip
assumption that happens by chance 6.25% of the time one-sided, or 12.5% two-sided. Nor does the cutoff
correct for picking the best of several candidates first, so a challenger chosen from many has a
better chance of passing by luck than one tested alone.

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
