"""Who may ask a question: the visitor's address, the list of the places served and the limits."""

import gzip
import ipaddress
import math
import subprocess
import sys

import pytest

from rfc_qa.api import limits
from rfc_qa.api.visitors import (
    VisitorLimits,
    forwarded_address,
    load_region_list,
    parse_address,
    read_region_list,
    visitor_address,
    visitor_key,
)

V4 = ipaddress.ip_address("203.0.113.7")
FORGED = "198.51.100.9"


def _scope(*headers, client=("127.0.0.1", 50000)):
    return {
        "type": "http",
        "client": client,
        "headers": [(name.lower().encode(), value.encode()) for name, value in headers],
    }


# --- The visitor's address ----------------------------------------------------------------------------


def test_importable_without_fastapi():
    code = "import sys, rfc_qa.api.visitors; print('fastapi' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"


# The shapes change 3 measured on Cloud Run: what a visitor sent, then what the container got, with
# the visitor's own address appended after a comma and no space.
@pytest.mark.parametrize(
    "received",
    [
        "203.0.113.7",
        f"{FORGED},203.0.113.7",
        f"{FORGED}, 10.0.0.1,203.0.113.7",
        "not an address,203.0.113.7",
    ],
    ids=["nothing sent", "forged entry", "forged entries", "forged junk"],
)
def test_the_proxys_entry_is_the_last(received):
    assert visitor_address(_scope(("X-Forwarded-For", received)), behind_proxy=True) == V4


def test_a_forged_forwarded_header_is_ignored():
    scope = _scope(("Forwarded", f"for={FORGED};proto=https"), ("X-Forwarded-For", "203.0.113.7"))
    assert visitor_address(scope, behind_proxy=True) == V4


def test_forwarded_alone_gives_no_address():
    assert visitor_address(_scope(("Forwarded", "for=203.0.113.7")), behind_proxy=True) is None


@pytest.mark.parametrize(
    "headers",
    [
        (),
        (("X-Forwarded-For", ""),),
        (("X-Forwarded-For", "203.0.113.7,"),),
        (("X-Forwarded-For", "203.0.113.7:443"),),
        (("X-Forwarded-For", "[2001:db8::1]"),),
        (("X-Forwarded-For", "unknown"),),
        (("X-Forwarded-For", "203.0.113.7"), ("X-Forwarded-For", "203.0.113.8")),
        (("X-Forwarded-For", FORGED), ("x-forwarded-for", "203.0.113.7")),
    ],
    ids=["missing", "empty", "trailing comma", "port", "brackets", "word", "two headers", "two cased"],
)
def test_no_usable_entry_is_no_address(headers):
    assert visitor_address(_scope(*headers), behind_proxy=True) is None


def test_ipv6_entry():
    scope = _scope(("X-Forwarded-For", f"{FORGED},2001:db8::1"))
    assert visitor_address(scope, behind_proxy=True) == ipaddress.ip_address("2001:db8::1")


def test_ipv4_written_as_ipv6():
    scope = _scope(("X-Forwarded-For", "::ffff:203.0.113.7"))
    assert visitor_address(scope, behind_proxy=True) == V4
    assert parse_address("::ffff:203.0.113.7") == V4


def test_flag_off_uses_the_connection():
    scope = _scope(("X-Forwarded-For", "203.0.113.7"), client=("192.0.2.4", 50000))
    assert visitor_address(scope, behind_proxy=False) == ipaddress.ip_address("192.0.2.4")


def test_flag_off_without_a_client():
    assert visitor_address(_scope(client=None), behind_proxy=False) is None


def test_forwarded_address_reads_raw_headers():
    assert forwarded_address([(b"x-forwarded-for", b"203.0.113.7")]) == V4
    assert forwarded_address([(b"X-Forwarded-For", b"203.0.113.7")]) == V4


# --- The list of the places served -------------------------------------------------------------------

LIST = """\
# DB-IP Lite country 2026-12 (CC BY 4.0, https://db-ip.com): CA, US
3.0.0.0-3.0.1.255
24.48.0.0-24.49.255.255
2001:db8::-2001:db8:1:ffff:ffff:ffff:ffff:ffff
"""


