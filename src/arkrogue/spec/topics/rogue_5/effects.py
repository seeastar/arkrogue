"""Resolve Sui effects into original battle inputs with explicit provenance."""

from arkrogue.spec.battle_configuration import ConfigurationError, catalog_collection
from .. import shared, targets
from ..effects import (
    DevelopmentEffects,
    ZoneGrowth,
    _enemy_buff,
    _global,
    _record,
    _trap_buff,
    enemy_blackboard,
)
from .wrath import apply_wrath

RULE_SET = "rl05-2026-12-15-v2"
RATES = (0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 13, 15, 18, 21, 25)
GATES = {
    "rogue_5_difficulty_1": (1, 2),
    "rogue_5_difficulty_2": (5, 6),
    "rogue_5_difficulty_3": (13, 14),
}
REFERENCE = "https://prts.wiki/index.php?title=岁的界园志异&oldid=458419"
_ATTR_LABELS = {"atk": "攻击", "def": "防御", "max_hp": "生命"}
BUXI_RELIC_ID = "rogue_5_relic_final_10"
RESCUE_CAR_RELIC_ID = "rogue_5_relic_explore_4"
_BUXI_ZONE_BUFFS = (
    (3, "rogue_5_relic_final_7_a", -0.1, "第 3 层·云瓦亭"),
    (4, "rogue_5_relic_final_7_b", -0.1, "第 4 层·汝吾门"),
    (5, "rogue_5_relic_final_7_c", -0.1, "第 5 层·见字祠"),
    (6, "rogue_5_relic_final_7_d", -0.1, "第 6 层·始末陵"),
    (7, "rogue_5_relic_final_7_e", -0.1, "第 7 层·明灭顶"),
    (8, "rogue_5_relic_final_7_f", -0.5, "第 8 层·来去处"),
)
_META_LABELS = {
    "zone_type": "区域类型",
    "sp_zone_node_type": "残识节点类型",
    "fail_protect": "失败保护",
    "battle_fail_display": "失败结算展示",
    "extra_buffs": "通宝附加效果",
    "candle_holders": "伺烛客",
    "temporary_operators": "临时支援干员",
    "enemy_hp_ratios": "敌人初始生命比例",
}


def _format_attributes(attributes):
    parts = []
    for key, value in attributes.items():
        if not value:
            continue
        label = _ATTR_LABELS.get(key, key)
        pct = round(value * 100, 4)
        parts.append(f"{label} {pct:+g}%")
    return "、".join(parts)


def _extra_effect_labels(ext):
    copper_items = ext.get("copper_items") or {}
    gilds = ext.get("gild") or {}
    labels = {}
    for cid, row in (ext.get("copper") or {}).items():
        group_id = row.get("groupId") or cid
        copper_name = (copper_items.get(group_id) or {}).get("name")
        gild_id = row.get("gildTypeId")
        gild_name = (gilds.get(gild_id) or {}).get("name") if gild_id else None
        for buff_id in row.get("buffItemIdList") or ():
            if buff_id.startswith("rogue_5_gild_bat_"):
                if gild_name:
                    labels.setdefault(buff_id, f"品相·{gild_name}")
            elif copper_name:
                if gild_id is None:
                    labels[buff_id] = copper_name
                else:
                    labels.setdefault(buff_id, copper_name)
    return labels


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


def extra_effects(ext, options):
    result = []
    copper_seen = set()
    manual_seen = set()
    for item in options.get("copper", {}).get("active_effects", []):
        key = item["id"]
        if key in ext["copper"]:
            ids = ext["copper"][key]["buffItemIdList"]
        elif key.startswith(("rogue_5_copper_buff_", "rogue_5_gild_bat_")):
            ids = [key]
        else:
            raise ConfigurationError(f"未知通宝或品相 {key}")
        if not ids:
            raise ConfigurationError(f"{key} 没有可引用的战斗效果")
        layer = item.get("layer", 1)
        for identity in ids:
            if identity not in ext["extra_definitions"]:
                raise ConfigurationError(f"未找到附加效果 {identity}")
            copper_seen.add(identity)
            result.append(dict(id=identity, layer=layer))
    for item in options.get("extra_buffs", []):
        identity = item["id"]
        if identity not in ext["extra_definitions"]:
            raise ConfigurationError(f"未找到附加效果 {identity}")
        if identity in manual_seen or identity in copper_seen:
            raise ConfigurationError(f"重复应用 {identity}，请用实际层数指定")
        manual_seen.add(identity)
        result.append(dict(id=identity, layer=item.get("layer", 1)))
    return result


