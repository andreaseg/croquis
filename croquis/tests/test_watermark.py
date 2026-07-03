import os

import numpy as np
import pytest
from PIL import Image

from croquis.constants import WATERMARK_CONFIDENCE_FALLBACK_THRESHOLD
from croquis.model import ImageSet
from croquis.watermark import (
    BucketResult,
    CropApplier,
    WatermarkApplier,
    _aspect_bucket_key,
    _boundary_warnings,
    _build_bucket_mask,
    apply_mask,
    build_watermark_appliers,
    corner_box,
)


def _make_synthetic_image(path, size, seed, stamp_box=None, noise_scale=60, base=90):
    rng = np.random.default_rng(seed)
    w, h = size
    arr = np.clip(base + rng.normal(0, noise_scale, (h, w, 3)), 0, 255).astype(np.uint8)
    if stamp_box is not None:
        x0, y0, x1, y1 = stamp_box
        arr[y0:y1, x0:x1] = 250
    Image.fromarray(arr, mode="RGB").save(path)


def _make_image_set(tmp_path, count, size, stamp_box, noise_scale, base=90, prefix="img"):
    paths = []
    for i in range(count):
        path = tmp_path / f"{prefix}{i}.png"
        _make_synthetic_image(
            str(path), size, seed=i, stamp_box=stamp_box, noise_scale=noise_scale, base=base
        )
        paths.append(str(path))
    return paths


# --- corner_box ---


def test_corner_box_all_four_corners():
    size = (100, 50)
    assert corner_box(size, 0.3, 0.4, "bottom-right") == (70, 30, 100, 50)
    assert corner_box(size, 0.3, 0.4, "bottom-left") == (0, 30, 30, 50)
    assert corner_box(size, 0.3, 0.4, "top-right") == (70, 0, 100, 20)
    assert corner_box(size, 0.3, 0.4, "top-left") == (0, 0, 30, 20)


def test_corner_box_whole_image_at_full_percent():
    size = (100, 50)
    for corner in ("bottom-right", "bottom-left", "top-right", "top-left"):
        assert corner_box(size, 1.0, 1.0, corner) == (0, 0, 100, 50)


def test_corner_box_unknown_corner_falls_back_to_bottom_right():
    size = (100, 50)
    assert corner_box(size, 0.3, 0.4, "middle") == corner_box(size, 0.3, 0.4, "bottom-right")


# --- _aspect_bucket_key ---


def test_aspect_bucket_key_groups_similar_resolutions():
    assert _aspect_bucket_key((1200, 800)) == _aspect_bucket_key((1188, 800))


def test_aspect_bucket_key_separates_portrait_and_landscape():
    assert _aspect_bucket_key((1200, 800)) != _aspect_bucket_key((800, 1200))


# --- _build_bucket_mask ---


def test_build_bucket_mask_isolates_a_stamped_watermark(tmp_path):
    size = (200, 100)
    stamp_box = (150, 70, 190, 95)
    paths = _make_image_set(tmp_path, 40, size, stamp_box, noise_scale=60)

    result = _build_bucket_mask(paths, 1.0, 1.0, "bottom-right")

    assert result.confident is True
    assert result.flagged_fraction <= WATERMARK_CONFIDENCE_FALLBACK_THRESHOLD
    assert result.alpha is not None

    alpha = np.asarray(result.alpha, dtype=np.float32) / 255.0
    x0, y0, x1, y1 = stamp_box
    stamp_alpha = alpha[y0:y1, x0:x1].mean()

    outside_mask = np.ones_like(alpha, dtype=bool)
    outside_mask[y0:y1, x0:x1] = False
    outside_alpha = alpha[outside_mask].mean()

    assert stamp_alpha > 0.5
    assert outside_alpha < 0.1


def test_build_bucket_mask_too_few_images_is_not_confident(tmp_path):
    size = (200, 100)
    paths = _make_image_set(tmp_path, 5, size, stamp_box=(150, 70, 190, 95), noise_scale=60)

    result = _build_bucket_mask(paths, 1.0, 1.0, "bottom-right")

    assert result.confident is False
    assert result.alpha is None


