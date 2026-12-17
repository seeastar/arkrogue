"""Compile reconstructed Black Forest rules into original battle inputs."""

from __future__ import annotations

import math

from . import targets
from .blackflow import resolve_blackflow_group

SCHEMA = "arkrogue-background-effects-v1"
RULE_SET = "rl06-2026-12-16-v6"
TOPIC_SOURCE = "https://prts.wiki/w/沉沦者的黑流树海"
DOMAIN_SOURCE = TOPIC_SOURCE + "/黑流数据库"
REGION_RATES = (0, 0, 0, 0, 0, 1, 2, 3, 5, 6, 7, 8, 10, 12, 16, 20, 25)


def _record(effect_key, **values):
    return {
        "key": effect_key,
        "blackboard": [
            {
                "key": name,
                "value": 0.0 if isinstance(value, str) else float(value),
                "valueStr": value if isinstance(value, str) else None,
            }
            for name, value in values.items()
        ],
    }


def _global(key, **values):
    return _record("global_buff_normal", key=key, **values)


def _enemy_buff(key, *, level=None, enemy=None, exclude=None, **values):
    values["selector.profession"] = targets.ENEMY_PROFESSIONS
    if level:
        values["selector.enemy_level_type"] = level
    if enemy:
        values["selector.enemy"] = enemy
    if exclude:
        values["selector.enemy_exclude"] = exclude
    return _global(key, **values)


def _trap_buff(key, ids, **values):
    return _global(
        key,
        **{
            "selector.side": "ALL",
            "selector.profession": "trap",
            "selector.char": ids,
            "selector.enemy": ids,
            **values,
        },
    )


def _resource_display_name(selection, catalog):
    data = catalog["extensions"]["exploration"]
    if selection.get("difficulty_id"):
        row = data["difficulties"][selection["difficulty_id"]]["definition"]
        return f"难度效果：{row['name']} {row['grade']}"
    if selection.get("main_weather_id"):
        row = data["main_weathers"][selection["main_weather_id"]]
        area = "理想源" if selection["is_weather_source"] else "覆盖区域"
        return f"环境效果：{row['levelName']}{row['name']}（{area}）"
    row = data["variations"][selection["variations"][0]]
    return f"区域变异：{row['outerName']}"


def resource_candidates(catalog):
    """Expose finite resource consumers of this adapter, without freezing a battle."""
    base = {
        "difficulty_id": None,
        "normal_zone_visits": None,
        "main_weather_id": None,
        "sub_weather_id": None,
        "in_weather": False,
        "is_weather_source": False,
        "variations": [],
        "developments": [],
    }
    choices = []
    for key, row in catalog["extensions"]["exploration"]["difficulties"].items():
        definition = row["definition"]
        if definition and definition["modeDifficulty"] == 2:
            choices.append(
                ("difficulty/" + key, {"difficulty_id": key, "normal_zone_visits": 1})
            )
    for key in catalog["extensions"]["exploration"]["main_weathers"]:
        for source in (False, True):
            choices.append(
                (
                    f"weather/{key}/{source}",
                    {
                        "main_weather_id": key,
                        "in_weather": True,
                        "is_weather_source": source,
                    },
                )
            )
    choices.extend(
        ("variation/" + key, {"variations": [key]})
        for key in catalog["extensions"]["exploration"]["variations"]
    )
    result = {}
    for key, selection in choices:
        # These numeric representatives do not select assets. The returned records
        # are requirements only; they never become an entry state or battle input.
        effects, issues = compile_background(
            {**base, **selection}, catalog, {"gold": 0, "squad": None, "entry": {}}
        )
        for field, kind in (("outer_buffs", "buffs"), ("runes", "runes")):
            if effects[field] or issues:
                result[f"configuration/{RULE_SET}/{key}/{field}"] = {
                    "kind": kind,
                    "records": effects[field],
                    "issues": issues,
                    "source": RULE_SET,
                    "display_name": _resource_display_name(selection, catalog),
                }
    return result


