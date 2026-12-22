"""Who may ask a question, and how often: the visitor's address, the list of the places served and
the per-visitor limits. Kept apart from the application, like :mod:`rfc_qa.api.limits`, so that
``rfc-serve`` can read the list before importing FastAPI.

Each guard is off unless ``rfc-serve`` turns it on. Nothing here logs or stores an address.
"""

import bisect
import gzip
import ipaddress
import math
import time
import zlib
from collections import OrderedDict, deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rfc_qa.api import limits

Address = ipaddress.IPv4Address | ipaddress.IPv6Address

# The header a proxy such as Cloud Run appends the address it got the request from to, as its last
# entry. Entries before it are whatever the visitor wrote.
FORWARDED_FOR = b"x-forwarded-for"


def parse_address(text: str) -> Address | None:
    """``text`` as an address, with an IPv4-mapped IPv6 address as its IPv4 address, or ``None`` when
    it isn't one: a port, brackets or anything else makes it no address."""
    try:
        address = ipaddress.ip_address(text.strip())
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def forwarded_address(headers: Iterable[tuple[bytes, bytes]]) -> Address | None:
    """The last entry of the request's one ``X-Forwarded-For`` header, the one the proxy appended.

    With two or more such headers there's no address: only one header's handling was measured, and
    with two the visitor's own text could come last.
    """
    values = [value for name, value in headers if name.lower() == FORWARDED_FOR]
    if len(values) != 1:
        return None
    return parse_address(values[0].decode("latin-1").rsplit(",", 1)[-1])


def visitor_address(scope: Mapping[str, Any], behind_proxy: bool) -> Address | None:
    """The visitor's address for an ASGI request: the proxy's entry when ``behind_proxy``, and the
    connection's otherwise, so the header is then used for nothing."""
    if behind_proxy:
        return forwarded_address(scope.get("headers") or [])
    client = scope.get("client")
    return parse_address(client[0]) if client else None


# --- The list of the places served ----------------------------------------------------------------


@dataclass(frozen=True)
class RegionList:
    """The address ranges a country database places in the countries served, with the list's
    ``source`` line, naming the database, its month, licence and countries."""

    source: str
    # For each family, 4 and 6, the ranges' first and last addresses as integers, in ascending order.
    starts: dict[int, list[int]] = field(repr=False)
    ends: dict[int, list[int]] = field(repr=False)

    def __contains__(self, address: object) -> bool:
        if not isinstance(address, ipaddress.IPv4Address | ipaddress.IPv6Address):
            return False
        starts, value = self.starts[address.version], int(address)
        place = bisect.bisect_right(starts, value) - 1
        return place >= 0 and value <= self.ends[address.version][place]

    def __len__(self) -> int:
        return len(self.starts[4]) + len(self.starts[6])


def read_region_list(text: str) -> RegionList:
    """The list in ``text``: a source line starting ``#``, then one ``first-last`` range a line, both
    of one family, in ascending order without overlaps. Raises ``ValueError`` saying what's wrong
    with the first bad line, or that the list has no source line or no range."""
    lines = text.splitlines()
    if not lines or not lines[0].startswith("#") or not lines[0].lstrip("# ").strip():
        raise ValueError("the list's first line isn't its source, a line starting with #")
    starts: dict[int, list[int]] = {4: [], 6: []}
    ends: dict[int, list[int]] = {4: [], 6: []}
    for number, line in enumerate(lines[1:], start=2):
        if not line.strip() or line.startswith("#"):
            continue
        first_text, dash, last_text = line.strip().partition("-")
        first, last = parse_address(first_text), parse_address(last_text)
        if not dash or first is None or last is None or first.version != last.version or last < first:  # type: ignore[operator]
            raise ValueError(f"line {number} isn't a range of addresses: {line!r}")
        version = first.version
        if starts[version] and int(first) <= ends[version][-1]:
            raise ValueError(f"line {number} isn't after the range before it: {line!r}")
        starts[version].append(int(first))
        ends[version].append(int(last))
    if not starts[4] and not starts[6]:
        raise ValueError("the list has no range")
    return RegionList(lines[0].lstrip("# ").strip(), starts, ends)


