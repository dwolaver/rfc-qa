# Docker

[Back to README](../README.md)

The `Dockerfile` builds one `linux/amd64` image that answers questions on a CPU, with only the answer
model outside it. It's private: it isn't published anywhere the public can pull it, and it mustn't be
pushed to a public registry.

An image with the project's real index is built only on the owner's machine, to score it. None is
pushed to any registry, private ones included, until step 8's second change records the decision
about the RFCs' terms, as the [roadmap](roadmap.md#step-8-cloud--cd) describes. The commands below
use an index of the test fixtures, which is all CI builds.

## What's inside

- **The page**, built from `web/` at the lock's versions, with its `licenses.txt`.
- **The package** with its `api` extra, at the versions in `requirements.txt`.
- **The index**, given when the image is built and checked then (see [below](#building-it)).
- **The RFCs the index was built from**, in `/usr/share/doc/rfc-qa/rfcs/`, each one whole and
  unmodified as the RFC Editor publishes it, with its copyright notice and authors. A README beside
  them, from [`docker/rfcs/README.md`](../docker/rfcs/README.md), credits them to the IETF and says
  each stays under the notice it carries.
- **Ollama** v0.40.12 for the CPU, from its release archive without the CUDA and Vulkan libraries,
  and **EmbeddingGemma's weights**, at the digest the index records.
- **A supervisor**, `scripts/container_entrypoint.py`. It starts Ollama on `127.0.0.1`, checks that
  Ollama reports the index's digest, embeds once, and only then starts `rfc-serve` on port 8000. On a
  stop it lets the server finish the questions in flight, for up to 35 seconds, then stops Ollama.
  If either process dies, it stops the other and the container exits with a nonzero status.
- **The licences and terms** of what it ships, in `/usr/share/licenses/rfc-qa/`: the Gemma Terms of
  Use, its Prohibited Use Policy and its Notice, and the licences of Ollama and `sqlite-vec`.
  [`docker/licenses/README.md`](../docker/licenses/README.md) says where each came from. The licence
  files of the base image, Ollama's libraries and the Python packages stay where they're installed.

The project treats a service built on the image as a hosted service under the Gemma Terms of Use,
which count one as distribution. Making the image private doesn't settle those terms.

Both processes run as an unprivileged user, and only port 8000 accepts connections from outside the
container. Answers without the RFCs are off. The container downloads nothing: it needs the network
only to reach Anthropic, and Ollama's cloud features are off.

## Building it

Building needs Docker with BuildKit, and downloads about 2.2 GB the first time, for Ollama's archive
and the weights. The image is `linux/amd64` only, so every build command gives
`--platform linux/amd64`, and a build for another platform fails. On an Arm machine the build and
the container run under emulation, which is slow but works. Every download is pinned: the base images by digest, and Ollama's archive and the
weights by SHA-256, so a changed file fails the build.

The index isn't in the build context. It comes from a named context, `index`, a directory holding
`index.db`. The build fails unless the index's SHA-256 is in a list, and the embedding digest it
records is the weights'. The list is `docker/index.sha256` unless another named context,
`index-list`, gives a directory holding another `index.sha256`. An index of your own needs a list of
its own, because the committed one lists only the index the project scored.

The RFCs the index was built from come from a third named context, `rfcs`, a directory holding
`rfcN.txt` for each, as ingestion saves them in the data directory's `rfcs/`. The build fails unless
each file's SHA-256 is listed under its name and the files are exactly the RFCs the index holds. The
list is `docker/rfcs.sha256`, which holds hashes and no RFC text, unless the `index-list` directory
holds an `rfcs.sha256`.

To build with an index of the test fixtures, build the `base` stage, make the index in it with no
network, then build the image with that index, its fixtures and their lists:

```
docker build --platform linux/amd64 --target base --tag rfc-qa:base .
mkdir -p /tmp/fixture-index
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$PWD/tests/ingestion/fixtures:/fixtures:ro" \
  -v "$PWD/docker/fixture-index.sh:/fixture-index.sh:ro" \
  -v /tmp/fixture-index:/out \
  rfc-qa:base sh /fixture-index.sh
docker build --platform linux/amd64 \
  --build-context index=/tmp/fixture-index \
  --build-context rfcs=/tmp/fixture-index/rfcs \
  --build-context index-list=/tmp/fixture-index \
  --tag rfc-qa:fixture .
```

`docker/fixture-index.sh` writes `index.db` and an `index.sha256` listing it, and the fixtures as
`rfcs/rfcN.txt` with an `rfcs.sha256` listing them. The fixtures are excerpts, not whole RFCs, so that
list is for test images only.

To build with the project's real index, on the owner's machine only, copy `index.db` from the data
directory to a directory of its own, since a context is sent to the build whole, and give the data
directory's `rfcs/`. The committed lists apply:

```
mkdir -p /tmp/real-index
cp ~/.local/share/rfc-qa/index.db /tmp/real-index/
docker build --platform linux/amd64 \
  --build-context index=/tmp/real-index \
  --build-context rfcs="$HOME/.local/share/rfc-qa/rfcs" \
  --tag rfc-qa:real .
```

For another index, put its `index.db` in a directory with an `index.sha256` beside it, written by
`sha256sum index.db`, and an `rfcs.sha256` written by `sha256sum rfc*.txt` in its RFCs' directory.
Then build with `index` and `index-list` pointing at the first and `rfcs` at the second. Its embedding
digest must still be the image's weights'.

## Running it

```
export ANTHROPIC_API_KEY=...
docker run --rm -e ANTHROPIC_API_KEY -p 127.0.0.1:8000:8000 --stop-timeout 40 rfc-qa:fixture
```

Then open `http://127.0.0.1:8000`. Each question is a model call, which is paid. Some things to
note about the options:

- **`-e ANTHROPIC_API_KEY`** passes the key from your shell when the container runs. It's never a
  build argument and never stored in the image, and Ollama doesn't get it. Without it the page loads
  but every question fails.
- **`-p 127.0.0.1:8000:8000`** publishes the port on this machine only. Without `127.0.0.1`, Docker
  publishes it on every address of the machine.
- **`--stop-timeout 40`** gives a question in flight time to finish when the container is stopped.
  Docker's default is 10 seconds, and an answer can take 30.

The supervisor gives Ollama as many threads as the container's CPU limit, by `--cpus` or
`--cpuset-cpus`, when that's below the machine's CPUs. Its log says how many. Two CPUs answer
comfortably: an embedding took about 50 ms. Ollama with the model loaded uses about 700 MB of memory.

## Health checks

The image declares no `HEALTHCHECK`, since each platform sets its own. Use the API's:

- `GET /health` returns 200 once the server is up, which is only after the model is loaded.
- `GET /ready` returns 200 when a question can be answered, and 503 when it can't, for example
  without a key.

[The HTTP API](api.md) describes both. The container's log is the server's request log, unchanged,
and from Ollama only warnings, errors and its thread count. If Ollama fails, the log also shows its
last 20 lines of error output.

## What's public and what's logged

- **No API pages.** The supervisor starts the server with `--no-docs`, so `/docs` and `/redoc` are
  404. `/openapi.json` is still served.
- **No question text.** The server runs without `--log-questions`, so its log holds each question's
  length and not its text, and `ANTHROPIC_LOG` has no effect on it. [Questions in the
  log](api.md#questions-in-the-log) says what stays possible.

## Testing the image

`tests/test_image.py` runs the image on an internal Docker network, beside a fake Anthropic and a
client container, so it needs no key and no internet, and makes no paid call. It's skipped unless
`RFC_QA_IMAGE` names the image. Build it with the fixture index as above, then:

```
RFC_QA_IMAGE=rfc-qa:fixture pytest tests/test_image.py
```

One of the tests is a visitor in a real browser. It opens the page the container serves in
headless Chromium, asks a question, and checks that the answer appears with a source linked to the
RFC Editor's page. It also checks that the browser console shows no error and that the page asks
nothing of any other origin. The browser runs in an image of its own, built by the test from
[`docker/browser/`](../docker/browser/): Microsoft's Playwright image, pinned by digest, with the
`playwright` package added from a lock file checked by hash. It joins the same internal network, so
it has no internet either. The first build pulls about 1 GB, and it's tagged
`rfc-qa-browser:test` and never pushed.

CI's `image` job runs the same commands on every pull request. It builds and tests the image, then
throws it away: it never publishes it.

## Moving a pin

The image's pins are in the `Dockerfile`, and the browser test's are in `docker/browser/`. After
moving Ollama or the weights, score the golden set again, as in [Evaluation](evaluation.md), before
trusting the image.

- **A base image:** replace the digest after `python:3.14-slim@` or `node:26-slim@`, from
  `docker buildx imagetools inspect python:3.14-slim`.
- **Ollama:** change the version in the archive's URL and its SHA-256, from the release's
  `sha256sum.txt`. Check that `lib/ollama` still has only GPU folders under it, compare the licence
  files with `OLLAMA_LICENCES` in `tests/test_image.py`, and copy the release's `LICENSE` to
  `docker/licenses/ollama/`.
- **The weights:** a new manifest has a new digest, so the index must be rebuilt with them. Copy the
  manifest byte for byte to `docker/embeddinggemma-manifest.json`, take the four files' SHA-256s from
  it, and replace the digest wherever the `Dockerfile` and `tests/test_image.py` give it. Then score
  the new index and list it in `docker/index.sha256`, with its RFCs in `docker/rfcs.sha256`.
- **The Python or npm packages:** update `requirements.txt` or `web/package-lock.json` as
  [CONTRIBUTING.md](../CONTRIBUTING.md) describes. The wheel's setuptools version is pinned in the
  `wheel` stage.
- **The browser test's image:** move its three parts together, since the `playwright` package only
  finds the browser build its own version expects. Replace the tag and digest in
  `docker/browser/Dockerfile`, from
  `docker buildx imagetools inspect mcr.microsoft.com/playwright/python:v<version>-noble`. Set the
  same version in `docker/browser/requirements.in`. Then regenerate the lock file with the command
  in its header:

  ```
  uv pip compile docker/browser/requirements.in --generate-hashes --universal --python-version 3.12 \
    --no-annotate -o docker/browser/requirements.txt
  ```

  Use the Python version the new image has.
- **The Gemma terms:** when the pages change, copy them again as
  [`docker/licenses/README.md`](../docker/licenses/README.md) describes.
