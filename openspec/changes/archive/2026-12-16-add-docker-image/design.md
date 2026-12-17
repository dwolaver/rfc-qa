## Context

Step 7's scope is in `docs/roadmap.md`, "Step 7: Docker": one private CPU image
with the index and the weights inside. The index is built beforehand on a GPU. This change settles
how that image is built, checked, supervised and tested.

What was measured or checked on 2026-12-16, before this design:

- **CPU embedding,** on the host's Ollama 0.40.12 with the GPU-built index: hit@5 61/80, the v0.5.0
  baseline's score; a median of 50 ms at 2 threads and 88 ms at 1; about 693 MB of memory; about
  3 seconds to load. Decision 1 has the timings in a container.
- **GPU libraries:** 2.4 GB in folders of their own. None of Ollama's top-level libraries links to
  them. That's static evidence, and no container has run without them.
- **The weights:** the registry serves each of the five files by its SHA-256, and won't serve the
  manifest by digest. The manifest's SHA-256 is the digest the index records. In a local store the
  file at the tag's path is a wrapper with another hash.
- **The downloads:** Ollama's archive and the model file were downloaded and match their SHA-256s.
  The archive's binary and top-level libraries are 78 MB, and its only folders are `cuda_v12`,
  `cuda_v13` and `vulkan`.
- **uvicorn:** on SIGTERM it finishes requests in flight, then re-raises the signal, so its exit is
  -15. With a graceful timeout it cut a request off with a 500.
- **Vite:** `build.license` with a file name writes a licence file covering React, React DOM and
  scheduler. Today's build carries no licence text.
- **Named build contexts:** one can replace a stage of the same name, and a build without a needed
  one fails.

## Goals / Non-Goals

**Goals:**

- An image whose parts are exactly those pinned and measured, that needs no network but Anthropic.
- A CI test of the image as it runs, with real Ollama and weights and no paid call.
- The licence and terms obligations found so far for Gemma, Ollama, `sqlite-vec` and the page.

**Non-Goals:**

- Deciding how RFC text is shipped or credited in an image.
- Arm, GPUs, Compose, a registry, deployment and a `HEALTHCHECK`, which each platform sets itself.
- Changing the package. The image uses the commands and functions it has.

## Decisions

### 1. Prove CPU-only Ollama before building on it

The first task runs the pinned Ollama without GPU libraries, on a store written by hand. It
continues only if `/api/tags` reports the index's digest, hit@5 is 61/80, and the median embedding
at `--cpus 2` is at most 500 ms, ten times the host's. Otherwise it stops and asks the owner. The
host's scoring script calls the container's Ollama, so the real index never enters a container.

**Results of the proof, 2026-12-16.** A scratch image held the pinned Python base, Ollama without
its GPU folders and the store, with no index, package or page.

| Check | Criterion | Result |
| --- | --- | --- |
| Digest from `/api/tags`, non-root, `--network none` | `85462619…79f1` | The same |
| Embedding, non-root, `--network none` | Succeeds | 768 dimensions, on the CPU; 1.07 s with the load |
| hit@5, host's index and script | 61/80 | 61/80 (MRR 0.53, trap rate 1/16) |
| Median embedding at `--cpus 2`, 100 questions | At most 500 ms | 203 ms (p95 300 ms, maximum 303 ms) |

It used about 665 MB of memory. The image was 566 MB compressed and 1.43 GB on disk.

The least store that worked, owned by root and read-only to Ollama's user:

```
blobs/sha256-<hash>         the five files, the manifest among them, mode 444
manifests/                  empty, but Ollama fails trying to create it if it's absent
manifests-v2/ollama.com/library/embeddinggemma/latest
                            -> ../../../../blobs/sha256-<manifest's hash>
```

A store with the manifest only at the older path, `manifests/registry.ollama.ai/...`, failed. The
`metadata` cache can be absent. `ADD --chmod` also sets the mode of directories it creates, so the
files are added flat and copied into place.

**Threads.** By default Ollama's runner started 16 threads on the 32-CPU test machine, whatever the
container's limit. With `LLAMA_ARG_THREADS` set to the limit (median embedding; 40 questions a
case, 100 for the quota of 2 with matched threads):

| CPU limit | 16 threads, the default | Threads matched to the limit |
| --- | --- | --- |
| Pinned to 2 cores | No answer in 45 s | 47 ms |
| Quota of 2 | 200 ms | 50 ms (p95 66 ms) |
| Quota of 1 | 502 ms | 86 ms |
| Quota of 4 | 102 ms | Not run |
| No limit | 20 ms | Not needed |

