"""Publish and read the Player's scene mapping for one signed table version."""

import hashlib
import json
import re

from arkrogue.core.errors import DomainError

from arkrogue.core.layout import os_path
from arkrogue.assets.conversion.store import atomic_json
from arkrogue.materials.formats.signed_assets import verify_signature


TABLE_NAME = "gamedata/battle/battle_misc_table"
EXPORT_SCHEMA = "arkrogue-runtime-scene-pairs-v1"
CACHE_SCHEMA = "arkrogue-level-scene-pairs-v1"
MISSING_CODE = "content.scene_pairs_missing"
SIGNED_TABLE_DIGEST_KIND = "signed_table_raw_sha256"


def signed_table_fact_key(
    bundle_sha256: str,
    relative_path: str,
    asset: dict,
    public_key_source_sha256: str,
) -> list:
    return [
        bundle_sha256,
        relative_path,
        asset["logical_name"],
        asset["original_path"],
        asset.get("object_name"),
        public_key_source_sha256,
    ]


def normalize_scene_pairs(raw_pairs) -> dict[str, str]:
    if not isinstance(raw_pairs, dict):
        raise ValueError("场景复用映射必须是对象")
    pairs = {}
    for level, entry in raw_pairs.items():
        scene = entry.get("sceneId") if isinstance(entry, dict) else entry
        if not isinstance(level, str) or not level.strip():
            raise ValueError("场景复用映射缺少有效的关卡编号")
        if not isinstance(scene, str) or not scene.strip():
            raise ValueError(f"关卡 {level} 的场景编号无效")
        key = level.lower()
        if key in pairs:
            raise ValueError(f"场景复用映射的关卡编号重复：{level}")
        pairs[key] = scene
    return dict(sorted(pairs.items()))


def _unique_object(items):
    value = {}
    for key, item in items:
        if key in value:
            raise ValueError(f"场景复用映射 JSON 包含重复字段：{key}")
        value[key] = item
    return value


def _read_pairs(path, identity, *, cached=False, ranges=None):
    data = json.loads(os_path(path).read_bytes(), object_pairs_hook=_unique_object)
    if not isinstance(data, dict) or any(
        data.get(key) != expected for key, expected in identity.items()
    ):
        raise ValueError("场景复用映射的格式、材料版本或原表摘要不匹配")
    if cached:
        bundle = data.get("table_bundle")
        digest = data.get("table_bundle_sha256")
        if (
            not isinstance(bundle, str)
            or not bundle
            or not isinstance(digest, str)
            or not re.fullmatch("[0-9a-f]{64}", digest)
        ):
            raise ValueError("场景复用映射缺少原表资源包来源")
    if ranges is not None:
        from arkrogue.materials.catalog.range_templates import normalize_ranges

        ranges.update(normalize_ranges(data.get("ranges")))
    return normalize_scene_pairs(data.get("pairs"))


def publish_scene_pairs(
    layout,
    version,
    table_source,
    raw_table,
    public_key,
    exported_path,
    *,
    range_table_sha256=None,
):
    verify_signature(raw_table, public_key)
    ranges = {}
    try:
        pairs = _read_pairs(
            exported_path,
            {"schema": EXPORT_SCHEMA, "material_version": version.material_version},
            ranges=ranges,
        )
    except (OSError, ValueError) as error:
        raise DomainError(
            f"无法读取 Player 导出的场景复用映射：{error}",
            code="content.scene_pairs_export_invalid",
            phase="initialize_player",
        ) from error
    path = layout.scene_pairs(version.directory)
    atomic_json(
        path,
        {
            "schema": CACHE_SCHEMA,
            "material_version": version.material_version,
            "table_name": TABLE_NAME,
            "table_bundle": table_source["relative_path"],
            "table_bundle_sha256": table_source["bundle_sha256"],
            "table_raw_sha256": hashlib.sha256(raw_table).hexdigest(),
            "pairs": pairs,
            **(
                {"ranges": ranges, "range_table_sha256": range_table_sha256}
                if ranges and range_table_sha256
                else {}
            ),
        },
    )
    return path


def load_scene_pairs_by_digest(
    layout,
    version,
    table_raw_sha256: str,
    *,
    table_bundle: str | None = None,
    table_bundle_sha256: str | None = None,
) -> dict[str, str]:
    identity = {
        "schema": CACHE_SCHEMA,
        "material_version": version.material_version,
        "table_name": TABLE_NAME,
        "table_raw_sha256": table_raw_sha256,
    }
    if table_bundle is not None:
        identity["table_bundle"] = table_bundle
    if table_bundle_sha256 is not None:
        identity["table_bundle_sha256"] = table_bundle_sha256
    try:
        return _read_pairs(
            layout.scene_pairs(version.directory),
            identity,
            cached=True,
        )
    except (FileNotFoundError, ValueError) as error:
        raise DomainError(
            f"当前版本的场景复用映射缓存缺失或无效：{version.directory}",
            code=MISSING_CODE,
            phase="resource_planning",
            recovery="请先初始化当前版本的 Player 公共环境以导出场景复用映射",
        ) from error


def load_scene_pairs(layout, version, raw_table, public_key) -> dict[str, str]:
    verify_signature(raw_table, public_key)
    return load_scene_pairs_by_digest(
        layout, version, hashlib.sha256(raw_table).hexdigest()
    )


def has_valid_scene_pairs_by_digest(
    layout,
    version,
    table_raw_sha256: str,
    *,
    table_bundle: str | None = None,
    table_bundle_sha256: str | None = None,
) -> bool:
    try:
        load_scene_pairs_by_digest(
            layout,
            version,
            table_raw_sha256,
            table_bundle=table_bundle,
            table_bundle_sha256=table_bundle_sha256,
        )
    except DomainError as error:
        if error.code != MISSING_CODE:
            raise
        return False
    return True


def has_valid_scene_pairs(layout, version, raw_table, public_key) -> bool:
    try:
        load_scene_pairs(layout, version, raw_table, public_key)
    except DomainError as error:
        if error.code != MISSING_CODE:
            raise
        return False
    return True
