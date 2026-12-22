# container-image Specification

## Purpose

Packages the page, the API, the index and the embedding service as one private container image that
answers questions on a CPU, with only the answer model outside it, and says under which terms its
parts are shipped.

## Requirements

### Requirement: Build one image that answers questions

The build SHALL produce one `linux/amd64` image holding the built page, the package with its `api`
extra at the lock's versions, the index, and Ollama with the embedding model's weights. It SHALL
hold no GPU libraries and no local answer model.

#### Scenario: Question asked of the container

- **WHEN** the container runs with a key and is asked a question its index covers
- **THEN** it returns a cited answer, with the question embedded inside the container on the CPU

#### Scenario: Contents

- **WHEN** the image's files are listed
- **THEN** they include the page, the index and the embedding model, and no CUDA or Vulkan library and no other model

### Requirement: Pin what the build downloads

The build SHALL pin each base image by digest, and SHALL check Ollama's archive and each of the
weights' files against a SHA-256 in the repository. It SHALL NOT resolve a model by its tag.

#### Scenario: Download changed

- **WHEN** a downloaded file's SHA-256 differs from the pinned one
- **THEN** the build fails

#### Scenario: Model tag moved

- **WHEN** the registry's `latest` tag moves to other weights
- **THEN** the build still gets the pinned weights

### Requirement: Accept only the expected index

The build SHALL take the index from outside the build context and SHALL fail unless its SHA-256 is
the one in the list given to the build, by default the committed list. It SHALL also fail unless
the embedding digest the index records is that of the image's weights.

#### Scenario: Another index

- **WHEN** the build is given a stale, fixture or otherwise different index with the committed list
- **THEN** the build fails

#### Scenario: Index of other weights

- **WHEN** the index matches its list but records a different embedding digest
- **THEN** the build fails

#### Scenario: No index

- **WHEN** the build is given no index
- **THEN** the build fails

### Requirement: Run without downloading

A running container SHALL download nothing, and SHALL need network access only to reach the answer
model. Ollama's cloud features SHALL be off.

#### Scenario: No internet

- **WHEN** the container runs on a network with no internet that reaches only a stand-in for the answer model
- **THEN** it starts, embeds the question and returns a cited answer

### Requirement: Serve only when the model is loaded

The container SHALL start Ollama, check that it reports the digest the index records, and embed
once with the index's settings before it starts the server. It SHALL keep the model loaded. It
SHALL exit with a nonzero status when any of these steps fails.

#### Scenario: Ready to answer

- **WHEN** `/health` first returns 200
- **THEN** Ollama lists the embedding model as loaded, with no expiry

#### Scenario: Digest differs

- **WHEN** Ollama reports another digest at startup
- **THEN** the container exits with a nonzero status without serving

### Requirement: Match embedding threads to the CPU limit

When the container's CPU limit, by pinned cores or by quota rounded up, is below the machine's
CPUs, embedding SHALL use as many threads as that limit. With no such limit it SHALL use Ollama's
default.

#### Scenario: Pinned to one core

- **WHEN** the container runs pinned to one core
- **THEN** the embedding runner reports one thread

#### Scenario: Pinned to two cores

- **WHEN** the container runs pinned to two cores and is asked a question
- **THEN** the runner reports two threads and the question is answered within the deadline

#### Scenario: Quota

- **WHEN** the container runs with a quota of 1.5 CPUs on a machine with more than two
- **THEN** the embedding runner reports two threads

#### Scenario: No limit

- **WHEN** the container runs with no CPU limit
- **THEN** Ollama isn't given a thread count

### Requirement: Keep the log readable

The container's log SHALL pass on the server's log unchanged and, from Ollama, only warnings,
errors and the embedding runner's thread count. When Ollama fails to start or ends by itself, the
log SHALL also show the last 20 lines of its error output.

#### Scenario: Questions answered

- **WHEN** the container answers questions without an error
- **THEN** its log has the server's line for each and no line from Ollama for each

#### Scenario: Ollama fails

- **WHEN** Ollama ends without a stop having been requested
- **THEN** the log shows the last lines of its error output

### Requirement: Stop cleanly

On SIGTERM or SIGINT the container SHALL let the server finish the questions in flight, then stop
Ollama, and exit with status 0. A server still running 35 seconds after the signal SHALL be
killed, and the status SHALL then be nonzero.

#### Scenario: Stopped during a question

- **WHEN** the container is stopped with a 40 second timeout while a question is in flight
- **THEN** the question gets its answer and the container exits with status 0

#### Scenario: Stopped during startup

- **WHEN** the container is stopped before the server has started
- **THEN** it stops Ollama and exits with status 0

