"""按原表的关卡类型重建水月单场节点与提示。"""

from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.descriptions import plain
from arkrogue.spec.random_spawns import spawn_analysis_from_details
from ..relic_stage_links import (
    build_exclusive_group,
    resolve_forward_stage_rules,
    stage_hidden_tokens,
)

KNIGHT_ENABLE_RELIC_ID = "rogue_2_relic_grace_83"
KNIGHT_DISABLE_RELIC_ID = "rogue_2_relic_grace_84"
KNIGHT_BLOOD_RELIC_ID = "rogue_2_relic_grace_86"
DEEP_BLUE_TREE_RELIC_ID = "rogue_2_relic_curse_10"
ENDING_4_BRANCH_SPECS = (
    (
        "rogue_2_relic_grace_88",
        "stage",
        "结局四分支（三选一）：所有我方干员阻挡数 +2，防御力和生命 +120%，法术抗性 +20，并将「大群所向」切换为「人之光辉」。",
    ),
    (
        "rogue_2_relic_grace_89",
        "stage",
        "结局四分支（三选一）：所有我方干员阻挡数 +1，并将「大群所向」切换为「人之光辉」。",
    ),
    (
        "rogue_2_relic_grace_90",
        "stage",
        "结局四分支（三选一）：所有我方干员阻挡数 −1（不会低于 1），并将「大群所向」切换为「人之光辉」。",
    ),
)
ENDING_4_BRANCH_IDS = tuple(item[0] for item in ENDING_4_BRANCH_SPECS)

# Forward replacement rules: (required_relic_ids, base_stage, target_stage, blockers)
RELIC_STAGE_RULES = (
    ((KNIGHT_ENABLE_RELIC_ID,), "ro2_b_4", "ro2_b_5", (KNIGHT_DISABLE_RELIC_ID,)),
    *(((relic_id,), "ro2_b_6", "ro2_b_7", ()) for relic_id in ENDING_4_BRANCH_IDS),
)


def resolve_relic_stage(catalog_data, stage_id, relics):
    """Apply Mizuki original change_stage rules without forcing reverse fallback."""
    return resolve_forward_stage_rules(
        catalog_data, stage_id, relics, RELIC_STAGE_RULES
    )


def _relic_hint(relics, relic_id, reason):
    relic = relics.get(relic_id)
    if not relic:
        return None
    return dict(
        id=relic_id,
        name=relic["name"],
        usage=plain(relic.get("usage")),
        reason=reason,
    )


def _append_unique(items, seen, item):
    if item and item["id"] not in seen:
        seen.add(item["id"])
        items.append(item)


def stage_hints(catalog, selection, details):
    details = details or {}
    selection = selection or {}
    hints = dict(
        has_hunting_variant=False,
        box_candidate_count=len(details.get("box_candidates") or []),
        special_enemy_event_count=len(
            spawn_analysis_from_details(details)["special_event_ids"]
        ),
    )
    relics = catalog_collection(catalog, "relics")
    recommended, optional = [], []
    seen_rec, seen_opt = set(), set()

    stage_id = (
        details.get("id") or selection.get("stage_id") or selection.get("group_id")
    )
    if stage_id == "ro2_b_5":
        _append_unique(
            recommended,
            seen_rec,
            _relic_hint(
                relics,
                KNIGHT_ENABLE_RELIC_ID,
                "结局二「命运的宠儿」关联藏品：将第五层结局从 ro2_b_4 切换为 ro2_b_5，可同时部署人数 +1。",
            ),
        )
        _append_unique(
            optional,
            seen_opt,
            _relic_hint(
                relics,
                KNIGHT_BLOOD_RELIC_ID,
                "【猎潮的骑士】防御力 −80%。",
            ),
        )
    elif stage_id == "ro2_b_6":
        _append_unique(
            optional,
            seen_opt,
            _relic_hint(
                relics,
                DEEP_BLUE_TREE_RELIC_ID,
                "结局三线关联诅咒藏品：所有敌人攻击速度 +15。",
            ),
        )
    elif stage_id == "ro2_b_7":
        for relic_id, _, reason in ENDING_4_BRANCH_SPECS:
            _append_unique(
                optional,
                seen_opt,
                _relic_hint(relics, relic_id, reason),
            )
        group = build_exclusive_group(
            catalog,
            group_id="rogue_2_ending_4_branch",
            title="结局四分支藏品（原版三选一）",
            note="「决心」「观望」「犹疑」在原版结局四中三选一持有，携带任一件均可将「大群所向」切换为「人之光辉」。",
            specs=ENDING_4_BRANCH_SPECS,
        )
        if group:
            hints["exclusive_relic_groups"] = [group]

    hidden_tokens = stage_hidden_tokens(details)
    if "trap_079_allydonq" in hidden_tokens:
        _append_unique(
            optional,
            seen_opt,
            _relic_hint(
                relics,
                KNIGHT_ENABLE_RELIC_ID,
                "本关包含「猎潮的骑士」隐藏装置；携带此藏品可开启其出现（且可同时部署人数 +1）。",
            ),
        )
        _append_unique(
            optional,
            seen_opt,
            _relic_hint(
                relics,
                KNIGHT_DISABLE_RELIC_ID,
                "同时携带「海潮的气息」时，携带此藏品可禁用「猎潮的骑士」出现，并将第五层结局回退为「认知即重担」。",
            ),
        )

    if recommended or optional:
        hints["ending_relic_hints"] = {
            "recommended": recommended,
            "optional": optional,
        }
    return hints


def battle_stage(sid, row, data, variant):
    category = data["stage_selection"]["entries"][sid]["category"]
    node = (
        32 if category == "ev" else 4 if row["isBoss"] else 2 if row["isElite"] else 1
    )
    return dict(
        id=sid,
        code=row["code"],
        name=row["name"],
        level_id=data["stage_selection"]["entries"][sid]["level_variants"][variant],
        difficulty=row["difficulty"],
        node_type=node,
        category=category,
        is_hunting=False,
        node_context_source="original_table_description_reconstruction",
        node_context_note="按关卡分类和首领、紧急标记重建。",
    )
