"""Resolve Sui (rogue_5) boss stage relic bindings and ending/map relic hints."""

from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.descriptions import plain
from ..relic_stage_links import (
    build_exclusive_group,
    resolve_forward_stage_rules,
    stage_hidden_groups,
)

ENHANCED_BOSS_RELICS = ("rogue_5_relic_final_9", "rogue_5_relic_final_10")
SUI_BODY_ENABLE_RELIC = "rogue_5_relic_final_3"
SUI_BODY_DISABLE_RELIC = "rogue_5_relic_final_4"
SUI_BODY_RELIC_SPECS = (
    (
        SUI_BODY_ENABLE_RELIC,
        "enable",
        "开启岁躯袭击隐藏波次（copper_b，未击退岁躯路线）",
    ),
    (
        SUI_BODY_DISABLE_RELIC,
        "disable",
        "关闭岁躯袭击隐藏波次（copper_b），且战斗开始随机 1 名干员费用归零",
    ),
)
SUI_BODY_RELIC_IDS = (SUI_BODY_ENABLE_RELIC, SUI_BODY_DISABLE_RELIC)

# Forward replacement rules: (required_relic_ids, base_stage, target_stage, blockers)
RELIC_STAGE_RULES = (
    (ENHANCED_BOSS_RELICS, "ro5_b_10", "ro5_b_10_b", ()),
    (ENHANCED_BOSS_RELICS, "ro5_b_9_a", "ro5_b_9_e", ()),
)

_ENDING_RELIC_RULES = {
    "ro5_b_4_b": {
        "recommended": (
            ("rogue_5_relic_final_6", "见字祠（第 5 层）加强态首领关联藏品"),
        ),
        "optional": (),
    },
    "ro5_b_5": {
        "recommended": (
            ("rogue_5_relic_final_5", "结局二前置必经，精英/领袖防御 +30%、攻速 +20"),
        ),
        "optional": (),
    },
    "ro5_b_5_b": {
        "recommended": (
            ("rogue_5_relic_final_5", "结局二前置必经，精英/领袖防御 +30%、攻速 +20"),
            ("rogue_5_relic_final_6", "见字祠（第 5 层）加强态首领关联藏品"),
        ),
        "optional": (),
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
        "optional": (),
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
            "主动加难，全敌攻击 +30%（非残识作战按当前楼层叠加伺烛客减益）",
        ),
        ("rogue_5_relic_final_4", "溯承形分支藏品，战斗开始随机 1 名干员费用归零"),
    ),
}

STOP_CHANGE_NOTES = {
    "ro5_b_9_a": "止变 · 基础配置 A（同时携带「不赦」+「不息」将自动切换为加强态 ro5_b_9_e）",
    "ro5_b_9_b": "止变 · 分支配置 B（不同身形组合与刷怪波次）",
    "ro5_b_9_c": "止变 · 分支配置 C（不同身形组合与刷怪波次）",
    "ro5_b_9_d": "止变 · 分支配置 D（不同身形组合与刷怪波次）",
    "ro5_b_9_e": "止变 · 加强态（原版需同时携带「不赦」与「不息」，全敌强化且技能更频繁）",
}


def required_relics_for_stage(catalog_data, stage_id):
    """Return the required ending relics (all must be held) for a boss variant."""
    base_id = str(stage_id or "").partition("@")[0]
    relics = catalog_collection(catalog_data, "relics")
    for relic_ids, _, target, _ in RELIC_STAGE_RULES:
        if target == base_id:
            result = []
            for rid in relic_ids:
                row = relics.get(rid) or {}
                result.append({"id": rid, "name": row.get("name") or rid})
            return result
    return []


def resolve_relic_stage(catalog_data, stage_id, relics):
    """Switch base boss stages to enhanced variants when both relics are held."""
    return resolve_forward_stage_rules(
        catalog_data, stage_id, relics, RELIC_STAGE_RULES
    )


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


def exclusive_relic_groups(catalog_data, details):
    """Return map-driven mutually exclusive relic groups (e.g. Sui body assault)."""
    if "copper_b" not in stage_hidden_groups(details):
        return []
    group = build_exclusive_group(
        catalog_data,
        group_id="rogue_5_sui_body",
        title="岁躯袭击藏品（copper_b 隐藏波次）",
        note="本图包含岁躯袭击隐藏波次（copper_b），默认不开启；以下两件藏品在原版中二选一，同时携带时「墨化残碑」会关闭岁躯袭击。",
        specs=SUI_BODY_RELIC_SPECS,
    )
    return [group] if group else []
