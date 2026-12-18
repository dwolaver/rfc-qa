"""The Rust notices script, with the image and every download stood in: what it takes from the SBOMs
and binaries, what it refuses, and that it writes each text word for word, once, the same each run."""

import gzip
import hashlib
import io
import json
import tarfile

import pytest

from scripts import rust_notices

COMMIT = "a" * 40
VERSION = "1.99.1"
PAGE = b"<html>the library's notices</html>\n"
MIT = b"MIT License\n\nPermission is hereby granted...\n"
OWN = b"Copyright one's own author, no newline at the end"
APACHE = b"Apache License, Version 2.0\n"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def tarball(files):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:xz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def component(name, archive, scope="required", ref="registry+https://example/index", licence="MIT"):
    return {
        "name": name,
        "version": "1.0.0",
        "scope": scope,
        "bom-ref": f"{ref}#{name}@1.0.0",
        "hashes": [{"alg": "SHA-256", "content": sha(archive)}],
        "licenses": [{"expression": licence}],
    }


class World:
    """An image and the servers the script downloads from."""

    def __init__(self):
        self.one = tarball(
            {
                "one-1.0.0/LICENSE-MIT": MIT,
                "one-1.0.0/LICENSES/Own.txt": OWN,
                "one-1.0.0/src/license.rs": b"code, not a licence",
                "one-1.0.0/README.md": b"not a licence",
            }
        )
        self.two = tarball({"two-1.0.0/COPYING": MIT})
        self.rustc = tarball({"rustc/rustc/share/doc/rust/html/COPYRIGHT-library.html": PAGE})
        library = "rust-src/rust-src/lib/rustlib/src/rust/library"
        self.source = tarball(
            {
                f"{library}/vendor/memchr-2.8.3/LICENSE-MIT": MIT,
                f"{library}/core/src/lib.rs": b"code",
                "rust-src/rust-src/lib/rustlib/src/rust/LICENSE-OUTSIDE": b"not the library's",
            }
        )
        self.components = [component("one", self.one), component("two", self.two)]
        self.modules = [{"path": "a.so", "commits": [COMMIT], "versions": [VERSION]}]
        manifest = f"""
[pkg.rustc]
git_commit_hash = "{COMMIT}"
[pkg.rustc.target.{rust_notices.TARGET}]
xz_url = "https://dist/rustc.tar.xz"
xz_hash = "{sha(self.rustc)}"
[pkg.rust-src.target."*"]
xz_url = "https://dist/rust-src.tar.xz"
xz_hash = "{sha(self.source)}"
"""
        self.web = {
            rust_notices.CRATE_URL.format(name="one", version="1.0.0"): self.one,
            rust_notices.CRATE_URL.format(name="two", version="1.0.0"): self.two,
            rust_notices.MANIFEST_URL.format(version=VERSION): manifest.encode(),
            "https://dist/rustc.tar.xz": self.rustc,
            "https://dist/rust-src.tar.xz": self.source,
            rust_notices.APACHE_URL: APACHE,
        }

    def read(self, image):
        return {"sboms": [{"components": self.components}], "modules": self.modules}

    def run(self, out):
        return rust_notices.main(["image", "--out", str(out)], read=self.read, fetch=self.web.__getitem__)


@pytest.fixture
def world():
    return World()


def test_merges_sboms_and_leaves_out_excluded_and_path_crates():
    both = component("both", b"both")
    first = {"components": [both, component("builds", b"b", scope="excluded")]}
    second = {"components": [both, component("own", b"o", ref="path+file:///own"), component("also", b"a")]}
    found = rust_notices.required_crates([first, second, {"components": []}])
    assert [(c.name, c.version, c.sha256) for c in found] == [
        ("also", "1.0.0", sha(b"a")),
        ("both", "1.0.0", sha(b"both")),
    ]


def test_refuses_one_crate_with_two_hashes():
    sboms = [{"components": [component("both", b"1")]}, {"components": [component("both", b"2")]}]
    with pytest.raises(ValueError, match=r"both 1\.0\.0 has different SHA-256s"):
        rust_notices.required_crates(sboms)


def test_refuses_a_crate_with_no_hash():
    part = component("bare", b"") | {"hashes": []}
    with pytest.raises(ValueError, match=r"bare 1\.0\.0 has 0 SHA-256s"):
        rust_notices.required_crates([{"components": [part]}])


def test_refuses_a_name_that_would_change_the_url():
    with pytest.raises(ValueError, match="isn't a crate's name"):
        rust_notices.required_crates([{"components": [component("../../elsewhere", b"")]}])


