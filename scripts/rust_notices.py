"""Write the notices of the Rust linked into the image's Python packages.

Usage: python -m scripts.rust_notices IMAGE [--out DIR]

IMAGE is the built image, or its ``base`` stage, and is only read, in a container with no network. The
script takes each required crates.io crate from the packages' SBOMs, and each Rust toolchain from the
commit and version their native modules record. An SBOM doesn't list the standard library, so the
binaries are the only record of it. It writes, to ``docker/licenses/rust/`` unless told otherwise:

- ``crates.json``: what the notices are for, with each source's SHA-256.
- ``CRATES.txt``: each crate's licence and notice files, word for word.
- ``LIBRARY.txt``: the licence and notice files in each toolchain's ``rust-src`` archive, which cover
  dependencies of the standard library that ``COPYRIGHT-library.html`` misses.
- ``library-VERSION.html.gz``: each toolchain's ``COPYRIGHT-library.html``, which the build expands.

It downloads about 150 MB, and checks every archive: a crate against its SBOM's hash, and a
toolchain's against Rust's channel manifest, whose commit must be the binary's. Nothing downloaded is
run or written out as a file of its own. It exits 1, writing nothing, if a check fails.

It needs only the standard library, and isn't in the image.
"""

import argparse
import gzip
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

OUT = Path(__file__).resolve().parent.parent / "docker" / "licenses" / "rust"
CRATE_URL = "https://static.crates.io/crates/{name}/{name}-{version}.crate"
MANIFEST_URL = "https://static.rust-lang.org/dist/channel-rust-{version}.toml"
TARGET = "x86_64-unknown-linux-gnu"
APACHE_URL = "https://www.apache.org/licenses/LICENSE-2.0.txt"
APACHE_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
# The crates known to have no licence file, which their SBOMs offer under Apache-2.0.
WITHOUT_LICENCE_FILE = {("wit-bindgen-rt", "0.39.0")}
STANDARD_TEXT = "(no licence file in the crate: Apache-2.0's standard text, one of the licences it offers)"

# A licence or notice file by its name, or any file in a folder named for licences.
_LICENCE_FILE = re.compile(
    r"(^|/)((licen[cs]e|copying|notice|copyright|unlicense|authors)[^/]*|licen[cs]es/.+)$", re.I
)
_NAME = re.compile(r"[A-Za-z0-9_-]+")
_VERSION = re.compile(r"\d+\.\d+\.\d+[0-9A-Za-z.+-]*")
_RULE = "=" * 78

# Run by the image's Python: every SBOM, and what each native module records of the rustc that built it.
PROBE = r"""
import glob, json, re, sysconfig

site = sysconfig.get_path("purelib")
sboms = []
for path in sorted(glob.glob(site + "/*.dist-info/sboms/*.json")):
    with open(path) as file:
        sboms.append(json.load(file))
modules = []
for path in sorted(glob.glob(site + "/**/*.so*", recursive=True)):
    with open(path, "rb") as file:
        data = file.read()
    commits = {m.decode() for m in re.findall(rb"/rustc/([0-9a-f]{40})", data)}
    versions = {m.decode() for m in re.findall(rb"rustc version (\d+\.\d+\.\d+) \(", data)}
    if commits or versions:
        modules.append({"path": path, "commits": sorted(commits), "versions": sorted(versions)})
print(json.dumps({"sboms": sboms, "modules": modules}))
"""

Fetch = Callable[[str], bytes]


class Crate(NamedTuple):
    name: str
    version: str
    sha256: str
    license: str


class Toolchain(NamedTuple):
    version: str
    commit: str


def read_image(image: str) -> dict[str, Any]:
    """What the probe finds in ``image``."""
    command = ["docker", "run", "--rm", "--network", "none", "--entrypoint", "python3", image, "-c", PROBE]
    result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=300)
    found: dict[str, Any] = json.loads(result.stdout)
    return found


