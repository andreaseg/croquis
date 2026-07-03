import os
import random
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

import numpy as np
from PIL import Image, ImageFilter

import croquis.util
import croquis.watermark_cache as watermark_cache
from croquis.constants import (
    LUMA_WEIGHTS,
    WATERMARK_ALPHA_CURVE,
    WATERMARK_ALPHA_NORM_PERCENTILE,
    WATERMARK_ASPECT_BUCKET_PRECISION,
    WATERMARK_BINARY_THRESHOLD,
    WATERMARK_BOUNDARY_WARNING_MARGIN,
    WATERMARK_BRIGHTNESS_POWER,
    WATERMARK_CONFIDENCE_FALLBACK_THRESHOLD,
    WATERMARK_INITIAL_SAMPLE_COUNT,
    WATERMARK_INPAINT_BLUR_RADIUS,
    WATERMARK_INPAINT_ITERATIONS,
    WATERMARK_MAX_SAMPLE_COUNT,
    WATERMARK_MIN_BUCKET_SIZE,
    WATERMARK_VARIANCE_PERCENTILE,
)
from croquis.model import ImageSet

_CORNERS = {"top-left", "top-right", "bottom-left", "bottom-right"}


def corner_box(
    size: tuple[int, int], width_percent: float, height_percent: float, corner: str
) -> tuple[int, int, int, int]:
    if corner not in _CORNERS:
        corner = "bottom-right"
    w, h = size
    region_w, region_h = int(w * width_percent), int(h * height_percent)
    x0 = 0 if "left" in corner else w - region_w
    y0 = 0 if "top" in corner else h - region_h
    return (x0, y0, x0 + region_w, y0 + region_h)


def _aspect_bucket_key(size: tuple[int, int]) -> str:
    w, h = size
    if h <= 0:
        return "0.0"
    return f"{w / h:.{WATERMARK_ASPECT_BUCKET_PRECISION}f}"


@dataclass
class BucketResult:
    confident: bool
    flagged_fraction: float
    sample_count: int
    reference_size: tuple[int, int]
    alpha: Image.Image | None  # "L" mode, only set when confident
    boundary_warnings: list[str]  # subset of ("grow_width", "grow_height")


@dataclass
class WatermarkWarning:
    directory: str
    bucket: str
    kind: str  # "low_confidence" | "grow_width" | "grow_height"


@dataclass
class WatermarkApplier:
    width_percent: float
    height_percent: float
    corner: str
    buckets: dict[str, BucketResult]

    def apply(self, image: Image.Image) -> Image.Image:
        bucket = self.buckets.get(_aspect_bucket_key(image.size))
        if bucket is None or not bucket.confident or bucket.alpha is None:
            # No confident mask for this image's aspect ratio - leave it
            # untouched rather than falling back to a blur/darken treatment
            # (see constants.py's WATERMARK_CONFIDENCE_FALLBACK_THRESHOLD).
            return image
        box = corner_box(image.size, self.width_percent, self.height_percent, self.corner)
        return apply_mask(image, box, bucket.alpha)


@dataclass
class CropApplier:
    """The manual fallback for imagesets where detection can never be
    confident (e.g. a studio backdrop that's statistically indistinguishable
    from a constant overlay everywhere near the watermark, not just at its
    edges - confirmed possible, see constants.py). Crops a fixed pixel margin
    off the edges nearest `corner`, guaranteed clean since nothing is
    guessed - the cost is losing that strip of real image content."""

    corner: str
    crop_width_px: int
    crop_height_px: int

    def apply(self, image: Image.Image) -> Image.Image:
        w, h = image.size
        crop_w = min(max(self.crop_width_px, 0), w)
        crop_h = min(max(self.crop_height_px, 0), h)
        corner = self.corner if self.corner in _CORNERS else "bottom-right"
        left = crop_w if "left" in corner else 0
        right = w - (crop_w if "right" in corner else 0)
        top = crop_h if "top" in corner else 0
        bottom = h - (crop_h if "bottom" in corner else 0)
        if right <= left or bottom <= top:
            return image
        return image.crop((left, top, right, bottom))


