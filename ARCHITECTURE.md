# Architecture

[Back to README](README.md)

## Overview

rfc-qa answers natural-language questions about a curated set of IETF RFCs, and cites the RFC
sections each answer came from. It is a retrieval-augmented generation (RAG) pipeline written by hand
as the installable Python package `rfc_qa`, in `src/rfc_qa/`. Its runtime dependencies are
`requests` and `platformdirs`, and it needs Python 3.14 or later.

The package has one subpackage per stage, `ingestion`, `retrieval` and `generation`, and a few shared
modules: `chunk.py` (the `Chunk` passed between stages), `paths.py` (which configuration and data
directories to use), `errors.py` (the exceptions the library raises) and `cli.py` (what the commands
share). The two halves share one file, the index `index.db` in the data directory:

- **Ingestion (offline).** `rfc_qa.ingestion.ingest` reads the manifest `corpus.toml` and the chunk
  settings in `ingest.toml` from the configuration directory. It downloads any missing RFC text from
  rfc-editor.org with `rfc_downloader`, splits each RFC into sections with `rfc_parser`, cuts sections
  into citable chunks with `chunker`, and writes every chunk to a SQLite FTS5 keyword index with
  `rfc_qa.retrieval.keyword_index`. The index also records the configuration that built it.
- **Querying (online).** `rfc_qa.query` is the main entry point. For each question it reads
  `query.toml`, checks that the retrieved passages and answer will fit the model's context window,
  retrieves the best-matching chunks with keyword search, and passes them to
  `rfc_qa.generation.answer_generator`. That module asks a local model served by Ollama to answer
  from those passages only, as structured JSON, then maps the passages the model cited back to the
  retrieved chunks. `query` returns the answer, its citations and timings in a `QueryResponse`.

The default configuration ships inside the package, in `src/rfc_qa/config/`, and is read with
`importlib.resources`. A flag or environment variable can select another configuration directory.
Generated data, the downloaded RFCs and the index, lives in the user's data directory for rfc-qa,
such as `~/.local/share/rfc-qa` on Linux, unless a flag or environment variable selects another.

Library code raises an `RfcQaError` subclass for a failure the user or the environment causes, and
never prints. It logs progress to loggers under `rfc_qa`, which stay silent unless a program
configures logging or a command is run with `-v`. The three commands report an error once, on
standard error.

A citation check proves that a cited passage was retrieved. It can't prove that the passage supports
the answer. When the model says it found an answer but no citation survives, or the answer is blank,
the query returns not found with `answer_rejected` set, so a caller can tell that apart from the
model declining.

Evaluation is a set of developer scripts in `scripts/`, outside the installed package, that read the
golden question set `eval/golden.toml`. Each question names the RFC sections that answer it, and
most list key facts that a correct answer states:

- `scripts/score_retrieval.py` searches the index with each question and reports where the first
  expected section ranks. It needs an index but no model.
- `scripts/score_answers.py` asks each question through `query()`, scores the answer by its
  citations and whether it abstained, and saves every response to a JSON Lines run file.
- `scripts/judge_answers.py` asks a judge model, through Ollama, whether each answer in a saved run
  states, leaves out or contradicts each key fact. It also writes grading sheets for hand grades and
  compares a judge's verdicts with them. The calibration run, its hand grades and three judged files
  are committed in `eval/calibration/`.

Development is supported by GitHub Actions workflows in `.github/workflows/` that gate pull
requests, a pre-commit configuration in `.pre-commit-config.yaml` with lint, format, type and secret
checks, and the `update-architecture` skill in `.claude/skills/`, which checks this file against
the code before each release.

```mermaid
flowchart LR
    cfg[("Configuration directory: corpus.toml, ingest.toml, query.toml")]
    cfg --> ingest["ingestion/ingest.py"]
    ingest --> dl["ingestion/rfc_downloader.py"]
    dl <-->|"HTTPS GET"| editor["rfc-editor.org"]
    dl --> rfcs[("data dir: rfcs/")]
    rfcs --> ingest
    ingest --> parser["ingestion/rfc_parser.py"]
    parser -->|"Section list"| ingest
    ingest --> chunker["ingestion/chunker.py"]
    chunker -->|"Chunk list"| ingest
    ingest --> kidx["retrieval/keyword_index.py"]
    kidx --> db[("data dir: index.db")]

    caller["Caller or rfc-query"] -->|"question"| query["query.py"]
    cfg --> query
    query -->|"read_metadata, search"| kidx
    db --> kidx
    query -->|"generate_answer"| gen["generation/answer_generator.py"]
    gen <-->|"POST /api/chat"| ollama["Ollama"]
    query -->|"QueryResponse"| caller

    golden[("eval/golden.toml")]
    golden --> sr["scripts/score_retrieval.py"]
    sr -->|"read_section_texts, search"| kidx
    golden --> sa["scripts/score_answers.py"]
    sa -->|"read_section_texts, search"| kidx
    sa -->|"query"| query
    sa --> run[("Run file: answers-*.jsonl")]
    run --> ja["scripts/judge_answers.py"]
    golden --> ja
    ja -->|"read_section_texts"| kidx
    ja <-->|"POST /api/chat"| ollama
    ja --> judged[("Judged file and grading sheet")]
```

## Workflows

### Choosing the configuration and data directories

```mermaid
flowchart TD
    A["resolve_config_dir(explicit)"] --> B{"explicit given?"}
    B -- yes --> D["That directory"]
    B -- no --> C{"RFC_QA_CONFIG_DIR set and not empty?"}
    C -- yes --> D
    C -- no --> P["Packaged defaults: files('rfc_qa') / 'config'"]
    D --> E{"Directory exists?"}
    E -- no --> X["ConfigError naming the path and its source"]
    E -- yes --> F["ConfigDir"]
    P --> F
```

1. `resolve_config_dir(explicit, explicit_source)` in `rfc_qa.paths` uses `explicit` if given, then
   `RFC_QA_CONFIG_DIR` if it's set and not empty, both made absolute from the working directory, and
   otherwise `packaged_config_dir()`. A selected directory that doesn't exist raises `ConfigError`,
   whose message names the path and where it came from, such as `--config-dir`. It returns a
   `ConfigDir`. A selected directory must provide every file it's asked for. The packaged defaults
   don't fill gaps.
2. `resolve_data_dir(explicit, explicit_source)` uses `explicit`, then `RFC_QA_DATA_DIR`, then
   `default_data_dir()`, which calls `platformdirs.user_data_dir("rfc-qa", appauthor=False)` each
   time. It returns a `SelectedDir` and never requires the directory to exist: ingestion creates it,
   and a query or search reports the missing index.
3. Each configuration file is read by `read_toml`, which raises `ConfigError` for a file that can't
   be opened or isn't valid TOML, with `tomllib`'s line and column in the message.

### Building the index

```mermaid
flowchart TD
    A["ingest.main parses arguments, configure_logging"] --> B["Choose corpus and config files, resolve_data_dir"]
    B --> C["run_ingestion"]
    C --> D["load_corpus validates corpus.toml"]
    D --> E["load_config validates ingest.toml"]
    E --> F["Create data-dir/rfcs and download_rfc each missing RFC"]
    F --> G["For each RFC: parse_rfc, chunk_sections, parse_obsoletes"]
    G --> H{"Every RFC produced chunks?"}
    H -- no --> X["IngestError, index left unchanged"]
    H -- yes --> I["build_index writes data-dir/index.db atomically"]
    I --> J["Return IngestSummary, print counts"]
```

1. `ingest.main` parses the command line and calls `configure_logging`. `--corpus` and `--config`
   name files directly. Only for a file no flag names does it call `resolve_config_dir(--config-dir)`
   and take `corpus.toml` or `ingest.toml` from that directory. It then calls
   `resolve_data_dir(--data-dir)` and `run_ingestion(corpus_path, config_path, data_dir)`. Any
   `RfcQaError` is passed to `report_error`, which prints it to stderr, and the exit status is 1.
2. `load_corpus` reads the manifest and returns a list of `CorpusEntry`. The `rfcs` array must be
   non-empty, and each entry needs a positive integer `number`, a `family` from `FAMILIES` (`http`,
   `tls`, `tcp`) and a non-empty `title`. A repeated number is an error. Every problem raises
   `ConfigError`.
3. `load_config` reads `ingest.toml` and returns an `IngestConfig`, or raises `ConfigError`.
   `target_chunk_tokens` may not exceed `embedding_model.max_tokens`. `IngestConfig.max_chunk_chars`
   is `int(target_chunk_tokens * chars_per_token)`, and must be at least 1.
4. Ingestion creates `<data-dir>/rfcs/` if needed and calls `download_rfc(number, directory)` for
   every RFC whose `rfc<number>.txt` is missing. A `DownloadError` stops the run. `download_rfc`
   fetches `https://www.rfc-editor.org/rfc/rfc<number>.txt` with `Accept-Encoding: identity`, and
   verifies a 200 status, a non-empty body, the `Content-Length` when present and that the first
   4,096 bytes name the requested RFC. It writes the file through a temporary file, `fsync` and
   `os.replace`.
