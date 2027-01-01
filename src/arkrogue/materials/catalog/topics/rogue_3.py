"""Project the signed Sami (rogue_3) topic tables into the local catalog."""

import re

from ..stage_selection import register_stage_selector
from ..topic_extractors import register_extractor
from .active_tools import active_tools
from . import register_catalog_validator
from .common import difficulty_catalog

ID = "rogue_3"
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
_LAYER_RE = re.compile(r"^ro3_[ne]_([1-6])_")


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
            raise ValueError(f"银凇未识别的关卡类型 {key}")
        base = key.replace("ro3_e_", "ro3_n_", 1)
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


def extensions(topic):
    detail = topic["details"][ID]
    custom = topic["customizeData"]["rl03"]
    modules = topic["modules"][ID]
    return {
        "exploration": dict(
            active_tools=active_tools(detail, ID),
            difficulties=difficulty_catalog(detail, custom),
            relic_groups=detail["difficultyUpgradeRelicGroups"],
            developments=custom["developments"],
            gates=custom["developmentsDifficultyNodeInfos"],
            need_all_front=detail["detailConst"]["needAllFrontNode"],
            chaos=modules["chaos"]["chaosDatas"],
            variations=detail["variationData"],
            totem_effects={
                k: v["buffs"]
                for k, v in detail["relics"].items()
                if k.startswith("node_effect_")
            },
        )
    }


def _is_catalog_stale(payload):
    ext = (payload.get("extensions") or {}).get("exploration") or {}
    return (
        not {
            "chaos",
            "variations",
            "totem_effects",
            "active_tools",
            "gates",
            "need_all_front",
            "difficulties",
            "relic_groups",
            "developments",
        }
        <= ext.keys()
    )


register_stage_selector(ID, stage_selection)
register_extractor(ID, extensions)
register_catalog_validator(ID, _is_catalog_stale)