def _compute_alpha_mask(stack: np.ndarray) -> tuple[np.ndarray, float]:
    """stack is (N, H, W, 3) float32. Returns (alpha HxW float32 in [0,1],
    flagged_fraction) - alpha ~1 means confidently watermark ink, ~0 means
    confidently real photo content. See constants.py for the full pipeline
    rationale (cross-image variance + brightness + morphological cleanup)."""
    luma_weights = np.array(LUMA_WEIGHTS, dtype=np.float32)
    stack_luma = (stack * luma_weights).sum(axis=-1)
    mean_luma = stack_luma.mean(axis=0)
    var_luma = stack_luma.var(axis=0)

    typical_var = np.percentile(var_luma, WATERMARK_VARIANCE_PERCENTILE)
    typical_var = max(typical_var, 1e-6)
    var_alpha = np.clip(1 - np.sqrt(var_luma / typical_var), 0, 1)
    bright_norm = np.clip(mean_luma / 255.0, 0, 1) ** WATERMARK_BRIGHTNESS_POWER
    combo = var_alpha * bright_norm

    combo_img = Image.fromarray((combo * 255).astype(np.uint8))
    combo_img = combo_img.filter(ImageFilter.MedianFilter(3)).filter(ImageFilter.GaussianBlur(0.8))
    combo = np.asarray(combo_img, dtype=np.float32) / 255.0

    norm_ceiling = max(np.percentile(combo, WATERMARK_ALPHA_NORM_PERCENTILE), 1e-6)
    alpha = np.clip(combo / norm_ceiling, 0, 1) ** WATERMARK_ALPHA_CURVE

    # Binarize + morphological open (drop small false-positive blobs) + dilate
    # (reclaim antialiased letter edges the threshold excluded) - this is what
    # makes letters fully disappear after inpainting rather than just fading;
    # a continuous soft blend left them legible even at "high" confidence.
    binary = (alpha > WATERMARK_BINARY_THRESHOLD).astype(np.uint8) * 255
    binary_img = Image.fromarray(binary)
    binary_img = binary_img.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    binary_img = binary_img.filter(ImageFilter.MaxFilter(5))
    alpha_img = binary_img.filter(ImageFilter.GaussianBlur(1.2))
    alpha = np.asarray(alpha_img, dtype=np.float32) / 255.0

    flagged_fraction = float((alpha > 0.3).mean())
    return alpha, flagged_fraction


def _boundary_warnings(
    alpha: np.ndarray, corner: str, width_percent: float, height_percent: float
) -> list[str]:
    """Checks whether flagged pixels touch the search box's *inner* edges (the
    edges away from the anchor corner - the other two already coincide with
    the image's own edge and can't grow). Touching there suggests the real
    watermark extends past the configured box."""
    warnings = []
    binary = alpha > WATERMARK_BINARY_THRESHOLD
    h, w = binary.shape
    margin_x = max(1, int(round(w * WATERMARK_BOUNDARY_WARNING_MARGIN)))
    margin_y = max(1, int(round(h * WATERMARK_BOUNDARY_WARNING_MARGIN)))

    if width_percent < 1.0:
        touches = binary[:, :margin_x].any() if "right" in corner else binary[:, -margin_x:].any()
        if touches:
            warnings.append("grow_width")

    if height_percent < 1.0:
        touches = binary[:margin_y, :].any() if "bottom" in corner else binary[-margin_y:, :].any()
        if touches:
            warnings.append("grow_height")

    return warnings


