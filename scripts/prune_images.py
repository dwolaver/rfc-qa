"""Choose which of the registry's images a deploy deletes: all but the newest three, never one in use.

Usage: gcloud artifacts docker images list REPO/rfc-qa --format=json \\
         | python3 scripts/prune_images.py [DIGEST_IN_USE ...]

It reads the registry's images as JSON on stdin, a list of objects with ``version``, the image's
digest, and ``createTime``. Each argument is a digest a revision with traffic runs, as
``sha256:...`` or as an image reference ending in ``@sha256:...``. It prints the digests to delete,
one a line, oldest first. The three newest are always kept, and so is any digest in use, however
old. It uses only Python's standard library, and exits 1 with a message, printing no digest, when
its input isn't such a list.

The deploy builds each image without an attestation, so each push is one version: deleting a
version deletes the whole image.
"""

import json
import sys
from collections.abc import Sequence
from datetime import datetime

KEEP = 3


def digest_of(reference: str) -> str:
    return reference.rpartition("@")[2]


def to_delete(images: object, in_use: Sequence[str]) -> list[str]:
    """The digests to delete, oldest first. Raises ``ValueError`` when ``images`` isn't a list of
    objects each with a ``sha256:`` version and an ISO 8601 ``createTime``."""
    if not isinstance(images, list):
        raise ValueError("expected a JSON list of images")
    dated: list[tuple[datetime, str]] = []
    for image in images:
        if not isinstance(image, dict):
            raise ValueError("expected each image to be an object")
        version, created = image.get("version"), image.get("createTime")
        if not isinstance(version, str) or not version.startswith("sha256:"):
            raise ValueError("expected each image's version to be a sha256 digest")
        if not isinstance(created, str):
            raise ValueError("expected each image to have a createTime")
        dated.append((datetime.fromisoformat(created.replace("Z", "+00:00")), version))
    dated.sort(reverse=True)
    keep = {digest_of(reference) for reference in in_use}
    old = [version for _, version in dated[KEEP:] if version not in keep]
    return list(reversed(old))


def main(argv: Sequence[str] | None = None) -> int:
    in_use = list(sys.argv[1:] if argv is None else argv)
    try:
        digests = to_delete(json.load(sys.stdin), in_use)
    except ValueError as exc:
        print(f"prune_images: {exc}", file=sys.stderr)
        return 1
    for digest in digests:
        print(digest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
