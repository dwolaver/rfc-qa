# Licences and terms shipped in the image

The image copies this folder to `/usr/share/licenses/rfc-qa/`. It holds what the parts it ships
don't carry themselves. Licence files that come with the base image, Ollama's libraries and the
Python packages stay where they are installed.

| File | What it is | Source | SHA-256 of the source |
| --- | --- | --- | --- |
| `gemma/TERMS_OF_USE.md` | The Gemma Terms of Use, last modified April 1, 2026, which cover EmbeddingGemma's weights | <https://gemma.ai/resources/terms.md.txt>, copied 2026-12-16 | `62ecf72b0b40271d6ef66d49368be0cfafe66ecb3b98a39ef0e9746af5983ba3` |
| `gemma/PROHIBITED_USE_POLICY.md` | The Gemma Prohibited Use Policy, last modified February 21, 2024 | <https://gemma.ai/resources/prohibited-use.md.txt>, copied 2026-12-16 | `d3ef3b21a7c5c291b15fcdbc1de75505d2e98ffd8b6f7fe191fcb0a9de4c4dfc` |
| `gemma/NOTICE` | The notice Section 3.1 of the terms requires | Section 3.1 of the terms above | |
| `dbip/NOTICE` | The credit and licence link that DB-IP's IP to Country Lite database asks for, under CC BY 4.0, for the list of the places served | <https://db-ip.com/db/download/ip-to-country-lite> and <https://creativecommons.org/licenses/by/4.0/> | |
| `ollama/LICENSE` | Ollama's MIT License, also inside its release archive's `GO_LICENSE` | <https://github.com/ollama/ollama/blob/v0.40.12/LICENSE> | `5934ed2ce0d15154bcdb9c85203210abac0da4314af34081e36df4599f90b226` |
| `sqlite-vec/LICENSE-MIT` | `sqlite-vec`'s MIT License, which its wheel doesn't include | <https://github.com/asg017/sqlite-vec/blob/v0.1.9/LICENSE-MIT> | `6ce72bbe12d975bd5286e5ab0a064c069693300c47bccbc57bec18485f1621ea` |
| `sqlite-vec/LICENSE-APACHE` | `sqlite-vec`'s Apache License 2.0, its other licence | <https://github.com/asg017/sqlite-vec/blob/v0.1.9/LICENSE-APACHE> | `a38070a94d4afd9cd710e3ce67bd1de78097cfe1784c1f0109ac95d3c196bfdc` |

The two Gemma texts are each the source's text word for word, after a heading that says where it
came from. They were checked against the text of the HTML pages, too. The licences are the files at
their release tags, unchanged.

The Markdown copies were taken because the pages can change while the weights' hash stays pinned.
The weights themselves bundle an older copy of the terms, from March 2025. When the pages change,
copy them again and update this table.

## What's compiled in

Some parts link other software and don't bring all of its notices. These files hold them. The
image's tests compare each file in the image with the SHA-256 below.