### Requirement: Exit when a process dies

The container SHALL exit with a nonzero status, stopping the other process, when Ollama or the
server ends without a stop having been requested.

#### Scenario: Ollama dies

- **WHEN** Ollama is killed in a running container
- **THEN** the container exits with a nonzero status

#### Scenario: Server dies

- **WHEN** the server is killed in a running container
- **THEN** the container exits with a nonzero status

### Requirement: Keep the key to the run

The answer model's key SHALL be given only when the container runs. It SHALL NOT be a build
argument or be stored in the image, and SHALL NOT be passed to Ollama.

#### Scenario: Image inspected

- **WHEN** the image's history and configuration are inspected
- **THEN** neither names a key variable or holds a key

#### Scenario: Ollama's environment

- **WHEN** the container runs with a key
- **THEN** Ollama's environment doesn't hold it

#### Scenario: No key given

- **WHEN** the container runs without a key
- **THEN** `/health` returns 200 and `/ready` returns 503

### Requirement: Expose only the server

The container SHALL run as a user other than root and SHALL accept connections from outside it
only on the server's port, 8000. Answers without the RFCs SHALL be off. The documented run command
SHALL publish the port on `127.0.0.1` only.

#### Scenario: Ollama from outside

- **WHEN** another container on the same network connects to port 11434
- **THEN** the connection is refused

#### Scenario: User

- **WHEN** the container's processes are inspected
- **THEN** none runs as root

#### Scenario: Answers without the RFCs

- **WHEN** a question is answered by the container
- **THEN** the answer's `without_rfcs_url` is null

### Requirement: Carry the licences and terms of its parts

The image SHALL hold the Gemma Terms of Use, its Prohibited Use Policy and its Notice; the licence
and notice files of the base image, Ollama, `sqlite-vec`, the Python packages and what's compiled
into them; and the notices that a recorded review found in the source headers of what's compiled in.
It SHALL NOT hold Ollama's copy of `libgomp`, which comes without its licence.

#### Scenario: Terms in the image

- **WHEN** the image's licence directory is read
- **THEN** it holds the three Gemma texts and both licences, each Gemma text saying where it came from

#### Scenario: Licences that came with the parts

- **WHEN** the image is compared with the parts it was built from
- **THEN** none of their licence or copyright files for a shipped part is missing

#### Scenario: Rust linked into a Python package

- **WHEN** a Python package's bill of materials lists a required crate from a registry, or its binary records the Rust toolchain that built it
- **THEN** the image's licence directory has the notices of that crate at that version and hash, and of that toolchain's standard library and the crates vendored in it

#### Scenario: Software incorporated in CPython

- **WHEN** the image's licence directory is compared with the image's version of CPython
- **THEN** it holds that version's licences and acknowledgements for incorporated software, and its copy of expat's licence

#### Scenario: A notice in a source header

- **WHEN** the recorded review found a notice in a compiled-in source file that no licence or notice file held
- **THEN** the image's licence directory has it word for word, with the file it came from and that file's hash

#### Scenario: How far the review went

- **WHEN** someone reads the licence directory's index
- **THEN** they learn which parts were reviewed, at which versions, how, and what the review couldn't see

#### Scenario: Third-party code in a Go module

- **WHEN** the image's licence directory is compared with the version of `mongo-driver` linked into Ollama
- **THEN** it holds that version's third-party notices

#### Scenario: A pin moves

- **WHEN** CPython, a Python package with native code, a crate, a Rust toolchain, Ollama or the Go modules linked into it change and the notices or their record don't
- **THEN** the image's checks fail, naming what changed, and the guide says to repeat the review

#### Scenario: Ollama's copy of libgomp

- **WHEN** the image's Ollama libraries are listed and a question is embedded
- **THEN** no `libgomp` file is among them, and the embedding succeeds

### Requirement: Keep the image private

The image, its index and its RFC files SHALL be pushed or uploaded only to registries and buckets in
the owner's accounts, readable only by the owner, the owner's deploy workflow, the runtimes running
the image for the owner and the providers' service agents for those registries and runtimes. The
image SHALL NOT be published where the public can pull it, or given to anyone else without the
source its GPL and LGPL parts require. The documentation SHALL say all of this.

#### Scenario: Building from the guide

- **WHEN** someone reads how to build the image
- **THEN** they learn that it's private, where it may be pushed and who may read it there, and that all 59 RFCs stay, with the owner accepting RFC 793's risk

#### Scenario: A place to push

- **WHEN** a registry or bucket is to receive the image, its index or its RFC files, a fixture image included
- **THEN** it's used only if it's in the owner's account and every grant that allows reading it, default and inherited ones included, is to one of those four readers

