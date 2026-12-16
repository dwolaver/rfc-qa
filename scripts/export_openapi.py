"""Write the API's OpenAPI schema to web/openapi.json, the copy the web page's types are generated from.

Usage: python -m scripts.export_openapi [--check]

Run it from the repository root after changing the API, then run ``npm run gen:api`` in ``web/`` to
generate the page's types from the copy. The schema is the one ``rfc-serve`` publishes at
``/openapi.json`` with answers without the RFCs switched on, so that the page has types for their
route too. It's the default schema plus that route and its two bodies: every answer carries
``without_rfcs_url`` either way. It's written with sorted keys, two-space indents and a final
newline, so that it's the same on every machine. With ``--check`` it writes nothing, and exits 1 when
the copy differs from the schema, as the tests check. It needs the ``api`` extra, and no index, model
or network.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
# Any limit above 0 switches the route on, and the limit itself isn't in the schema.
MEMORY_ANSWERS = 1
SCHEMA_COPY = REPO_ROOT / "web" / "openapi.json"
COMMAND = "python -m scripts.export_openapi"


def render_schema() -> str:
    """The schema of an application with answers without the RFCs on, as the copy holds it."""
    from rfc_qa.api import create_app

    schema = create_app(memory_answers=MEMORY_ANSWERS).openapi()
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the API's OpenAPI schema to web/openapi.json.")
    parser.add_argument(
        "--check", action="store_true", help="Write nothing; exit 1 if the copy differs from the schema."
    )
    args = parser.parse_args(argv)
    schema = render_schema()
    if args.check:
        current = SCHEMA_COPY.read_text(encoding="utf-8") if SCHEMA_COPY.exists() else None
        if current != schema:
            print(f"{SCHEMA_COPY.relative_to(REPO_ROOT)} is out of date: run {COMMAND}", file=sys.stderr)
            return 1
        return 0
    SCHEMA_COPY.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_COPY.write_text(schema, encoding="utf-8")
    print(f"Wrote {SCHEMA_COPY.relative_to(REPO_ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
