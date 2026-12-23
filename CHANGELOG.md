# Changelog

[Back to README](README.md)

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[semantic versioning](https://semver.org/spec/v2.0.0.html). Each change adds its entry under
[Unreleased], and a release turns that section into the version's, as described in
[Releasing](docs/releasing.md).

## [Unreleased]

### Added

- `rfc-serve --no-docs`, which turns off the API's pages at `/docs` and `/redoc` and keeps
  `/openapi.json`. The image now sets it.
- `rfc-serve --log-questions`, for local use, which puts questions' text, bugs' whole tracebacks and
  providers' messages as they came back in the log, and leaves `ANTHROPIC_LOG` to the SDK. The image
  never sets it.
- The image carries the notices of what's compiled into it: CPython's, `mongo-driver`'s, those of
  the Rust in `pydantic_core` and `jiter`, and the notices in source files' headers that a recorded
  review found, with that review's method and limits. Its tests fail when those parts move.
- [Cloud Run](docs/cloud-run.md), a guide to deploying the image privately on Google Cloud Run by
  hand: the project and the only services it keeps on, the spend cap, the registry, the runtime
  account and the key's secret, checking every grant before a push, the deploy, reaching it through
  `gcloud run services proxy`, and why a service pointed at a stand-in never has the real key.
- `llm.anthropic.deadline_seconds` in `query.toml`, 30 by default: the most the whole call to
  Anthropic may take, every try and every wait between tries included. When it passes, the call is
  cancelled, its connection closed, and the question fails as `MODEL_UNAVAILABLE`, naming the
  setting. It applies to `rfc-serve`, `rfc-query`, scoring and answers without the RFCs alike.
- Three visitor guards for a server open to anyone, each off by default, as
  [Visitor guards](docs/api.md#visitor-guards) describes: `rfc-serve --behind-proxy` takes a
  visitor's address from the last entry of a single `X-Forwarded-For` header; `--region-list FILE`
  answers questions only for addresses in a list of ranges; and `--visitor-limits` allows each
  visitor, an IPv4 address or an IPv6 /64, 5 questions a minute and 30 a day. The server says at
  startup which are on.
- Two error codes: 403 `REGION_NOT_SERVED` and 429 `RATE_LIMITED`, with `Retry-After`. The schema
  lists both whether or not the guards are on, and the request log has the outcomes `refused` and
  `limited`, with no address.
- `/ready`'s `guards`, which says whether each visitor guard is on, without changing `ready`.
- The image's switch `RFC_QA_PUBLIC=1`, which turns on all three guards. Any value but `1`, `0` or
  empty stops the container before anything starts.
- The list of the places served, the United States and Canada, committed in `docker/countries/` and
  shipped in the image, built from DB-IP's IP to Country Lite database by
  `scripts/build_country_list.py`. The page and the image's licences credit DB-IP.
- A deploy to Cloud Run on each release: pushing a `v*` tag on `main` and approving it in the
  `release` environment builds the image with the index from a private bucket, proves it on a
  smoke service, and checks the public service's new revision before it takes any traffic. It signs
  in through Workload Identity Federation, with no stored credential, and never changes who may
  reach a service, so it doesn't undo a shutdown. [Cloud Run](docs/cloud-run.md#a-release) and
  [Releasing](docs/releasing.md) describe it.
- `scripts/check_deploy.py`, the deploy's checks of a running service: the smoke service's cited
  answer, the public service's guards, and, from the owner's own address through the proxy, the
  per-visitor limit. It needs only Python's standard library, and prints no answer, address or URL.
- `scripts/prune_images.py`, which chooses the registry's images a deploy deletes: all but the
  newest three, never one in use.

### Changed

- `rfc-serve` starts uvicorn with `proxy_headers=False`, so uvicorn no longer takes a client's
  address from `X-Forwarded-For` sent from loopback or from `FORWARDED_ALLOW_IPS`. Only
  `--behind-proxy` reads that header.

- The image, the index and the RFC files may be pushed or uploaded to the owner's private registries
  and buckets, which only the owner, the deploy workflow, the runtimes and the providers' service
  agents for those may read. [Docker](docs/docker.md) gives the rule. A public registry stays
  forbidden.
- **Breaking:** `/healthz` is now `/health` and `/readyz` is `/ready`, without aliases. Change any
  probe or script that asks at the old paths.
- **Breaking:** the request log's `question` is `null`, and `question_chars` still has its length.
  Its `path` is `(unknown)` and its `method` `(other)` unless the API knows them, and a bug is
  logged as types and frames without messages, only in the request log. Read `question_chars`, or
  start the server with `--log-questions` where you need the text or whole tracebacks.
- A retry wait of more than 8 seconds that Anthropic asks for isn't waited: the question fails at
  once, in `rfc-serve`, `rfc-query` and scoring alike. The bound `rfc-serve` states at startup is
  436 seconds with the packaged settings, from 421.5, and now states its condition.
- Ollama's error messages are cut to 300 characters, as Anthropic's are, and with `-vv` a keyword
  search logs the length of its text in place of the text.
- The [roadmap](docs/roadmap.md#step-8-cloud--cd) scopes step 8: a public service on Google Cloud
  Run that answers questions from the US only, with a monthly budget and an end date of 2027-12-31
  at the latest, and a deploy to Azure Container Apps that is tested and torn down at each release.
- Step 8 of the [roadmap](docs/roadmap.md#step-8-cloud--cd) has a new change 4, a hard deadline on
  a model call, since the first deploy found that a reply that trickles holds a question's slot past
  the 436 s bound. The later changes move up one.
- [Cloud Run](docs/cloud-run.md) sets up CD once by hand: a second project for the bucket of the
  index and its RFCs, a runtime account and key for each of the smoke and public services, the
  deploy's account and federation, the `release` environment and the tag rule, and checking the
  guards from your own address. The public key is made by hand in the Claude Console, since
  Anthropic's Admin API can't create keys, rather than by CD.
- Step 8 of the [roadmap](docs/roadmap.md#step-8-cloud--cd) splits CD in two: change 6 deploys to
  Cloud Run, and change 7 adds the Azure proof. Going public becomes change 8 and the release
  change 9.
- **Breaking:** `llm.anthropic.timeout_seconds` is 15 by default, from 60, and limits each try's
  wait for a connection or data, under the new deadline on the whole call. A `query.toml` without
  `llm.anthropic.deadline_seconds` is refused: add it. The bound `rfc-serve` states at startup is
  270 seconds with the packaged settings, from 436: two Ollama calls of 120 s and the 30 s deadline.

### Removed

- Ollama's copy of GCC's `libgomp` from the image. It came without its licence, and nothing used it.

### Fixed

- The image's licence index said Ollama's archive doesn't include Ollama's licence. It's inside
  `GO_LICENSE`.
- A long `Retry-After` from Anthropic held a question's slot for as long as it asked, however long
  that was, and a failure claimed three tries when fewer were made.
- A reply from Anthropic that trickled in, a byte at a time within each wait's timeout, held a
  question's slot for as long as it trickled, past the bound `rfc-serve` states.
- A question's text could reach the server's output other than as the log's `question`: in a typed
  path or method, a bug's message as the request log, asyncio or uvicorn printed it, a provider's
  error, a search's debug line, or the Anthropic SDK's own log. Unless `--log-questions` is given
  none holds it now, except where a provider's error paraphrases or quotes part of a question.

## [0.7.0] - 2026-12-17

### Added

- A `Dockerfile` that builds one private image answering questions on a CPU: the page, the API, an
  index, and Ollama with the embedding model, every download pinned. The build accepts only an index
  listed in `docker/index.sha256`, or in a list you give, embedded with the image's weights. The
  container loads the model before serving, finishes the questions in flight when stopped, and ends
  if either process dies. It carries the Gemma Terms of Use and the licences of what it ships. It
  isn't published anywhere, and an image with the real index is built only on the owner's machine.
  See [Docker](docs/docker.md).
- A CI check, `image`, that builds the image with an index of the test fixtures and tests it running
  with no internet beside a fake Anthropic. It needs no key and never publishes the image. To run
  its tests locally, set `RFC_QA_IMAGE`, as [Contributing](CONTRIBUTING.md#running-the-tests)
  describes.
- The page's build writes `licenses.txt`, the licences of the packages bundled into it, which
  `rfc-serve --web-dir` serves at `/licenses.txt`. See [The web page](docs/web.md#serving-the-built-page).
- A browser test among the image's tests: headless Chromium opens the page the image serves, asks a
  question, and checks that the answer appears with a source linked to the RFC Editor's page, with
  no console error and no request to another origin. The browser runs in an image the test builds
  from `docker/browser/`, on the same network with no internet, and the answer comes from the fake
  Anthropic, so it makes no paid call. Its first build pulls about 1 GB. See
  [Docker](docs/docker.md#testing-the-image).
- The image ships the RFCs its index was built from, each one whole and unmodified with its
  copyright notice and authors, in `/usr/share/doc/rfc-qa/rfcs/`. The build needs them as
  `--build-context rfcs=DIR`, and accepts only files listed in `docker/rfcs.sha256`, or in a list you
  give, that are exactly the index's RFCs. See [Docker](docs/docker.md#building-it).
- The page credits the IETF beside its notice that answers can be wrong: the passages come from
  RFCs published by the IETF, each under its own copyright notice.

### Changed

- The [roadmap](docs/roadmap.md) replaces step 10, optional Kubernetes, with an MCP server that
  uses the RFC QA service, and lists the decisions that server needs.
- Development installs and CI use an exact version of every runtime package, from `requirements.txt`,
  and the tests fail when it's incomplete or out of step. After pulling, run
  `pip install -r requirements-dev.txt` again. [Contributing](CONTRIBUTING.md#dependencies) explains
  how to upgrade a package, and each release upgrades them all. Installing the package still accepts
  ranges of versions.
- The [roadmap](docs/roadmap.md#step-7-docker) describes step 7's image, one private image with the
  index, Ollama and the embedding model inside, and the step's four changes.
- The [roadmap](docs/roadmap.md#step-7-docker) marks the image complete, says that keeping it
  private doesn't settle the embedding model's terms, and adds the decisions it leaves: how the
  RFCs' text may be shipped and credited, the site's terms of use, Anthropic's supported countries,
  and each provider's stop grace period. The v0.7.0 release waits on the first.
- The [roadmap](docs/roadmap.md#step-7-docker) marks step 7's browser test complete.
- The [roadmap](docs/roadmap.md#step-7-docker) marks step 7 complete. An image built with the real
  index, scored inside the container with no network, matched
  [the v0.5.0 baseline](docs/baselines.md#v050): hit@5 61/80.
- The README's License section says that the quotes in `eval/` are excerpts of RFCs, which the MIT
  License doesn't cover.

### Fixed

- The README no longer says that every RFC excerpt in the repository is under the IETF Trust's
  terms in BCP 78, which may not cover all of them. The excerpts in the test fixtures and the golden
  set are credited to the IETF, with each RFC's copyright notice listed in
  [the fixtures' notices](tests/ingestion/fixtures/NOTICES.md) and
  [the golden set's notices](eval/RFC-NOTICES.md).

## [0.6.0] - 2026-12-15

### Added

- Judged files record the tokens each judge call used, and judging prints their totals, so a paid
  judge's cost can be worked out from a run. See [Evaluation](docs/evaluation.md#the-judged-file).
- `judge_answers sheet --contradicted JUDGED` writes a grading sheet of only the facts a judged file
  graded contradicted, to check the judge's contradicted verdicts by hand. See
  [Evaluation](docs/evaluation.md#a-sheet-of-the-judges-contradicted-facts).
- `scripts.compare_baselines` works out a baseline's figures from its committed runs: each run's,
  their medians, and the comparison with the previous baseline on the questions and facts both
  golden sets share. See [Evaluation](docs/evaluation.md#comparing-baselines).
- The v0.5.0 baseline in [Baselines](docs/baselines.md#v050), with its three Claude Haiku 5.5 answer
  runs, their judged files, the owner's hand check of the judge's contradicted verdicts and the
  retrieval scores in `eval/baselines/v0.5.0/`. The medians are hit@5 61/80, 60/80 answers citing an
  expected section, 20/20 out-of-corpus questions declined, and 25/80 answers stating every key fact,
  with 153 of 239 facts stated. The hand check kept 1 of the judge's 11 contradicted verdicts. On the
  questions both golden sets share it compares with the v0.4.0 rescore, whose retrieval scores are now
  in `eval/baselines/v0.4.0/` too.
- An HTTP API, served by the new `rfc-serve` command with the `api` extra:
  `pip install 'rfc-qa[api]'`. `POST /api/query` answers a question the way `rfc-query` does, with
  its citations and five timings. A question the RFCs don't answer comes back as an answer with
  `found` false, not an error. An error is a status, a code and a fixed message, and its detail goes
  only to the request log. Every request has an ID, in the body and the `X-Request-ID` header. A
  question waits at most 30 seconds, and at most 8 are worked on at once, with the next turned away
  as busy. A body over 16 KiB is turned away before it's read whole. `/healthz` and `/readyz`
  report health without a paid call. A JSON request log records
  each question, its outcome and its timings. See [The HTTP API](docs/api.md).
- Each citation has a link, `url`, to the cited text at the RFC Editor, and `obsolete`, whether
  another RFC in the corpus has replaced its RFC. Both are in the library's `Citation`, the API's
  answers and the run files answer scoring writes. A link opens at the section where the page has
  an anchor for it, and otherwise at the top of the document. The index needn't be rebuilt. See
  [Using the library](docs/library.md#asking-a-question).
- Answers without the RFCs, for information: the configured model's answer to a question from its
  memory alone, with no passages, system prompt or answer format. They have no sources, aren't
  checked and may be wrong. In the library it's `rfc_qa.memory_answer.answer_without_rfcs`. In the
  API it's switched off by default: `rfc-serve --memory-answers N` adds
  `POST /api/query/{id}/without-rfcs`, which answers a found answer's question by that answer's ID
  for 15 minutes, with at most N model calls in one run of the server. Each call may be paid. See
  [The HTTP API](docs/api.md#answers-without-the-rfcs).
- A web page, "RFC Answer Service", to ask the indexed RFCs a question in a browser, in `web/`. It
  shows the answer as text with its sources as links, marks a source whose RFC is obsolete, shows a
  declined answer as an answer and an error's message with its request ID, and offers four example
  questions. See [The web page](docs/web.md).
- On the web page, a found answer can be compared with the same model's answer without the RFCs, by
  a button under its sources, when the server runs with `--memory-answers`. That answer is labelled
  as unchecked and from memory alone, with no sources, and is shown as plain text, with any Markdown
  left as written. See [The web page](docs/web.md#what-the-page-shows).
- `GET /api/corpus` lists the RFCs in the index the server uses: each one's number, title, family,
  link at the RFC Editor, and the RFCs in the corpus that obsolete it. It's read from the index on
  each request and never calls a model. See [The HTTP API](docs/api.md#the-corpus).
- The web page says what its answers come from, such as "Answers come from 59 RFCs on HTTP, TCP and
  TLS.", with a "Which RFCs?" list of the RFCs by family, each linked, and an obsolete one naming
  what replaces it. See [The web page](docs/web.md#what-the-page-shows).
- Each API answer carries `without_rfcs_url`: the path to post to for its answer without the RFCs,
  or `null` when the server has them switched off or the answer wasn't found. A client uses it
  instead of building the path. See [The HTTP API](docs/api.md#answers-without-the-rfcs).
- `rfc-serve --web-dir DIR` serves a built page from `DIR` at `/`, beside the API on the same
  address. The API's routes always come first, and the page's files are sent with a content security
  policy that keeps the page to its own origin. Without the flag nothing changes. See
  [The HTTP API](docs/api.md#serving-the-page).
- For contributors: the web page's lint, format, type check and tests, run by `npm run check` in
  `web/` and by two new CI checks, `web-quality` and `web-test`. A copy of the API's schema,
  `web/openapi.json`, written by `python -m scripts.export_openapi`, gives the page its types, and a
  test and `web-quality` fail when the copy or the types fall behind the API. See
  [Contributing](CONTRIBUTING.md#the-web-pages-checks).

### Changed

- `rfc-query` prints each source's link on a line below it, and ends an obsolete source's line with
  `[obsolete]`. A script that reads its `Sources:` list now finds two lines for each source.
- **Breaking:** creating a `rfc_qa.query.Citation` now needs `url` and `obsolete`. Code that only
  reads citations is unaffected.

## [0.5.0] - 2026-12-14

### Added

- The v0.4.0 baseline in [Baselines](docs/baselines.md): retrieval, citation and answer correctness
  scores for the v0.4.0 release, with its answer run and the owner's hand grades of all 88 key facts
  in `eval/baselines/v0.4.0/`, compared with the v0.3.0 baseline.
- v0.4.0 rescored on the 100-question golden set in [Baselines](docs/baselines.md), the starting point
  for the rest of roadmap step 4, with its answer run and the owner's hand grades of all 259 graded
  facts in `eval/baselines/v0.4.0/`.
- The embedding comparison and the hybrid search settings measured again on the 100-question golden
  set, in [Evaluation](docs/evaluation.md#measured-again-on-80-questions), with a test that tells a
  difference from noise. `nomic-embed-text` stays the embedding model, and vector search stays the
  default method.
- More embedding models and settings measured as queries run, with status-aware ranking, in
  [Evaluation](docs/evaluation.md#testing-more-candidates). Three candidates were tested in a fixed
  order with an exact sign test, and the rest measured for information. `embeddinggemma` with each
  chunk's heading in its prompt's title field passes, finding 60 of 80 answers in the first 5 against
  53. The owner accepted that it falls for one more stale-citation trap (2 of 16 against 1). The
  comparison script now applies status-aware ranking, fuses two models, times question embedding and
  reports the test.
- `scripts/compare_chunk_sizes.py`, which compares indexes that differ only in chunk size on the
  golden set, as queries retrieve, and tests sizes against the current one with the embedding
  comparison's test. [Choosing the chunk size](docs/evaluation.md#choosing-the-chunk-size) describes
  it.
- `scripts/count_tokens.py`, which counts every passage in the embedding model's tokens and in the
  answer model's, to measure each model's characters per token on the corpus.
- Hosted answer judges: `scripts.judge_answers judge` takes `--judge-provider`, `mistral`, `qwen` or
  `deepseek`, besides the default `ollama`, and calls the provider directly with the key from its
  environment variable, as [Hosted judges](docs/evaluation.md#hosted-judges) describes. A check
  request before the first fact confirms the key, the model and the reply.
- Calibration results on the v0.4.0 rescore's 259 hand-graded facts, in
  [Evaluation](docs/evaluation.md#calibration-results). Mistral's `mistral-large-4-0` passed in both
  of two runs, with agreement of 224 and 227 out of 259 and 21 of 24 contradictions caught in each.
- `scripts.score_answers --answer-model PROVIDER:MODEL`, which has a hosted model, at `anthropic`,
  `openai` or `google`, answer the golden set through `query()` in place of the configured model, as
  [Scoring a hosted candidate](docs/evaluation.md#scoring-a-hosted-candidate) describes. Each provider
  is called through its vendor's SDK, installed by `requirements-dev.txt` only, with the key from its
  environment variable, and only the candidates fixed in `scripts/answer_models.py` are accepted.
- `scripts/compare_answer_models.py`, which chooses among judged candidate runs by facts stated, with
  cost as the tie-breaker, under a two-sided exact sign test, and checks a quality win against hand
  grades, as [Comparing answer models](docs/evaluation.md#comparing-answer-models) describes.
- `scripts.judge_answers sheet --question ID`, repeatable, which writes a grading sheet holding only
  the named questions, for the hand check of a comparison of answer models.
- The cloud answer model comparison, in
  [Choosing Claude Haiku 5.5](docs/evaluation.md#choosing-claude-haiku-55). Anthropic's
  `claude-haiku-5-5` stated 131 of 274 facts, against 96 for OpenAI's `gpt-5.4-mini` and 77 for
  Google's `gemini-3.5-flash-lite`, and beat both by the test. The owner's hand grades of the
  deciding questions confirmed it. It is also the cheapest per question. The package still answers
  with `llama3.2` until the next change switches it.

### Changed

- Five golden questions are revised in `eval/golden.toml`, where a correct answer from the corpus was
  graded wrong or a question had two right answers, and two facts a complete answer doesn't need are
  removed, taking the set from 274 graded facts to 272. Results from before used the earlier set:
  see [The kinds of question](docs/evaluation.md#the-kinds-of-question).
- Golden questions can list up to five key facts instead of three, each stating one claim, as
  [Adding a question](docs/evaluation.md#adding-a-question) describes.
- A new `partial` kind of golden question tests a question the RFCs answer only in part. Its `gap`
  names the part they don't, and is graded as one more fact, `stated` when the answer says it can't
  answer that part: see [Gap facts](docs/evaluation.md#gap-facts).
- Answer scoring counts a stale citation when a `stale-trap` answer cites any section of an RFC the
  index records as obsolete, not only a section the question labels. Runs scored earlier keep the
  values they recorded.
- The [roadmap](docs/roadmap.md) adds a web UI step before Docker, a React single-page application
  served by the HTTP API. Cloud + CD deploys to two cloud providers and ends with a public link in
  the README. A GPU node is ruled out for the cloud model by cost, and the decisions left for later
  are listed, each with the step it is due by.
- The golden set grows from 40 questions to 100: 16 of each answerable kind, including 16 `partial`
  questions, and 20 `out-of-corpus`. Facts that stated more than one claim or carried a qualifier
  are split or trimmed, and `rfc5246-replaced` now asks "Why was TLS 1.2 replaced?". Scores on the
  new set aren't comparable with earlier baselines.
- [Evaluation](docs/evaluation.md) gives the measured length of a 100-question answer run, about a
  minute, and no longer estimates how long a judge takes.
- Ingestion embeds every passage with `embeddinggemma` instead of `nomic-embed-text`, with each
  passage's heading in the title field of the model's prompt. Retrieval finds an expected section in
  the first 5 passages for 60 of 80 answerable questions, against 53, as
  [Switching to embeddinggemma](docs/evaluation.md#switching-to-embeddinggemma) shows. Run
  `ollama pull embeddinggemma`, then `rfc-ingest` to rebuild the index. An index built before keeps
  working until it's rebuilt.
- **Breaking:** a custom `ingest.toml` needs the new `embedding_model.heading` setting: `line` to
  embed each passage's heading on a line before its text, as before, or `title` to put it in the
  model's title field.
- Passages stay at most 1,760 characters long. Five sizes from 880 to 2,640 characters were compared,
  each in its own index, as [Five sizes on 80 questions](docs/evaluation.md#five-sizes-on-80-questions)
  shows. 880 characters, tested first, found fewer answers in the first 5 passages than 1,760, which
  ended the test, and no size measured for information did better. The index doesn't need rebuilding.
- **Breaking:** in `ingest.toml`, `max_chunk_chars`, the most characters a passage may hold, replaces
  `target_chunk_tokens`. A file that still sets `target_chunk_tokens` fails with a message saying so.
  To keep the same passages, set `max_chunk_chars` to the old `target_chunk_tokens` x
  `chars_per_token`, 1,760 for the old defaults. `chars_per_token` is now the embedding model's own
  ratio, measured again for `embeddinggemma`.
- **Breaking:** a custom `query.toml` needs the new `llm.chars_per_token`, the answer model's
  characters per token, which the check that the passages fit the context window now uses. Copy the
  packaged value for `llama3.2`. An index built before this change keeps working.
- A judged file records the judge's provider in `judge_provider`. A hosted judge's file also records
  the model version the provider reports, its address and its reply format, and has no digest.
  Judged files written earlier read as Ollama judges.
- `scripts.judge_answers judge` uses `mistral-large-4-0` at Mistral when neither `--judge-model` nor
  `--judge-provider` is given, which needs `MISTRAL_API_KEY` set. A local judge still runs with
  `--judge-model`.
- A run file records the answer model's provider in `answer_provider`, `ollama` for the configured
  model. A hosted candidate's run also records the version the provider reports, its reasoning
  setting, temperature and output limit, and has no digest. Runs written earlier read as Ollama runs.
- **Breaking:** `rfc-query` and `query()` answer with Claude Haiku 5.5 through Anthropic's API by
  default, which needs `ANTHROPIC_API_KEY` set. Set `llm.provider = "ollama"` in `query.toml` to
  answer locally with `llama3.2`, as before. The `anthropic` package is now a dependency.
- **Breaking:** `query.toml` has a new layout. Ollama's address and timeout move to an `[ollama]`
  section, `[llm]` names the provider and the answer length limit, and each provider has its own
  table, `[llm.anthropic]` and `[llm.ollama]`, both checked on every load. Copy the packaged file
  and change what you need, as [Query settings](docs/configuration.md#query-settings) describes.
- A default answer scoring run answers with the configured model, Claude Haiku 5.5 unless
  `query.toml` says otherwise, and records its provider, version and settings as a hosted
  candidate's run does. `scripts/count_tokens.py` counts with the Ollama answer model in
  `[llm.ollama]`.
- A question the indexed RFCs answer only in part now gets an answer to that part, saying what the
  RFCs don't cover, instead of not found. Not found now means they answer no part of it. With Claude
  Haiku 5.5, 14 of 16 such golden questions state what's missing, against 10, as
  [Partly answered questions](docs/evaluation.md#partly-answered-questions) shows.

### Fixed

- `scripts/compare_embeddings.py` reports the longest passage in tokens correctly. It missed
  passages of long numbers, such as RFC 7541's Huffman code table, which `embeddinggemma` counts as
  1,166 tokens rather than the 576 reported before. The docs that repeated the old figure are
  corrected.

## [0.4.0] - 2026-12-05

### Added

- The v0.3.0 baseline in [Baselines](docs/baselines.md): retrieval, citation and answer correctness
  scores for the v0.3.0 release, with its answer run in `eval/baselines/v0.3.0/`, so that later
  changes can be compared with it.
- A `grades` command in `scripts/judge_answers.py`, which reports a run's answer correctness from
  hand grades instead of a judge. It accepts a run other than the graded one when every graded answer
  is the same.
- `scripts/compare_embeddings.py`, which scores Ollama embedding models, and each one's hybrid with
  keyword search, on the golden set, in the same form as `score_retrieval.py`, and counts the
  questions keyword search misses that each one finds. It needs Ollama, keeps chunk vectors in the
  data directory, and never changes the index. Its first comparison, in
  `eval/experiments/compare-embeddings-2026-12-03.txt`, chose `nomic-embed-text` and `sqlite-vec`
  for the embedding search in roadmap step 3. [Evaluation](docs/evaluation.md) explains how to run it.
- `rfc-search --method keyword`, which searches by keyword as `rfc-search` used to and needs no
  Ollama, and `rfc-search --config-dir`, which names the query configuration whose Ollama address it
  uses.
- `scripts/score_retrieval.py --config-dir`, which names the query configuration whose Ollama address
  it embeds questions through.
- `rfc-search --method hybrid`, which fuses vector and keyword rankings. Queries still rank by vector
  search, which hybrid search didn't beat by enough on the golden set, as
  [Evaluation](docs/evaluation.md#hybrid-search) records.
- `scripts/score_retrieval.py --method`, which scores `vector`, `keyword` or `hybrid` retrieval, and
  `--fusion-k` and `--vector-weight`, which set hybrid search's fusion for one run.
- `scripts/judge_answers.py sheet --from`, which carries the grades of an earlier sheet over to a new
  run's sheet for each answer that didn't change, so only changed answers need grading by hand.
- `rfc-search --status-aware` and `--no-status-aware`, which turn status-aware ranking on or off for
  one search, with any method.
- `scripts/score_retrieval.py --status-aware` and `--no-status-aware`, and a new score, stale
  exposure: the share of trap questions with a passage from an obsolete RFC among their first five
  results. [Evaluation](docs/evaluation.md#reading-the-output) explains it.

### Changed

- Queries find passages by meaning rather than by shared words. `rfc-ingest` embeds every passage
  with `nomic-embed-text` through Ollama and keeps the vectors in `index.db`, and a query, `rfc-search`
  and the scoring scripts rank passages by their similarity to the question. The retrieval method is
  now named `vector`. To upgrade, run `ollama pull nomic-embed-text` and then `rfc-ingest` again: an
  index built earlier is rejected, with a message saying so. `rfc-ingest` now needs Ollama, and a
  custom `ingest.toml` needs the new `embedding_model` settings `base_url`, `timeout_seconds`,
  `document_prefix` and `query_prefix`.

- `scripts/score_retrieval.py` and `scripts/score_answers.py` rank each question with the same
  retrieval that `query()` uses, so their scores follow any change to how passages are found. The
  retrieval scores' first line names the method, such as `keyword retrieval`, and answer run files
  record it as `retrieval_method`. Older run files are still read.
- The project supports Python 3.12 and later, not only 3.14, and CI tests it on 3.12 and 3.14. The
  lint and type checks judge the code against 3.12, so code that needs a newer Python fails them.
- The [roadmap](docs/roadmap.md) adds a step 4 before the HTTP API: a larger golden set, a repeat of
  the embeddings comparison, the choice of how the LLM runs in the cloud, and abstention and
  grounding. The HTTP API, now step 5, includes a minimal slice of observability. Deep evaluation
  runs from the end of step 4 onward instead of coming last, and Kubernetes is optional.
- Queries rank passages from obsolete RFCs below those from the RFCs that replace them, unless the
  question names the obsolete RFC, as in "RFC 7540". On the golden set, trap questions that sent the
  model an obsolete passage fell from 9 of 9 to 2 of 9, and stale citations from 4 of 9 to none.
  `rfc-ingest` now records which RFCs are obsolete, from their `Obsoletes:` headers. To upgrade, run
  `rfc-ingest` again: an index built earlier is rejected, with a message saying so.
- `ARCHITECTURE.md` is updated in each change that affects it, in the same pull request, like the
  other documents. Before a release, the `update-architecture` skill checks the whole file against
  the code and fixes what has drifted, on any model, as [Releasing](docs/releasing.md) describes. The
  file's last line now names only the release it was checked for.

### Removed

- `scripts/update_architecture.py`, and the pinned model it enforced for `ARCHITECTURE.md`. Run the
  `update-architecture` skill in Claude Code instead.

## [0.3.0] - 2026-12-02

### Added

- A golden question set, `eval/golden.toml`, of questions labeled with the RFC sections that answer
  them. It includes questions an obsolete RFC also matches, and questions about earlier versions
  such as TLS 1.2.
- `scripts/score_retrieval.py`, which scores keyword search against the golden set with hit@1,
  hit@5, mean reciprocal rank and the rate at which an obsolete RFC outranks the current one, in
  total and for each kind of question. [Evaluation](docs/evaluation.md) explains the format, how to
  add a question and how to read the scores.
- More questions in the golden set, including more stale-trap questions. When several RFCs
  obsolete the same RFC, a label's `replaced_by` names the one with the latest publication date,
  and the lowest-numbered when they share a month, as [Evaluation](docs/evaluation.md) describes.
- `scripts/score_answers.py`, which asks each golden question through `query()` and scores the answer
  by its citations: whether it cites a section that answers the question, whether a stale-citation
  trap cites the obsolete RFC, and whether a question the corpus doesn't answer is declined. Each miss
  is put down to retrieval or to generation, and each run is saved as JSON Lines, with paths that don't
  name the home directory. It needs Ollama, and runs locally on demand.
- `QueryResponse.answer_rejected`, which is true when a not-found result came from an answer the
  service rejected, because it cited no passage the model was sent or was blank, rather than from the
  model declining.
- Key facts for each answerable question in the golden set: one to three statements a correct
  answer makes, each with a quote from one of the question's expected sections.
- `scripts/judge_answers.py`, which grades the answers in a saved run against the key facts with a
  local judge model, fact by fact, and reports each answer as correct, partial, incomplete or wrong.
  It also writes a grading sheet for hand grades, and compares a judge with them against a fixed
  bar. It needs Ollama, and runs locally on demand. No local judge has passed the bar yet, so the
  judge model must be named.
- A calibration run and its hand grades in `eval/calibration/`, with the results of three candidate
  judges in [Evaluation](docs/evaluation.md).

### Changed

- With `-v`, `rfc-query` logs a rejected answer as rejected. It used to say that the model found no
  answer.
- The scoring scripts' label check also confirms that each key fact's quote is in its section's text
  in the index, and scores nothing if one isn't.

## [0.2.0] - 2026-11-21

### Added

- The `rfc-ingest`, `rfc-query` and `rfc-search` commands, installed with the project, in place of
  running `ingest.py`, `query.py` and `keyword_index.py` from the repository root.
- `--config-dir` and `RFC_QA_CONFIG_DIR` to choose the configuration directory, and `OLLAMA_BASE_URL`
  to override the Ollama address.
- `--data-dir` and `RFC_QA_DATA_DIR` to choose the data directory, for every command and for
  `query(..., data_dir=...)`.
- The commands work from a regular install, outside a checkout: the default configuration is
  installed with the package. `platformdirs` is a new runtime dependency.
- `-v` and `-vv` on every command, to show the library's progress and details on standard error.
  The library logs through `logging` and stays silent unless the program configures it.
- A comment in each configuration file describing every section and setting, with its unit or
  allowed values.
- ruff, mypy and a pre-commit hook, run in CI as the `quality` check.
- Secret scanning with gitleaks, in the pre-commit hook and in CI as the `secrets` check.
- Install tests, which build a wheel and run the commands from a fresh virtual environment.
- The MIT license, and an account in the README of how the project was built.
- `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md` and guides in `docs/`, linked from a shorter
  README, with a test that checks the links between them.

### Changed

- The project is named `rfc-qa` in its documents, matching the package and the commands, in place of
  "Document Q&A Service".
- The code is in the `rfc_qa` package, with subpackages for ingestion, retrieval and generation, in
  the `src/` layout. The package is only imported as installed.
- The configuration files are TOML: `corpus.toml`, `ingest.toml` and `query.toml`.
- The default data directory is the user data directory for `rfc-qa`, such as
  `~/.local/share/rfc-qa` on Linux, and the index is always `index.db` in it.
- Failures raise one family of errors from `rfc_qa.errors`, all subclasses of `RfcQaError`, and the
  commands report each one once, as one line on standard error with exit status 1.
  `download_rfc`, `build_index`, `search` and `read_metadata` raise instead of returning `False` or
  `None`, and `query()` raises `TypeError` for a query that isn't a string.
- The package and the scripts are type-checked strictly, and the lint rules also cover outdated
  syntax, logging calls, long lines, simpler constructs, ruff's own checks and pytest's conventions.
- Architecture updates start from the release tag, so they still work after a squash merge.
- The tests mirror the package's layout, and run with bare `pytest`.
- OpenSpec is updated to 2.1.

### Fixed

- When Ollama answers with JSON that isn't an object, such as a list, `query()` returns
  `MODEL_INVALID_RESPONSE` instead of raising an uncaught `AttributeError`.

### Removed

- The JSON configuration files, which are no longer read.
- `index_path` in the query configuration, and `data/` at the repository root as the default data
  directory.

## [0.1.0] - 2026-11-08

### Added

- An RFC downloader that checks each download and writes it atomically.
- Ingestion of a curated corpus of HTTP, TLS and TCP RFCs into sections and chunks, with a SQLite
  FTS5 keyword index.
- Answers to questions from a local model served by Ollama, with citations checked against the
  retrieved passages.
- `ARCHITECTURE.md`, generated from the code by a pinned model.
- CI that runs the tests on every pull request, and a check that a pull request's OpenSpec change
  is archived before it merges.

[Unreleased]: https://github.com/dwolaver/rfc-qa/compare/v0.7.0...HEAD
[0.7.0]: https://github.com/dwolaver/rfc-qa/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/dwolaver/rfc-qa/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/dwolaver/rfc-qa/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/dwolaver/rfc-qa/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/dwolaver/rfc-qa/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/dwolaver/rfc-qa/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/dwolaver/rfc-qa/releases/tag/v0.1.0
