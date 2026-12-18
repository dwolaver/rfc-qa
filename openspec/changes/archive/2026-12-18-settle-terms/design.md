# Design

## Context

See proposal.md, "Why". Decision 7 of the archived `scope-cloud-cd` change left two things to this one: the
notices of Ollama's Go modules, and TLP 6.0's status. Both were examined on 2026-12-18, with the
image's other parts, in a fixture image built from the current pins. This is an engineering review,
not legal advice.

### Measured

| Part | Finding |
| --- | --- |
| Ollama v0.40.12's Go | 55 linked modules, whose archives match the hashes in the binary. Their license and notice files, and Go's, are in `GO_LICENSE` with Ollama's own license, except those listed below |
| Missing from `GO_LICENSE` | `mongo-driver` v2.9.2's `THIRD-PARTY-NOTICES`. Also `PATENTS` grants, and notices of folders whose source paths aren't in the binary |
| `pydantic_core` 2.50.5 and `jiter` 0.19.0 | Their SBOMs name 115 required crates from crates.io once merged, `jiter` among them as `pydantic_core` takes it from there. They hold no license texts |
| Those crates | The hashes the SBOMs give match crates.io's archives. All but `wit-bindgen-rt` 0.39.0 hold the full text of an allowed license |
| Rust's standard library | In both binaries and neither SBOM. They record rustc 1.100.0 (`0ef1bc386059`) and 1.99.1 (`58cf8f9c35b3`), whose release archives each hold a `COPYRIGHT-library.html` of about 1.5 MB. It lacks five of the library's dependencies: `addr2line`, `adler2`, `miniz_oxide`, `object` and `memchr`. Each toolchain's `rust-src` archive has their license files |
| CPython 3.14.11 | The image's license file lacks "Licenses and Acknowledgements for Incorporated Software", which is in `Doc/license.rst`. That lacks the notice of HACL*, which the hash modules link, and has an older one for expat than `Modules/expat/COPYING` |
| Source headers | 65 notices that no license or notice file held, in CPython, the crates, both standard libraries, Go, six of its modules, Ollama and llama.cpp (decision 8) |
| `libgomp.so.1.0.0` | GCC's, under GPL-3 with the runtime exception, shipped by Ollama without license or source. No file in the image's Ollama names it. With it replaced by an empty file, the container embedded and became healthy, on the one CPU variant tried |
| Debian | 87 packages, all with copyright files. 54 source packages mention the GPL or LGPL |

### Inferred, not measured

- `PATENTS` files grant rights and needn't be shipped.
- Folders of a Go module with no source path in the binary aren't linked, so need no notice.
- An SBOM's `excluded` components only build the wheel. Its `required` ones may include crates for
  other platforms, whose notices do no harm.
- `stb_image`, in `libmtmd`, is taken under its public-domain option. Cython's `COPYING.txt` puts no
  terms on compiled output, so `charset-normalizer`'s binaries need no more notices.
- The GCC runtime code linked into native binaries falls under GCC's runtime library exception.
- The other 13 CPU variants work without `libgomp`, as none names it.

### TLP 6.0