At 2 threads and a quota of 2 the golden set scored the same as at 16 on every question: hit@1
31/80, hit@5 61/80, MRR 0.53, trap rate 1/16.

**Log.** Scoring and timing at 2 threads wrote 1,944 lines: 267 to standard output (a request line
each, and a generated public key) and 1,677 to standard error, mostly the runner's eight lines an
embedding. None held a golden question's first 30 characters. Decision 7's filter keeps 1 of the
1,677, the thread count, and keeps the error line of a start that failed.

### 2. Ollama from its release archive

`ADD --checksum` fetches `ollama-linux-amd64.tar.zst` of v0.40.12 (1,525,425,005 bytes, SHA-256
`f8adcb7e08d272283a4bd3abc18cf581afe37e64b2aee04fda4f407f215485ba`). A stage extracts it with
Python 3.14's standard library and keeps the binary and the top level of `lib/ollama`, with every
CPU variant and licence file, leaving out the GPU folders.

*Alternative:* `COPY --from` the official image. It pins as well, but pulls 3.4 GB compressed,
almost all in one layer, on every CI run.

### 3. Weights by hash

The four files the manifest names come from
`https://registry.ollama.ai/v2/library/embeddinggemma/blobs/sha256:<hash>` with `ADD --checksum`.
The manifest, 741 bytes, is committed as `docker/embeddinggemma-manifest.json`, byte for byte, so
the digest and what it names can be reviewed, and the build checks its SHA-256.

| File | SHA-256 | Bytes |
| --- | --- | --- |
| Model | `0800cbac9c2064dde519420e75e512a83cb360de3ad5df176185dc69652fc515` | 621,867,104 |
| Licence | `1adbfec9dcf025cbf301c072f3847527468dcfa399da7491ee4a1c9e9f1b33e9` | 8,363 |
| Parameters | `45dc10444b87e50e9c97d26ca2449f4c810ba1fc48d3d25e98d8917e0c39dad5` | 34 |
| Configuration | `3901c6a1d7c2a4b1a1d4acb6423a3ad6eef227810e6f4acb267a90da75fc40cc` | 416 |
| Manifest | `85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1` | 741 |

The build writes the store's layout, the least one that worked in decision 1.

*Alternatives:* `ollama pull` breaks when the tag moves. Copying a local store gives CI a different
path from the one shipped.

### 4. Base images by digest, packages by lock

- `python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e`
- `node:26-slim@sha256:d1bc497dd8ceb2b022365a924f667bca16d1cfe64079911ede70f426a8346818`

The image installs `requirements.txt`, then the package's wheel with `--no-deps`, then runs
`pip check`. The wheel is built with setuptools at an exact version. The page is built with
`npm ci`. The lock has no file hashes, as decided in step 7's first change.

### 5. A base stage and a final stage

`base` is the package, Ollama and the weights. CI runs `rfc-ingest` in it, with no network, on the
four fixtures seeded as downloaded RFCs, to make a real fixture index. The final stage adds the
page, the index, the supervisor and the licences.

`.dockerignore` is an allowlist, so `venv`, `node_modules`, `.env` and any local index stay out of
the context.

### 6. The index from a named context, checked twice at build

- `--build-context index=DIR` supplies `index.db`. With none, the build fails.
- A stage `index-list` holds the committed `docker/index.sha256`. A build with another index, as
  in CI, replaces it with `--build-context index-list=DIR`. Today's list has one line, and its
  format can take more files.
- The build also compares the index's recorded digest with the manifest's SHA-256.

A matching digest alone wouldn't prove the index, which records no corpus: a fixture index has the
same digest. The index of 2026-12-16 is scored again before its hash is recorded
(`c4477ab9560c39ae5b225cfb8869e4440478f89419dbf201545d8978ce92b687`, 32,161,792 bytes), because
the v0.5.0 baseline didn't record one.

### 7. A supervisor in Python

`scripts/container_entrypoint.py` is about 150 lines of standard library plus the project's own
functions. It sits in `scripts/` so that the existing lint, strict types and test imports cover it.

1. Install the signal handlers, as PID 1, and reap every child.
2. Start Ollama with an environment built from an allowlist, so it never gets the key. It listens
   on `127.0.0.1`, with `OLLAMA_KEEP_ALIVE=-1`, `OLLAMA_NO_CLOUD` and `OLLAMA_NOPRUNE`, with its
   threads and log as described below.