def required_crates(sboms: Sequence[Mapping[str, Any]]) -> list[Crate]:
    """The SBOMs' required crates from crates.io, merged and sorted. A crate with another scope only
    builds a wheel, and a path crate is the wheel's own. Raises ``ValueError`` for a crate with no
    SHA-256, or with two."""
    found: dict[tuple[str, str], Crate] = {}
    for sbom in sboms:
        for part in sbom.get("components", []):
            if part.get("scope", "required") != "required":
                continue
            if not str(part.get("bom-ref", "")).startswith("registry+"):
                continue
            name, version = part["name"], part["version"]
            if not _NAME.fullmatch(name) or not _VERSION.fullmatch(version):
                raise ValueError(f"{name!r} {version!r} isn't a crate's name and version")
            hashes = [h["content"] for h in part.get("hashes", []) if h["alg"] == "SHA-256"]
            if len(hashes) != 1:
                raise ValueError(f"{name} {version} has {len(hashes)} SHA-256s in its SBOM")
            licences = part.get("licenses", [])
            expression = licences[0].get("expression", "") if licences else ""
            crate = Crate(name, version, hashes[0], expression)
            earlier = found.setdefault((name, version), crate)
            if earlier.sha256 != crate.sha256:
                raise ValueError(f"{name} {version} has different SHA-256s in two SBOMs")
    return sorted(found.values())


def toolchains(modules: Sequence[Mapping[str, Any]]) -> list[Toolchain]:
    """The toolchains that built the native modules. Raises ``ValueError`` for a module that doesn't
    record exactly one commit and one version."""
    found = set()
    for module in modules:
        commits, versions = module["commits"], module["versions"]
        if len(commits) != 1 or len(versions) != 1:
            raise ValueError(f"{module['path']} records rustc commits {commits} and versions {versions}")
        found.add(Toolchain(versions[0], commits[0]))
    return sorted(found)


def download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=300) as response:
        data: bytes = response.read()
    return data


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _checked(fetch: Fetch, url: str, expected: str) -> bytes:
    data = fetch(url)
    if (actual := _sha256(data)) != expected:
        raise ValueError(f"{url} has SHA-256 {actual}, not {expected}")
    return data


def _files(archive: bytes, wanted: Callable[[str], bool]) -> dict[str, bytes]:
    """The archive's files that ``wanted`` takes, read into memory, by path below its top folder."""
    found = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:*") as tar:
        for member in tar:
            name = member.name.partition("/")[2]
            if member.isfile() and wanted(name) and (file := tar.extractfile(member)):
                found[name] = file.read()
    return found


def _is_notice(path: str) -> bool:
    return not path.endswith(".rs") and _LICENCE_FILE.search(path) is not None


def _gzipped(data: bytes) -> bytes:
    """``data`` as gzip with no timestamp, name or system, unlike ``gzip.compress``, whose system byte
    differs between Python versions."""
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0) as file:
        file.write(data)
    return buffer.getvalue()


def document(title: str, texts: Sequence[tuple[str, bytes]]) -> bytes:
    """Each text word for word, once, under everything it came from."""
    users: dict[bytes, list[str]] = {}
    for source, text in sorted(texts):
        users.setdefault(text, []).append(source)
    parts = [title.encode() + b"\n"]
    for text, sources in users.items():
        heading = "\n".join(["", _RULE, "From:", *(f"  {s}" for s in sources), _RULE, "", ""])
        parts += [heading.encode(), text if text.endswith(b"\n") else text + b"\n"]
    return b"".join(parts)


def _crate_notices(crate: Crate, fetch: Fetch) -> tuple[dict[str, Any], list[tuple[str, bytes]]]:
    url = CRATE_URL.format(name=crate.name, version=crate.version)
    files = _files(_checked(fetch, url, crate.sha256), _is_notice)
    if not files:
        if (crate.name, crate.version) not in WITHOUT_LICENCE_FILE or "Apache-2.0" not in crate.license:
            raise ValueError(f"{crate.name} {crate.version} has no licence file")
        files = {STANDARD_TEXT: _checked(fetch, APACHE_URL, APACHE_SHA256)}
    record = {**crate._asdict(), "files": {path: _sha256(text) for path, text in sorted(files.items())}}
    return record, [(f"{crate.name} {crate.version}: {path}", text) for path, text in files.items()]


