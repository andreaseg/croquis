import os

from PIL import Image

from croquis.watermark_cache import (
    clear_cache_for_directories,
    default_cache_dir,
    read_mask,
    read_metadata,
    write_cache,
)


def _sample_metadata(directory, width_percent=1.0, height_percent=1.0, corner="bottom-right"):
    return {
        "directory": directory,
        "width_percent": width_percent,
        "height_percent": height_percent,
        "corner": corner,
        "buckets": {
            "1.5": {
                "confident": True,
                "flagged_fraction": 0.05,
                "sample_count": 40,
                "reference_size": [200, 100],
                "boundary_warnings": [],
            }
        },
    }


def test_default_cache_dir_is_next_to_config(tmp_path):
    config_path = str(tmp_path / "config.toml")
    cache_dir = default_cache_dir(config_path)
    assert os.path.dirname(cache_dir) == str(tmp_path)
    assert os.path.basename(cache_dir) == ".croquis_watermark_cache"


def test_write_then_read_round_trips(tmp_path):
    cache_dir = str(tmp_path / "cache")
    directory = str(tmp_path / "images" / "a")
    metadata = _sample_metadata(directory)
    mask = Image.new("L", (200, 100), 128)

    write_cache(directory, cache_dir, metadata, {"1.5": mask})

    loaded_metadata = read_metadata(directory, cache_dir)
    assert loaded_metadata == metadata

    loaded_mask = read_mask(directory, "1.5", cache_dir)
    assert loaded_mask is not None
    assert loaded_mask.size == (200, 100)


def test_read_metadata_returns_none_when_missing(tmp_path):
    cache_dir = str(tmp_path / "cache")
    assert read_metadata(str(tmp_path / "nowhere"), cache_dir) is None


def test_write_cache_drops_stale_mask_files_from_previous_build(tmp_path):
    cache_dir = str(tmp_path / "cache")
    directory = str(tmp_path / "images" / "a")
    mask = Image.new("L", (10, 10), 0)

    write_cache(directory, cache_dir, _sample_metadata(directory), {"1.5": mask, "0.7": mask})
    assert read_mask(directory, "0.7", cache_dir) is not None

    # Rebuild with only one bucket this time - the stale "0.7" mask file must
    # not be picked up by a later read (it no longer appears in metadata).
    new_metadata = _sample_metadata(directory)
    write_cache(directory, cache_dir, new_metadata, {"1.5": mask})

    assert read_mask(directory, "0.7", cache_dir) is None
    assert read_mask(directory, "1.5", cache_dir) is not None


def test_clear_cache_for_directories_removes_only_targeted_directory(tmp_path):
    cache_dir = str(tmp_path / "cache")
    target_dir = str(tmp_path / "images" / "target")
    other_dir = str(tmp_path / "images" / "other")
    mask = Image.new("L", (10, 10), 0)

    write_cache(target_dir, cache_dir, _sample_metadata(target_dir), {"1.5": mask})
    write_cache(other_dir, cache_dir, _sample_metadata(other_dir), {"1.5": mask})

    clear_cache_for_directories([target_dir], cache_dir)

    assert read_metadata(target_dir, cache_dir) is None
    assert read_mask(target_dir, "1.5", cache_dir) is None
    assert read_metadata(other_dir, cache_dir) is not None
    assert read_mask(other_dir, "1.5", cache_dir) is not None


def test_clear_cache_for_directories_is_a_no_op_when_cache_dir_missing(tmp_path):
    cache_dir = str(tmp_path / "nonexistent")
    clear_cache_for_directories([str(tmp_path / "images" / "a")], cache_dir)