5. For each RFC in manifest order, the text is read as UTF-8 (undecodable bytes replaced) and passed
   to `parse_rfc`, which calls `remove_page_furniture` and returns the retained `Section` objects.
   `chunk_sections` then splits each section with `split_text` and returns `Chunk` objects carrying
   the manifest's title and family. An RFC that can't be read or produces no chunks raises
   `IngestError`. `parse_obsoletes` reads the RFC numbers in the same text's `Obsoletes:` header, and
   each one that is in the corpus is recorded as obsoleted by this RFC. `Updates:` is ignored.
6. Only after every RFC has produced chunks, `build_index(chunks, metadata, path, vectors,
   obsolete)` writes a new SQLite database to a temporary file in the same directory and moves it
   over `<data-dir>/index.db`. On failure it raises `IndexBuildError` and the old index is kept.
7. `run_ingestion` returns an `IngestSummary`, and `main` prints the RFC count, chunk count and
   largest chunk size.

### Answering a question

```mermaid
sequenceDiagram
    participant C as Caller
    participant Q as query.py
    participant K as keyword_index.py
    participant R as retriever.py
    participant G as answer_generator.py
    participant O as Ollama
    C->>Q: query(user_query, config_dir, data_dir)
    Q->>Q: check the query, resolve_config_dir, load_query_config, resolve_data_dir
    Q->>K: read_metadata(index_path)
    K-->>Q: target_chunk_tokens
    Q->>Q: check the prompt budget against num_ctx
    Q->>R: retrieve(index_path, user_query, retrieval_limit, embedding_service)
    R->>R: rank by METHOD, then demote_obsolete when STATUS_AWARE
    R-->>Q: SearchResult list
    alt no results
        Q-->>C: QueryResponse, found false
    else results
        Q->>G: generate_answer(question, chunks, settings)
        G->>G: build_messages labels passages P1 to Pn
        G->>O: POST /api/chat with JSON schema format
        O-->>G: found, answer, citations, token counts, durations
        G->>G: reject a prompt that reached num_ctx, parse output, map labels to chunks
        G-->>Q: GenerationResult
        alt answer_rejected
            Q-->>C: QueryResponse, found false, answer_rejected true
        else not found
            Q-->>C: QueryResponse, found false
        else answered
            Q-->>C: QueryResponse with answer, citations, timings
        end
    end
```

1. `query(user_query, *, config_dir=None, data_dir=None)` raises `TypeError` if `user_query` isn't a
   `str`, which is a bug in the caller. A string with no non-whitespace character returns
   `QueryErrorCode.INVALID_QUERY`.
2. `resolve_config_dir(config_dir, explicit_source="config_dir argument")` and
   `load_query_config` read `query.toml` and return a `QueryConfig`. A `ConfigError` returns
   `CONFIG_INVALID`. Neither of these first failures carries timings. `load_query_config` replaces
   `llm.base_url` with `OLLAMA_BASE_URL` when that's set and not empty, but the file must still give
   a valid `llm.base_url`.
3. `resolve_data_dir(data_dir, explicit_source="data_dir argument")` gives the index path,
   `<data dir>/index.db`.
4. A wall clock starts. `read_metadata` supplies the index's `target_chunk_tokens`. A missing or
   unreadable index, or a value that isn't an integer, raises `IndexUnavailableError`, which returns
   `INDEX_UNAVAILABLE`.
5. The budget check requires `retrieval.limit x target_chunk_tokens + PROMPT_ALLOWANCE_TOKENS (512) +
   llm.max_answer_tokens` to be no more than `llm.num_ctx`, or the query returns `CONFIG_INVALID`
   before any search or model call.
6. `retriever.retrieve(index_path, user_query, retrieval_limit, embedding_service)` returns up to
   `limit` `SearchResult` objects, ranked by the default method, `METHOD`, and then, when
   `STATUS_AWARE` is on, with passages from obsolete RFCs the question doesn't name moved below
   current ones. It is timed as `retrieval_ms`. An `IndexUnavailableError` returns
   `INDEX_UNAVAILABLE`. An empty list
   returns a successful not-found response without calling the model.
7. `generate_answer(question, chunks, settings)` builds the messages with `build_messages`, which
   sends `SYSTEM_PROMPT` and then the passages labeled `P1`, `P2` and so on in retrieval order, each
   with its RFC number, section number and section title, followed by the question. It posts one
   non-streaming request to `<base_url>/api/chat` with `temperature` 0, `num_ctx`, `num_predict` set
   to `max_answer_tokens`, and a JSON schema requiring `found`, `answer` and `citations`.
   - A timeout, a connection error, a missing model (HTTP 404 with "not found") or any other non-200
     status raises `ModelUnavailableError`, which returns `MODEL_UNAVAILABLE`.
   - A `prompt_eval_count` at or above `num_ctx`, a response that isn't a JSON object, or output
     without the expected fields raises `ModelResponseError`, which returns `MODEL_INVALID_RESPONSE`.
8. Cited labels are matched exactly, ignoring surrounding whitespace, against the labels sent.
   Unknown labels and repeats are dropped, keeping the order first cited. The result counts as
   answered only if the model said `found`, the answer text is non-empty and at least one citation
   is valid. Otherwise the answer text is discarded. When the model said `found` but the result
   isn't answered, `GenerationResult.answer_rejected` is true.
9. `query` builds `Timings` from the wall clock and Ollama's `load_duration`, `prompt_eval_duration`,
   `eval_duration`, `prompt_eval_count` and `eval_count`. `cold_start` is true when the model load
   took at least `COLD_START_THRESHOLD_MS` (500 ms).
10. A rejected result returns `success` true, `found` false, `NOT_FOUND_ANSWER` and
    `answer_rejected` true, and logs that the answer was rejected. Any other not-answered result
    returns the same with `answer_rejected` false. An answered result returns `success` true, `found`
    true, the answer and one `Citation` per cited chunk.

`query` catches only `ConfigError`, `IndexUnavailableError`, `ModelUnavailableError` and
`ModelResponseError`. Any other exception propagates.

`query.main` resolves `--config-dir` and `--data-dir` itself, so that an error names the flag, and
reports a `ConfigError` with exit status 1. It passes the configuration directory on to `query` only
when a flag or the environment chose it. It prints the answer and a `Sources:` list, and adds a note
when the answer was a cold start. On a failure response it prints `error_string` to stderr and exits
with status 1.

### Searching the index from the command line

```mermaid
flowchart LR
    A["search_command.main"] --> B["--index, or index.db in resolve_data_dir(--data-dir)"]
    B --> C["Unless --method keyword: load_query_config for the Ollama address"]
    C --> D["retrieve(index, query, limit, service, method, status_aware)"]
    D --> E{"Result"}
    E -- "RfcQaError" --> F["Print the error, exit 1"]
    E -- "empty" --> G["Print No matches., exit 0"]
    E -- "matches" --> H["Print chunk ID, RFC, section number and title, and a 160-character excerpt, exit 0"]
```

`search_command.main` ranks with `retriever.retrieve`, by `--method`, `METHOD` by default, and with
status-aware ranking as `--status-aware` or `--no-status-aware` sets it, `STATUS_AWARE` by default, so
that by default it prints what a query would retrieve. Every method but `keyword` embeds the search
text through the Ollama address in `query.toml`, from the configuration directory chosen with
`--config-dir`. `keyword` reads no configuration and calls no Ollama.

`keyword_index.search` opens the index read-only through a `file:` URI with `mode=ro`, and raises
`IndexUnavailableError` for a missing file instead of creating one. It splits the query text into
word tokens, quotes each one and joins them with `OR`, so that user text is never read as FTS
syntax. It ranks with BM25, weighting a match in the section title 10 times a match in the body,
breaks ties by chunk ID, and returns the negated BM25 value as `score`, so a higher score is a better
match. Once the index is open, text with no word tokens, or a `limit` of 0 or less, returns an empty
list.

### Scoring retrieval against the golden set

```mermaid
flowchart TD
    A["score_retrieval.main"] --> B["resolve_data_dir(--data-dir), index.db"]
    B --> C["load_golden_set(--golden)"]
    C --> D["check_labels: read_section_texts, missing_labels, unsupported_quotes"]
    D --> E{"Any problem?"}
    E -- yes --> X["Print each problem, exit 1, nothing scored"]
    E -- no --> O["obsolete_rfcs(index)"]
    O --> F["For each question not out-of-corpus: retrieve(index, question, SEARCH_DEPTH, method, status_aware)"]
    F --> G["score_question with the obsolete RFCs"]
    G --> H["summarize, format_report, exit 0"]
```

1. `main` takes `--data-dir`, `--config-dir`, `--golden` (default `eval/golden.toml` at the
   repository root), `--method`, the fusion flags, `--status-aware` or `--no-status-aware`, and `-v`,
   and finds `index.db` with `resolve_data_dir`. Fusion flags with a method other than `hybrid` exit
   with status 2. It can be run as `python scripts/score_retrieval.py`.