def _ip(text):
    return ipaddress.ip_address(text)


@pytest.mark.parametrize(
    ("address", "served"),
    [
        ("3.0.0.0", True),
        ("3.0.1.255", True),
        ("3.0.2.0", False),
        ("2.255.255.255", False),
        ("24.49.255.255", True),
        ("24.50.0.0", False),
        ("2001:db8::", True),
        ("2001:db8:1:ffff:ffff:ffff:ffff:ffff", True),
        ("2001:db8:2::", False),
        ("2001:db7:ffff:ffff:ffff:ffff:ffff:ffff", False),
        ("127.0.0.1", False),
        ("10.0.0.1", False),
        ("::1", False),
        ("fd00::1", False),
    ],
)
def test_finds_an_address(address, served):
    assert (_ip(address) in read_region_list(LIST)) is served


def test_the_source_line_and_size():
    regions = read_region_list(LIST)
    assert regions.source == "DB-IP Lite country 2026-12 (CC BY 4.0, https://db-ip.com): CA, US"
    assert len(regions) == 3


def test_no_address_is_not_served():
    assert None not in read_region_list(LIST)


def test_loads_a_plain_or_gzipped_file(tmp_path):
    (tmp_path / "plain.txt").write_text(LIST)
    (tmp_path / "packed.txt.gz").write_bytes(gzip.compress(LIST.encode()))
    for name in ("plain.txt", "packed.txt.gz"):
        regions = load_region_list(tmp_path / name)
        assert _ip("24.48.0.1") in regions
        assert _ip("2001:db8:2::") not in regions


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "first line"),
        ("3.0.0.0-3.0.1.255\n", "first line"),
        ("# \n3.0.0.0-3.0.1.255\n", "first line"),
        ("# source\n", "no range"),
        ("# source\n\n", "no range"),
        ("# source\n3.0.0.0\n", "line 2"),
        ("# source\n3.0.0.0-not\n", "line 2"),
        ("# source\n3.0.0.0-2001:db8::\n", "line 2"),
        ("# source\n3.0.1.0-3.0.0.0\n", "line 2"),
        ("# source\n3.0.1.0-3.0.1.255\n3.0.0.0-3.0.0.255\n", "line 3"),
        ("# source\n3.0.0.0-3.0.1.255\n3.0.1.0-3.0.2.255\n", "line 3"),
    ],
    ids=[
        "empty",
        "no source line",
        "blank source",
        "no range",
        "blank lines only",
        "one address",
        "not an address",
        "two families",
        "backwards",
        "out of order",
        "overlapping",
    ],
)
def test_refuses_a_bad_list(text, message):
    with pytest.raises(ValueError, match=message):
        read_region_list(text)


def test_refuses_a_file_it_cant_read(tmp_path):
    with pytest.raises(ValueError, match="can't read"):
        load_region_list(tmp_path / "missing.txt")
    (tmp_path / "broken.gz").write_bytes(gzip.compress(LIST.encode())[:20])
    with pytest.raises(ValueError, match="can't read"):
        load_region_list(tmp_path / "broken.gz")
    packed = gzip.compress(LIST.encode() * 50)
    (tmp_path / "corrupt.gz").write_bytes(packed[:12] + bytes(b ^ 0xFF for b in packed[12:40]) + packed[40:])
    with pytest.raises(ValueError, match="can't read"):
        load_region_list(tmp_path / "corrupt.gz")


# --- The limits on each visitor ---------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _ask(table, address, clock, times=1, every=0.0):
    """Count ``times`` questions from ``address`` while each is allowed, ``every`` seconds apart."""
    for _ in range(times):
        assert table.retry_after(address) is None
        table.count(address)
        clock.now += every


def test_the_packaged_limits():
    assert (limits.VISITOR_PER_MINUTE, limits.VISITOR_PER_DAY) == (5, 30)
    assert (limits.MINUTE_SECONDS, limits.DAY_SECONDS) == (60, 86400)
    assert limits.MAX_VISITORS == 10_000