def load_region_list(path: str | Path) -> RegionList:
    """The list in the file at ``path``, plain or gzipped. Raises ``ValueError`` when it can't be read
    or isn't a list."""
    try:
        data = Path(path).read_bytes()
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        text = data.decode("utf-8")
    except (OSError, EOFError, zlib.error, UnicodeDecodeError) as exc:
        raise ValueError(f"can't read {path}: {exc}") from None
    return read_region_list(text)


# --- The limits on each visitor ------------------------------------------------------------------


def visitor_key(address: Address | None) -> Address | ipaddress.IPv6Network | None:
    """Whom a question counts for: an IPv4 address on its own, the /64 holding an IPv6 address, and
    one shared key for every visitor with no address."""
    if isinstance(address, ipaddress.IPv6Address):
        return ipaddress.IPv6Network((int(address) >> 64 << 64, 64))
    return address


class VisitorLimits:
    """Each visitor's counted questions in a sliding minute and a sliding 24 hours, in memory only,
    for at most ``limits.MAX_VISITORS`` visitors. When the table is full, counting a new visitor drops
    the one whose last question is oldest.

    ``retry_after`` and ``count`` are called with no ``await`` between them, so two of one visitor's
    questions can't both pass the last place.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        # Visitor to the times of their counted questions, oldest first; least recently counted first.
        self._times: OrderedDict[object, deque[float]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._times)

    def retry_after(self, address: Address | None) -> int | None:
        """``None`` when the visitor may ask now, and otherwise the whole seconds, rounded up, until
        they're under every limit again: the later of the times the blocking question leaves each
        full window."""
        times = self._times.get(visitor_key(address))
        if not times:
            return None
        now = self._clock()
        while times and times[0] <= now - limits.DAY_SECONDS:
            times.popleft()
        waits = []
        if len(times) >= limits.VISITOR_PER_DAY:
            waits.append(times[-limits.VISITOR_PER_DAY] + limits.DAY_SECONDS - now)
        minute = [moment for moment in times if moment > now - limits.MINUTE_SECONDS]
        if len(minute) >= limits.VISITOR_PER_MINUTE:
            waits.append(minute[-limits.VISITOR_PER_MINUTE] + limits.MINUTE_SECONDS - now)
        if not waits:
            return None
        return max(1, math.ceil(max(waits)))

    def count(self, address: Address | None) -> None:
        """Count a question for the visitor at ``address``, now."""
        key = visitor_key(address)
        times = self._times.get(key)
        if times is None:
            if len(self._times) >= limits.MAX_VISITORS:
                self._times.popitem(last=False)
            times = self._times[key] = deque(maxlen=limits.VISITOR_PER_DAY)
        times.append(self._clock())
        self._times.move_to_end(key)


def guards_line(behind_proxy: bool, region_list: RegionList | None, visitor_limits: bool) -> str:
    """The line rfc-serve writes at startup, saying which visitor guards are on."""
    if not (behind_proxy or region_list is not None or visitor_limits):
        return (
            "Visitor guards: all off. A visitor's address is the connection's, questions are answered "
            "wherever the visitor is, and no visitor is limited."
        )
    parts = [
        "a visitor's address is the proxy's last entry in X-Forwarded-For"
        if behind_proxy
        else "a visitor's address is the connection's",
        f"questions are answered only for the places in a list of {len(region_list)} ranges, "
        f"from {region_list.source}"
        if region_list is not None
        else "questions are answered wherever the visitor is",
        f"each visitor may ask {limits.VISITOR_PER_MINUTE} questions a minute and "
        f"{limits.VISITOR_PER_DAY} a day"
        if visitor_limits
        else "no visitor is limited",
    ]
    return f"Visitor guards: {'; '.join(parts)}."
