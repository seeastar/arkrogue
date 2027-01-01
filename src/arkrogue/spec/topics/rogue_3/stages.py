"""按原表的关卡类型重建银凇单场节点与结局/地图隐藏组提示。"""

from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.descriptions import plain
from arkrogue.spec.random_spawns import spawn_analysis_from_details
from ..relic_stage_links import stage_hidden_groups

_ROAD_NETWORK_RELIC_ID = "rogue_3_relic_boss_2b"

_ENDING_RELIC_RULES = {
    "ro3_b_5": {
        "recommended": (),
        "optional": (
            (
                "rogue_3_relic_boss_1",
                "结局二路线藏品（仅探索/希望 +3，无额外单场战斗属性，可作路线参考）。",
            ),
        ),
    },
    "ro3_b_5_b": {
        "recommended": (),
        "optional": (
            (
                "rogue_3_relic_boss_1",
                "结局二路线藏品（仅探索/希望 +3，无额外单场战斗属性，可作路线参考）。",
            ),
        ),
    },
    "ro3_b_6": {
        "recommended": (
            (
                "rogue_3_relic_boss_2b",
                "结局三路线藏品：开启 bossrelic 隐藏波次，战斗出现额外敌人。",
            ),
        ),
        "optional": (
            (
                "rogue_3_relic_boss_2",
                "结局三前置藏品（仅探索/坍缩值 +3，无额外单场战斗属性，可作路线参考）。",
            ),
        ),
    },
    "ro3_b_6_b": {
        "recommended": (
            (
                "rogue_3_relic_boss_2b",
                "结局三路线藏品：开启 bossrelic 隐藏波次，战斗出现额外敌人。",
            ),
        ),
        "optional": (
            (
                "rogue_3_relic_boss_2",
                "结局三前置藏品（仅探索/坍缩值 +3，无额外单场战斗属性，可作路线参考）。",
            ),
        ),
    },
    "ro3_b_7": {
        "recommended": (),
        "optional": (
            (
                "rogue_3_relic_boss_4a",
                "结局四路线藏品「视界邀约」（设置 boss4_challenge 动态参数，路线参考）。",
            ),
            (
                "rogue_3_relic_boss_4b",
                "结局四路线藏品「维度流质」（无额外单场战斗属性，路线参考）。",
            ),
        ),
    },
    "ro3_b_7_b": {
        "recommended": (),
        "optional": (
            (
                "rogue_3_relic_boss_4a",
                "结局四路线藏品「视界邀约」（设置 boss4_challenge 动态参数，路线参考）。",
            ),
            (
                "rogue_3_relic_boss_4b",
                "结局四路线藏品「维度流质」（无额外单场战斗属性，路线参考）。",
            ),
        ),
    },
}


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
    seen = set()

    def _add(target_list, relic_id, reason):
        if relic_id in seen:
            return
        relic = relics.get(relic_id)
        if not isinstance(relic, dict):
            return
        seen.add(relic_id)
        target_list.append(
            dict(
                id=relic_id,
                name=relic["name"],
                usage=plain(relic.get("usage")),
                reason=reason,
            )
        )

    stage_id = str(
        details.get("id")
        or selection.get("stage_id")
        or selection.get("group_id")
        or ""
    ).partition("@")[0]
    spec = _ENDING_RELIC_RULES.get(stage_id)
    if spec:
        for relic_id, reason in spec["recommended"]:
            _add(recommended, relic_id, reason)
        for relic_id, reason in spec["optional"]:
            _add(optional, relic_id, reason)

    if "bossrelic" in stage_hidden_groups(details):
        _add(
            optional,
            _ROAD_NETWORK_RELIC_ID,
            "本关包含路网隐藏波次（bossrelic）；携带后会出现额外敌人。",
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
