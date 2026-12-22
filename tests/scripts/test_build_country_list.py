"""Building the list of the places served from DB-IP Lite's country CSV."""

import gzip
from pathlib import Path

import pytest

from scripts import build_country_list

# DB-IP's three fields a row, IPv4 and IPv6 together, with ranges that touch and a territory.
CSV = """\
1.0.0.0,1.0.0.255,AU
3.0.0.0,3.0.0.255,US
3.0.1.0,3.0.1.255,US
3.0.3.0,3.0.3.255,US
24.48.0.0,24.48.255.255,CA
24.49.0.0,24.49.255.255,US
66.50.0.0,66.50.255.255,PR
2001:db8::,2001:db8:0:ffff:ffff:ffff:ffff:ffff,US
2001:db8:1::,2001:db8:1:ffff:ffff:ffff:ffff:ffff,CA
2001:db8:2::,2001:db8:2:ffff:ffff:ffff:ffff:ffff,PR
"""


def _build(tmp_path: Path, *args: str, text: str = CSV, name: str = "dbip-country-lite-2026-12.csv") -> int:
    source = tmp_path / name
    data = text.encode()
    source.write_bytes(gzip.compress(data) if name.endswith(".gz") else data)
    return build_country_list.main([str(source), str(tmp_path / "list.txt"), *args])


def test_keeps_the_codes_given_and_merges_what_touches(tmp_path):
    assert _build(tmp_path, "--countries", "US,CA") == 0
    assert (tmp_path / "list.txt").read_text().splitlines() == [
        "# DB-IP Lite country 2026-12 (CC BY 4.0, https://db-ip.com): CA, US",
        "3.0.0.0-3.0.1.255",
        "3.0.3.0-3.0.3.255",
        "24.48.0.0-24.49.255.255",
        "2001:db8::-2001:db8:1:ffff:ffff:ffff:ffff:ffff",
    ]


def test_a_territory_is_left_out(tmp_path):
    assert _build(tmp_path, "--countries", "US") == 0
    text = (tmp_path / "list.txt").read_text()
    assert "66.50." not in text
    assert "2001:db8:2::" not in text
    assert text.splitlines()[0].endswith(": US")


def test_reads_a_gzipped_csv(tmp_path):
    assert _build(tmp_path, "--countries", "CA", name="dbip-country-lite-2026-11.csv.gz") == 0
    assert (tmp_path / "list.txt").read_text().splitlines() == [
        "# DB-IP Lite country 2026-11 (CC BY 4.0, https://db-ip.com): CA",
        "24.48.0.0-24.48.255.255",
        "2001:db8:1::-2001:db8:1:ffff:ffff:ffff:ffff:ffff",
    ]


def test_a_gzipped_list_is_the_same_bytes_each_time(tmp_path):
    source = tmp_path / "dbip-country-lite-2026-12.csv"
    source.write_text(CSV)
    outputs = []
    for name in ("a.txt.gz", "b.txt.gz"):
        assert build_country_list.main([str(source), str(tmp_path / name), "--countries", "US,CA"]) == 0
        outputs.append((tmp_path / name).read_bytes())
    assert outputs[0] == outputs[1]
    assert gzip.decompress(outputs[0]).decode().startswith("# DB-IP Lite country 2026-12")


def test_month_given(tmp_path):
    assert _build(tmp_path, "--countries", "US", "--month", "2027-01", name="countries.csv") == 0
    assert "country 2027-01 " in (tmp_path / "list.txt").read_text()


def test_month_needed_when_the_name_doesnt_say(tmp_path, capsys):
    with pytest.raises(SystemExit) as exited:
        _build(tmp_path, "--countries", "US", name="countries.csv")
    assert exited.value.code == 2
    assert "--month" in capsys.readouterr().err
    assert not (tmp_path / "list.txt").exists()


@pytest.mark.parametrize("codes", [None, "", "USA", "U1"], ids=["missing", "empty", "three letters", "digit"])
def test_codes_are_needed(tmp_path, codes):
    args = [] if codes is None else ["--countries", codes]
    with pytest.raises(SystemExit) as exited:
        _build(tmp_path, *args)
    assert exited.value.code == 2
    assert not (tmp_path / "list.txt").exists()


def test_no_range_for_the_codes_writes_nothing(tmp_path, capsys):
    assert _build(tmp_path, "--countries", "FR") == 1
    assert "no range for FR" in capsys.readouterr().err
    assert not (tmp_path / "list.txt").exists()


@pytest.mark.parametrize(
    "row",
    [
        "1.0.0.0,1.0.0.255,OC,AU",
        "1.0.0.0,AU",
        "1.0.0.0,not an address,AU",
        "1.0.0.255,1.0.0.0,AU",
        "1.0.0.0,2001:db8::,AU",
    ],
    ids=["four fields", "two fields", "not an address", "backwards", "two families"],
)
def test_a_bad_row_writes_nothing(tmp_path, capsys, row):
    assert _build(tmp_path, "--countries", "US", text=CSV + row + "\n") == 1
    assert "row 11" in capsys.readouterr().err
    assert not (tmp_path / "list.txt").exists()


def corrupt_gzip(data: bytes) -> bytes:
    """``data`` gzipped, with bytes inside its compressed stream changed, so it fails as zlib's error."""
    packed = gzip.compress(data * 50)
    return packed[:12] + bytes(b ^ 0xFF for b in packed[12:40]) + packed[40:]


@pytest.mark.parametrize(
    "packed",
    [gzip.compress(CSV.encode())[:30], corrupt_gzip(CSV.encode())],
    ids=["cut short", "corrupt"],
)
def test_a_broken_gzip_file_writes_nothing(tmp_path, capsys, packed):
    source = tmp_path / "dbip-country-lite-2026-12.csv.gz"
    source.write_bytes(packed)
    assert build_country_list.main([str(source), str(tmp_path / "list.txt"), "--countries", "US"]) == 1
    err = capsys.readouterr().err
    assert err.startswith(f"build_country_list: can't read {source}: ")
    assert "Traceback" not in err
    assert not (tmp_path / "list.txt").exists()
