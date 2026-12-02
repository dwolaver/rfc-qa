# Design

## Context

`scripts/score_answers.py` asks each golden question through `query()` and saves the run as JSON
Lines. The first line holds the run's metadata. Each later line holds one question's ID, kind,
retrieval rank, full `QueryResponse` and citation scores. The first real run is
`answers-20261128T144235Z.jsonl` in the data directory (llama3.2, 40 questions, about 41 KB). Its
answers are short: most are under 60 words, and several are a single word.

`scripts/score_retrieval.py` owns the golden set: it parses `eval/golden.toml` into `Question` and
`Label` values, checks each kind's rules, and checks labels against the index with
`missing_labels`. `score_answers.py` imports all of that. `generate_answer` already calls Ollama's
`/api/chat` with a JSON schema in `format` at temperature 0. The judge uses the same approach.

The GPU is an RTX 4090 with 24 GB. llama3.2 uses about 2 GB, and a 12–14B judge at 4-bit uses about
9 GB, so both stay loaded. Only llama3.2, nomic-embed-text and gemma3:270m are installed now.

## Goals / Non-Goals

**Goals:**

- Grade what an answer says, per fact, against statements drawn from the RFC text.
- Judge saved runs, so that two judges can grade the very same answers and a run can be judged
  again later.
- Make the judge's accuracy a measured, repeatable number before any score relies on it.

**Non-Goals:**

- **Faithfulness**: whether an answer agrees with the passages it was given. That needs the passages
  in the prompt and is a different measure.
- **Claims outside the key facts.** An extra made-up claim that contradicts no fact goes unnoticed.
  Small judges are least reliable at finding such claims, and they would make hand grading much
  harder.
- **"Must-not-say" facts** for stale-trap questions. A later change can add them if trap answers
  need them.
- **Changing `rfc_qa` beyond one read.** The library gains only `read_section_texts`, next to
  `list_sections`, so that the quote check doesn't open the index itself.
- **Running in CI.**

## Decisions

### Key facts live in the golden set, tied to expected sections

Each answerable question gets a `key_facts` array:

```toml
key_facts = [
    { fact = "The client must first get a Fast Open cookie from the server",
      rfc = 7413, section = "4.2.2",
      quote = "To open a TFO connection, the client MUST have obtained a cookie" },
]
```

- **Why tie facts to expected sections:** the section and quote make each fact reviewable the way
  labels are. Requiring the section to be one of the question's expected sections keeps facts drawn
  from the passages that answer the question, not from memory. If a fact needs another section, that
  section is missing from the labels and gets added there.
- **Why one to three facts:** answers this short can't fairly be held to more. A one-word answer
  ("ClientHello") can state one fact.
- **Writing facts:** each fact is a statement a correct answer must make, worded so that leaving it
  out and contradicting it are both clear. For a `version-specific` question, facts describe the old
  version, from the obsolete RFC that answers it.
- **Quote check:** the quote is checked against the index with whitespace collapsed, because a quote
  may cross a line break in the chunk text. The check extends the shared label check, so
  `score_retrieval.py`, `score_answers.py` and the judge all refuse a golden set with a stale quote.
  The existing quotes on expected sections are not checked by this change.
- **Alternative rejected:** a reference answer per question, judged for overall similarity. It is
  harder to review, the judge can't say what is wrong, and short answers would rarely look similar
  to it.

### A separate script that reads run files

`scripts/judge_answers.py` has three subcommands:

```
judge RUN [--judge-model M] [--output FILE]   ->  <run stem>.judged-<model>.jsonl
sheet RUN [--output FILE]                     ->  a grading sheet (TOML)
compare SHEET JUDGED                          ->  agreement report, pass or fail
```

- The judged file's default name includes the judge model, with `:` and `/` replaced by `-`, so two
  judges on one run don't overwrite each other.
- The judged file's first line repeats the run's model and digest and names the run file. It also
  records the judge model, its digest, the Ollama address, the commit, the golden set path and the
  golden set's SHA-256. If the key facts change later, it shows that the verdicts came from the old
  set.
- **Why separate:** calibration only means something if each judge grades the same answers as the
  hand grades. A saved run fixes the answers. It also lets the first run be judged without asking
  llama3.2 again.
- **Shared code:** the script reuses the golden-set loading and label checks from
  `score_retrieval.py`. It also reuses the digest lookup, commit state and line writing from
  `score_answers.py`, importing them rather than copying them. It reads the Ollama address and
  timeout from the query configuration, so `OLLAMA_BASE_URL` works the same way.

### One judge call per fact, constrained to JSON

The user message gives the question, the answer, one fact and its quote. A short system prompt
defines the three verdicts:

- **stated:** the answer itself says it, in any wording. Mentioning the same topic isn't enough,
  and neither is something the fact could be worked out from.
