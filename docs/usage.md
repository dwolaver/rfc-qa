# Usage

[Back to README](../README.md)

The project installs three commands: `rfc-ingest` builds the search index, `rfc-search` searches it,
and `rfc-query` answers a question from it. They work from any directory. Where the commands read
their settings and keep their data is described in [Configuration](configuration.md), and calling
the package from Python in [Using the library](library.md). A fourth, `rfc-serve`, answers questions
over HTTP with the `api` extra, as described in [The HTTP API](api.md).

## Installing

To use the commands without working on the code, install the project normally into a virtual
environment on Python 3.12 or later, either from a clone or from a wheel built from one:

```
pip install .
```

```
pip wheel --no-deps -w dist .
pip install dist/rfc_qa-0.7.0-py3-none-any.whl
```

The commands then work from any directory, and the clone can be removed: the default configuration
is installed with the package, and generated data goes in the user data directory. To work on the
code instead, see [CONTRIBUTING.md](../CONTRIBUTING.md).

## Building the index

Ingestion needs [Ollama](https://ollama.com) running with the `embeddinggemma` embedding model. It
checks for both first, then downloads any missing RFCs into the data directory, cuts them into
passages, embeds each passage, and builds the search index there as `index.db`. By default the data directory is your user data directory for `rfc-qa`:
`~/.local/share/rfc-qa` on Linux (or under `$XDG_DATA_HOME` if that's set), `~/Library/Application
Support/rfc-qa` on macOS and `%LOCALAPPDATA%\rfc-qa` on Windows. `--help` shows the path for your
system. The first run needs network access to rfc-editor.org. Embedding the corpus takes about a
minute on a GPU, and longer on a CPU.

```
ollama pull embeddinggemma
rfc-ingest
```

An index built with `nomic-embed-text`, before this version, keeps working: a query embeds its
question with the model its index records. Run `rfc-ingest` again to rebuild it with
`embeddinggemma`.

Ingestion also records which RFCs in the corpus are obsolete, from each RFC's `Obsoletes:` header, so
that retrieval can rank them below the RFCs that replace them.

An index built by an earlier version has no embeddings, or doesn't record which RFCs are obsolete.
Queries and searches reject it with a message saying to run `rfc-ingest` again.

To use another data directory, or another configuration, see [Choosing the data
directory](configuration.md#choosing-the-data-directory) and [Choosing the configuration
directory](configuration.md#choosing-the-configuration-directory).

## Searching the index

`rfc-search` shows the passages a query would send the model, best first. Like a query, it embeds the
search text through Ollama, ranks passages by how similar they are in meaning, and then moves
passages from obsolete RFCs below those from current ones, unless the search text names the RFC:

```
rfc-search "three-way handshake"
rfc-search "Content-Length" --limit 3
```

`--method keyword` searches by keyword instead, which needs no Ollama:

```
rfc-search "Content-Length" --method keyword
```

`--method hybrid` fuses the two rankings, as described in
[Evaluation](evaluation.md#hybrid-search). It needs Ollama, as the default does:

```
rfc-search "three-way handshake" --method hybrid
```

`--status-aware` moves passages from obsolete RFCs below the passages from current ones, unless the
search text names the RFC, as in "RFC 7540". `--no-status-aware` shows the method's own ranking.
Without either, `rfc-search` follows the default, as a query does. Both work with any method, as
described in [Evaluation](evaluation.md#status-aware-ranking):

```
rfc-search "HTTP/2 flow control" --no-status-aware
rfc-search "HTTP/2 flow control" --method keyword --status-aware
```

`rfc-search` reads `index.db` from the data directory, chosen with `--data-dir` or `RFC_QA_DATA_DIR`
in the same way as for `rfc-ingest`. `--index` names a single index file instead, and takes
precedence over the data directory. It takes Ollama's address from the query configuration, chosen
with `--config-dir` or `RFC_QA_CONFIG_DIR`, as for `rfc-query`.

## Asking a question

Answering needs an index built by `rfc-ingest`, [Ollama](https://ollama.com) running locally with
the embedding model the index was built with, and an Anthropic API key in `ANTHROPIC_API_KEY`:

```
export ANTHROPIC_API_KEY=...
rfc-query "What does a 404 status code mean?"
```

Claude Haiku 5.5 answers, through Anthropic's API, so each question and the passages retrieved for
it are sent to Anthropic. To answer with a local model instead, set `provider = "ollama"` in the
[query settings](configuration.md#query-settings), and pull the model it names:

```
ollama pull llama3.2
```

The answer is printed with its sources:

```
The origin server did not find a current representation for the target resource or is not willing to disclose that one exists.

Sources:
  RFC 7231 section 6.5.4: 404 Not Found (rfc7231-s6.5.4-p0) [obsolete]
    https://www.rfc-editor.org/rfc/rfc7231.html#section-6.5.4
  RFC 9110 section 15.5.5: 404 Not Found (rfc9110-s15.5.5-p0)
    https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5
  RFC 2616 section 10.4.5: 404 Not Found (rfc2616-s10.4.5-p0) [obsolete]
    https://www.rfc-editor.org/rfc/rfc2616.html#section-10.4.5
```

Below each source is its link at the RFC Editor. It opens at the section where the page has an
anchor for it, and otherwise at the top of the document. `[obsolete]` means that another RFC in the
corpus has replaced that source's RFC. The source can still be the right one, as when the question
asks what that RFC says.

When the indexed RFCs don't answer a question, it says so and exits normally. When they answer only
part of it, the answer covers that part and says which part they don't answer. With a local model,
Ollama loads the model on the first question after it has been idle, which takes a few seconds, and
the output notes when that happened.

A query that can't be answered fails with a message saying why:

- `ANTHROPIC_API_KEY` isn't set, or Anthropic refused it.
- Anthropic was busy or couldn't be reached. Each question is tried three times before it fails.
- The answer reached `llm.max_answer_tokens` and was cut off, or the model declined to answer.

`rfc-query` chooses its configuration and data directories in the same way as `rfc-ingest`, as
described in [Configuration](configuration.md). The model, the Ollama address and the other query
settings are in [Query settings](configuration.md#query-settings).

```
rfc-query --config-dir staging "What does a 404 status code mean?"
rfc-query --data-dir /srv/rfc-qa/data "What does a 404 status code mean?"
```

## Seeing what the commands are doing

Each command takes `-v` to show its progress on standard error, and `-vv` to show details as well,
such as the directories it chose and where each choice came from. Standard output stays the same, so
`-v` can be added to a command whose output is piped somewhere. Without the flag, nothing extra is
printed.

```
$ rfc-ingest -v --data-dir /srv/rfc-qa
INFO rfc_qa.ingestion.ingest: 59 RFCs in the manifest '.../rfc_qa/config/corpus.toml'
INFO rfc_qa.ingestion.ingest: Embedding with embeddinggemma, digest 85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1
INFO rfc_qa.ingestion.rfc_downloader: Downloading RFC 9110 from https://www.rfc-editor.org/rfc/rfc9110.txt
INFO rfc_qa.ingestion.ingest: Chunked 59 RFCs into 5261 chunks
INFO rfc_qa.ingestion.ingest: 24 RFCs in the corpus are obsoleted by others in it
INFO rfc_qa.ingestion.ingest: Embedded 32 of 5261 chunks with embeddinggemma
...
INFO rfc_qa.ingestion.ingest: Embedded 5261 of 5261 chunks with embeddinggemma
INFO rfc_qa.retrieval.keyword_index: Writing 5261 chunks to the index at '/srv/rfc-qa/index.db'
Indexed 59 RFCs into 5261 chunks. Largest chunk: 1760 characters.
```

`rfc-query -v` shows how many passages were retrieved and how long that took, including embedding the
question, and how long the model took. With `-vv` it also
shows the configuration file, the index, the prompt budget and the model's token counts. Neither
shows Anthropic's key. A search
only logs details, so `rfc-search` needs `-vv`. When a command fails, the error is still printed
once, as the last line.

`rfc-serve` takes `-v` and `-vv` the same way, for the questions it answers. It also writes its
request log, its startup line and the web server's own messages without the flag, as described in
[The HTTP API](api.md#the-request-log).

## Errors and exit statuses

The commands print an error's message as one line on standard error and exit with status 1. Any
other exception is a bug, so it isn't caught and shows its traceback. A command-line mistake, such as
an unknown option, prints the usage message and exits with status 2.

`rfc-serve` does the same for an error before it starts serving, such as a configuration it can't
read. Once it's serving, a question's error goes to the visitor as a status and a fixed message, and
its detail to the request log, as described in [The HTTP API](api.md#errors).
