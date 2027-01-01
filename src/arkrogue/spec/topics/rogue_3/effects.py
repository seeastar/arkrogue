"""银凇难度、成长节点和战斗状态。"""

from arkrogue.spec.battle_configuration import ConfigurationError, catalog_collection
from .. import shared, targets
from ..effects import (
    CHAR_PROFESSIONS,
    DevelopmentEffects,
    ZoneGrowth,
    _enemy_buff,
    _global,
    _record,
    _trap_buff,
)

RATES = (0, 0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16)
GATES = {
    "rogue_3_difficulty_1": "display_bat_max_hp",
    "rogue_3_difficulty_2": "display_bat_attack",
    "rogue_3_difficulty_3": "display_bat_def",
}
TEMP_EFFECT = "node_effect_R_E4_b"
PROFESSIONS = {"selector.profession": CHAR_PROFESSIONS}


TOTEM_NAMES = {
    "node_effect_R_E1_a": "攻击速度 +50",
    "node_effect_R_E1_b": "斗志昂扬无人机",
    "node_effect_R_E2_a": "生命上限 +50%",
    "node_effect_R_E2_b": "友方盾卫",
    "node_effect_R_E4_a": "再部署时间 -30%",
    TEMP_EFFECT: "精英干员临时加入编队",
    "node_effect_B_E1_a": "全面勘察（仅探索）",
    "node_effect_B_E2_c": "每点护盾增加 5% 生命上限",
}


def _catalog_name(collection, key):
    return (collection.get(key) or {}).get("name") or key


def resolve_relics(relics, ext, grade, data):
    difficulty = ext["difficulties"].get(f"2:{grade}")
    if not difficulty or not difficulty["definition"]:
        raise ConfigurationError("当前材料缺少所选难度")
    choices = difficulty["relic_choices_by_table_equivalent_grade"]
    mapping = {
        item["relicId"]: choices[group]
        for group, row in ext["relic_groups"].items()
        for item in row["relicData"]
    }
    relics_table = catalog_collection(data, "relics")
    changed = []
    result = []
    origin_by_target = {}
    for item in relics:
        key = item["id"]
        target = mapping.get(key) or key
        if target != key:
            changed.append(
                f"难度藏品「{_catalog_name(relics_table, key)}」→「{_catalog_name(relics_table, target)}」"
            )
            item = shared._item(
                dict(id=target, layer=item["layer"]),
                relics_table,
                "roguelike.relics",
            )
        if target in origin_by_target and origin_by_target[target] != key:
            origin_key = origin_by_target[target]
            origin_name = _catalog_name(relics_table, origin_key)
            key_name = _catalog_name(relics_table, key)
            target_name = _catalog_name(relics_table, target)
            if origin_key == target:
                message = f"当前难度 {grade} 下，藏品「{key_name}」会换算为已携带的「{target_name}」，请只保留其一"
            elif key == target:
                message = f"当前难度 {grade} 下，已携带的「{origin_name}」会换算为「{target_name}」，请只保留其一"
            else:
                message = f"当前难度 {grade} 下，藏品「{origin_name}」与「{key_name}」均换算为「{target_name}」，请只保留其一"
            raise ConfigurationError(message, path="/relics")
        origin_by_target.setdefault(target, key)
        result.append(item)
    return result, changed