def compile_background(
    exploration,
    catalog,
    rogue,
    *,
    stage_id=None,
    difficulty=None,
    stage_details=None,
    seed=None,
    blackflow_group=None,
    triggered=(),
    scrap_shield=0,
    heart_grass=0,
    projection=None,
    resident_battle=False,
    allow_unknown_zone_visits=False,
):
    """Return generated original records and explicit unsupported selections.

    Entry HP, shield, gold and hope are settled values. This conversion does
    not replay their acquisition or apply exploration-only rewards again.
    """
    result = {
        "schema": SCHEMA,
        "rule_set": RULE_SET,
        "source_mode": "reconstructed",
        "outer_buffs": [],
        "runes": [],
        "provenance": [],
    }
    issues = []
    from arkrogue.spec.topics.rogue_6.triggered_scraps import (
        SCRAPS,
        RULE_SET as SCRAP_RULE_SET,
    )

    for row in triggered:
        recipe = SCRAPS[row["id"]]
        # Pass each triggered item through the original additive effect. Do not
        # change live attributes or precompute a final character stat panel.
        result["outer_buffs"].extend(
            _record("char_attribute_add", attack_speed=recipe["attack_speed"])
            for _ in range(row["count"])
        )
    if triggered or scrap_shield:
        result["provenance"].append(
            {
                "rule": SCRAP_RULE_SET,
                "origin": "original_table_description_reconstruction",
                "source": "RoguelikeTopicDB.modules.rogue_6.scrap.passiveScrapData",
                "parameters": {
                    "triggered": list(triggered),
                    "shield_added": scrap_shield,
                },
                "note": "按移动前库存、本场移动方式和节点计算。",
            }
        )
    if heart_grass:
        result["outer_buffs"].append(
            _record("level_life_point_modify_add", value=heart_grass)
        )
        result["provenance"].append(
            {
                "rule": SCRAP_RULE_SET,
                "origin": "original_table_description_reconstruction",
                "source": "RoguelikeTopicDB.modules.rogue_6.scrap.goodsScrapData.rogue_6_scrap_G_17",
                "parameters": {"count": heart_grass, "loss_added": heart_grass},
                "note": "固定版 PC 方法 87721、87465 消费扣减加量。按每件 +1 相加，适用于消费该效果的关卡。",
            }
        )
    _zone_into_effects(
        exploration,
        rogue.get("relics", []),
        result,
        issues,
        allow_unknown_visits=allow_unknown_zone_visits,
    )
    if exploration is None:
        if blackflow_group is not None:
            issues.append(
                "黑流地脉出怪组（blackflow_group）：仅在本场黑流地脉生效时可以指定"
            )
        return (result if result["provenance"] else None), issues

    def trace(rule, source, parameters, note=None):
        result["provenance"].append(
            {
                "rule": rule,
                "origin": "prts_reconstruction",
                "source": source,
                "source_revision": "442947"
                if source.startswith(DOMAIN_SOURCE)
                else "443798",
                "checked_on": "2026-11-01",
                "parameters": parameters,
                "note": note,
            }
        )

    grade = None
    difficulty_id = exploration["difficulty_id"]
    if difficulty_id is not None:
        definition = catalog["extensions"]["exploration"]["difficulties"][
            difficulty_id
        ]["definition"]
        if definition is None or definition["modeDifficulty"] != 2:
            issues.append("整体难度：重建规则当前只支持常规行动模式")
        else:
            grade = definition["grade"]
            buff_start, rune_start = len(result["outer_buffs"]), len(result["runes"])
            _difficulty(grade, exploration, result, issues)
            if projection is not None:
                import copy

                projection["difficulty_effects"] = copy.deepcopy(
                    {
                        "outer_buffs": result["outer_buffs"][buff_start:],
                        "runes": result["runes"][rune_start:],
                    }
                )
            trace(
                "difficulty-and-region",
                TOPIC_SOURCE + "#常规行动",
                {
                    "grade": grade,
                    "normal_zone_visits": exploration["normal_zone_visits"],
                },
                "每次进入普通区域都施加一次强化，特殊敌人和装置单独筛选。累计普通区域次数由入场配置提供，显示楼层不参与计算。",
            )
    elif exploration["normal_zone_visits"] is not None:
        issues.append("区域强化：需要选择整体难度")

    del resident_battle, seed
    blackflow_info = _weather(
        exploration,
        result,
        issues,
        stage_id=stage_id,
        difficulty=difficulty,
        stage_details=stage_details,
        blackflow_group=blackflow_group,
        rogue=rogue,
        catalog=catalog,
    )
    if projection is not None and blackflow_info is not None:
        projection["blackflow_weather"] = blackflow_info
    if exploration["main_weather_id"] is not None:
        weather_params = {
            name: exploration[name]
            for name in ("main_weather_id", "in_weather", "is_weather_source")
        }
        if blackflow_info is not None:
            weather_params["blackflow_selection"] = blackflow_info
        trace(
            "main-weather",
            DOMAIN_SOURCE,
            weather_params,
            _weather_note(
                exploration["main_weather_id"], blackflow_info=blackflow_info
            ),
        )
    if exploration["sub_weather_id"] is not None:
        trace(
            "sub-weather-entry-state",
            DOMAIN_SOURCE,
            {"id": exploration["sub_weather_id"]},
            "方针在经过节点时结算；hp/shield/gold/库存估值已经是入场值，不重复扣除。",
        )
    _variations(exploration["variations"], result, issues, catalog=catalog)
    if exploration["variations"]:
        trace(
            "variations",
            DOMAIN_SOURCE + "#乌托邦幸福论",
            {"ids": exploration["variations"], "entry_gold": rogue["gold"]},
            "变异5/6/8/9的探索收益、额外遭遇、可用编队及入场资金由所选关卡和已结算输入承接，不重演探索。变异4沿用原版模式攻击范围。",
        )
    _development(exploration["developments"], grade, catalog, rogue, result, issues)
    if exploration["developments"]:
        trace(
            "life-game",
            TOPIC_SOURCE + "#生命游戏",
            {"ids": exploration["developments"]},
            "同类基础属性加成按节点相加，再交原版；初始资源和已结算历史收益不重复生成。",
        )
    return result, issues


