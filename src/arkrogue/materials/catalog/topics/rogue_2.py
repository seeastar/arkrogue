"""Project the signed Mizuki & Caerula Arbor (rogue_2) topic tables into the local catalog."""

import re

from ..stage_selection import register_stage_selector
from ..topic_extractors import register_extractor
from .active_tools import active_tools
from . import register_catalog_validator
from .common import difficulty_catalog

ID = "rogue_2"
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
_LAYER_RE = re.compile(r"^ro2_[ne]_([1-6])_")
_DICE_BATTLE_PREFIX = "rogue_2_dice_battle"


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
            raise ValueError(f"水月未识别的关卡类型 {key}")
        base = key.replace("ro2_e_", "ro2_n_", 1)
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


def _extract_dice_battle_relics(detail):
    traps = detail.get("traps") or {}
    relics = detail.get("relics") or {}
    result = {}
    for key in sorted(relics):
        if not key.startswith(_DICE_BATTLE_PREFIX):
            continue
        trap = traps.get(key) or {}
        result[key] = {
            "id": key,
            "name": {
                "rogue_2_dice_battle1": "六面战斗骰子",
                "rogue_2_dice_battle2": "八面战斗骰子",
                "rogue_2_dice_battle3": "十二面战斗骰子",
            }.get(key, key),
            "trap_id": trap.get("trapId") or "",
            "description": trap.get("trapDesc") or "",
            "buffs": relics[key].get("buffs") or [],
        }
    return result


def extensions(topic):
    detail = topic["details"][ID]
    custom = topic["customizeData"]["rl02"]
    modules = topic["modules"][ID]
    dice_battle = _extract_dice_battle_relics(detail)
    return {
        "exploration": dict(
            active_tools=active_tools(detail, ID),
            difficulties=difficulty_catalog(detail, custom),
            zones=detail["zones"],
            portal_zones=list(detail["gameConst"].get("portalZones") or []),
            developments=custom["developments"],
            need_all_front=detail["detailConst"]["needAllFrontNode"],
            char_buffs=detail["charBuffData"],
            squad_buffs=detail["squadBuffData"],
            variations=detail["variationData"],
            san_ranges=modules["sanCheck"]["sanRanges"],
            dice=modules["dice"]["dice"],
            dice_battle_relics=dice_battle,
            extra_definitions=dice_battle,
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
            "char_buffs",
            "squad_buffs",
            "variations",
            "san_ranges",
            "dice",
            "dice_battle_relics",
            "extra_definitions",
        }
        <= ext.keys()
    )


register_stage_selector(ID, stage_selection)
register_extractor(ID, extensions)
register_catalog_validator(ID, _is_catalog_stale)