def difficulty(grade, visits):
    if grade < 4:
        return []
    if grade >= 5 and not visits:
        raise ConfigurationError(
            "请填写累计进入普通区域的次数", path="/topic/exploration/normal_zone_visits"
        )
    rate = RATES[grade]
    attack = 1 + sum(
        delta
        for threshold, delta in [(5, 0.05), (10, 0.1), (15, 0.1)]
        if grade >= threshold
    )
    hp = 1 + sum(
        delta
        for threshold, delta in [(5, 0.05), (14, 0.05), (15, 0.1)]
        if grade >= threshold
    )
    defense = 1 + sum(
        delta
        for threshold, delta in [(7, 0.1), (14, 0.05), (15, 0.1)]
        if grade >= threshold
    )
    try:
        growth = ZoneGrowth.from_percent(rate, rate).cumulative(
            visits or 0, base_atk=attack + 0.1, base_hp=hp
        )
    except OverflowError as error:
        raise ConfigurationError("累计区域倍率超出范围") from error
    result = []
    for level, bonus in (("ELITE", 0.1), ("NORMAL|BOSS", 0)):
        if attack + bonus > 1:
            result.append(
                _enemy_buff(
                    "enemy_atk_down",
                    level=level,
                    atk=(attack + bonus) * growth.atk,
                    exclude=targets.ZONE_ATK_EXCLUSIONS,
                )
            )
    if grade >= 5:
        result.append(
            _enemy_buff(
                "enemy_max_hp_down",
                max_hp=hp * growth.max_hp,
                exclude=targets.ZONE_HP_EXCLUSIONS,
            )
        )
    if grade >= 7:
        result.append(
            _enemy_buff(
                "enemy_def_down", **{"def": defense}, exclude=targets.COMMON_EXCLUSIONS
            )
        )
    if grade >= 8:
        for level, extra in (
            ("NORMAL", 0),
            ("ELITE", int(grade >= 13)),
            ("BOSS", int(grade >= 11) + int(grade >= 13)),
        ):
            result.append(
                _enemy_buff(
                    "enemy_damage_resistance[inf]",
                    level=level,
                    damage_resistance=0.05 * (1 + extra),
                    exclude=targets.COMMON_EXCLUSIONS,
                )
            )
    if grade >= 9:
        result.append(_record("level_char_limit_add", value=-1))
    if rate:
        # 装置只取区域倍率，不叠加敌人专属的难度条件。
        result.extend(
            [
                _trap_buff("enemy_atk_down", targets.ZONE_TRAPS, atk=growth.atk),
                _trap_buff(
                    "enemy_max_hp_down", targets.ZONE_TRAPS, max_hp=growth.max_hp
                ),
            ]
        )
    return result


def fog(count, speed):
    return _global(
        "rogue_3_blackfog[random_tile]",
        cnt=count,
        attack_speed=speed,
        **{"rogue_3_blackfog[enemy].attack_speed": 0},
    )


def chaos_buffs(key):
    deep = key.endswith("_a")
    family = key.removesuffix("_a")
    if family == "rogue_3_chaos_2":
        return [fog(8, -75) if deep else fog(4, -50)]
    if family == "rogue_3_chaos_3":
        tag = {"selector.tag": "collapsal"}
        scale = 1.2 if deep else 1.15
        buffs = [
            _global("enemy_max_hp_down", max_hp=scale, **tag),
            _global("enemy_move_speed_down", move_speed=scale, **tag),
        ]
        if deep:
            buffs.append(_global("enemy_attack_speed_down", attack_speed=20, **tag))
        return buffs
    if family == "rogue_3_chaos_4":
        return [
            _global("rogue_3_probdoubleenemyhp", prob=0.1 if deep else 0.05, max_hp=1)
        ]
    if family == "rogue_3_chaos_6":
        return [
            _record("level_cost_increase_time_mul", scale=1 / (0.6 if deep else 0.8))
        ]
    if family == "rogue_3_chaos_7":
        return [_global("deploy_damage[once]", hp_ratio=0.6 if deep else 0.3)]
    if family == "rogue_3_chaos_9":
        buffs = [
            _record("misc_rogue_message_list", rogue_3_hide_ui_lifepoint=1),
            _global("rogue_3_hideenemyhud"),
        ]
        if deep:
            buffs.append(_global("enemy_max_hp_down", max_hp=1.1))
        return buffs
    if family == "rogue_3_chaos_10":
        buffs = [
            _record("char_ability_new", key="emptyeffect", effect="common_spine_hide")
        ]
        if deep:
            buffs.append(_record("char_attribute_add", cost=1, **PROFESSIONS))
        return buffs
    return []


def variation_buffs(key):
    return {
        "variation_1": [
            _record("char_attribute_mul", max_hp=0.3, atk=0.3),
            fog(12, -50),
        ],
        "variation_2": [
            _record("char_attribute_mul", atk=-0.4),
            _global(
                "damage_scale[type]",
                range_radius=1.99999988,
                damage_resistance=-1,
                physical=1,
                magical=1,
                pure=1,
                **{"selector.side": "enemy"},
            ),
        ],
        "variation_3": [
            _record("level_char_limit_add", value=-4),
            _record("char_attribute_mul", respawn_time=-0.8, **PROFESSIONS),
        ],
        "variation_4": [
            _record("char_skill_cost_mul", scale=0.7, **PROFESSIONS),
            _record("char_ability_new", key="AutoSkillTrigger", **PROFESSIONS),
        ],
        "variation_5": [
            _global("enemy_move_speed_down", move_speed=0.5),
            _global("enemy_lighter", mass_level=1),
            _record("enemy_attribute_add", magic_resistance=30, **{"def": 800}),
        ],
        "variation_6": [
            _global("extra_life_point_on_exit", value=1, **{"selector.side": "enemy"})
        ],
    }.get(key, [])