def _zone_into_effects(exploration, relics, result, issues, *, allow_unknown_visits):
    visits = (exploration or {}).get("zone_into_visits")
    for relic in relics:
        features = [
            feature
            for feature in relic["features"]
            if feature["key"] == "zone_into_buff"
        ]
        if not features:
            continue
        if visits is None:
            if not allow_unknown_visits:
                issues.append(
                    "roguelike.topic_options.exploration.zone_into_visits：请补充进入非黑潭区域次数，或同步已加载的战斗"
                )
            continue
        for feature in features:
            parameters = {pair["key"]: pair for pair in feature["blackboard"]}
            target = parameters.pop("buff", {}).get("valueStr")
            if (
                not target
                or not parameters
                or any(pair.get("valueStr") is not None for pair in parameters.values())
            ):
                relic_name = relic.get("name") or relic["id"]
                issues.append(
                    f"藏品「{relic_name}」：进区增益的目标效果或数值参数尚未适配"
                )
                continue
            if visits:
                result["outer_buffs"].append(
                    _record(
                        target,
                        **{
                            key: round(pair["value"] * visits, 6)
                            for key, pair in parameters.items()
                        },
                    )
                )
        result["provenance"].append(
            {
                "origin": "local_default",
                "source": "zone_into_buff",
                "relic_id": relic["id"],
                "zone_into_visits": visits,
                "note": "第1层计1次，黑潭不计，普通及特殊区域按实例去重，增益线性加算。",
            }
        )


