# Roadmap

[Back to README](../README.md)

Basic CI, the walking skeleton and the golden set are complete, so a question gets a cited answer
from keyword search and a local model, and [the v0.3.0 baseline](baselines.md#v030) records how well
it does. The steps below improve and measure it, then deploy it.

```
 [0] Basic CI (complete)
  |
 [1] Walking skeleton: parse + chunk + keyword search + LLM + citations (complete)
  |
 [2] Small golden question set, including stale-citation traps (complete)
  |
 [3] Embeddings / hybrid search, then status-aware retrieval
  |
 [4] HTTP API --> [5] Docker --> [6] Cloud + CD --> [7] Observability --> [8] Kubernetes
  |
 [9] Deep evaluation (open-ended)
```

The golden set comes early so that each retrieval change can be measured against it. Deep
evaluation stays last because it is open-ended.

## Step 3: embeddings, hybrid search and status-aware retrieval

Step 3 is six changes, each measured against the golden set, and each changing one thing:

1. **Compare embedding models** (complete). A script scores embedding models, and their hybrid with
   keyword search, on the golden set. It chose `nomic-embed-text`, with its task prefixes and each
   chunk's section heading, and `sqlite-vec` to keep the vectors in the index. The
   [comparison](evaluation.md#comparing-embedding-models) explains how to run it again.
2. **A shared retrieval entry point** for `query()` and both scoring scripts, so the scripts measure
   what a query runs. Its scores must reproduce the v0.3.0 baseline.
3. **Embeddings at ingestion and vector search.** `rfc-ingest` embeds each chunk with
   `nomic-embed-text`, which makes Ollama a requirement for ingestion. Tests and CI use fake
   embeddings.
4. **Hybrid search**, fusing vector and keyword rankings, compared with the baseline and with vector
   search alone.
5. **Status-aware ranking**, which ranks an obsolete RFC below the one that replaces it, judged on the
   trap rate together with hit@5 for `version-specific` questions.
6. **A release and its baseline.**

## Open questions

- How the LLM runs in the cloud: a GPU node, a small CPU model, or a hosted API.
- Chunk size, which has two limits to balance. Each chunk must fit the embedding model's 2,048-token
  context, which the longest chunk now uses about half of. The answer model must also fit its 5
  passages, with the prompt and the answer, within `num_ctx`. Smaller chunks would sharpen matching
  and leave room for more passages, but split more sections. This waits until hybrid search is in
  place.

