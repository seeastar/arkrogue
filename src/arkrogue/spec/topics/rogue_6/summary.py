"""Describe the Black Forest effects shown in battle previews."""

from arkrogue.spec.descriptions import plain
from ..effect_estimates import estimate_relic_effect
from .triggered_scraps import SCRAPS

relic_estimated_effect = estimate_relic_effect


def battle_squad_description(key, fallback=""):
    return {
        "rogue_6_band_7": "所有我方单位的攻击力、防御力和生命值各 +15%。",
        "rogue_6_band_22": "可同时部署人数 +2。",
    }.get(key, plain(fallback))


def summarize(configuration, catalog, compiled, sources):
    snapshot, projection = compiled
    rogue = snapshot["roguelike"]
    triggered = projection.get("triggered", [])
    shield = projection.get("scrap_shield", 0)
    heart_grass = projection.get("heart_grass", 0)
    scrap_preview = {"attack_speed": 0, "shield": 0}
    for row in triggered:
        recipe = SCRAPS[row["id"]]
        speed = row["count"] * recipe["attack_speed"]
        scrap_preview["attack_speed"] += speed
        sources.append(
            {
                "category": "零件触发",
                "name": recipe["name"],
                "description": f"本场触发 {row['count']} 件，我方攻击速度 +{speed}",
                "targets": [],
            }
        )
    scrap_preview["shield"] = shield
    if heart_grass:
        sources.append(
            {
                "category": "零件效果",
                "name": "恋心草",
                "description": f"持有 {heart_grass} 件，目标生命扣减量 +{heart_grass}",
                "targets": [],
            }
        )
        scrap_preview["life_point_loss_add"] = heart_grass
    if shield:
        sources.append(
            {
                "category": "零件触发",
                "name": "白模鱼",
                "description": f"入场护盾 +{shield}",
                "targets": [],
            }
        )

    exploration = rogue.get("exploration")
    if exploration:
        data = catalog.data["extensions"]["exploration"]
        if exploration["difficulty_id"] is not None:
            definition = data["difficulties"][exploration["difficulty_id"]][
                "definition"
            ]
            generated = projection["difficulty_effects"]
            descriptions = []
            attack = health = elite_attack = 1
            for record in generated["outer_buffs"]:
                values = {
                    row["key"]: row.get("valueStr") or row["value"]
                    for row in record["blackboard"]
                }
                if record["key"] == "level_char_limit_add":
                    descriptions.append(f"我方可同时部署人数 {values['value']:+g}")
                if record["key"] != "global_buff_normal" or "selector.enemy" in values:
                    continue
                if values.get("selector.enemy_level_type") == "ELITE|BOSS":
                    elite_attack *= values.get("atk", 1)
                else:
                    attack *= values.get("atk", 1)
                    health *= values.get("max_hp", 1)
            if elite_attack != 1:
                descriptions.insert(0, f"精英与首领攻击额外 ×{elite_attack:.4g}")
            if attack != 1 or health != 1:
                descriptions.insert(
                    0, f"常规敌人攻击 ×{attack:.4g}、生命 ×{health:.4g}"
                )
            for row in catalog.data["extensions"]["exploration"][
                "difficulties"
            ].values():
                other = row["definition"]
                if (
                    other
                    and other["modeDifficulty"] == definition["modeDifficulty"]
                    and 11 <= other["grade"] <= definition["grade"]
                ):
                    descriptions.append(plain(other.get("ruleDesc")))
            sources.append(
                {
                    "category": "难度",
                    "name": f"保密等级 {definition['grade']}",
                    "description": "；".join(filter(None, descriptions))
                    or "此等级没有额外的战斗数值修正",
                    "targets": [],
                    "condition": f"累计进入普通区域 {exploration['normal_zone_visits']} 次"
                    if exploration["normal_zone_visits"] is not None
                    else "按本场难度生效",
                }
            )
        blackflow = projection.get("blackflow_weather")
        for field, category, label in [
            ("main_weather_id", "main_weathers", "实托邦"),
            ("sub_weather_id", "sub_weathers", "方针"),
        ]:
            key = exploration[field]
            if key:
                item = data[category][key]
                description = plain(item.get("functionDesc"))
                if (
                    field == "main_weather_id"
                    and key.startswith("rogue_6_weather_1_")
                    and exploration["in_weather"]
                    and blackflow is not None
                ):
                    if blackflow["selected_group"]:
                        description = (
                            f"{description}；本场手动指定隐藏组 "
                            f"{blackflow['selected_group']}（新增黑流猎犬 "
                            f"{blackflow['hound_count']} 只）"
                        )
                    elif blackflow.get("candidate_counts"):
                        candidates = ", ".join(
                            f"{group}({count}只)"
                            for group, count in blackflow["candidate_counts"].items()
                        )
                        description = f"{description}；未指定额外猎犬隐藏组（可用候选：{candidates}），仅保留敌方属性倍率"
                    else:
                        description = f"{description}；本关在当前状态下无可用黑流猎犬候选隐藏组，不启用额外隐藏组"
                sources.append(
                    {
                        "category": label,
                        "name": " · ".join(
                            filter(None, [item["name"], item.get("levelName")])
                        ),
                        "description": description,
                        "targets": [],
                        "active": exploration["in_weather"]
                        if field == "main_weather_id"
                        else None,
                        "condition": "覆盖状态尚未指定"
                        if field == "main_weather_id"
                        and exploration["in_weather"] is None
                        else "探索收益由已填写的入场资源承接"
                        if field == "sub_weather_id"
                        else "本场处于对应理想域时生效",
                    }
                )
        for key in exploration["variations"]:
            item = data["variations"][key]
            sources.append(
                {
                    "category": "乌托邦",
                    "name": item.get("name") or item.get("outerName") or "区域变异",
                    "description": plain(item.get("functionDesc")),
                    "targets": [],
                }
            )
        for key in exploration["developments"]:
            item = data["common_development"]["developments"][key]
            labels = {
                "display_bat_attack": "我方攻击力",
                "display_bat_def": "我方防御力",
                "display_bat_max_hp": "我方生命值",
                "display_bat_char_limit": "可同时部署人数",
            }
            effects = [
                f"{labels[d['displayType']]} +{d['displayNum']:g}{'' if d['displayType'] == 'display_bat_char_limit' else '%'}"
                for d in item.get("buffDisplayInfo") or []
                if d["displayType"] in labels
            ]
            if not effects:
                continue
            sources.append(
                {
                    "category": "生命游戏",
                    "name": item["buffName"],
                    "description": "；".join(effects),
                    "targets": [],
                }
            )
    blackflow = projection.get("blackflow_weather") or {}
    candidate_counts = blackflow.get("candidate_counts") or {}
    return {
        "preview_hidden_groups": dict.fromkeys(candidate_counts),
        "wind_available": bool(projection.get("wind_available")),
        "blackflow_available": bool(projection.get("blackflow_available")),
        "blackflow_candidates": [
            {"group": group, "hound_count": count}
            for group, count in candidate_counts.items()
        ],
        "scrap_preview": scrap_preview,
        "exploration": exploration,
        "topic_entry": rogue.get("topic_entry", {}),
    }
