"""Resolve Sarkaz (rogue_4) effects into original battle inputs with provenance."""

from arkrogue.spec.battle_configuration import ConfigurationError, catalog_collection
from .. import shared, targets
from ..effects import (
    CHAR_PROFESSIONS,
    DevelopmentEffects,
    ZoneGrowth,
    _enemy_buff,
    _global,
    _record,
    enemy_blackboard,
)
from .disasters import _disaster_group, apply_disaster
from .fragments import apply_fragment_buff

RULE_SET = "rl04-2026-12-29-v3"
RATES = (0, 0, 0, 0, 0, 1, 2, 3, 5, 6, 7, 8, 10, 13, 16, 20, 21, 22, 22)
GATES = {
    "rogue_4_difficulty_1": (1, 2),
    "rogue_4_difficulty_2": (4, 5),
    "rogue_4_difficulty_3": (6, 7),
}
REFERENCE = "https://prts.wiki/index.php?title=萨卡兹的无终奇语&oldid=457243"
_ATTR_LABELS = {"atk": "攻击", "def": "防御", "max_hp": "生命"}
_META_LABELS = {
    "fragment_carry_operator_indices": "负荷干员",
    "is_fragment_weight_limit": "思维负荷超载",
    "fragment_count": "持有构想数量",
    "has_inspiration": "本场使用了灵感",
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


def battle_relics(relics, entry, exploration, data):
    """Count owned secrets before selecting the relics active in this fight."""

    def is_secret(item):
        return any(f["key"] == "layer_portal_change_layer" for f in item["features"])

    def counts_secrets(item):
        return any(
            feature["key"] == "layer_relic_owned"
            and any(
                field["key"] == "sub_type" and field.get("valueStr") == "SECRET"
                for field in feature["blackboard"]
            )
            for feature in item["features"]
        )

    notices = []
    owned = sum(is_secret(item) for item in relics)
    zone = exploration.get("zone_id")
    if owned and not zone:
        raise ConfigurationError(
            "携带诡谲断章专属藏品时，请指定当前区域", path="/topic/exploration/zone_id"
        )
    portals = data["theme_inputs"].get("gameConst", {}).get("portalZones")
    if owned and not portals:
        raise ConfigurationError(
            "主题材料缺少诡谲断章区域列表，无法判断藏品是否生效",
            path="/topic/exploration/zone_id",
        )
    in_portal = zone in (portals or ())
    if owned:
        status = "本场生效" if in_portal else "本场不生效，仍计入论断层数"
        notices.append(f"持有 {owned} 件诡谲断章专属藏品，{status}")

    active = []
    indices = {}
    for index, item in enumerate(relics):
        if is_secret(item) and not in_portal:
            continue
        if counts_secrets(item):
            if not owned:
                name = _catalog_name(catalog_collection(data, "relics"), item["id"])
                notices.append(f"未持有断章专属藏品，「{name}」本场不生效")
                continue
            item = {**item, "layer": owned}
        indices[index] = len(active)
        active.append(item)
    for target in entry["random_targets"]:
        index = target["relic_index"]
        if index not in indices:
            raise ConfigurationError(
                "指定随机目标的藏品在当前区域不生效", path="/random_targets"
            )
        target["relic_index"] = indices[index]
    return active, notices


def growth(ext, exp, grade, squad, data, outer, log):
    tree = ext["common_development"]
    selected = set(exp.get("developments", []))
    bonuses = DevelopmentEffects()
    for key in sorted(selected):
        node = tree["developments"].get(key)
        if not node:
            raise ConfigurationError(f"未知历史重构节点 {key}")
        parents = set(node["frontNodeId"] or [])
        if parents and not (
            parents <= selected if ext["need_all_front"] else parents & selected
        ):
            raise ConfigurationError(f"历史重构 {key} 缺少前置节点")
        node_name = node.get("buffName") or key
        if (
            key == "rogue_4_outbuff_70"
            and squad
            and squad["id"]
            in {
                "rogue_4_band_14",
                "rogue_4_band_15",
            }
        ):
            squad = shared._item(
                dict(id="rogue_4_band_24", layer=squad["layer"]),
                catalog_collection(data, "squads"),
                "squad",
                squad=True,
            )
            log(
                f"历史重构「{node_name}」将魂灵护送分队升至二阶",
                origin="original_definition",
            )
        gate = tree["developmentsDifficultyNodeInfos"].get(key)
        if gate:
            if grade < gate["enableGrade"]:
                log(
                    f"历史重构「{node_name}」未达到难度门槛",
                    "不适用",
                    "original_definition",
                )
            elif squad and key in GATES:
                base, target = GATES[key]
                if squad["id"] == f"rogue_4_band_{base}":
                    squads_table = catalog_collection(data, "squads")
                    squad = shared._item(
                        dict(id=f"rogue_4_band_{target}", layer=squad["layer"]),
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
            if kind == "display_bat_conceive":
                log(
                    f"历史重构「{node_name}」仅探索生效，单场持有构想数量由玩家指定",
                    "不适用",
                    "original_definition",
                    kind="exploration_only",
                )
                continue
            if not bonuses.add(display) and kind.startswith("display_bat_"):
                log(
                    f"历史重构「{node_name}」的部分效果未接入",
                    "未接入",
                    "original_definition",
                )
    outer.extend(bonuses.records())
    attr_text = _format_attributes(bonuses.attributes)
    if attr_text:
        log(f"历史重构属性增量：{attr_text}", origin="original_definition")
    if bonuses.limit:
        log(f"历史重构部署上限 +{bonuses.limit}", origin="original_definition")
    return squad


def difficulty(grade, visits, outer, log, *, map_details=None):
    if grade >= 5 and not visits:
        raise ConfigurationError("缺少累计进入普通区域的次数")
    rate = RATES[grade]
    zone = ZoneGrowth.from_percent(rate, rate)
    try:
        total = zone.cumulative(visits or 0)
    except OverflowError as error:
        raise ConfigurationError("累计区域倍率超出数值范围") from error

    traps = []
    if grade >= 3:
        outer.append(
            _record(
                "char_attribute_mul",
                max_hp=0.2,
                **{"selector.profession": "trap", "selector.char": "trap_760_skztzs"},
            )
        )
        outer.append(
            _record(
                "enemy_attribute_mul",
                max_hp=0.2,
                **{"selector.enemy": "enemy_2073_skzrck"},
            )
        )
        log("年代之刺与饮泣之刺生命 +20%")
    if grade >= 4:
        outer.append(
            _enemy_buff(
                "enemy_max_hp_down",
                level="ELITE|BOSS",
                max_hp=1.2,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        log("精英及领袖生命 ×1.2")
    if grade >= 7:
        outer.append(
            _enemy_buff(
                "enemy_atk_down",
                level="ELITE|BOSS",
                atk=1.1,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        log("精英及领袖攻击 ×1.1")
    if grade >= 9:
        outer.append(
            _global(
                "ally_damage_scale[ep_dark]",
                damage_scale=1.3,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
        log("我方单位受到的凋亡损伤提升 30%")
    if grade >= 10:
        outer.append(_record("level_char_limit_add", value=-1))
        outer.append(
            _enemy_buff(
                "enemy_damage_resistance[inf]",
                level="ELITE|BOSS",
                damage_resistance=0.1,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        log("可同时部署人数 −1，精英及领袖物理与法术伤害降低 10%")
    if grade >= 14:
        outer.append(
            _global(
                "rogue_4_difficulty_buff_11",
                damage_resistance=0.5,
            )
        )
        log("处于年代印痕中的敌人物理与法术伤害降低 50%")
    references = (map_details or {}).get("enemy_references")
    enemies = {ref["id"] for ref in references} if references is not None else None
    if grade >= 13 and enemies is None:
        log(
            "缺少地图敌人清单，无法核对圣卫坚盾强化分支",
            "未接入",
            "reference_reconstruction",
            kind="boss_grade",
        )
    if grade >= 13 and enemies is not None and "enemy_2082_skzdd" in enemies:
        branches = ((map_details or {}).get("geometry") or {}).get("branches") or {}
        if "spawn_skzddd_hard" in branches:
            outer.append(
                enemy_blackboard(
                    "enemy_2082_skzdd",
                    "branch_id",
                    "spawn_skzddd_hard",
                    skill="SpawnToken_S2",
                )
            )
            log(
                "博卓卡斯替的圣卫坚盾使用强化分支",
                origin="reference_reconstruction",
                kind="boss_grade",
                enemy_id="enemy_2082_skzdd",
            )
        else:
            log(
                "地图缺少圣卫坚盾强化分支，本场未切换",
                "未接入",
                "reference_reconstruction",
                kind="boss_grade",
                enemy_id="enemy_2082_skzdd",
            )
    for threshold, enemy, name, multiplier in (
        (14, "enemy_2081_skztxs", "特雷西斯", 1.5),
        (15, "enemy_2083_skzhg", "“放逐的黑棺”", 2.0),
    ):
        if grade >= threshold and (enemies is None or enemy in enemies):
            outer.append(
                _enemy_buff("enemy_max_hp_down", enemy=enemy, max_hp=multiplier)
            )
            log(
                f"{name}最大生命值 ×{multiplier:g}",
                origin="reference_reconstruction",
                kind="boss_grade",
                enemy_id=enemy,
            )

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


def _apply_weight_overload(grade, outer, log):
    if grade < 5:
        log("思维负荷超载（轻松档）：无战斗内属性惩罚", "不适用", "original_definition")
        return
    cost = 2 if grade <= 10 else 3
    outer.append(
        _record(
            "char_attribute_add",
            cost=cost,
            **{"selector.profession": CHAR_PROFESSIONS},
        )
    )
    if grade >= 18:
        outer.append(
            _record(
                "char_attribute_mul",
                atk=-0.2,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
        outer.append(
            _global(
                "rogue_4_modify_sp_recover[final_scale]",
                sp_recovery_per_sec=-0.2,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
        log(
            "思维负荷超载（崩溃档）：部署费用 +3，攻击力 −20%，技力自然回复速度 −20%",
            origin="original_definition",
        )
    else:
        tier = "标准档" if grade <= 10 else "沉重档"
        log(
            f"思维负荷超载（{tier}）：所有单位部署费用 +{cost}",
            origin="original_definition",
        )


def check_carrier_count(ext, carriers, path):
    if not carriers:
        return
    limit = (ext.get("fragment_consts") or {}).get("charWeightSlot")
    if type(limit) is not int or limit < 0:
        raise ConfigurationError(
            "材料缺少有效的负荷槽位上限，请重新生成主题目录", path=path
        )
    if len(carriers) > limit:
        raise ConfigurationError(
            f"当前已选 {len(carriers)} 名负荷干员，最多 {limit} 名，请取消 {len(carriers) - limit} 名",
            path=path,
        )


def _resolve_carrier_indices(carry_operators, operators):
    slots_by_id = {}
    for idx, op in enumerate(operators):
        slots_by_id.setdefault(op["base_id"], []).append(idx)
    used_counts = {}
    indices = []
    for index, key in enumerate(carry_operators):
        slots = slots_by_id.get(key)
        if not slots:
            raise ConfigurationError(
                f"fragment.carry_operators[{index}] 绑定的干员不在本场出战编队：{key!r}"
            )
        pos = used_counts.get(key, 0)
        if pos >= len(slots):
            raise ConfigurationError(
                f"fragment.carry_operators 重复绑定同一干员：{key}"
            )
        used_counts[key] = pos + 1
        indices.append(slots[pos])
    return sorted(set(indices))


def compile_effects(
    ext,
    options,
    operators,
    squad,
    data,
    changes,
    stage_id,
    *,
    map_details=None,
    portal_notices=(),
):
    exp = options.get("exploration") or {}
    grade = exp.get("grade", 0)
    zone = exp.get("zone_id")
    if zone and zone not in ext["zones"]:
        raise ConfigurationError(f"当前目录没有区域 {zone}")

    meta = {}
    fragment = options.get("fragment") or {}
    carry_operators = fragment.get("carry_operators") or []
    check_carrier_count(ext, carry_operators, "/topic/fragment/carry_operators")
    if carry_operators:
        meta["fragment_carry_operator_indices"] = _resolve_carrier_indices(
            carry_operators, operators
        )
    if "is_weight_limit" in fragment:
        meta["is_fragment_weight_limit"] = bool(fragment["is_weight_limit"])
    if "count" in fragment:
        meta["fragment_count"] = int(fragment["count"])
    if "has_inspiration" in fragment:
        meta["has_inspiration"] = bool(fragment["has_inspiration"])

    ratios = options.get("enemy_hp_ratios", [])
    if len(set(r["id"] for r in ratios)) != len(ratios):
        raise ConfigurationError("同一个敌人实例不能指定两次剩余生命")
    if ratios:
        meta["enemy_hp_ratios"] = ratios

    outer, runes, trace = [], [], []

    def log(rule, status="实验性", origin="prts_reconstruction", **params):
        trace.append(
            dict(
                rule=rule,
                origin=origin,
                verification=status,
                material_version=data["material_version"],
                source={
                    "prts_reconstruction": REFERENCE,
                    "reference_reconstruction": "local_battle.dll@889280c5",
                }.get(origin, "roguelike_topic_table"),
                **params,
            )
        )

    selection = data.get("stage_selection", {})
    category = selection.get("entries", {}).get(stage_id, {}).get("category")
    if category in {"t", "duel", "ev"}:
        label = selection["categories"][category]
        log(
            f"{label}仅模拟本场作战，特殊入场条件和终局判定尚未逐关验证",
            "未接入",
            "original_definition",
            kind="special_stage",
        )
    if meta:
        meta_labels = "、".join(_META_LABELS.get(key, key) for key in meta)
        log(f"原版入场字段：{meta_labels}", origin="original_definition")
    for change in changes:
        log(change, origin="original_definition")
    for notice in portal_notices:
        log(notice, origin="original_definition", kind="portal_relics")

    difficulty(
        grade, exp.get("normal_zone_visits"), outer, log, map_details=map_details
    )
    if meta.get("is_fragment_weight_limit"):
        _apply_weight_overload(grade, outer, log)
    squad = growth(ext, exp, grade, squad, data, outer, log)

    disaster_table = ext.get("disasters") or {}
    seen_groups = set()
    for identity in options.get("disasters") or []:
        row = disaster_table.get(identity)
        if not row:
            raise ConfigurationError(f"未知年代 {identity}", path="/topic/disasters")
        group = _disaster_group(identity)
        if group in seen_groups:
            raise ConfigurationError(
                f"同一年代组不能重复选择：{identity}", path="/topic/disasters"
            )
        seen_groups.add(group)
        if not apply_disaster(row, outer, log, map_details=map_details):
            log(
                f"年代 {row.get('name') or identity} 尚未执行",
                "未接入",
                "original_definition",
            )

    fragment_table = ext.get("fragment_buffs") or {}
    for identity in fragment.get("active_buffs") or []:
        row = fragment_table.get(identity)
        if not row or not row.get("is_consumable"):
            raise ConfigurationError(
                f"未知构想消耗效果 {identity}", path="/topic/fragment/active_buffs"
            )
        if not apply_fragment_buff(row, outer, log, map_details=map_details):
            log(
                f"构想消耗 {row.get('name') or identity} 尚未执行",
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