def growth(ext, selected, grade, override):
    totals = DevelopmentEffects()
    unlocked = set(selected)
    for key in selected:
        node = ext["developments"].get(key)
        if not node:
            raise ConfigurationError(
                f"未知成长节点 {key}", path="/topic/exploration/developments"
            )
        parents = set(node["frontNodeId"] or [])
        if parents and not (
            parents <= unlocked
            if ext["need_all_front"]
            else parents.intersection(unlocked)
        ):
            raise ConfigurationError(
                f"成长节点 {key} 缺少前置节点", path="/topic/exploration/developments"
            )
        for display in node["buffDisplayInfo"] or []:
            totals.add(display)
        if key in GATES and grade >= ext["gates"][key]["enableGrade"]:
            totals.add(dict(displayType=GATES[key], displayNum=3))
    if override:
        fields = dict(
            attack_percent="display_bat_attack",
            defense_percent="display_bat_def",
            hp_percent="display_bat_max_hp",
            deployment_slots="display_bat_char_limit",
        )
        totals.override({fields[k]: v for k, v in override.items()})
    return list(totals.records())


def compile_effects(ext, options, data, changes):
    exp = options["exploration"]
    grade = exp.get("grade", 0)
    visits = exp.get("normal_zone_visits")
    outer = difficulty(grade, visits)
    trace = []

    def log(rule, source="roguelike_topic_table", active=True):
        trace.append(
            dict(
                rule=rule,
                origin="original_definition"
                if source == "roguelike_topic_table"
                else "reference_reconstruction",
                source=source,
                verification="实验性" if active else "不适用",
                material_version=data["material_version"],
            )
        )

    log(
        f"挑战自然 {grade}，区域强化每次 {RATES[grade]}%，普通区域 {visits or 0} 次",
        "PRTS oldid=457242",
    )
    for change in changes:
        log(change)
    bonuses = growth(
        ext, exp.get("developments", []), grade, options.get("development_override")
    )
    outer.extend(bonuses)
    if bonuses:
        log("成长节点属性与部署上限")
    if options.get("development_override"):
        log("手动指定成长加成", "/topic/development_override")
        trace[-1].update(
            origin="manual_override", parameters=options["development_override"]
        )
    for key in exp.get("developments", []):
        gate = ext["gates"].get(key)
        if gate:
            name = ext["developments"][key]["buffName"]
            enabled = grade >= gate["enableGrade"]
            log(f"{name}（难度 {gate['enableGrade']} 起）", active=enabled)
    families = set()
    for field in ("chaos", "variations", "totem_effects"):
        for key in options.get(field, []):
            if key not in ext[field]:
                raise ConfigurationError(f"未知银凇效果 {key}", path="/topic/" + field)
            row = ext[field][key]
            if field == "chaos":
                family = row.get("prevChaosId") or key
                if family in families:
                    raise ConfigurationError(
                        "同源坍缩范式只能选择一个阶段", path="/topic/chaos"
                    )
                families.add(family)
                buffs = chaos_buffs(key)
                label = row["name"]
            elif field == "variations":
                buffs = variation_buffs(key)
                label = row["desc"]
            else:
                buffs = [
                    b
                    for b in row
                    if key != "node_effect_B_E1_a"
                    and b["key"]
                    in {
                        "char_attribute_add",
                        "char_attribute_mul",
                        "level_hidden_group_enable",
                    }
                ]
                label = TOTEM_NAMES.get(key, key)
            outer.extend(buffs)
            log(
                label,
                "roguelike_topic_table"
                if field == "totem_effects"
                else "local_battle.dll@5f284cb7",
                bool(buffs) or key == TEMP_EFFECT,
            )
    return dict(
        schema="arkrogue-background-effects-v1",
        rule_set="rl03-v2",
        outer_buffs=outer,
        runes=[],
        source_mode="reconstructed",
        provenance=trace,
    )