def test_attempt_bucket_mask_reports_unconfident_when_too_much_of_the_region_is_flagged(
    tmp_path, monkeypatch
):
    # A near-static background (e.g. a plain studio backdrop, confirmed on the
    # real "Power and Grace" imageset) is statistically indistinguishable from
    # a constant overlay, so _compute_alpha_mask can end up flagging most of
    # the region - _attempt_bucket_mask must treat that as "not confident"
    # rather than trusting a mask that covers almost everything. Monkeypatched
    # rather than relying on fragile synthetic-noise tuning to reliably
    # reproduce that statistical shape.
    import croquis.watermark as watermark

    monkeypatch.setattr(
        watermark, "_compute_alpha_mask", lambda stack: (np.ones(stack.shape[1:3], dtype=np.float32), 0.7)
    )

    size = (200, 100)
    paths = _make_image_set(tmp_path, 40, size, stamp_box=None, noise_scale=20)

    result = watermark._attempt_bucket_mask(paths, len(paths), 1.0, 1.0, "bottom-right")

    assert result.confident is False
    assert result.alpha is None
    assert result.flagged_fraction > WATERMARK_CONFIDENCE_FALLBACK_THRESHOLD


def test_build_bucket_mask_retries_with_more_samples_before_giving_up(tmp_path, monkeypatch):
    import croquis.watermark as watermark

    calls = []

    def fake_attempt(paths, sample_count, width_percent, height_percent, corner):
        calls.append(sample_count)
        confident = sample_count > 200
        return BucketResult(confident, 0.1 if confident else 0.9, sample_count, (10, 10), None, [])

    monkeypatch.setattr(watermark, "_attempt_bucket_mask", fake_attempt)

    paths = [str(tmp_path / f"img{i}.png") for i in range(700)]
    result = watermark._build_bucket_mask(paths, 1.0, 1.0, "bottom-right")

    assert len(calls) == 2
    assert calls[0] < calls[1]
    assert result.confident is True


# --- WatermarkApplier ---


def test_applier_leaves_image_unchanged_when_bucket_not_confident():
    image = Image.new("RGB", (50, 50), color=(120, 130, 140))
    bucket = BucketResult(False, 1.0, 0, (0, 0), None, [])
    applier = WatermarkApplier(1.0, 1.0, "bottom-right", {_key(image.size): bucket})

    result = applier.apply(image)

    assert list(result.getdata()) == list(image.getdata())


def test_applier_leaves_image_unchanged_when_no_bucket_for_aspect():
    image = Image.new("RGB", (50, 50), color=(120, 130, 140))
    applier = WatermarkApplier(1.0, 1.0, "bottom-right", {})

    result = applier.apply(image)

    assert list(result.getdata()) == list(image.getdata())


def _key(size):
    return _aspect_bucket_key(size)


# --- apply_mask ---


def test_apply_mask_changes_masked_pixels_and_leaves_rest_untouched():
    # A checkerboard, not a flat color - blurring a flat image is a no-op, so
    # the masked pixels need real local variation for the diffusion inpaint to
    # actually change anything.
    rng = np.random.default_rng(0)
    arr = rng.integers(0, 256, size=(100, 100, 3), dtype=np.uint8)
    image = Image.fromarray(arr, mode="RGB")
    box = (0, 0, 100, 100)
    alpha_arr = np.zeros((100, 100), dtype=np.uint8)
    alpha_arr[80:95, 80:95] = 255
    alpha = Image.fromarray(alpha_arr, mode="L")

    result = apply_mask(image, box, alpha)

    assert result.getpixel((85, 85)) != image.getpixel((85, 85))
    assert result.getpixel((5, 5)) == image.getpixel((5, 5))


def test_apply_mask_is_a_no_op_for_zero_size_box():
    image = Image.new("RGB", (50, 50), color=(10, 10, 10))
    alpha = Image.new("L", (1, 1), 0)
    result = apply_mask(image, (10, 10, 10, 10), alpha)
    assert list(result.getdata()) == list(image.getdata())


# --- _boundary_warnings ---


def test_boundary_warnings_flags_touching_inner_edge():
    alpha = np.zeros((100, 100), dtype=np.float32)
    alpha[40:60, :2] = 1.0  # touches the left edge only, away from top/bottom

    warnings = _boundary_warnings(alpha, "bottom-right", 0.5, 0.5)

    assert "grow_width" in warnings
    assert "grow_height" not in warnings


