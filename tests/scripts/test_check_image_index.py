"""The build's check of the index: the list's format, and that an index must be both listed and embedded
with the image's weights. Then its check of the RFC files shipped beside the index: each listed under
its name, and exactly the RFCs the index holds."""

import hashlib
from pathlib import Path

import pytest

from rfc_qa.chunk import Chunk
from scripts import check_image_index
from tests.conftest import REPO_ROOT, build_vector_index
from tests.fake_ollama import FAKE_DIGEST

HASH = "c4477ab9560c39ae5b225cfb8869e4440478f89419dbf201545d8978ce92b687"
OTHER = "0" * 64
COMMITTED_LIST = Path(REPO_ROOT) / "docker" / "index.sha256"
COMMITTED_RFC_LIST = Path(REPO_ROOT) / "docker" / "rfcs.sha256"


def test_reads_hashes_with_what_each_is():
    text = f"# The indexes.\n\n{HASH}  index.db of 2026-12-16\n{OTHER}  another index\n"
    assert check_image_index.read_index_list(text) == {HASH: "index.db of 2026-12-16", OTHER: "another index"}


def test_sha256sums_output_is_a_list():
    assert check_image_index.read_index_list(f"{HASH}  index.db\n") == {HASH: "index.db"}


@pytest.mark.parametrize(
    "line",
    [
        HASH,  # nothing says what it is
        f"{HASH} index.db",  # one space
        f"{HASH.upper()}  index.db",
        f"{HASH[:-1]}  index.db",
        f"sha256:{HASH}  index.db",
        f"  {HASH}  index.db",
    ],
)
def test_refuses_a_malformed_line(line):
    with pytest.raises(ValueError, match="line 2"):
        check_image_index.read_index_list(f"# header\n{line}\n")


def test_refuses_a_hash_listed_twice():
    with pytest.raises(ValueError, match="again"):
        check_image_index.read_index_list(f"{HASH}  one\n{HASH}  two\n")


def test_the_committed_list_is_well_formed():
    listed = check_image_index.read_index_list(COMMITTED_LIST.read_text(encoding="utf-8"))
    assert listed, "docker/index.sha256 lists no index"


@pytest.fixture
def index(tmp_path):
    chunk = Chunk("c1", 793, "TCP", "tcp", "3.5", "Establishing a connection", "The three-way handshake.")
    return Path(build_vector_index([chunk], tmp_path / "index.db"))


def write_list(tmp_path, *hashes):
    path = tmp_path / "index.sha256"
    path.write_text("".join(f"{h}  an index\n" for h in hashes), encoding="utf-8")
    return path


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_listed_index_of_these_weights_passes(index, tmp_path, capsys):
    index_list = write_list(tmp_path, OTHER, sha256(index))
    assert check_image_index.check(index, index_list, FAKE_DIGEST) == []
    rfcs, rfc_list = rfc_files(tmp_path)
    assert check_image_index.main([str(index), str(index_list), FAKE_DIGEST, str(rfcs), str(rfc_list)]) == 0
    assert sha256(index) in capsys.readouterr().out


def test_an_unlisted_index_fails(index, tmp_path, capsys):
    index_list = write_list(tmp_path, OTHER)
    (problem,) = check_image_index.check(index, index_list, FAKE_DIGEST)
    assert "doesn't list" in problem
    rfcs, rfc_list = rfc_files(tmp_path)
    assert check_image_index.main([str(index), str(index_list), FAKE_DIGEST, str(rfcs), str(rfc_list)]) == 1


def test_an_empty_list_allows_nothing(index, tmp_path):
    index_list = tmp_path / "index.sha256"
    index_list.write_text("# none yet\n", encoding="utf-8")
    (problem,) = check_image_index.check(index, index_list, FAKE_DIGEST)
    assert "doesn't list" in problem


def test_an_index_of_other_weights_fails_even_when_listed(index, tmp_path):
    index_list = write_list(tmp_path, sha256(index))
    (problem,) = check_image_index.check(index, index_list, "another0digest")
    assert f"embedded with digest {FAKE_DIGEST}" in problem


def test_both_failures_are_reported(index, tmp_path):
    assert len(check_image_index.check(index, write_list(tmp_path, OTHER), "another0digest")) == 2


def test_no_index_fails(tmp_path):
    (problem,) = check_image_index.check(tmp_path / "index.db", write_list(tmp_path, OTHER), FAKE_DIGEST)
    assert "--build-context index=DIR" in problem


def test_a_malformed_list_fails(index, tmp_path):
    index_list = tmp_path / "index.sha256"
    index_list.write_text("not a hash\n", encoding="utf-8")
    (problem,) = check_image_index.check(index, index_list, FAKE_DIGEST)
    assert "Can't read the index list" in problem


def test_an_index_without_vectors_fails(tmp_path):
    not_an_index = tmp_path / "index.db"
    not_an_index.write_bytes(b"not sqlite")
    problems = check_image_index.check(not_an_index, write_list(tmp_path, sha256(not_an_index)), FAKE_DIGEST)
    assert any("Can't read how the index was embedded" in p for p in problems)


def test_usage_needs_five_arguments(capsys):
    assert check_image_index.main(["one"]) == 2
    assert check_image_index.main(["one", "two", "three"]) == 2


# --- The RFC files ---------------------------------------------------------------------------------


