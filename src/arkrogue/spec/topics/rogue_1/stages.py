"""按原表的关卡类型重建傀影单场节点与提示。"""

from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.descriptions import plain
from arkrogue.spec.random_spawns import spawn_analysis_from_details
from ..relic_stage_links import resolve_forward_stage_rules

BROKEN_DOLL_RELIC_ID = "rogue_1_relic_m16"
BLANK_TESTAMENT_RELIC_ID = "rogue_1_relic_m18"
REALIZATION_RELIC_ID = "rogue_1_relic_m21"
FIRST_ACT_RELIC_ID = "rogue_1_relic_n02"

# Forward replacement rules: (required_relic_ids, base_stage, target_stage, blockers)
RELIC_STAGE_RULES = (
    ((BROKEN_DOLL_RELIC_ID,), "ro1_b_6", "ro1_b_7", ()),
    ((FIRST_ACT_RELIC_ID,), "ro1_b_8", "ro1_b_9", ()),
)


def resolve_relic_stage(catalog_data, stage_id, relics):
    """Apply Phantom original change_stage rules without forcing reverse fallback."""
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
    if stage_id == "ro1_b_7":
        _append_unique(
            recommended,
            seen_rec,
            _relic_hint(
                relics,
                BROKEN_DOLL_RELIC_ID,
                "结局二「滑稽喜剧」关联藏品：将第五层结局从 ro1_b_6「覆水难收」切换为 ro1_b_7「别无所求」。",
            ),
        )
        _append_unique(
            optional,
            seen_opt,
            _relic_hint(
                relics,
                BLANK_TESTAMENT_RELIC_ID,
                "使【伤心的大锁】自愈能力失效。",
            ),
        )
    elif stage_id == "ro1_b_8":
        _append_unique(
            optional,
            seen_opt,
            _relic_hint(
                relics,
                REALIZATION_RELIC_ID,
                "结局三线关键藏品：所有我方单位部署费用 −3，攻击力、防御力、生命 +5%。",
            ),
        )
    elif stage_id == "ro1_b_9":
        _append_unique(
            recommended,
            seen_rec,
            _relic_hint(
                relics,
                FIRST_ACT_RELIC_ID,
                "结局四「沉默之章」关联藏品：将第六层结局从 ro1_b_8「诸事不顺」切换为 ro1_b_9「再启新篇」。",
            ),
        )
        _append_unique(
            optional,
            seen_opt,
            _relic_hint(
                relics,
                REALIZATION_RELIC_ID,
                "结局三/四线关键藏品：所有我方单位部署费用 −3，攻击力、防御力、生命 +5%。",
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