def growth(ext, exp, grade, squad, data, outer, log):
    tree = ext["common_development"]
    selected = set(exp.get("developments", []))
    bonuses = DevelopmentEffects()
    for key in sorted(selected):
        node = tree["developments"].get(key)
        if not node:
            raise ConfigurationError(f"未知古今学识节点 {key}")
        parents = set(node["frontNodeId"] or [])
        if parents and not (
            parents <= selected if ext["need_all_front"] else parents & selected
        ):
            raise ConfigurationError(f"古今学识 {key} 缺少前置节点")
        if key == "rogue_5_outbuff_57":
            outer.append(
                _global(
                    "periodic_damage[enemy]",
                    **{"selector.enemy": "enemy_2101_dyspll", "damage": 1},
                )
            )
            log(
                "古今学识《晓符篇》：便符每秒流失 1 点生命",
                origin="original_definition",
            )
            continue
        node_name = node.get("buffName") or key
        gate = tree["developmentsDifficultyNodeInfos"].get(key)
        if gate:
            if grade < gate["enableGrade"]:
                log(
                    f"古今学识「{node_name}」未达到难度门槛",
                    "不适用",
                    "original_definition",
                )
            elif squad and key in GATES:
                base, target = GATES[key]
                if squad["id"] == f"rogue_5_band_{base}":
                    squads_table = catalog_collection(data, "squads")
                    squad = shared._item(
                        dict(id=f"rogue_5_band_{target}", layer=squad["layer"]),
                        squads_table,
                        "squad",
                        squad=True,
                    )
                    log(
                        f"分队升级为「{_catalog_name(squads_table, squad['id'])}」",
                        origin="original_definition",
                    )
            continue
        for display in node["buffDisplayInfo"] or []:
            kind = display["displayType"]
            if not bonuses.add(display) and kind.startswith("display_bat_"):
                log(
                    f"古今学识「{node_name}」的部分效果未接入",
                    "未接入",
                    "original_definition",
                )
    outer.extend(bonuses.records())
    attr_text = _format_attributes(bonuses.attributes)
    if attr_text:
        log(f"古今学识属性增量：{attr_text}", origin="original_definition")
    if bonuses.limit:
        log(f"古今学识部署上限 +{bonuses.limit}", origin="original_definition")
    return squad