def _library_notices(
    toolchain: Toolchain, fetch: Fetch
) -> tuple[dict[str, Any], list[tuple[str, bytes]], bytes]:
    manifest = tomllib.loads(fetch(MANIFEST_URL.format(version=toolchain.version)).decode())["pkg"]
    commit = manifest["rustc"]["git_commit_hash"]
    if commit != toolchain.commit:
        raise ValueError(f"Rust {toolchain.version} is commit {commit}, not {toolchain.commit}")

    rustc, source = manifest["rustc"]["target"][TARGET], manifest["rust-src"]["target"]["*"]
    pages = _files(
        _checked(fetch, rustc["xz_url"], rustc["xz_hash"]),
        lambda path: path.rpartition("/")[2] == "COPYRIGHT-library.html",
    )
    if len(pages) != 1:
        raise ValueError(f"Rust {toolchain.version} has {len(pages)} COPYRIGHT-library.html files")
    folder = "/src/rust/library/"
    files = _files(
        _checked(fetch, source["xz_url"], source["xz_hash"]),
        lambda path: folder in path and _is_notice(path.split(folder, 1)[1]),
    )
    if not files:
        raise ValueError(f"Rust {toolchain.version}'s rust-src has no licence file")

    page = next(iter(pages.values()))
    record = {
        **toolchain._asdict(),
        "rustc": {"url": rustc["xz_url"], "sha256": rustc["xz_hash"]},
        "rust_src": {"url": source["xz_url"], "sha256": source["xz_hash"]},
        "library_html_sha256": _sha256(page),
    }
    prefix = f"Rust {toolchain.version}: library/"
    return record, [(prefix + path.split(folder, 1)[1], text) for path, text in files.items()], page


def build(crates: Sequence[Crate], chains: Sequence[Toolchain], fetch: Fetch) -> dict[str, bytes]:
    """Every file to write, by name. The same inputs give the same bytes."""
    out: dict[str, bytes] = {}
    crate_records, crate_texts = [], []
    for crate in crates:
        record, texts = _crate_notices(crate, fetch)
        crate_records.append(record)
        crate_texts += texts

    chain_records, library_texts = [], []
    for chain in chains:
        record, texts, page = _library_notices(chain, fetch)
        chain_records.append(record)
        library_texts += texts
        out[f"library-{chain.version}.html.gz"] = _gzipped(page)

    records = {"crates": crate_records, "toolchains": chain_records}
    out["crates.json"] = (json.dumps(records, indent=2) + "\n").encode()
    out["CRATES.txt"] = document("Licences and notices of the Rust crates linked in", crate_texts)
    out["LIBRARY.txt"] = document("Licences and notices in Rust's standard library", library_texts)
    return out


def main(
    argv: Sequence[str] | None = None,
    read: Callable[[str], dict[str, Any]] = read_image,
    fetch: Fetch = download,
) -> int:
    parser = argparse.ArgumentParser(description="Write the notices of the Rust linked into the image.")
    parser.add_argument("image", help="the built image, or its base stage")
    parser.add_argument("--out", type=Path, default=OUT, help="where to write (default: %(default)s)")
    args = parser.parse_args(argv)
    try:
        found = read(args.image)
        crates, chains = required_crates(found["sboms"]), toolchains(found["modules"])
        files = build(crates, chains, fetch)
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as error:
        print(f"rust_notices: {error}", file=sys.stderr)
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    for old in args.out.glob("library-*.html.gz"):
        if old.name not in files:
            old.unlink()
    for name, data in files.items():
        (args.out / name).write_bytes(data)
    versions = ", ".join(chain.version for chain in chains)
    print(f"{len(crates)} crates and rustc {versions}: wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