3. Wait up to 60 seconds for it, ask it for the digest, and embed once as a query does. Asking
   Ollama also proves that it reads the store as built, which hashing a file wouldn't.
4. Start `rfc-serve` on `0.0.0.0:8000` with the page and the index.
5. On a stop, signal the server, wait up to 35 seconds (the question deadline is 30), stop Ollama
   and exit 0. uvicorn's -15 after a requested stop counts as clean. No uvicorn timeout is set.
6. If either child ends by itself, stop the other and exit nonzero.

**Threads.** The CPU limit is the lower of the CPUs the process may run on
(`os.sched_getaffinity`) and the cgroup's quota rounded up (`cpu.max`, or cgroup v1's
`cpu.cfs_quota_us` over `cpu.cfs_period_us`). When it's below the machine's CPUs, Ollama gets
`LLAMA_ARG_THREADS` set to it. Otherwise Ollama keeps its default. Pinning shows only in the
affinity and a quota only in the cgroup, so it reads both. The variable is llama-server's, passed
through by Ollama and not one of its options.

**Log.** Ollama's standard output is discarded. Its standard error is read continuously and only
these lines are passed on: warnings and errors (`level=WARN`, `level=ERROR`, lines starting
`Error:`, `panic:` or `fatal error:`, and `GGML_ASSERT`), and the runner's `threadpool init,
n_threads` line, which shows the thread count in use. The last 20 lines are kept in memory and
printed if Ollama fails to start or ends by itself. The server's log is untouched.

`docker stop` allows 10 seconds by default, so the guide gives `--stop-timeout 40`. Each cloud's
grace period is step 8's.

*Alternatives:* a shell script with `tini` has a stop order and exit codes that are hard to test.
s6-overlay and supervisord add a dependency and still need the model-loading step written.

### 8. Gemma treated as a hosted service

The Gemma terms count a hosted service as distribution, and don't say whether embedding inside one
does. The owner chose to comply as if it does. The image holds the current
[terms](https://gemma.ai/resources/terms/) (April 1, 2026; the weights bundle the March 2025
copy), the [Prohibited Use Policy](https://gemma.ai/resources/prohibited-use/) and this Notice:

> Gemma is provided under and subject to the Gemma Terms of Use found at gemma.ai/resources/terms

The texts are committed, because the web pages can change under a pinned hash. Before the link is
public, step 8 gives the site terms of use that make Gemma's restrictions binding. Privacy doesn't
settle these terms. None of this is legal advice.

### 9. Other licences

Ollama's archive has its libraries' licences but not its own, and the `sqlite-vec` wheel has none,
so both are committed under `docker/licenses/` from their release tags and copied in. Base-image
notices are kept by deleting nothing. The page serves Vite's licence file as `/licenses.txt`.

### 10. Image tests with pytest, outside the default run

`tests/test_image.py` runs only when given an image's name, as the install tests run only when
asked. On an internal Docker network it runs the image, a fake Anthropic reached through
`ANTHROPIC_BASE_URL`, and a client container, so no test needs a published port or the internet.
The `image` job uses no registry login, cache or artifact.

## Risks / Trade-offs

- **Ollama may not run or score the same without GPU libraries** → decision 1 stops the change.
- **An Ollama upgrade could stop passing the thread setting on, with no error** → the image test
  pins one core and reads the runner's thread count from the log. A timing alone wouldn't catch it
  on a CI runner, whose default is already few threads.
- **A cloud may show its CPU limit another way** → checked on each provider in step 8.
- **The log filter could hide a failure's cause** → the last 20 lines are printed when Ollama fails.
- **A download URL may disappear** → the build fails loudly, and can't get other bytes.
- **About 2.2 GB of downloads each CI run** → accepted, because caches of a public repository can
  be read from forks' pull requests.
- **The fixture index can't show retrieval quality** → the release scores the real one.
- **Someone's own index won't match the committed list** → the guide shows how to give another.
- **Pinned images and Ollama age** → the guide says how to move each pin, and to score again.

## Open Questions

Neither changes a task here. Both are settled before any image goes to a registry.

- **How an image may ship and credit the RFCs' text.** The owner deferred this on 2026-12-16 to
  review the terms. Until then no image holds the real index, the steps that need one are marked
  as waiting in the tasks, and step 7's release waits with them.
- **The notices of the Go modules compiled into Ollama's binary.** Its archive carries Go's
  licence, and `go.mod` lists about 80 modules. Whether their notices must be added is unreviewed.