@pytest.mark.parametrize(("commits", "versions"), [([COMMIT], []), ([], [VERSION])])
def test_refuses_a_module_that_doesnt_say_its_toolchain(commits, versions):
    with pytest.raises(ValueError, match=r"a\.so records"):
        rust_notices.toolchains([{"path": "a.so", "commits": commits, "versions": versions}])


def test_writes_the_record_and_each_text(world, tmp_path):
    assert world.run(tmp_path) == 0
    record = json.loads((tmp_path / "crates.json").read_text())
    assert [(c["name"], c["sha256"]) for c in record["crates"]] == [
        ("one", sha(world.one)),
        ("two", sha(world.two)),
    ]
    assert record["crates"][0]["files"] == {"LICENSE-MIT": sha(MIT), "LICENSES/Own.txt": sha(OWN)}
    [chain] = record["toolchains"]
    assert (chain["version"], chain["commit"]) == (VERSION, COMMIT)
    assert chain["rustc"]["sha256"] == sha(world.rustc)
    assert chain["library_html_sha256"] == sha(PAGE)
    assert gzip.decompress((tmp_path / f"library-{VERSION}.html.gz").read_bytes()) == PAGE


def test_identical_texts_are_written_once_under_each_crate(world, tmp_path):
    assert world.run(tmp_path) == 0
    text = (tmp_path / "CRATES.txt").read_bytes()
    assert text.count(MIT) == 1
    assert b"  one 1.0.0: LICENSE-MIT\n  two 1.0.0: COPYING\n" in text
    assert OWN in text
    assert b"not a licence" not in text


def test_the_standard_librarys_licence_files(world, tmp_path):
    assert world.run(tmp_path) == 0
    text = (tmp_path / "LIBRARY.txt").read_bytes()
    assert f"  Rust {VERSION}: library/vendor/memchr-2.8.3/LICENSE-MIT\n".encode() in text
    assert MIT in text
    assert b"not the library's" not in text


def test_a_second_run_writes_the_same_bytes(world, tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    assert world.run(first) == 0
    assert world.run(second) == 0
    assert {p.name: p.read_bytes() for p in first.iterdir()} == {
        p.name: p.read_bytes() for p in second.iterdir()
    }


def test_the_gzip_header_is_the_same_on_every_python(world, tmp_path):
    assert world.run(tmp_path) == 0
    header = (tmp_path / f"library-{VERSION}.html.gz").read_bytes()[:10]
    # No flags or name, no time, the most compression, and no operating system.
    assert header == b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\xff"


def test_removes_the_page_of_a_toolchain_no_longer_used(world, tmp_path):
    (tmp_path / "library-1.0.0.html.gz").write_bytes(b"old")
    assert world.run(tmp_path) == 0
    assert [p.name for p in tmp_path.glob("library-*")] == [f"library-{VERSION}.html.gz"]


@pytest.mark.parametrize(
    "url",
    [
        rust_notices.CRATE_URL.format(name="one", version="1.0.0"),
        "https://dist/rustc.tar.xz",
        "https://dist/rust-src.tar.xz",
    ],
)
def test_a_wrong_hash_writes_nothing(world, tmp_path, capsys, url):
    world.web[url] = b"something else"
    assert world.run(tmp_path) == 1
    assert f"{url} has SHA-256" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_refuses_a_manifest_for_another_commit(world, tmp_path, capsys):
    world.modules[0]["commits"] = ["b" * 40]
    assert world.run(tmp_path) == 1
    assert f"is commit {COMMIT}" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def without_licence(world, name, version, licence):
    archive = tarball({f"{name}-{version}/README.md": b"none here"})
    part = component(name, archive, licence=licence) | {"version": version}
    world.components.append(part)
    world.web[rust_notices.CRATE_URL.format(name=name, version=version)] = archive


def test_refuses_a_crate_with_no_licence_file(world, tmp_path, capsys):
    without_licence(world, "bare", "1.0.0", "Apache-2.0")
    assert world.run(tmp_path) == 1
    assert "bare 1.0.0 has no licence file" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_the_one_exception_gets_apaches_text_and_says_so(world, tmp_path, monkeypatch):
    monkeypatch.setattr(rust_notices, "APACHE_SHA256", sha(APACHE))
    without_licence(world, "wit-bindgen-rt", "0.39.0", "Apache-2.0 OR MIT")
    assert world.run(tmp_path) == 0
    text = (tmp_path / "CRATES.txt").read_bytes()
    assert f"  wit-bindgen-rt 0.39.0: {rust_notices.STANDARD_TEXT}\n".encode() in text
    assert APACHE in text