def _difficulty(grade, exploration, result, issues):
    if not 0 <= grade < len(REGION_RATES):
        issues.append("整体难度：PRTS重建规则尚未覆盖该等级")
        return
    buffs = result["outer_buffs"]
    traps = []
    if grade < 4:
        atk, hp = ((0.7, 0.6), (0.8, 0.8), (0.85, 0.85), (0.9, 0.9))[grade]
        buffs.extend(
            [
                _enemy_buff("enemy_atk_down", atk=atk),
                _enemy_buff("enemy_max_hp_down", max_hp=hp),
                _trap_buff("enemy_atk_down", targets.LOW_GRADE_TRAPS, atk=atk),
                _trap_buff("enemy_max_hp_down", targets.LOW_GRADE_TRAPS, max_hp=hp),
            ]
        )
        return
    if grade == 4:
        return
    visits = exploration["normal_zone_visits"]
    if visits is None:
        issues.append(
            "区域强化：必须确认累计普通区域进入次数（normal_zone_visits），含首次进入，黑潭不计"
        )
        return
    factor = 1 + REGION_RATES[grade] / 100
    try:
        total_hp = 1.3 * factor**visits
    except OverflowError:
        total_hp = math.inf
    if not math.isfinite(total_hp) or total_hp > 3.4028234663852886e38:
        issues.append("区域强化：累计倍率超过原版Single输入范围")
        return

    buffs.append(
        _enemy_buff("enemy_max_hp_down", max_hp=1.3, exclude=targets.BASE_HP_EXCLUSIONS)
    )
    traps.append(_trap_buff("enemy_max_hp_down", targets.BASE_HP_TRAPS, max_hp=1.3))
    if grade >= 8:
        buffs.append(_enemy_buff("enemy_atk_down", level="ELITE|BOSS", atk=1.15))
    if grade >= 10:
        buffs.append(_record("level_char_limit_add", value=-1))
    if grade >= 11:
        buffs.extend(
            _enemy_buff(f"enemy_damage_scale[{kind}]", level="BOSS", damage_scale=0.8)
            for kind in ("phy", "mag", "pure")
        )
    if grade >= 13:
        core = "enemy_2150_shchmr"
        buffs.append(_enemy_buff("enemy_def_down", enemy=core, **{"def": 1.5}))
        buffs.append(
            _global("rogue_6_level_13", ep_damage_ratio=0.1, **{"selector.enemy": core})
        )
    hound = "enemy_2137_shsdgo"
    if grade >= 14:
        orb = "enemy_2148_shorbb"
        buffs.append(_global("rogue_6_level_11", **{"selector.enemy": hound}))
        buffs.append(_enemy_buff("enemy_max_hp_down", enemy=orb, max_hp=2))
        buffs.append(
            _record(
                "enemy_talent_blackboard_assign",
                **{
                    "selector.enemy": orb,
                    "talent_key": "Aura",
                    "key": "value_damage",
                    "value": 100,
                },
            )
        )
    if grade >= 15:
        buffs.append(_enemy_buff("enemy_max_hp_down", enemy=hound, max_hp=1.5))
        buffs.append(
            _global("rogue_6_level_15", hp_ratio=0.01, **{"selector.enemy": hound})
        )

    # 原版逐条叠加入区效果，装置使用独立选择器。
    for _ in range(visits):
        buffs.append(
            _enemy_buff(
                "enemy_atk_down", atk=factor, exclude=targets.ZONE_ATK_EXCLUSIONS
            )
        )
        buffs.append(
            _enemy_buff(
                "enemy_max_hp_down", max_hp=factor, exclude=targets.ZONE_HP_EXCLUSIONS
            )
        )
        traps.append(_trap_buff("enemy_atk_down", targets.ZONE_TRAPS, atk=factor))
        traps.append(_trap_buff("enemy_max_hp_down", targets.ZONE_TRAPS, max_hp=factor))
    fixed = round(factor**5, 2)
    traps.append(_trap_buff("enemy_atk_down", "trap_324_shmbmb", atk=fixed))
    traps.append(_trap_buff("enemy_max_hp_down", "trap_324_shmbmb", max_hp=fixed))
    buffs.extend(traps)


def _weather_note(weather_id, *, blackflow_info=None):
    if weather_id.startswith("rogue_6_weather_1_"):
        if blackflow_info is None:
            return (
                "黑流地脉可通过 blackflow_group 手动指定一个符合当前阶段数量规则的有效黑流猎犬隐藏组"
                "（早期/中期为最少数量组，晚期为最多数量组）；省略时不额外启用隐藏组，仅保留敌方属性倍率。"
            )
        if blackflow_info["selected_group"] is None:
            if not blackflow_info["candidate_counts"]:
                return (
                    "黑流地脉在当前关卡与已有效果下没有可用的黑流猎犬候选隐藏组，"
                    "不启用额外隐藏组，保留敌方属性倍率。"
                )
            return (
                f"黑流地脉（{blackflow_info['phase']}）未手动指定出怪组，不启用额外隐藏组，保留敌方属性倍率"
                f"（当前阶段可用候选 {blackflow_info['candidate_counts']}）。"
            )
        return (
            f"黑流地脉（{blackflow_info['phase']}）手动指定隐藏组 {blackflow_info['selected_group']}"
            f"（新增黑流猎犬 {blackflow_info['hound_count']} 只，"
            f"当前阶段候选 {blackflow_info['candidate_counts']}）；"
            "同一关在当前难度与已有效果下排除已激活组并按原图波次与路线校验。"
        )
    if weather_id.startswith("rogue_6_weather_2_"):
        return "倾斜沙丘固定使用等级 1 的沙尘环境，按阶段调整攻击降低比例。"
    if weather_id.startswith("rogue_6_weather_10_"):
        return (
            "美丽新大地按PRTS补充说明显示为黑色模型，复用原版锁定黑色的能力，"
            "保留正常索敌与操作；该能力只处理Spine模型，"
            "同时带有common_disturb伴随表现，属于重建差异。"
        )
    return None


