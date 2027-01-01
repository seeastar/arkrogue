"""Project the signed Sarkaz (rogue_4) topic tables into the local catalog."""

import re

from ..stage_selection import register_stage_selector
from ..topic_extractors import register_extractor
from .active_tools import active_tools
from . import register_catalog_validator
from .common import difficulty_catalog

ID = "rogue_4"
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
    "duel": "狭路相逢",
}
_LAYER_RE = re.compile(r"^ro4_[ne]_([1-6])_")
_HARD_BOSS_PARENTS = {
    "ro4_b_4_c": "ro4_b_4",
    "ro4_b_4_d": "ro4_b_4_b",
    "ro4_b_5_c": "ro4_b_5",
    "ro4_b_5_d": "ro4_b_5_b",
}
_BLANK_NAME_FALLBACKS = {
    "ro4_b_9": "　（无名终战）",
}


def _display_name(key, row):
    raw = str(row.get("name") or "")
    if raw.strip():
        return raw
    return _BLANK_NAME_FALLBACKS.get(key, f"（{key}）")


def _stage_category(key):
    if key.startswith("ro4_e_t_"):
        return "t"
    kind = key.split("_")[1]
    return "n" if kind == "e" else kind


def _stage_layers(key):
    match = _LAYER_RE.match(key)
    if match:
        return [match.group(1)]
    return ["cross_layer"]


def _resolve_group_and_variant(key, row, stages):
    if key.startswith("ro4_e_t_"):
        base = "ro4_t_" + key[len("ro4_e_t_") :]
        if base in stages and stages[base]["name"] == row["name"]:
            return base, "original"
    elif key.startswith("ro4_e_"):
        base = "ro4_n_" + key[len("ro4_e_") :]
        if base in stages and stages[base]["name"] == row["name"]:
            return base, "original"
    parent = _HARD_BOSS_PARENTS.get(key)
    if parent and parent in stages and stages[parent]["name"] == row["name"]:
        return parent, "hard"
    return key, "original"


def _variant_label(variant):
    if variant == "hard":
        return "加强态"
    return None


def stage_selection(stages):
    groups = {}
    entries = {}
    for key, row in stages.items():
        category = _stage_category(key)
        if category not in CATEGORIES:
            raise ValueError(f"萨卡兹未识别的关卡类型 {key}")
        group, variant = _resolve_group_and_variant(key, row, stages)
        layers = _stage_layers(key)
        name = _display_name(key, row)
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
        vlabel = _variant_label(variant)
        option = {
            "stage_id": key,
            "name": name,
            "variant": variant,
            "difficulty": "emergency" if row["isElite"] else "normal",
            **({"variant_label": vlabel} if vlabel else {}),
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
        if replacements:
            entries[key]["auto_variant_rules"] = [
                {"min_grade": 0, "variant": len(replacements)}
            ]
    return {
        "layers": LAYERS,
        "categories": CATEGORIES,
        "groups": groups,
        "entries": entries,
    }


def _extract_fragment_buffs(fragment_module, items):
    buff_data = fragment_module.get("fragmentBuffData") or {}
    items = items if isinstance(items, dict) else {}
    result = {}
    for key, row in buff_data.items():
        item = items.get(key) or {}
        result[key] = {
            "id": key,
            "itemId": row.get("itemId") or key,
            "name": item.get("name") or key,
            "desc": row.get("desc") or "",
            "maskType": row.get("maskType"),
            "is_consumable": key.startswith("rogue_4_fragment_F_"),
        }
    return result


def extensions(topic):
    detail = topic["details"][ID]
    custom = topic["customizeData"]["rl04"]
    modules = topic["modules"][ID]
    fragment = modules["fragment"]
    extras = {
        k: v
        for k, v in detail["relics"].items()
        if k.startswith(("rogue_4_feature_", "rogue_4_featrue_"))
    }
    return {
        "exploration": {
            "active_tools": active_tools(detail, ID),
            "difficulties": difficulty_catalog(detail, custom),
            "zones": detail["zones"],
            "common_development": custom["commonDevelopment"],
            "need_all_front": detail["detailConst"]["needAllFrontNode"],
            "band_refs": detail["bandRef"],
            "relic_groups": detail["difficultyUpgradeRelicGroups"],
            "disasters": modules["disaster"]["disasterData"],
            "fragment_buffs": _extract_fragment_buffs(fragment, detail.get("items")),
            "fragment_consts": fragment["moduleConsts"],
            "extra_definitions": extras,
        }
    }


def _is_catalog_stale(payload):
    ext = (payload.get("extensions") or {}).get("exploration") or {}
    sel = payload.get("stage_selection") or {}
    return bool(ext) and (
        "active_tools" not in ext
        or "disasters" not in ext
        or "fragment_buffs" not in ext
        or "1" not in (sel.get("layers") or {})
        or any(
            len(entry.get("level_variants") or []) > 1
            and not entry.get("auto_variant_rules")
            for entry in (sel.get("entries") or {}).values()
        )
    )


register_stage_selector(ID, stage_selection)
register_extractor(ID, extensions)
register_catalog_validator(ID, _is_catalog_stale)
