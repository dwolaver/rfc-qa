# rfc-qa

RFC Q&A: cited answers from the IETF RFCs.

A retrieval-augmented generation (RAG) service that answers questions about IETF RFCs and
cites the sections its answers come from.

This is a portfolio project, developed in the open. The pipeline is written by hand rather than
with a RAG framework, so each stage can be inspected and measured. Each step is planned as an
[OpenSpec](openspec/) change, so the proposals and designs record what was decided, why, and which
alternatives were rejected.

## How this was built

I directed the development of this RFC question-answering system, built with AI coding assistants. I
defined the corpus and the evaluation criteria, hand-graded answers, reviewed every change, and used
benchmark results to decide what shipped: the retrieval method, the embedding model, the chunk size
and the answer model.

The AI assistants wrote the code, the tests and the OpenSpec proposals, designs, task lists and
specs: GitHub Copilot the first two components, and Claude, in Claude Code, everything since. I set
the goals, the scope and the order of the roadmap, reviewed every proposal, design, task list and
spec, and reviewed and merged every pull request myself.

Some of the decisions that shaped the result:

- **The problem worth solving.** Status-aware retrieval, so that answers don't rely on RFCs that have
  been replaced. The corpus deliberately includes obsolete RFCs alongside their replacements.
- **Testing a choice instead of assuming it.** SQLite was weighed against ChromaDB by measurement.
  Local Chroma had no BM25 ranking, so SQLite FTS5 stayed, behind two functions that a new backend
  can replace.
- **Enforcing the review order.** A change is archived on its branch before it merges, and a required
  check fails until it is, rather than relying on remembering.
- **An architecture document that keeps up with the code.** Each change updates `ARCHITECTURE.md`
  in its own pull request, and a check before each release compares the whole file with the code. It
  replaced an earlier process, in which one pinned model regenerated the file at each release.

