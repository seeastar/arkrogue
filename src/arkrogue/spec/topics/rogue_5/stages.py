"""Resolve Sui (rogue_5) boss stage relic bindings and ending relic hints."""

from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.descriptions import plain

ENHANCED_BOSS_RELICS = ("rogue_5_relic_final_9", "rogue_5_relic_final_10")

RELIC_STAGE_RULES = (
    (ENHANCED_BOSS_RELICS, "ro5_b_10", "ro5_b_10_b"),
    (ENHANCED_BOSS_RELICS, "ro5_b_9_a", "ro5_b_9_e"),
)

_ENDING_RELIC_RULES = {
    "ro5_b_5": {
        "recommended": (
            ("rogue_5_relic_final_5", "结局二前置必经，精英/领袖防御 +30%、攻速 +20"),
        ),
        "optional": (
            ("rogue_5_relic_final_3", "开启岁躯袭击隐藏组（未击退岁躯路线）"),
            ("rogue_5_relic_final_4", "关闭岁躯袭击，战斗开始随机 1 名干员费用归零"),
        ),
    },
    "ro5_b_5_b": {
        "recommended": (
            ("rogue_5_relic_final_5", "结局二前置必经，精英/领袖防御 +30%、攻速 +20"),
        ),
        "optional": (
            ("rogue_5_relic_final_3", "开启岁躯袭击隐藏组（未击退岁躯路线）"),
            ("rogue_5_relic_final_4", "关闭岁躯袭击，战斗开始随机 1 名干员费用归零"),
        ),
    },
    "ro5_b_6": {
        "recommended": (
            ("rogue_5_relic_final_2", "结局三前置必经，干员部署后损失 50% 技力"),
            (
                "rogue_5_relic_final_1",
                "结局三前置必经，部署后 60 秒内每秒流失 2% 最大生命",
            ),
        ),
        "optional": (),
    },
    "ro5_b_7": {
        "recommended": (
            (
                "rogue_5_relic_final_5",
                "经四层路线进入时携带，精英/领袖防御 +30%、攻速 +20",
            ),
        ),
        "optional": (
            ("rogue_5_relic_final_3", "开启岁躯袭击隐藏组"),
            ("rogue_5_relic_final_4", "关闭岁躯袭击，战斗开始随机 1 名干员费用归零"),
        ),
    },
}

_ENDING_5_HINTS = {
    "recommended": (
        ("rogue_5_relic_final_8", "结局五终战必经，费用自然回复速度降低 50%"),
    ),
    "optional": (
        ("rogue_5_relic_final_9", "主动加难，全敌生命与防御 +50% 并强化召唤能力"),
        (
            "rogue_5_relic_final_10",
            "主动加难，全敌攻击 +30%（伺烛客非残识减益随层数叠加）",
        ),
        ("rogue_5_relic_final_4", "溯承形分支藏品，战斗开始随机 1 名干员费用归零"),
    ),
}


def required_relics_for_stage(catalog_data, stage_id):
    """Return the required ending relics (all must be held) for a boss variant."""
    relics = catalog_collection(catalog_data, "relics")
    for relic_ids, _, target in RELIC_STAGE_RULES:
        if target == stage_id:
            result = []
            for rid in relic_ids:
                row = relics.get(rid) or {}
                result.append({"id": rid, "name": row.get("name") or rid})
            return result
    return []


def ending_relic_hints(catalog_data, stage_id):
    """Return non-blocking recommended/optional ending relics for a boss stage."""
    base_id = str(stage_id or "").partition("@")[0]
    spec = _ENDING_RELIC_RULES.get(base_id)
    if spec is None and (
        base_id in ("ro5_b_10", "ro5_b_10_b") or base_id.startswith("ro5_b_9_")
    ):
        spec = _ENDING_5_HINTS
    if not spec:
        return None
    required_ids = {
        row["id"] for row in required_relics_for_stage(catalog_data, base_id)
    }
    relics = catalog_collection(catalog_data, "relics")

    def _build(entries):
        items = []
        for relic_id, reason in entries:
            if relic_id in required_ids:
                continue
            row = relics.get(relic_id)
            if not isinstance(row, dict):
                continue
            items.append(
                {
                    "id": relic_id,
                    "name": row.get("name") or relic_id,
                    "usage": plain(row.get("usage")),
                    "reason": reason,
                }
            )
        return items

    recommended = _build(spec["recommended"])
    optional = _build(spec["optional"])
    if not recommended and not optional:
        return None
    return {"recommended": recommended, "optional": optional}