def _attempt_bucket_mask(
    paths: list[str], sample_count: int, width_percent: float, height_percent: float, corner: str
) -> BucketResult:
    opened = []
    sizes = []
    for path in paths[:sample_count]:
        try:
            img = Image.open(path).convert("RGB")
        except Exception:
            continue
        opened.append(img)
        sizes.append(img.size)

    if len(opened) < WATERMARK_MIN_BUCKET_SIZE:
        return BucketResult(False, 1.0, len(opened), (0, 0), None, [])

    boxes = [corner_box(size, width_percent, height_percent, corner) for size in sizes]
    box_dims = [(box[2] - box[0], box[3] - box[1]) for box in boxes]
    areas = [size[0] * size[1] for size in sizes]
    median_idx = sorted(range(len(areas)), key=lambda i: areas[i])[len(areas) // 2]
    reference_size = box_dims[median_idx]
    if reference_size[0] <= 0 or reference_size[1] <= 0:
        return BucketResult(False, 1.0, len(opened), reference_size, None, [])

    crops = [
        np.asarray(img.crop(box).resize(reference_size), dtype=np.float32)
        for img, box in zip(opened, boxes)
    ]
    stacked = np.stack(crops, axis=0)

    alpha, flagged_fraction = _compute_alpha_mask(stacked)
    confident = flagged_fraction <= WATERMARK_CONFIDENCE_FALLBACK_THRESHOLD
    if not confident:
        return BucketResult(False, flagged_fraction, len(opened), reference_size, None, [])

    boundary = _boundary_warnings(alpha, corner, width_percent, height_percent)
    alpha_image = Image.fromarray((alpha * 255).astype(np.uint8), mode="L")
    return BucketResult(True, flagged_fraction, len(opened), reference_size, alpha_image, boundary)


def _build_bucket_mask(
    paths: list[str], width_percent: float, height_percent: float, corner: str
) -> BucketResult:
    """Tries WATERMARK_INITIAL_SAMPLE_COUNT samples; if not confident, retries
    once with up to WATERMARK_MAX_SAMPLE_COUNT samples before giving up. This
    is a one-time, disk-cached precompute, not a hot path - worth trying
    harder before reporting a directory as unconfident."""
    if len(paths) < WATERMARK_MIN_BUCKET_SIZE:
        return BucketResult(False, 1.0, 0, (0, 0), None, [])

    shuffled = list(paths)
    random.shuffle(shuffled)

    result = _attempt_bucket_mask(
        shuffled, min(WATERMARK_INITIAL_SAMPLE_COUNT, len(shuffled)), width_percent, height_percent, corner
    )
    if not result.confident and len(shuffled) > WATERMARK_INITIAL_SAMPLE_COUNT:
        result = _attempt_bucket_mask(
            shuffled, min(WATERMARK_MAX_SAMPLE_COUNT, len(shuffled)), width_percent, height_percent, corner
        )
    return result


def apply_mask(image: Image.Image, box: tuple[int, int, int, int], alpha: Image.Image) -> Image.Image:
    """Iterative diffusion inpaint restricted to `alpha` (resized to this
    image's own box size): each pass blurs the working crop, then re-blends
    toward the *original* at low-alpha pixels, so real background information
    diffuses in from outside the mask rather than the masked area just
    smearing itself. See constants.py for why these particular iteration/
    radius values were picked."""
    x0, y0, x1, y1 = box
    region_w, region_h = x1 - x0, y1 - y0
    if region_w <= 0 or region_h <= 0:
        return image

    corner_crop = image.crop(box).convert("RGB")
    original = np.asarray(corner_crop, dtype=np.float32)
    alpha_resized = alpha.resize((region_w, region_h))
    alpha_arr = np.asarray(alpha_resized, dtype=np.float32)[:, :, None] / 255.0

    filled = original.copy()
    for _ in range(WATERMARK_INPAINT_ITERATIONS):
        blurred = np.asarray(
            Image.fromarray(np.clip(filled, 0, 255).astype(np.uint8)).filter(
                ImageFilter.GaussianBlur(WATERMARK_INPAINT_BLUR_RADIUS)
            ),
            dtype=np.float32,
        )
        filled = alpha_arr * blurred + (1 - alpha_arr) * original

    result_crop = Image.fromarray(np.clip(filled, 0, 255).astype(np.uint8))
    result = image.copy()
    result.paste(result_crop, box)
    return result


def _list_images(directory: str) -> list[str]:
    paths = []
    for dirpath, _dirnames, filenames in os.walk(directory):
        for filename in filenames:
            paths.append(os.path.join(dirpath, filename))
    return paths


def _warnings_from_buckets(directory: str, buckets: dict[str, BucketResult]) -> list[WatermarkWarning]:
    warnings = []
    for bucket_key, bucket in buckets.items():
        if not bucket.confident:
            warnings.append(WatermarkWarning(directory, bucket_key, "low_confidence"))
        else:
            for kind in bucket.boundary_warnings:
                warnings.append(WatermarkWarning(directory, bucket_key, kind))
    return warnings


def _buckets_from_metadata(
    directory: str, metadata: dict, cache_dir: str
) -> dict[str, BucketResult]:
    buckets = {}
    for bucket_key, entry in metadata["buckets"].items():
        alpha = (
            watermark_cache.read_mask(directory, bucket_key, cache_dir)
            if entry["confident"]
            else None
        )
        buckets[bucket_key] = BucketResult(
            confident=entry["confident"],
            flagged_fraction=entry["flagged_fraction"],
            sample_count=entry["sample_count"],
            reference_size=tuple(entry["reference_size"]),
            alpha=alpha,
            boundary_warnings=entry["boundary_warnings"],
        )
    return buckets


def _load_or_build_directory(
    directory: str, box_settings: tuple[float, float, str], cache_dir: str
) -> tuple[WatermarkApplier, list[WatermarkWarning]]:
    width_percent, height_percent, corner = box_settings

    metadata = watermark_cache.read_metadata(directory, cache_dir)
    settings_match = (
        metadata is not None
        and metadata.get("width_percent") == width_percent
        and metadata.get("height_percent") == height_percent
        and metadata.get("corner") == corner
    )
    if settings_match:
        buckets = _buckets_from_metadata(directory, metadata, cache_dir)
        return (
            WatermarkApplier(width_percent, height_percent, corner, buckets),
            _warnings_from_buckets(directory, buckets),
        )

    buckets_paths: dict[str, list[str]] = defaultdict(list)
    for path in _list_images(directory):
        try:
            with Image.open(path) as img:
                size = img.size
        except Exception:
            continue
        buckets_paths[_aspect_bucket_key(size)].append(path)

    buckets = {
        bucket_key: _build_bucket_mask(paths, width_percent, height_percent, corner)
        for bucket_key, paths in buckets_paths.items()
    }

    metadata = {
        "directory": directory,
        "width_percent": width_percent,
        "height_percent": height_percent,
        "corner": corner,
        "buckets": {
            key: {
                "confident": bucket.confident,
                "flagged_fraction": bucket.flagged_fraction,
                "sample_count": bucket.sample_count,
                "reference_size": list(bucket.reference_size),
                "boundary_warnings": bucket.boundary_warnings,
            }
            for key, bucket in buckets.items()
        },
    }
    masks = {key: bucket.alpha for key, bucket in buckets.items() if bucket.alpha is not None}
    watermark_cache.write_cache(directory, cache_dir, metadata, masks)

    return (
        WatermarkApplier(width_percent, height_percent, corner, buckets),
        _warnings_from_buckets(directory, buckets),
    )


def build_watermark_appliers(
    imagesets: Iterable[ImageSet], locations: Iterable[str], cache_dir: str
) -> tuple[dict[str, WatermarkApplier | CropApplier], list[WatermarkWarning]]:
    """One applier entry per resolved, normalized directory of every imageset
    with hide_watermark=True - built *before* merge_imagesets() pools paths
    together and destroys per-imageset identity, so individual images can
    still be traced back to their source imageset's watermark setting at
    display time (same path-prefix lookup used by session.py). Imagesets with
    watermark_mode == "crop" skip detection/caching entirely - a CropApplier
    is a fixed, deterministic pixel crop, nothing to compute or cache."""
    search_locations = [".", *locations]
    appliers: dict[str, WatermarkApplier | CropApplier] = {}
    warnings: list[WatermarkWarning] = []
    for imageset in imagesets:
        if not imageset.hide_watermark:
            continue
        corner = imageset.watermark_corner if imageset.watermark_corner in _CORNERS else "bottom-right"

        if imageset.watermark_mode == "crop":
            crop_applier = CropApplier(
                corner, imageset.watermark_crop_width_px, imageset.watermark_crop_height_px
            )
            for path in imageset.paths:
                resolved = croquis.util.resolve_image_path(path, search_locations)
                directory = croquis.util.normalize_path(resolved)
                appliers[directory] = crop_applier
            continue

        box_settings = (imageset.watermark_width_percent, imageset.watermark_height_percent, corner)
        for path in imageset.paths:
            resolved = croquis.util.resolve_image_path(path, search_locations)
            directory = croquis.util.normalize_path(resolved)
            applier, dir_warnings = _load_or_build_directory(directory, box_settings, cache_dir)
            appliers[directory] = applier
            warnings.extend(dir_warnings)
    return appliers, warnings