| File | What it is | Source | SHA-256 of the file |
| --- | --- | --- | --- |
| `cpython/license.rst` | CPython 3.14.11's licences and acknowledgements for incorporated software | <https://github.com/python/cpython/blob/v3.14.11/Doc/license.rst> | `8a7329b25131f64b2bea284155f0824876b1af9f4a2f970e6335751d97dfa6dd` |
| `cpython/expat-COPYING` | The licence of CPython 3.14.11's copy of expat, newer than the one in `license.rst` | <https://github.com/python/cpython/blob/v3.14.11/Modules/expat/COPYING> | `31b15de82aa19a845156169a17a5488bf597e561b2c318d159ed583139b25e87` |
| `mongo-driver/THIRD-PARTY-NOTICES` | The third-party notices of `mongo-driver` v2.9.2, linked into Ollama, whole | <https://github.com/mongodb/mongo-go-driver/blob/v2.9.2/THIRD-PARTY-NOTICES> | `163cf23ef82f3fc9932ff27d56bfb84ea9bda064f6bd70829588b9060436dc7a` |
| `ollama/go-modules.txt` | The Go modules linked into Ollama v0.40.12, with their versions and hashes, whose notices were reviewed | The binary's build information | `694f499b88c92dcf91c47058f5ca72e5140d6b22e82389cc630922d53f5fb7d6` |
| `rust/crates.json` | The Rust crates and toolchains linked into `pydantic_core` and `jiter`, with each source's hash | Their SBOMs and binaries, by `scripts/rust_notices.py` | `db9188d684e131b9f113f17024ef00df1d4eb58e8abcf298cf51f027102ae1ae` |
| `rust/CRATES.txt` | Those crates' licence and notice files, word for word | Each crate's archive on crates.io | `c181c53ac725f2999bfae2f40a2cfd244cda42f189f82abacfe6b2d6044213c5` |
| `rust/LIBRARY.txt` | The licence and notice files of each toolchain's standard library and the crates vendored in it | Each toolchain's `rust-src` archive | `c975e498719357dd2d4dc22904185ca98d6bb31662599f6e5ece7bd936580a9c` |
| `rust/library-1.100.0.html` | Rust 1.100.0's `COPYRIGHT-library.html`, committed as gzip and expanded by the build | The toolchain's `rustc` archive | `626556344c12679d7cab2c1aa2ce80de01937b62c2c88c62f0650a469be18799` |
| `rust/library-1.99.1.html` | Rust 1.99.1's `COPYRIGHT-library.html`, committed as gzip and expanded by the build | The toolchain's `rustc` archive | `5647be074c8edf7339fd863055923a8fc80bc5610a8d4661ec3b767b9d392c27` |
| `source-notices.txt` | The notices the review below found in source files' headers, word for word, with the licences some point to | Each entry names its source file and that file's SHA-256 | `14b3522e060e96d7c42f0078c7ae74aa39f203288518f215fa469a9a3ac1e570` |
| `reviewed-parts.txt` | The parts the review read, at their versions | The image | `f42d23d8ec9212d98e65d2dd1efe5098bc7a46d51439212a8a0537e3315b3fb3` |

`rust/` is written by `python -m scripts.rust_notices` from a built image, as `docs/docker.md` in
the repository says under "Moving a pin". Where a crate offers a choice of licences, the permissive one is taken: for `r-efi`, MIT or
Apache-2.0 and not the LGPL. `wit-bindgen-rt` 0.39.0 has no licence file, so it has the standard text
of Apache-2.0, which it offers, and says so.

## The review of source headers, 2026-12-18

Licence files don't hold every notice: some are only in the headers of source files. One review
looked for those, and `source-notices.txt` holds the 65 it found, with eight licences that they
point to. It was an engineering review and not legal advice, and it doesn't show that no other
notice exists.

What it read:

- CPython 3.14.11's C sources, its copies of expat, HACL* and mimalloc included.
- The 115 crates in `rust/crates.json`, the sources of `pydantic_core` 2.50.5 and `jiter` 0.19.0,
  and the standard libraries of Rust 1.100.0 and 1.99.1.
- `sqlite-vec` 0.1.9's C.
- The Go source files named in Ollama v0.40.12's binary, from Ollama, its 55 modules and Go
  1.26.10, and the C++ of llama.cpp b11901 that its libraries are built from.
- The C and C++ that Ollama, its modules and Go compile through cgo or patch into llama.cpp, and
  the files of the crates and standard libraries outside their main source folders.
- What built `charset-normalizer` 3.5.3's modules: Cython 3.3.1, whose licence puts no terms on
  compiled output.

How: one pass took every copyright line whose holder the shipped texts didn't name, and another
every comment with licence wording that the shipped texts didn't hold. Each was then read. A notice
in linked code ships even where the part's own licence probably covers it. Left out are code that
isn't built for linux/amd64, strings that repeat `cpython/license.rst`, and comments that only point
to a shipped licence or put code in the public domain. Where a header offers public domain or
another licence, as `stb_image`'s and miniaudio's do, public domain is taken.

What it couldn't see:

- code copied with no notice, or with one that has neither a copyright line nor licence wording;
- a second licence from a holder the shipped texts already name, if its wording matches theirs;
- C or C++ that a release was built from and doesn't publish.

Debian's packages weren't read: they rely on the copyright files they came with. The GCC runtime
code linked into native binaries is taken to fall under GCC's runtime library exception.

Repeat the review when a part in `reviewed-parts.txt` moves, before updating that file. The image's
tests fail until it's updated.