def test_the_sixth_question_in_a_minute():
    clock = Clock()
    table = VisitorLimits(clock)
    _ask(table, V4, clock, times=5, every=10.0)
    # The first was 50 s ago, so it leaves the minute in 10 s.
    assert table.retry_after(V4) == 10
    clock.now += 9.5
    assert table.retry_after(V4) == 1
    clock.now += 0.5
    assert table.retry_after(V4) is None


def test_retry_after_rounds_up():
    clock = Clock()
    table = VisitorLimits(clock)
    _ask(table, V4, clock, times=5)
    clock.now += 0.25
    assert table.retry_after(V4) == 60


def test_the_thirty_first_question_in_a_day():
    clock = Clock()
    table = VisitorLimits(clock)
    _ask(table, V4, clock, times=30, every=600.0)
    # The first was 5 h ago, so it leaves the day in 19 h.
    clock.now += 60
    assert table.retry_after(V4) == math.ceil(86400 - 30 * 600 - 60)


def test_retry_after_is_the_later_when_both_are_full():
    clock = Clock()
    table = VisitorLimits(clock)
    _ask(table, V4, clock, times=25, every=600.0)
    _ask(table, V4, clock, times=5, every=1.0)
    # Over both: the minute frees in about 55 s, the day only when the first question is a day old.
    minute_free = 60 - 5
    day_free = 86400 - (25 * 600 + 5)
    assert table.retry_after(V4) == max(minute_free, day_free)


def test_an_old_question_leaves_the_day():
    clock = Clock()
    table = VisitorLimits(clock)
    _ask(table, V4, clock, times=30, every=60.0)
    clock.now += 86400
    assert table.retry_after(V4) is None


def test_other_visitors_are_counted_apart():
    clock = Clock()
    table = VisitorLimits(clock)
    _ask(table, V4, clock, times=5)
    assert table.retry_after(V4) is not None
    assert table.retry_after(_ip("203.0.113.8")) is None


def test_an_ipv6_block_is_one_visitor():
    clock = Clock()
    table = VisitorLimits(clock)
    for host in range(5):
        _ask(table, _ip(f"2001:db8:0:1::{host + 1}"), clock)
    assert table.retry_after(_ip("2001:db8:0:1:ffff::1")) is not None
    assert table.retry_after(_ip("2001:db8:0:2::1")) is None
    assert visitor_key(_ip("2001:db8:0:1::9")) == ipaddress.ip_network("2001:db8:0:1::/64")


def test_two_ipv4_addresses_in_a_slash_24_are_two_visitors():
    clock = Clock()
    table = VisitorLimits(clock)
    _ask(table, _ip("203.0.113.1"), clock, times=5)
    assert table.retry_after(_ip("203.0.113.2")) is None


def test_visitors_without_an_address_share_one_count():
    clock = Clock()
    table = VisitorLimits(clock)
    _ask(table, None, clock, times=5)
    assert table.retry_after(None) is not None
    assert table.retry_after(V4) is None


def test_a_full_table_drops_the_visitor_whose_last_question_is_oldest(monkeypatch):
    monkeypatch.setattr(limits, "MAX_VISITORS", 3)
    clock = Clock()
    table = VisitorLimits(clock)
    first, second, third, fourth = (_ip(f"203.0.113.{n}") for n in range(1, 5))
    _ask(table, first, clock, times=5, every=1.0)
    _ask(table, second, clock, every=1.0)
    _ask(table, third, clock, every=1.0)
    # The first asks again, so the second is now the one whose last question is oldest.
    clock.now += 60
    _ask(table, first, clock, every=1.0)
    _ask(table, fourth, clock, every=1.0)
    assert list(table._times) == [third, first, fourth]
    # The first keeps every question it was counted for.
    assert len(table._times[first]) == 6


def test_nothing_is_counted_until_count():
    clock = Clock()
    table = VisitorLimits(clock)
    for _ in range(10):
        assert table.retry_after(V4) is None
    assert len(table) == 0
