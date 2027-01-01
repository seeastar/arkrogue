"""Project the signed Sui topic tables into the local catalog."""

import re

from ..stage_selection import register_stage_selector
from ..topic_extractors import register_extractor
from .active_tools import active_tools
from . import register_catalog_validator
from .common import difficulty_catalog

ID = "rogue_5"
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
    "fs": "燃烛作战",
    "sv": "特殊区域作战",
    "dv": "特殊节点",
}
_LAYER_RE = re.compile(r"^ro5_[ne]_([1-6])_")
_VARIANT_SUFFIX_RE = re.compile(r"^(ro5_[a-z]+_\d+)(?:_([a-z]))?(?:_(dlc\d+))?$")
_RICH_TEXT_RE = re.compile(r"<[^>]+>")


def _stage_category(key):
    if key.startswith("ro5_e_t_"):
        return "t"
    kind = key.split("_")[1]
    return "n" if kind == "e" else kind


def _stage_layers(key):
    match = _LAYER_RE.match(key)
    if match:
        return [match.group(1)]
    return ["cross_layer"]


def _resolve_group_and_variant(key, row, stages):
    # 1. Emergency pair: ro5_e_t_* -> ro5_t_* or ro5_e_* -> ro5_n_*
    if key.startswith("ro5_e_t_"):
        base = "ro5_t_" + key[len("ro5_e_t_") :]
        if base in stages and stages[base]["name"] == row["name"]:
            return base, "original"
    elif key.startswith("ro5_e_"):
        base = "ro5_n_" + key[len("ro5_e_") :]
        if base in stages and stages[base]["name"] == row["name"]:
            return base, "original"

    # 2. Same-name variant merging (e.g. ro5_sv_1 / _b / _dlc1 / _b_dlc1,
    #    ro5_fs_1 / _b, ro5_duel_2 / _b / _c, ro5_b_9_a..e, ro5_b_10 / _b)
    match = _VARIANT_SUFFIX_RE.match(key)
    if match:
        stem, letter, dlc = match.groups()
        if letter or dlc:
            # Find anchor stage sharing the same name under the same stem
            anchor = None
            if stem in stages and stages[stem]["name"] == row["name"]:
                anchor = stem
            else:
                # e.g. ro5_b_9_a .. ro5_b_9_e all share stem ro5_b_9 & name "止变"
                candidate_a = f"{stem}_a"
                if (
                    candidate_a in stages
                    and stages[candidate_a]["name"] == row["name"]
                    and any(
                        other_key != key
                        and other_key.startswith(f"{stem}_")
                        and other_row["name"] == row["name"]
                        for other_key, other_row in stages.items()
                    )
                ):
                    anchor = stem
            if anchor is not None:
                if dlc and letter:
                    variant = f"{dlc}_{letter}"
                elif dlc:
                    variant = dlc
                elif anchor == stem and letter == "a" and stem not in stages:
                    variant = "original"
                else:
                    variant = f"alt_{letter}"
                return anchor, variant

    return key, "original"


def _variant_label(key, row, category, variant):
    if variant == "original":
        if category == "duel":
            desc = str(row.get("description") or "")
            if "远程位和近战位" in desc:
                return "远程+近战位"
            if "近战位" in desc:
                return "近战位"
            if "远程位" in desc:
                return "远程位"
        return None
    if category == "duel":
        desc = str(row.get("description") or "")
        if "远程位和近战位" in desc:
            return "远程+近战位"
        if "近战位" in desc:
            return "近战位"
        if "远程位" in desc:
            return "远程位"
    if key in ("ro5_b_10_b", "ro5_b_9_e"):
        return "加强态"
    if key.startswith("ro5_b_9_") and variant.startswith("alt_"):
        return f"配置 {variant.split('_', 1)[1].upper()}"
    if category == "fs" and variant.startswith("alt_"):
        return f"波次配置 {variant.split('_', 1)[1].upper()}"
    if category == "sv":
        if variant == "dlc1":
            return "DLC1 改版"
        if variant.startswith("dlc1_"):
            return f"DLC1 配置 {variant.split('_', 1)[1].upper()}"
        if variant.startswith("alt_"):
            return f"配置 {variant.split('_', 1)[1].upper()}"
    return None