2. `load_golden_set` reads the TOML file and checks its structure, raising `GoldenSetError` with the
   file and question named. It rejects unknown fields, a repeated `id`, and any break of the rules
   for each kind, described under Public interfaces.
3. `check_labels(questions, index_path)` reads every section's text with `read_section_texts`.
   `missing_labels` reports each expected or obsolete section with no chunk in the index, and
   `unsupported_quotes` reports each key fact whose quote isn't in its section's text, with
   whitespace collapsed on both sides. Any problem stops the run before a search.
4. `obsolete_rfcs` reads which RFCs the index records as obsolete. An index built before it recorded
   them raises `IndexUnavailableError`, and the run exits with status 1.
5. Each question that isn't `out-of-corpus` is retrieved with `retriever.retrieve`, `SEARCH_DEPTH`
   (20) as the limit. `score_question` gives the rank, counting from 1, of the first result whose
   `(rfc_number, section_number)` exactly matches an expected section, and the same for obsolete
   sections. Each chunk takes a position, so a section's second chunk counts too. For a
   `stale-trap` question it also records whether any of the first `EXPOSURE_DEPTH` (5) results comes
   from an obsolete RFC.
6. `summarize` totals hit@1 and hit@5 (`HIT_KS`), mean reciprocal rank, the stale exposure, and the
   trap rate: the `stale-trap` questions whose first obsolete result ranks above every expected
   result, or appears when no expected result does. Totals are also given by kind. `format_report`
   prints the method's name from `describe_method`, a row per question, the totals and the number of
   `out-of-corpus` questions skipped.

### Scoring answers by their citations

```mermaid
sequenceDiagram
    participant S as score_answers.main
    participant K as keyword_index.py
    participant Q as query.py
    participant O as Ollama
    participant F as Run file
    S->>S: load_golden_set
    S->>K: check_labels with read_section_texts
    S->>S: load_query_config
    S->>O: GET /api/tags (model_digest)
    S->>F: run line
    loop each question
        S->>K: search(index, question, 20), score_question
        S->>Q: query(question, config_dir, data_dir)
        Q-->>S: QueryResponse
        S->>S: score_answer
        S->>F: question line
    end
    S->>S: summarize, format_totals
```

1. `main` is run from the repository root as `python -m scripts.score_answers`, because it imports
   from `scripts.score_retrieval`. It resolves `--data-dir` and `--config-dir`, loads and checks the
   golden set as retrieval scoring does, and loads `query.toml` with `load_query_config`.
2. `model_digest(settings)` asks Ollama's `/api/tags` for the configured model, also matching
   `<model>:latest` when no tag is given, and returns its digest. An unreachable Ollama or a missing
   model raises `ScoringError`. Every failure so far exits with status 1 before a question is asked.
3. The run file, `--output` or `eval-runs/answers-<UTC time>.jsonl` in the data directory, gets a
   first line with the run's metadata, including the commit and whether the working tree had changes
   from `commit_state`.
4. For each question, an answerable one is first searched 20 deep and ranked with
   `score_question`. Then `query()` is called with the same data directory, and with the
   configuration directory only when it isn't the packaged defaults. A failure with
   `MODEL_UNAVAILABLE`, `INDEX_UNAVAILABLE` or `CONFIG_INVALID` (`STOPPING_ERRORS`) stops the run with
   status 1, keeping the lines already written.
5. `score_answer(question, retrieval, response, retrieval_limit)` gives the outcome: `error` for a
   failed query, `rejected` when `answer_rejected` is set, `abstained` when not found, and otherwise
   `answered` for an `out-of-corpus` question, or `correct` or `wrong-cite` for an answerable one by
   whether it cites an expected section. An answerable question that isn't `correct` gets the cause
   `generation` when its rank is at most `retrieval.limit`, and `retrieval` otherwise. A `stale-trap`
   answer that cites an obsolete section is a stale citation, whatever its outcome. The count of
   expected sections cited is recorded too.
6. Each question's line is written and flushed, and its row printed, as it finishes. At the end
   `summarize` and `format_totals` print the share cited correctly, the misses by cause, stale
   citations, abstentions, rejections, errors and the correct count by kind. For an `out-of-corpus`
   question, correct means it abstained.

### Judging answer correctness against key facts

```mermaid
flowchart TD
    A["judge_answers.main"] --> B{"Subcommand"}
    B -- "judge RUN" --> J1["load_golden_set, check_labels, read_run, load_query_config, model_digest"]
    J1 --> J2["select_questions"]
    J2 --> J3["judge_question for each: judge_fact per key fact"]
    J3 --> J4["Judged file RUN.judged-MODEL.jsonl, then totals"]
    B -- "sheet RUN" --> S1["read_run, select_questions, format_sheet"]
    S1 --> S2["Grading sheet RUN.grades.toml, never overwritten"]
    B -- "compare SHEET JUDGED" --> C1["read_sheet, read_judged, same run_sha256?"]
    C1 --> C2["compare_grades, format_comparison: passes or fails"]
```

`python -m scripts.judge_answers` has three subcommands:

- **`judge RUN`** needs `--judge-model`, because `DEFAULT_JUDGE` is `None` until a judge passes
  calibration. It checks the golden set and labels as the other scripts do, reads the run with
  `read_run`, and takes the Ollama address and timeout from `query.toml`, with the model replaced by
  the judge. `model_digest` confirms the judge is installed. `select_questions` leaves out
  `out-of-corpus` questions, IDs the golden set doesn't have, and judged answers whose question has
  no key facts, reporting the last two. For each remaining question, `judge_question` judges only
  answers whose citation outcome was `correct` or `wrong-cite`, and marks the rest `not attempted`.
  `judge_fact` sends one non-streaming request to `/api/chat` per key fact, with
  `JUDGE_SYSTEM_PROMPT`, the question, the answer, the fact and its quote, a JSON schema for
  `verdict` and `reason`, temperature 0, `num_ctx` 4096 and `num_predict` 200. `parse_verdict`
  turns a reply that isn't a verdict with a reason into `judge-error`. A timeout, connection error,
  missing model or other non-200 status raises `JudgingError` and stops the run, keeping the lines
  written. `question_outcome` gives `wrong` if any fact is contradicted, then `judge-error` if any
  verdict is one, then `correct` when every fact is stated, `partial` when some are and `incomplete`
  when none are. `summarize` and `format_totals` print the outcome shares, leaving `judge-error`
  questions out, the shares by kind and the fact verdict counts.
- **`sheet RUN`** writes a TOML grading sheet, `<run stem>.grades.toml` by default, with one
  `[[grade]]` entry, `verdict = ""`, per fact that `judge` would judge. It refuses to overwrite an
  existing file.
- **`compare SHEET JUDGED`** refuses when the sheet's and judged file's `run_sha256` differ.
  `compare_grades` matches entries by question ID and fact position, and reports every entry that is
  ungraded, whose `key_fact` text no longer matches the golden set, or that has no verdict or a
  different wording in the judged file. With no problems, `format_comparison` prints agreement,
  contradiction recall, a verdict table, each disagreement with the judge's reason, and whether the
  judge passes: agreement of at least `AGREEMENT_BAR` (0.85) and contradiction recall of at least
  `RECALL_BAR` (0.80). A sheet with no contradicted facts fails. It exits 0 whether the judge passes
  or fails.

### Showing progress with `-v`

Each command's `main` calls `add_verbose_argument` and then `configure_logging(args.verbose)` from
`rfc_qa.cli`. With no `-v`, nothing is configured, so the output is only the result. With `-v`, one
`StreamHandler` on standard error is attached to the `rfc_qa` logger at `INFO`, and with `-vv` at
`DEBUG`, in the format `%(levelname)s %(name)s: %(message)s`. A later call replaces the handler
instead of adding another. The root logger isn't touched. `rfc_qa/__init__.py` attaches a
`NullHandler` to `rfc_qa`, so a program that doesn't configure logging sees nothing.

Each module logs to `logging.getLogger(__name__)`:

- `INFO`: the manifest size, each download, the chunk totals, the index write, the retrieval count
  and time, and whether the model answered and how many passages it cited.
- `DEBUG`: the chosen configuration and data directories, the query configuration and index paths,
  an RFC already stored, the bytes stored, each RFC's section and chunk counts, each search, the
  context budget, the model request and the model's token counts and durations.

The evaluation scripts take `-v` the same way, and log to `rfc_qa.score_retrieval`,
`rfc_qa.score_answers` and `rfc_qa.judge_answers`, so the same handler shows them. With `-v`,
retrieval scoring shows each question's top 5 results.

### Checking a pull request

```mermaid
flowchart LR
    PR["Pull request to main"] --> T["ci.yml job test"]
    PR --> Q["ci.yml job quality"]
    PR --> S["ci.yml job secrets"]
    PR --> A["archive-check.yml job archive-check"]
    T --> T1["Python 3.14, pip install -r requirements-dev.txt, RFC_QA_INSTALL_TESTS=1 pytest"]
    Q --> Q1["pre-commit run --all-files, with SKIP=gitleaks"]
    S --> S1["Read the gitleaks rev from .pre-commit-config.yaml, download, check sha256"]
    S1 --> S2["gitleaks git over the new commits"]
    A --> A1["git diff base...head for active OpenSpec change files"]
    A1 --> A2{"Any, without merge-before-archive label?"}
    A2 -- yes --> F["Fail"]
    A2 -- no --> P["Pass"]
```