def rfc_files(tmp_path, numbers=(793,), listed=None):
    """A folder with rfcN.txt for each number, and a list of their hashes, or of ``listed``'s names."""
    rfcs = tmp_path / "rfcs"
    rfcs.mkdir(exist_ok=True)
    for number in numbers:
        (rfcs / f"rfc{number}.txt").write_text(f"RFC {number}\nCopyright notice.\n", encoding="utf-8")
    names = [f"rfc{n}.txt" for n in numbers] if listed is None else listed
    rfc_list = tmp_path / "rfcs.sha256"
    rfc_list.write_text(
        "# The RFC files.\n" + "".join(f"{sha256(rfcs / name)}  {name}\n" for name in names), encoding="utf-8"
    )
    return rfcs, rfc_list


def test_reads_rfc_files_by_name():
    assert check_image_index.read_rfc_list(f"# header\n\n{HASH}  rfc793.txt\n") == {"rfc793.txt": HASH}


@pytest.mark.parametrize(
    "line", [f"{HASH}  index.db", f"{HASH}  rfc0793.txt", f"{HASH}  rfcs/rfc793.txt", HASH]
)
def test_refuses_a_line_that_isnt_an_rfc_file(line):
    with pytest.raises(ValueError, match="line 1"):
        check_image_index.read_rfc_list(f"{line}\n")


def test_refuses_a_file_listed_twice():
    with pytest.raises(ValueError, match="again"):
        check_image_index.read_rfc_list(f"{HASH}  rfc793.txt\n{OTHER}  rfc793.txt\n")


def test_the_committed_rfc_list_is_well_formed():
    listed = check_image_index.read_rfc_list(COMMITTED_RFC_LIST.read_text(encoding="utf-8"))
    assert len(listed) == 59, "docker/rfcs.sha256 doesn't list the 59 RFCs of the listed index"


def test_listed_files_of_the_indexs_rfcs_pass(index, tmp_path):
    assert check_image_index.check_rfcs(index, *rfc_files(tmp_path)) == []


def test_a_changed_file_fails_naming_it(index, tmp_path):
    rfcs, rfc_list = rfc_files(tmp_path)
    with (rfcs / "rfc793.txt").open("a", encoding="utf-8") as file:
        file.write("One more line.\n")
    (problem,) = check_image_index.check_rfcs(index, rfcs, rfc_list)
    assert "rfc793.txt's SHA-256 isn't listed" in problem


def test_a_file_listed_under_another_name_fails(index, tmp_path):
    rfcs, rfc_list = rfc_files(tmp_path)
    rfc_list.write_text(f"{sha256(rfcs / 'rfc793.txt')}  rfc9293.txt\n", encoding="utf-8")
    (problem,) = check_image_index.check_rfcs(index, rfcs, rfc_list)
    assert "rfc793.txt's SHA-256 isn't listed" in problem


def test_a_missing_rfc_fails_naming_it(tmp_path):
    chunks = [
        Chunk("c1", 793, "TCP", "tcp", "3.5", "Establishing a connection", "The three-way handshake."),
        Chunk("c2", 9293, "TCP", "tcp", "3.5", "Establishing a connection", "The three-way handshake."),
    ]
    index = Path(build_vector_index(chunks, tmp_path / "index.db"))
    (problem,) = check_image_index.check_rfcs(index, *rfc_files(tmp_path))
    assert problem == "The index holds RFC 9293, but no rfc9293.txt was given."


def test_a_file_of_an_rfc_not_in_the_index_fails_naming_it(index, tmp_path):
    (problem,) = check_image_index.check_rfcs(index, *rfc_files(tmp_path, numbers=(793, 9293)))
    assert problem == "rfc9293.txt was given, but the index doesn't hold RFC 9293."


def test_a_file_not_named_as_an_rfc_fails(index, tmp_path):
    rfcs, rfc_list = rfc_files(tmp_path)
    (rfcs / "notes.md").write_text("notes\n", encoding="utf-8")
    (problem,) = check_image_index.check_rfcs(index, rfcs, rfc_list)
    assert "notes.md isn't an RFC file" in problem


@pytest.mark.parametrize("make", [False, True])
def test_no_rfc_files_fail_saying_how_to_give_them(index, tmp_path, make):
    rfcs = tmp_path / "rfcs"
    if make:
        rfcs.mkdir()
    (problem,) = check_image_index.check_rfcs(index, rfcs, tmp_path / "rfcs.sha256")
    assert "--build-context rfcs=DIR" in problem


def test_a_malformed_rfc_list_fails(index, tmp_path):
    rfcs, rfc_list = rfc_files(tmp_path)
    rfc_list.write_text("not a hash\n", encoding="utf-8")
    problems = check_image_index.check_rfcs(index, rfcs, rfc_list)
    assert problems == [
        f"Can't read the RFC list {rfc_list}: "
        "line 1 isn't a lowercase SHA-256, two spaces and rfcN.txt: 'not a hash'"
    ]


def test_main_reports_rfc_failures(index, tmp_path, capsys):
    index_list = write_list(tmp_path, sha256(index))
    rfcs, rfc_list = rfc_files(tmp_path, numbers=(793, 9293))
    assert check_image_index.main([str(index), str(index_list), FAKE_DIGEST, str(rfcs), str(rfc_list)]) == 1
    assert "rfc9293.txt was given" in capsys.readouterr().err