def stage_selection(stages):
    groups = {}
    entries = {}
    for key, row in stages.items():
        category = _stage_category(key)
        if category not in CATEGORIES:
            raise ValueError(f"界园未识别的关卡类型 {key}")
        group, variant = _resolve_group_and_variant(key, row, stages)
        layers = _stage_layers(key)
        bucket = groups.setdefault(
            group,
            {
                "id": group,
                "name": row["name"],
                "layers": layers,
                "category": category,
                "options": [],
            },
        )
        vlabel = _variant_label(key, row, category, variant)
        option = {
            "stage_id": key,
            "name": row["name"],
            "variant": variant,
            "difficulty": "emergency" if row["isElite"] else "normal",
            **({"variant_label": vlabel} if vlabel else {}),
        }
        bucket["options"].append(option)
        entries[key] = {
            **option,
            "category": category,
            "layers": bucket["layers"],
            "group_id": group,
            "level_variants": [row["levelId"], *(row.get("levelReplaceIds") or [])],
        }
    return {
        "layers": LAYERS,
        "categories": CATEGORIES,
        "groups": groups,
        "entries": entries,
    }


def _strip_gild_usage(usage):
    text = str(usage or "")
    # Remove appended gild description block such as "<color=#2fac78>\n锈色：...</color>"
    text = re.sub(r"<color=[^>]+>\s*\\?n[^<]*</color>", "", text)
    text = text.replace("\\n", "\n")
    text = _RICH_TEXT_RE.sub("", text).strip()
    return text


def _extract_copper_items(copper_data, items):
    if not isinstance(items, dict):
        return {}
    by_group = {}
    for cid, row in copper_data.items():
        group_id = row.get("groupId") or cid
        item = items.get(cid)
        if not isinstance(item, dict):
            continue
        is_base = row.get("gildTypeId") is None
        existing = by_group.get(group_id)
        if existing is not None and not is_base:
            continue
        by_group[group_id] = {
            "name": item.get("name") or group_id,
            "usage": _strip_gild_usage(item.get("usage")),
            "description": item.get("description") or "",
            "rarity": item.get("rarity"),
        }
    return by_group


def extensions(topic):
    detail = topic["details"][ID]
    custom = topic["customizeData"]["rl05"]
    modules = topic["modules"][ID]
    copper = modules["copper"]
    copper_data = copper["copperData"]
    extras = {
        k: v
        for k, v in detail["relics"].items()
        if k.startswith(
            (
                "rogue_5_copper_buff_",
                "rogue_5_gild_bat_",
                "rogue_5_feature_",
                "rogue_5_relic_final_7_",
            )
        )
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
            "wrath": modules["wrath"]["wrathData"],
            "candle": modules["candle"],
            "sky": modules["sky"],
            "copper": copper_data,
            "copper_items": _extract_copper_items(copper_data, detail.get("items")),
            "gild": copper["copperGildTypeData"],
            "extra_definitions": extras,
        }
    }


def _is_catalog_stale(payload):
    ext = (payload.get("extensions") or {}).get("exploration") or {}
    sel = payload.get("stage_selection") or {}
    entries = sel.get("entries") or {}
    b10b = entries.get("ro5_b_10_b") or {}
    extra_defs = ext.get("extra_definitions") or {}
    return "copper" in ext and (
        "active_tools" not in ext
        or "device_names" not in ext
        or "copper_items" not in ext
        or "rogue_5_relic_final_7_a" not in extra_defs
        or "1" not in (sel.get("layers") or {})
        or (bool(b10b) and "variant_label" not in b10b)
    )


register_stage_selector(ID, stage_selection)
register_extractor(ID, extensions)
register_catalog_validator(ID, _is_catalog_stale)
