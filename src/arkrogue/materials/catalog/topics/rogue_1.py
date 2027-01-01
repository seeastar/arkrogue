"""Project the signed Phantom & Crimson Solitaire (rogue_1) topic tables into the local catalog."""

import re

from ..stage_selection import register_stage_selector
from ..topic_extractors import register_extractor
from . import register_catalog_validator
from .active_tools import active_tools
from .common import difficulty_catalog

ID = "rogue_1"
LAYERS = {
    "1": "第 1 层",
    "2": "第 2 层",
    "3": "第 3 层",
    "4": "第 4 层",
    "5": "第 5 层",
    "6": "第 6 层",
    "cross_layer": "跨层 / 特殊",
}
CATEGORIES = {
    "n": "一般作战",
    "b": "首领",
    "t": "特殊作战",
    "ev": "事件",
}
_LAYER_RE = re.compile(r"^ro1_[ne]_([1-6])_")
_CAPSULE_ALL_BATTLE_MASK = 134217735
_CAPSULE_ELITE_ONLY_MASK = 2


def _stage_category(key):
    kind = key.split("_")[1]
    return "n" if kind == "e" else kind


def _stage_layers(key):
    match = _LAYER_RE.match(key)
    return [match.group(1)] if match else ["cross_layer"]


def stage_selection(stages):
    groups = {}
    entries = {}
    for key, row in stages.items():
        category = _stage_category(key)
        if category not in CATEGORIES:
            raise ValueError(f"傀影未识别的关卡类型 {key}")
        base = key.replace("ro1_e_", "ro1_n_", 1)
        group = base if base in stages and stages[base]["name"] == row["name"] else key
        layers = _stage_layers(key)
        name = row["name"] or key
        bucket = groups.setdefault(
            group,
            {
                "id": group,
                "name": name,
                "layers": layers,
                "category": category,
                "options": [],
            },
        )
        option = {
            "stage_id": key,
            "name": name,
            "variant": "original",
            "difficulty": "emergency" if row["isElite"] else "normal",
        }
        bucket["options"].append(option)
        replacements = row.get("levelReplaceIds") or []
        entries[key] = {
            **option,
            "category": category,
            "layers": bucket["layers"],
            "group_id": group,
            "level_variants": [row["levelId"], *replacements],
        }
    return {
        "layers": LAYERS,
        "categories": CATEGORIES,
        "groups": groups,
        "entries": entries,
    }


def _capsule_battle_scope(mask_type):
    if mask_type == _CAPSULE_ALL_BATTLE_MASK:
        return "all_battle"
    if mask_type == _CAPSULE_ELITE_ONLY_MASK:
        return "elite_only"
    return "non_battle"


def _extract_capsules(detail):
    items = detail.get("items") or {}
    raw = detail.get("capsuleDict") or {}
    result = {}

    def sort_key(cid):
        tail = cid.rsplit("_", 1)[-1]
        return (0, int(tail), cid) if tail.isdigit() else (1, 0, cid)

    for key in sorted(raw, key=sort_key):
        entry = raw[key]
        item = items.get(key) or {}
        mask_type = entry.get("maskType")
        name = item.get("name") or key
        result[key] = {
            "id": key,
            "name": name,
            "usage": item.get("usage") or "",
            "description": item.get("description") or "",
            "mask_type": mask_type,
            "inner_color": entry.get("innerColor") or "",
            "is_crimson": name.startswith("猩红"),
            "battle_scope": _capsule_battle_scope(mask_type),
        }
    return result


def _validated_developments(nodes):
    if not nodes:
        raise ValueError(f"{ID} 缺少成长节点")
    for node_id, node in nodes.items():
        if (
            node["buffId"] != node_id
            or not set(node["frontNodeId"] or []) <= nodes.keys()
        ):
            raise ValueError(f"成长节点编号或前置引用无效：{node_id}")
    return nodes


def extensions(topic):
    detail = topic["details"][ID]
    custom = topic["customizeData"]["rl01"]
    return {
        "exploration": dict(
            active_tools=active_tools(detail, ID),
            difficulties=difficulty_catalog(detail, custom),
            zones=detail["zones"],
            portal_zones=list(detail["gameConst"].get("portalZones") or []),
            developments=_validated_developments(custom["developments"]),
            need_all_front=detail["detailConst"]["needAllFrontNode"],
            variations=detail["variationData"],
            fusions=detail["fusionData"],
            capsules=_extract_capsules(detail),
        )
    }


def _is_catalog_stale(payload):
    ext = (payload.get("extensions") or {}).get("exploration") or {}
    return (
        not {
            "active_tools",
            "difficulties",
            "zones",
            "portal_zones",
            "developments",
            "need_all_front",
            "variations",
            "fusions",
            "capsules",
        }
        <= ext.keys()
    )


register_stage_selector(ID, stage_selection)
register_extractor(ID, extensions)
register_catalog_validator(ID, _is_catalog_stale)
