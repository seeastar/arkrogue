"""Version-bound range templates exported from the Player's loaded RangeDB."""

import hashlib
import json

from arkrogue.core.layout import os_path
from arkrogue.materials.formats.signed_assets import verify_signature


def range_digest(reader):
    raw, _ = reader.extract_text("gamedata/excel/range_table")
    verify_signature(raw, reader.public_key)
    return hashlib.sha256(raw).hexdigest()


def normalize_ranges(ranges):
    result = {}
    if not isinstance(ranges, dict):
        return result
    for key, value in ranges.items():
        if not isinstance(value, dict) or value.get("id") != key:
            continue
        grids = value.get("grids")
        direction = value.get("direction")
        if type(direction) is not int or direction not in range(4):
            continue
        if not isinstance(grids, list) or not all(
            isinstance(grid, dict)
            and type(grid.get("row")) is int
            and type(grid.get("col")) is int
            for grid in grids
        ):
            continue
        result[key] = {
            "id": key,
            "direction": direction,
            "grids": [{"row": grid["row"], "col": grid["col"]} for grid in grids],
        }
    return result


def catalog_ranges(catalog):
    from arkrogue.core.layout import ResourceLayout
    from arkrogue.core.runtime_paths import PYTHON_TOOLS, CODEC_SOURCE
    from .store import CatalogReader
    from contextlib import closing

    layout = ResourceLayout(catalog.state)
    version = catalog.version
    if not version or not os_path(layout.scene_pairs(version.directory)).is_file():
        return {}
    directory = version.directory
    with closing(
        CatalogReader(
            layout.materials(directory),
            layout.catalog(directory) / "resources.sqlite",
            PYTHON_TOOLS,
            CODEC_SOURCE,
            state=catalog.state,
        )
    ) as reader:
        return read_ranges(layout, version, reader)


def read_ranges_by_digest(layout, version, expected_sha256):
    if version is None or not expected_sha256:
        return {}
    path = layout.scene_pairs(version.directory)
    try:
        cached = json.loads(os_path(path).read_bytes())
    except (FileNotFoundError, ValueError):
        return {}
    if (
        not isinstance(cached, dict)
        or cached.get("material_version") != version.material_version
        or not cached.get("ranges")
        or cached.get("range_table_sha256") != expected_sha256
    ):
        return {}
    return normalize_ranges(cached["ranges"])


def read_ranges(layout, version, reader):
    if version is None:
        return {}
    path = layout.scene_pairs(version.directory)
    try:
        cached = json.loads(os_path(path).read_bytes())
    except (FileNotFoundError, ValueError):
        return {}
    if (
        not isinstance(cached, dict)
        or cached.get("material_version") != version.material_version
        or not cached.get("ranges")
        or cached.get("range_table_sha256") != range_digest(reader)
    ):
        return {}
    return normalize_ranges(cached["ranges"])
