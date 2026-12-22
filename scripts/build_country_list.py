"""Build the list of the places served from DB-IP Lite's country CSV.

Usage: python -m scripts.build_country_list CSV OUTPUT --countries US,CA [--month YYYY-MM]

CSV is DB-IP's "IP to Country Lite" file, gzipped or not, whose rows are ``ip_start,ip_end,country``
with IPv4 and IPv6 together. The ranges of the countries given are kept, merged where they touch, and
written to OUTPUT one ``first-last`` range a line, IPv4 first, after a source line naming DB-IP Lite,
the month, its licence and the countries. OUTPUT is gzipped when its name ends in ``.gz``, the same
bytes for the same input, so a rebuild of an unchanged CSV changes nothing.

The month comes from the CSV's name, ``dbip-country-lite-YYYY-MM.csv.gz``, unless ``--month`` gives
it. DB-IP gives the US territories codes of their own (PR, GU, VI, AS, MP), so ``US`` excludes them.

It exits 1 with a message, writing nothing, when a row isn't a range or no range has those codes.
"""

import argparse
import csv
import gzip
import io
import ipaddress
import re
import sys
import zlib
from collections.abc import Iterable, Sequence
from pathlib import Path

SOURCE = "DB-IP Lite country {month} (CC BY 4.0, https://db-ip.com): {countries}"
_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_NAME_MONTH = re.compile(r"dbip-country-lite-(\d{4}-\d{2})\.csv(\.gz)?")
_CODE = re.compile(r"[A-Z]{2}")


def read_text(path: Path) -> str:
    """The file's text, unpacked first when it's gzipped. Raises ``ValueError`` naming the file when
    it's a gzip file that's cut short or corrupt, or isn't UTF-8."""
    data = path.read_bytes()
    try:
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        return data.decode("utf-8")
    except (EOFError, gzip.BadGzipFile, zlib.error, UnicodeDecodeError) as exc:
        raise ValueError(f"can't read {path}: {exc}") from None


def ranges_for(rows: Iterable[Sequence[str]], countries: set[str]) -> dict[int, list[tuple[int, int]]]:
    """Each family's ranges for ``countries``, as integers, sorted and merged where they touch or
    overlap. Raises ``ValueError`` naming the first row that isn't a range."""
    found: dict[int, list[tuple[int, int]]] = {4: [], 6: []}
    for number, row in enumerate(rows, start=1):
        if len(row) != 3:
            raise ValueError(f"row {number} doesn't have 3 fields: {row!r}")
        first_text, last_text, country = row
        try:
            first, last = ipaddress.ip_address(first_text), ipaddress.ip_address(last_text)
        except ValueError:
            raise ValueError(f"row {number} isn't a range of addresses: {row!r}") from None
        if first.version != last.version or first > last:  # type: ignore[operator]
            raise ValueError(f"row {number} isn't a range of addresses: {row!r}")
        if country in countries:
            found[first.version].append((int(first), int(last)))
    return {version: merge(spans) for version, spans in found.items()}


def merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """``spans`` sorted, with any that touch or overlap made one."""
    merged: list[tuple[int, int]] = []
    for first, last in sorted(spans):
        if merged and first <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], last))
        else:
            merged.append((first, last))
    return merged


def render(ranges: dict[int, list[tuple[int, int]]], month: str, countries: set[str]) -> str:
    """The list's text: its source line, then each range, IPv4 first."""
    lines = ["# " + SOURCE.format(month=month, countries=", ".join(sorted(countries)))]
    for version, make in ((4, ipaddress.IPv4Address), (6, ipaddress.IPv6Address)):
        lines += [f"{make(first)}-{make(last)}" for first, last in ranges[version]]
    return "\n".join(lines) + "\n"


def packed(text: str, gzipped: bool) -> bytes:
    """``text`` as the file's bytes: gzipped with no name and no time in its header, so the same text
    always gives the same bytes."""
    data = text.encode("utf-8")
    if not gzipped:
        return data
    out = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0, compresslevel=9) as stream:
        stream.write(data)
    return out.getvalue()


def _countries(value: str) -> set[str]:
    codes = {code.strip().upper() for code in value.split(",") if code.strip()}
    if not codes or not all(_CODE.fullmatch(code) for code in codes):
        raise argparse.ArgumentTypeError("give two-letter country codes, separated by commas, such as US,CA")
    return codes


def _month(value: str) -> str:
    if not _MONTH.fullmatch(value):
        raise argparse.ArgumentTypeError("give the month as YYYY-MM")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build the list of the places served from DB-IP Lite.")
    parser.add_argument("csv", type=Path, help="DB-IP Lite's country CSV, gzipped or not.")
    parser.add_argument("output", type=Path, help="The list to write, gzipped when it ends in .gz.")
    parser.add_argument("--countries", type=_countries, required=True, help="Country codes, such as US,CA.")
    parser.add_argument(
        "--month", type=_month, help="The database's month, YYYY-MM, if its name doesn't say."
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    month = args.month
    if month is None:
        named = _NAME_MONTH.fullmatch(args.csv.name)
        if named is None:
            parser.error(f"{args.csv.name} doesn't name its month; give --month YYYY-MM")
        month = named[1]
    try:
        ranges = ranges_for(csv.reader(io.StringIO(read_text(args.csv))), args.countries)
    except (OSError, ValueError) as exc:
        print(f"build_country_list: {exc}", file=sys.stderr)
        return 1
    if not ranges[4] and not ranges[6]:
        codes = ", ".join(sorted(args.countries))
        print(f"build_country_list: {args.csv} has no range for {codes}", file=sys.stderr)
        return 1
    args.output.write_bytes(packed(render(ranges, month, args.countries), args.output.name.endswith(".gz")))
    counts = f"{len(ranges[4])} IPv4 and {len(ranges[6])} IPv6 ranges"
    print(f"Wrote {args.output}: {counts}.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
