# Architecture

[Back to README](README.md)

## Overview

rfc-qa answers natural-language questions about a curated set of IETF RFCs, and cites the RFC
sections each answer came from. It is a retrieval-augmented generation (RAG) pipeline written by hand
as the installable Python package `rfc_qa`, in `src/rfc_qa/`. Its runtime dependencies are
`anthropic`, `requests`, `platformdirs` and `sqlite-vec`, and it needs Python 3.12 or later. The
optional `api` extra adds FastAPI and uvicorn, for the HTTP API.

The package has one subpackage per stage, `ingestion`, `retrieval` and `generation`, a subpackage
`api` that serves questions over HTTP, and a few shared
modules: `chunk.py` (the `Chunk` passed between stages), `embedding.py` (the only code that calls
Ollama's embedding API), `paths.py` (which configuration and data directories to use), `errors.py`
(the exceptions the library raises) and `cli.py` (what the commands share). The two halves share
one file, the index `index.db` in the data directory:

- **Ingestion (offline).** `rfc_qa.ingestion.ingest` reads the manifest `corpus.toml` and the chunk
  and embedding settings in `ingest.toml` from the configuration directory, and checks that Ollama
  has the embedding model. It downloads any missing RFC text from rfc-editor.org with
  `rfc_downloader`, splits each RFC into sections with `rfc_parser`, which also reads which RFCs it
  obsoletes, cuts sections into citable chunks with `chunker`, and embeds every chunk through Ollama
  with `rfc_qa.embedding`. `rfc_qa.retrieval.keyword_index` writes the chunks, a SQLite FTS5 keyword
  index, each chunk's vector and the obsolete RFCs to the index, which also records the
  configuration and the embedding model that built it.
- **Querying (online).** `rfc_qa.query` is the main entry point. For each question it reads
  `query.toml`, checks that the retrieved passages and answer will fit the answer model's prompt
  budget, and retrieves the best-matching chunks with `rfc_qa.retrieval.retriever`. By default that
  embeds the question through the same Ollama, ranks chunks by vector similarity, and moves passages
  from obsolete RFCs below current ones. The chunks go to `rfc_qa.generation.answer_generator`,
  which asks the configured model to answer from those passages only, as structured JSON: by default
  Claude Haiku 5.5 through Anthropic's API with `rfc_qa.generation.anthropic_model`, or a local
  model served by Ollama. It then maps the passages the model cited back to the retrieved chunks. `query` returns the answer, its
  citations, each with a link to the RFC's text and whether that RFC is obsolete, and timings in a
  `QueryResponse`.
- **Serving (online).** `rfc_qa.api`, run by `rfc-serve`, answers `POST /api/query` by calling
  `query()` unchanged in a worker thread, under a deadline and a cap on the questions in flight. It
  returns the answer as JSON with an ID, turns a failure into a status, the error code's name and a
  fixed message, and writes one JSON line a request to its request log, with a question's length
  and not its text unless started with `--log-questions`. Only when started with
  `--memory-answers` above 0, it also remembers found answers' questions for a short time and, on
  `POST /api/query/{id}/without-rfcs`, answers one from the model's memory alone through
  `answer_without_rfcs`, which doesn't call `query()` or read the index. `GET /api/corpus` lists the
  RFCs in the index, read on each request, with no model call. Started with `--web-dir`,
  it also serves a built web page from that directory at `/`, after every route, with
  `rfc_qa.api.page`.
- **The web page (browser).** `web/` holds a single-page application in React with TypeScript,
  built with Vite into `web/dist`, outside the Python package, titled "RFC Answer Service". As it
  opens it gets the corpus from `/api/corpus` and shows a summary and a list of the RFCs by family,
  or nothing if that fails. Its one API module, `web/src/api/client.ts`, posts the question to
  `/api/query` on the page's own origin and turns
  the response into an answer, an API error or an unreachable server, which the page renders as
  text with linked sources. When a found answer carries a `without_rfcs_url` for its own ID, a
  button posts to it and shows the answer without the RFCs below, labelled as unchecked, as plain
  text. Its types are generated from `web/openapi.json`, a committed copy of the server's schema
  with answers without the RFCs switched on, that `scripts/export_openapi.py` writes. Its build
  also writes `licenses.txt`, the licences of the packages bundled into it, which the server serves
  with the page.
- **The container image (Docker).** The `Dockerfile` builds one private `linux/amd64` image of the
  page, the package at the lock's versions, an index, and Ollama for the CPU with `embeddinggemma`'s
  weights, each download pinned by digest or SHA-256. The index comes from a named build context and
  `scripts/check_image_index.py` checks it while the image is built: its SHA-256 must be in
  `docker/index.sha256` or another list given, and its recorded digest must be the weights'. The
  RFCs the index was built from come from another named context and ship whole in
  `/usr/share/doc/rfc-qa/rfcs/`; the same script checks that each is listed in `docker/rfcs.sha256`
  and that they're exactly the index's RFCs. The entry point, `scripts/container_entrypoint.py`, starts Ollama on `127.0.0.1` with as many threads
  as the container's CPU limit, waits for the model, checks the digest and embeds once, then starts
  `rfc-serve` on port 8000. It drains the server on a stop, and ends the container if either process
  dies.
- **The deploy (Cloud Run).** A `v*` tag on `main`, approved in the `release` environment, starts
  `.github/workflows/deploy.yml`, which signs in through Workload Identity Federation with no stored
  credential, builds the image on GitHub's runner with the index and RFCs from a private bucket in a
  project of their own, pushes it to a private Artifact Registry repository, and deploys it by digest
  to two Cloud Run services set up by hand as [Cloud Run](docs/cloud-run.md) says: `rfc-qa-smoke`,
  with the guards off and the smoke key, then `rfc-qa`, with `RFC_QA_PUBLIC=1` and the public key,
  whose new revision `scripts/check_deploy.py` checks before it takes traffic. Each runs with at
  most one instance a revision, CPU only during requests, its own runtime account and key from
  Secret Manager, and a startup check on `/health`. Only the owner and the deploy may invoke them;
  the owner reaches them through `gcloud run services proxy`.
  `docker/probe/Dockerfile` builds `tests/fake_anthropic.py` into a probe on the image's Python,
  pinned by the same digest, which the deploy's measurements run as a public service; a second
  service points the same image at it with a dummy key, as an account that can read nothing.

The default configuration ships inside the package, in `src/rfc_qa/config/`, and is read with
`importlib.resources`. A flag or environment variable can select another configuration directory.
Generated data, the downloaded RFCs and the index, lives in the user's data directory for rfc-qa,
such as `~/.local/share/rfc-qa` on Linux, unless a flag or environment variable selects another.

Library code raises an `RfcQaError` subclass for a failure the user or the environment causes, and
never prints. It logs progress to loggers under `rfc_qa`, which stay silent unless a program
configures logging or a command is run with `-v`. The commands, `rfc-ingest`, `rfc-query`,
`rfc-search` and `rfc-serve`, report an error once, on standard error.

A citation check proves that a cited passage was retrieved. It can't prove that the passage supports
the answer. When the model says it found an answer but no citation survives, or the answer is blank,
the query returns not found with `answer_rejected` set, so a caller can tell that apart from the
model declining.

Evaluation is a set of developer scripts in `scripts/`, outside the installed package, that read the
golden question set `eval/golden.toml`. Each question names the RFC sections that answer it, and
most list key facts that a correct answer states:

- `scripts/score_retrieval.py` retrieves passages for each question as a query does, or by another
  method, and reports where the first expected section ranks and how often obsolete RFCs reach the
  first five. It needs an index, and Ollama to embed the questions for every method but `keyword`,
  but no answer model.
- `scripts/score_answers.py` asks each question through `query()`, scores the answer by its
  citations and whether it abstained, and saves every response to a JSON Lines run file. With
  `--answer-model` a hosted candidate answers in place of the configured model.
- `scripts/answer_models.py` holds the hosted candidates for the cloud model, from Anthropic, OpenAI
  and Google, each called through its vendor's SDK, a development requirement only. `CANDIDATES`
  fixes each one's settings before any run. Each backend is an `AnswerModel` that `query()` can be
  given, with its key from the environment and retries on one schedule.
- `scripts/compare_answer_models.py` chooses among the candidates' judged runs by facts stated, with
  a two-sided exact sign test, and cost per question from a prices file as the tie-breaker, and
  checks a quality win against hand grades of the deciding questions.
- `scripts/compare_baselines.py` works out a baseline's figures from its committed runs, judged
  files, hand-check sheets and retrieval output: each run's, their medians, and the comparison with
  the previous baseline on the questions and facts both golden sets share.
- `scripts/judge_answers.py` asks a judge model, through Ollama or a hosted provider, whether each
  answer in a saved run states, leaves out or contradicts each key fact, and records the tokens each
  judge call used. It also writes grading sheets for hand grades, carrying grades over from an
  earlier sheet or limited to the facts a judged file graded contradicted, compares a judge's
  verdicts with them, and reports a run's correctness from hand grades alone. The calibration run, its hand grades and four judged
  files are committed in `eval/calibration/`, and the v0.3.0, v0.4.0 and v0.5.0 baselines in
  `eval/baselines/`.
- `scripts/hosted_judge.py` sends `judge_answers.py`'s judge requests to Mistral, Qwen or DeepSeek,
  each at its own OpenAI-compatible address, with retries and the key from the environment.
- `scripts/compare_embeddings.py` scores Ollama embedding models, each one's fusion with keyword
  search, and fusions of two models, on the golden set with status-aware ranking, and tests candidates
  against the current model, without changing the index. Its saved outputs, with those of the later
  experiments, are in `eval/experiments/`.
- `scripts/compare_chunk_sizes.py` scores indexes that differ only in chunk size, and tests other
  sizes against the current one.
- `scripts/candidate_test.py` holds the exact sign tests that the embedding, chunk size and answer
  model comparisons share.
- `scripts/count_tokens.py` counts every chunk's tokens with the embedding model and the Ollama
  answer model, to measure the characters-per-token ratios the configuration uses.

Development is supported by GitHub Actions workflows in `.github/workflows/` that gate pull
requests, including the web page's own checks, a pre-commit configuration in `.pre-commit-config.yaml` with lint, format, type and secret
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
    ingest -->|"embed chunks"| emb["embedding.py"]
    emb <-->|"/api/tags, /api/show, /api/embed"| ollama["Ollama"]
    ingest --> kidx["retrieval/keyword_index.py"]
    kidx --> db[("data dir: index.db")]

    caller["Caller or rfc-query"] -->|"question"| query["query.py"]
    search["rfc-search: retrieval/search_command.py"] --> ret
    cfg --> query
    query -->|"read_metadata"| kidx
    query -->|"retrieve"| ret["retrieval/retriever.py"]
    ret -->|"embed question"| emb
    ret -->|"vector_search, search, obsolete_rfcs"| kidx
    db --> kidx
    query -->|"generate_answer"| gen["generation/answer_generator.py"]
    gen <-->|"POST /api/chat, provider ollama"| ollama
    gen -->|"AnthropicModel, provider anthropic"| anth["generation/anthropic_model.py"]
    anth <-->|"messages.create, SDK"| anthropic["Anthropic API"]
    query -->|"QueryResponse"| caller
    client["Browser or HTTP client"] -->|"POST /api/query"| api["api/app.py, run by rfc-serve"]
    api -->|"query, in a worker thread"| query
    api -->|"answer or error JSON, X-Request-ID"| client
    api <-->|"found answers' questions, when switched on"| recent["api/recent.py, in memory"]
    api -->|"GET /api/corpus: list_rfcs, obsolete_rfcs"| kidx
    api -->|"answer_without_rfcs, when switched on"| mem["memory_answer.py"]
    dist[("web/dist: the built page")] -->|"PageFiles, with --web-dir"| api
    api -->|"GET /: index.html and assets"| client
    schema[("web/openapi.json")] -->|"npm run gen:api"| webapp["web/: React page"]
    api -.->|"scripts/export_openapi.py"| schema
    webapp -->|"npm run build"| dist
    cfg --> mem
    sup["scripts/container_entrypoint.py, in the image"] -->|"starts, model_digest, embed"| ollama
    sup -->|"starts rfc-serve, after the model is loaded"| api
    chk["scripts/check_image_index.py, at build"] -->|"index_embedding, list_rfcs, sha256"| db
    mem -->|"answer_plain, provider ollama"| gen
    mem -->|"answer_plain, provider anthropic"| anth

    golden[("eval/golden.toml")]
    golden --> sr["scripts/score_retrieval.py"]
    sr -->|"read_section_texts, obsolete_rfcs"| kidx
    sr -->|"retrieve"| ret
    golden --> sa["scripts/score_answers.py"]
    sa -->|"read_section_texts"| kidx
    sa -->|"retrieve"| ret
    sa -->|"query, answer_model"| query
    sa -->|"resolve, check request"| am["scripts/answer_models.py"]
    am <-->|"vendor SDK"| vendors["Anthropic, OpenAI, Google"]
    sa --> run[("Run file: answers-*.jsonl")]
    run --> ja["scripts/judge_answers.py"]
    golden --> ja
    ja -->|"read_section_texts"| kidx
    ja <-->|"POST /api/chat"| ollama
    ja -->|"resolve, chat"| hj["scripts/hosted_judge.py"]
    hj <-->|"POST /chat/completions"| judges["Mistral, Qwen, DeepSeek"]
    ja --> judged[("Judged file and grading sheet")]
    judged --> cam["scripts/compare_answer_models.py"]
    judged --> cb["scripts/compare_baselines.py"]
    cb -->|"git show: each run's golden set"| golden
    golden --> ce["scripts/compare_embeddings.py"]
    ce -->|"read_chunks, search, obsolete_rfcs"| kidx
    ce -->|"demote_obsolete, named_rfcs"| ret
    ce <-->|"/api/embed"| ollama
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
    E --> M["embedding.model_details: Ollama has the model, max_tokens fits its context"]
    M --> F["Create data-dir/rfcs and download_rfc each missing RFC"]
    F --> G["For each RFC: parse_rfc, chunk_sections, parse_obsoletes"]
    G --> H{"Every RFC produced chunks?"}
    H -- no --> X["IngestError, index left unchanged"]
    H -- yes --> V["embedding.embed every chunk, in batches of 32"]
    V --> I["build_index writes data-dir/index.db atomically"]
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
   `max_chunk_chars / chars_per_token` may not exceed `embedding_model.max_tokens`, and a file that
   still sets `target_chunk_tokens` raises `ConfigError` naming `max_chunk_chars`.
   `OLLAMA_BASE_URL`, when set and not empty, replaces `embedding_model.base_url`, which the file
   must still give.
   `embedding_model.heading` must be `line` or `title`.
4. Before any download, `embedding.model_details` asks Ollama's `/api/tags` for the embedding
   model's digest and `/api/show` for its context length. An unreachable Ollama or a missing model
   raises `ModelUnavailableError`, and an `embedding_model.max_tokens` above the context raises
   `ConfigError`.
5. Ingestion creates `<data-dir>/rfcs/` if needed and calls `download_rfc(number, directory)` for
   every RFC whose `rfc<number>.txt` is missing. A `DownloadError` stops the run. `download_rfc`
   fetches `https://www.rfc-editor.org/rfc/rfc<number>.txt` with `Accept-Encoding: identity`, and
   verifies a 200 status, a non-empty body, the `Content-Length` when present and that the first
   4,096 bytes name the requested RFC. It writes the file through a temporary file, `fsync` and
   `os.replace`.
6. For each RFC in manifest order, the text is read as UTF-8 (undecodable bytes replaced) and passed
   to `parse_rfc`, which calls `remove_page_furniture` and returns the retained `Section` objects.
   `chunk_sections` then splits each section with `split_text` and returns `Chunk` objects carrying
   the manifest's title and family. An RFC that can't be read or produces no chunks raises
   `IngestError`. `parse_obsoletes` reads the RFC numbers in the same text's `Obsoletes:` header, and
   each one that is in the corpus is recorded as obsoleted by this RFC. `Updates:` is ignored.
7. Only after every RFC has produced chunks, the chunks are embedded in batches of `EMBED_BATCH_SIZE`
   (32). Each chunk's text is `embedding.document_text(chunk, document_prefix, heading)`: the
   document prefix, then the heading naming its RFC and section and the chunk's text. With `line`
   the heading is a line before the text. With `title` the text is
   `title: <heading> | text: <text>`. `embedding.embed` sends a batch to `/api/embed`
   with `truncate` false and `num_ctx` set to `embedding_model.max_tokens`, and returns unit-length
   vectors rounded to 32-bit floats. A batch Ollama refuses is retried one chunk at a time, and a
   chunk it still refuses raises `IngestError` naming the chunk.
8. `build_index(chunks, metadata, path, vectors, obsolete)` writes a new SQLite database to a
   temporary file in the same directory and moves it over `<data-dir>/index.db`. The metadata adds
   the model's digest and the vectors' dimensions to `IngestConfig.as_metadata()`. On failure it
   raises `IndexBuildError` and the old index is kept.
9. `run_ingestion` returns an `IngestSummary`, and `main` prints the RFC count, chunk count and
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
    participant A as Anthropic API
    C->>Q: query(user_query, config_dir, data_dir)
    Q->>Q: check the query, resolve_config_dir, load_query_config, resolve_data_dir
    Q->>K: read_metadata(index_path)
    K-->>Q: max_chunk_chars
    Q->>Q: check the prompt budget against the active provider's limit
    Q->>Q: configured_model: AnthropicModel with ANTHROPIC_API_KEY, or OllamaModel
    Q->>R: retrieve(index_path, user_query, retrieval_limit, embedding_service)
    R->>K: obsolete_rfcs, index_embedding (read_metadata)
    R->>O: GET /api/tags (digest check), POST /api/embed (question)
    R->>K: vector_search 20 deep
    R->>R: demote_obsolete, cut to the limit
    R-->>Q: SearchResult list
    alt no results
        Q-->>C: QueryResponse, found false
    else results
        Q->>K: obsolete_rfcs(index_path)
        K-->>Q: the obsolete RFCs
        Q->>G: generate_answer(question, chunks, settings, answer_model)
        G->>G: build_messages labels passages P1 to Pn
        alt provider anthropic
            G->>A: messages.create, thinking off, effort, json_schema output (up to 2 retries, waits up to 8 s, all within a 30 s deadline)
            A-->>G: found, answer, citations, token counts
        else provider ollama
            G->>O: POST /api/chat with JSON schema format
            O-->>G: found, answer, citations, token counts, durations
        end
        G->>G: reject a cut-off, declined or over-long reply, parse output, map labels to chunks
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

1. `query(user_query, *, config_dir=None, data_dir=None, answer_model=None)` raises `TypeError` if
   `user_query` isn't a `str`, which is a bug in the caller. A string with no non-whitespace
   character returns `QueryErrorCode.INVALID_QUERY`.
2. `resolve_config_dir(config_dir, explicit_source="config_dir argument")` and
   `load_query_config` read `query.toml` and return a `QueryConfig`. A `ConfigError` returns
   `CONFIG_INVALID`. Neither of these first failures carries timings. `load_query_config` validates
   both provider tables, whichever `llm.provider` names, and replaces `ollama.base_url` with
   `OLLAMA_BASE_URL` when that's set and not empty, but the file must still give a valid
   `ollama.base_url`.
3. `resolve_data_dir(data_dir, explicit_source="data_dir argument")` gives the index path,
   `<data dir>/index.db`.
4. A wall clock starts. `read_metadata` supplies the index's `max_chunk_chars`. A missing or
   unreadable index, or a value that isn't a positive integer, raises `IndexUnavailableError`, which
   returns `INDEX_UNAVAILABLE`. A `target_chunk_tokens` an older index also records is ignored.
5. `QueryConfig.prompt_budget` gives the active provider's ratio and limit:
   `llm.anthropic.chars_per_token` (1.0, a bound) and `llm.anthropic.max_prompt_tokens` (100,000),
   or `llm.ollama.chars_per_token` (1.9, measured) and `llm.ollama.num_ctx` (8,192).
   `passage_tokens` counts each passage as `ceil(max_chunk_chars / chars_per_token)`. The budget
   check requires `retrieval.limit x passage_tokens + PROMPT_ALLOWANCE_TOKENS (512) +
   llm.max_answer_tokens` to be no more than the limit, or the query returns `CONFIG_INVALID` before
   any search or model call. Then `configured_model(config)` builds the step, unless a program
   supplied `answer_model`: `OllamaModel(config.model)`, or `AnthropicModel(config.anthropic, key)`
   with the key from `ANTHROPIC_API_KEY`. A missing or empty key raises `ConfigError`, which returns
   `CONFIG_INVALID` before anything is retrieved or sent.
6. `retriever.retrieve(index_path, user_query, retrieval_limit, embedding_service)` returns up to
   `limit` `SearchResult` objects, ranked by the default method, `METHOD` (`vector`), and then, when
   `STATUS_AWARE` is on, with passages from obsolete RFCs the question doesn't name moved below
   current ones. The embedding service is `QueryConfig.embedding_service`: the `[ollama]` address and
   timeout in `query.toml`, whichever provider answers. It is timed as `retrieval_ms`.
   - With status-aware ranking on, it first reads `obsolete_rfcs`, so an index built before status
     was recorded fails before any Ollama call.
   - `index_embedding` reads the embedding model, digest, dimensions, `embedding_max_tokens` and
     `query_prefix` from the index's metadata. An index with no vectors fails here.
   - `embedding.model_digest` asks Ollama for the model's current digest, and a digest that differs
     from the index's raises `IndexUnavailableError`. `embedding.embed` then embeds the query prefix
     and the question, and a vector with other dimensions than the index's raises
     `IndexUnavailableError`.
   - `keyword_index.vector_search` ranks every chunk by cosine similarity with `sqlite-vec`, ties
     broken by chunk ID, `max(limit, STATUS_WINDOW)` deep, and `demote_obsolete` reorders the first
     20 before the list is cut to `limit`.

   An `IndexUnavailableError` returns `INDEX_UNAVAILABLE`, and a `ModelUnavailableError` from
   embedding returns `MODEL_UNAVAILABLE`. An empty list returns a successful not-found response
   without calling the model. Otherwise `query` reads `obsolete_rfcs` for the citations' marks,
   whatever the ranking, outside `retrieval_ms`. It does so before the model is called, so an index
   whose status can't be read returns `INDEX_UNAVAILABLE` without a paid call.
7. `generate_answer(question, chunks, settings, model)` builds the messages with `build_messages`,
   which sends `SYSTEM_PROMPT` and then the passages labeled `P1`, `P2` and so on in retrieval order,
   each with its RFC number, section number and section title, followed by the question. The prompt
   tells the model to report `found` false only when the passages answer no part of the question,
   and when they answer only part of it, to answer that part and say which part they don't answer.
   It hands them, a JSON schema requiring `found`, `answer` and `citations`, and `max_answer_tokens`
   to the model step built in step 5.
   - The Anthropic step, described under `rfc_qa.generation.anthropic_model`, sends one
     `messages.create` with thinking off, the configured effort, no temperature and the schema as
     strict `json_schema` output. The SDK retries a timeout, a dropped connection, 408, 409, 429 and
     5xx up to twice, but not when Anthropic asks for a wait of more than 8 seconds. The whole call,
     tries and waits included, runs under `llm.anthropic.deadline_seconds` (30 s) and is cancelled
     when it passes, which closes its connection. A rejected key, an unknown model, the deadline, or
     a failure still there after the retries raises `ModelUnavailableError`, which returns
     `MODEL_UNAVAILABLE`. An answer cut off at `max_tokens`, a `refusal` or a reply
     with no text raises `ModelResponseError`, which returns `MODEL_INVALID_RESPONSE`. The key is
     never in a message or a log record.
   - The Ollama step posts one non-streaming request to `<base_url>/api/chat` with `temperature` 0,
   `num_ctx`, `num_predict` set to `max_answer_tokens`, and the schema in `format`.
   - A timeout, a connection error, a missing model (HTTP 404 with "not found") or any other non-200
     status raises `ModelUnavailableError`, which returns `MODEL_UNAVAILABLE`.
   - A `prompt_eval_count` at or above `num_ctx`, a response that isn't a JSON object, or output
     without the expected fields raises `ModelResponseError`, which returns `MODEL_INVALID_RESPONSE`.
   - A supplied step raises the same two errors, which return the same codes. Its reply is parsed
     and its citations checked exactly as Ollama's are.
8. Cited labels are matched exactly, ignoring surrounding whitespace, against the labels sent.
   Unknown labels and repeats are dropped, keeping the order first cited. The result counts as
   answered only if the model said `found`, the answer text is non-empty and at least one citation
   is valid. Otherwise the answer text is discarded. When the model said `found` but the result
   isn't answered, `GenerationResult.answer_rejected` is true.
9. `query` builds `Timings` from the wall clock and the step's `ModelReply`. The Ollama step fills it
   from `load_duration`, `prompt_eval_duration`, `eval_duration`, `prompt_eval_count` and
   `eval_count`. The Anthropic step fills it from `usage.input_tokens` and `usage.output_tokens`, with
   the call's wall time as the generation time and no load time. `cold_start` is true when the model
   load took at least `COLD_START_THRESHOLD_MS` (500 ms), so never for Anthropic.
10. A rejected result returns `success` true, `found` false, `NOT_FOUND_ANSWER` and
    `answer_rejected` true, and logs that the answer was rejected. Any other not-answered result
    returns the same with `answer_rejected` false. An answered result returns `success` true, `found`
    true, the answer and one `Citation` per cited chunk, with its `url` from `citation_url` and
    `obsolete` from the status read in step 6, whether or not the question named the RFC.

`query` catches only `ConfigError`, `IndexUnavailableError`, `ModelUnavailableError` and
`ModelResponseError`. Any other exception propagates.

`query.main` resolves `--config-dir` and `--data-dir` itself, so that an error names the flag, and
reports a `ConfigError` with exit status 1. It passes the configuration directory on to `query` only
when a flag or the environment chose it. It prints the answer and a `Sources:` list, with each
source's link on the line below it and ` [obsolete]` ending an obsolete source's line, and adds a
note when the answer was a cold start. On a failure response it prints `error_string` to stderr and
exits with status 1.

### Answering a question over HTTP

```mermaid
sequenceDiagram
    participant V as Visitor
    participant A as api/app.py ask
    participant T as Worker thread
    participant Q as query.py
    participant L as Request log
    V->>A: POST /api/query {"question": ...}
    A->>A: new_request_id, invalid_reason
    alt malformed, blank or too long
        A->>L: log_request, failed
        A-->>V: 400 INVALID_QUERY
    else outside the places served, with a region list
        A->>L: log_request, refused
        A-->>V: 403 REGION_NOT_SERVED
    else past the visitor's limits, with visitor limits
        A->>L: log_request, limited
        A-->>V: 429 RATE_LIMITED, Retry-After
    else every slot taken
        A->>L: log_request, busy
        A-->>V: 503 BUSY, Retry-After 5
    else slot free
        A->>A: visitor_limits.count, slots.acquire
        A->>T: run_in_threadpool: query, redacted and with bugs contained
        T->>Q: query(...)
        alt answered within the deadline
            Q-->>T: QueryResponse
            T-->>A: QueryResponse, or a bug as text
            A->>L: log_request, answered, declined, rejected or failed
            A-->>V: 200 answer_response, or error_response with the code's status
        else deadline passes
            A->>L: log_request, timed_out
            A-->>V: 504 TIMED_OUT
            Q-->>T: QueryResponse, later
            T-->>A: the thread finishes
            A->>L: finished: log_request, late
        end
        A->>A: finished: slots.release, once the thread ends
    end
```

1. `create_app(config_dir, data_dir, answer_model, timeout_seconds, max_in_flight, memory_answers,
   memory_model, web_dir, log_questions, api_docs, behind_proxy, region_list, visitor_limits)` in
   `rfc_qa/api/app.py` builds the FastAPI
   application once, with a `LogSettings` for what its log may hold, the directories `rfc-serve`
   resolved at startup and an `asyncio.Semaphore` of `max_in_flight` slots, raising `ValueError`
   for limits out of range, and a `VisitorLimits` when `visitor_limits` is true. With `memory_answers`
   above 0 it also creates a `RecentAnswers` and
   registers the route for answers without the RFCs. The `BodyCap` middleware turns away a POST to `/api` whose body passes
   `MAX_BODY_BYTES`, reading no further. Handlers turn a request FastAPI can't validate into 400
   `INVALID_QUERY` and a routing error under `/api` into `NOT_FOUND` or `METHOD_NOT_ALLOWED`, each
   with an ID and a log line. `ContainBugs`, the outermost middleware, catches any other exception:
   it writes one log line with `log_bug`, sends `bug_response` unless a response has started, and
   doesn't raise it again, so uvicorn doesn't print it.
2. `ask` is an `async` endpoint. It gives the request an ID with `new_request_id`, and turns away a
   blank or over-long question with `invalid_reason`. It takes the visitor's address with
   `visitor_address(scope, behind_proxy)` from `rfc_qa.api.visitors`: the last entry of a single
   `X-Forwarded-For` header behind a proxy, or the connection's. With a `RegionList`, an address not
   in it, or none, gets 403 `REGION_NOT_SERVED`, logged `refused`. With a `VisitorLimits`,
   `retry_after(address)` gives 429 `RATE_LIMITED`, logged `limited`, with `Retry-After`. When the
   semaphore is `locked()`, every slot is taken, and it answers `BUSY` at once; it never waits for a
   slot. Only a question that passes all of these is counted, with `count(address)`, just before it
   takes its slot, with no `await` between the checks, the count and the slot. No log line holds
   the address.
3. Otherwise it takes a slot and runs `query()` unchanged in a worker thread with
   `run_in_threadpool`. Unless questions are logged, it runs inside `redacting(question)` from
   `rfc_qa.provider_text`, so a provider's message that quotes the question has a placeholder there.
   An exception is caught in the thread and returned as text, so no future holds one, whose message
   asyncio would print. `asyncio.wait_for(asyncio.shield(task), timeout_seconds)` stops the waiting
   at the deadline but not the thread, which can't be cancelled.
4. A response that succeeded becomes `answer_response`, with status 200, whether it was found or
   not. A failure becomes `error_response`, with the status and fixed message in `QUERY_ERRORS` for
   its code. `log_request` writes the request log's line, with `query()`'s detailed message. An
   exception from `query()` is a bug: it becomes 500 `INTERNAL_ERROR`, logged as its exceptions'
   types and frames without their messages, or with `log_questions` as its whole traceback.
   When there is a `RecentAnswers`, `ask` gives it the ID and question of a found answer just before
   returning that answer, so a declined, failed or late one is never remembered.
5. The task's `finished` callback releases the slot only when the thread finishes. For a question
   that timed out, it writes a second line marked `late`, with the outcome the question had, or the
   bug its work ended in.
6. `ready` runs its checks the same way, in a worker thread under the same deadline, and reports
   any check that hadn't finished as `timed_out`. Only one set of checks runs at a time: a probe
   that comes while one runs awaits the same task. The checks read the index as a question does,
   including `obsolete_rfcs`, and test the prompt budget with `budget_error`; capacity is read once
   they end, and `guards` says which visitor guards are on without changing `ready`. A bug in them is
   a 500 to each probe still waiting and one log line, that of the probe
   that started them, marked late if it had timed out. `GET /api/corpus` logs a bug in its read,
   late too if it had timed out. `health` runs on
   the event loop and needs no thread.

`rfc-serve`'s `main` in `rfc_qa/api/command.py` parses its flags, removes `ANTHROPIC_LOG` from its
environment unless given `--log-questions`, since the SDK's own log prints each request, imports
uvicorn and the application, or reports the missing extra, resolves the two directories, loads
`query.toml` to check it, writes `bound_line` from `rfc_qa/api/limits.py` and `guards_line` from
`rfc_qa/api/visitors.py`, and runs `uvicorn.run` with one process, no access log and
`proxy_headers=False`, so uvicorn never takes an address from `X-Forwarded-For` itself. It passes
`--behind-proxy`, `--region-list` and `--visitor-limits` to `create_app` too. `--region-list` is
loaded with `load_region_list` while the flags are parsed, before FastAPI is imported, so a
missing, empty or bad list exits with status 2 naming the flag. It passes `--memory-answers`, `--log-questions` and `--no-docs`
to `create_app`, so an edit to `query.toml` can't change them. `--web-dir` is checked by
`check_page_dir` while the flags are parsed, before FastAPI is imported, so a directory that doesn't
exist or has no `index.html` exits with status 2.

### Serving and using the web page

```mermaid
sequenceDiagram
    participant B as Browser
    participant R as FastAPI router
    participant P as api/page.py PageMount, PageFiles
    participant C as web/src/api/client.ts ask
    participant A as api/app.py ask
    B->>R: GET /
    R->>R: every route first: /api/*, /health, /ready, /openapi.json, /docs
    R->>P: PageMount.matches, never for /api or a path under it
    P-->>B: index.html, with the CSP, nosniff and Cache-Control: no-cache
    B->>P: GET /assets/index-<hash>.js and .css
    P-->>B: the files, with the CSP and nosniff
    B->>C: App mounts: fetchCorpus
    C->>A: GET /api/corpus
    A-->>C: CorpusBody or error body
    C-->>B: the RFCs, or null
    B->>B: Corpus renders the summary and the list, or nothing
    B->>C: the visitor asks, or chooses an example
    C->>A: POST /api/query {"question": ...}
    A-->>C: answer or error body
    C-->>B: AskResult: answer, apiError or unreachable
    B->>B: App renders Answer and Sources, or ErrorNotice
    opt withoutRfcsPath gives the answer's own path
        B->>C: the visitor presses the button
        C->>A: POST without_rfcs_url, no body
        A-->>C: MemoryAnswerBody or error body
        C-->>B: WithoutRfcsResult: memoryAnswer, apiError or unreachable
        B->>B: WithoutRfcs renders it below the sources
    end
```

1. With `web_dir`, `create_app` checks it with `check_page_dir` and, after every route, appends
   `page_mount(page_dir)` from `rfc_qa/api/page.py` to the router: a `PageMount` at `/`
   around a `PageFiles`, a `StaticFiles` with `html=True`. Starlette takes the first route that
   fully matches, and a mount at `/` matches every path, so `PageMount.matches` returns no match for
   `/api` and any path under it. A wrong method on an API route stays the route's 405, and an
   unknown API path stays the API's own 404 body. FastAPI's `/docs`, `/redoc` and `/openapi.json`,
   and `/health` and `/ready`, are exact routes placed earlier.
2. `PageFiles.get_response` adds `CONTENT_SECURITY_POLICY` and `X-Content-Type-Options:
   nosniff` to every file it serves, and `Cache-Control: no-cache` to `index.html`. `StaticFiles`
   refuses a path that resolves outside the directory, by `..` or a symbolic link, since
   `follow_symlink` is off. A missing file raises a 404 that the routing-error handler leaves as
   FastAPI's own response.
3. In the browser, `App` in `web/src/App.tsx` holds the question and an `idle`, `waiting` or `done`
   status. `QuestionForm` sends a question only when `canAsk` allows it, and only while nothing is
   waiting. `ask` in `web/src/api/client.ts` never rejects: it resolves to an `answer` when the
   status is a success and the body passes `isAnswer`, an `apiError` for an error status with the
   API's error body, and `unreachable` otherwise. The result goes into a polite live region, as
   `Answer` with its `Sources`, or `ErrorNotice`. Answers are React text nodes, never HTML.
4. On mount, `App` calls `fetchCorpus`, which never rejects and resolves to the list when the status
   is a success and the body passes `isCorpus`, and to `null` otherwise. With a non-empty list,
   `Corpus` in `web/src/components/Corpus.tsx` renders `corpusSummary`, such as "Answers come from 59
   RFCs on HTTP, TCP and TLS.", and a closed `<details>` with one heading and list per family, in
   alphabetical order. While loading and on `null`, nothing is rendered and asking works as before.
5. For a found answer, `withoutRfcsPath` returns its `without_rfcs_url` only when that is
   `/api/query/<id>/without-rfcs` for the answer's own ID, and `Result` then renders `WithoutRfcs`
   after the sources. `App` holds a second status for it, `none`, `waiting` or `done`, reset by every
   question; while either status is `waiting`, the form, the examples and the button are disabled.
   `askWithoutRfcs` posts with no body and resolves to a `memoryAnswer` only when the body passes
   `isMemoryAnswer` and its `query_id` is the shown answer's ID, and `App` keeps the result only if
   that answer is still shown. `WithoutRfcs` shows the text in one `white-space: pre-wrap` element, so
   Markdown stays as written, with the `cut_off` note; an error goes to `ErrorNotice` with its own
   heading, and the button stays.
6. In development, `npm run dev` serves the page with Vite on `127.0.0.1:5173` and proxies `/api` to
   `rfc-serve` on `127.0.0.1:8000`, so the page's relative URLs work the same way.

### Answering without the RFCs

```mermaid
sequenceDiagram
    participant V as Visitor
    participant A as api/app.py ask_without_rfcs
    participant R as api/recent.py
    participant M as memory_answer.py, worker thread
    participant P as Model step
    V->>A: POST /api/query/{id}/without-rfcs
    alt outside the places served, with a region list
        A-->>V: 403 REGION_NOT_SERVED, logged refused
    end
    A->>R: get(id)
    alt not remembered
        A-->>V: 404 ANSWER_NOT_AVAILABLE
    else answer saved
        A-->>V: 200, the saved answer, logged saved
    else call in flight
        A->>A: wait for that call, up to this deadline
        A-->>V: 200 logged saved, or its failure
    else used_up
        A-->>V: 503 MEMORY_LIMIT_REACHED
    else every slot taken
        A-->>V: 503 BUSY, Retry-After 5
    else a new call
        A->>A: slots.acquire
        A->>R: count the call
        A->>M: answer_without_rfcs(question)
        M->>P: answer_plain(question, max_answer_tokens)
        P-->>M: PlainReply
        M-->>A: MemoryAnswer
        A->>R: finished: save a success
        A-->>V: 200 memory_answer_response, logged answered, or its failure
    end
```

1. The route exists only when `create_app`'s `memory_answers` is above 0. It declares no body: the
   question comes only from the `RecentAnswers` entry for the ID in the path. `ask` makes that entry
   for a found answer, and returns the answer with `without_rfcs_url` set to `memory_path(id)`, the
   route's `MEMORY_ROUTE` for that ID; every other answer, and every answer while the route is off,
   has `null`.
   With a `RegionList`, a visitor whose address isn't in it gets 403 `REGION_NOT_SERVED` before the
   ID is looked up. The per-visitor limits don't apply: `memory_answers` caps these calls already.
2. The checks run on the event loop in the diagram's order, with no await between looking up the
   entry and storing the new task, apart from taking a slot known to be free. So requests that
   arrive together can't pass the limit or start two calls for one ID. The limit comes before the
   slot, since `BUSY` invites a retry.
3. A new call is counted as it starts and never uncounted. `answer_without_rfcs` runs in a worker
   thread, reads `query.toml` then, and sends the question alone through the configured model's
   `answer_plain`: no system prompt, passages or schema. A reply cut off at `llm.max_answer_tokens`
   is a success with `cut_off` set.
4. Each waiting request uses `asyncio.wait_for(asyncio.shield(task), timeout_seconds)`, so one
   deadline doesn't cancel another's call. The task's `finished` callback releases the slot, saves a
   success with the entry and, when the request that started the call timed out, writes its late
   line.
5. Only the request that started a call logs that call's timings and tokens. A request given a saved
   or shared answer logs `saved` with null figures.
6. `RecentAnswers` deletes an entry, with its saved answer, when its timer fires after
   `MEMORY_TTL_SECONDS`, or when it's the oldest of `MEMORY_MAX_REMEMBERED`. Nothing is written to
   disk.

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
`--config-dir`. `keyword` reads no configuration and calls no Ollama. Each match's excerpt is
`keyword_index.excerpt`: the text with whitespace collapsed, cut to 160 characters.

`vector` ranks as a query does, described above. `hybrid` takes the first `FUSION_DEPTH` (20)
results of vector search and of keyword search, and `fuse` adds `vector_weight / (fusion_k + rank)`
for a chunk's vector rank and `1 / (fusion_k + rank)` for its keyword rank, with
`HYBRID_SETTINGS` (k = 10, vector weight 2), ties broken by chunk ID.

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
    B --> K["Unless --method keyword: load_query_config for the embedding service"]
    K --> C["load_golden_set(--golden)"]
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
   with status 2. Unless the method is `keyword`, it reads `query.toml` from the configuration
   directory for `QueryConfig.embedding_service`, so an Ollama that can't embed the questions stops
   the run with status 1. It can be run as `python scripts/score_retrieval.py`.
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
    participant R as retriever.py
    participant Q as query.py
    participant O as Ollama
    participant F as Run file
    S->>S: load_golden_set
    S->>K: check_labels with read_section_texts
    S->>S: load_query_config
    alt configured Ollama model
        S->>O: GET /api/tags (model_digest)
    else configured Anthropic model
        S->>S: configured_model, then the check request
    else --answer-model
        S->>S: answer_models.resolve, then the check request
    end
    S->>F: run line
    loop each question
        S->>R: retrieve(index, question, 20, embedding_service), score_question
        S->>Q: query(question, config_dir, data_dir, answer_model)
        Q-->>S: QueryResponse
        S->>S: score_answer
        S->>F: question line
    end
    S->>S: summarize, format_totals
```

1. `main` is run from the repository root as `python -m scripts.score_answers`, because it imports
   from `scripts.score_retrieval`. It resolves `--data-dir` and `--config-dir`, loads and checks the
   golden set as retrieval scoring does, and loads `query.toml` with `load_query_config`.
2. Without `--answer-model`, the configured provider answers. For `ollama`, `model_digest(settings)`
   asks Ollama's `/api/tags` for the configured model, also matching `<model>:latest` when no tag is
   given, and returns its digest. An unreachable Ollama or a missing model raises `ScoringError`. For
   `anthropic`, `configured_model` builds the `AnthropicModel` a query would, with its key from
   `ANTHROPIC_API_KEY`. With `--answer-model PROVIDER:MODEL`, `answer_models.resolve` checks the
   provider, takes the model's fixed entry from `CANDIDATES` and its key from the provider's
   variable, and builds the backend without sending anything. A hosted model, configured or named,
   then gets the check request: `check_answer_model` asks it `CHECK_QUESTION` with `CHECK_PASSAGE`
   through `generate_answer`, and needs a structured answer; the model then holds the version the
   provider reported. A refusal or a reply that isn't an answer raises `ScoringError`, which shows
   the reply. Every failure so far exits with status 1 before a question is asked.
3. The run file, `--output` or `eval-runs/answers-<UTC time>.jsonl` in the data directory, gets a
   first line with the run's metadata, including `answer_provider` and, for a hosted model, its
   settings: `configured_settings` for the configured Anthropic model, or
   `answer_models.recorded_settings` for a candidate. It also records the default retrieval's name
   from `retriever.method_name()`, the commit and whether the working tree had changes from
   `commit_state`.
4. For each question, an answerable one is first retrieved 20 deep with `retriever.retrieve`, by the
   default method and status-aware setting, as a query retrieves, and ranked with
   `score_question`. Then `query()` is called with the same data directory, with the configuration
   directory only when it isn't the packaged defaults, and with the hosted model as `answer_model`
   when there is one, so that the version recorded is the one that answered. A failure with
   `MODEL_UNAVAILABLE`, `INDEX_UNAVAILABLE` or `CONFIG_INVALID` (`STOPPING_ERRORS`) stops the run with
   status 1, keeping the lines already written.
5. `score_answer(question, retrieval, response, retrieval_limit, obsolete_rfcs=...)` gives the outcome: `error` for a
   failed query, `rejected` when `answer_rejected` is set, `abstained` when not found, and otherwise
   `answered` for an `out-of-corpus` question, or `correct` or `wrong-cite` for an answerable one by
   whether it cites an expected section. An answerable question that isn't `correct` gets the cause
   `generation` when its rank is at most `retrieval.limit`, and `retrieval` otherwise. A `stale-trap`
   answer that cites a labelled obsolete section, or any section of an RFC in `obsolete_rfcs`, is a
   stale citation, whatever its outcome. `main` reads `obsolete_rfcs` once from the index with
   `keyword_index.obsolete_rfcs`. The count of expected sections cited is recorded too.
6. Each question's line is written and flushed, and its row printed, as it finishes. At the end
   `summarize` and `format_totals` print the share cited correctly, the misses by cause, stale
   citations, abstentions, rejections, errors and the correct count by kind. For an `out-of-corpus`
   question, correct means it abstained.

### Judging answer correctness against key facts

```mermaid
flowchart TD
    A["judge_answers.main"] --> B{"Subcommand"}
    B -- "judge RUN" --> J0["Choose the judge; hosted_judge.resolve for a hosted provider"]
    J0 --> J1["load_golden_set, check_labels, read_run"]
    J1 --> JO{"Provider"}
    JO -- "ollama" --> JL["load_query_config, model_digest"]
    JO -- "hosted" --> JH["check_hosted_judge: one check request, reported version"]
    JL --> J2["select_questions"]
    JH --> J2
    J2 --> J3["judge_question for each: judge_fact per graded fact"]
    J3 --> J4["Judged file RUN.judged-MODEL.jsonl, then totals and format_token_totals"]
    B -- "sheet RUN" --> S1["read_run, select_questions, read_carried_grades with --from, read_contradicted with --contradicted, format_sheet"]
    S1 --> S2["Grading sheet RUN.grades.toml, never overwritten"]
    B -- "compare SHEET JUDGED" --> C1["read_sheet, read_judged, same run_sha256?"]
    C1 --> C2["compare_grades, format_comparison: passes or fails"]
    B -- "grades SHEET RUN" --> G1["read_sheet, read_run, select_questions"]
    G1 --> G2["grade_run: every fact graded, same answers?"]
    G2 --> G3["Correctness table and totals, as judge prints them"]
```

`python -m scripts.judge_answers` has four subcommands. Each grades a question's facts from
`Question.graded_facts()`: its key facts, then, for a `partial` question, its gap fact, a `GapFact`
whose statement is `GAP_FACT_PREFIX` followed by the gap.

- **`judge RUN`** uses `DEFAULT_JUDGE`, a `Judge` of provider, model and calibrated version, when
  neither judge flag is given: Mistral's `mistral-large-4-0`, which passed calibration on the v0.4.0
  rescore. If `DEFAULT_JUDGE` were `None`, `--judge-model` would be required. The judge is the
  default with neither flag, and Ollama with `--judge-model` alone, and `--judge-provider` alone is
  refused. Without `--output`, a default judged file whose first line names another provider is
  refused, since a model name can be the same at two. A
  hosted provider's address and key come from `hosted_judge.resolve` before anything else. It checks
  the golden set and labels as the other scripts do and reads the run with `read_run`. For an Ollama
  judge it takes the Ollama address and timeout from `query.toml`, with the model replaced by the
  judge, and `model_digest` confirms the judge is installed. For a hosted judge,
  `check_hosted_judge` asks about `CHECK_FACT`, requires a verdict, and returns the model version the
  provider reports. With the default judge, a version other than `DEFAULT_JUDGE.version` is reported
  on standard error and judging goes on. `select_questions` leaves out
  `out-of-corpus` questions, IDs the golden set doesn't have, and judged answers whose question has
  no key facts, reporting the last two. For each remaining question, `judge_question` judges only
  answers whose citation outcome was `correct` or `wrong-cite`, and marks the rest `not attempted`.
  `judge_fact` sends one non-streaming request per graded fact. For Ollama it goes to `/api/chat`, with
  `JUDGE_SYSTEM_PROMPT`, the question, the answer, the fact and its quote, or, for a gap fact,
  `GAP_VERDICTS` in place of a quote, a JSON schema for
  `verdict` and `reason`, temperature 0, `num_ctx` 4096 and `num_predict` 200. `parse_verdict`
  turns a reply that isn't a verdict with a reason into `judge-error`. The reply's `prompt_eval_count`
  and `eval_count` become the fact's input and output tokens, each `None` when it isn't a whole
  number. A timeout, connection error,
  missing model or other non-200 status raises `JudgingError` and stops the run, keeping the lines
  written. A hosted judge gets the same messages through `hosted_judge.chat`, which posts to
  `<address>/chat/completions` with the key as a bearer token. Its body sets no temperature,
  reasoning effort or token limit. For `json_schema` providers it carries the verdict schema with
  `additionalProperties: false`, strict. For DeepSeek, a `json_object` provider, it adds
  `FORMAT_LINE` as a second system message. A 429, 500, 502, 503 or 504 status, a timeout of
  `TIMEOUT_SECONDS` (300) or a connection error is tried again, up to 4 tries, after
  `RETRY_WAITS` (5, 20 and 60 seconds) or a `Retry-After`, in seconds or an HTTP date, under 120. A 401 or 403, a 404 or a 400
  about the model, or another status raises `HostedJudgeError`, which `judge_fact` turns into
  `JudgingError`. The provider's error text, and a check reply that isn't a verdict, have the key
  replaced by `***` by `hosted_judge.redact` before they are cut to length. A reply whose `content` is a
  list of chunks, as a reasoning model at Mistral sends, is read from its `text` chunks only, leaving
  out the `thinking` chunk. The reply's `usage.prompt_tokens` and `usage.completion_tokens` become the
  fact's input and output tokens, read by `hosted_judge.token_count`. `question_outcome` gives `wrong` if any fact is contradicted, then `judge-error` if any
  verdict is one, then `correct` when every fact is stated, `partial` when some are and `incomplete`
  when none are. `summarize` and `format_totals` print the outcome shares, leaving `judge-error`
  questions out, the shares by kind and the fact verdict counts. `format_token_totals` then adds up
  the judge's input and output tokens over the facts that reported both, and says how many didn't.
- **`sheet RUN`** writes a TOML grading sheet, `<run stem>.grades.toml` by default, with one
  `[[grade]]` entry, `verdict = ""`, per fact that `judge` would judge, under `SHEET_HEADER`, which
  explains the verdicts for key facts and gap facts. It refuses to overwrite an
  existing file. With `--from SHEET`, `read_carried_grades` reads an earlier, fully graded sheet, and
  each fact whose question ID, fact wording and answer text, word for word, match an entry there
  gets that entry's verdict. The sheet then records the earlier sheet and its SHA-256 in a
  `[carried_from]` table, and the command prints how many grades were carried over. With
  `--question ID`, `limit_questions` keeps only the named questions' entries, in the run's order,
  and reports each named question that isn't in the golden set or the run, or that the run didn't
  answer; any such question writes no sheet. The sheet records the IDs in `questions`. With
  `--contradicted JUDGED`, refused beside `--question`, `read_contradicted` takes the facts that
  judged file graded `contradicted`, refusing a judged file whose `run_sha256` isn't the run's and a
  fact whose wording the golden set no longer has. The sheet, `<run stem>.contradicted.grades.toml`
  by default, holds only those facts' entries, and records `contradicted_in` and `judged_sha256`.
  With none contradicted, no sheet is written and the command exits 0.
- **`compare SHEET JUDGED`** refuses a sheet limited to named questions or to a judged file's
  contradicted facts, by `limited_sheet_error`, and
  refuses when the sheet's and judged file's `run_sha256` differ.
  `compare_grades` matches entries by question ID and fact position, and reports every entry that is
  ungraded, whose `key_fact` text no longer matches the golden set, or that has no verdict or a
  different wording in the judged file. With no problems, `format_comparison` prints agreement,
  contradiction recall, a verdict table, each disagreement with the judge's reason, and whether the
  judge passes: agreement of at least `AGREEMENT_BAR` (0.85) and contradiction recall of at least
  `RECALL_BAR` (0.80). A sheet with no contradicted facts fails. It exits 0 whether the judge passes
  or fails.
- **`grades SHEET RUN`** reports a run's correctness from hand grades, with no Ollama, index or
  configuration. It refuses a limited sheet, as `compare` does. `grade_run` requires a valid verdict, with the golden set's current wording, for
  every graded fact of every question `judge` would judge, and the same answer text, word for word, as
  the graded one. It reports every entry that is missing, ungraded, out of date, or for a question
  the run didn't answer, prints no report and exits 1. Otherwise it prints the same table and totals
  as `judge`, saying whether the run is the graded one or another with the same answers, and exits
  0.

### Comparing embedding models on the golden set

```mermaid
flowchart TD
    A["compare_embeddings.main"] --> B["resolve_data_dir, load_golden_set, check_labels"]
    B --> S["obsolete_rfcs, when status-aware ranking is on"]
    S --> C["load_query_config for Ollama, read_chunks, read_metadata, model_info per model"]
    C --> D["Keyword search 20 deep per question: the reference ranking"]
    D --> E["For each variant: chunk_vectors, from the cache or embedded"]
    E --> F["embed_questions one at a time, rank_chunks, fuse with keyword search"]
    F --> G["demote, score and format_section for the variant and its hybrid"]
    G --> J["For each Fusion: fuse the two variants' rankings, demote, score"]
    J --> H["format_comparison: totals, ms per question and keyword misses found"]
    H --> T["format_test: the tested candidates in order, then the information variants"]
```

`python -m scripts.compare_embeddings` runs each entry in `VARIANTS`, or those named with
`--variant`, from the repository root. `selected_entries` adds the two variants of any fusion named.

- **A `Variant`** is an Ollama embedding model, the prefixes it puts before chunks and questions, how
  a chunk's heading is embedded (`heading`: a line, none, or the prompt's title field), and whether
  the heading has the RFC's title.
- **A `Fusion`** names two variants whose rankings it fuses.
- **The role.** Each entry has one: `current`, `tested` or `information`. The current entry is
  `embeddinggemma/title`, which embeds as the packaged `ingest.toml` does. Every other entry is
  `information`, and the table has no `tested` entry until a change names candidates to test on
  new questions.
- **Models not in the table.** A name not in the table runs that model with no prefixes, for
  information.

The script needs a built index and Ollama with the models, at the address in `query.toml` from
`RFC_QA_CONFIG_DIR` or the packaged defaults, and never changes the index.

- `model_info` gets each model's digest, size and context length from `/api/tags` and `/api/show`,
  and asks for at most `MAX_CONTEXT` (8192) tokens.
- `chunk_vectors` reuses a variant's vectors from `eval-runs/embeddings/<variant>.vectors` in the
  data directory when the model, its digest, the chunk prefix, the heading setting, the RFC title
  setting and the index's SHA-256 all match. Otherwise `longest_chunk_tokens` embeds the `PROBED_CHUNKS` (32) chunks with the
  most estimated tokens one at a time, `embed_all` embeds every chunk in batches of `BATCH_SIZE`
  (32), and `write_cache` keeps the result.
- `embed_questions` embeds each question alone after one untimed call that loads the model, and
  returns the mean milliseconds per question.
- `rank_chunks` ranks every chunk by cosine similarity to each question, 20 deep, ties broken by
  chunk ID. `fuse` combines a variant's ranking with keyword search, or a fusion's two variants, by
  reciprocal rank fusion with `FUSION_K` (60), over each list's first 20.
- With status-aware ranking on (`--status-aware`, by default `retriever.STATUS_AWARE`), `demote`
  applies `retriever.demote_obsolete` with `named_rfcs` to every ranking after any fusion, keyword
  search included, and each name gets `retriever.STATUS_SUFFIX`.
- Every ranking is scored with `score_question` and `summarize` from `scripts.score_retrieval`.
  `format_comparison` adds, for each, the milliseconds per question and how many of the questions
  keyword search misses in its first 20 it finds in its first 20 and its first `NEAR_TOP` (5).
- `format_test` compares each other entry with the current one. For each, `gains_and_losses` counts
  the questions gained and lost in the first `NEAR_TOP` (5), and `sign_test_p` gives the one-sided
  exact sign-test p-value.
  - `fixed_sequence` tests the tested entries in table order, each at `ALPHA` (0.05), stopping at the
    first failure.
  - `guardrails` marks a pass review needed for a lower MRR or a higher trap rate.
  - The information entries get their counts and p-values with no decision.

It exits 0 once every entry is scored, and 1 when the labels, the index, Ollama or a model stop it.
It does not use `rfc_qa.embedding`: its own Ollama calls and fusion are kept as they were when it
chose the model, so a rerun measures the same thing. From `retriever` it takes only status-aware
ranking, so that its rankings match the ones queries get.

### Comparing answer models

```mermaid
flowchart TD
    A["compare_answer_models.main"] --> B["load_golden_set, file_sha256 of the golden set"]
    B --> C["read_entry for each --candidate and --reference: the judged file and the run it names"]
    C --> D["check_same_judging, one label per run, read_prices: a price for every candidate"]
    D --> E["cost_per_question, leaders, decide: a sign_test of each leader against each other candidate"]
    E --> F{"Basis"}
    F -- "cost" --> G["Report the cheapest of the pool, exit 0"]
    F -- "quality, no --hand-grades" --> H["format_hand_check: the sheet commands, exit 0"]
    F -- "quality, --hand-grades" --> I["apply_hand_grades, ungraded_deciding"]
    I --> J["decide again with the winner as leader: confirmed or not, exit 0"]
```

`python -m scripts.compare_answer_models` chooses among judged runs of the candidate answer models,
by the rule fixed before their runs, from the repository root.

- It needs two or more `--candidate` judged files. `read_entry` reads each judged file and the run
  file its first line names, through `stored_path`, and refuses a run whose SHA-256 isn't the one the
  judged file records. A `--reference` run is read the same way and reported beside the candidates,
  but is never the leader or the winner.
- `check_same_judging` refuses runs judged by different judges, or on a golden set other than the
  one given. Two runs with the same answer model label are refused, and so is a candidate with no
  price in the `--prices` file, which has a `[models."MODEL"]` table per model ID with
  `input_per_million`, `output_per_million`, `page` and `date`. `cost_per_question` prices each run's
  recorded input and output tokens over the questions asked.
- `leaders` are the candidates with the most facts stated over the answerable questions. `decide`
  runs `sign_test` of each leader against each other candidate: the answerable questions where the
  leader states more facts and fewer, leaving out a question with a judge error in either run. A
  leader beats the other at `candidate_test.two_sided_sign_test_p` of at most `ALPHA` (0.05), and
  wins on quality if it beats every other candidate. Otherwise the cheapest per question wins,
  among the leader and the candidates it doesn't beat.
- A quality win needs the owner's hand check. Without `--hand-grades`, `format_hand_check` prints
  the `judge_answers sheet` command for each run whose deciding questions need hand grades, from
  `hand_check_sheets`. With them, `apply_hand_grades` replaces the judge's verdicts with each sheet's
  grades, for the run the sheet grades, `ungraded_deciding` refuses a deciding answer the sheets
  don't cover, and `decide` runs again with the winner as the leader, to say whether the hand grades
  confirm the win.

It exits 0 after a decision or the request for the hand check, and 1 when the runs can't be
compared, a candidate has no price or a deciding answer is ungraded.

### Comparing baselines

```mermaid
flowchart TD
    A["compare_baselines.main"] --> B["load: read_judged_run for each JUDGED, and the run it names"]
    B --> C["read_sheet and sheet_grades for each --hand-check, matched by judged_sha256; hand_check"]
    C --> D["read_sheet, read_run for --previous-grades; read_retrieval for both outputs"]
    D --> E["report: golden_of each run with git show; the judged files' golden_sha256 must match"]
    E --> F["check_ranks: every run's ranks are its retrieval output's"]
    F --> G["measures on whole: each run, runs_table with the medians, from the judge and hand-checked"]
    G --> H["common_part of the two golden sets, measures of each side, medians beside the previous"]
    H --> I{"Every contradicted verdict graded?"}
    I -- "yes" --> J["exit 0"]
    I -- "no" --> K["Name each, no hand-checked figures, exit 1"]
```

`python -m scripts.compare_baselines` works out a baseline's figures from committed files only, from
the repository root, and makes no model call.

- `read_judged_run` reads each judged file with `judge_answers.read_judged`, and its run from the
  judged file's folder, by the base name it records, with `read_run`, which refuses a run whose
  SHA-256 isn't the recorded one. Two judged files of one run are refused.
- Each `--hand-check` sheet is matched to its judged file by `judged_sha256`, and must be for that
  judged file's run. `hand_check` replaces each `contradicted` verdict with the sheet's grade, by
  question ID and fact wording, and lists the changed and the ungraded ones.
- `golden_of` reads each run's golden set with `git show <commit>:<path>` in `REPOSITORY`, from the
  commit and path its first line records, refusing a path outside the repository. Every judged
  file's `golden_sha256` must be that golden set's, and every run's golden set the same.
- `check_ranks` stops when a run's `retrieval_rank` for a question isn't its retrieval output's,
  for every current run and for the previous one.
- `measures` gives a run's figures on a `Scope`: hit@1, hit@5 and MRR from `retrieval_rank`; trap
  rate and stale exposure from the retrieval output's `trap` and `exposed` columns; the citation and
  abstention counts from the run's outcomes; and, with verdicts, each answerable question's outcome
  from `question_outcome` over its scope's facts, `not attempted` when `is_judged` is false, with
  the fact and gap fact verdict counts. Each kind's figures follow on the whole set.
- `common_part` keeps the questions whose `question`, `kind`, `expected` and `obsolete` match in both
  golden sets, and their facts whose wording matches, and lists every question and fact left out.
  Both sides are measured on it, so each outcome is worked out again from the facts left.
- `report` prints each run's header, the whole set's `runs_table` from the judge and hand-checked,
  the verdicts changed, each run's answer and judge tokens, and the comparison: the previous
  baseline's figures from its hand grades beside the medians.

It exits 0 with every figure, and 1 when a contradicted verdict has no hand grade, after the judge's
figures, or when the files can't give the figures.

### Comparing chunk sizes

```mermaid
flowchart TD
    A["compare_chunk_sizes.main"] --> B["read_index for each DIR, ordered by SIZES"]
    B --> C["check_indexes: only the chunk size differs, each size once, the current size there"]
    C --> D["load_golden_set, check_labels against each index"]
    D --> E["load_query_config for the embedding service"]
    E --> F["score_index for each: retrieve 20 deep as a query does, score_question, distinct_sections"]
    F --> G["format_header, format_totals, format_ranks"]
    G --> H["format_test: the tested sizes in SIZES order against the current one, choose"]
```

`python -m scripts.compare_chunk_sizes DIR [DIR ...]` compares indexes built by `rfc-ingest` with
different `max_chunk_chars`, one data directory each, from the repository root. It needs Ollama with
the indexes' embedding model, and never changes an index.

- `read_index` reads each index's recorded `max_chunk_chars`, chunks, metadata and obsolete RFCs.
  The size names the index and gives its role from `SIZES`, and a size not in `SIZES` is for
  information.
- `check_indexes` refuses indexes that differ in any `SHARED_SETTINGS` value, their RFCs or their
  obsolete RFCs, a size given twice, and a set without the current size. Every index must pass
  `check_labels`.
- `score_index` retrieves each answerable question with `retriever.retrieve`, `SEARCH_DEPTH` (20)
  deep, by the default method with status-aware ranking, as a query retrieves, and scores it with
  `score_question`. It also counts the distinct sections in the first `NEAR_TOP` (5) and times each
  question.
- `format_test` runs `candidate_test.format_test`: the tested sizes, in `SIZES` order, each against
  the current size with the one-sided exact sign test on questions found in the first 5, in a fixed
  sequence at `ALPHA`, with the review triggers. When a size passes, `choose` names the passing size
  with the higher hit@5, and the first in `SIZES` among equals.

It exits 0 once every index is scored, and 1 when the indexes, the labels or Ollama stop it.

### Counting tokens

`python -m scripts.count_tokens` measures the characters-per-token ratios the configuration uses,
from the repository root. It needs a built index and Ollama with both models, and never changes the
index.

1. It reads the index's metadata and chunks, and `query.toml` for Ollama's address and the Ollama
   answer model in `[llm.ollama]`, whichever `llm.provider` names, since Claude's tokenizer can't be
   reached through Ollama. `model_info` checks both models, and an embedding model whose digest
   isn't the one the index records stops the count.
2. Each chunk is counted twice, one Ollama call per text, because Ollama counts a whole call. The
   embedding model counts `embedding.document_text` with the index's document prefix and heading
   setting, through `/api/embed`. The answer model counts `answer_generator.passage_text` after the
   separator between passages, less the separator's own tokens, with `generate_tokens`.
3. `count_all` counts every chunk in an order shuffled with `SHUFFLE_SEED`, and `recount` counts the
   `RECOUNTED` (10) longest again. A count that differs stops the run with no ratio.
4. For each model it prints the chunk with the most tokens, its length, and `ratio`: the index's
   `max_chunk_chars` divided by that count, rounded down to two decimal places, the largest
   characters-per-token ratio at which every chunk fits.

It exits 0 once both models have counted every chunk, and 1 when the index, the configuration or
Ollama stop it.

### Showing progress with `-v`

Each command's `main` calls `add_verbose_argument` and then `configure_logging(args.verbose)` from
`rfc_qa.cli`. With no `-v`, nothing is configured, so the output is only the result. With `-v`, one
`StreamHandler` on standard error is attached to the `rfc_qa` logger at `INFO`, and with `-vv` at
`DEBUG`, in the format `%(levelname)s %(name)s: %(message)s`. A later call replaces the handler
instead of adding another. The root logger isn't touched. `rfc_qa/__init__.py` attaches a
`NullHandler` to `rfc_qa`, so a program that doesn't configure logging sees nothing.

Each module logs to `logging.getLogger(__name__)`:

- `INFO`: the manifest size, the embedding model and its digest, each download, the chunk totals,
  the number of obsolete RFCs, each batch of chunks embedded, the index write, the retrieval count
  and time, and whether the model answered and how many passages it cited.
- `DEBUG`: the chosen configuration and data directories, the query configuration and index paths,
  an RFC already stored, the bytes stored, each RFC's section and chunk counts, each embedding call,
  each search, a keyword search with its text's length and never the text, the context budget, the
  model request and the model's token counts and durations.
- `rfc_qa.memory_answer` logs the model it asks at `DEBUG`, and at `INFO` how long an answer without
  the RFCs took and whether it was cut off. `rfc_qa.api.app` logs each `/ready` check that fails,
  and checks that run past the deadline, at `WARNING`.

The evaluation scripts take `-v` the same way, and log to `rfc_qa.score_retrieval`,
`rfc_qa.score_answers`, `rfc_qa.judge_answers`, `rfc_qa.hosted_judge`, `rfc_qa.answer_models`,
`rfc_qa.compare_embeddings`, `rfc_qa.compare_chunk_sizes` and `rfc_qa.count_tokens`, so the same
handler shows them. `compare_answer_models` and `compare_baselines` log nothing. With `-v`, retrieval scoring shows each
question's top 5 results, and a hosted judge or answer candidate logs each retry. The vendor SDKs'
own loggers aren't under `rfc_qa`, so `-v` doesn't show them.

`rfc-serve` calls `configure_logging` the same way, then `show_request_log` from
`rfc_qa.api.command`, which gives the request log's logger, `rfc_qa.api.requests`, its own handler on
standard error at `INFO`, in the format `%(message)s`, and stops it passing records to `rfc_qa`'s.
The request log is therefore written whatever `-v` says, and only once with it. uvicorn's own
startup and error messages are on its own loggers, and its access log is turned off. Without
`--log-questions` none of this output holds a question's text, at any `-v`, except what a provider's
error paraphrases or quotes in part.

### Building and running the image

```mermaid
flowchart TD
    ADD["ADD --checksum: Ollama's archive, the four weight files"] --> OL["stage ollama: bin/ollama and the top of lib/ollama"]
    ADD --> W["stage weights: the store, with the committed manifest checked by sha256sum"]
    WH["stage wheel: setuptools 84.2.1, pip wheel --no-deps"] --> B["stage base: pip install -r requirements.txt, the wheel --no-deps, pip check"]
    OL --> B
    LIC["stage licences: docker/licenses, the gzipped notices expanded"] --> IMG
    W --> B
    B --> FX["CI: docker/fixture-index.sh in base, --network none: rfc-ingest of 4 fixtures"]
    IDX["--build-context index=DIR"] --> CK["stage checked-index: check_image_index.py check, check_rfcs"]
    RF["--build-context rfcs=DIR"] --> CK
    LST["stage index-list: docker/index.sha256 and rfcs.sha256, or --build-context index-list=DIR"] --> CK
    B --> CK
    PG["stage page: npm ci, npm run build"] --> IMG["image: page, index, RFCs, list of the places served, supervisor, licences, user 10001"]
    CK --> IMG
    IMG --> RUN["docker run: Supervisor.run"]
    RUN --> R1["index_embedding of /srv/rfc-qa/data/index.db"]
    R1 --> R2["start_ollama: cpu_limit, thread_count, ollama_environment, OllamaLog"]
    R2 --> R3["load_model: model_digest until ready, compare, embed once"]
    R3 --> R4["start_server: rfc-serve --host 0.0.0.0 --web-dir --data-dir --memory-answers 0 --no-docs, and the three guards with RFC_QA_PUBLIC=1"]
    R4 --> R5["serve: reap, until a signal or a child ends"]
    R5 -- "SIGTERM or SIGINT" --> R6["stop the server, up to 35 s, then Ollama; exit 0 unless killed"]
    R5 -- "a child ended by itself" --> R7["stop the other, print Ollama's tail if it was Ollama; exit 1"]
```

The `Dockerfile` has these stages. The image is `linux/amd64` only, as Ollama's archive is: `base`
fails unless `TARGETOS/TARGETARCH` is `linux/amd64`, and `page` runs on `$BUILDPLATFORM`, since its
output runs anywhere:

1. `ollama` fetches Ollama v0.40.12's archive with `ADD --checksum` and extracts, with Python's
   `tarfile`, only `bin/ollama` and the files at the top of `lib/ollama`: the CPU libraries and the
   licence files, without the CUDA and Vulkan folders or `libgomp`. It fails if a file it keeps
   names `libgomp`.
2. `weights` fetches the model, licence, parameters and configuration files from Ollama's registry
   by SHA-256, adds `docker/embeddinggemma-manifest.json` as the manifest's blob and checks its
   SHA-256, the digest the index records, then lays out the store: the blobs read-only, an empty
   `manifests/`, and `manifests-v2/ollama.com/library/embeddinggemma/latest` linked to the manifest.
3. `wheel` builds the package's wheel with setuptools at an exact version.
4. `base` installs the lock, the wheel without dependencies and `pip check`, then copies in Ollama
   at `/usr/local` and the store at `OLLAMA_MODELS`, `/usr/local/share/ollama/models`. CI runs
   `docker/fixture-index.sh` in it with no network: it starts Ollama, saves the four fixtures as
   downloaded RFCs, runs `rfc-ingest` with a corpus of those four, and writes `index.db` with an
   `index.sha256` listing it, and the four fixtures as `rfcs/rfcN.txt` with an `rfcs.sha256`
   listing them.
5. `page` runs `npm ci` and `npm run build` in `node:26-slim`.
6. `index` is empty unless `--build-context index=DIR` replaces it, `rfcs` is empty unless
   `--build-context rfcs=DIR` does, and `index-list` holds `docker/index.sha256` and
   `docker/rfcs.sha256` unless `--build-context index-list=DIR` does.
7. `checked-index` runs `check_image_index.py` on the index, the RFC files and both lists, mounted,
   with the manifest's SHA-256, and makes the index and the RFC files readable to all.
8. `licences` copies `docker/licenses/`, expands its gzip files, which are the Rust standard
   library's notices, and makes it all readable.
9. The last stage is `base` with the page at `/srv/rfc-qa/web`, the index at
   `/srv/rfc-qa/data/index.db`, the RFC files with `docker/rfcs/README.md` at
   `/usr/share/doc/rfc-qa/rfcs/`, `docker/countries/served-ranges.txt.gz` and its `README.md`
   read-only at `/srv/rfc-qa/countries/`, the supervisor at `/usr/local/lib/rfc-qa/`, `licences`' files at
   `/usr/share/licenses/rfc-qa/`, and the user `rfc`, UID 10001, which runs it. Its entry point is
   `python3 /usr/local/lib/rfc-qa/container_entrypoint.py`.

When the container runs, `main` reads `RFC_QA_PUBLIC` with `is_public`: `1` adds `--behind-proxy`,
`--region-list /srv/rfc-qa/countries/served-ranges.txt.gz` and `--visitor-limits` to
`server_command`, unset, empty or `0` adds none, and any other value exits 2 before anything starts.
Then `supervise` builds a `Supervisor`, whose `run` installs handlers for
SIGTERM and SIGINT and makes the process a subreaper when it isn't PID 1, then:

1. Reads the index's `IndexEmbedding` with `index_embedding`, and exits 1 if it can't.
2. `start_ollama` reads the CPU limit with `cpu_limit`, the fewer of `os.sched_getaffinity`'s CPUs
   and `cgroup_quota` rounded up, and `thread_count` keeps it only when it's below
   `os.cpu_count()`. It starts `ollama serve` with `ollama_environment`: `PATH`, `HOME`, `LANG`,
   `LC_ALL`, `TZ` and `OLLAMA_MODELS` from the container, then `OLLAMA_HOST=127.0.0.1:11434`,
   `OLLAMA_KEEP_ALIVE=-1`, `OLLAMA_NO_CLOUD=1`, `OLLAMA_NOPRUNE=1` and, with a limit,
   `LLAMA_ARG_THREADS`. Its standard output is discarded, and an `OllamaLog` reads its standard
   error, passing on the lines `keeps_line` keeps and remembering the last 20.
3. `load_model` calls `embedding.model_digest` until Ollama answers, within 60 seconds, fails unless
   the digest is the index's, then embeds one question with the index's prefix and `max_tokens`
   through `embedding.embed`.
4. `start_server` starts `server_command()` with the container's environment and
   `OLLAMA_BASE_URL=http://127.0.0.1:11434`.
5. `serve` reaps every child each 0.1 seconds. On a signal it sends the server SIGTERM, waits up to
   35 seconds, kills it if it's still running, then stops Ollama, and exits 0 when the server
   ended by itself with 0 or -15. When a child ends by itself it stops the other and exits 1,
   printing `OllamaLog.tail` when it was Ollama. A signal during steps 1 to 4 raises
   `StopRequested`, which stops what has started and exits 0. A failure there exits 1 with Ollama's
   last lines.

The browser test has an image of its own. `docker/browser/Dockerfile` starts from Microsoft's
Playwright image for Python v1.66.0, pinned by digest, which brings Chromium and its libraries but
not the driver. It installs `docker/browser/requirements.txt`, playwright 1.66.0 and greenlet locked
by hash from `docker/browser/requirements.in`, with `pip install --require-hashes`, and runs as
`pwuser`. The `browser_image` fixture in `tests/test_image.py` builds it as `rfc-qa-browser:test`,
and nothing pushes it.

### Checking a pull request

```mermaid
flowchart LR
    PR["Pull request to main"] --> T["ci.yml job test"]
    PR --> Q["ci.yml job quality"]
    PR --> S["ci.yml job secrets"]
    PR --> WQ["ci.yml job web-quality"]
    PR --> WT["ci.yml job web-test"]
    PR --> IM["ci.yml job image"]
    IM --> IM1["docker build --target base, then docker/fixture-index.sh in it with --network none"]
    IM1 --> IM2["docker build with --build-context index, rfcs and index-list: the fixture index, its RFCs and their lists"]
    IM2 --> IM3["RFC_QA_IMAGE=rfc-qa:fixture pytest tests/test_image.py -rs"]
    IM3 --> IM4["browser_image: docker build docker/browser/, then browser_visit.py in Chromium on the test network"]
    WQ --> WQ1["Node from web/.nvmrc, npm ci, lint, format:check, typecheck"]
    WQ1 --> WQ2["npm run check:api: gen:api, then git diff --exit-code src/api/schema.d.ts"]
    WT --> WT1["Node from web/.nvmrc, npm ci, npm test, npm run build"]
    PR --> A["archive-check.yml job archive-check"]
    T --> T1["Python 3.12 and 3.14, pip install -r requirements-dev.txt, RFC_QA_INSTALL_TESTS=1 pytest"]
    Q --> Q1["pre-commit run --all-files, with SKIP=gitleaks"]
    S --> S1["Read the gitleaks rev from .pre-commit-config.yaml, download, check sha256"]
    S1 --> S2["gitleaks git over the new commits"]
    A --> A1["git diff base...head for active OpenSpec change files"]
    A1 --> A2{"Any, without merge-before-archive label?"}
    A2 -- yes --> F["Fail"]
    A2 -- no --> P["Pass"]
```

- `.github/workflows/ci.yml` runs on pull requests to `main` and on pushes to `main`, with six jobs:
  - `test` runs once on Python 3.12 and once on 3.14, the oldest and newest supported, as the
    checks `test (3.12)` and `test (3.14)`, neither cancelling the other. Each installs
    `requirements-dev.txt`, which includes an editable install of the package and takes every
    runtime package, including those from the `api` extra, at its exact version from the lock,
    `requirements.txt`, and runs `pytest` with `RFC_QA_INSTALL_TESTS=1`. `tests/test_packaging.py`
    fails when the lock lacks a runtime package, gives one inexactly or outside `pyproject.toml`'s
    range, or differs from what's installed. Tests marked `integration` and
    `ollama` in `pytest.ini` need `RFC_DOWNLOADER_NETWORK_TESTS=1` and `OLLAMA_TESTS=1`, which CI
    doesn't set. The `install` test builds a wheel and installs it in a fresh environment, then
    installs the `api` extra and runs `rfc-serve` there, its dependencies resolved from the wheel's
    declared ranges, not the lock. The
    tests in `tests/scripts/` import the scripts through `pytest.ini`'s `pythonpath = .`, and
    check `eval/golden.toml`'s structure and RFC numbers without an index, so CI checks the golden
    set but scores nothing. `tests/scripts/test_export_openapi.py` fails when `web/openapi.json`
    differs from the schema `create_app(memory_answers=1)` publishes, or when the default schema
    isn't that copy without the route for answers without the RFCs and its bodies.
  - `quality` runs `pre-commit run --all-files`, skipping the gitleaks hook. The hooks in
    `.pre-commit-config.yaml` are `ruff check`, `ruff format --check` and `mypy` on the whole
    project, run from the project's environment, and `gitleaks` on staged changes.
  - `secrets` checks out the full history, reads the gitleaks `rev` from `.pre-commit-config.yaml`,
    downloads that release's `linux_x64` archive, checks it against the release's checksums file,
    and runs `gitleaks git --redact` over the pull request's commits, or over the pushed range.
  - `web-quality` and `web-test` run in `web/`, with `actions/setup-node` reading `web/.nvmrc` and
    npm's cache keyed on `web/package-lock.json`, and each starts with `npm ci`, which fails when
    `package.json` and the lockfile disagree. `web-quality` runs `npm run lint` (warnings fail),
    `npm run format:check` and `npm run typecheck`, then `npm run check:api`, which runs `gen:api`
    and fails if `web/src/api/schema.d.ts` changed. `web-test` runs `npm test` and `npm run build`. Neither needs
    a server or a model, and both run on every pull request, since a required check that didn't run
    would stay pending. The page's checks aren't in the pre-commit configuration.
  - `image` installs `requirements-dev.txt`, builds the `base` stage, makes an index of the four
    fixtures in it with `docker/fixture-index.sh` and no network, builds the image with that index,
    the fixtures as its RFCs and their own lists, and runs `tests/test_image.py` with `RFC_QA_IMAGE` set and `-rs`, so a
    skipped test shows. The tests run the image on an internal Docker network beside
    `tests/fake_anthropic.py`, an HTTP stand-in for the Messages API, and a client container, both on
    the image's own Python, with no published port. They check answering with no internet, the model
    kept loaded, the filtered log, the user, the key's reach, port 11434 refused from outside, the
    thread count when pinned to one or two cores and under a quota, stopping during startup and
    during a question, either process dying, another digest, and the image's files and licences.
    They also check that there's no `libgomp`, that each compiled-in notice is there at its recorded
    hash, and that the Go modules, Rust crates and toolchains, and the parts the header review read
    are the recorded ones.
    One test is a visitor: it runs `tests/browser_visit.py` in the browser image on the same
    network. The script opens the page in headless Chromium, types the fixture question, presses
    Ask, and prints a JSON report of the answer, its source links, console errors and requests to
    other origins. The test asserts on that report, and force-removes the browser's container
    afterwards, even after a timeout.
    The job uses no credentials, and keeps the image, the weights and the index on the runner.
- `.github/workflows/archive-check.yml` runs the `archive-check` job on pull requests to `main`,
  including label changes. It fails when the pull request adds or modifies files under
  `openspec/changes/` outside `openspec/changes/archive/`, unless the pull request has the
  `merge-before-archive` label.

Both workflows set `permissions: contents: read`.

### Deploying a release

```mermaid
flowchart TD
    TAG["push of a v* tag"] --> ENV["deploy.yml job deploy, environment release: the owner approves"]
    ENV --> MAIN{"tag's commit on origin/main?"}
    MAIN -- no --> FAIL["Fail"]
    MAIN -- yes --> AUTH["google-github-actions/auth: federation to rfc-qa-deploy"]
    AUTH --> SHUT{"rfc-qa exists with ingress not all?"}
    SHUT -- yes --> FAIL
    SHUT -- no --> DL["gcloud storage cp: index.db and the RFC files from the inputs' bucket"]
    DL --> BUILD["docker build --provenance=false with --build-context index and rfcs"]
    BUILD --> PUSH["docker push, then the digest"]
    PUSH --> SMOKE["gcloud run deploy rfc-qa-smoke by digest, RFC_QA_PUBLIC=0, smoke key"]
    SMOKE --> CS["check_deploy.py smoke, with an ID token for rfc-qa-smoke"]
    CS --> PUB["gcloud run deploy rfc-qa by digest, RFC_QA_PUBLIC=1, public key, --no-traffic --tag=candidate"]
    PUB --> CG["check_deploy.py guards at the candidate's URL, with an ID token for rfc-qa"]
    CG --> MOVE["update-traffic: the revision 100%, then remove the tag"]
    MOVE --> PRUNE["prune_images.py: delete all but the newest 3, none in use"]
    CS -- fails --> FAIL
    CG -- fails --> UNTAG["remove the candidate's tag"] --> FAIL
```

- `.github/workflows/deploy.yml` runs on a push of a `v*` tag, in one job bound to the `release`
  environment, which needs the owner's approval and admits only `v*` tags; a tag ruleset lets only
  the owner create, move or delete one. Its permissions are `contents: read` and `id-token: write`,
  each action is pinned by commit SHA, and the `deploy` concurrency group never runs two at once.
  Steps run in bash with `-e` and `pipefail`.
- The project's and the bucket's names, the project number, the federation provider and the
  deploy account come from the environment's secrets, so GitHub masks them, and the services'
  addresses are masked with `::add-mask::` once read. `gcloud` commands that print an address run
  with `--no-user-output-enabled`.
- Federation trades the run's GitHub token for one of `rfc-qa-deploy`, which the provider allows
  only for the repository's ID, the `release` environment and a tag. A further `auth` step gets an
  ID token for each service, with that service's URL as its audience and the account's email as a
  claim; `check_deploy.py` sends it
  as `RFC_QA_ID_TOKEN`.
- The deploy stops before building when `rfc-qa` exists and its ingress isn't `all`, and passes no
  `--allow-unauthenticated`, `--no-allow-unauthenticated` or `--ingress`, so a deploy never undoes a
  shutdown or changes who may invoke a service.
- When the deploy creates `rfc-qa`, which Cloud Run can't do with no traffic, its first revision
  takes the traffic, is checked at the service's URL, and a failed check says the service holds an
  unchecked revision.
- `scripts/check_deploy.py BASE_URL CHECK` uses only the standard library and prints one line per
  check, never an answer, an address or a URL. `smoke` checks `/ready` with every guard off and one
  cited answer. `guards` checks `/ready` with every guard on, and that a forged leading entry of the
  opposite kind, `UNPLACEABLE` after an answer or the committed list's first address after a
  refusal, gets the same status as the plain question, both in one `X-Forwarded-For` header and in
  each of two. `limits`,
  which the owner runs through the proxy, asks `QUESTION` six times and expects the sixth to get 429
  `RATE_LIMITED` with `Retry-After`.
- `scripts/prune_images.py` reads `gcloud artifacts docker images list --format=json` and the
  digests that the services' revisions with traffic run, and prints the digests to delete, oldest
  first: all but `KEEP`, 3, newest by `createTime`, never one in use.
- `tests/test_deploy_workflow.py` reads the workflow's text and fails when an action isn't pinned, a
  trigger or permission is added, the job leaves `release`, a deploy passes an access flag, the
  shutdown check comes after the download, or an identifier is written in the file.

## Public interfaces

### Query API (`rfc_qa.query`)

`query(user_query, *, config_dir=None, data_dir=None, answer_model=None) -> QueryResponse` answers
one question. `config_dir` and `data_dir` are optional path strings. `answer_model`, an
`AnswerModel` from `rfc_qa.generation.answer_generator`, is for programs that evaluate another model:
it answers in place of the configured model, with the same retrieval, prompt, answer schema,
citation check and error codes, and needs no `ANTHROPIC_API_KEY`. The question is still embedded
through Ollama, and the command line doesn't offer it. Expected failures are returned in the response, not raised. A `user_query` that isn't a `str` raises `TypeError`. It reads `query.toml`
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
`section_number: str`, `section_title: str`, `url: str`, `obsolete: bool`. All seven are required.
`url` is `citation_url(rfc_number, section_number)`. `obsolete` is whether the index records another
corpus RFC that obsoletes this one.

`Timings` (frozen dataclass): `total_ms: int`, then `retrieval_ms`, `model_load_ms`,
`generation_ms`, `prompt_tokens` and `answer_tokens`, all `int | None` and `None` when that stage
didn't run, and `cold_start: bool`. `generation_ms` is Ollama's prompt evaluation plus generation
time, or the time a supplied answer model reports.

`QueryErrorCode` (`IntEnum`). Its docstring says values may be renumbered until the first release,
and that after it a removed value is retired and not reused.

| Member | Value | Returned when |
|---|---|---|
| `INVALID_QUERY` | 1 | The query has no non-whitespace character |
| `INDEX_UNAVAILABLE` | 2 | The index is missing or can't be read, doesn't record a usable `max_chunk_chars`, has no vectors or no record of obsolete RFCs, or was embedded with a model digest or dimensions that Ollama's model no longer has |
| `MODEL_UNAVAILABLE` | 3 | Ollama can't be reached, times out, lacks the answer or embedding model, can't embed the question, or returns an HTTP error; or Anthropic rejects the key, doesn't have the model, refuses the request, is still busy or unreachable after the SDK's two retries, or asks for a wait of more than 8 seconds |
| `MODEL_INVALID_RESPONSE` | 4 | The model's output isn't usable JSON, or Ollama's prompt reached `num_ctx`, or Anthropic's answer was cut off at `llm.max_answer_tokens`, declined (`refusal`) or had no text |
| `CONFIG_INVALID` | 5 | The configuration directory is missing, `query.toml` is unreadable or invalid, the prompt budget doesn't fit the active provider's limit, or the provider is `anthropic` and `ANTHROPIC_API_KEY` isn't set |

`NOT_FOUND_ANSWER`, defined in `rfc_qa.generation.answer_generator`, is the text "The indexed RFCs
don't answer this question."

### Answers without the RFCs (`rfc_qa.memory_answer`)

`answer_without_rfcs(question, *, config_dir=None, model=None) -> MemoryAnswer` sends `question`
alone, as given, to the configured model, for information. It chooses and reads `query.toml` as
`query()` does, never reads the index, and with Anthropic each call is paid. `model`, a
`MemoryModel`, answers in place of the configured model. Expected failures are returned with a
`QueryErrorCode`, all but `INDEX_UNAVAILABLE`; a `question` that isn't a `str` raises `TypeError`.

`MemoryAnswer` (frozen dataclass): `success: bool`, `answer: str | None`, `cut_off: bool`, true when
the text was stopped at `llm.max_answer_tokens`, `timings: Timings | None`, with `retrieval_ms`
`None`, `error_string: str | None` and `error_code: QueryErrorCode | None`.

### HTTP API (`rfc_qa.api`)

`rfc-serve` serves these routes. Every body is JSON, and `/openapi.json` publishes their schema.

| Route | Answers |
|---|---|
| `POST /api/query` | Body `{"question": <string>}`. 200 with an answer body, including a declined question, or an error body with the status for its code |
| `POST /api/query/{id}/without-rfcs` | Only when `--memory-answers` is above 0, and otherwise `NOT_FOUND` and absent from the schema. A found answer gives its path in `without_rfcs_url`. No body. 200 with a `MemoryAnswerBody` for the question of the found answer with that ID, or a `MemoryErrorBody` |
| `GET /api/corpus` | No body. 200 with a `CorpusBody` of the RFCs in the index, read on each request, or an error body: `INDEX_UNAVAILABLE` when the index can't be read, `TIMED_OUT` past the question deadline, `INTERNAL_ERROR` for a bug. Takes no question slot and calls no model |
| `GET /health` | 200 with `{"status": "ok"}` while the process is up; checks nothing else |
| `GET /ready` | 200 when a question could be answered now, otherwise 503, with `{"ready": <bool>, "checks": {...}, "guards": {"behind_proxy": <bool>, "region_check": <bool>, "visitor_limits": <bool>}}`, the guards not changing `ready`; never calls a paid provider, and answers within the question deadline |
| `GET /openapi.json` | The OpenAPI schema, served with or without the pages below |
| `GET /docs`, `GET /redoc` | FastAPI's two pages that show the schema, unless `--no-docs`, and then 404 |
| `GET /` and other paths outside `/api` | Only with `--web-dir`: the built page's `index.html` at `/` and each other file at its path, with `Content-Security-Policy: CONTENT_SECURITY_POLICY` and `X-Content-Type-Options: nosniff`, and `Cache-Control: no-cache` on `index.html`; a path with no file, or one leading outside the directory, gets FastAPI's 404. Never replaces a route above |

The answer body, `AnswerBody`: `id`, `found`, `answer` (`NOT_FOUND_ANSWER` when not found),
`citations`, a list of `CitationBody` with the seven fields of `Citation`, `timings`, a
`TimingsBody` with `total_ms`, `retrieval_ms`, `generation_ms`, `prompt_tokens` and `answer_tokens`,
each `null` when not measured, and `without_rfcs_url`, required and nullable: the path of the route
above for this answer while answers without the RFCs are on and the answer was found, and `null`
otherwise. It doesn't reflect the limit.

The error body, `ErrorBody`: `id` and `error`, with `code` and a fixed `message` for the code:

| Status | `code` | When |
|---|---|---|
| 400 | `INVALID_QUERY` | The body isn't an object with a `question` string, is over `MAX_BODY_BYTES` (16 KiB), or the question is blank or over `QUESTION_MAX_CHARS` (500) characters; checked before any model is called |
| 403 | `REGION_NOT_SERVED` | With `--region-list`, the visitor's address isn't in the list, or there is none; after `INVALID_QUERY` and before any model is called |
| 404 | `NOT_FOUND` | A path under `/api` the API doesn't have |
| 405 | `METHOD_NOT_ALLOWED` | A method the route doesn't accept, with its `Allow` header |
| 500 | `CONFIG_INVALID` | `query()` returned `CONFIG_INVALID`, including a missing `ANTHROPIC_API_KEY` |
| 500 | `INTERNAL_ERROR` | A bug: an exception `query()` or the API didn't handle |
| 502 | `MODEL_INVALID_RESPONSE` | `query()` returned `MODEL_INVALID_RESPONSE` |
| 503 | `INDEX_UNAVAILABLE`, `MODEL_UNAVAILABLE` | `query()` returned that code |
| 429 | `RATE_LIMITED` | With `--visitor-limits`, the visitor has had 5 questions counted in the last minute or 30 in the last 24 hours; `Retry-After` is the seconds until the later window has room; after `REGION_NOT_SERVED` and before `BUSY` |
| 503 | `BUSY` | Every slot is taken; sent at once with `Retry-After: 5` |
| 504 | `TIMED_OUT` | No answer within the deadline |

The schema lists both guards' codes whether or not the guards are on. The route for answers without
the RFCs has the region check, before the ID is looked up, but not the limits.

`MemoryAnswerBody`: `id`, the request's own, `query_id`, the earlier answer's, `answer`, `cut_off`
and `timings`, a `TimingsBody`. `MemoryErrorBody` has `ErrorBody`'s shape and codes, with two more:

| Status | `code` | When |
|---|---|---|
| 404 | `ANSWER_NOT_AVAILABLE` | The ID isn't a found answer of the last 15 minutes and the newest 1,000 in this server run |
| 503 | `MEMORY_LIMIT_REACHED` | A new call is needed and this server run has started as many as `--memory-answers` allows; no `Retry-After` |

Every `/api` response carries its `id` in the `X-Request-ID` header too. `/ready`'s checks are
`index` (`ok` or `unavailable`), `embedding_model` (`ok`, `unavailable`, `changed` or `unchecked`),
`answer_model` (`ok`, `unavailable`, `no_key` or `invalid_config`) and `capacity` (`ok` or `busy`);
the first three are `timed_out` when unfinished at the deadline. Paths outside `/api`
keep FastAPI's own error responses, and the page's files carry no request ID and no log line. A bug
on any path gets a log line.

The request log is one JSON object a line on the `rfc_qa.api.requests` logger, for each `/api`
request and each bug: `id`, `method` (`(other)` unless a standard one), `path` (`(unknown)` unless
one of the API's `/api` routes), `status`, `outcome` (`answered`, `declined`, `rejected`, `failed`,
`timed_out`, `busy`, `refused` or `limited`, for an answer without the RFCs also `saved`, `limited` or `refused`, and for the corpus
`listed` or `failed`), `late`, `error_code`, `error_detail` (the `error_string` of `query()` or
`answer_without_rfcs`, in which a provider's message is at most 300 characters and has `(question)`
for an exact quote of the question, or a bug's types and frames), `answer_rejected`, `question`
(null), `question_chars`, and all seven `Timings` fields. A timed-out question gets a second line
with `late` true when its thread finishes. For an answer without the RFCs `question_chars` is the
remembered question's, or null for an unknown ID, and only the request that started the call has its
figures or a late line. With `--log-questions`, `question` holds at most the question's first 500
characters, `error_detail` a bug's whole traceback, and provider messages aren't redacted; the two
placeholders for the method and path stay.

### The web page (`web/`)

A Node project, not part of the Python package. Node 26 is pinned in `web/.nvmrc`, and `engines`
requires at least 26 (`>=26`). Every package is pinned to an exact version in `web/package.json`
(`save-exact` and `engine-strict` in `web/.npmrc`), with the tree in `web/package-lock.json`. React
and react-dom are its only runtime dependencies. `package.json` is private and has no `version`: the
page is released with the package.

| Script, in `web/` | Runs |
|---|---|
| `npm run dev` | Vite on `127.0.0.1:5173`, proxying `/api` to `127.0.0.1:8000` |
| `npm run build` | `vite build` into `web/dist`, with `licenses.txt` from `build.license` |
| `npm test` | `vitest run`, with jsdom and Testing Library, and `fetch` stubbed |
| `npm run lint` | `eslint . --max-warnings 0`: `@eslint/js` recommended, typescript-eslint `recommendedTypeChecked`, `eslint-plugin-react-hooks`, and `no-restricted-syntax` banning `dangerouslySetInnerHTML` |
| `npm run format`, `npm run format:check` | Prettier at a print width of 110; `web/.prettierignore` leaves out `openapi.json` and the lockfile |
| `npm run typecheck` | `tsc -p tsconfig.json`, `strict` with `noUncheckedIndexedAccess` |
| `npm run gen:api` | `openapi-typescript` from `web/openapi.json` to `web/src/api/schema.d.ts`, then Prettier |
| `npm run check:api` | `gen:api`, then `git diff --exit-code` on `web/src/api/schema.d.ts` |
| `npm run check` | Lint, format check, type check, `check:api`, tests and build: everything the two CI jobs run |

The page talks only to its own origin: `GET /api/corpus` once as it opens, `POST /api/query`, and a
POST with no body to a found answer's `without_rfcs_url` when it is that answer's own route. It reads
the corpus's `rfcs`, each with `number`, `title`, `family`, `url` and `obsoleted_by`, an answer's
`id`, `found`,
`answer`, `citations` and `without_rfcs_url`, an answer without the RFCs' `id`, `query_id`, `answer`
and `cut_off`, and an error body's `id`, `error.code` and `error.message`.
`web/src/examples.ts` holds its four example questions, copied from `eval/golden.toml`.

`vite.config.ts` sets `build.license` to write `licenses.txt` into the build: the name, version and
licence text of each package bundled into the page, React, React DOM and scheduler today. `rfc-serve
--web-dir` serves it at `/licenses.txt` as plain text.

### The container image

Built from `Dockerfile` with Docker and BuildKit, as `docs/docker.md` describes.

| Input or output | What it is |
|---|---|
| `--build-context index=DIR` | A directory holding `index.db`, the index to build in. Required |
| `--build-context rfcs=DIR` | A directory holding `rfcN.txt` for each RFC in the index, shipped whole in `/usr/share/doc/rfc-qa/rfcs/`. Required |
| `--build-context index-list=DIR` | A directory holding `index.sha256` and `rfcs.sha256`, replacing `docker/index.sha256` and `docker/rfcs.sha256` |
| `docker/index.sha256` | The indexes an image may hold: one a line, a lowercase SHA-256, two spaces and a description, as `sha256sum` writes it; blank lines and `#` lines are ignored. It lists the index of 2026-12-16 |
| `docker/rfcs.sha256` | The RFC files an image may ship: one a line, a lowercase SHA-256, two spaces and the file's name, `rfcN.txt`, as `sha256sum` writes it. It lists the 59 RFCs of the index of 2026-12-16 |
| `docker/rfcs/README.md` | Shipped beside the RFC files: what they are, credited to the IETF, each under the notice it carries |
| `docker/embeddinggemma-manifest.json` | The weights' manifest, byte for byte, whose SHA-256 is the digest an index must record. `.gitattributes` keeps Git from changing it |
| `docker/countries/` | `served-ranges.txt.gz`, the list of the places served, the United States and Canada, built from DB-IP's IP to Country Lite database by `scripts/build_country_list.py`, and a `README.md` with the credit, the month and the commands that refresh it. Shipped read-only at `/srv/rfc-qa/countries/` |
| `docker/licenses/` | The Gemma Terms of Use, Prohibited Use Policy and Notice, the licences of Ollama and `sqlite-vec`, DB-IP's credit and CC BY 4.0 link in `dbip/NOTICE`, with their sources in its `README.md`. Also the notices of what's compiled in: CPython's, `mongo-driver`'s, the Rust ones in `rust/`, and the source-header notices one recorded review found, in `source-notices.txt`. `ollama/go-modules.txt`, `rust/crates.json` and `reviewed-parts.txt` record what they cover, and the image's tests compare them with the image |
| `docker/fixture-index.sh` | Run in `base`, mounted, to make a fixture index, its fixtures as RFC files, and their lists. Not in the image |
| `.dockerignore` | An allowlist of the files the build reads |
| Port 8000 | `rfc-serve`, on every address in the container. Ollama listens on `127.0.0.1:11434` only |
| `ANTHROPIC_API_KEY` | Given only when the container runs, and passed to the server, not to Ollama |
| `RFC_QA_PUBLIC` | `1` turns on every visitor guard; unset, empty or `0` none; any other value stops the container before anything starts |
| `OLLAMA_MODELS` | Set by the image to the store. The supervisor passes it to Ollama |

### Errors (`rfc_qa.errors`)

Every library failure that the user, the configuration or the environment causes raises a subclass
of `RfcQaError`, and `str()` of it is a message ready to show. A mistake in the calling code raises
the built-in `TypeError` or `ValueError` instead.

| Class | Raised when |
|---|---|
| `RfcQaError` | The base class; not raised directly |
| `ConfigError` | A configuration directory is missing, or a configuration file can't be read or is invalid |
| `DownloadError` | An RFC couldn't be downloaded, verified or stored |
| `IngestError` | A stored RFC can't be read, produces no chunks, or has a chunk the embedding model can't embed whole |
| `IndexUnavailableError` | The index is missing or can't be read, was built before vector search or status-aware ranking, no longer matches the embedding model Ollama has, or needs `sqlite-vec`, which this Python's `sqlite3` can't load |
| `IndexBuildError` | The index couldn't be written |
| `ModelUnavailableError` | Ollama or Anthropic couldn't produce a response, or Ollama an embedding; the message says how to fix it, such as `ollama serve`, `ollama pull <model>` or setting `ANTHROPIC_API_KEY`. `rfc_qa.embedding.EmbeddingRejectedError`, a subclass, means Ollama refused to embed a text whole |
| `ModelResponseError` | Ollama or Anthropic responded, but its output can't be used |

### Command lines

`pyproject.toml` defines four console scripts. Each also takes `-v`/`--verbose`, repeatable, to
show progress on standard error. `rfc-serve` is installed with the package, but needs the `api`
extra, `pip install 'rfc-qa[api]'`, to run.

| Command | Entry point | Arguments | Output and exit status |
|---|---|---|---|
| `rfc-ingest` | `rfc_qa.ingestion.ingest:main` | `--config-dir`; `--corpus` and `--config`, which name a manifest or ingestion configuration file instead of the one in the configuration directory; `--data-dir` | Prints RFC count, chunk count and largest chunk; exits 0, or 1 with the error on stderr, including when Ollama or the embedding model is unavailable |
| `rfc-query QUERY` | `rfc_qa.query:main` | `query`: the question; `--config-dir`; `--data-dir` | Prints the answer, `Sources:` with each link and any ` [obsolete]` mark, and any cold-start note; exits 0, including not found, or 1 with the error on stderr |
| `rfc-search QUERY` | `rfc_qa.retrieval.search_command:main` | `query`: the search text; `--method` (`vector`, `keyword` or `hybrid`, default `METHOD`); `--status-aware` or `--no-status-aware` (default `STATUS_AWARE`); `--config-dir`; `--data-dir`; `--index`, an index file instead of the one in the data directory; `--limit` (default 5) | Prints each match's chunk ID, RFC, section number and title, and an excerpt, or `No matches.`; exits 1 if the index can't be read or Ollama is unavailable for a method that embeds |
| `rfc-serve` | `rfc_qa.api:main` | `--host` (default `127.0.0.1`); `--port` (default 8000); `--timeout`, positive seconds a question waits (default 30); `--max-in-flight`, 1 to 32 (default 8); `--memory-answers`, 0 or more, the answers without the RFCs one run makes at most (default 0, off); `--web-dir DIR`, a built page's directory holding `index.html`, served at `/` (default none); `--no-docs`, to serve no `/docs` or `/redoc`; `--behind-proxy`, to take the visitor's address from the last entry of `X-Forwarded-For` (default off, the connection's); `--region-list FILE`, a list of the places served, plain or gzipped (default none); `--visitor-limits`, 5 questions a minute and 30 a day for each visitor (default off); `--log-questions`, for local use, to log questions' text (default off); `--config-dir`; `--data-dir` | Writes the bound on a question's slot and which visitor guards are on, then serves until stopped, writing the request log to stderr; exits 0 when stopped, 1 with the error on stderr when the extra is missing or the configuration can't be loaded, or 2 for a flag out of range, a `--web-dir` without a page or a `--region-list` that can't be read. `python -m rfc_qa.api` does the same |
| `python scripts/score_retrieval.py` | `main` | `--data-dir`; `--config-dir`; `--golden` (default `eval/golden.toml`); `--method`; `--fusion-k` and `--vector-weight`, only with `hybrid`; `--status-aware` or `--no-status-aware` | Prints the method's name, a row per question with its rank, trap result and, for traps, exposure, then hit@1, hit@5, MRR, stale exposure, trap rate and hits by kind; exits 0 once scored, 1 for a problem with the golden set, its labels, the index or Ollama, or 2 for fusion settings without `hybrid` |
| `python -m scripts.score_answers` | `main` | `--data-dir`; `--config-dir`; `--golden`; `--output`, the run file, by default `eval-runs/answers-<UTC time>.jsonl` in the data directory; `--answer-model PROVIDER:MODEL`, a hosted candidate from `CANDIDATES` at `anthropic`, `openai` or `google` | Prints a row per question as it's scored, then the totals; exits 0 once every question is scored, or 1 when the run can't start or is stopped |
| `python -m scripts.judge_answers judge RUN` | `main` | `run`; `--judge-model`, by default `DEFAULT_JUDGE`'s model at its provider; `--judge-provider`, `ollama` by default, or `mistral`, `qwen` or `deepseek`, which needs `--judge-model`; `--output`, by default `<run stem>.judged-<model>.jsonl` next to the run, with `:` and `/` in the model as `-`; `--golden`; `--data-dir`; `--config-dir` | Prints a row per question as it's judged, then the totals; exits 0 once every question is judged, or 1 otherwise |
| `python -m scripts.judge_answers sheet RUN` | `main` | `run`; `--output`, which mustn't exist, by default `<run stem>.grades.toml` next to the run; `--from`, a fully graded earlier sheet to carry verdicts over from; `--question ID`, repeatable, to limit the sheet to those questions; `--contradicted JUDGED`, to limit it to the facts that judged file of the run graded contradicted, by default `<run stem>.contradicted.grades.toml`, not with `--question`; `--golden` | Writes the grading sheet and says how many grades were carried over; exits 0, also when `--contradicted` finds nothing contradicted and writes no sheet, or 1 when it can't be written, the `--from` sheet isn't fully graded, a named question has no facts to grade, or the judged file is of another run or grades a fact the golden set no longer has |
| `python -m scripts.judge_answers compare SHEET JUDGED` | `main` | `sheet`, not limited to named questions; `judged`; `--golden` | Prints agreement, contradiction recall, the verdict table, disagreements and pass or fail; exits 0 after a comparison, or 1 when none can be made |
| `python -m scripts.judge_answers grades SHEET RUN` | `main` | `sheet`, not limited to named questions; `run`, the graded run or another with the same answers; `--golden` | Prints the correctness table and totals from the hand grades; exits 0, or 1 with every problem when the grades don't fit the run |
| `python -m scripts.compare_answer_models` | `main` | `--candidate JUDGED`, repeatable, two or more; `--reference JUDGED`, repeatable, for information; `--prices`, the prices file; `--hand-grades SHEET`, repeatable, for the hand check; `--golden` | Prints each run's measures, the leader, each test and the decision, on quality or on cost, and the hand check's sheet commands after a quality win; exits 0 after a decision, or 1 when the runs can't be compared, a candidate has no price, or hand grades leave a deciding answer ungraded |
| `python -m scripts.compare_baselines JUDGED [JUDGED ...]` | `main` | `judged`, a judged file per run, next to its run; `--retrieval`, the saved `score_retrieval` output; `--hand-check SHEET`, repeatable, a graded `--contradicted` sheet; `--previous-grades SHEET`, the previous baseline's graded sheet, next to its run; `--previous-retrieval` | Prints each run's figures and their medians, from the judge and hand-checked, the verdicts the hand check changed, each run's tokens and the comparison on the common part; exits 0, or 1 when a contradicted verdict has no hand grade, after the judge's figures, or when the files can't give the figures |
| `python -m scripts.compare_embeddings` | `main` | `--variant`, repeatable, by default every entry; `--data-dir`; `--golden`; `--status-aware` / `--no-status-aware`, by default on as queries retrieve | Prints the index, golden set and entries compared, a report per ranking, a comparison table and the test against the current model; exits 0 once every entry is scored, or 1 otherwise |
| `python -m scripts.compare_chunk_sizes DIR [DIR ...]` | `main` | `data_dirs`, a data directory per index; `--golden`; `--config-dir`, for Ollama's address | Prints the indexes and golden set compared, the totals, the ranks by question and the test against the current size; exits 0 once every index is scored, or 1 otherwise |
| `python -m scripts.export_openapi` | `main` | `--check`, to write nothing and compare | Writes `create_app(memory_answers=1).openapi()`, the schema with answers without the RFCs on, to `web/openapi.json` with sorted keys, two-space indents and a final newline; exits 0, or with `--check` 1 when the copy differs, naming the command to run. Needs the `api` extra |
| `python3 scripts/check_deploy.py BASE_URL CHECK` | `main` | `base_url`, the service's or the proxy's address; `check`, `smoke`, `guards` or `limits`; `RFC_QA_ID_TOKEN`, when set, sent as a bearer token | Prints one line per check, `ok` or `FAIL` with the status seen, never an answer, an address or a URL; exits 0 when all pass, 1 otherwise, or 2 for a URL that isn't http or https. Needs only the standard library |
| `python3 scripts/prune_images.py [DIGEST ...]` | `main` | `in_use`, the digests or image references that revisions with traffic run; the registry's images as JSON on stdin | Prints the digests to delete, oldest first; exits 0, or 1 with a message and no digest when the input isn't a list of images with a `sha256:` version and a `createTime`. Needs only the standard library |
| `python -m scripts.count_tokens` | `main` | `--data-dir`; `--config-dir`, for Ollama's address and the Ollama answer model | Prints, for the embedding model and the Ollama answer model, the chunk with the most tokens, its length and the characters-per-token ratio; exits 0 once both have counted every chunk, or 1 otherwise |

The `-m` scripts must be run from the repository root. The evaluation scripts also take `-v`, and
`judge_answers` takes it after the subcommand. `argparse` errors exit with status 2.

### Environment variables

| Variable | Effect |
|---|---|
| `RFC_QA_CONFIG_DIR` | The configuration directory, when no `--config-dir` or `config_dir` is given |
| `RFC_QA_DATA_DIR` | The data directory, when no `--data-dir` or `data_dir` is given |
| `OLLAMA_BASE_URL` | Replaces `ollama.base_url` from `query.toml`, and `embedding_model.base_url` from `ingest.toml` |
| `MISTRAL_API_KEY`, `DASHSCOPE_API_KEY`, `DEEPSEEK_API_KEY` | The API key of a hosted judge at `mistral`, `qwen` or `deepseek`, for `judge_answers judge`. Never written, printed or logged |
| `RFC_QA_MISTRAL_BASE_URL`, `RFC_QA_DEEPSEEK_BASE_URL` | Replace the hosted judge's default address |
| `ANTHROPIC_API_KEY` | Anthropic's API key, read by `query()` and `answer_without_rfcs` when `llm.provider` is `anthropic`, and by `score_answers` for the configured model or an `anthropic` candidate. Passed only to the SDK client, and never written, printed or logged |
| `ANTHROPIC_LOG` | The Anthropic SDK's own log, which prints each request with the question. `rfc-serve` removes it unless given `--log-questions`. Other commands, and a program calling `create_app` itself, leave it to the SDK |
| `OPENAI_API_KEY`, `GEMINI_API_KEY` | The API key of a hosted answer candidate at `openai` or `google`, for `score_answers --answer-model`. Passed only to the vendor's SDK client, and never written, printed or logged |
| `RFC_QA_QWEN_BASE_URL` | The Qwen judge's address, which has no default because Model Studio gives each workspace its own |
| `RFC_QA_IMAGE` | The image `tests/test_image.py` tests. Unset, those tests are skipped |
| `RFC_QA_ID_TOKEN` | An identity token `scripts/check_deploy.py` sends as a bearer token to the service it checks. Never printed |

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

`ingest.toml` sets the chunk size limit and how chunks are embedded.

| Field | Type | Value today | Rule |
|---|---|---|---|
| `max_chunk_chars` | integer | 1760 | Positive; the most characters a chunk may hold. `max_chunk_chars / chars_per_token` may not exceed `embedding_model.max_tokens`. Replaces `target_chunk_tokens`, which is now an error |
| `chars_per_token` | number | 1.4 | Positive; the embedding model's characters per token, measured on the corpus by `scripts/count_tokens.py` |
| `embedding_model.name` | string | `embeddinggemma` | Non-empty; the Ollama model that embeds chunks, recorded in the index, which a query then embeds questions with |
| `embedding_model.max_tokens` | integer | 2048 | Positive; ceiling for `max_chunk_chars / chars_per_token`, at most the context Ollama reports for the model, and sent as `num_ctx` when embedding |
| `embedding_model.base_url` | string | `http://localhost:11434` | Non-empty; Ollama's address for ingestion, which `OLLAMA_BASE_URL` can replace |
| `embedding_model.timeout_seconds` | number | 120 | Positive; timeout for each embedding call |
| `embedding_model.document_prefix` | string | empty | May be empty; put before each chunk's heading and text |
| `embedding_model.query_prefix` | string | `task: search result \| query: ` | May be empty; recorded in the index and put before each question |
| `embedding_model.heading` | string | `title` | `line` (the heading on a line before the chunk's text) or `title` (`title: <heading> \| text: <text>`); recorded in the index as `embedding_heading` |

The maximum chunk size is `max_chunk_chars`, 1,760 characters today, which the embedding model
counts as at most 1,258 tokens at `chars_per_token`.

`query.toml` sets retrieval, Ollama and model settings. The index location isn't set here: it's
always `index.db` in the data directory, and Anthropic's key is only ever read from
`ANTHROPIC_API_KEY`. Both provider tables are validated on every load, whichever provider is in use.

| Field | Type | Value today | Rule |
|---|---|---|---|
| `retrieval.limit` | integer | 5 | Positive; passages retrieved per query |
| `ollama.base_url` | string | `http://localhost:11434` | Non-empty; Ollama's address, which embeds each question and serves an Ollama answer model, and which `OLLAMA_BASE_URL` can replace |
| `ollama.timeout_seconds` | number | 120 | Positive; timeout for each Ollama request, including the question's embedding |
| `llm.provider` | string | `anthropic` | `anthropic` or `ollama`; the model that answers |
| `llm.max_answer_tokens` | integer | 512 | Positive; the answer limit for either provider, sent as Anthropic's `max_tokens` or Ollama's `num_predict` |
| `llm.anthropic.model` | string | `claude-haiku-5-5` | Non-empty; Anthropic's model ID |
| `llm.anthropic.effort` | string | `low` | `low`, `medium` or `high`, the levels at which Haiku 5.5 accepts thinking off; sent as `output_config.effort` |
| `llm.anthropic.timeout_seconds` | number | 15 | Positive; each try's limit on a wait for a connection or data, which a reply that trickles in never reaches |
| `llm.anthropic.deadline_seconds` | number | 30 | Positive; the limit on the whole call, every try and every wait between tries included; when it passes the call is cancelled and fails as `MODEL_UNAVAILABLE` |
| `llm.anthropic.chars_per_token` | number | 1.0 | Positive; a bound, not a measurement: each passage counts as `ceil(max_chunk_chars / chars_per_token)` tokens in the budget check |
| `llm.anthropic.max_prompt_tokens` | integer | 100000 | Positive; the budget's limit, where Haiku 5.5's input price rises |
| `llm.ollama.model` | string | `llama3.2` | Non-empty; Ollama model name |
| `llm.ollama.num_ctx` | integer | 8192 | Positive; context window requested from Ollama, and the budget's limit |
| `llm.ollama.chars_per_token` | number | 1.9 | Positive; the model's characters per token, measured on the corpus by `scripts/count_tokens.py`, which counts each passage as `ceil(max_chunk_chars / chars_per_token)` tokens in the budget check |

### Generated data

The data directory defaults to `platformdirs.user_data_dir("rfc-qa", appauthor=False)`:

- `rfcs/rfc<number>.txt`: the downloaded RFC text, exactly as served.
- `index.db`: a SQLite database with:
  - a `metadata` table (`key`, `value`, both text) holding the `IngestConfig.as_metadata()` values
    (`embedding_model_name`, `embedding_max_tokens`, `chars_per_token`, `max_chunk_chars`,
    `document_prefix`, `query_prefix`, `embedding_heading`), with `embedding_model_digest` and
    `embedding_dimensions`. Retrieval doesn't read `embedding_heading`, so an index built before it
    was recorded still works. An index built before the chunk size was set in characters also
    records `target_chunk_tokens`, which nothing reads;
  - a `chunks` table with one row per chunk, holding an integer `id` and a column for each `Chunk`
    field;
  - an external-content FTS5 table `chunks_fts` over `section_title` and `text` with the
    `porter unicode61` tokenizer;
  - a `chunk_vectors` table (`id`, referencing `chunks`, and `embedding`, a blob of unit-length
    32-bit floats written with `sqlite_vec.serialize_float32`). An index without it was built
    before vector search;
  - an `obsolete_rfcs` table (`rfc`, `obsoleted_by`, both integers) with one row for each corpus RFC
    that another corpus RFC's `Obsoletes:` header names. An index without it was built before
    status-aware ranking.
- `eval-runs/`: run files from `score_answers`, and judged files and grading sheets written beside
  them by default, and, in `eval-runs/embeddings/`, the chunk vectors `compare_embeddings` keeps for
  each variant.

Chunk IDs have the form `rfc<number>-s<section>[-<n>]-p<position>`, for example
`rfc9110-s15.5.5-p0`. `<position>` counts from 0 within a section. When an RFC repeats a section
number, the second and later sections with that number get `-2`, `-3` and so on. The unnumbered
`Abstract` and `Security Considerations` sections use the section numbers `abstract` and `security`.

### Evaluation data

`eval/golden.toml` is the golden question set: 100 `[[question]]` tables today, 16 `direct`, 16
`multi-section`, 16 `stale-trap`, 16 `version-specific`, 16 `partial` and 20 `out-of-corpus`. No
other top-level key is allowed, and unknown fields are rejected at every level.

| Field | Type | Rule |
|---|---|---|
| `id` | string | Non-empty and unique |
| `kind` | string | One of `direct`, `multi-section`, `stale-trap`, `version-specific`, `partial`, `out-of-corpus` |
| `question` | string | Non-empty |
| `expected` | array of sections | Required, except empty for `out-of-corpus`; each needs `quote` |
| `obsolete` | array of sections | Required for `stale-trap` and allowed only there; each needs `replaced_by` |
| `key_facts` | array of key facts | At most 5 (`MAX_KEY_FACTS`); none for `out-of-corpus`; a test requires them on every other question |
| `gap` | string | Required for `partial` and allowed only there: the part of the question no RFC in the corpus answers. Its key facts and gap together are at most `MAX_KEY_FACTS` |

A section is `{ rfc, section, quote, replaced_by }`: `rfc` a positive integer, `section` a non-empty
string written as the index records it, `quote` a non-empty string, and `replaced_by` a positive
integer other than `rfc`. `replaced_by` is required on every expected section of a
`version-specific` question, and allowed on no other kind's expected sections. Obsolete sections
take no `quote`. A key fact is `{ fact, rfc, section, quote }`, all required, and its `rfc` and
`section` must be one of the question's expected sections. Before scoring, every expected and
obsolete section must have a chunk in the index, and every key fact's quote must appear in its
section's text, whitespace aside.

A **run file** from `score_answers` is JSON Lines. Its first line has `type` `"run"`, `started_at`,
`model`, `model_digest`, `answer_provider` (`ollama`, or a candidate's provider; older run files
lack it and are read as `ollama` by `answer_provider`), `ollama_base_url`, `retrieval_limit`,
`retrieval_method` (the default's name from `retriever.method_name`, such as `vector` or
`vector+status`; older run files lack it), `commit`, `working_tree_changed`, `golden` and `index`. A
hosted model's run, a candidate's or the configured Anthropic model's, also has
`answer_model_version`, `answer_reasoning`, `answer_temperature` and `answer_max_tokens`, with
`model_digest` `null`, and its `timings` hold the provider's input and billed output tokens and the
call's time. Each later line has `type` `"question"`, `id`, `kind`, `question`,
`retrieval_rank`, `response` (every `QueryResponse` field, with `error_code` as its name),
`outcome`, `cause`, `stale_citation`, `cited_expected` and `expected_sections`.

A **judged file** from `judge_answers judge` is JSON Lines. Its first line has `type` `"judged"`,
`started_at`, `run`, `run_sha256`, `run_model`, `run_model_digest`, `run_answer_provider`,
`run_answer_model_version`, `judge_provider`, `judge_model`,
`judge_model_digest`, `commit`, `working_tree_changed`, `golden` and `golden_sha256`. An Ollama
judge's line also has `ollama_base_url`. A hosted judge's has `judge_model_version`, the version the
check request reported, `judge_base_url` and `judge_reply_format`, `json_schema` or
`json_object+format-line`, with `judge_model_digest` `null`. A line without `judge_provider`, from
before hosted judges, is read as an Ollama judge's. Each later line has `type` `"question"`, `id`, `kind`, `answer_outcome`, `outcome`
and `facts`, a list of `{ fact, verdict, reason, input_tokens, output_tokens }`, the tokens as the
judge reported them for that fact's call, or `null`. A judged file from before token counts lacks
them, and they are read as `None`.

A **grading sheet** is TOML with `run`, `run_sha256` and `[[grade]]` entries of `id`, `fact` (the
fact's position, from 1), `question`, `answer`, `key_fact` and `verdict`. A sheet made with `--from`
also has a `[carried_from]` table of `sheet` and `sha256`, and a sheet made with `--question` has
`questions`, the IDs it was limited to. A sheet made with `--contradicted` has `contradicted_in`,
the judged file's recorded path, and `judged_sha256`.

Saved files record paths with `recorded_path`: relative to the repository root inside it, starting
with `~` inside the home directory, and absolute otherwise, so committed files name no user.

- `eval/calibration/` holds the calibration run `answers-20261128T144235Z.jsonl`, its hand-graded
  sheet, and judged files from `gemma3:12b`, `gemma3:27b`, `qwen2.5:14b` and `mistral-large-4-0`.
- `eval/baselines/v0.3.0/` holds the v0.3.0 baseline run, and `eval/baselines/v0.4.0/` the v0.4.0
  baseline run and its rescore on the 100-question set, with their hand-graded sheets, the
  rescore's two judged files from the hosted judge's calibration, and the rescore's retrieval output,
  `answers-20261209T013830Z.retrieval.txt`, copied from `docs/baselines.md` for
  `compare_baselines`. `eval/baselines/v0.5.0/` holds the v0.5.0 baseline's three answer runs,
  their judged files from `mistral-large-4-0`, the hand-check sheets of the judge's contradicted
  verdicts (`<run>.contradicted.grades.toml`), the retrieval output, `retrieval.txt`, and the
  output of `compare_baselines`, `compare.txt`. `docs/baselines.md` reports them.
- `eval/experiments/` holds the saved output of each comparison and measurement, named for its date:
  the embedding comparisons, the hybrid-search grids, status-aware ranking, chunk sizes, token
  counts, the hosted judge's calibration, the answer model comparison and the partial-answer
  prompt. The answer model work keeps its runs, judged files and hand-check sheets in folders named
  for its changes: `compare-cloud-models/`, with its `prices.toml`, `switch-answer-model/`, the
  check run after the switch, and `answer-partial-questions/`.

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

### `rfc_qa.provider_text`

The one place a provider's error text is made fit to show.

- `redacting(question)`: a context manager. Inside it, in that thread, `provider_text` replaces the
  question quoted exactly: as sent, trimmed, with its whitespace collapsed, or escaped as JSON.
  `None` replaces nothing.
- `provider_text(text, secret="") -> str`: the text with the question and the secret replaced, then
  its whitespace collapsed, then cut, in that order, so the cut can't split either before it's
  replaced. Both are found in the text as it came, and one placeholder replaces an overlap.
- `MESSAGE_LIMIT` (300), `PLACEHOLDER` (`(question)`) and `SECRET_PLACEHOLDER` (`***`).

### `rfc_qa.embedding`

The only code that calls Ollama's embedding API. Ingestion embeds chunks with it, and the retriever
embeds questions.

- `EmbeddingService` (frozen dataclass): `base_url: str`, `timeout_seconds: float`, with
  `url(endpoint) -> str`.
- `ModelDetails` (frozen dataclass): `name: str`, `digest: str`, `context_length: int`.
- `EmbeddingRejectedError`: a `ModelUnavailableError` for a text Ollama refused to embed whole.
- `model_digest(service, model) -> str`: the installed model's digest from `/api/tags`, also
  matching `<model>:latest` when no tag is given. Raises `ModelUnavailableError` when Ollama can't be
  reached, lacks the model or reports no digest.
- `model_details(service, model) -> ModelDetails`: the digest, and the context length from
  `/api/show`. Raises `ModelUnavailableError`.
- `embed(service, model, texts, num_ctx) -> list[list[float]]`: one `/api/embed` call with
  `truncate` false, returning one vector per text from `normalize`. Raises `EmbeddingRejectedError`
  when Ollama refuses the input, or counts as many tokens as the context for each text, and
  `ModelUnavailableError` for an unreachable Ollama, a missing model or a malformed reply. Ollama's
  error text, here and in `model_digest`, goes through `provider_text`.
- `normalize(vector) -> list[float]`: the vector at unit length, rounded to 32-bit floats.
- `HEADING_LINE` (`line`) and `HEADING_TITLE` (`title`), in `HEADINGS`: how a chunk's heading is
  embedded.
- `heading_line(chunk) -> str` (`RFC <n> section <s>: <title>`) and
  `document_text(chunk, prefix, heading) -> str`: the prefix, then for `line` the heading, a newline
  and the text, or for `title` `title: <heading> | text: <text>`. Any other `heading` raises
  `ValueError`.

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
  `chars_per_token: float`, `max_chunk_chars: int`, `service: EmbeddingService`,
  `document_prefix: str`, `query_prefix: str`, `heading: str`. `as_metadata()` returns the dict
  that `build_index` stores, without the service.
- `IngestSummary` (frozen dataclass): `rfc_count: int`, `chunk_count: int`,
  `largest_chunk_chars: int`.
- `load_corpus(path) -> list[CorpusEntry]` and `load_config(path) -> IngestConfig`: validate a
  `ConfigFile`, raising `ConfigError`.
- `run_ingestion(corpus_path, config_path, data_dir) -> IngestSummary`: the whole build. Raises
  `ConfigError`, `DownloadError`, `IngestError`, `ModelUnavailableError` or `IndexBuildError`.
- `main(argv=None) -> int`: the `rfc-ingest` command line.
- `FAMILIES` (`("http", "tls", "tcp")`), `OLLAMA_BASE_URL_ENV` and `EMBED_BATCH_SIZE` (32).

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
- `list_rfcs(path) -> list[tuple[int, str, str]]`: `(rfc_number, rfc_title, family)` for each RFC
  with at least one chunk, in ascending order of number. Raises `IndexUnavailableError` like
  `read_metadata`. `GET /api/corpus` uses it.
- `list_sections(path) -> set[tuple[int, str]]`: each `(rfc_number, section_number)` with at least
  one chunk. Raises `IndexUnavailableError` like `read_metadata`. Nothing outside the tests calls it
  today.
- `read_chunks(path) -> list[Chunk]`: every chunk, in index order. Raises `IndexUnavailableError`
  like `read_metadata`. `compare_embeddings` uses it.
- `search(path, query_text, limit=DEFAULT_LIMIT) -> list[SearchResult]`: up to `limit` results by
  BM25, best first, or an empty list when nothing matches. Its debug line has the text's length,
  never the text, which can be a visitor's question. Raises `IndexUnavailableError` if the
  index is missing or can't be read or searched.
- `vector_search(path, vector, limit) -> list[SearchResult]`: up to `limit` chunks by cosine
  similarity to a unit-length `vector`, an exact scan with `sqlite-vec`'s `vec_distance_cosine`,
  ties broken by chunk ID, with the similarity as `score`. Raises `IndexUnavailableError` if the
  index is missing, unreadable, has no vectors, or `sqlite-vec` can't be loaded.
- `no_vectors(path) -> IndexUnavailableError`: the error for an index built before vector search.
- `excerpt(text) -> str`: the text with whitespace collapsed, cut to 160 characters with `...`.
- `DEFAULT_LIMIT`: 5.

### `rfc_qa.retrieval.retriever`

The one retrieval that `query()`, `rfc-search` and the scoring scripts share.

- `retrieve(index_path, question, limit, service, method=METHOD, hybrid_settings=HYBRID_SETTINGS,
  status_aware=None) -> list[SearchResult]`: up to `limit` results, best first. `method` is one of
  `METHODS`, and an unknown name raises `ValueError`. A blank question returns `[]` without calling
  Ollama, and `keyword` never calls it. With `status_aware` on, or `STATUS_AWARE` when it's `None`,
  it reads `keyword_index.obsolete_rfcs` first, ranks `max(limit, STATUS_WINDOW)` results by the
  method, applies `demote_obsolete` with the question's `named_rfcs`, and cuts to `limit`, so a
  deeper retrieval still extends a shallower one. A method that embeds needs a `service`, or raises
  `ValueError`. Raises `IndexUnavailableError` and `ModelUnavailableError` as described under
  Workflows.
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
- `IndexEmbedding` (frozen dataclass): `model: str`, `digest: str`, `dimensions: int`,
  `max_tokens: int`, `query_prefix: str`.
- `index_embedding(index_path) -> IndexEmbedding`: how the index's chunks were embedded, from its
  metadata. Raises `IndexUnavailableError` for an index missing those values, built before vector
  search.
- `METHOD` (`"vector"`), `METHODS` (`("vector", "keyword", "hybrid")`), `FUSION_DEPTH` (20),
  `HybridSettings` (frozen dataclass: `fusion_k: float`, `vector_weight: float`) and
  `HYBRID_SETTINGS` (k = 10, vector weight 2), `STATUS_AWARE` (`True`) and `STATUS_WINDOW` (20).

### `rfc_qa.retrieval.search_command`

- `main(argv=None) -> int`: the `rfc-search` command line, described under Workflows. It lives
  apart from `retriever` because it reads `query.toml` through `rfc_qa.query`, which imports
  `retriever`.

### `rfc_qa.generation.answer_generator`

- `ModelSettings` (frozen dataclass): `model: str`, `base_url: str`, `num_ctx: int`,
  `max_answer_tokens: int`, `timeout_seconds: float`.
- `ModelReply` (frozen dataclass): `text: str`, the reply that should hold the structured answer,
  then `prompt_tokens`, `answer_tokens`, `generation_ms` and `model_load_ms`, each `int | None` and
  `None` when the model didn't report it.
- `AnswerModel` (`Protocol`): one model call. `description: str` names the model for the debug log,
  and `answer(messages, schema, max_tokens) -> ModelReply` sends the messages and returns a reply
  that should follow the schema. It raises `ModelUnavailableError` when the model can't be reached or
  refuses the request, and `ModelResponseError` when its reply can't be used.
- `OllamaModel(settings)` (frozen dataclass): the `AnswerModel` for `llm.provider = "ollama"`, the
  configured model through Ollama's `/api/chat`. It rejects a prompt that reached `num_ctx`, and
  passes Ollama's error text through `provider_text`. One
  private function makes its only network call, which tests replace. It is a `MemoryModel` too:
  `answer_plain` sends one user message with no `format`, and sets `cut_off` when `done_reason` is
  `length`.
- `PlainReply` (frozen dataclass): a `ModelReply` in plain text, with `cut_off: bool`.
- `MemoryModel` (`Protocol`): one plain-text model call. `description: str`, and
  `answer_plain(question, max_tokens) -> PlainReply`, which sends the question as the only message.
  It raises as an `AnswerModel` does, and reaching the limit isn't a failure.
- `GenerationResult` (frozen dataclass): `found: bool`, `answer: str | None`, `cited: list[Chunk]`
  of the cited chunks, `answer_rejected: bool`, then `model_load_ms`, `generation_ms`,
  `prompt_tokens` and `answer_tokens`, each `int | None`. When `found` is false, `answer` is `None`
  and `cited` is empty. `answer_rejected` is true when the model said it found an answer but no
  citation was valid or the answer was blank.
- `build_messages(question, chunks) -> list[dict[str, str]]`: the system and user chat messages.
- `passage_text(position, chunk) -> str`: one passage as the user message shows it, a header line
  naming its label, RFC and section, then its text. `scripts/count_tokens.py` counts this text.
- `generate_answer(question, chunks, settings, model=None) -> GenerationResult`: one model call
  through `model`, by default `OllamaModel(settings)`, with checked citations. Raises
  `ModelUnavailableError` or `ModelResponseError` when no usable answer comes back.
- `parse_answer(content) -> tuple[bool, str, list[str]]`: `found`, `answer` and the cited labels from
  a reply's structured output, or `ModelResponseError`.
- `SYSTEM_PROMPT` and `NOT_FOUND_ANSWER`.

### `rfc_qa.generation.anthropic_model`

The `AnswerModel` for `llm.provider = "anthropic"`. It imports the `anthropic` SDK only when it builds
a client, because the SDK takes over a second to import, so `rfc-search` and an Ollama-configured
query never load it. Each call runs on the SDK's async client in an event loop of its own, under a
deadline on the whole call.

- `AnthropicSettings` (frozen dataclass): `[llm.anthropic]`: `model: str`, `effort: str`,
  `timeout_seconds: float`, `deadline_seconds: float`, `chars_per_token: float` and
  `max_prompt_tokens: int`.
- `Tries`: how many requests one call has sent, in `sent`, counted by the client's request hook.
- `AnthropicModel(settings, api_key)`: holds the settings and key, and builds no client, so the
  readiness check, which builds the model to check the key, makes none. Each call builds its own
  `AsyncAnthropic` client inside `asyncio.run()`, through one private function, the only way to
  Anthropic, which tests replace, with `max_retries=MAX_RETRIES` (2), the configured timeout, and the
  SDK's default async connections with two hooks: one counts each request in a `Tries`, and one
  gives an error that asks for a wait of more than `MAX_RETRY_WAIT_SECONDS` (8.0)
  `x-should-retry: false`, which the SDK obeys. The client is opened with `async with`, which closes
  its connections however the call ends. The call itself runs inside `asyncio.timeout_at()`, at
  `deadline_seconds` after the call started, building the client included, which cancels it, tries
  and waits included, when the deadline passes; the client's close is outside it. `request(messages, schema, max_tokens) -> dict` gives the keyword arguments of a
  query's one `messages.create` call: the model, `max_tokens`, the system prompt, the user message,
  `thinking: {type: disabled}` and `output_config` with the effort and the strict answer schema as
  `json_schema`, with no temperature. It is the request `scripts/answer_models.py` sent
  `claude-haiku-5-5` in the comparison, which a test checks. `answer` returns a `ModelReply` with
  the joined text blocks, `usage.input_tokens` and `usage.output_tokens`, the call's wall time and
  no load time, and keeps `response.model` as `version`. `repr` names only the model.
- `plain_request(question, max_tokens) -> dict` gives the arguments of the call for an answer without
  the RFCs: the same model, thinking and effort, and one user message, with no system prompt and no
  schema. `answer_plain` sends it, and returns a `PlainReply` with `cut_off` for a stop at
  `max_tokens` with text, so the class is a `MemoryModel` too.
- Failures: in `answer` a stop at `max_tokens`, and in both methods a `refusal` or a reply with no
  text, raises `ModelResponseError`.
  A 401 or 403 raises `ModelUnavailableError` naming `ANTHROPIC_API_KEY`; a 404, or a 400 whose
  message names the model, names the model; a timeout, a dropped connection, 408, 409, 429 or 5xx,
  after the SDK's retries, says it didn't answer, after how many tries it really made, and the wait
  Anthropic asked for when that was too long; the deadline says Anthropic didn't answer within
  `deadline_seconds` (`llm.anthropic.deadline_seconds`), after the tries counted, or no number when
  none was sent; any other status says the request was refused. Each is raised `from None`, so the SDK's exception and its request aren't
  chained, and each provider message is passed through `provider_text` with the key as its secret.
- `wait_asked(headers) -> float`: the longest wait a reply's `retry-after-ms` or `Retry-After` asks
  for, in seconds, 0 for none, and infinity for a date too large to convert.
- `strict_schema(schema)`, `ANTHROPIC_API_KEY_ENV`, `EFFORTS` (`low`,
  `medium`, `high`, the levels at which Haiku 5.5 accepts thinking off), `MAX_RETRIES` and
  `MAX_RETRY_WAIT_SECONDS`.

### `rfc_qa.api`

- `create_app(config_dir=None, data_dir=None, answer_model=None, timeout_seconds=None,
  max_in_flight=None, memory_answers=None, memory_model=None, web_dir=None, log_questions=False,
  api_docs=True, behind_proxy=False, region_list=None, visitor_limits=False) -> FastAPI`: imports `rfc_qa.api.app` and builds the application, so that
  importing `rfc_qa.api` doesn't need FastAPI.
- `main(argv=None) -> int`: the `rfc-serve` command, from `rfc_qa.api.command`.

### `rfc_qa.api.app`

- `create_app(...) -> FastAPI`: as above; each limit defaults to `rfc_qa.api.limits`'s, and one out
  of range raises `ValueError`. `memory_answers` is a whole number of 0 or more, and `memory_model`
  a `MemoryModel` that answers in place of the configured one. `web_dir`, a path or `None`, is a
  built page's directory, checked with `check_page_dir`, which raises `ValueError`. `log_questions`
  and `api_docs` are what `--log-questions` and the absence of `--no-docs` set. `behind_proxy` and
  `visitor_limits` are what their flags set, and `region_list` a `RegionList` or `None`.
- `LogSettings(questions=False, compares=False)` (frozen dataclass): what the log may hold, and
  whether the route for answers without the RFCs exists. `path(scope)` and `method(scope)` give the
  known value or `UNKNOWN_PATH` or `OTHER_METHOD`, `question(question)` the text or `None`, and
  `bug(exc)` a bug as types and frames, at most `MAX_CHAINED_BUGS` (8) exceptions of
  `MAX_BUG_FRAMES` (50) frames each, or whole when questions are logged.
- `ContainBugs(app, log)`: the outermost ASGI middleware, which logs and answers a bug nothing else
  caught, without raising it again.
- `BodyCap(app, log)`: the ASGI middleware that turns away an oversized `/api` POST body.
- `new_request_id() -> str`: 32 lowercase hexadecimal characters, from `uuid4`.
- `outcome(response) -> str`: `answered`, `declined`, `rejected` or `failed` for a `QueryResponse`.
- `log_request(log, request_id, scope, status, outcome, *, question, response=None, timings=None,
  error_code=None, error_detail=None, late=False) -> None`: writes one request log line, as far as
  the `LogSettings` `log` allows; a `response` supplies the timings, error code and detail.
- `log_bug(log, request_id, scope, status, detail, *, question=None, late=False) -> None`: a bug's
  line, its only record.
- `bug_response(request_id, scope) -> JSONResponse`: a bug's 500, the error body under `/api` and
  FastAPI's own body elsewhere.
- `memory_error_response(request_id, status, code, message, **headers) -> JSONResponse` and
  `memory_answer_response(request_id, query_id, result) -> JSONResponse`: the bodies of the route
  for answers without the RFCs.
- `error_response(request_id, status, code, message, **headers) -> JSONResponse` and
  `answer_response(request_id, response, without_rfcs_url) -> JSONResponse`: the two bodies, with
  `X-Request-ID`.
- `MEMORY_ROUTE`, `"/api/query/{query_id}/without-rfcs"`, the route's path template, and
  `memory_path(query_id) -> str`, that path for one answer's ID.
- `invalid_reason(question) -> str | None`: the fixed message for a blank or over-long question.
- `read_corpus(data_dir) -> list[CorpusRfcBody]`: the index's RFCs from `list_rfcs`, each with its
  `rfc_url` and its sorted `obsoleted_by` from `obsolete_rfcs`; raises `RfcQaError` when the index
  can't be read.
- The Pydantic models `Question`, `AnswerBody`, `CitationBody`, `TimingsBody`, `CorpusBody`,
  `CorpusRfcBody`, `ErrorBody`,
  `ErrorDetail`, `MemoryAnswerBody`, `MemoryErrorBody`, `MemoryErrorDetail`, `Guards` and `Readiness`; the
  types `ErrorCode` and `MemoryErrorCode`, which adds the two codes only that route uses; `QUERY_ERRORS`, each `QueryErrorCode`'s status
  and fixed message; `ROUTING_ERRORS`, the code and message for 404 and 405 under `/api`;
  `READINESS_CHECKS`; `QUERY_ROUTE`, `CORPUS_ROUTE` and `MEMORY_PATH`, the paths the log keeps;
  `STANDARD_METHODS`, the methods it keeps; and `REQUEST_LOGGER`, `"rfc_qa.api.requests"`.

### `rfc_qa.api.page`

Imported only by `rfc_qa.api.app`, as it needs Starlette.

- `CONTENT_SECURITY_POLICY`: `default-src 'self'; img-src 'self' data:; object-src 'none';
  base-uri 'none'; form-action 'self'; frame-ancestors 'none'`.
- `PageFiles(directory)`, a `StaticFiles` with `html=True`: `get_response(path, scope)` adds the
  policy and `nosniff` to each response, and `Cache-Control: no-cache` to `index.html` or a path
  ending in `/`.
- `PageMount(Mount)`: `matches(scope)` returns `Match.NONE` for `/api` and every path under it, and
  otherwise matches as a mount does.
- `page_mount(directory) -> PageMount`: the mount at `/` around a `PageFiles(directory)`.
- `check_page_dir`, re-exported from `rfc_qa.api.command`.

### `rfc_qa.api.recent`

Needs no FastAPI. Only the event loop uses it, so it has no lock.

- `RecentAnswers(limit)`: `remember(request_id, question)`, which discards the oldest past
  `MEMORY_MAX_REMEMBERED` and starts the expiry timer; `get(request_id) -> RecentAnswer | None`,
  which doesn't extend it; `calls`, the calls started; `limit`; `used_up`; and its length, the
  answers remembered.
- `RecentAnswer` (dataclass): `question`, `expiry`, the timer, `saved: MemoryAnswer | None` and
  `task`, the call in flight, whose result is the answer or its bug as text.

### `rfc_qa.api.limits`

Needs no FastAPI, so `rfc-serve` reads it before importing the application.

- Constants: `QUESTION_MAX_CHARS` (500), `MAX_BODY_BYTES` (16,384), `DEFAULT_TIMEOUT_SECONDS`
  (30.0), `DEFAULT_MAX_IN_FLIGHT` (8), `MAX_IN_FLIGHT_LIMIT` (32), `RETRY_AFTER_SECONDS` (5),
  `DEFAULT_MEMORY_ANSWERS` (0), `MEMORY_TTL_SECONDS` (900.0), `MEMORY_MAX_REMEMBERED` (1,000),
  `VISITOR_PER_MINUTE` (5), `VISITOR_PER_DAY` (30), `MINUTE_SECONDS` (60.0), `DAY_SECONDS`
  (86,400.0) and `MAX_VISITORS` (10,000).
- `slot_bound_seconds(config) -> float`: the longest a question can hold its slot under a
  `QueryConfig`: two Ollama calls, then Anthropic's deadline on the whole call, or the Ollama answer
  model's timeout: 270 seconds with the packaged settings. It holds if each Ollama call ends within
  its timeout, which limits each wait on a connection rather than the whole call, and for the
  configuration read at startup.
- `bound_line(config) -> str`: the startup line stating it, with that condition.

### `rfc_qa.api.visitors`

Needs no FastAPI, so `rfc-serve` loads the list before importing the application. Logs and stores
no address.

- `Address`, an `IPv4Address` or `IPv6Address`; `parse_address(text) -> Address | None`, with an
  IPv4-mapped address as IPv4 and a port or brackets as no address.
- `forwarded_address(headers) -> Address | None`: the last entry of the only `X-Forwarded-For`
  header, or `None` with none, two or more, or a last entry that isn't an address.
- `visitor_address(scope, behind_proxy) -> Address | None`: that, or the ASGI connection's address.
- `RegionList(source, starts, ends)` (frozen dataclass): the list's source line and each family's
  ranges as sorted integers; `address in regions` by binary search, `len()` the ranges.
- `read_region_list(text) -> RegionList` and `load_region_list(path) -> RegionList`, plain or
  gzipped: a `#` source line, then `first-last` ranges of one family each, ascending without
  overlap; `ValueError` naming the first bad line, a missing source or no range.
- `visitor_key(address)`: an IPv4 address, an IPv6 address's /64 network, or `None`, shared.
- `VisitorLimits(clock=time.monotonic)`: `retry_after(address) -> int | None`, the whole seconds
  until a question would be counted, or `None` when there's room; `count(address)`. At most
  `MAX_VISITORS` keys, dropping the least recently counted.
- `guards_line(behind_proxy, region_list, visitor_limits) -> str`: the startup line.

### `rfc_qa.api.command`

- `build_parser() -> argparse.ArgumentParser`, `main(argv=None) -> int`, `EXTRA_MISSING`, the
  message for a missing extra, and `EXTRA_PACKAGES`, the packages whose absence means the extra is
  missing; any other import failure is raised.
- `show_request_log() -> None`: sends the request log to standard error, as described under
  Workflows.
- `check_page_dir(directory) -> Path`: the directory as a `Path`, or `ValueError` when it doesn't
  exist, isn't a directory, has no `INDEX_FILE` (`"index.html"`), or has one that resolves outside
  it, which `PageFiles` wouldn't serve. Here, with no FastAPI, so that
  `--web-dir` is checked while the flags are parsed. `--region-list` is loaded the same way.

### `rfc_qa.query`

Besides the public API above:

- `QueryConfig` (frozen dataclass): `retrieval_limit: int`, `provider: str`, `ollama:
  OllamaService` (`base_url` and `timeout_seconds` from `[ollama]`), `model: ModelSettings` (the
  Ollama answer model from `[llm.ollama]`, with `[ollama]`'s address and timeout and
  `llm.max_answer_tokens`, the answer limit for either provider), `ollama_chars_per_token: float`
  and `anthropic: AnthropicSettings`. The property `embedding_service` returns an `EmbeddingService`
  from `ollama`, and `prompt_budget` returns the active provider's `PromptBudget`:
  `chars_per_token`, `limit` and the limit's `setting` name.
- `load_query_config(path) -> QueryConfig`: validates a `ConfigFile`, both provider tables
  included, applies `OLLAMA_BASE_URL`, and raises `ConfigError`.
- `rfc_url(rfc_number) -> str`: the RFC's page, `https://www.rfc-editor.org/rfc/rfc<n>.html`, with
  no network call.
- `citation_url(rfc_number, section_number) -> str`: `rfc_url`'s page, with `#section-<s>` for
  dotted ASCII numbers, `#appendix-<s>` for a capital letter with optional dotted numbers, and no
  fragment for any other section. It makes no network call.
- `passage_tokens(max_chunk_chars, chars_per_token) -> int`: the tokens the budget check counts for
  each passage, rounded up.
- `budget_error(config, max_chunk_chars) -> str | None`: why the configuration doesn't fit its prompt
  budget with an index of that chunk size, or `None`. `query()` and `/ready` both call it.
- `configured_model(config, environ=None) -> AnthropicModel | OllamaModel`, each both an
  `AnswerModel` and a `MemoryModel`: the configured provider's step, sending
  nothing: `OllamaModel(config.model)`, or `AnthropicModel(config.anthropic, key)` with the key from
  `ANTHROPIC_API_KEY`, raising `ConfigError` when it's unset or empty. `scripts/score_answers.py`
  uses it too, so a scoring run answers with the step a query would build.
- `OllamaService`, `PromptBudget`, `PROVIDERS` (`anthropic`, `ollama`).
- `main(argv=None) -> int`: the `rfc-query` command line.
- `OLLAMA_BASE_URL_ENV`, `PROMPT_ALLOWANCE_TOKENS` (512) and `COLD_START_THRESHOLD_MS` (500).

### `scripts/score_retrieval.py`

The golden set's loader and checks, which the other two evaluation scripts import from
`scripts.score_retrieval`.

- `Label` (frozen dataclass): `rfc: int`, `section: str`, `quote: str | None`,
  `replaced_by: int | None`.
- `KeyFact` (frozen dataclass): `fact: str`, `rfc: int`, `section: str`, `quote: str`.
- `GapFact` (frozen dataclass): `gap: str`, with the property `fact`, `GAP_FACT_PREFIX` followed by
  the gap. `GradedFact` is `KeyFact | GapFact`.
- `Question` (frozen dataclass): `id: str`, `kind: str`, `question: str`,
  `expected: tuple[Label, ...]`, `obsolete: tuple[Label, ...]`, `key_facts: tuple[KeyFact, ...]`,
  `gap: str | None`, with `graded_facts() -> tuple[GradedFact, ...]`: the key facts, then the gap
  fact when there is a gap.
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
  `VERSION_SPECIFIC`, `PARTIAL`, `OUT_OF_CORPUS` and `KINDS`, `SEARCH_DEPTH` (20), `HIT_KS`
  (`(1, 5)`), `EXPOSURE_DEPTH` (5), `MAX_KEY_FACTS` (5) and `GAP_FACT_PREFIX`.

### `scripts/score_answers.py`

- `AnswerScore` (frozen dataclass): `question`, `rank: int | None`, `response: QueryResponse`,
  `outcome: str`, `cause: str | None`, `stale_citation: bool`, `cited_expected: int`, with the
  property `is_correct`.
- `score_answer(question, retrieval, response, retrieval_limit, *, obsolete_rfcs) -> AnswerScore`:
  `retrieval` is a `Score`, or `None` exactly for an `out-of-corpus` question, otherwise it raises
  `ValueError`. `obsolete_rfcs` is the index's obsolete RFC numbers, for stale citations.
- `KindTotals` and `AnswerSummary` (frozen dataclasses), and `summarize(scores) -> AnswerSummary`.
- `id_width(questions)`, `format_header(width)`, `format_row(score, width)`,
  `format_totals(summary)` and `format_report(scores, summary)`: the printed table, as strings.
- `ScoringError`: a problem that stops scoring, ready to show.
- `model_digest(settings) -> str`: the installed model's digest from Ollama's `/api/tags`, or
  `"unknown"` if it has none. Raises `ScoringError`. `judge_answers` reuses it.
- `commit_state() -> tuple[str | None, bool | None]`: the commit and whether the working tree has
  changes, each `None` when `git` can't tell. `judge_answers` reuses it.
- `default_run_path(data_dir, now) -> str` and `question_record(score) -> dict[str, Any]`.
- `answer_provider(run) -> str` and `answer_model_label(run) -> str`: a run's provider from its first
  line, `ollama` when it records none, and the model as reports name it, `PROVIDER:MODEL` for a
  candidate. `judge_answers` reuses both.
- `check_answer_model(model, settings)`: the check request, with `CHECK_QUESTION` and
  `CHECK_PASSAGE`. Raises `ScoringError`.
- `main(argv=None) -> int`: the command line.
- Constants: the outcomes `CORRECT`, `WRONG_CITE`, `ABSTAINED`, `ANSWERED`, `REJECTED` and `ERROR`,
  the causes `RETRIEVAL` and `GENERATION`, `RUNS_FOLDER` (`eval-runs`) and `STOPPING_ERRORS`.

### `scripts/hosted_judge.py`

The hosted judges' providers and requests. `scripts.judge_answers` imports it, and
`scripts.answer_models` reuses its retry schedule and `redact`.

- `Provider` (frozen dataclass): `name`, `default_base_url` (`None` when there's no default),
  `base_url_env`, `key_env` and `reply_format`. `PROVIDERS` holds `mistral` (`MISTRAL_API_KEY`,
  `json_schema`), `qwen` (`DASHSCOPE_API_KEY`, `json_schema`, no default address) and `deepseek`
  (`DEEPSEEK_API_KEY`, `json_object`).
- `HostedSettings` (frozen dataclass): `provider`, `model`, `base_url`, `api_key` and
  `reply_format`, with the property `recorded_reply_format`, which names `json_object` as
  `json_object+format-line`. Its `repr` leaves out the key.
- `HostedJudgeError`: a provider that can't be used, or stopped answering.
- `resolve(provider, model, environ=None) -> HostedSettings`: the address, from the provider's
  variable or its default, and the key from the environment. Raises `HostedJudgeError` for an
  unknown provider, a missing address or a missing key.
- `strict_schema(schema)`, `request_body(settings, messages, schema)` and `redact(text, api_key)`:
  the request, with no temperature, reasoning effort or token limit, and the key taken out of text.
- `Reply` (frozen dataclass): `content`, `model`, the version the provider reported, and
  `input_tokens` and `output_tokens`, from the reply's `usage`, each `None` when not reported.
  `token_count(value) -> int | None` reads one count, `None` unless it is a whole number from 0.
- `chat(settings, messages, schema) -> Reply`: one judge request, retried. Raises `HostedJudgeError`. One
  private function makes its only network call, which tests replace.
- Constants: the reply formats `JSON_SCHEMA`, `JSON_OBJECT` and `JSON_OBJECT_WITH_FORMAT_LINE`,
  `FORMAT_LINE`, `TIMEOUT_SECONDS` (300), `RETRY_WAITS` (5, 20 and 60), `RETRY_AFTER_LIMIT` (120) and
  `RETRY_STATUSES` (429, 500, 502, 503, 504).

### `scripts/answer_models.py`

- `Provider` (frozen dataclass): `name`, `key_env` and `reasoning_keys`, the SDK settings a
  candidate's reasoning may use. `PROVIDERS` holds `anthropic` (`ANTHROPIC_API_KEY`), `openai`
  (`OPENAI_API_KEY`) and `google` (`GEMINI_API_KEY`).
- `Candidate` (frozen dataclass): `provider`, `model`, `reasoning`, `temperature`,
  `reasoning_allowance` and `fixed`, with `max_tokens(answer_tokens)`, the limit sent. `CANDIDATES`
  maps `(provider, model)` to each one.
- `CandidateError`: a candidate that can't be used as named, before anything is sent.
- `parse_answer_model(value)`, `candidate(provider, model)` and `resolve(value, timeout_seconds,
  environ=None) -> HostedModel`: `PROVIDER:MODEL` to a backend, refusing a provider not offered, a
  model not in `CANDIDATES` or not fixed, a setting the provider doesn't take, and a key that isn't
  set.
- `HostedModel(entry, api_key, timeout_seconds)`: an `AnswerModel`. `answer` builds the request with
  `anthropic_request`, `openai_request` or `google_request`, sends it through a client built by one
  private function, the one way to a provider, which tests replace, and reads the text, the reported
  version (kept as `version`), the input tokens and the billed output tokens. It retries on
  `hosted_judge.RETRY_WAITS`, raises `ModelUnavailableError` for a refusal or when the tries run
  out, with the key taken out by `hosted_judge.redact`, and `ModelResponseError` for a reply with no
  text.
- `recorded_settings(model, answer_tokens) -> dict[str, Any]`: the run file's `answer_*` fields.

### `scripts/judge_answers.py`

- `Judge` (frozen dataclass): `provider`, `model` and `version`, the version it was calibrated with:
  an Ollama digest, or the model version a hosted provider reported. `judge_label(provider, model)
  -> str` names a judge in output: the model alone for Ollama, otherwise the provider and the model.
  `compare_answer_models` reuses it.
- `FactVerdict` (frozen dataclass): `fact: str`, `verdict: str`, `reason: str`,
  `input_tokens: int | None = None` and `output_tokens: int | None = None`.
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
  `judge_question(question, run_answer, settings) -> JudgedQuestion`. `settings` is an Ollama judge's
  `ModelSettings` or a hosted judge's `hosted_judge.HostedSettings`.
- `check_hosted_judge(settings) -> str`: the check request, asking whether `CHECK_ANSWER` to
  `CHECK_QUESTION` states `CHECK_FACT`, and the model version the provider reported. Raises
  `JudgingError` for a reply that isn't a verdict.
- `read_run(path) -> tuple[dict[str, Any], list[RunAnswer]]`,
  `read_judged(path) -> tuple[dict[str, Any], dict[tuple[str, int], FactVerdict]]` and
  `read_sheet(path) -> dict[str, Any]`, each raising `JudgingError`.
- `select_questions(answers, by_id) -> tuple[list[tuple[RunAnswer, Question]], int]`.
- `CarriedGrades` (frozen dataclass): `path`, `sha256` and `entries`, the earlier verdicts by
  question ID and fact wording, with `verdict(question_id, fact, answer) -> str`, empty unless
  the answer is the same. `read_carried_grades(path) -> CarriedGrades` raises `JudgingError` for a
  sheet that isn't fully graded.
- `limit_questions(selected, answers, golden_ids, named)`: the named questions' entries and every
  named question with no facts to grade. `limited_sheet_error(path, sheet) -> str | None`: why
  `grades` and `compare` refuse a sheet limited to named questions or to a judged file's
  contradicted facts.
- `ContradictedFacts` (frozen dataclass): `path`, `sha256` and `facts`, the question ID and fact
  position of each fact a judged file graded contradicted. `read_contradicted(path, run_sha256,
  questions) -> tuple[ContradictedFacts | None, list[str]]` reads them, or every problem.
- `format_sheet(run_path, run_sha256, selected, carried=None, limited_to=None, contradicted=None)
  -> str`, `default_sheet_path(run_path, contradicted=False)`,
  `default_judged_path(run_path, judge_model)`, `file_sha256(path)` and `question_record(judged)`.
  `compare_answer_models` reuses `file_sha256`, `read_run` and `read_sheet`, and `compare_baselines`
  reuses `read_judged`, `read_sheet`, `is_judged` and `question_outcome`.
- `grade_run(sheet, selected) -> tuple[list[JudgedQuestion] | None, list[str]]`: each selected
  question's outcome from the hand grades, or `None` and every problem.
- `Grade` (frozen dataclass): `id`, `position`, `fact`, `hand`, `judge`, `reason`. `Comparison`
  (frozen dataclass): `grades`, with `agreed`, `contradictions`, `caught` and `passes`.
- `compare_grades(sheet, judged, questions) -> tuple[Comparison | None, list[str]]` and
  `format_comparison(comparison) -> str`.
- `id_width`, `format_header`, `format_row`, `format_totals` and `format_token_totals`: the printed
  table.
- `run_judge(args)`, `run_sheet(args)`, `run_compare(args)`, `run_grades(args)` and
  `main(argv=None) -> int`.
- Constants: `OLLAMA` (`ollama`), `DEFAULT_JUDGE` (`Judge("mistral", "mistral-large-4-0", "mistral-large-4-0")`), the verdicts `STATED`, `MISSING`, `CONTRADICTED`, `VERDICTS`
  and `JUDGE_ERROR`, the outcomes `CORRECT`, `PARTIAL`, `INCOMPLETE`, `WRONG`, `NOT_ATTEMPTED` and
  `OUTCOMES`, `JUDGED_ANSWER_OUTCOMES`, `JUDGE_SYSTEM_PROMPT`, `JUDGE_MAX_TOKENS` (200),
  `JUDGE_NUM_CTX` (4096), `GAP_VERDICTS`, `SHEET_HEADER`, `AGREEMENT_BAR` and `RECALL_BAR`.

### `scripts/compare_answer_models.py`

- `Entry` (dataclass): one judged run, with its label from `answer_model_label`, role (`candidate`
  or `reference`), run path and SHA-256, judge, golden set hash, each answerable question's
  verdicts, and the run's counts, median `generation_ms` and per-question tokens. `stated(question_id)`,
  `judge_error(question_id)` and `total_stated()`.
- `read_entry(path, role, questions) -> Entry` reads a judged file and the run it names, with
  `stored_path` turning a recorded path back into one to open. `check_same_judging(entries,
  golden_sha256)` refuses different judges or golden sets. Both raise `ComparisonError`.
- `Price` and `read_prices(path)`, and `cost_per_question(entry, price)`.
- `Test` (frozen dataclass): `leader`, `other`, the question IDs where the leader states `more` and
  `fewer`, those `left_out` for a judge error, and `answerable`, with `p_value` from
  `candidate_test.two_sided_sign_test_p`, `beats` and `deciding`. `sign_test(leader, other,
  answerable)` builds one.
- `leaders(candidates)` and `decide(candidates, costs, answerable, leading) -> Decision`: the
  winner and its basis, `quality` or `cost`, with the pool a cost win was chosen from.
- `apply_hand_grades(entries, sheets, questions)`, `ungraded_deciding(tests, entries, questions)`,
  `hand_check_sheets(decision, entries)` and `hand_check_sheet_path(run_path)`: the hand check.
- `format_measures`, `format_tests`, `format_decision` and `format_hand_check`: the report.
- `main(argv=None) -> int`: the command line.
- Constants: the roles `CANDIDATE` and `REFERENCE`, and the bases `QUALITY` and `COST`.

### `scripts/compare_baselines.py`

It imports the golden set's loader from `scripts.score_retrieval`, the outcome names from
`scripts.score_answers`, and `read_judged`, `read_sheet`, `is_judged` and `question_outcome` from
`scripts.judge_answers`.

- `BaselineError`: a problem with the files that stops the figures.
- `Ratio` (frozen dataclass): `count` and `total`. `Value` is a `Ratio` or a `float`, and `Verdicts`
  maps a question ID and fact wording to a verdict.
- `RetrievalRow` (frozen dataclass): `rank`, `trap` and `exposed`. `read_retrieval(path) ->
  dict[str, RetrievalRow]` reads a saved `score_retrieval` output.
- `Answer` (frozen dataclass): `id`, `outcome`, `cause`, `retrieval_rank`, `stale_citation`,
  `input_tokens` and `output_tokens`. `Run` (frozen dataclass): `path`, `sha256`, `header` and
  `answers`. `file_sha256(path)` and `read_run(path, sha256) -> Run`.
- `Golden` (frozen dataclass): `commit`, `path`, `sha256` and `questions`. `golden_of(run) ->
  Golden`.
- `Judged` (frozen dataclass): `path`, `sha256`, `header`, `run`, `verdicts`, `input_tokens`,
  `output_tokens` and `lacking_tokens`. `read_judged_run(path) -> Judged`.
- `HandCheck` (frozen dataclass): `verdicts`, `changed` and `ungraded`. `sheet_grades(path, sheet)`
  and `hand_check(judged, grades) -> HandCheck`.
- `Scope` (frozen dataclass): `questions`, `facts` by question ID, and `left_out`. `whole(questions)`
  and `common_part(previous, current) -> tuple[Scope, Scope]`.
- `check_ranks(run, scope, retrieval, retrieval_path)` and `measures(scope, run, retrieval,
  verdicts, by_kind=True) -> list[tuple[str, Value]]`.
- `format_value(value)`, `median(values)`, `format_table(headings, rows)` and `runs_table(figures)`:
  the printed tables.
- `Inputs` (frozen dataclass), `load(args) -> tuple[Inputs, list[str]]`, `report(inputs) -> str`
  and `main(argv=None) -> int`.
- Constants: `REPOSITORY`, the repository `git show` reads, `OUTCOMES` and `FACT_VERDICTS`.

### `scripts/compare_embeddings.py`

It imports the golden set's loader and scoring from `scripts.score_retrieval`, the test from
`scripts.candidate_test`, `RUNS_FOLDER` from `scripts.score_answers`, and `demote_obsolete`,
`named_rfcs`, `STATUS_AWARE` and `STATUS_SUFFIX` from `rfc_qa.retrieval.retriever`.
`scripts.count_tokens` imports its Ollama calls.

- `Variant` (frozen dataclass): `name`, `model`, `chunk_prefix`, `question_prefix`, `heading` (one of
  `HEADINGS`: `line`, `none`, `title`), `rfc_title`, `role` (`current`, `tested` or `information`)
  and `in_table`.
- `Fusion` (frozen dataclass): `name`, `first`, `second` and `role`.
- `VARIANTS` lists twelve variants and one fusion, in the order the tested ones are taken.
  `find_variant(name)` returns an entry, or the model `name` with no prefixes, and
  `selected_entries(names)` the entries to run.
- `heading_line(chunk, rfc_title=False)`, `chunk_text(variant, chunk)` and
  `question_text(variant, question)`: the texts embedded.
- `rank_chunks(question, chunks, vectors, depth=SEARCH_DEPTH) -> list[SearchResult]` and
  `fuse(first, second, depth=SEARCH_DEPTH) -> list[SearchResult]`.
- `Recovered` (frozen dataclass) and `recovered(keyword, scores) -> Recovered`: the keyword misses a
  ranking finds.
- `demote(results, question, obsolete)`: status-aware ranking, or the results unchanged when
  `obsolete` is `None`.
- `in_sequence(entries)` and `format_test(current, tested, information, out_of_sequence=())`: the
  test from `scripts.candidate_test`, with `VARIANTS` as the declared order and "candidate" as the
  noun.
- `Ollama`, `ModelInfo`, `model_info(ollama, model)`, `embed_call`, `embed_all` and
  `embed_questions`: its own Ollama calls, raising `ComparisonError` or `OllamaError`.
- `estimated_tokens(text)` counts each digit, word and punctuation mark, and
  `longest_chunk_tokens` embeds the `PROBED_CHUNKS` with the most, one at a time, to report the
  longest chunk in tokens.
- `ChunkVectors`, `chunk_vectors(...)`, `cache_path`, `read_cache` and `write_cache`: the vector
  cache.
- `format_header`, `format_section` and `format_comparison`: the report.
- `main(argv=None) -> int`: the command line.
- Constants: `CACHE_FOLDER`, `BATCH_SIZE` (32), `FUSION_K` (60), `MAX_CONTEXT` (8192) and
  `PROBED_CHUNKS` (32).

### `scripts/candidate_test.py`

The test both comparisons run against their current choice. `scripts.compare_embeddings` and
`scripts.compare_chunk_sizes` import it, and `scripts.compare_answer_models` imports its two-sided
test and `ALPHA`. It imports `Score` and `Summary` from `scripts.score_retrieval`.

- `CURRENT`, `TESTED` and `INFORMATION`: the roles. `PASS`, `FAIL` and `NOT_TESTED`: the verdicts.
- `Ranking` (frozen dataclass): `name`, `scores`, `summary` and `ms_per_question`.
- `sign_test_p(gained, lost)`, `GainsAndLosses` and `gains_and_losses(current, candidate)`: the
  one-sided exact sign test on the questions found in the first `NEAR_TOP`.
- `two_sided_sign_test_p(more, fewer) -> float`: twice the one-sided p-value of the larger count, at
  most 1, for `compare_answer_models`, which names no challenger in advance.
- `in_sequence(declared, selected)`: the tested entries, in declared order, up to the first not
  selected. `out_of_sequence_note(noun)` says why a later one is for information.
- `fixed_sequence(p_values, alpha=ALPHA)` and `guardrails(current, candidate)`: the sequence and
  the review triggers, a lower MRR or a higher trap rate.
- `Passed` (frozen dataclass) and `format_test(current, tested, information, out_of_sequence, *, noun,
  outcome)`: the report, with the outcome line from the caller when something passes.
- Constants: `ALPHA` (0.05) and `NEAR_TOP` (5).

### `scripts/compare_chunk_sizes.py`

It imports the golden set's loader and scoring from `scripts.score_retrieval`, the test from
`scripts.candidate_test`, and retrieves through `rfc_qa.retrieval.retriever.retrieve`. Nothing
imports it.

- `Size` (frozen dataclass): `chars` and `role`. `SIZES` lists 1,760 characters as current, 880
  and then 2,640 as tested, and 1,320 and 2,200 as information.
- `Index` (frozen dataclass) and `read_index(data_dir)`: an index's path, recorded
  `max_chunk_chars`, chunk count, metadata, RFCs and obsolete RFCs. A size not in `SIZES` is for
  information.
- `check_indexes(indexes)`: raises `ComparisonError` unless the indexes share every
  `SHARED_SETTINGS` value, their RFCs and their obsolete RFCs, each size appears once, and the
  current size is there.
- `score_index(index, questions, skipped, service) -> Scored`: retrieves each question as a query
  does by default, 20 deep, and scores it, with `distinct_sections` in the first 5 and the time per
  question.
- `choose(passed)`: the outcome, the passing size with the higher hit@5, the first in `SIZES`
  among equals.
- `format_header`, `format_totals`, `format_ranks` and `format_test`: the report.
- `main(argv=None) -> int`: the command line.

### `scripts/count_tokens.py`

It imports its Ollama calls from `scripts.compare_embeddings`, `embedding.document_text` for the
text ingestion embeds, and `answer_generator.passage_text` for the text the answer prompt shows.
Nothing imports it.

- `Counter` (frozen dataclass): a model, the text it's given and the call that counts it.
  `generate_tokens(ollama, model, text)` counts with `/api/generate`, raw, with `num_predict` 1.
- `count_all(counter, chunks)`: every chunk, one call each, in an order shuffled with
  `SHUFFLE_SEED`. `recount(counter, chunks, counts)`: the `RECOUNTED` (10) longest again, reporting
  any that differ.
- `Longest`, `longest(chunks, counts)` and `ratio(max_chunk_chars, tokens)`: the result, with the
  ratio rounded down to two decimal places.
- `main(argv=None, clock=time.perf_counter) -> int`: the command line.

### `scripts/export_openapi.py`

- `render_schema() -> str`: the schema of `create_app(memory_answers=MEMORY_ANSWERS)`, with answers
  without the RFCs on, as JSON with sorted keys, two-space indents and a final newline.
  `MEMORY_ANSWERS` is 1: the limit isn't in the schema.
- `main(argv=None) -> int`, `SCHEMA_COPY` (`web/openapi.json`), `REPO_ROOT` and `COMMAND`, the command
  the messages name.

### `scripts/container_entrypoint.py`

The image's entry point, run as `python3 container_entrypoint.py`.

- `Settings`: what it starts and how long it waits: `index_path`, `ollama_command`,
  `server_command`, `ollama_url`, `startup_timeout` (60), `stop_timeout` (35),
  `ollama_stop_timeout` (10) and `cgroup_root`. Tests give stand-in commands and shorter waits.
- `supervise(settings, environ=None) -> int`: runs the container until it's stopped or a process
  dies, and returns its exit status. `main(environ=None)` calls it with the defaults and the
  server command `is_public` chooses, or returns 2 for a bad `RFC_QA_PUBLIC`.
- `is_public(environ) -> bool`: whether `RFC_QA_PUBLIC` is `1`; `ValueError` for any value but
  `1`, `0` or empty. `PUBLIC_ENV` names it and `REGION_LIST` is the image's list.
- `Supervisor`: the steps of [Building and running the image](#building-and-running-the-image), as
  `run`, `start_ollama`, `load_model`, `start_server`, `serve`, `stop`, `reap` and `on_signal`.
- `server_command(web_dir, data_dir, public=False) -> list[str]`: `rfc-serve` on `0.0.0.0:8000`
  with the page, the data directory, `--memory-answers 0` and `--no-docs`, and with `public` the
  three visitor guards and `REGION_LIST`; never `--log-questions`.
- `cgroup_quota(root) -> float | None`, `cpu_limit(affinity, quota) -> int` and
  `thread_count(limit, machine_cpus) -> int | None`: the CPU limit and the threads Ollama gets.
- `ollama_environment(environ, host, threads) -> dict[str, str]`: Ollama's environment.
- `keeps_line(line) -> bool` and `OllamaLog(stream, output)`, with `tail(wait) -> list[str]`: the log
  filter and the last 20 lines.
- `StopRequested`, `StartupError`: raised while starting, by a signal and by a failure.
- `become_subreaper()`, `say(message)`.

### `scripts/check_image_index.py`

Run while the image is built, as `check_image_index.py INDEX LIST DIGEST RFCS RFC_LIST`; exits 1 with
a message for each failed check, and 2 with the usage when it isn't given five arguments.

- `read_index_list(text) -> dict[str, str]`: the SHA-256s a list allows, each with its
  description. Raises `ValueError` for a malformed line or a hash listed twice.
- `check(index, index_list, digest) -> list[str]`: the reasons an index may not be built in: it's
  missing, unlisted, the list is unreadable, or it records another digest.
- `read_rfc_list(text) -> dict[str, str]`: each listed `rfcN.txt` with its SHA-256. Raises
  `ValueError` for a malformed line or a name listed twice.
- `check_rfcs(index, rfcs, rfc_list) -> list[str]`: the reasons the RFC files may not ship: there
  are none, one isn't named `rfcN.txt`, one's hash isn't listed under its name, the list is
  unreadable, or the files aren't exactly the RFCs the index holds, by `list_rfcs`.
- `sha256_of(path) -> str`, `main(argv=None) -> int`.

### `scripts/rust_notices.py`

Run by hand when a part with Rust in it moves, as `python -m scripts.rust_notices IMAGE [--out DIR]`.
It writes `docker/licenses/rust/` from a built image and the archives it downloads, each checked by
hash. Exits 1, writing nothing, if a check fails. It isn't in the image.

- `read_image(image) -> dict`: the SBOMs, and the rustc commits and versions in the native modules,
  read by the image's Python with no network.
- `required_crates(sboms) -> list[Crate]`: the required crates.io crates, merged. Raises
  `ValueError` for a crate without one SHA-256 or with two.
- `toolchains(modules) -> list[Toolchain]`: each distinct rustc. Raises `ValueError` for a module
  without exactly one commit and one version. The image's tests use these three.
- `Crate(name, version, sha256, license)` and `Toolchain(version, commit)`: named tuples.
- `build(crates, chains, fetch) -> dict[str, bytes]`: every file to write, the same bytes each run.
  Raises `ValueError` for a wrong hash or commit, or a crate with no licence file other than the one
  exception.
- `document(title, texts) -> bytes`: each text once, under everything it came from.
- `download(url) -> bytes`, `main(argv=None, read=read_image, fetch=download) -> int`.

### `web/src`

- `api/client.ts`: `ask(question) -> Promise<AskResult>`, which never rejects; `AskResult`, one of
  `{kind: "answer", answer}`, `{kind: "apiError", id, code, message}` and `{kind: "unreachable"}`;
  `Answer`, the `AnswerBody` fields the page reads; `Citation` and `ErrorCode`, from the generated
  `api/schema.d.ts`; `isAnswer(value)`, the type guard on a body; `canAsk(question)`, not blank and
  at most `MAX_QUESTION_CHARS` (500) code points, as `questionLength` counts them, the way Python
  counts; and `QUERY_URL` (`/api/query`).
- `api/client.ts`, for answers without the RFCs: `withoutRfcsPath(answer) -> string | null`, the
  answer's `without_rfcs_url` when it is found and the path is its own route;
  `askWithoutRfcs(path, queryId) -> Promise<WithoutRfcsResult>`, which never rejects;
  `WithoutRfcsResult`, one of `{kind: "memoryAnswer", answer}`, `ApiError` and `Unreachable`;
  `MemoryAnswer`, the `MemoryAnswerBody` fields the page reads; and `isMemoryAnswer(value)`.
- `api/client.ts`, for the corpus: `fetchCorpus(signal) -> Promise<CorpusRfc[] | null>`, which never
  rejects; `CorpusRfc`, the generated `CorpusRfcBody`; `isCorpus(value)`; and `CORPUS_URL`
  (`/api/corpus`).
- `App.tsx`: `App`, the page, `WAITING_MESSAGE` and `PAGE_TITLE` ("RFC Answer Service").
- `components/Corpus.tsx`: `Corpus({rfcs})`, the summary and the list; `corpusSummary(rfcs)`;
  `families(rfcs)`, in alphabetical order; `familyName(family)`, in capitals; and `WHICH_RFCS`.
- `components/QuestionForm.tsx`: `QuestionForm({question, waiting, onChange, onAsk})`, with the
  characters-left hint from `HINT_FROM_CHARS_LEFT` (50) characters left.
- `components/Answer.tsx`: `Answer({answer})` and `paragraphs(text)`, which splits at blank lines.
- `components/Sources.tsx`: `Sources({citations})` and `sourceLabel(citation)`, the link text.
- `components/ErrorNotice.tsx`: `ErrorNotice({failure, heading})`, with `QUESTION_FAILED` as the
  default heading, and `UNREACHABLE_MESSAGE`.
- `components/WithoutRfcs.tsx`: `WithoutRfcs({comparison, busy, onAsk})`, the button and what it
  brings back; `Comparison`, its `none`, `waiting` or `done` status; and the page's texts for it,
  `ASK_WITHOUT_RFCS`, `WITHOUT_RFCS_WAITING`, `WITHOUT_RFCS_HEADING`, `WITHOUT_RFCS_NOTICE`,
  `CUT_OFF_NOTE` and `WITHOUT_RFCS_FAILED`.
- `examples.ts`: `EXAMPLES`, each an `Example` with a `kind` and a `question`.

## Key decisions

| Decision | Why | Assumption to revisit | Status | Last reviewed | Source |
|---|---|---|---|---|---|
| RFCs come only from rfc-editor.org plaintext, verified by `Content-Length` and the RFC number in the header | The canonical source is authoritative and already plaintext. It publishes no checksum, so these checks catch truncation and wrong documents | rfc-editor.org keeps serving `rfc<n>.txt` with a `Content-Length` header, and still publishes no checksum | Current | v0.1.0 | [add-rfc-downloader design](openspec/changes/archive/2026-11-07-add-rfc-downloader/design.md) |
| `corpus.toml` records number, family and title, and no status | A manifest is easy to review. Cover pages vary too much to read titles from. Status needs its own source of truth | Status-aware retrieval still hasn't been built, and the 59 RFCs and their obsolete pairs still match the RFC Editor's index | Review needed: status is now read from each RFC's `Obsoletes:` header at ingestion and stored in the index | v0.2.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| Section headings are found by shape and by section order, with fixed lists of unnumbered titles | Order rejects numbered lists without a rule per era. Tested against all 59 RFCs, with a fixture for each layout | The corpus uses only the four layouts sampled, and no new RFC breaks the order or title rules | Current | v0.1.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| Chunk size is a character limit derived from `ingest.toml`, so ingestion doesn't need Ollama | Keeps ingestion, tests and CI free of a model service, and keeps the hard ceiling apart from the tunable target | No embeddings are made yet. Once they are, `max_tokens` should be checked against Ollama and `truncate: false` passed | Review needed: ingestion now embeds every chunk through Ollama, checks `max_tokens` against the context Ollama reports and passes `truncate: false`, so it needs Ollama. The chunk size is now set directly as `max_chunk_chars`, and checked against `max_tokens` with the embedding model's ratio | v0.2.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| `chars_per_token` is 1.6 | The lowest ratio measured across every chunk, rounded down, because dense ASCII tables reached 1.67 | Same corpus and embedding model, and dense tables still justify smaller chunks for everything | Review needed: `chars_per_token` is now the embedding model's ratio only, 1.4 as measured for `embeddinggemma` by counting every chunk at five sizes, and the answer model has its own `llm.ollama.chars_per_token` in `query.toml` | v0.1.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| Chunks split at paragraphs, then lines, with no overlap, and IDs like `rfc9110-s15.5.1-p0` derived from the document | Overlap adds near-duplicate text. Document-derived IDs are readable and stable for citations | The golden set doesn't show a need for overlap or semantic chunking, and nothing outside stores chunk IDs that a format change would break | Review needed: the golden set and retrieval scoring now exist, so the need for overlap can be measured | v0.1.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| SQLite FTS5 with BM25 for keyword search, in one index file | One file, BM25 built in and no new dependency. `rank_bm25` needs a dependency and loads everything into memory | Local Chroma still lacks BM25, as of chromadb 1.5.9, and FTS5 is present in every Python build used | Review needed: queries now rank by vector similarity with `sqlite-vec` in the same file, and FTS5 serves only the `keyword` and `hybrid` methods | v0.1.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| The retrieval boundary is `build_index` and `search`, with all SQL in `keyword_index.py` | Keyword, vector and hybrid search differ in inputs and scores, so a generic database interface wouldn't fit. A formal interface waits for a second backend | Only one retrieval backend exists | Review needed: `keyword_index` now also exposes `list_sections` and `read_section_texts` for evaluation, so the boundary is wider than `build_index` and `search` | v0.1.0 | [add-rfc-ingestion design](openspec/changes/archive/2026-11-07-add-rfc-ingestion/design.md) |
| Ollama's `/api/chat` is called directly with `requests`, using a JSON schema for structured output | One request, no new dependency, and the spike showed the schema produces valid JSON reliably | Ollama's structured output stays reliable for the configured model, and its API keeps the `format` field and duration fields | Review needed: the package now answers through Anthropic's SDK by default, with `output_config` and the answer's strict JSON Schema, and calls `/api/chat` only when `llm.provider` is `ollama` | v0.1.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| Passages are labeled `P1` to `Pn`, and code maps cited labels back to chunks | The only format where good answers cited correctly in the spike. Full IDs broke good answers | `llama3.2` remains the model. A citation proves retrieval, not support, and invented answers can cite real labels | Review needed: `claude-haiku-5-5` is now the default model, answering with the same labels and prompt | v0.1.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| Not found is a success, and an answer with no valid citations is treated as not found | The system worked correctly, and step 2 can score not found separately from failures | Callers and evaluation still treat not found as an outcome rather than an error | Review needed: `answer_rejected` now marks a not-found response whose answer was rejected, and answer scoring counts it apart from abstentions. Not found now means the passages answer no part of the question: a partly answered question is found, and its answer says which part the passages don't answer | v0.1.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| The prompt budget is checked before the model call, using `target_chunk_tokens` from the index, and a `prompt_eval_count` at `num_ctx` fails the query | Ollama shortens an over-long prompt without an error, so the service must not answer from a partial prompt | The 512-token allowance covers the instructions and question, and Ollama still truncates silently and reports `prompt_eval_count` | Review needed: the budget now counts each passage as the index's `max_chunk_chars` divided by `llm.ollama.chars_per_token`, the answer model's ratio, since `target_chunk_tokens` no longer exists. Each provider now has its own ratio and limit: Ollama's measured `llm.ollama.chars_per_token` against `num_ctx`, and for Anthropic a bound of 1.0 against `max_prompt_tokens`, 100,000, where no silent truncation happens | v0.1.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| `QueryErrorCode` values are retired when removed, never reused or renumbered, since the v0.1.0 release | Once a release exists, callers outside the repository can depend on the values. Before v0.1.0 no outside caller did, so values were renumbered to stay consecutive | Callers outside the repository may store or compare the numeric values, so the codes stay part of the public interface | Current | v0.2.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| Ollama loads the model on demand, and a load of at least 500 ms marks a cold start | A preliminary check would add a call to every query, and the request already reports its load time | Measured loads stay far from 500 ms: about 2 ms warm and 4,852 ms cold. `keep_alive` stays at Ollama's default | Review needed: by default the answer comes from Anthropic's API, which has no load time, so a cold start is reported only for an Ollama answer model | v0.1.0 | [add-answer-generation design](openspec/changes/archive/2026-11-07-add-answer-generation/design.md) |
| `scripts/update_architecture.py` enforces the pinned model by checking `modelUsage` after a headless run | A skill's `model` field fails open when a policy blocks the model, and a fallback model can take over | Claude Code skills still can't refuse to run on a model mismatch. A helper model may still appear in `modelUsage`, but with less output | Superseded by [simplify-architecture-updates](openspec/changes/archive/2026-12-05-simplify-architecture-updates/design.md) | v0.1.0 | [add-architecture-generator design](openspec/changes/archive/2026-11-07-add-architecture-generator/design.md) |
| Each change updates `ARCHITECTURE.md` in its own pull request, and the `update-architecture` skill checks the whole file against the code before each release, on any model | The file stays close to the code between releases, and its changes are reviewed with the code that caused them. A pinned model forced a full regeneration whenever model IDs changed | Each change's task for the file is done honestly, so a release check finds little drift. A large diff at release means changes are missing their updates | New | - | [simplify-architecture-updates design](openspec/changes/archive/2026-12-05-simplify-architecture-updates/design.md) |
| The library raises one family of exceptions, `RfcQaError` in `errors.py`, and never prints. `query()` maps four subclasses to the existing `QueryErrorCode` values, and each command reports an error once with `report_error` | A caller can catch every failure in one place or one kind with `except`. A single class with a code attribute would tie the errors to `QueryErrorCode`, and caller bugs stay `TypeError` and `ValueError` | The only callers of `download_rfc`, `build_index`, `read_metadata` and `search` are in this repository, and no failure other than the four mapped subclasses can happen in a query | Current | v0.2.0 | [consistent-error-handling design](openspec/changes/archive/2026-11-20-consistent-error-handling/design.md) |
| The default configuration ships inside the package in `src/rfc_qa/config/`, is read through `importlib.resources`, and a selected configuration directory must provide every file | One copy of the defaults, which works from a regular install outside a checkout, without a context manager around every command | pip installs the package as files on disk, so `str()` of a packaged file is a real path in error messages | Current | v0.2.0 | [run-outside-checkout design](openspec/changes/archive/2026-11-20-run-outside-checkout/design.md) |
| The data directory defaults to `platformdirs.user_data_dir("rfc-qa", appauthor=False)`, can be changed only by `--data-dir`, `data_dir` or `RFC_QA_DATA_DIR`, and always holds `index.db` | A query from any working directory finds the index, and the platform rules for macOS and Windows are easy to get wrong by hand | `platformdirs` stays small, typed and free of dependencies. CI runs only on Linux, so the macOS and Windows defaults are untested | Current | v0.2.0 | [run-outside-checkout design](openspec/changes/archive/2026-11-20-run-outside-checkout/design.md) |
| Configuration is TOML, read by the standard library's `tomllib` through one reader, `paths.read_toml`, with validation in code and no schema library | Every setting can carry a comment in the file, and a malformed file is reported with its line and column, with no new dependency | The library never needs to write configuration, because `tomllib` has no writer, and no JSON fallback is needed because the project isn't deployed | Current | v0.2.0 | [toml-config design](openspec/changes/archive/2026-11-20-toml-config/design.md) |
| The gitleaks version is pinned once, as the pre-commit hook's `rev`, and CI's `secrets` job downloads that release and checks its checksum | One version for the commit hook and CI, so a change that bumps the hook changes CI in the same commit | gitleaks keeps publishing a `linux_x64` archive and a checksums file under the same names for each release | Current | v0.2.0 | [add-secret-scanning design](openspec/changes/archive/2026-11-19-add-secret-scanning/design.md) |
| The golden set is `eval/golden.toml`, one `[[question]]` table per question, with five kinds, and questions about an earlier version are `version-specific` rather than `direct` | TOML allows a banner comment and is easy for the owner to edit. A separate kind keeps step 3's trade-off visible: pushing obsolete RFCs down fixes traps but can bury the answers to these questions | Later changes keep reusing the format without changing it, and 40 questions give totals precise enough to read, given that one question moves hit@1 by a few points | Review needed: the format gains the `partial` kind, its `gap` field and up to five key facts, and the set grows to 100 questions | - | [add-golden-question-set design](openspec/changes/archive/2026-11-23-add-golden-question-set/design.md) |
| A result matches a label only by exact section, ranks count chunks rather than sections, and scoring searches 20 deep | Prefix matching would count a large parent section as correct for every subsection. Counting chunks makes hit@5 mean the section was among the passages the model sees | `retrieval.limit` stays at the number of chunks sent, and section numbers in the index stay stable enough that labels don't go stale | New | - | [add-golden-question-set design](openspec/changes/archive/2026-11-23-add-golden-question-set/design.md) |
| `replaced_by` names the RFC with the latest publication month among those whose `Obsoletes:` header names the obsolete RFC, with a tie going to the lowest number | Anyone can apply the rule from the headers alone, and two labelers agree. Following the section's subject would make every label a judgment call | Nothing reads `replaced_by` in scoring yet, and it's checked only in review, not against the headers | New | - | [expand-golden-question-set design](openspec/changes/archive/2026-11-25-expand-golden-question-set/design.md) |
| `GenerationResult` and `QueryResponse` gain `answer_rejected: bool`, leaving `found`, `answer` and `citations` as they were | Existing callers see no change, and a blank found answer to an out-of-corpus question isn't scored as a correct abstention. A three-way outcome in place of `found` would break callers | Callers only need to know that an answer was rejected, not its text | New | - | [score-answer-citations design](openspec/changes/archive/2026-11-28-score-answer-citations/design.md) |
| Answer scoring gets each question's retrieval rank from its own search, and blames retrieval for a miss when the rank is above `retrieval.limit` | Search is deterministic and `query()` sends the first `retrieval.limit` results of the same search, so `query()` needs no evaluation hooks | `query()` keeps searching exactly as `search` does with the same query text, and a second search per question stays cheap next to generation | Review needed: answer scoring and `query()` now both retrieve through `retriever.retrieve`, by vector search with status-aware ranking, rather than `search` | - | [score-answer-citations design](openspec/changes/archive/2026-11-28-score-answer-citations/design.md) |
| Each answerable question lists one to three key facts in the golden set, each tied to an expected section and a quote checked against the index, and a judge grades each fact in its own call | Facts tied to sections are reviewable like labels and drawn from the answering text. Short answers can't fairly be held to more. One call per fact keeps a small judge from blurring verdicts | Answers stay short, and claims outside the key facts are left ungraded | Review needed: a question can now list up to five key facts, and a `partial` question's gap is graded as one more fact | - | [score-answer-correctness design](openspec/changes/archive/2026-12-02-score-answer-correctness/design.md) |
| A judge is used by default only after passing calibration against hand grades of a committed run, with the bar fixed in code at 85% agreement and 80% contradiction recall; until then `DEFAULT_JUDGE` is `None` | A fixed bar can't be passed by moving it, and judging saved runs lets every judge grade the very same answers | The hand grades are accurate, the calibration run holds enough contradicted facts to measure recall, and calibration is repeated when the judge model or its digest changes | Review needed: the bar is now measured on the v0.4.0 rescore's 259 hand-graded facts, 24 of them contradicted, and a judge must pass it in two runs. A hosted judge, which has no digest, is calibrated again when the provider reports a new model version | v0.4.0 | [score-answer-correctness design](openspec/changes/archive/2026-12-02-score-answer-correctness/design.md) |
| Status-aware ranking is on by default: after any method, a stable partition of the first 20 results moves passages from obsolete RFCs below current ones, unless the question names the RFC, with status read from each RFC's `Obsoletes:` header at ingestion | All 9 trap questions sent the model obsolete passages. One setting, with no factor to tune, cut stale exposure from 9/9 to 2/9 and raised hit@5 from 22/33 to 25/33 under a rule fixed before measuring | Questions about an older version name its RFC rather than only its version, such as "TLS 1.2", and the corpus's `Obsoletes:` headers stay the source of truth for status | New | - | [add-status-aware-ranking design](openspec/changes/archive/2026-12-05-add-status-aware-ranking/design.md) |
| Queries rank chunks by vector similarity with `embeddinggemma`, each chunk embedded with its heading in the title field of the model's document prompt (`title: <heading> \| text: <text>`) and each question after `task: search result \| query: `, and the vectors are kept in the index file with `sqlite-vec`, searched by an exact scan | On 80 answerable questions, with status-aware ranking, it found 8 questions in the first 5 that `nomic-embed-text` missed and lost 1, which passes the exact sign test fixed beforehand (p = 0.020): hit@5 60/80 against 53/80. The owner accepted its trap rate of 2/16 against 1/16. `sqlite-vec` keeps one file, built by the same atomic replace, for one small package, and an exact scan breaks ties by chunk ID, so a deeper retrieval extends a shallower one | The 80 questions that chose it represent real questions, the corpus stays small enough for an exact scan to be fast, `embeddinggemma` stays installed with the same digest, and its 622 MB and 17.0 ms a question (on an RTX 4090) fit the cloud node. It's under the Gemma Terms of Use, and users pull its weights through Ollama, so nothing here redistributes them | Review needed: the index now uses `embeddinggemma` with the heading in the title field, chosen by the test in compare-more-embeddings. The owner confirmed at the v0.5.0 check that there will be no GPU node in the cloud, so the 17.0 ms a question measured on an RTX 4090 doesn't hold where it will be served. Also, the image ships the weights and the service is treated as hosted under the Gemma Terms of Use, so the assumption that nothing here redistributes them no longer holds | v0.4.0 | [compare-embedding-models design](openspec/changes/archive/2026-12-04-compare-embedding-models/design.md), [add-vector-search design](openspec/changes/archive/2026-12-04-add-vector-search/design.md), [compare-more-embeddings design](openspec/changes/archive/2026-12-09-compare-more-embeddings/design.md), [switch-embedding-model design](openspec/changes/archive/2026-12-09-switch-embedding-model/design.md) |
| The index records how its chunks were embedded (model, digest, dimensions, prefixes and heading setting), and a query embeds its question from those values, through the Ollama in `query.toml`, failing when Ollama's digest differs; so `rfc-ingest` requires Ollama | A model named in two files could disagree, and a mismatch would give wrong rankings rather than an error. The digest check is a local call of a few milliseconds | One Ollama serves both the answer and embedding models, and its `/api/tags` keeps reporting digests | Review needed: the index now also records the heading setting, which a query doesn't read because a question's text doesn't depend on it. Ollama now serves only the embedding model by default, from its own `[ollama]` section, and the answer model too only when `llm.provider` is `ollama` | v0.4.0 | [add-vector-search design](openspec/changes/archive/2026-12-04-add-vector-search/design.md), [switch-embedding-model design](openspec/changes/archive/2026-12-09-switch-embedding-model/design.md) |
| `query()`, `rfc-search` and the scoring scripts retrieve only through `retriever.retrieve`, which names the method it ranks by | The scores then describe what a query does, and a change to the ranking changes both together. A test can replace `retriever.retrieve` once and see all three follow it | Only a script that compares methods side by side, `compare_embeddings`, ranks on its own | Current | v0.4.0 | [share-retrieval-entry-point design](openspec/changes/archive/2026-12-04-share-retrieval-entry-point/design.md) |
| Hybrid search is a named method, fusing the first 20 of vector and keyword search with k = 10 and vector weight 2, but not the default | The best of a grid fixed in advance reached hit@5 23/33, short of the 25/33 the rule required to switch, so vector search stayed the default | The golden set's 33 answerable questions can't separate the two, so the comparison is worth repeating once the set grows | Review needed: the golden set grows to 80 answerable questions | v0.4.0 | [add-hybrid-search design](openspec/changes/archive/2026-12-05-add-hybrid-search/design.md) |
| Chunks hold at most 1,760 characters, kept after comparing five sizes from 880 to 2,640, each in its own index, by an exact one-sided sign test on hit@5 in a fixed order, 880 then 2,640 | 880 characters found 2 questions in the first 5 that 1,760 missed and lost 6 (p = 0.96), which ended the sequence before 2,640, which gained 1 and lost 1. The two sizes measured for information did no better: 1,320 gained 1 and lost 6, and 2,200 gained 1 and lost 1 | The 80 answerable questions represent real questions, and overlap and section merging, which weren't tested, don't change which size is best. Both models' ratios were measured at all five sizes, so a later re-chunk to any of them needs no new count while the models stay the same | New | - | [choose-chunk-size design](openspec/changes/archive/2026-12-11-choose-chunk-size/design.md) |
| The answer judge is hosted, from a fourth model family: `mistral-large-4-0`, called directly at Mistral through `requests`, with its vendor's default reasoning, no temperature and no token limit, and it is the default judge | No local judge passed calibration. A judge from a family that no answer candidate comes from never grades its own vendor, and every candidate gets the same judge. It passed on the v0.4.0 rescore in both runs: agreement 224/259 and 227/259, contradiction recall 21/24 in each, with one reported version | The provider keeps serving the calibrated version under the same model ID, a calibration on `llama3.2`'s short answers holds for the longer answers of the cloud candidates, and run-to-run changes, 23 of 259 verdicts between the two runs, stay small beside the differences being measured | Review needed: in the v0.5.0 baseline the owner's hand check overturned 10 of the 11 facts the judge graded contradicted in Haiku 5.5's answers, so its contradicted verdicts don't carry over from the calibration on `llama3.2`'s answers | - | [calibrate-hosted-judge design](openspec/changes/archive/2026-12-12-calibrate-hosted-judge/design.md) |
| The cloud answer model is Anthropic's `claude-haiku-5-5`, with thinking disabled at effort low, chosen from each vendor's small, fast tier by facts stated, with cost as the tie-breaker, under a two-sided exact sign test at p ≤ 0.05 | It stated 131 of 274 facts, against 96 for `gpt-5.4-mini` and 77 for `gemini-3.5-flash-lite`, and beat both: more facts on 28 questions and fewer on 7 (p = 0.0005), and more on 32 and fewer on 3 (p < 0.0001). The owner's hand grades of the 346 deciding facts confirmed both wins. It is also the cheapest, $0.00031 a question at list prices, against $0.00147 and $0.00063 | The 80 answerable questions represent real questions, the prompt written for `llama3.2` doesn't favor one candidate, and each vendor's lowest reasoning setting is what it would serve. Anthropic keeps serving `claude-haiku-5-5` at the reported version, at $0.10 and $0.50 per million input and output tokens for prompts up to 100K tokens. Declining out-of-corpus questions, outside the rule, is tuned on it in change 9 | New | - | [compare-cloud-models design](openspec/changes/archive/2026-12-13-compare-cloud-models/design.md) |
| The package answers through Anthropic's SDK with `claude-haiku-5-5` by default, chosen by `llm.provider`, with an `[ollama]` section for the embedding service and a table per provider under `[llm]`. Anthropic's prompt budget is a 1.0 characters-per-token bound against a 100,000-token limit. The SDK's two retries handle a busy API, and a declined answer fails as an invalid response | The compared model answers on the path it was measured on, the same request, and Ollama stays available to answer locally. The bound holds without a tokenizer to measure, and the limit keeps every prompt within the lower price tier. One error code for any answer that can't be used keeps callers' handling unchanged | The key stays in `ANTHROPIC_API_KEY` only, the SDK keeps its retry behavior, and the corpus stays mostly ASCII, so a token never covers less than one character | New | - | [switch-answer-model design](openspec/changes/archive/2026-12-13-switch-answer-model/design.md) |
| A question the passages answer only in part is answered in part, with the part they don't answer said in the answer's prose. The prompt asks for it, and neither the answer schema nor `QueryResponse` has a field for it | Haiku 5.5 declined such questions whenever the missing part was their main point. With the new prompt, 14 of 16 `partial` questions state their gap, against 10, chosen by a bar fixed beforehand over three runs per setting, with out-of-corpus declines and key facts as guards. Prose changes nothing for callers, and the judge already scores it | Callers don't need the unanswered part apart from the answer, and the prompt, measured only on `claude-haiku-5-5`, works the same way for the Ollama model. The partial rule doesn't ask for citations, and Haiku cites partial answers anyway, so none is rejected | New | - | [answer-partial-questions design](openspec/changes/archive/2026-12-14-answer-partial-questions/design.md) |
| `rfc-serve`'s API calls `query()` unchanged, and sends a failure as a status, the error code's name and one fixed message per code, with `query()`'s detailed message only in the request log under the request's ID | One code path answers the commands, the library and the API, so the scores describe what a visitor gets. A detailed message can name paths, configuration and a provider's reply | `QueryResponse` keeps carrying everything a page needs, and a fixed message per code is enough for a visitor to act on | Review needed: an optional route now calls the model without `query()` | - | [add-http-api design](openspec/changes/archive/2026-12-15-add-http-api/design.md) |
| The API is built on FastAPI and served by uvicorn, both in an optional `api` extra; `rfc-serve` is installed either way and imports them only when it runs | FastAPI validates requests and publishes the OpenAPI schema from the same Pydantic models, and Pydantic already comes with `anthropic`. The extra keeps a plain install, and the other commands, free of a web server | The web UI and Docker steps install the extra, and FastAPI's default pool of 40 worker threads stays larger than the 32 questions `rfc-serve` allows at once | Review needed: `GET /api/corpus` now reads the index in a worker thread without a slot, so corpus reads, which have no cap, share the threads beyond the 32 slots with the readiness checks | - | [add-http-api design](openspec/changes/archive/2026-12-15-add-http-api/design.md) |
| Every question has a deadline, 30 s by default, and takes one of a fixed number of slots, 8 by default, with no queue; a question that times out keeps its slot until its thread finishes, and `rfc-serve` states the longest that can take at startup | A thread can't be cancelled, so freeing the slot at the deadline would let hung work pile up without limit. Turning a question away at once keeps every request short while a dependency hangs | Each call's configured timeout bounds it, and Anthropic asks for short waits between tries, since the SDK obeys `Retry-After` with no cap. The bound is 421.5 s with the packaged settings | Review needed: a `Retry-After` over 8 s is no longer waited, so the bound no longer assumes short waits and is now 436 s; it still assumes each call ends within its timeout, which a trickling reply can outlast; and since bound-model-call, Anthropic's whole call has a deadline, so the bound is 270 s and assumes only that each Ollama call ends within its timeout | - | [add-http-api design](openspec/changes/archive/2026-12-15-add-http-api/design.md) |
| The request log records each visitor's question as typed, with its length, outcome and timings | Reading the first logs needs the questions, while only the owner runs the server | The server isn't public; to be decided again before step 8's public link | Superseded by [harden-server](openspec/changes/archive/2026-12-18-harden-server/design.md) | - | [add-http-api design](openspec/changes/archive/2026-12-15-add-http-api/design.md) |
| `rfc-serve` logs no question's text unless started with `--log-questions`: a question's length, placeholders for a typed path or method, a bug as types and frames, and a provider's message cut to 300 characters with an exact quote of the question replaced | A public link's log would otherwise keep what visitors type, and the path, the method, bug messages and debug logs carried it to the output besides the question field. A provider's message is kept, since only it tells a spent budget from a bad request | No provider's error paraphrases or quotes part of a question, abuse can be handled from volume and cost without its content, and bugs can be found from types and frames | New | - | [harden-server design](openspec/changes/archive/2026-12-18-harden-server/design.md) |
| A baseline is three answer runs reported by their medians, with retrieval scored once and checked against each run's ranks, and only the judge's `contradicted` verdicts checked by hand; it is compared with the previous baseline on the questions and facts both golden sets share, worked out by `scripts/compare_baselines.py` from committed files | Haiku's run-to-run variation, about 10% of facts stated, needs more than one run, and three is the least that gives a median. The audit found the judge's bias in `contradicted` verdicts, and calibration measured the rest; a full sheet would be about 245 entries a run against 4 to 7 contradicted facts. Every figure can be checked by running one command | Retrieval stays deterministic for a given index and embedding model, the judge's `stated` and `missing` verdicts on Haiku's answers stay as reliable as calibration on `llama3.2`'s answers measured, and three runs aren't too noisy to compare | New | - | [record-baseline-v0-5-0 design](openspec/changes/archive/2026-12-14-record-baseline-v0-5-0/design.md) |
| A citation's link follows a rule from its RFC and section numbers and isn't stored, and its `obsolete` mark is the index's corpus-only status, read before the model is called | No rebuild, download or check at query time, and a fix to the rule needs no new index. 3,077 of the 3,264 sections open at the section, and the rest at the top of the document. The mark agrees with what status-aware ranking uses, and a failed read costs no paid call | The RFC Editor keeps `rfc<n>.html` and its `section-` and `appendix-` anchors, and the corpus holds the replacement of each obsolete RFC in it | New | - | [add-citation-links design](openspec/changes/archive/2026-12-15-add-citation-links/design.md) |
| An answer without the RFCs has its own path, `answer_without_rfcs` and an API route that is off unless `rfc-serve --memory-answers N` turns it on, with found answers' questions and the count of at most N calls kept in the server process's memory | `query()` and what it sends stay as measured, removing the feature is deleting code, and the limit is exact without storage. One number is both the switch and the limit, and can't change while the server runs | One server process, a server that isn't public, and answers that are for information only. To be decided by step 6: ship or disable it | New | - | [add-answer-without-rfcs design](openspec/changes/archive/2026-12-15-add-answer-without-rfcs/design.md) |
| The web page is served by `rfc-serve --web-dir` from a directory, not built into the wheel, behind a mount at `/` that never matches `/api`, with a content security policy of `'self'`; its API types are generated from a committed copy of the server's schema | The Python package stays free of Node, and step 7's image builds the page with Node and points the flag at it. One origin needs no CORS. Excluding `/api` keeps each route's 405 and the API's 404 body. The schema copy lets a Python test and the `web-quality` check catch drift between the page and the API | Starlette keeps matching routes in order with partial matches for a wrong method, `StaticFiles` keeps refusing paths that leave its directory, and a Vite build keeps needing no inline script | New | - | [add-web-page design](openspec/changes/archive/2026-12-15-add-web-page/design.md) |
| Answers without the RFCs are offered through `without_rfcs_url` in every answer, the route's path for a found answer while they're on and `null` otherwise, and the page trusts the path only when it is the shown answer's own route | The page needs no knowledge of how the server was started, and the answer body has one shape in both modes, so one schema copy, exported with the route on, types the page. The server builds the path from the route's own template. Checking the path keeps the page from posting anywhere else | The page and the API keep sharing an origin with no path prefix, and the route keeps taking no body | New | - | [add-answers-without-rfcs-to-page design](openspec/changes/archive/2026-12-15-add-answers-without-rfcs-to-page/design.md) |
| The runtime dependencies, including those from the `api` extra and every indirect one, are locked to exact versions in `requirements.txt`, generated by `uv pip compile --universal`, while the package declares ranges | The image and the tests run the same versions, and an upgrade is a diff. Installing needs only pip, and installing the library doesn't force the lock on another environment | uv keeps producing a universal file that pip installs, releases refresh the lock often enough for security fixes, and file hashes aren't needed | Review needed: at the v0.7.0 upgrade uv's universal lock chose `jiter` 0.21.0, which has no distribution pip installs on Python 3.14, so `jiter` is held at 0.19.0 | - | [pin-runtime-dependencies design](openspec/changes/archive/2026-12-16-pin-runtime-dependencies/design.md) |
| One `linux/amd64` image holds the page, the API, the index and Ollama for the CPU, run by a Python supervisor that loads the model before serving, drains the server on a stop, and ends the container when either process dies | One image is what step 8 deploys, tested as it runs. A supervisor in `scripts/` is covered by the project's lint, strict types and tests, which a shell script with `tini` isn't, and supervisord or s6-overlay would add a dependency and still need the loading step written. Ollama ignores a container's CPU limit, so its threads are set to it: pinned to 2 cores, its default 16 threads gave no answer in 45 s, against 47 ms | Ollama keeps passing `LLAMA_ARG_THREADS` to its runner and runs without its GPU libraries, a cloud shows its CPU limit through affinity or the cgroup, and an answer finishes within the 35 s the server gets after a stop | New | - | [add-docker-image design](openspec/changes/archive/2026-12-16-add-docker-image/design.md) |
| The weights are pinned by SHA-256, with the manifest committed, and the image accepts only an index listed in `docker/index.sha256`, or a list given, that records the weights' digest | A tag can move, and the registry won't serve a manifest by digest. A matching digest alone doesn't prove an index, since a fixture index has the same one, so the index is also pinned by its own hash, listed only after it scores the golden set | The registry keeps serving each file by its hash, the listed index stays the one that scored hit@5 61/80, and the Gemma Terms of Use allow the image as a hosted service | New | - | [add-docker-image design](openspec/changes/archive/2026-12-16-add-docker-image/design.md) |
| The browser test runs Chromium in an image built from `docker/browser/` on Microsoft's Playwright image, pinned by digest, with the `playwright` driver locked by hash, on the image tests' internal network | The Playwright image has the browser and its libraries but not the driver, and a container with no internet can't install it when it runs, so a build adds it once. Docker then keeps the browser off the internet, as it does every other container in these tests, and nothing comes from Playwright's own servers or goes on the host. `pytest-playwright` on the host would add an unpinned browser download and need a container with the internet to reach | The Playwright image keeps leaving out the driver and keeps a browser build matching its tag, and one browser test is enough | New | - | [add-browser-test design](openspec/changes/archive/2026-12-16-add-browser-test/design.md) |
| The image ships each RFC its index holds, whole and unmodified as the RFC Editor publishes it, from a named build context, checked against SHA-256s in `docker/rfcs.sha256` and against the index's RFCs | The index holds every line of each RFC without its copyright notice and authors. A whole, unmodified RFC carries both, and is the copy the IETF's terms allow with no further condition. Storing the notices in the index instead would change it and its hash, and need notices parsed from first pages that vary by era. Only hashes are committed, so no RFC text enters the public repository | The RFC Editor's plain text stays the form ingestion downloads, and the corpus changes only with a new listed index | New | - | [credit-rfc-text design](openspec/changes/archive/2026-12-17-credit-rfc-text/design.md) |
| The image is private, inside the owner's boundary: only registries and buckets in the owner's accounts, read only by the owner, the deploy workflow, the runtimes and those registries' and runtimes' service agents, with no copy to anyone else until GPL and LGPL source can go with it. It carries the licence and notice files of what's compiled in and the header notices one recorded review found, and its tests fail when a reviewed part moves | A push inside that boundary is treated as not distributing the image, so it needs no source beside it. The service agents can't be left out, as Cloud Run pulls with one. The notices ship anyway, and only as far as the review went, since a committed scanner would need a long allowlist | Treating that push as not distribution is a reading and not a certainty. Nobody else needs a copy, the providers' agents stay as narrow as they are, and the review missed nothing that matters | New | - | [settle-terms design](openspec/changes/archive/2026-12-18-settle-terms/design.md) |
| The service runs on Google Cloud Run in a Google Cloud project of its own, with only the services it needs turned on, from an image built outside Google Cloud, and stays private by IAM, reached through `gcloud run services proxy`, until the public deploy | Every service turned on can bring a service agent, and only the registry's and the runtime's agents may read the image, so Cloud Build and Container Scanning stay off and a new project's defaults are turned off. IAM keeps the service private without a VPC network, and the proxy lets the owner use the page | Cloud Run's front end, its spend cap and its default grants behave as change 3 measured them, and the organization keeps the Compute Engine default account from getting Editor | New | - | [first-private-deploy design](openspec/changes/archive/2026-12-21-first-private-deploy/design.md) |
| The call to Anthropic has a deadline on the whole call, `llm.anthropic.deadline_seconds` (30 s), every try and wait included, timed from the call's start, enforced by running it on the SDK's async client inside `asyncio.timeout_at`, in an event loop of its own in the worker thread; each try's timeout is 15 s | The SDK's timeout limits each wait on a connection, so a reply that trickled a byte every 20 s held a slot for 624 s on Cloud Run, past the stated bound. Cancelling an async call closes its connection on any platform, which a watchdog closing a socket from another thread doesn't, and the deadline belongs to the model, so the server, the CLI and the evaluations share it | Cancelling the SDK's async call closes its connection, and a 15 s try and 30 s call are long enough for Haiku's answers, the slowest on record 5.5 s | New | - | [bound-model-call design](openspec/changes/archive/2026-12-21-bound-model-call/design.md) |
| A visitor's address is the last entry of the request's only `X-Forwarded-For` header, which Cloud Run appends, taken by the application with `--behind-proxy`; with two headers or a last entry that isn't an address there is none, and uvicorn is told not to read the header | Cloud Run keeps whatever the visitor wrote before its own entry, so only the last is trustworthy. Only one forged header was measured, so a second header is treated as unknown rather than guessed at | Cloud Run appends exactly one entry, last, to a single header, and adds no geolocation header | New | - | [guard-public-link design](openspec/changes/archive/2026-12-21-guard-public-link/design.md) |
| The visitor guards, the address, the region check and the per-visitor limits, are in the application, each off by default, and the image turns all three on with one switch, `RFC_QA_PUBLIC=1`; any other value but `0` or empty stops the container | Kept in the app, they're tested without a cloud and work on any host behind such a proxy. One switch means a public service can't be left with one guard off, and a typo can't leave it unguarded | One instance, or few, so in-memory counts of 5 a minute and 30 a day per address or IPv6 /64 are enough to bound a visitor's spend | New | - | [guard-public-link design](openspec/changes/archive/2026-12-21-guard-public-link/design.md) |
| Questions are answered only for the United States and Canada, by a list of ranges built from DB-IP's IP to Country Lite database (CC BY 4.0), committed to the repository and refreshed when the owner chooses | The audience is there. A committed list needs no download in the build or CI, no bucket and no lookup at run time, and the page credits DB-IP as its licence asks | A month-old free database places addresses well enough to keep out casual use from elsewhere; VPNs and errors are accepted | New | - | [guard-public-link design](openspec/changes/archive/2026-12-21-guard-public-link/design.md) |
| A release deploys from a `v*` tag on `main`, approved by the owner in the `release` environment, through Workload Identity Federation to a deploy account limited to that repository's ID, environment and tags, with every action pinned by SHA and every identifier an environment secret | No cloud credential is stored anywhere a leak could reach. The owner's approval and the tag rule keep anyone else from deploying, and masked identifiers keep the public log from naming the project | GitHub's OIDC claims, environment rules and rulesets keep working as they do, and the deploy account's roles stay narrow enough that it can't read a key or change who may invoke a service | New | - | [deploy-to-cloud-run design](openspec/changes/archive/2026-12-23-deploy-to-cloud-run/design.md) |
| Each release is proven on a smoke service with the guards off, then deployed to the public service as a revision with no traffic, checked at its tag's URL, and only then given the traffic; a deploy never changes ingress or invoker grants, and stops when the public service is shut down | A broken image or a guard that's off never serves a visitor, and a shutdown by the owner outlasts any tag. The candidate costs at most one extra instance during its check | Cloud Run accepts the service's ID token at a tag's URL, and keeps the request path's `X-Forwarded-For` behaviour change 3 measured | New | - | [deploy-to-cloud-run design](openspec/changes/archive/2026-12-23-deploy-to-cloud-run/design.md) |
| The checks that depend on where the caller is, a served address answered and the sixth question in a minute limited, run from the owner's address through the proxy, while the runner checks only what holds anywhere | GitHub doesn't promise where its runners are, and from an unserved address the limit can't be reached, since the region check comes first | The owner runs the check at each release from an address in the US or Canada | New | - | [deploy-to-cloud-run design](openspec/changes/archive/2026-12-23-deploy-to-cloud-run/design.md) |

---

Checked against the code for release v0.7.0.
