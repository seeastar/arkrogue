"""Resolve Sarkaz (rogue_4) boss stage relic bindings and ending/map relic hints."""

from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.descriptions import plain
from ..relic_stage_links import (
    build_exclusive_group,
    resolve_forward_stage_rules,
    stage_hidden_groups,
)

ANASA_RELIC_ID = "rogue_4_relic_final_6"
PROPHECY_RELIC_ID = "rogue_4_relic_final_7"
ENDING_FINAL_SERIES = (
    (
        "rogue_4_relic_final_8",
        "stage",
        "阶段一（骨架）：部署费用 +2，全敌物法减伤 20%，开启普通波次（normal_amiya）",
    ),
    (
        "rogue_4_relic_final_9",
        "stage",
        "阶段二（躯体）：含骨架效果并额外全敌攻击 +20%，开启普通波次（normal_amiya）",
    ),
    (
        "rogue_4_relic_final_10",
        "stage",
        "阶段三（实相）：含躯体效果并强化首领技能，开启强化波次（hard_amiya）",
    ),
)
ENDING_FINAL_IDS = tuple(item[0] for item in ENDING_FINAL_SERIES)

# Forward replacement rules: (required_relic_ids, base_stage, target_stage, blockers)
RELIC_STAGE_RULES = (
    ((ANASA_RELIC_ID,), "ro4_b_4", "ro4_b_4_c", ()),
    ((ANASA_RELIC_ID,), "ro4_b_4_b", "ro4_b_4_d", ()),
    ((ANASA_RELIC_ID,), "ro4_b_5", "ro4_b_5_c", ()),
    ((ANASA_RELIC_ID,), "ro4_b_5_b", "ro4_b_5_d", ()),
)

_ENDING_RELIC_RULES = {
    "ro4_b_5": {
        "recommended": (
            ("rogue_4_relic_final_1", "结局二前置必经，所有干员部署费用 +3"),
        ),
        "optional": (("rogue_4_relic_final_3", "尊主的残影最大生命值下降 50%"),),
    },
    "ro4_b_6": {
        "recommended": (
            ("rogue_4_relic_final_4", "结局三前置必经，年代更频繁出现、思绪负荷 +1"),
        ),
        "optional": (),
    },
    "ro4_b_7": {
        "recommended": (
            ("rogue_4_relic_final_6", "结局四前置必经，精英与领袖最大生命值 +50%"),
        ),
        "optional": (),
    },
    "ro4_b_8": {
        "recommended": (),
        "optional": (),
    },
    "ro4_b_9": {
        "recommended": (("rogue_4_relic_final_11", "开启对应终战分支路线"),),
        "optional": (),
    },
}


def required_relics_for_stage(catalog_data, stage_id):
    """Return the required ending relics for an enhanced Sarkaz boss variant."""
    base_id = str(stage_id or "").partition("@")[0]
    relics = catalog_collection(catalog_data, "relics")
    for relic_ids, _, target, _ in RELIC_STAGE_RULES:
        if target == base_id:
            return [
                {"id": rid, "name": (relics.get(rid) or {}).get("name") or rid}
                for rid in relic_ids
            ]
    return []


def resolve_relic_stage(catalog_data, stage_id, relics):
    """Switch base boss stages to their Anasa-enhanced variants when held."""
    return resolve_forward_stage_rules(
        catalog_data, stage_id, relics, RELIC_STAGE_RULES
    )


def ending_relic_hints(catalog_data, stage_id, details=None):
    """Return non-blocking recommended/optional ending & map-hidden relics."""
    base_id = str(stage_id or "").partition("@")[0]
    spec = _ENDING_RELIC_RULES.get(base_id)
    if spec is None and base_id.startswith("ro4_b_5"):
        spec = _ENDING_RELIC_RULES["ro4_b_5"]
    relics = catalog_collection(catalog_data, "relics")
    recommended, optional = [], []
    seen_rec, seen_opt = set(), set()

    def _add(target_list, seen, relic_id, reason):
        if relic_id in seen:
            return
        row = relics.get(relic_id)
        if not isinstance(row, dict):
            return
        seen.add(relic_id)
        target_list.append(
            {
                "id": relic_id,
                "name": row.get("name") or relic_id,
                "usage": plain(row.get("usage")),
                "reason": reason,
            }
        )

    if spec:
        for relic_id, reason in spec["recommended"]:
            _add(recommended, seen_rec, relic_id, reason)
        for relic_id, reason in spec["optional"]:
            _add(optional, seen_opt, relic_id, reason)

    for req in required_relics_for_stage(catalog_data, base_id):
        _add(
            recommended,
            seen_rec,
            req["id"],
            "加强态首领前置藏品（精英与领袖生命 +50%，并触发虚实疆界加强态）",
        )

    if "shadow" in stage_hidden_groups(details):
        _add(
            optional,
            seen_opt,
            PROPHECY_RELIC_ID,
            "本图包含终曲合声隐藏波次（shadow）；携带后终曲合声会加入战斗。",
        )

    if not recommended and not optional:
        return None
    return {"recommended": recommended, "optional": optional}


def exclusive_relic_groups(catalog_data, stage_id):
    """Return mutually exclusive relic groups applicable to this stage."""
    base_id = str(stage_id or "").partition("@")[0]
    if base_id != "ro4_b_8":
        return []
    group = build_exclusive_group(
        catalog_data,
        group_id="rogue_4_final_series",
        title="终结系列藏品（按阶段三选一）",
        note="三件藏品均包含完整战斗效果，原版按阶段迭代持有；同时携带会叠加重复属性并同时开启普通/强化波次。",
        specs=ENDING_FINAL_SERIES,
    )
    return [group] if group else []