- `.github/workflows/ci.yml` runs on pull requests to `main` and on pushes to `main`, with three jobs:
  - `test` installs `requirements-dev.txt` on Python 3.14, which includes an editable install of
    the package, and runs `pytest` with `RFC_QA_INSTALL_TESTS=1`. Tests marked `integration` and
    `ollama` in `pytest.ini` need `RFC_DOWNLOADER_NETWORK_TESTS=1` and `OLLAMA_TESTS=1`, which CI
    doesn't set. The `install` test builds a wheel and installs it in a fresh environment. The
    tests in `tests/scripts/` import the scripts through `pytest.ini`'s `pythonpath = .`, and
    check `eval/golden.toml`'s structure and RFC numbers without an index, so CI checks the golden
    set but scores nothing.
  - `quality` runs `pre-commit run --all-files`, skipping the gitleaks hook. The hooks in
    `.pre-commit-config.yaml` are `ruff check`, `ruff format --check` and `mypy` on the whole
    project, run from the project's environment, and `gitleaks` on staged changes.
  - `secrets` checks out the full history, reads the gitleaks `rev` from `.pre-commit-config.yaml`,
    downloads that release's `linux_x64` archive, checks it against the release's checksums file,
    and runs `gitleaks git --redact` over the pull request's commits, or over the pushed range.
- `.github/workflows/archive-check.yml` runs the `archive-check` job on pull requests to `main`,
  including label changes. It fails when the pull request adds or modifies files under
  `openspec/changes/` outside `openspec/changes/archive/`, unless the pull request has the
  `merge-before-archive` label.

Both workflows set `permissions: contents: read`.

## Public interfaces

### Query API (`rfc_qa.query`)

`query(user_query, *, config_dir=None, data_dir=None) -> QueryResponse` answers one question.
`config_dir` and `data_dir` are optional path strings. Expected failures are returned in the
response, not raised. A `user_query` that isn't a `str` raises `TypeError`. It reads `query.toml`
and opens the index on every call.

`QueryResponse` (mutable dataclass):

| Field | Type | Meaning |
|---|---|---|
| `success` | `bool` | Whether the query completed, including a not-found result |
| `answer` | `str \| None` | The answer, or `NOT_FOUND_ANSWER` when not found, or `None` on failure |
| `found` | `bool \| None` | Whether the indexed RFCs answered the question; `None` on failure |
| `citations` | `list[Citation]` | Cited sections, in the order first cited; empty unless `found` |
| `timings` | `Timings \| None` | `None` only when the query is empty or configuration loading fails |
| `error_string` | `str \| None` | A message for people, on failure |
| `error_code` | `QueryErrorCode \| None` | The failure kind, on failure |
| `answer_rejected` | `bool` | True when the response is not found because the model said it found an answer but cited no passage it was sent, or gave a blank answer; false otherwise, including on failure |

`Citation` (frozen dataclass): `chunk_id: str`, `rfc_number: int`, `rfc_title: str`,
`section_number: str`, `section_title: str`.

`Timings` (frozen dataclass): `total_ms: int`, then `retrieval_ms`, `model_load_ms`,
`generation_ms`, `prompt_tokens` and `answer_tokens`, all `int | None` and `None` when that stage
didn't run, and `cold_start: bool`. `generation_ms` is Ollama's prompt evaluation plus generation
time.

`QueryErrorCode` (`IntEnum`). Its docstring says values may be renumbered until the first release,
and that after it a removed value is retired and not reused.

| Member | Value | Returned when |
|---|---|---|
| `INVALID_QUERY` | 1 | The query has no non-whitespace character |
| `INDEX_UNAVAILABLE` | 2 | The index is missing or can't be read, or doesn't record a usable `target_chunk_tokens` |
| `MODEL_UNAVAILABLE` | 3 | Ollama can't be reached, times out, lacks the model or returns an HTTP error |
| `MODEL_INVALID_RESPONSE` | 4 | Ollama's output isn't usable JSON, or the prompt reached `num_ctx` |
| `CONFIG_INVALID` | 5 | The configuration directory is missing, `query.toml` is unreadable or invalid, or the prompt budget doesn't fit `num_ctx` |

`NOT_FOUND_ANSWER`, defined in `rfc_qa.generation.answer_generator`, is the text "The indexed RFCs
don't answer this question."

### Errors (`rfc_qa.errors`)

Every library failure that the user, the configuration or the environment causes raises a subclass
of `RfcQaError`, and `str()` of it is a message ready to show. A mistake in the calling code raises
the built-in `TypeError` or `ValueError` instead.

| Class | Raised when |
|---|---|
| `RfcQaError` | The base class; not raised directly |
| `ConfigError` | A configuration directory is missing, or a configuration file can't be read or is invalid |
| `DownloadError` | An RFC couldn't be downloaded, verified or stored |
| `IngestError` | A stored RFC can't be read, or produces no chunks |
| `IndexUnavailableError` | The index is missing or can't be read |
| `IndexBuildError` | The index couldn't be written |
| `ModelUnavailableError` | Ollama couldn't produce a response; the message says how to fix it, such as `ollama serve` or `ollama pull <model>` |
| `ModelResponseError` | Ollama responded, but its output can't be used |

### Command lines

`pyproject.toml` defines three console scripts. Each also takes `-v`/`--verbose`, repeatable, to
show progress on standard error.

| Command | Entry point | Arguments | Output and exit status |
|---|---|---|---|
| `rfc-ingest` | `rfc_qa.ingestion.ingest:main` | `--config-dir`; `--corpus` and `--config`, which name a manifest or ingestion configuration file instead of the one in the configuration directory; `--data-dir` | Prints RFC count, chunk count and largest chunk; exits 0, or 1 with the error on stderr |
| `rfc-query QUERY` | `rfc_qa.query:main` | `query`: the question; `--config-dir`; `--data-dir` | Prints the answer, `Sources:` and any cold-start note; exits 0, including not found, or 1 with the error on stderr |
| `rfc-search QUERY` | `rfc_qa.retrieval.search_command:main` | `query`: the search text; `--method` (`vector`, `keyword` or `hybrid`, default `METHOD`); `--status-aware` or `--no-status-aware` (default `STATUS_AWARE`); `--config-dir`; `--data-dir`; `--index`, an index file instead of the one in the data directory; `--limit` (default 5) | Prints each match's chunk ID, RFC, section number and title, and an excerpt, or `No matches.`; exits 1 if the index can't be read or Ollama is unavailable for a method that embeds |
| `python scripts/score_retrieval.py` | `main` | `--data-dir`; `--config-dir`; `--golden` (default `eval/golden.toml`); `--method`; `--fusion-k` and `--vector-weight`, only with `hybrid`; `--status-aware` or `--no-status-aware` | Prints the method's name, a row per question with its rank, trap result and, for traps, exposure, then hit@1, hit@5, MRR, stale exposure, trap rate and hits by kind; exits 0 once scored, 1 for a problem with the golden set, its labels, the index or Ollama, or 2 for fusion settings without `hybrid` |
| `python -m scripts.score_answers` | `main` | `--data-dir`; `--config-dir`; `--golden`; `--output`, the run file, by default `eval-runs/answers-<UTC time>.jsonl` in the data directory | Prints a row per question as it's scored, then the totals; exits 0 once every question is scored, or 1 when the run can't start or is stopped |
| `python -m scripts.judge_answers judge RUN` | `main` | `run`; `--judge-model`, required while `DEFAULT_JUDGE` is `None`; `--output`, by default `<run stem>.judged-<model>.jsonl` next to the run, with `:` and `/` in the model as `-`; `--golden`; `--data-dir`; `--config-dir` | Prints a row per question as it's judged, then the totals; exits 0 once every question is judged, or 1 otherwise |
| `python -m scripts.judge_answers sheet RUN` | `main` | `run`; `--output`, which mustn't exist, by default `<run stem>.grades.toml` next to the run; `--golden` | Writes the grading sheet; exits 0, or 1 when it can't be written |
| `python -m scripts.judge_answers compare SHEET JUDGED` | `main` | `sheet`; `judged`; `--golden` | Prints agreement, contradiction recall, the verdict table, disagreements and pass or fail; exits 0 after a comparison, or 1 when none can be made |

The `-m` scripts must be run from the repository root. The three evaluation scripts also take `-v`,
and `judge_answers` takes it after the subcommand. `argparse` errors exit with status 2.

### Environment variables

| Variable | Effect |
|---|---|
| `RFC_QA_CONFIG_DIR` | The configuration directory, when no `--config-dir` or `config_dir` is given |
| `RFC_QA_DATA_DIR` | The data directory, when no `--data-dir` or `data_dir` is given |
| `OLLAMA_BASE_URL` | Replaces `llm.base_url` from `query.toml` |