def test_boundary_warnings_none_when_margin_is_respected():
    alpha = np.zeros((100, 100), dtype=np.float32)
    alpha[40:60, 40:60] = 1.0  # well inside the box

    warnings = _boundary_warnings(alpha, "bottom-right", 0.5, 0.5)

    assert warnings == []


def test_boundary_warnings_skipped_when_dimension_is_whole_image():
    alpha = np.zeros((100, 100), dtype=np.float32)
    alpha[:, :2] = 1.0

    warnings = _boundary_warnings(alpha, "bottom-right", 1.0, 0.5)

    assert "grow_width" not in warnings


@pytest.mark.parametrize(
    "corner,touch_slice,expected",
    [
        ("bottom-right", (slice(None), slice(0, 2)), "grow_width"),
        ("bottom-left", (slice(None), slice(-2, None)), "grow_width"),
        ("top-right", (slice(-2, None), slice(None)), "grow_height"),
        ("bottom-right", (slice(0, 2), slice(None)), "grow_height"),
    ],
)
def test_boundary_warnings_respects_corner_direction(corner, touch_slice, expected):
    alpha = np.zeros((100, 100), dtype=np.float32)
    alpha[touch_slice] = 1.0

    warnings = _boundary_warnings(alpha, corner, 0.5, 0.5)

    assert expected in warnings


# --- CropApplier ---


@pytest.mark.parametrize(
    "corner,expected_box",
    [
        ("bottom-right", (0, 0, 90, 80)),
        ("bottom-left", (10, 0, 100, 80)),
        ("top-right", (0, 20, 90, 100)),
        ("top-left", (10, 20, 100, 100)),
    ],
)
def test_crop_applier_crops_edges_nearest_corner(corner, expected_box):
    image = Image.new("RGB", (100, 100), color=(1, 2, 3))
    applier = CropApplier(corner, crop_width_px=10, crop_height_px=20)

    result = applier.apply(image)

    assert result.size == (expected_box[2] - expected_box[0], expected_box[3] - expected_box[1])
    assert list(result.getdata()) == list(image.crop(expected_box).getdata())


def test_crop_applier_zero_crop_is_a_no_op():
    image = Image.new("RGB", (100, 100), color=(1, 2, 3))
    applier = CropApplier("bottom-right", crop_width_px=0, crop_height_px=0)

    result = applier.apply(image)

    assert result.size == image.size
    assert list(result.getdata()) == list(image.getdata())


def test_crop_applier_clamps_crop_larger_than_image():
    image = Image.new("RGB", (100, 50), color=(1, 2, 3))
    applier = CropApplier("bottom-right", crop_width_px=500, crop_height_px=500)

    result = applier.apply(image)

    # A crop that would consume the whole image (or more) is a no-op rather
    # than producing a degenerate zero-size image.
    assert result.size == image.size


def test_crop_applier_unknown_corner_falls_back_to_bottom_right():
    image = Image.new("RGB", (100, 100), color=(1, 2, 3))
    applier = CropApplier("nowhere", crop_width_px=10, crop_height_px=20)

    result = applier.apply(image)

    assert result.size == (90, 80)


# --- build_watermark_appliers: crop mode ---


def test_build_watermark_appliers_crop_mode_skips_detection_and_cache(tmp_path):
    directory = tmp_path / "images" / "a"
    directory.mkdir(parents=True)
    imageset = ImageSet(
        tags=[],
        paths=[str(directory)],
        hide_watermark=True,
        watermark_mode="crop",
        watermark_corner="bottom-right",
        watermark_crop_width_px=15,
        watermark_crop_height_px=25,
    )

    cache_dir = str(tmp_path / "cache")
    appliers, warnings = build_watermark_appliers([imageset], [], cache_dir)

    assert warnings == []
    assert not os.path.isdir(cache_dir), "crop mode should never touch the detection cache"

    [applier] = appliers.values()
    assert isinstance(applier, CropApplier)
    assert applier.crop_width_px == 15
    assert applier.crop_height_px == 25
