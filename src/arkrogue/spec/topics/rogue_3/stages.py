"""按原表的关卡类型重建银凇单场节点。"""

from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.descriptions import plain
from arkrogue.spec.random_spawns import spawn_analysis_from_details


def stage_hints(catalog, selection, details):
    details = details or {}
    hints = dict(
        has_hunting_variant=False,
        box_candidate_count=len(details.get("box_candidates") or []),
        special_enemy_event_count=len(
            spawn_analysis_from_details(details)["special_event_ids"]
        ),
    )
    if not any(
        "bossrelic" in (enemy.get("hidden_groups") or [])
        for enemy in details.get("enemies") or []
    ):
        return hints
    relic_id = "rogue_3_relic_boss_2b"
    relic = catalog_collection(catalog, "relics").get(relic_id)
    if relic:
        hints["ending_relic_hints"] = {
            "recommended": [],
            "optional": [
                dict(
                    id=relic_id,
                    name=relic["name"],
                    usage=plain(relic.get("usage")),
                    reason="携带后，本关会出现额外敌人。",
                )
            ],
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