Each is ignored when empty. A relative directory resolves from the working directory.

### Configuration files

The configuration directory holds three TOML files. The packaged defaults are in
`src/rfc_qa/config/` and are installed with the package. Unknown keys are ignored.

`corpus.toml` lists the RFCs to index, as an array `rfcs` of inline tables. The list must be
non-empty, with no number repeated. It holds 59 RFCs today: 24 `http`, 17 `tls` and 18 `tcp`.

| Field | Type | Rule |
|---|---|---|
| `number` | integer | Greater than 0; not a boolean |
| `family` | string | One of `http`, `tls`, `tcp` |
| `title` | string | Non-empty; used as the RFC title in chunks and citations |

`ingest.toml` sets the chunk size limit.

| Field | Type | Value today | Rule |
|---|---|---|---|
| `target_chunk_tokens` | integer | 1100 | Positive, at most `embedding_model.max_tokens` |
| `chars_per_token` | number | 1.6 | Positive |
| `embedding_model.name` | string | `nomic-embed-text` | Non-empty; recorded in the index only |
| `embedding_model.max_tokens` | integer | 2048 | Positive; ceiling for `target_chunk_tokens` |

The maximum chunk size is `int(target_chunk_tokens x chars_per_token)` characters, 1,760 today.

`query.toml` sets retrieval and model settings. The index location isn't set here: it's always
`index.db` in the data directory.

| Field | Type | Value today | Rule |
|---|---|---|---|
| `retrieval.limit` | integer | 5 | Positive; passages retrieved per query |
| `llm.model` | string | `llama3.2` | Non-empty; Ollama model name |
| `llm.base_url` | string | `http://localhost:11434` | Non-empty; Ollama address, which `OLLAMA_BASE_URL` can replace |
| `llm.num_ctx` | integer | 8192 | Positive; context window requested from Ollama |
| `llm.max_answer_tokens` | integer | 512 | Positive; sent as `num_predict` |
| `llm.timeout_seconds` | number | 120 | Positive; request timeout |

### Generated data

The data directory defaults to `platformdirs.user_data_dir("rfc-qa", appauthor=False)`:

- `rfcs/rfc<number>.txt`: the downloaded RFC text, exactly as served.
- `index.db`: a SQLite database with a `metadata` table (`key`, `value`, both text) holding the
  `IngestConfig.as_metadata()` values (`embedding_model_name`, `embedding_max_tokens`,
  `chars_per_token`, `target_chunk_tokens`, `max_chunk_chars`), a `chunks` table with one row per
  chunk, holding an integer `id` and a column for each `Chunk` field, and an external-content FTS5
  table `chunks_fts` over `section_title` and `text` with the `porter unicode61` tokenizer. An
  `obsolete_rfcs` table (`rfc`, `obsoleted_by`, both integers) holds one row for each corpus RFC
  that another corpus RFC's `Obsoletes:` header names. An index without it was built before
  status-aware ranking.

Chunk IDs have the form `rfc<number>-s<section>[-<n>]-p<position>`, for example
`rfc9110-s15.5.5-p0`. `<position>` counts from 0 within a section. When an RFC repeats a section
number, the second and later sections with that number get `-2`, `-3` and so on. The unnumbered
`Abstract` and `Security Considerations` sections use the section numbers `abstract` and `security`.

### Evaluation data

`eval/golden.toml` is the golden question set: 40 `[[question]]` tables today, 8 `direct`, 8
`multi-section`, 9 `stale-trap`, 8 `version-specific` and 7 `out-of-corpus`. No other top-level key
is allowed, and unknown fields are rejected at every level.

| Field | Type | Rule |
|---|---|---|
| `id` | string | Non-empty and unique |
| `kind` | string | One of `direct`, `multi-section`, `stale-trap`, `version-specific`, `out-of-corpus` |
| `question` | string | Non-empty |
| `expected` | array of sections | Required, except empty for `out-of-corpus`; each needs `quote` |
| `obsolete` | array of sections | Required for `stale-trap` and allowed only there; each needs `replaced_by` |
| `key_facts` | array of key facts | At most 3 (`MAX_KEY_FACTS`); none for `out-of-corpus`; a test requires them on every other question |

A section is `{ rfc, section, quote, replaced_by }`: `rfc` a positive integer, `section` a non-empty
string written as the index records it, `quote` a non-empty string, and `replaced_by` a positive
integer other than `rfc`. `replaced_by` is required on every expected section of a
`version-specific` question, and allowed on no other kind's expected sections. Obsolete sections
take no `quote`. A key fact is `{ fact, rfc, section, quote }`, all required, and its `rfc` and
`section` must be one of the question's expected sections. Before scoring, every expected and
obsolete section must have a chunk in the index, and every key fact's quote must appear in its
section's text, whitespace aside.

A **run file** from `score_answers` is JSON Lines. Its first line has `type` `"run"`, `started_at`,
`model`, `model_digest`, `ollama_base_url`, `retrieval_limit`, `retrieval_method` (the default's
name from `retriever.method_name`, such as `vector` or `vector+status`; older run files lack it),
`commit`, `working_tree_changed`, `golden` and `index`. Each later line has `type` `"question"`, `id`, `kind`, `question`,
`retrieval_rank`, `response` (every `QueryResponse` field, with `error_code` as its name),
`outcome`, `cause`, `stale_citation`, `cited_expected` and `expected_sections`.

A **judged file** from `judge_answers judge` is JSON Lines. Its first line has `type` `"judged"`,
`started_at`, `run`, `run_sha256`, `run_model`, `run_model_digest`, `judge_model`,
`judge_model_digest`, `ollama_base_url`, `commit`, `working_tree_changed`, `golden` and
`golden_sha256`. Each later line has `type` `"question"`, `id`, `kind`, `answer_outcome`, `outcome`
and `facts`, a list of `{ fact, verdict, reason }`.