- The [IPMC's page][tlp] had only drafts on 2026-12-18, and calls 2026-12-01 a working date that
  "has not been officially set". Its [minutes of 2026-11-11][minutes] plan to finalize the updates
  that week. No adoption notice was found after that.
- The [draft][tlp6] applies only to documents published after it takes effect (2.b) and leaves
  earlier ones under the policy of their own time (2.c). An amendment can't take effect sooner than
  30 days after it's posted (2.e). The draft was posted on 2026-07-19, and the newest of the 59,
  RFC 9846, is from July 2026.

## Goals / Non-Goals

**Goals:**

- Ship the notices of what's compiled in, from sources checked by hash.
- Make a moved pin fail until its notices are looked at.
- Make "private" something changes 3 and 5 can check.

**Non-Goals:**

- Creating registries or buckets, or pushing anything.
- Archiving corresponding source, or a smaller base.
- A general license scanner for every dependency, or a committed one for source headers.
- A promise that no notice exists beyond those the recorded review found.

## Decisions

### 1. A private push is inside the owner's boundary

The boundary is the spec's: the owner's accounts, and four readers: the owner, the owner's deploy
workflow, the runtimes acting for the owner, and the providers' service agents for those registries
and runtimes. The agents can't be left out. Cloud Run [pulls with its service agent][ar-access],
which Google manages, and that agent's [role][run-roles] can also read the project's buckets, so
they can't be limited to pulling either. An agent for any other service, such as scanning or builds,
is outside, and so is a default service account that reads through a project-wide role.

A push inside the boundary is treated as not distributing the image to others. GPL-3 defines
conveying as what "enables other parties to make or receive copies", and GPL-2 doesn't address
hosts, so this is a reading and not a certainty. It doesn't rest on GPL-3's allowance for hosts in
section 2, which has its own condition for material whose copyright one doesn't hold.

If anyone else is to get the image, the corresponding source comes first. The package versions it
would need are in each image's dpkg status.

Considered: allowing any agent of the provider, which would admit services the deploy doesn't use;
archiving source beside each digest, which costs a release step, storage and upkeep for
a copy nobody else receives; and a smaller base, which redoes step 7's measurements and still leaves
some GPL parts.

### 2. The RFCs, as scoped

All 59 stay, the index and the whole files ship together, and the owner accepts RFC 793's small
risk. TLP 6.0 isn't waited for, since its draft doesn't reach these documents. The v0.8.0 release
looks at its status again.

Considered: waiting for 6.0, which has no set date and by its own terms wouldn't change these RFCs'
terms.

### 3. Crate notices are generated once and committed

`scripts/rust_notices.py`, which uses only the standard library and isn't in the image, reads the
SBOMs and binaries of the built image and writes `docker/licenses/rust/`:

- `crates.json`: each required registry crate's name, version, SHA-256 and license expression, the
  files taken from it, and each toolchain's version, commit and archive hash;
- `CRATES.txt`: each license and notice file word for word, under the crates it came from, with
  identical texts written once;
- `LIBRARY.txt`: the same for the license files in each toolchain's `rust-src` archive (decision 4).

It downloads each crate from `static.crates.io` and refuses a wrong hash or a crate with no license
file. The one exception is written in the script: `wit-bindgen-rt` 0.39.0, whose SBOM offers
Apache-2.0, gets that license's standard text with a line saying so. Where a crate offers a choice,
the permissive option is taken, which for `r-efi` is MIT or Apache-2.0 rather than the LGPL.

Considered: fetching at image build, which adds over a hundred downloads to each build and leaves
the texts out of review; and `cargo-about`, which needs a Rust toolchain and each wheel's source.

### 4. The standard library's notices come from two archives

The script takes `COPYRIGHT-library.html` from each toolchain's release archive, checked against the
channel manifest's hash, and commits it as a gzip file with no timestamp, named for the version. A
build stage expands them, so the image holds plain files. Because that HTML misses five
dependencies, the script also takes the license and notice files under `library/` in the toolchain's
`rust-src` archive, checked against the same manifest, into `LIBRARY.txt`.

Considered: committing 3 MB of HTML, which swamps the diff; and fetching both archives at build,
about 140 MB for two files.

### 5. CPython's and mongo-driver's notices are copied

All three are committed byte for byte, marked `-text` in `.gitattributes`, and listed with source and
hash in `docker/licenses/README.md`.

| File | Source | SHA-256 |
| --- | --- | --- |
| `cpython/license.rst` | [`Doc/license.rst` at v3.14.11][cpython] | `8a7329b25131f64b2bea284155f0824876b1af9f4a2f970e6335751d97dfa6dd` |
| `cpython/expat-COPYING` | [`Modules/expat/COPYING` at v3.14.11][expat] | `31b15de82aa19a845156169a17a5488bf597e561b2c318d159ed583139b25e87` |
| `mongo-driver/THIRD-PARTY-NOTICES` | [The file at v2.9.2][mongo] | `163cf23ef82f3fc9932ff27d56bfb84ea9bda064f6bd70829588b9060436dc7a` |

The whole `mongo-driver` file ships, though only its BSON packages are linked, because picking
sections would need a judgment at each move.

### 6. `libgomp` is filtered out

`kept()` in the Dockerfile's `ollama` stage drops names starting `libgomp`, and the build fails if
another file there needs it. Dropping it removes the obligation.

Considered: shipping GCC's license and source for a library nothing uses.

### 7. The image tests hold notices to what's in the image

- The SBOMs' required registry crates equal `crates.json`'s, by name, version and hash.
- The rustc commits in every native Python module equal `crates.json`'s toolchains.
- CPython's version, each native Python package's, and the Ollama binary's Go version and hash
  equal `docker/licenses/reviewed-parts.txt`. The hash catches a new llama.cpp or Go, which the
  module list wouldn't.
- The modules in the Ollama binary's build information equal `docker/licenses/ollama/go-modules.txt`,
  so a new Ollama asks for this review again.
- Every committed notice is in the image with the hash recorded for it, and no `libgomp` is.

None downloads anything, so CI needs no new network access.

### 8. Header notices ship as far as a recorded review found them

`docker/licenses/source-notices.txt` holds the notices, each word for word under its part, source and
file hashes, and the upstream license where a header only points to one. The review, on 2026-12-18,
read the sources of CPython's compiled C, the 115 crates, the two wheels' own Rust, both standard
libraries, `sqlite-vec`, the Go source files named in the Ollama binary, and llama.cpp b11901 as
Ollama builds it, with the C compiled through cgo and Ollama's patches to llama.cpp. It made two
passes over each:

1. every copyright line whose holder the shipped texts didn't name;
2. every comment block with license wording that the shipped texts didn't hold.

A notice found in linked code ships even where the module's own license probably covers it, so
shipping doesn't rest on that judgment. Left out are code that isn't built for linux/amd64
(`_winapi`, mimalloc's Emscripten part, SYCL, KleidiAI), strings that repeat `license.rst`, and
comments that only point to a shipped license or dedicate code to the public domain.

It can't see code copied with no notice, a notice with neither a copyright line nor license wording,
a second license from a holder already named if its wording matches a shipped one, or a notice in C
that a release built from sources it doesn't publish. Debian's parts rely on their copyright files.

Considered: a committed scanner that fails on a new notice, which needs a long allowlist and is the
general scanner this change doesn't want; and license files alone, which knowingly leaves out the
notices found.

## Risks / Trade-offs

- [The reading of "private" is wrong] → Every notice ships anyway, the boundary is narrow, and
  source can be gathered from the recorded versions.
- [A grant widens the boundary, by default or later] → Changes 3 and 5 check every grant that allows
  reading, inherited ones included, when they create and use the registries and buckets.
- [The review missed a notice] → Its method and limits are in the image. It's repeated when a part
  moves, and a notice found later is added.
- [An SBOM omits something linked] → The standard library was such a case and is covered by the
  recorded toolchain. Others wouldn't be seen by these tests.
- [A wheel with Rust arrives with no SBOM] → The toolchain test fails on its rustc commit.
- [A CPU variant needs `libgomp`] → The build's check reads every variant, and the image test
  embeds on the runner's.
- [gitleaks flags a license text] → Look at the finding, and allow only that file and rule if it's
  false.
- [TLP 6.0 is adopted with other applicability] → The check at v0.8.0.

## Migration Plan

None to run. The next build picks the notices up. Merging allows private pushes, and the first is
change 3's. Reverting the change restores the ban.

[ar-access]: https://cloud.google.com/artifact-registry/docs/access-control
[run-roles]: https://cloud.google.com/iam/docs/roles-permissions/run
[tlp]: https://www.ietf-ipm.org/tlp/
[tlp6]: https://www.ietf-ipm.org/uploads/IETF-IPMC-IETF-Technical-License-Provisions-6.0-DRAFT-JULY-19-2026-clean.pdf
[minutes]: https://www.ietf-ipm.org/uploads/2026-11-11-board-minutes.pdf
[cpython]: https://github.com/python/cpython/blob/v3.14.11/Doc/license.rst
[expat]: https://github.com/python/cpython/blob/v3.14.11/Modules/expat/COPYING
[mongo]: https://github.com/mongodb/mongo-go-driver/blob/v2.9.2/THIRD-PARTY-NOTICES