def _weather(
    value,
    result,
    issues,
    *,
    stage_id=None,
    difficulty=None,
    stage_details=None,
    blackflow_group=None,
    rogue=None,
    catalog=None,
):
    key = value["main_weather_id"]
    if key is None:
        if value["in_weather"] is True or value["is_weather_source"] is True:
            issues.append("实托邦：覆盖或理想源身份需要选择主天气")
        if blackflow_group is not None:
            issues.append(
                "黑流地脉出怪组（blackflow_group）：仅在本场黑流地脉生效时可以指定"
            )
        return None
    if value["in_weather"] is None:
        issues.append("实托邦：必须明确本场是否位于覆盖范围内")
        return None
    if value["is_weather_source"] is True and not value["in_weather"]:
        issues.append("实托邦：理想源节点应位于自身影响范围内")
        return None
    if not value["in_weather"]:
        if blackflow_group is not None:
            issues.append(
                "黑流地脉出怪组（blackflow_group）：仅在本场黑流地脉生效时可以指定"
            )
        return None
    suffix = key.rsplit("_", 1)[1]
    phase = {"a": 0, "b": 1, "c": 2}[suffix]
    kind = int(key.split("_")[-2])
    if kind != 1 and blackflow_group is not None:
        issues.append(
            "黑流地脉出怪组（blackflow_group）：仅在本场黑流地脉生效时可以指定"
        )
    if kind == 1:
        scale = (1.1, 1.2, 1.3)[phase]
        result["outer_buffs"].extend(
            [
                _global("enemy_atk_down", atk=scale),
                _global("enemy_max_hp_down", max_hp=scale),
            ]
        )
        if stage_id is None:
            return None
        resolved_difficulty = difficulty
        if resolved_difficulty is None and isinstance(catalog, dict):
            resolved_difficulty = (
                catalog.get("stages", {}).get(stage_id, {}).get("difficulty")
            )
        if resolved_difficulty is None:
            resolved_difficulty = 1
        try:
            info = resolve_blackflow_group(
                stage_id,
                resolved_difficulty,
                phase,
                selected_group=blackflow_group,
                stage_details=stage_details,
                rogue=rogue,
                extra_records=(*result["outer_buffs"], *result["runes"]),
            )
        except ValueError as error:
            issues.append(str(error))
            return None
        if info["selected_group"]:
            result["outer_buffs"].append(
                _record("level_hidden_group_enable", key=info["selected_group"])
            )
        return info
    if kind == 10:
        result["outer_buffs"].append(
            _record("char_ability_new", key="rogue_3_setspinecolorbalck")
        )
    elif kind == 7:
        result["outer_buffs"].append(
            _record("level_cost_increase_time_mul", scale=1 / (0.8, 0.75, 0.6)[phase])
        )
    elif kind == 8:
        result["outer_buffs"].append(
            _record(
                "char_attribute_mul",
                atk=(0.1, 0.15, 0.2)[phase],
                max_hp=(0.1, 0.2, 0.3)[phase],
            )
        )
    elif kind == 4:
        result["outer_buffs"].append(
            _record(
                "global_buff_normal",
                key="damage_scale[in][phy]",
                damage_scale=(1.25, 1.4, 1.7)[phase],
            )
        )
    elif kind == 6:
        result["outer_buffs"].append(
            _record(
                "global_buff_normal",
                key="rogue_6_char_loss_hp[max]",
                hp_ratio=(0.3, 0.5, 0.7)[phase],
            )
        )
    elif kind == 3:
        result["outer_buffs"].extend(
            [
                _record(
                    "char_ability_new",
                    key="rogue_6_frozen[limited][once]",
                    freeze=(5, 10, 15)[phase],
                ),
                _record(
                    "global_buff_normal",
                    key="rogue_6_weather_3",
                    interval=(60, 45, 30)[phase],
                    cold_duration=15,
                ),
            ]
        )
    elif kind == 2:
        wind = rogue.get("topic_entry", {}).get("wind_direction")
        result["outer_buffs"].extend(
            [
                _record(
                    "misc_add_env_system",
                    key="env_047_rogue6_storm",
                    atk=(-0.2, -0.35, -0.5)[phase],
                    level=1,
                    **({"direction": wind} if wind is not None else {}),
                ),
                _global("enemy_move_speed_down", move_speed=0.85),
            ]
        )
    elif kind in (5, 9):
        # 商店、售出价格和地图信息属于探索过程，实际入场值已经给出。
        return
    else:
        weathers = ((catalog or {}).get("extensions") or {}).get("exploration", {}).get(
            "weathers"
        ) or {}
        weather_row = weathers.get(key) or {}
        weather_name = weather_row.get("name") or key
        issues.append(
            f"实托邦「{weather_name}」：完整机制尚未接入，不只应用其中的属性部分"
        )