def difficulty(grade, visits, sky, outer, log):
    if grade >= 4 and not visits:
        raise ConfigurationError("缺少累计进入普通区域的次数")
    rate = RATES[grade]
    zone = ZoneGrowth.from_percent(rate, rate)
    try:
        total = zone.cumulative(visits or 0, base_hp=1.4 if grade >= 4 else 1)
    except OverflowError as error:
        raise ConfigurationError("累计区域倍率超出数值范围") from error

    traps = []
    if grade < 2:
        scale = (0.8, 0.9)[grade]
        outer.append(_enemy_buff("enemy_atk_down", atk=scale))
        traps.append(_trap_buff("enemy_atk_down", targets.LOW_GRADE_TRAPS, atk=scale))
        outer.append(_enemy_buff("enemy_max_hp_down", max_hp=scale))
        traps.append(
            _trap_buff("enemy_max_hp_down", targets.LOW_GRADE_TRAPS, max_hp=scale)
        )
        log(f"基础攻击与生命 ×{scale:g}")
    if grade < 7:
        outer.append(
            _enemy_buff(
                "rogue_5_enemy_sp_zone_attri_up",
                max_hp=0.5,
                atk=0.75,
                **{"def": 1},
                attack_speed=0,
            )
        )
        if sky:
            traps.append(
                _trap_buff("enemy_max_hp_down", targets.LOW_GRADE_TRAPS, max_hp=0.5)
            )
            traps.append(
                _trap_buff("enemy_atk_down", targets.LOW_GRADE_TRAPS, atk=0.75)
            )
            log("残识节点敌人与装置生命 ×0.5、攻击 ×0.75")
    if grade >= 4:
        outer.append(
            _enemy_buff(
                "enemy_max_hp_down",
                enemy="enemy_2101_dyspll|enemy_2121_dyspl2",
                max_hp=1.5,
            )
        )
        outer.append(
            _enemy_buff(
                "enemy_max_hp_down",
                max_hp=1.4,
                exclude=targets.BASE_HP_EXCLUSIONS,
            )
        )
        traps.append(_trap_buff("enemy_max_hp_down", targets.BASE_HP_TRAPS, max_hp=1.4))
        log("常规敌人生命 ×1.4，便符与受符生命 ×1.5")
    if grade >= 5:
        boss_res = 0.2 if grade >= 14 else 0.1
        outer.append(
            _enemy_buff(
                "enemy_damage_resistance[inf]",
                level="NORMAL|ELITE",
                damage_resistance=0.1,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        outer.append(
            _enemy_buff(
                "enemy_damage_resistance[inf]",
                level="BOSS",
                damage_resistance=boss_res,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        traps.append(
            _trap_buff(
                "enemy_damage_resistance[inf]",
                targets.BASE_HP_TRAPS,
                damage_resistance=0.1,
            )
        )
        log(f"普通与精英减伤 10%，领袖减伤 {int(boss_res * 100)}%")
    if grade >= 8:
        outer.append(
            _enemy_buff(
                "enemy_max_hp_down",
                level="ELITE|BOSS",
                max_hp=1.2,
                exclude=targets.BASE_HP_EXCLUSIONS,
            )
        )
        outer.append(
            _enemy_buff(
                "enemy_def_down",
                level="ELITE|BOSS",
                **{"def": 1.2},
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        log("精英与领袖生命、防御 ×1.2")
    if grade >= 9:
        outer.append(_record("level_char_limit_add", value=-1))
        log("可同时部署人数 −1")
    if grade >= 10:
        outer.append(
            enemy_blackboard("enemy_2121_dyspl2", "atk", 0.5, talent="Possess")
        )
        log("受符降低附着目标攻击参数设为 0.5")
    if grade >= 11:
        outer.append(
            _enemy_buff("enemy_atk_down", atk=1.2, exclude=targets.COMMON_EXCLUSIONS)
        )
        traps.append(_trap_buff("enemy_atk_down", targets.BASE_HP_TRAPS, atk=1.2))
        log("敌人与装置攻击 ×1.2")
    if grade >= 13:
        outer.append(
            _record(
                "char_attribute_mul",
                max_hp=0.5,
                **{"selector.profession": "trap", "selector.char": "trap_222_rgdysm"},
            )
        )
        outer.append(
            enemy_blackboard(
                "enemy_2118_dylbhm", "hp_ratio", 1.5, skill="ChangeYinYang"
            )
        )
        log("雕伥生命 +50%，易的屏障倍率设为 1.5")
    if grade >= 14:
        outer.append(
            _enemy_buff(
                "enemy_atk_down",
                enemy="enemy_2119_dyshhj|enemy_2119_dyshhj_2",
                atk=1.5,
            )
        )
        outer.append(
            enemy_blackboard(
                "enemy_2119_dyshhj|enemy_2119_dyshhj_2",
                "respawn_time",
                90,
                skill="Bombard",
            )
        )
        log("岁攻击 ×1.5，拍击退场再部署时间设为 90")
    if grade >= 15:
        outer.append(
            _record(
                "char_attribute_mul",
                max_hp=0.5,
                atk=0.5,
                **{"selector.profession": "trap", "selector.char": "trap_226_dychss"},
            )
        )
        for key, value in (
            ("range_radius", 0.8),
            ("is_hard_level", 1),
            ("ep_damage_ratio", 0.2),
        ):
            outer.append(
                enemy_blackboard("enemy_2121_dyspl2", key, value, talent="Possess")
            )
        log("瑕生命与攻击 +50%，受符启用高难度范围元素损伤")
    if grade >= 16:
        outer.append(
            _record(
                "enemy_attribute_add",
                attack_speed=20,
                **{"selector.enemy_exclude": targets.COMMON_EXCLUSIONS},
            )
        )
        traps.append(
            _record(
                "char_attribute_add",
                **{
                    "selector.profession": "trap",
                    "selector.char": targets.BASE_HP_TRAPS,
                    "attack_speed": 20,
                },
            )
        )
        outer.append(
            _enemy_buff("enemy_max_hp_down", enemy="enemy_2123_dyjsww", max_hp=2)
        )
        outer.append(_enemy_buff("enemy_atk_down", enemy="enemy_2124_dyjsfg", atk=2))
        outer.append(
            enemy_blackboard(
                "enemy_2123_dyjsww",
                "branch_id",
                "dyjsww_summon_hard",
                skill="SummonBranchEnemy",
            )
        )
        log("敌人与装置攻速 +20，后兽生命 ×2 并切换困难召唤分支，飞兽攻击 ×2")
    if grade >= 17:
        outer.append(
            _enemy_buff(
                "enemy_atk_down",
                level="BOSS",
                atk=1.2,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        outer.append(
            _enemy_buff(
                "enemy_atk_down",
                enemy="enemy_2130_dyswrd|enemy_2131_dyfire",
                atk=2,
            )
        )
        outer.append(
            enemy_blackboard("enemy_2126_dycyue", "cnt", 2, skill="SendPunchCard")
        )
        outer.append(
            enemy_blackboard("enemy_2127_dysuih", "cnt", 2, skill="SendFireCard")
        )
        log("领袖攻击 ×1.2，岁兽剑与火攻击 ×2，岁时联动牌数设为 2")
    if grade >= 18:
        outer.append(_record("level_hidden_group_enable", key="extra_enemy"))
        outer.append(
            enemy_blackboard("enemy_2126_dycyue", "prob", 1, talent="MasterBlcok")
        )
        log("启用高难额外隐藏波次，朔壳闪避概率设为 1")

    if rate and visits:
        for _ in range(visits):
            zone.append_visit(
                outer,
                traps,
                exclude_atk=targets.ZONE_ATK_EXCLUSIONS,
                exclude_hp=targets.ZONE_HP_EXCLUSIONS,
                trap_ids=targets.ZONE_TRAPS,
            )
        log(
            f"逐次区域强化 ×{zone.atk:g}（共 {visits} 次，累计 ×{total.atk:.10g}）",
            multiplier=total.atk,
        )
    outer.extend(traps)


def _zone_floor(zone_id):
    if not isinstance(zone_id, str) or zone_id.startswith("zone_sky_"):
        return None
    parts = zone_id.split("_")
    if len(parts) >= 2 and parts[0] == "zone" and parts[1].isdigit():
        return int(parts[1])
    return None


def _apply_buxi_zone_debuffs(relics, zone, sky, ext, extras, outer, log):
    held = {row.get("id") for row in (relics or ()) if isinstance(row, dict)}
    if BUXI_RELIC_ID not in held or sky:
        return
    floor = _zone_floor(zone)
    if floor is None or floor < 3:
        return
    existing_ids = {item["id"] for item in extras}
    extra_defs = ext.get("extra_definitions") or {}
    applied_pct = 0
    for min_floor, buff_id, delta, _ in _BUXI_ZONE_BUFFS:
        if floor < min_floor:
            break
        if buff_id in existing_ids:
            applied_pct += round(abs(delta) * 100)
            continue
        if buff_id in extra_defs:
            extras.append({"id": buff_id, "layer": 1})
            existing_ids.add(buff_id)
        else:
            outer.append(
                _global(
                    "rogue_5_character_in_candle_holder_common_buff",
                    max_hp=delta,
                    atk=delta,
                    node="BAT",
                )
            )
            outer.append(
                _global(
                    "rogue_5_host_in_candle_holder_common_buff",
                    max_hp=delta,
                    atk=delta,
                    node="BAT",
                    **{"selector.profession": "token"},
                )
            )
        applied_pct += round(abs(delta) * 100)
    if applied_pct:
        log(
            f"「不息」非残识逐层减益（第 {floor} 层）：伺烛客及召唤物攻击与生命合计 −{applied_pct}%",
            origin="original_definition",
            kind="buxi_debuff",
        )


def compile_effects(
    ext, options, operators, squad, data, changes, stage_id, *, relics=()
):
    exp = options.get("exploration") or {}
    grade = exp.get("grade", 0)
    zone = exp.get("zone_id")
    if zone and zone not in ext["zones"]:
        raise ConfigurationError(f"当前目录没有区域 {zone}")
    sky = bool(zone and zone.startswith("zone_sky_"))
    meta = dict(options.get("sky", {}))
    if sky and meta.get("sp_zone_node_type", "SKY") != "SKY":
        raise ConfigurationError("残识区域与所选节点不一致")
    if zone and not sky and meta.get("zone_type") == "SP":
        raise ConfigurationError("普通区域不能指定为特殊区域")
    if sky:
        meta.setdefault("zone_type", "SP")
        meta.setdefault("sp_zone_node_type", "SKY")
    if meta.get("sp_zone_node_type") == "SKY":
        if meta.setdefault("zone_type", "SP") != "SP" or (zone and not sky):
            raise ConfigurationError("残识节点与所选区域不一致")
        sky = True
    ratios = options.get("enemy_hp_ratios", [])
    if len(set(r["id"] for r in ratios)) != len(ratios):
        raise ConfigurationError("同一个敌人实例不能指定两次剩余生命")
    if ratios:
        meta["enemy_hp_ratios"] = ratios
    outer, runes, trace = [], [], []

    def log(
        rule, status="实验性", origin="prts_reconstruction", *, observed=None, **params
    ):
        if (
            observed
            and data["material_version"] == "26-12-04-09-50-50-85827892"
            and stage_id == "ro5_n_1_1"
            and not options.get("variant")
        ):
            status = "已实测"
            params["observation"] = observed
        trace.append(
            dict(
                rule=rule,
                origin=origin,
                verification=status,
                material_version=data["material_version"],
                source=REFERENCE
                if origin == "prts_reconstruction"
                else "roguelike_topic_table",
                **params,
            )
        )

    if stage_id.startswith(
        ("ro5_duel_", "ro5_fs_", "ro5_sv_", "ro5_dv_", "ro5_t_", "ro5_ev_")
    ):
        log(
            "特殊节点的历史状态和原版结算条件尚未完整接入",
            "未接入",
            "original_definition",
            kind="special_stage",
        )
    if zone and not sky and "zone_type" not in meta:
        meta["zone_type"] = "NORMAL"
    if meta:
        meta_labels = "、".join(_META_LABELS.get(key, key) for key in meta)
        log(f"原版入场字段：{meta_labels}", origin="original_definition")
    for change in changes:
        log(change, origin="original_definition")
    difficulty(grade, exp.get("normal_zone_visits"), sky, outer, log)
    squad = growth(ext, exp, grade, squad, data, outer, log)
    extras = extra_effects(ext, options)
    _apply_buxi_zone_debuffs(relics, zone, sky, ext, extras, outer, log)
    if extras:
        meta["extra_buffs"] = extras
        extra_labels = _extra_effect_labels(ext)
        for item in extras:
            bid = item["id"]
            if bid.startswith("rogue_5_relic_final_7_"):
                continue
            label = extra_labels.get(bid, bid)
            log(
                f"附加效果：{label} ×{item['layer']}",
                origin="original_definition",
                kind="extra_buff",
            )
    holders = options.get("candle", {}).get("holders", [])
    if holders:
        meta["candle_holders"] = shared.emergency_operator_targets(
            holders, operators, "candle.holders"
        )
        log(
            "伺烛客按干员编号和数量写入，重复干员的实例对应关系待验证",
            origin="original_definition",
        )
    groups = set()
    if options.get("wrath"):
        log(
            "岁时按已经确定的实际等级处理，不重新抽取或升阶",
            origin="original_definition",
        )
    for identity in options.get("wrath", []):
        row = ext["wrath"].get(identity)
        if not row or row["group"] in groups:
            raise ConfigurationError(f"岁时不存在或同组重复 {identity}")
        if any(k.startswith(identity + "_") for k in ext["wrath"]):
            raise ConfigurationError(
                "需指定岁时已确定的职业或目标", path="/topic/wrath"
            )
        groups.add(row["group"])
        if apply_wrath(row, outer, log):
            continue
        log(
            f"岁时 {row['name']} {row['levelName']} 尚未执行，{row['functionDesc']}",
            "未接入",
            "original_definition",
        )
    return (
        dict(
            schema="arkrogue-background-effects-v1",
            rule_set=RULE_SET,
            outer_buffs=outer,
            runes=runes,
            source_mode="reconstructed",
            provenance=trace,
        ),
        meta,
        squad,
    )
