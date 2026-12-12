import os
import pytest

from croquis.util import (
    progress_bar_fraction,
    parse_timer,
    scale_rect_to_bounds,
    resolve_image_path,
    shorten_to_location,
    images_in_path,
    generate_random_image_sequence,
    normalize_path,
    zen_reveal_threshold,
)


@pytest.mark.parametrize(
    "timers,expected",
    [
        ("30s", [30]),
        ("2m", [120]),
        ("30s 30s 1m", [30, 30, 60]),
        ("3*30s", [30, 30, 30]),
        ("2*2m", [120, 120]),
        ("10s*3", [10, 10, 10]),
        ("2*10s 2m*3 10m", [10, 10, 120, 120, 120, 600]),
    ],
)
def test_parse_timer(timers: str, expected: list[int]):
    assert parse_timer(timers) == expected


@pytest.mark.parametrize(
    "rect, bounds, expected_rect",
    [
        ((400, 300), (400, 300), (400, 300)),
        ((300, 400), (300, 400), (300, 400)),
        ((200, 100), (100, 50), (100, 50)),
        ((200, 100), (100, 100), (100, 50)),
        ((100, 200), (100, 100), (50, 100)),
    ],
)
def test_scale_rect_to_bounds(
    rect: tuple[int, int], bounds: tuple[int, int], expected_rect: tuple[int, int]
):
    scale = scale_rect_to_bounds(rect, bounds)
    assert (int(rect[0] * scale), int(rect[1] * scale)) == expected_rect


def test_resolve_image_path_finds_via_configured_location(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "library" / "Hands").mkdir(parents=True)

    resolved = resolve_image_path("Hands", ["library"])

    assert os.path.isdir(resolved)
    assert os.path.abspath(resolved) == str(tmp_path / "library" / "Hands")


def test_resolve_image_path_falls_back_to_raw_path_when_not_found(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    resolved = resolve_image_path("nonexistent", ["also-nonexistent"])

    assert resolved == "nonexistent"


def test_images_in_path_finds_files_via_configured_location(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "library" / "Hands"
    folder.mkdir(parents=True)
    (folder / "a.jpg").write_bytes(b"")
    (folder / "b.jpg").write_bytes(b"")

    images = images_in_path(["Hands"], ["library"])

    assert len(images) == 2


def test_images_in_path_still_finds_files_via_legacy_cwd_relative_path(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "images" / "Hands"
    folder.mkdir(parents=True)
    (folder / "a.jpg").write_bytes(b"")

    images = images_in_path(["images/Hands"])

    assert len(images) == 1


def test_shorten_to_location_shortens_contained_path(tmp_path):
    location = tmp_path / "library"
    folder = location / "Hands"
    folder.mkdir(parents=True)

    shortened = shorten_to_location(str(folder), [str(location)])

    assert shortened == "Hands"


def test_shorten_to_location_picks_shortest_of_multiple_matches(tmp_path):
    outer = tmp_path / "outer"
    inner = outer / "library"
    folder = inner / "Hands"
    folder.mkdir(parents=True)

    shortened = shorten_to_location(str(folder), [str(outer), str(inner)])

    assert shortened == "Hands"


def test_shorten_to_location_falls_back_when_not_contained(tmp_path):
    unrelated = tmp_path / "elsewhere"
    unrelated.mkdir()
    folder = tmp_path / "library" / "Hands"
    folder.mkdir(parents=True)

    shortened = shorten_to_location(str(folder), [str(unrelated)])

    assert shortened == str(folder)


def test_generate_random_image_sequence_repeats_when_pool_smaller_than_timers(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "images" / "Hands"
    folder.mkdir(parents=True)
    (folder / "a.jpg").write_bytes(b"")
    (folder / "b.jpg").write_bytes(b"")
    (folder / "c.jpg").write_bytes(b"")

    sequence = generate_random_image_sequence(["images/Hands"], "10s*12")

    assert len(sequence) == 12
    paths = [normalize_path(path) for path, _timer, _mirrored in sequence]
    assert set(paths) == {
        normalize_path(str(folder / "a.jpg")),
        normalize_path(str(folder / "b.jpg")),
        normalize_path(str(folder / "c.jpg")),
    }


def test_generate_random_image_sequence_raises_on_empty_pool(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "images" / "Hands").mkdir(parents=True)

    with pytest.raises(Exception, match="No images found"):
        generate_random_image_sequence(["images/Hands"], "10s*3")


def test_generate_random_image_sequence_excludes_images(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "images" / "Hands"
    folder.mkdir(parents=True)
    (folder / "a.jpg").write_bytes(b"")
    (folder / "b.jpg").write_bytes(b"")

    excluded = [normalize_path(str(folder / "A.JPG"))]
    sequence = generate_random_image_sequence(["images/Hands"], "10s*4", excluded=excluded)

    paths = {normalize_path(path) for path, _timer, _mirrored in sequence}
    assert paths == {normalize_path(str(folder / "b.jpg"))}


def test_images_in_path_excludes_case_variant_match(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "images" / "Hands"
    folder.mkdir(parents=True)
    (folder / "a.jpg").write_bytes(b"")
    (folder / "b.jpg").write_bytes(b"")

    excluded = [str(folder / "A.JPG")]
    images = images_in_path(["images/Hands"], excluded=excluded)

    assert [normalize_path(p) for p in images] == [normalize_path(str(folder / "b.jpg"))]


def test_normalize_path_is_case_insensitive(tmp_path):
    path = tmp_path / "Library" / "Hands"

    assert normalize_path(str(path)) == normalize_path(str(path).upper())


@pytest.mark.parametrize(
    "image_duration,expected_reveal_seconds",
    [
        (700, 60),
        (601, 60),
        (600, 30),
        (300, 30),
        (121, 30),
        (120, 10),
        (60, 10),
        (31, 10),
        (30, 5),
        (10, 5),
        (5, 5),
    ],
)
def test_zen_reveal_threshold(image_duration: int, expected_reveal_seconds: int):
    assert zen_reveal_threshold(image_duration) == expected_reveal_seconds


@pytest.mark.parametrize(
    "total,remaining,sub_second,expected",
    [
        (9, 9, 0.0, 0.0),  # image just appeared
        (9, 9, 0.5, 0.05),  # smooth between ticks
        (9, 4, 0.0, 0.5),
        (9, 0, 1.0, 1.0),  # full exactly as the image changes
        (9, 0, 5.0, 1.0),  # sub_second clamped
        (9, 12, 0.0, 0.0),  # never negative
        (39, 34, 0.0, 0.125),  # after Extend Timer: recalculated on the new total
    ],
)
def test_progress_bar_fraction(total, remaining, sub_second, expected):
    assert progress_bar_fraction(total, remaining, sub_second) == pytest.approx(
        expected
    )