def _variations(selected, result, issues, catalog=None):
    for key in selected:
        if key == "variation_1":
            result["outer_buffs"].extend(
                [
                    _record("char_attribute_mul", atk=0.5),
                    _record(
                        "char_ability_new",
                        key="rogue_6_wooden_weather_1",
                        damage_scale=0.2,
                        range_id="x-4",
                    ),
                ]
            )
        elif key == "variation_2":
            result["outer_buffs"].extend(
                [
                    _record("char_skill_cost_mul", scale=0.6),
                    _record(
                        "global_buff_normal", key="rogue_6_wooden_weather_2", cooldown=3
                    ),
                ]
            )
        elif key == "variation_3":
            result["outer_buffs"].append(
                _record(
                    "global_buff_normal",
                    key="rogue_6_wooden_weather_3",
                    ally_damage=0.03,
                    enemy_damage=0.005,
                )
            )
        elif key == "variation_7":
            result["outer_buffs"].append(
                _global(
                    "rogue_6_wooden_weather_7",
                    value=1,
                    atk=0.004,
                    max_hp=0.01,
                    atk_max=0.4,
                    max_hp_max=1,
                )
            )
        elif key == "variation_4":
            result["outer_buffs"].append(
                _record(
                    "char_ability_new",
                    key="rogue_6_wooden_weather_4",
                    **{
                        "rogue_6_wooden_weather_4[real].attack_speed": 30,
                        "rogue_6_wooden_weather_4[down].attack_speed": -50,
                    },
                )
            )
        elif key in ("variation_5", "variation_6", "variation_8", "variation_9"):
            # 当前关卡、入场源石锭及本场可用编队由用户明确给出。
            continue
        else:
            variations = ((catalog or {}).get("extensions") or {}).get(
                "exploration", {}
            ).get("variations") or {}
            var_row = variations.get(key) or {}
            var_name = var_row.get("outerName") or var_row.get("name") or key
            issues.append(f"乌托邦「{var_name}」：完整动态战斗机制尚未接入")


def _development(selected, grade, catalog, rogue, result, issues):
    data = catalog["extensions"]["exploration"]["common_development"]
    totals = {"atk": 0, "def": 0, "max_hp": 0}
    fields = {
        "display_bat_attack": "atk",
        "display_bat_def": "def",
        "display_bat_max_hp": "max_hp",
    }
    deploy = 0
    for key in selected:
        node = data["developments"][key]
        node_name = node.get("buffName") or key
        parents = node["frontNodeId"] or []
        # 固定版本 detailConst.needAllFrontNode=false，任一已解锁前置即可。
        if parents and not set(parents).intersection(selected):
            issues.append(f"生命游戏「{node_name}」：缺少已解锁的前置节点")
        gate = data["developmentsDifficultyNodeInfos"].get(key)
        if gate:
            if grade is None:
                issues.append(
                    f"生命游戏「{node_name}」：需要选择整体难度以判断启用门槛"
                )
            elif grade >= gate["enableGrade"]:
                base, upgraded = {
                    "rogue_6_difficulty_1": ("rogue_6_band_1", "rogue_6_band_2"),
                    "rogue_6_difficulty_2": ("rogue_6_band_4", "rogue_6_band_5"),
                    "rogue_6_difficulty_3": ("rogue_6_band_6", "rogue_6_band_7"),
                }[key]
                if rogue["squad"] and rogue["squad"]["id"] == base:
                    result["squad_upgrade"] = {"from": base, "to": upgraded}
            continue
        for display in node["buffDisplayInfo"] or []:
            kind, number = display["displayType"], display["displayNum"]
            if kind in fields:
                totals[fields[kind]] += number / 100
            elif kind == "display_bat_char_limit":
                deploy += number
    if any(totals.values()):
        result["outer_buffs"].append(_record("char_attribute_mul", **totals))
    if deploy:
        result["outer_buffs"].append(_record("level_char_limit_add", value=deploy))
