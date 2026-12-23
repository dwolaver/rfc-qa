"""Choosing which of the registry's images a deploy deletes."""

import io
import json

import pytest

from scripts import prune_images


def image(day: int) -> dict[str, object]:
    return {
        "package": "us-central1-docker.pkg.dev/project/rfc-qa/rfc-qa",
        "version": f"sha256:{day:064x}",
        "createTime": f"2026-12-{day:02d}T10:00:00.123456Z",
        "tags": [f"v0.8.{day}"],
    }


def digest(day: int) -> str:
    return f"sha256:{day:064x}"


def run(
    images: object, in_use: list[str], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> tuple[int, list[str], str]:
    text = images if isinstance(images, str) else json.dumps(images)
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    status = prune_images.main(in_use)
    captured = capsys.readouterr()
    return status, captured.out.split(), captured.err


@pytest.mark.parametrize("count", [0, 1, 3])
def test_three_or_fewer_are_all_kept(
    count: int, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    status, out, _ = run([image(day) for day in range(1, count + 1)], [], capsys, monkeypatch)
    assert (status, out) == (0, [])


def test_the_oldest_beyond_three_are_deleted_oldest_first(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Listed out of order: the choice goes by createTime, not by position.
    images = [image(day) for day in (4, 1, 6, 2, 5, 3)]
    status, out, _ = run(images, [digest(6)], capsys, monkeypatch)
    assert (status, out) == (0, [digest(1), digest(2), digest(3)])


def test_a_digest_in_use_is_never_deleted(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    images = [image(day) for day in range(1, 6)]
    reference = f"us-central1-docker.pkg.dev/project/rfc-qa/rfc-qa@{digest(1)}"
    status, out, _ = run(images, [reference, digest(5)], capsys, monkeypatch)
    assert (status, out) == (0, [digest(2)])


@pytest.mark.parametrize(
    "images",
    [
        "not json",
        {"version": "sha256:0"},
        ["sha256:0"],
        [{"version": "latest", "createTime": "2026-12-01T00:00:00Z"}],
        [{"version": "sha256:0"}],
    ],
)
def test_bad_input_prints_nothing(
    images: object, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    status, out, err = run(images, [], capsys, monkeypatch)
    assert status == 1
    assert out == []
    assert err.startswith("prune_images:")
