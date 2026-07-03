import hashlib
import json
import os
from typing import Iterable

from PIL import Image

# Deliberately has no import from watermark.py - it only reads/writes plain
# JSON + PNG files keyed by a hash of the directory path, with no knowledge of
# BucketResult/WatermarkApplier. watermark.py is the only caller and does the
# translation between its own dataclasses and these primitives; keeping this
# module "dumb" avoids a watermark.py <-> watermark_cache.py import cycle.

_CACHE_DIR_NAME = ".croquis_watermark_cache"


def default_cache_dir(config_path: str) -> str:
    base = os.path.dirname(os.path.abspath(config_path)) or "."
    return os.path.join(base, _CACHE_DIR_NAME)


def _hash_directory(directory: str) -> str:
    return hashlib.sha256(directory.encode("utf-8")).hexdigest()[:16]


def read_metadata(directory: str, cache_dir: str) -> dict | None:
    path = os.path.join(cache_dir, f"{_hash_directory(directory)}.json")
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_mask(directory: str, bucket: str, cache_dir: str) -> Image.Image | None:
    path = os.path.join(cache_dir, f"{_hash_directory(directory)}_{bucket}.png")
    if not os.path.isfile(path):
        return None
    return Image.open(path).convert("L")


def write_cache(
    directory: str, cache_dir: str, metadata: dict, masks: dict[str, Image.Image]
) -> None:
    os.makedirs(cache_dir, exist_ok=True)
    key = _hash_directory(directory)

    # Drop any mask files from a previous build - the set of buckets can
    # shrink (e.g. an aspect ratio that no longer has enough samples), and a
    # stale mask file left behind would otherwise be picked up by read_mask()
    # even though the fresh metadata no longer references it.
    for name in os.listdir(cache_dir):
        if name.startswith(f"{key}_") and name.endswith(".png"):
            os.remove(os.path.join(cache_dir, name))

    with open(os.path.join(cache_dir, f"{key}.json"), "w", encoding="utf-8") as f:
        json.dump(metadata, f)

    for bucket, mask in masks.items():
        mask.save(os.path.join(cache_dir, f"{key}_{bucket}.png"))


def clear_cache_for_directories(directories: Iterable[str], cache_dir: str) -> None:
    if not os.path.isdir(cache_dir):
        return
    keys = {_hash_directory(directory) for directory in directories}
    for name in os.listdir(cache_dir):
        matched_key = next((key for key in keys if name == f"{key}.json" or name.startswith(f"{key}_")), None)
        if matched_key is not None:
            os.remove(os.path.join(cache_dir, name))