#### Scenario: Another identity can read

- **WHEN** a public group, another person or organization, a service account other than the deploy workflow's and the runtimes', or a provider's agent for any other service can read that registry or bucket
- **THEN** nothing is pushed or uploaded there until that access is removed

#### Scenario: Someone else asks for a copy

- **WHEN** someone outside that boundary is to be given the image
- **THEN** the guide says that they aren't given it until the corresponding source of its GPL and LGPL parts can be given with it, and that a public registry stays forbidden

### Requirement: Ship the RFCs the index was built from

The image SHALL hold, read-only, each RFC its index holds, as one whole file exactly as the RFC
Editor published it, beside a README that credits the IETF and says each RFC stays under the notice
it carries.

#### Scenario: RFCs in the image

- **WHEN** the image's RFC folder is listed
- **THEN** it holds one file for each RFC number in the index, and the README

#### Scenario: RFC unchanged

- **WHEN** a shipped RFC file is compared with the RFC Editor's plain text of that RFC
- **THEN** the two are byte for byte the same, copyright notice and authors included

### Requirement: Accept only the expected RFC files

The build SHALL fail unless each RFC file it's given has its SHA-256 in a list in the repository, or
in a list given with the build, and the files are exactly the RFCs the index holds. The repository
SHALL hold the files' hashes, not their text.

#### Scenario: RFC file changed

- **WHEN** a file's SHA-256 isn't in the list
- **THEN** the build fails, naming the file

#### Scenario: RFC missing

- **WHEN** the index holds an RFC that no given file is
- **THEN** the build fails, naming the RFC

#### Scenario: RFC not in the index

- **WHEN** a file is given for an RFC that the index doesn't hold
- **THEN** the build fails, naming the file

#### Scenario: No RFC files

- **WHEN** the image is built without the RFC files
- **THEN** the build fails, saying how to give them

### Requirement: Keep the public surface small

The container SHALL run the server with the API's pages off and with questions not logged.

#### Scenario: API pages

- **WHEN** `/docs` and `/redoc` are requested from the container
- **THEN** each returns 404, and `/openapi.json` returns 200

#### Scenario: Question not in the log

- **WHEN** the container answers a question holding a marker
- **THEN** its log has the request's line with the question's length, and the marker is nowhere in it

#### Scenario: SDK's log asked for

- **WHEN** the container runs with `ANTHROPIC_LOG=debug` and answers a question holding a marker
- **THEN** the marker is nowhere in its log

### Requirement: Turn on every visitor guard with one switch

When the container runs with `RFC_QA_PUBLIC=1`, it SHALL start the server taking visitors'
addresses from the proxy's entry, answering only visitors in the places served by the list the image holds,
and limiting each visitor. Unset, empty or `0`, it SHALL start the server with all three off. Any
other value SHALL make the container exit with a nonzero status and a message naming the variable,
before it starts Ollama.

#### Scenario: Switch on

- **WHEN** the container runs with `RFC_QA_PUBLIC=1` and is asked a question with `X-Forwarded-For` ending in an address its list holds
- **THEN** the question is answered, and `/ready` says the guards are on

#### Scenario: Forged entry with the switch on

- **WHEN** the container runs with `RFC_QA_PUBLIC=1` and is asked a question whose `X-Forwarded-For` begins with an address the list holds and ends with one it doesn't
- **THEN** the response has status 403 and code `REGION_NOT_SERVED`

#### Scenario: Limit with the switch on

- **WHEN** the container runs with `RFC_QA_PUBLIC=1` and one visitor asks a sixth question within a minute
- **THEN** the response has status 429 and code `RATE_LIMITED`

#### Scenario: Switch off

- **WHEN** the container runs without `RFC_QA_PUBLIC` and is asked a question with `X-Forwarded-For` ending in an address the list doesn't hold
- **THEN** the question is answered, and `/ready` says the guards are off

#### Scenario: Unknown value

- **WHEN** the container runs with `RFC_QA_PUBLIC=true`
- **THEN** it exits with a nonzero status and a message naming `RFC_QA_PUBLIC`, and serves nothing

### Requirement: Hold the list of the places served

The image SHALL hold, read-only, the list of the places served from the repository and its note crediting DB-IP, and
its licence files SHALL credit DB-IP and link the CC BY 4.0 licence the list is under.

#### Scenario: List in the image

- **WHEN** the image is built from the repository
- **THEN** it holds the repository's list unchanged, and the switch's guard uses it

#### Scenario: Credit in the image

- **WHEN** the image's licence files are read
- **THEN** they credit DB-IP and link CC BY 4.0