[How this was built](docs/how-it-was-built.md) has the full account and every decision. The record
is public: the [archived proposals and designs](openspec/changes/archive/) show each decision with
its reasons, and the [pull requests](https://github.com/dwolaver/rfc-qa/pulls?q=is%3Apr)
show the reviews.

## Approach

[ARCHITECTURE.md](ARCHITECTURE.md) describes how the system works, from an overview down to its
interfaces, with diagrams and the key decisions behind it. In short:

- A curated set of 59 HTTP, TLS and TCP RFCs, deliberately including obsolete RFCs alongside the ones
  that replaced them.
- An offline ingestion step that parses RFCs into sections and chunks, embeds each chunk
  with `embeddinggemma`, and builds a vector index.
- A query step that retrieves passages and asks Claude Haiku 5.5, through Anthropic's API, to answer
  only from them, with citations that code checks against what was retrieved. It was chosen over
  models from OpenAI and Google by how many key facts its answers state. A local model served by
  Ollama can answer instead.

## Quick start

In a virtual environment on Python 3.12 or later, with [Ollama](https://ollama.com) running locally
and an Anthropic API key from the [Claude Console](https://platform.claude.com):

```
pip install .
ollama pull embeddinggemma
rfc-ingest
export ANTHROPIC_API_KEY=...
rfc-query "What does a 404 status code mean?"
```

`rfc-ingest` downloads the RFCs, embeds every passage with `embeddinggemma` and builds the index.
It needs network access the first time, and Ollama every time. `rfc-query` embeds the question
through Ollama, then sends it with the passages it retrieved to Anthropic, which answers. To answer
locally instead, with nothing sent to Anthropic, set `provider = "ollama"` in the
[query settings](docs/configuration.md#query-settings) and `ollama pull llama3.2`. The answer is
printed with its sources:

```
A 404 (Not Found) status code indicates that the origin server did not find a current representation for the target resource or is not willing to disclose that one exists. It does not indicate whether the lack of representation is temporary or permanent, and 410 (Gone) is preferred over 404 if the server knows the condition is likely permanent.

Sources:
  RFC 9110 section 15.5.5: 404 Not Found (rfc9110-s15.5.5-p0)
    https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5
```

To answer questions over HTTP instead, install the `api` extra with `pip install '.[api]'` and run
`rfc-serve`, which listens on `http://127.0.0.1:8000`. [The HTTP API](docs/api.md) describes it. To
ask in a browser, build [the web page](docs/web.md) and serve it with `rfc-serve --web-dir web/dist`.
[Docker](docs/docker.md) describes a private image holding all of it, Ollama included, and
[Cloud Run](docs/cloud-run.md) deploys it privately on Google Cloud.

## Roadmap

```
 [0] Basic CI (complete)
  |
 [1] Walking skeleton: parse + chunk + keyword search + LLM + citations (complete)
  |
 [2] Small golden question set, including stale-citation traps (complete)
  |
 [3] Embeddings / hybrid search, then status-aware retrieval (complete)
  |
 [4] Larger golden set, cloud LLM choice, abstention and grounding (complete)
  |
 [5] HTTP API, with minimal observability (complete)  --+
  |                                                     |
 [6] Web UI (complete)                                  |
  |                                                     |
 [7] Docker (complete)                                  |
  |                                                     |  Deep evaluation, from the
 [8] Cloud + CD                                         |  end of step 4 onward
  |                                                     |
 [9] Observability                                      |
  |                                                     |
[10] MCP server                                       --+
```

[The roadmap](docs/roadmap.md) explains the order and lists the decisions left for later.

## Documentation

| Document | What it covers |
| --- | --- |
| [How this was built](docs/how-it-was-built.md) | Who wrote the code, what the owner directed, and every decision that shaped it |
| [ARCHITECTURE.md](ARCHITECTURE.md) | How the system works, from an overview down to its interfaces, and its key decisions |
| [Usage](docs/usage.md) | Installing, building the index, searching, asking a question, `-v`, and exit statuses |
| [The HTTP API](docs/api.md) | Running `rfc-serve`, asking a question over HTTP, answers without the RFCs when switched on, the errors, the deadline and the cap, health checks and the request log |
| [The web page](docs/web.md) | What the page shows, building and serving it, working on it, and its checks |
| [Docker](docs/docker.md) | The private image: what's inside, building it with an index, running it, health checks, testing it, and moving its pins |
| [Cloud Run](docs/cloud-run.md) | Deploying the image privately on Google Cloud Run by hand: the project, its services, the spend cap, the registry and key, and checking every grant |
| [Configuration](docs/configuration.md) | The configuration files, the query settings, and choosing the configuration and data directories |
| [Using the library](docs/library.md) | Calling the package from Python: `query()`, the errors it raises, and logging |
| [Roadmap](docs/roadmap.md) | The steps ahead, why they're in that order, and the decisions left for later |
| [Evaluation](docs/evaluation.md) | The golden question set, scoring retrieval and answers against it, judging answers against key facts, and adding a question |
| [Baselines](docs/baselines.md) | The evaluation scores recorded for each release, starting with v0.3.0, for later changes to compare with |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Setting up, the tests, the lint, type and secret checks, and how a change reaches `main` |
| [Releasing](docs/releasing.md) | The release steps, including the drift check of `ARCHITECTURE.md` |
| [CHANGELOG.md](CHANGELOG.md) | What changed in each release, and what's changed since the last one |
| [SECURITY.md](SECURITY.md) | Supported versions, reporting a vulnerability privately, and leaked secrets |

## License

The code is released under the [MIT License](LICENSE). The test fixtures in
`tests/ingestion/fixtures/` and the quotes in `eval/golden.toml` are excerpts of RFCs, which aren't
covered by the MIT License. They're credited to the IETF and to the RFCs they come from, which are
listed with the copyright notices they carry in
[the fixtures' notices](tests/ingestion/fixtures/NOTICES.md) and
[the golden set's notices](eval/RFC-NOTICES.md). RFCs downloaded by ingestion aren't committed.
