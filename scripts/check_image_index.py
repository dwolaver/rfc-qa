"""Check, while the image is built, that its index is one it may hold.

Usage: python check_image_index.py INDEX LIST DIGEST

The index's SHA-256 must be in LIST, and the embedding digest it records must be DIGEST, the SHA-256
of the weights' manifest. Either alone isn't enough: every index of these weights records the same
digest, a fixture index too, and a listed index could have been built with other weights.

LIST has one index a line: its SHA-256 in lowercase hex, two spaces, and what it is, as ``sha256sum``
writes it. Blank lines and lines starting with ``#`` are ignored. It exits 1 with a message for each
failed check.
"""

import hashlib
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from rfc_qa.errors import RfcQaError
from rfc_qa.retrieval.retriever import index_embedding

_LINE = re.compile(r"(?P<hash>[0-9a-f]{64})  (?P<what>\S.*)")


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


def main(argv: Sequence[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 3:
        print("Usage: check_image_index.py INDEX LIST DIGEST", file=sys.stderr)
        return 2
    index, index_list, digest = Path(args[0]), Path(args[1]), args[2]
    problems = check(index, index_list, digest)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    print(f"The index {sha256_of(index)} is listed and embedded with {digest}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
