"""Check, while the image is built, that its index and RFC files are ones it may hold.

Usage: python check_image_index.py INDEX LIST DIGEST RFCS RFC_LIST

The index's SHA-256 must be in LIST, and the embedding digest it records must be DIGEST, the SHA-256
of the weights' manifest. Either alone isn't enough: every index of these weights records the same
digest, a fixture index too, and a listed index could have been built with other weights.

RFCS is the folder of RFC files the image ships beside the index, each named ``rfcN.txt``. Each
file's SHA-256 must be listed under its name in RFC_LIST, and the files must be exactly the RFCs the
index holds, so that each RFC's notices and authors ship with its text.

LIST has one index a line: its SHA-256 in lowercase hex, two spaces, and what it is, as ``sha256sum``
writes it. RFC_LIST has the same format, with each file's name as what it is. Blank lines and lines
starting with ``#`` are ignored. It exits 1 with a message for each failed check.
"""

import hashlib
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from rfc_qa.errors import RfcQaError
from rfc_qa.retrieval.keyword_index import list_rfcs
from rfc_qa.retrieval.retriever import index_embedding

_LINE = re.compile(r"(?P<hash>[0-9a-f]{64})  (?P<what>\S.*)")
_RFC_FILE = re.compile(r"rfc(?P<number>[1-9][0-9]*)\.txt")


def read_index_list(text: str) -> dict[str, str]:
    """The SHA-256s a list allows, each with what it says the index is. Raises ``ValueError`` naming
    the first line that isn't a hash, two spaces and a description, or a hash listed twice."""
    allowed: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        match = _LINE.fullmatch(line.rstrip())
        if match is None:
            raise ValueError(f"line {number} isn't a lowercase SHA-256, two spaces and what it is: {line!r}")
        if match["hash"] in allowed:
            raise ValueError(f"line {number} lists {match['hash']} again")
        allowed[match["hash"]] = match["what"]
    return allowed


def read_rfc_list(text: str) -> dict[str, str]:
    """Each listed file's name with its SHA-256. Raises ``ValueError`` naming the first line that isn't
    a hash, two spaces and an ``rfcN.txt`` name, or a name listed twice."""
    listed: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        match = _LINE.fullmatch(line.rstrip())
        if match is None or _RFC_FILE.fullmatch(match["what"]) is None:
            raise ValueError(f"line {number} isn't a lowercase SHA-256, two spaces and rfcN.txt: {line!r}")
        if match["what"] in listed:
            raise ValueError(f"line {number} lists {match['what']} again")
        listed[match["what"]] = match["hash"]
    return listed


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check(index: Path, index_list: Path, digest: str) -> list[str]:
    """The reasons ``index`` may not be built into the image, or none."""
    if not index.is_file():
        return [f"No index at {index}: give one with --build-context index=DIR, holding index.db."]
    problems = []
    found = sha256_of(index)
    try:
        allowed: dict[str, str] | None = read_index_list(index_list.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        problems.append(f"Can't read the index list {index_list}: {exc}")
        allowed = None
    if allowed is not None and found not in allowed:
        problems.append(
            f"The index's SHA-256 is {found}, which {index_list.name} doesn't list. Build with an index it "
            "lists, or give another list with --build-context index-list=DIR."
        )
    try:
        recorded = index_embedding(str(index)).digest
    except RfcQaError as exc:
        problems.append(f"Can't read how the index was embedded: {exc}")
    else:
        if recorded != digest:
            problems.append(
                f"The index was embedded with digest {recorded}, but the image's weights are {digest}."
            )
    return problems


def check_rfcs(index: Path, rfcs: Path, rfc_list: Path) -> list[str]:
    """The reasons the RFC files in ``rfcs`` may not ship beside ``index``, or none."""
    files = sorted(p for p in rfcs.iterdir() if not p.name.startswith(".")) if rfcs.is_dir() else []
    if not files:
        return [
            f"No RFC files in {rfcs}: give them with --build-context rfcs=DIR, "
            "holding rfcN.txt for each RFC in the index."
        ]
    problems = []
    try:
        listed: dict[str, str] | None = read_rfc_list(rfc_list.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        problems.append(f"Can't read the RFC list {rfc_list}: {exc}")
        listed = None
    given: set[int] = set()
    for path in files:
        match = _RFC_FILE.fullmatch(path.name)
        if match is None or not path.is_file():
            problems.append(f"{path.name} isn't an RFC file named rfcN.txt.")
            continue
        given.add(int(match["number"]))
        if listed is not None and listed.get(path.name) != sha256_of(path):
            problems.append(
                f"{path.name}'s SHA-256 isn't listed for it in {rfc_list.name}: it isn't the file the "
                "list expects. Give the files the list names, or another list with "
                "--build-context index-list=DIR."
            )
    try:
        indexed = {number for number, _, _ in list_rfcs(str(index))}
    except RfcQaError as exc:
        problems.append(f"Can't read which RFCs the index holds: {exc}")
        return problems
    problems += [f"The index holds RFC {n}, but no rfc{n}.txt was given." for n in sorted(indexed - given)]
    problems += [
        f"rfc{n}.txt was given, but the index doesn't hold RFC {n}." for n in sorted(given - indexed)
    ]
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 5:
        print("Usage: check_image_index.py INDEX LIST DIGEST RFCS RFC_LIST", file=sys.stderr)
        return 2
    index, index_list, digest = Path(args[0]), Path(args[1]), args[2]
    rfcs, rfc_list = Path(args[3]), Path(args[4])
    problems = check(index, index_list, digest)
    if index.is_file():
        problems += check_rfcs(index, rfcs, rfc_list)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    count = sum(1 for p in rfcs.iterdir() if not p.name.startswith("."))
    print(
        f"The index {sha256_of(index)} is listed and embedded with {digest}, "
        f"and its {count} RFC files are listed."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