- **missing:** the answer doesn't say it or anything against it.
- **contradicted:** the answer says something that can't be true if the fact is. That includes an
  answer that gives a different mechanism, value or rule for what the fact describes.

The prompt tells the judge to grade only that fact, and that the quote only explains what the fact
means: it isn't part of the answer.

The first calibration showed why these definitions are this precise. One candidate counted an answer
that merely named a topic as stating its facts. Both candidates read an answer that gave another
mechanism as a contradiction, where the hand grades had it as missing. The repository owner decided
that another mechanism is a contradiction, and regraded the sheet by that rule. The prompt was revised once, for both rules, and then both candidates
judged the run again. It wasn't tuned further against the same grades.

- **Request settings:** `format` is a JSON schema for `{verdict: enum, reason: string}`, at
  temperature 0, with a small `num_predict`.
- **Bad replies:** a reply that doesn't parse, has an unknown verdict, or has an empty reason becomes
  `judge-error` for that fact. Connection failures and a missing model stop the run, as they do in
  `score_answers.py`.
- **Alternative rejected:** one call per answer with every fact. It makes fewer calls (33 against
  about 80), but a small judge tends to blur several verdicts, and one bad reply loses every fact of
  the answer. At about a second per call, time doesn't matter.

### Outcomes and how judge errors count

The question outcomes follow the spec. A contradiction decides first, then a judge error, then the
counts of stated facts. `judge-error` questions are reported but left out of the correctness shares,
so that a flaky judge reads as errors, not as wrong answers.

Only answers with the citation outcome `correct` or `wrong-cite` are judged. Those are the found
answers to answerable questions. The rest are `not attempted`. `out-of-corpus` questions are left out
entirely, because citation scoring already grades them.

### Calibration: generated sheet, committed with its run

- **Generating the sheet:** `sheet` writes one `[[grade]]` entry per fact it would judge. Each entry
  has the question ID, the fact's position, and the question, answer and fact text for reading. Its
  `verdict = ""` is left for the person grading to fill in.
- **What gets committed:** the run file and its sheet are committed together under
  `eval/calibration/`. The run file lives in the user's data directory and would otherwise be lost,
  and calibration can only be repeated against the exact answers that were graded. The run is about
  41 KB.
- **Comparing:**
  - `compare` refuses to compare when the judged file and the sheet name different runs, or when any
    entry is ungraded.
  - It matches facts by question ID and position. A `judge-error` verdict counts as a disagreement.
  - It prints overall agreement, a 3×3 table (plus a judge-error row), contradiction recall as a rate
    with its count, and every disagreement with the judge's reason.
- **The bar:** at least 85% agreement and at least 80% contradiction recall. It is fixed in the
  script, not configurable, so a result can't pass by changing the threshold. If the sheet has no
  contradicted facts, recall is reported as not measurable, and the judge fails until the sheet has
  some.
- **The default judge:** `compare` reports pass or fail and exits with status 0 either way. The
  default judge is a constant in the script, set during apply to a judge that passed. Its name and
  digest, the comparison result and the date are recorded in `docs/evaluation.md`.

### Choosing the judge

Candidates come from model families other than Llama, around 12–14B: qwen2.5:14b and gemma3:12b
first. If neither passes, try one larger model that still fits in 24 GB at 4-bit, such as
gemma3:27b. If that fails too, the change still ships the scripts, facts and grades, and records
that no judge has passed. In that case there is no default, `--judge-model` is required, and the
baseline report says correctness scores are unvalidated.

## Risks / Trade-offs

- **Few contradictions to measure:** a run may hold 5 to 8 contradicted facts, so one miss moves
  recall by 12–20 points. → The count is printed next to the rate, and the calibration run is the
  existing one, whose answers include clear contradictions (POODLE, Sec-WebSocket-Protocol).
- **Fact wording drives the scores:** a fact worded too narrowly turns correct paraphrases into
  `missing`. → The owner reviews every fact. Calibration disagreements show bad wording too: if the
  owner and the judge both struggle with a fact, the fix is to reword the fact.
- **Grading bias:** the hand grades come from the same person who reviewed the facts. → This is
  accepted at this scale. The judge's reasons on disagreements give a second view.
- **Judge verdicts vary between Ollama versions:** they change with model updates and quantization.
  → Digests are recorded on both sides of each judged file. Calibration is repeated whenever the
  default judge or its digest changes.
- **Changing the golden set after calibration:** editing a fact changes its meaning for a sheet that
  has already been graded. → `compare` checks that each sheet entry's fact text still matches the
  golden set and reports any that don't, so that those entries get graded again.
- **Download size:** two or three candidate models are about 9–17 GB each. Pulling them is a manual
  step that apply asks about first.
