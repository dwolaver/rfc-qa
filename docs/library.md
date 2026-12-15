# Using the library

[Back to README](../README.md)

The commands in [Usage](usage.md) are thin layers over the `rfc_qa` package, which can also be called
from Python. The package is installed by `pip install .`, or in editable mode for development, as
described in [CONTRIBUTING.md](../CONTRIBUTING.md).

## Asking a question

`rfc_qa.query.query()` returns the same result as `rfc-query`, with timings and a `cold_start` flag,
so that slow first answers can be left out of performance figures. A cold start happens only when
Ollama answers and has to load the model. An answer from Anthropic reports no load time and is never
a cold start. Its token counts are the ones Anthropic bills.

With the default provider, `query()` reads Anthropic's key from `ANTHROPIC_API_KEY` for each call,
and returns `CONFIG_INVALID` without sending anything when it isn't set.

When the RFCs answer the question, the response's `citations` lists the sections the answer cites,
in the order first cited. Each `Citation` has seven fields:

- `chunk_id`, `rfc_number`, `rfc_title`, `section_number` and `section_title` name the cited passage.
- `url` links to the RFC's page at the RFC Editor. It opens at the cited section when that is
  numbered or an appendix and the page has an anchor for it, and otherwise at the top of the
  document. It is worked out from the numbers, and never fetched.
- `obsolete` is true when another RFC in the corpus obsoletes the cited one, also when the question
  asked about that RFC by name. It is the corpus's view: an RFC replaced only by one outside the
  corpus isn't marked.

`query(question, config_dir=..., data_dir=...)` takes either directory ahead of its variable, which
otherwise chooses it as described in [Configuration](configuration.md).

## Answering without the RFCs

`rfc_qa.memory_answer.answer_without_rfcs()` shows what the configured model says about a question
from its memory alone, to compare with `query()`'s answer. **It's for information only: it has no
sources, nothing checks it, and it may be wrong.**

```python
from rfc_qa.memory_answer import answer_without_rfcs

result = answer_without_rfcs("What does a 404 status code mean?")
if result.success:
    print(result.answer, "[cut off]" if result.cut_off else "")
```

The model is sent the question as given and nothing else: no system prompt, no passages and no
answer schema. The provider, the model and the answer limit, `llm.max_answer_tokens`, come from the
query configuration, read on each call. The index isn't read and nothing is embedded. With the
default provider each call is paid, and needs `ANTHROPIC_API_KEY` as `query()` does.

The `MemoryAnswer` returned has:

- `success`, and on success `answer`, the model's text. It may be Markdown or any other text, so
  show it as text, never as HTML.
- `cut_off`, true when the model was stopped at the answer limit. Without instructions to be brief
  that can happen often, so it isn't an error here, though it is for `query()`.
- `timings`, as for a query, with `retrieval_ms` always `None`.
- on failure, `error_code` and `error_string`, as for a query.

`answer_without_rfcs(question, config_dir=..., model=...)` also takes a model to answer in place of
the configured one: a `MemoryModel` from `rfc_qa.generation.answer_generator`.

## Handling errors

The library never prints. A failure caused by the user, the configuration or the environment raises
an error from [`rfc_qa.errors`](../src/rfc_qa/errors.py), and `str()` of it is a message ready to
show. Every one is an `RfcQaError`, so one `except` catches them all, and each kind has its own
subclass: `ConfigError`, `DownloadError`, `IngestError`, `IndexUnavailableError`, `IndexBuildError`,
`ModelUnavailableError` and `ModelResponseError`. When another exception caused the failure, such as
a network or database error, it's the error's `__cause__`.

A mistake in the calling code raises the built-in `TypeError` or `ValueError` instead, which
`except RfcQaError` doesn't catch. For example, `download_rfc("9110", ...)` raises `TypeError`, and
`download_rfc(0, ...)` raises `ValueError`.

`query()` and `answer_without_rfcs()` are the exceptions. Each returns its result, a `QueryResponse`
or a `MemoryAnswer`, for every expected failure, with an `error_code` and the error's message as its
`error_string`, and only raises `TypeError` for a question that isn't a string. An empty question is
user input, so it's returned as `INVALID_QUERY`.

```python
from rfc_qa.errors import IndexUnavailableError
from rfc_qa.query import query
from rfc_qa.retrieval.keyword_index import search

try:
    search("/nonexistent/index.db", "404 Not Found")
except IndexUnavailableError as exc:
    print(exc)  # Index not found: '/nonexistent/index.db'. Run rfc-ingest to build it.

response = query("What does a 404 status code mean?", data_dir="/nonexistent")
if not response.success:
    print(response.error_code.name)  # INDEX_UNAVAILABLE
```

The commands report these errors as described in [Errors and exit
statuses](usage.md#errors-and-exit-statuses).

## Seeing what the library is doing

The library's records come from Python's `logging` module, on loggers named after each module under
`rfc_qa`. The library never configures logging itself, so a program that uses it sees nothing until
it does. To see the library's progress without other libraries' records, configure logging as usual
and set the level of the `rfc_qa` logger:

```python
import logging
import tempfile

from rfc_qa.ingestion.rfc_downloader import download_rfc

logging.basicConfig(format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("rfc_qa").setLevel(logging.INFO)

with tempfile.TemporaryDirectory() as directory:
    download_rfc(791, directory)
# INFO rfc_qa.ingestion.rfc_downloader: Downloading RFC 791 from https://www.rfc-editor.org/rfc/rfc791.txt
```

Failures are raised, not logged, so a program that logs the library's records still handles errors
as described above. The commands show the same records with `-v`, as described in [Seeing what the
commands are doing](usage.md#seeing-what-the-commands-are-doing).