A **grading sheet** is TOML with `run`, `run_sha256` and `[[grade]]` entries of `id`, `fact` (the
fact's position, from 1), `question`, `answer`, `key_fact` and `verdict`.

Saved files record paths with `recorded_path`: relative to the repository root inside it, starting
with `~` inside the home directory, and absolute otherwise, so committed files name no user.
`eval/calibration/` holds the calibration run `answers-20261128T144235Z.jsonl`, its hand-graded
sheet, and judged files from `gemma3:12b`, `gemma3:27b` and `qwen2.5:14b`.

## Internal interfaces

### `rfc_qa.chunk`

- `Chunk` (frozen dataclass): `chunk_id: str`, `rfc_number: int`, `rfc_title: str`, `family: str`,
  `section_number: str`, `section_title: str`, `text: str`. `text` keeps the source line layout.

### `rfc_qa.paths`

- `SelectedDir` (frozen dataclass): `path: str`, `source: str`. `file(name) -> str` joins a file
  name to the path.
- `ConfigDir` (frozen dataclass): `location: Traversable`, `source: str`. The property `is_packaged`
  is true for the packaged defaults, and `file(name) -> Traversable` returns `location / name`.
- `ConfigFile`: the type `str | Traversable`, a path or a file in a configuration directory.
- `as_traversable(file) -> Traversable`: turns a path string into a `Path`.
- `read_toml(file) -> dict[str, Any]`: the parsed TOML document, raising `ConfigError`.
- `packaged_config_dir() -> Traversable`: `files("rfc_qa") / "config"`.
- `resolve_config_dir(explicit=None, explicit_source="--config-dir") -> ConfigDir`: raises
  `ConfigError` for a selected directory that doesn't exist.
- `default_data_dir() -> str` and `resolve_data_dir(explicit=None, explicit_source="--data-dir") ->
  SelectedDir`.
- Constants: `CONFIG_DIR_ENV`, `DATA_DIR_ENV`, `CORPUS_FILE`, `INGEST_CONFIG_FILE`,
  `QUERY_CONFIG_FILE`, `PACKAGED_CONFIG_SOURCE`, `APP_NAME`, `RFCS_FOLDER` and `INDEX_FILE`.

### `rfc_qa.cli`

- `report_error(message) -> int`: prints `message` to stderr and returns 1.
- `add_verbose_argument(parser) -> None`: adds `-v`/`--verbose` with `action="count"`.
- `configure_logging(verbosity) -> None`: shows the `rfc_qa` records on stderr, as described under
  Workflows.

### `rfc_qa.ingestion.rfc_downloader`

- `download_rfc(rfc_number, directory) -> str`: stores the RFC as `<directory>/rfc<number>.txt` and
  returns that path, without downloading when the file already exists. Raises `TypeError` for a
  number that isn't an `int` or is a `bool`, `ValueError` for one below 1, and `DownloadError` for a
  missing directory, a request error, a non-200 status, a failed check or a failed write, leaving no
  file behind. It doesn't create the directory.
- `HTTP_TIMEOUT`: `(10, 30)`, the connect and read timeouts in seconds.

### `rfc_qa.ingestion.rfc_parser`

- `Section` (frozen dataclass): `number: str`, `title: str`, `text: str`. `text` keeps the source
  line layout and can be empty.
- `remove_page_furniture(text) -> str`: normalizes line endings, and where the text has form feeds,
  removes page headers, `[Page n]` footers and the blank lines around each break.
- `parse_rfc(text) -> list[Section]`: returns the retained sections in document order. Front matter,
  the table of contents, and back matter such as references, acknowledgments, author addresses and
  the index are dropped, including the subsections of a dropped numbered section. Of the
  unnumbered sections, only `Abstract` and `Security Considerations` are kept.
- `parse_obsoletes(text) -> set[int]`: the RFC numbers in the `Obsoletes:` field of the header, the
  first block of non-blank lines, including indented lines that continue the list. The header's
  right-hand column, after a run of two or more spaces, and other fields such as `Updates:` are
  ignored.

### `rfc_qa.ingestion.chunker`

- `split_text(text, max_chars) -> list[str]`: returns parts of at most `max_chars`, packing
  paragraphs greedily, then lines for an oversized paragraph, and cutting a line only when it can't
  fit alone. Whitespace-only text no longer than `max_chars` returns an empty list. There is no
  overlap.
- `chunk_sections(sections, rfc_number, rfc_title, family, max_chars) -> list[Chunk]`: chunks one
  RFC's sections and assigns chunk IDs. Sections with no body text produce no chunks.

### `rfc_qa.ingestion.ingest`

- `CorpusEntry` (frozen dataclass): `number: int`, `family: str`, `title: str`.
- `IngestConfig` (frozen dataclass): `embedding_model_name: str`, `embedding_max_tokens: int`,
  `chars_per_token: float`, `target_chunk_tokens: int`. The property `max_chunk_chars` returns the
  limit in characters, and `as_metadata()` returns the dict that `build_index` stores.
- `IngestSummary` (frozen dataclass): `rfc_count: int`, `chunk_count: int`,
  `largest_chunk_chars: int`.
- `load_corpus(path) -> list[CorpusEntry]` and `load_config(path) -> IngestConfig`: validate a
  `ConfigFile`, raising `ConfigError`.
- `run_ingestion(corpus_path, config_path, data_dir) -> IngestSummary`: the whole build. Raises
  `ConfigError`, `DownloadError`, `IngestError` or `IndexBuildError`.
- `main(argv=None) -> int`: the `rfc-ingest` command line.
- `FAMILIES`: `("http", "tls", "tcp")`.

### `rfc_qa.retrieval.keyword_index`

All SQL in the project is in this module.

- `SearchResult` (frozen dataclass): `chunk: Chunk`, `score: float`, where higher is better.
- `build_index(chunks, metadata, path, vectors=None, obsolete=None) -> None`: writes a new index
  from an iterable of `Chunk`, a mapping of metadata, one vector per chunk when given, and a mapping
  of each obsolete RFC to the RFCs that obsolete it, replacing `path` atomically. The
  `obsolete_rfcs` table is always written, empty when no mapping is given. Raises `IndexBuildError` on failure, leaving
  any existing index and no temporary file.
- `read_metadata(path) -> dict[str, str]`: the `metadata` table. Raises `IndexUnavailableError` if
  the index is missing or unreadable.
- `read_section_texts(path) -> dict[tuple[int, str], str]`: each section's text keyed by
  `(rfc_number, section_number)`, with the texts of a section's chunks joined by newlines in index
  order. Raises `IndexUnavailableError` like `read_metadata`. The evaluation scripts use it for the
  label and quote checks.
- `obsolete_rfcs(path) -> dict[int, frozenset[int]]`: each obsolete RFC, mapped to the corpus RFCs
  that obsolete it. Raises `IndexUnavailableError` if the index is missing or unreadable, or has no
  `obsolete_rfcs` table because it was built before status-aware ranking.
- `list_sections(path) -> set[tuple[int, str]]`: each `(rfc_number, section_number)` with at least
  one chunk. Raises `IndexUnavailableError` like `read_metadata`. Nothing outside the tests calls it
  today.
- `search(path, query_text, limit=DEFAULT_LIMIT) -> list[SearchResult]`: up to `limit` results,
  best first, or an empty list when nothing matches. Raises `IndexUnavailableError` if the index is
  missing or can't be read or searched.
- `DEFAULT_LIMIT`: 5.

### `rfc_qa.retrieval.retriever`

The one retrieval that `query()`, `rfc-search` and the scoring scripts share.

- `retrieve(index_path, question, limit, service, method=METHOD, hybrid_settings=HYBRID_SETTINGS,
  status_aware=None) -> list[SearchResult]`: up to `limit` results, best first. `method` is one of
  `METHODS`, and an unknown name raises `ValueError`. A blank question returns `[]` without calling
  Ollama, and `keyword` never calls it. With `status_aware` on, or `STATUS_AWARE` when it's `None`,
  it reads `keyword_index.obsolete_rfcs` first, ranks `max(limit, STATUS_WINDOW)` results by the
  method, applies `demote_obsolete` with the question's `named_rfcs`, and cuts to `limit`, so a
  deeper retrieval still extends a shallower one.
- `named_rfcs(question) -> frozenset[int]`: each number after "RFC" or "RFCs", in any case, with an
  optional space or hyphen, plus the numbers joined to it by a comma, "and", "or", "/" or "&". A
  number without "RFC" names nothing.
- `demote_obsolete(results, obsolete, named) -> list[SearchResult]`: splits the first
  `STATUS_WINDOW` results into those from current or named RFCs and those from other obsolete RFCs,
  each in its original order, current first, and appends the rest unchanged.
- `method_name(method=METHOD, status_aware=None) -> str`: the name scores and run files record,
  with `STATUS_SUFFIX` (`+status`) when status-aware ranking is on.
- `fuse(vector_results, keyword_results, settings, limit) -> list[SearchResult]`: weighted
  reciprocal rank fusion, ties broken by chunk ID.
- `index_embedding(index_path) -> IndexEmbedding`: the model, digest and dimensions the index
  records.
- `METHOD` (`"vector"`), `METHODS` (`("vector", "keyword", "hybrid")`), `FUSION_DEPTH` (20),
  `HybridSettings` and `HYBRID_SETTINGS` (k = 10, vector weight 2), `STATUS_AWARE` (`True`) and
  `STATUS_WINDOW` (20).

### `rfc_qa.generation.answer_generator`

- `ModelSettings` (frozen dataclass): `model: str`, `base_url: str`, `num_ctx: int`,
  `max_answer_tokens: int`, `timeout_seconds: float`.
- `GenerationResult` (frozen dataclass): `found: bool`, `answer: str | None`, `cited: list[Chunk]`
  of the cited chunks, `answer_rejected: bool`, then `model_load_ms`, `generation_ms`,
  `prompt_tokens` and `answer_tokens`, each `int | None`. When `found` is false, `answer` is `None`
  and `cited` is empty. `answer_rejected` is true when the model said it found an answer but no
  citation was valid or the answer was blank.
- `build_messages(question, chunks) -> list[dict[str, str]]`: the system and user chat messages.
- `generate_answer(question, chunks, settings) -> GenerationResult`: one model call, with checked
  citations. Raises `ModelUnavailableError` or `ModelResponseError` when no usable answer comes
  back.
- `SYSTEM_PROMPT` and `NOT_FOUND_ANSWER`.

### `rfc_qa.query`

Besides the public API above:

- `QueryConfig` (frozen dataclass): `retrieval_limit: int`, `model: ModelSettings`.
- `load_query_config(path) -> QueryConfig`: validates a `ConfigFile`, applies `OLLAMA_BASE_URL`, and
  raises `ConfigError`.
- `main(argv=None) -> int`: the `rfc-query` command line.
- `OLLAMA_BASE_URL_ENV`, `PROMPT_ALLOWANCE_TOKENS` (512) and `COLD_START_THRESHOLD_MS` (500).

### `scripts/score_retrieval.py`

The golden set's loader and checks, which the other two evaluation scripts import from
`scripts.score_retrieval`.

- `Label` (frozen dataclass): `rfc: int`, `section: str`, `quote: str | None`,
  `replaced_by: int | None`.
- `KeyFact` (frozen dataclass): `fact: str`, `rfc: int`, `section: str`, `quote: str`.
- `Question` (frozen dataclass): `id: str`, `kind: str`, `question: str`,
  `expected: tuple[Label, ...]`, `obsolete: tuple[Label, ...]`, `key_facts: tuple[KeyFact, ...]`.
- `GoldenSetError`: a problem with the golden set or its labels, ready to show.
- `load_golden_set(path) -> list[Question]`: reads and checks the file, raising `GoldenSetError`.
- `rfcs_outside(questions, corpus) -> list[str]`: a message for each label whose RFC or
  `replaced_by` isn't in a set of RFC numbers.
- `check_labels(questions, index_path) -> list[str]`: the messages from `missing_labels` and
  `unsupported_quotes`, using `read_section_texts`. Raises `IndexUnavailableError`.
- `missing_labels(questions, sections) -> list[str]` and
  `unsupported_quotes(questions, texts) -> list[str]`: the two halves of `check_labels`.
- `Score` (frozen dataclass): `question`, `rank: int | None`, `obsolete_rank: int | None`,
  `exposed: bool | None`, with `hit(k)`, `reciprocal_rank` and `trap_caught`. `exposed` is `None`
  unless the question is a `stale-trap` scored with the index's obsolete RFCs.
- `score_question(question, results, obsolete=None) -> Score`: raises `ValueError` for an
  `out-of-corpus` question.
- `KindTotals` and `Summary` (frozen dataclasses), `summarize(scores, skipped=0) -> Summary`, where
  `Summary.traps_exposed` is `None` when exposure wasn't scored, and
  `format_report(scores, summary, index_path, title=None, method=None) -> str`, which adds the
  exposed column and the stale exposure only when it was scored.
- `describe_method(method, settings=None, status_aware=None) -> str`: the report's name for a method,
  from `retriever.method_name`, with the fusion settings for `hybrid`.
- `recorded_path(path) -> str`: a path as saved files record it.
- `main(argv=None) -> int`: the command line.
- Constants: `ROOT`, `DEFAULT_GOLDEN`, the kinds `DIRECT`, `MULTI_SECTION`, `STALE_TRAP`,
  `VERSION_SPECIFIC`, `OUT_OF_CORPUS` and `KINDS`, `SEARCH_DEPTH` (20), `HIT_KS` (`(1, 5)`),
  `EXPOSURE_DEPTH` (5) and `MAX_KEY_FACTS` (3).

### `scripts/score_answers.py`

- `AnswerScore` (frozen dataclass): `question`, `rank: int | None`, `response: QueryResponse`,
  `outcome: str`, `cause: str | None`, `stale_citation: bool`, `cited_expected: int`, with the
  property `is_correct`.
- `score_answer(question, retrieval, response, retrieval_limit) -> AnswerScore`: `retrieval` is a
  `Score`, or `None` exactly for an `out-of-corpus` question, otherwise it raises `ValueError`.
- `KindTotals` and `AnswerSummary` (frozen dataclasses), and `summarize(scores) -> AnswerSummary`.
- `id_width(questions)`, `format_header(width)`, `format_row(score, width)`,
  `format_totals(summary)` and `format_report(scores, summary)`: the printed table, as strings.
- `ScoringError`: a problem that stops scoring, ready to show.
- `model_digest(settings) -> str`: the installed model's digest from Ollama's `/api/tags`, or
  `"unknown"` if it has none. Raises `ScoringError`. `judge_answers` reuses it.
- `commit_state() -> tuple[str | None, bool | None]`: the commit and whether the working tree has
  changes, each `None` when `git` can't tell. `judge_answers` reuses it.
- `default_run_path(data_dir, now) -> str` and `question_record(score) -> dict[str, Any]`.
- `main(argv=None) -> int`: the command line.
- Constants: the outcomes `CORRECT`, `WRONG_CITE`, `ABSTAINED`, `ANSWERED`, `REJECTED` and `ERROR`,
  the causes `RETRIEVAL` and `GENERATION`, `RUNS_FOLDER` (`eval-runs`) and `STOPPING_ERRORS`.

### `scripts/judge_answers.py`

- `FactVerdict` (frozen dataclass): `fact: str`, `verdict: str`, `reason: str`.
- `RunAnswer` (frozen dataclass): `id: str`, `answer: str | None`, `outcome: str`.
- `JudgedQuestion` (frozen dataclass): `question`, `answer_outcome: str`, `outcome: str`,
  `verdicts: tuple[FactVerdict, ...]`, with the property `stated`.
- `JudgingError`: a problem that stops judging, ready to show.
- `is_judged(question, answer_outcome) -> bool`, `parse_verdict(content) -> tuple[str, str]` and
  `question_outcome(verdicts) -> str`, which raises `ValueError` for no verdicts.
- `OutcomeCounts` and `CorrectnessSummary` (frozen dataclasses), and
  `summarize(judged) -> CorrectnessSummary`.
- `build_messages(question, answer, fact) -> list[dict[str, str]]`,
  `judge_fact(question, answer, fact, settings) -> FactVerdict`, which raises `JudgingError`, and
  `judge_question(question, run_answer, settings) -> JudgedQuestion`.
- `read_run(path) -> tuple[dict[str, Any], list[RunAnswer]]`,
  `read_judged(path) -> tuple[dict[str, Any], dict[tuple[str, int], FactVerdict]]` and
  `read_sheet(path) -> dict[str, Any]`, each raising `JudgingError`.
- `select_questions(answers, by_id) -> tuple[list[tuple[RunAnswer, Question]], int]`.
- `format_sheet(run_path, run_sha256, selected) -> str`, `default_sheet_path(run_path)`,
  `default_judged_path(run_path, judge_model)`, `file_sha256(path)` and `question_record(judged)`.
- `Grade` (frozen dataclass): `id`, `position`, `fact`, `hand`, `judge`, `reason`. `Comparison`
  (frozen dataclass): `grades`, with `agreed`, `contradictions`, `caught` and `passes`.
- `compare_grades(sheet, judged, questions) -> tuple[Comparison | None, list[str]]` and
  `format_comparison(comparison) -> str`.
- `id_width`, `format_header`, `format_row` and `format_totals`: the printed table.
- `run_judge(args)`, `run_sheet(args)`, `run_compare(args)` and `main(argv=None) -> int`.
- Constants: `DEFAULT_JUDGE` (`None`), the verdicts `STATED`, `MISSING`, `CONTRADICTED`, `VERDICTS`
  and `JUDGE_ERROR`, the outcomes `CORRECT`, `PARTIAL`, `INCOMPLETE`, `WRONG`, `NOT_ATTEMPTED` and
  `OUTCOMES`, `JUDGED_ANSWER_OUTCOMES`, `JUDGE_SYSTEM_PROMPT`, `JUDGE_MAX_TOKENS` (200),
  `JUDGE_NUM_CTX` (4096), `SHEET_HEADER`, `AGREEMENT_BAR` and `RECALL_BAR`.

## Key decisions

| Decision | Why | Assumption to revisit | Status | Last reviewed | Source |
|---|---|---|---|---|---|
| RFCs come only from rfc-editor.org plaintext, verified by `Content-Length` and the RFC number in the header | The canonical source is authoritative and already plaintext. It publishes no checksum, so these checks catch truncation and wrong documents | rfc-editor.org keeps serving `rfc<n>.txt` with a `Content-Length` header, and still publishes no checksum | Current | v0.1.0 | [add-rfc-downloader design](openspec/changes/archive/2026-11-07-add-rfc-downloader/design.md) |
| `corpus.toml` records number, family and title, and no status | A manifest is easy to review. Cover pages vary too much to read titles from. Status needs its own source of truth | Status-aware retrieval still hasn't been built, and the 59 RFCs and their obsolete pairs still match the RFC Editor's index | Review needed: status is now read from each RFC's `Obsoletes:` header at ingestion and stored in the index | v0.2.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| Section headings are found by shape and by section order, with fixed lists of unnumbered titles | Order rejects numbered lists without a rule per era. Tested against all 59 RFCs, with a fixture for each layout | The corpus uses only the four layouts sampled, and no new RFC breaks the order or title rules | Current | v0.1.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| Chunk size is a character limit derived from `ingest.toml`, so ingestion doesn't need Ollama | Keeps ingestion, tests and CI free of a model service, and keeps the hard ceiling apart from the tunable target | No embeddings are made yet. Once they are, `max_tokens` should be checked against Ollama and `truncate: false` passed | Current | v0.2.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| `chars_per_token` is 1.6 | The lowest ratio measured across every chunk, rounded down, because dense ASCII tables reached 1.67 | Same corpus and embedding model, and dense tables still justify smaller chunks for everything | Current | v0.1.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| Chunks split at paragraphs, then lines, with no overlap, and IDs like `rfc9110-s15.5.1-p0` derived from the document | Overlap adds near-duplicate text. Document-derived IDs are readable and stable for citations | The golden set doesn't show a need for overlap or semantic chunking, and nothing outside stores chunk IDs that a format change would break | Review needed: the golden set and retrieval scoring now exist, so the need for overlap can be measured | v0.1.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| SQLite FTS5 with BM25 for keyword search, in one index file | One file, BM25 built in and no new dependency. `rank_bm25` needs a dependency and loads everything into memory | Local Chroma still lacks BM25, as of chromadb 1.5.9, and FTS5 is present in every Python build used | Current | v0.1.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| The retrieval boundary is `build_index` and `search`, with all SQL in `keyword_index.py` | Keyword, vector and hybrid search differ in inputs and scores, so a generic database interface wouldn't fit. A formal interface waits for a second backend | Only one retrieval backend exists | Review needed: `keyword_index` now also exposes `list_sections` and `read_section_texts` for evaluation, so the boundary is wider than `build_index` and `search` | v0.1.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| Ollama's `/api/chat` is called directly with `requests`, using a JSON schema for structured output | One request, no new dependency, and the spike showed the schema produces valid JSON reliably | Ollama's structured output stays reliable for the configured model, and its API keeps the `format` field and duration fields | Current | v0.1.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| Passages are labeled `P1` to `Pn`, and code maps cited labels back to chunks | The only format where good answers cited correctly in the spike. Full IDs broke good answers | `llama3.2` remains the model. A citation proves retrieval, not support, and invented answers can cite real labels | Current | v0.1.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| Not found is a success, and an answer with no valid citations is treated as not found | The system worked correctly, and step 2 can score not found separately from failures | Callers and evaluation still treat not found as an outcome rather than an error | Review needed: `answer_rejected` now marks a not-found response whose answer was rejected, and answer scoring counts it apart from abstentions | v0.1.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| The prompt budget is checked before the model call, using `target_chunk_tokens` from the index, and a `prompt_eval_count` at `num_ctx` fails the query | Ollama shortens an over-long prompt without an error, so the service must not answer from a partial prompt | The 512-token allowance covers the instructions and question, and Ollama still truncates silently and reports `prompt_eval_count` | Current | v0.1.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| `QueryErrorCode` values are retired when removed, never reused or renumbered, since the v0.1.0 release | Once a release exists, callers outside the repository can depend on the values. Before v0.1.0 no outside caller did, so values were renumbered to stay consecutive | Callers outside the repository may store or compare the numeric values, so the codes stay part of the public interface | Current | v0.2.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| Ollama loads the model on demand, and a load of at least 500 ms marks a cold start | A preliminary check would add a call to every query, and the request already reports its load time | Measured loads stay far from 500 ms: about 2 ms warm and 4,852 ms cold. `keep_alive` stays at Ollama's default | Current | v0.1.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| `scripts/update_architecture.py` enforces the pinned model by checking `modelUsage` after a headless run | A skill's `model` field fails open when a policy blocks the model, and a fallback model can take over | Claude Code skills still can't refuse to run on a model mismatch. A helper model may still appear in `modelUsage`, but with less output | Superseded by [simplify-architecture-updates](openspec/changes/archive/2026-12-05-simplify-architecture-updates/design.md) | v0.1.0 | [add-architecture-generator design](openspec/changes/archive/2026-11-07-add-architecture-generator/design.md) |
| Each change updates `ARCHITECTURE.md` in its own pull request, and the `update-architecture` skill checks the whole file against the code before each release, on any model | The file stays close to the code between releases, and its changes are reviewed with the code that caused them. A pinned model forced a full regeneration whenever model IDs changed | Each change's task for the file is done honestly, so a release check finds little drift. A large diff at release means changes are missing their updates | New | - | [simplify-architecture-updates design](openspec/changes/archive/2026-12-05-simplify-architecture-updates/design.md) |
| The library raises one family of exceptions, `RfcQaError` in `errors.py`, and never prints. `query()` maps four subclasses to the existing `QueryErrorCode` values, and each command reports an error once with `report_error` | A caller can catch every failure in one place or one kind with `except`. A single class with a code attribute would tie the errors to `QueryErrorCode`, and caller bugs stay `TypeError` and `ValueError` | The only callers of `download_rfc`, `build_index`, `read_metadata` and `search` are in this repository, and no failure other than the four mapped subclasses can happen in a query | Current | v0.2.0 | [consistent-error-handling design](openspec/changes/archive/2026-11-20-consistent-error-handling/design.md) |
| The default configuration ships inside the package in `src/rfc_qa/config/`, is read through `importlib.resources`, and a selected configuration directory must provide every file | One copy of the defaults, which works from a regular install outside a checkout, without a context manager around every command | pip installs the package as files on disk, so `str()` of a packaged file is a real path in error messages | Current | v0.2.0 | [run-outside-checkout design](openspec/changes/archive/2026-11-20-run-outside-checkout/design.md) |
| The data directory defaults to `platformdirs.user_data_dir("rfc-qa", appauthor=False)`, can be changed only by `--data-dir`, `data_dir` or `RFC_QA_DATA_DIR`, and always holds `index.db` | A query from any working directory finds the index, and the platform rules for macOS and Windows are easy to get wrong by hand | `platformdirs` stays small, typed and free of dependencies. CI runs only on Linux, so the macOS and Windows defaults are untested | Current | v0.2.0 | [run-outside-checkout design](openspec/changes/archive/2026-11-20-run-outside-checkout/design.md) |
| Configuration is TOML, read by the standard library's `tomllib` through one reader, `paths.read_toml`, with validation in code and no schema library | Every setting can carry a comment in the file, and a malformed file is reported with its line and column, with no new dependency | The library never needs to write configuration, because `tomllib` has no writer, and no JSON fallback is needed because the project isn't deployed | Current | v0.2.0 | [toml-config design](openspec/changes/archive/2026-11-20-toml-config/design.md) |
| The gitleaks version is pinned once, as the pre-commit hook's `rev`, and CI's `secrets` job downloads that release and checks its checksum | One version for the commit hook and CI, so a change that bumps the hook changes CI in the same commit | gitleaks keeps publishing a `linux_x64` archive and a checksums file under the same names for each release | Current | v0.2.0 | [add-secret-scanning design](openspec/changes/archive/2026-11-19-add-secret-scanning/design.md) |
| The golden set is `eval/golden.toml`, one `[[question]]` table per question, with five kinds, and questions about an earlier version are `version-specific` rather than `direct` | TOML allows a banner comment and is easy for the owner to edit. A separate kind keeps step 3's trade-off visible: pushing obsolete RFCs down fixes traps but can bury the answers to these questions | Later changes keep reusing the format without changing it, and 40 questions give totals precise enough to read, given that one question moves hit@1 by a few points | New | - | [add-golden-question-set design](openspec/changes/archive/2026-11-23-add-golden-question-set/design.md) |
| A result matches a label only by exact section, ranks count chunks rather than sections, and scoring searches 20 deep | Prefix matching would count a large parent section as correct for every subsection. Counting chunks makes hit@5 mean the section was among the passages the model sees | `retrieval.limit` stays at the number of chunks sent, and section numbers in the index stay stable enough that labels don't go stale | New | - | [add-golden-question-set design](openspec/changes/archive/2026-11-23-add-golden-question-set/design.md) |
| `replaced_by` names the RFC with the latest publication month among those whose `Obsoletes:` header names the obsolete RFC, with a tie going to the lowest number | Anyone can apply the rule from the headers alone, and two labelers agree. Following the section's subject would make every label a judgment call | Nothing reads `replaced_by` in scoring yet, and it's checked only in review, not against the headers | New | - | [expand-golden-question-set design](openspec/changes/archive/2026-11-25-expand-golden-question-set/design.md) |
| `GenerationResult` and `QueryResponse` gain `answer_rejected: bool`, leaving `found`, `answer` and `citations` as they were | Existing callers see no change, and a blank found answer to an out-of-corpus question isn't scored as a correct abstention. A three-way outcome in place of `found` would break callers | Callers only need to know that an answer was rejected, not its text | New | - | [score-answer-citations design](openspec/changes/archive/2026-11-28-score-answer-citations/design.md) |
| Answer scoring gets each question's retrieval rank from its own search, and blames retrieval for a miss when the rank is above `retrieval.limit` | Search is deterministic and `query()` sends the first `retrieval.limit` results of the same search, so `query()` needs no evaluation hooks | `query()` keeps searching exactly as `search` does with the same query text, and a second search per question stays cheap next to generation | New | - | [score-answer-citations design](openspec/changes/archive/2026-11-28-score-answer-citations/design.md) |
| Each answerable question lists one to three key facts in the golden set, each tied to an expected section and a quote checked against the index, and a judge grades each fact in its own call | Facts tied to sections are reviewable like labels and drawn from the answering text. Short answers can't fairly be held to more. One call per fact keeps a small judge from blurring verdicts | Answers stay short, and claims outside the key facts are left ungraded | New | - | [score-answer-correctness design](openspec/changes/archive/2026-12-02-score-answer-correctness/design.md) |
| A judge is used by default only after passing calibration against hand grades of a committed run, with the bar fixed in code at 85% agreement and 80% contradiction recall; until then `DEFAULT_JUDGE` is `None` | A fixed bar can't be passed by moving it, and judging saved runs lets every judge grade the very same answers | The hand grades are accurate, the calibration run holds enough contradicted facts to measure recall, and calibration is repeated when the judge model or its digest changes | New | - | [score-answer-correctness design](openspec/changes/archive/2026-12-02-score-answer-correctness/design.md) |
| Status-aware ranking is on by default: after any method, a stable partition of the first 20 results moves passages from obsolete RFCs below current ones, unless the question names the RFC, with status read from each RFC's `Obsoletes:` header at ingestion | All 9 trap questions sent the model obsolete passages. One setting, with no factor to tune, cut stale exposure from 9/9 to 2/9 and raised hit@5 from 22/33 to 25/33 under a rule fixed before measuring | Questions about an older version name its RFC rather than only its version, such as "TLS 1.2", and the corpus's `Obsoletes:` headers stay the source of truth for status | New | - | [add-status-aware-ranking design](openspec/changes/archive/2026-12-05-add-status-aware-ranking/design.md) |

---

Checked against the code for release v0.3.0.
