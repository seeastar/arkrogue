"""傀影与猩红孤钻难度、成长节点、幻觉、幻觉融合与猩红剧目规则。"""

from arkrogue.spec.battle_configuration import ConfigurationError
from .. import targets
from ..effects import (
    CHAR_PROFESSIONS,
    DevelopmentEffects,
    _enemy_buff,
    _global,
    _record,
)

CASUAL_RELIC_ID = "rogue_1_relic_a01"
TEMP_OPERATOR_CAPSULE_ID = "rogue_1_capsule_7"
ELITE_ONLY_FUSIONS = frozenset({"variation_17"})
NODE_PATH = "/topic/exploration/developments"

OVERRIDES = {
    "attack_percent": "display_bat_attack",
    "defense_percent": "display_bat_def",
    "hp_percent": "display_bat_max_hp",
    "deployment_slots": "display_bat_char_limit",
}

RECONSTRUCTED_VARIATIONS = frozenset(
    {
        "variation_6",
        "variation_7",
        "variation_8",
        "variation_9",
        "variation_10",
        "variation_12",
    }
)
RECONSTRUCTED_FUSIONS = frozenset(
    {
        "variation_14",
        "variation_16",
        "variation_17",
        "variation_20",
    }
)
RECONSTRUCTED_CAPSULES = frozenset(
    {
        "rogue_1_capsule_1",
        "rogue_1_capsule_6",
        "rogue_1_capsule_7",
        "rogue_1_capsule_8",
        "rogue_1_capsule_15",
        "rogue_1_capsule_19",
        "rogue_1_capsule_20",
        "rogue_1_capsule_21",
    }
)


def development_effects(exploration, selected, overrides=None, *, source="rl01"):
    nodes = exploration["developments"]
    if not isinstance(selected, list) or not all(isinstance(k, str) for k in selected):
        raise ConfigurationError("成长节点必须是编号列表", path=NODE_PATH)
    unlocked = set(selected)
    if len(unlocked) != len(selected):
        raise ConfigurationError("成长节点不能重复", path=NODE_PATH)
    bonuses = DevelopmentEffects()
    settled = []
    unresolved = []
    for key in sorted(unlocked):
        if key not in nodes:
            raise ConfigurationError(f"未知成长节点：{key}", path=NODE_PATH)
        node = nodes[key]
        parents = set(node["frontNodeId"] or [])
        if parents and not (
            parents <= unlocked if exploration["need_all_front"] else parents & unlocked
        ):
            raise ConfigurationError(f"成长节点 {key} 缺少前置节点", path=NODE_PATH)
        if not node["buffDisplayInfo"]:
            unresolved.append(key)
        for display in node["buffDisplayInfo"] or []:
            if bonuses.add(display):
                continue
            kind = display["displayType"]
            if kind not in {
                "display_gold",
                "display_hp",
                "display_temp_hp",
                "display_exp",
                "display_squad_capacity",
                "display_grow_point",
            }:
                raise ConfigurationError(
                    f"成长节点 {key} 的 {kind} 尚未接入", path=NODE_PATH
                )
            settled.append({"node": key, "type": kind})
    automatic = list(bonuses.records())
    if overrides is not None:
        if not isinstance(overrides, dict) or any(
            key not in OVERRIDES
            or type(value) is not int
            or not 0 <= value <= 2147483647
            for key, value in overrides.items()
        ):
            raise ConfigurationError(
                "成长加成覆盖值须为非负整数", path="/topic/development_override"
            )
        bonuses.override({OVERRIDES[key]: value for key, value in overrides.items()})
    result = {
        "schema": "arkrogue-background-effects-v1",
        "rule_set": f"{source}-development-v1",
        "source_mode": "reconstructed",
        "outer_buffs": list(bonuses.records()),
        "runes": [],
        "provenance": [
            {
                "origin": "original_table_description_reconstruction",
                "source": f"roguelike_topic_table.customizeData.{source}.developments",
                "parameters": {"developments": sorted(unlocked), "excluded": settled},
                "note": "只汇总战斗属性和部署上限。探索收益不重放，生命、护盾和源石锭按已结算入场值填写。",
            }
        ],
    }
    if unresolved:
        result["provenance"][0]["parameters"]["unresolved"] = unresolved
    if overrides:
        result["provenance"].append(
            {
                "origin": "manual_override",
                "source": "/topic/development_override",
                "parameters": {"automatic": automatic, "override": dict(overrides)},
                "note": "指定字段替换成长节点合计值，其他字段沿用原表重建结果。",
            }
        )
    return result


def difficulty(mode, grade, stage, outer, log, *, has_casual_relic=False):
    if mode == "casual":
        if has_casual_relic:
            log(
                "古堡观光：静音小队已由藏品 rogue_1_relic_a01 提供，跳过重复叠加",
                "roguelike_topic_table",
            )
            return
        outer.append(
            _record("char_attribute_mul", atk=0.35, max_hp=0.45, **{"def": 0.35})
        )
        log(
            "古堡观光：静音小队（所有我方单位攻击/防御 +35%，生命 +45%）",
            "roguelike_topic_table",
        )
        return

    if grade == 0:
        log("正式调查 0（无额外惩罚）", "roguelike_topic_table")
        return

    if grade >= 1:
        log("古堡中会出现幻觉（仅探索，单场请在幻觉中手选）", active=False)
    if grade >= 2:
        log("可能同时出现 2 种幻觉（仅探索）", active=False)
    if grade >= 3:
        log("初始随机获得剧作家手稿与正面藏品（仅探索）", active=False)
    if grade >= 4:
        log("初始改为随机获得负面与正面藏品（仅探索）", active=False)

    if grade >= 5:
        outer.append(
            _enemy_buff(
                "enemy_max_hp_down",
                level="ELITE|BOSS",
                max_hp=1.2,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        log("所有精英和领袖敌人的生命值 +20%", "roguelike_topic_table")

    if grade >= 6:
        log("古堡中会上演猩红剧目（仅探索，单场请在猩红剧目中手选）", active=False)
    if grade >= 7:
        log("进入【故土残躯】时随机获得剧作家手稿（仅探索）", active=False)
    if grade >= 8:
        log("古堡中出现新的幻觉且双幻觉概率提升（仅探索）", active=False)
    if grade >= 9:
        log("【噩梦之始】及后续区域招募 6 星干员希望消耗 +1（仅探索）", active=False)

    if grade >= 10:
        node_type = stage.get("node_type") if isinstance(stage, dict) else None
        if node_type in (2, 4):
            # 原表机制物品 rogue_1_lv10_f 定义 atk=1.2 / max_hp=1.2（+20%），
            # 而 difficulties[10].ruleDesc 文本写 +15%；按原表机制物品重建并显式记录差异。
            outer.append(
                _enemy_buff(
                    "enemy_atk_down",
                    atk=1.2,
                    exclude=targets.COMMON_EXCLUSIONS,
                )
            )
            outer.append(
                _enemy_buff(
                    "enemy_max_hp_down",
                    max_hp=1.2,
                    exclude=targets.COMMON_EXCLUSIONS,
                )
            )
            log(
                "紧急作战和险路恶敌中敌人攻击力与生命 +20%（按原表机制物品 rogue_1_lv10_f 重建；难度文本为 +15%）",
                "roguelike_topic_table.relics.rogue_1_lv10_f",
            )
        else:
            log(
                "紧急作战和险路恶敌中敌人攻击力与生命强化（当前非紧急/首领节点，不触发）",
                "roguelike_topic_table.relics.rogue_1_lv10_f",
                active=False,
            )

    if grade >= 11:
        log("特定幻觉组合触发幻觉融合（仅探索，单场请在幻觉融合中手选）", active=False)
    if grade >= 12:
        node_type = stage.get("node_type") if isinstance(stage, dict) else None
        if node_type == 4:
            outer.append(_record("level_hidden_group_enable", key="reforge"))
            log(
                "结局战斗的难度提升（启用隐藏波次组 reforge）",
                "roguelike_topic_table",
            )
        else:
            log(
                "结局战斗的难度提升（当前非首领/结局节点，不触发）",
                "roguelike_topic_table",
                active=False,
            )
    if grade >= 13:
        log("初始改为随机获得重铸负面藏品与正面藏品（仅探索）", active=False)

    if grade >= 14:
        outer.append(
            _global(
                "rogue_2_enroll_3_difficulty_18",
                duration=20,
                atk=0.3,
                damage_resistance=0.5,
                **{"selector.side": "ENEMY", "selector.enemy_level_type": "ELITE|BOSS"},
            )
        )
        log(
            "所有精英和领袖单位登场后 20 秒内受到物理和法术伤害 −50%，攻击力 +30%",
            "buff_template_data:rogue_2_enroll_3_difficulty_18",
        )

    if grade >= 15:
        log(
            "进入【血月长廊】时随机获得负面藏品与特殊正面藏品（仅探索）",
            active=False,
        )


def variation_buffs(key):
    return {
        "variation_6": [_record("level_life_point_modify_scale", value=2)],
        "variation_7": [
            _global("enemy_atk_down", atk=1.1),
            _global("enemy_def_down", **{"def": 1.1}),
            _global("enemy_max_hp_down", max_hp=1.1),
        ],
        "variation_8": [
            _record("char_attribute_mul", atk=0.5),
            _record("char_attribute_add", attack_speed=50),
            _global(
                "enemy_atk_down",
                atk=1.5,
                **{"selector.boss_option": "not_boss"},
            ),
            _global(
                "enemy_attack_speed_down",
                attack_speed=50,
                **{"selector.boss_option": "not_boss"},
            ),
            _global(
                "rogue_1_encore_damage_pure",
                value=50,
                interval=1,
                **{"selector.side": "ally"},
            ),
            _global(
                "rogue_1_encore_damage_pure",
                value=100,
                interval=1,
                **{"selector.side": "enemy"},
            ),
        ],
        "variation_9": [_record("level_char_limit_add", value=-1)],
        "variation_10": [
            _global("enemy_move_speed_down", move_speed=2),
            _record("level_life_point_add", value=5),
        ],
        "variation_12": [
            _record(
                "global_buff_stack",
                key="modify_sp[born]",
                sp=15,
                **{"selector.profession": CHAR_PROFESSIONS},
            ),
            _global(
                "rogue_4_modify_sp_recover[final_scale]",
                sp_recovery_per_sec=-0.8,
                **{"selector.profession": CHAR_PROFESSIONS},
            ),
            _record(
                "char_skill_cost_mul",
                scale=0.3,
                **{"selector.profession": CHAR_PROFESSIONS},
            ),
        ],
    }.get(key)


def fusion_buffs(key):
    return {
        "variation_14": [
            _global(
                "rogue_1_encore_atk_up_by_time",
                interval=1,
                trig_cnt=50,
                atk=0.01,
                max_stack_cnt=50,
            )
        ],
        "variation_16": [
            _record(
                "char_attribute_mul",
                respawn_time=1.0,
                max_hp=1.0,
                **{
                    "selector.profession": CHAR_PROFESSIONS,
                    "def": 1.0,
                },
            )
        ],
        "variation_17": [_record("level_hidden_group_enable", key="extra")],
        "variation_20": [
            _record("char_ability_new", key="rogue_2_frozen[limited]", freeze=10),
            _record("enemy_ability_new", key="rogue_2_frozen[limited]", freeze=10),
        ],
    }.get(key)


def capsule_buffs(key):
    return {
        "rogue_1_capsule_1": [_record("level_life_point_add", value=5)],
        "rogue_1_capsule_6": [_record("char_attribute_mul", atk=0.15, max_hp=0.15)],
        "rogue_1_capsule_19": [_record("char_attribute_mul", atk=0.30, max_hp=-0.30)],
        "rogue_1_capsule_8": [
            _enemy_buff(
                "enemy_move_speed_down",
                level="NORMAL|ELITE",
                move_speed=0.5,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        ],
        "rogue_1_capsule_20": [_record("level_hidden_group_enable", key="extra")],
        "rogue_1_capsule_21": [
            _enemy_buff(
                "enemy_max_hp_down",
                level="NORMAL|ELITE",
                max_hp=2.0,
                exclude=targets.COMMON_EXCLUSIONS,
            ),
            _enemy_buff(
                "enemy_move_speed_down",
                level="NORMAL|ELITE",
                move_speed=0.25,
                exclude=targets.COMMON_EXCLUSIONS,
            ),
        ],
        "rogue_1_capsule_15": [
            _global(
                "rogue_1_encore_vultres_kill",
                value=-1,
                **{
                    "selector.profession": "trap",
                    "selector.char": "trap_051_vultres",
                },
            )
        ],
    }.get(key)


def compile_effects(ext, options, data, *, stage=None, relics=()):
    outer = []
    provenance = []
    version = data["material_version"]
    mode = options.get("mode", "normal")
    exploration = options.get("exploration", {})
    grade = 0 if mode == "casual" else exploration.get("grade", 0)
    node_type = stage.get("node_type") if isinstance(stage, dict) else None

    def log(rule, source="roguelike_topic_table", active=True, verification=None):
        status = (
            verification
            if verification is not None
            else ("实验性" if active else "不适用")
        )
        provenance.append(
            dict(
                rule=rule,
                origin="original_definition"
                if source == "roguelike_topic_table"
                else "original_table_description_reconstruction",
                source=source,
                verification=status,
                material_version=version,
            )
        )

    held_ids = {r.get("id") for r in relics if isinstance(r, dict)}
    difficulty(
        mode,
        grade,
        stage,
        outer,
        log,
        has_casual_relic=CASUAL_RELIC_ID in held_ids,
    )

    selected_devs = exploration.get("developments")
    overrides = options.get("development_override")
    if selected_devs or overrides is not None:
        dev_res = development_effects(
            ext,
            list(selected_devs or ()),
            overrides,
            source="rl01",
        )
        outer.extend(dev_res["outer_buffs"])
        dev_count = len(selected_devs or ())
        log(
            f"剧场成长节点（已选 {dev_count} 项）",
            "roguelike_topic_table.customizeData.rl01.developments",
            active=bool(dev_res["outer_buffs"]),
        )
        if overrides:
            log(
                "剧场成长手动覆盖生效",
                "/topic/development_override",
                active=True,
            )

    variation_table = ext.get("variations") or {}
    for vid in options.get("variations") or ():
        row = variation_table.get(vid)
        if row is None:
            raise ConfigurationError(f"未知幻觉：{vid}", path="/topic/variations")
        name = row.get("innerName") or vid
        desc = row.get("functionDesc") or ""
        built = variation_buffs(vid)
        if built:
            outer.extend(built)
            note = (
                "；若入场护盾已含该临时生命，请避免重复计入"
                if vid == "variation_10"
                else ""
            )
            src = (
                "buff_template_data:rogue_1_encore_damage_pure"
                if vid == "variation_8"
                else "buff_template_data:rogue_4_modify_sp_recover[final_scale]"
                if vid == "variation_12"
                else "roguelike_topic_table"
            )
            log(f"幻觉：{name}（{desc}{note}）", src)
        elif row.get("type") == 3:
            log(
                f"幻觉：{name}（{desc}，原表未公开具体数值，暂未重建）",
                "roguelike_topic_table",
                verification="未接入",
            )
        else:
            log(f"幻觉：{name}（非战斗效果，单场不适用）", active=False)

    fusion_table = ext.get("fusions") or {}
    for fid in options.get("fusions") or ():
        row = fusion_table.get(fid)
        if row is None:
            raise ConfigurationError(f"未知幻觉融合：{fid}", path="/topic/fusions")
        name = row.get("name") or fid
        desc = row.get("functionDesc") or ""
        if fid in ELITE_ONLY_FUSIONS and node_type != 2:
            log(f"幻觉融合：{name}（仅紧急作战生效，当前节点不触发）", active=False)
            continue
        built = fusion_buffs(fid)
        if built:
            outer.extend(built)
            src = (
                "buff_template_data:rogue_1_encore_atk_up_by_time"
                if fid == "variation_14"
                else "buff_template_data:rogue_2_frozen[limited]"
                if fid == "variation_20"
                else "roguelike_topic_table"
            )
            log(f"幻觉融合：{name}（{desc}）", src)
        elif row.get("type") == 3:
            log(
                f"幻觉融合：{name}（{desc}，暂未重建）",
                "roguelike_topic_table",
                verification="未接入",
            )
        else:
            log(f"幻觉融合：{name}（非战斗效果，单场不适用）", active=False)

    capsule_table = ext.get("capsules") or {}
    for cid in options.get("capsules") or ():
        row = capsule_table.get(cid)
        if row is None:
            raise ConfigurationError(f"未知猩红剧目：{cid}", path="/topic/capsules")
        name = row.get("name") or cid
        scope = row.get("battle_scope")
        if scope == "non_battle":
            log(f"剧目：{name}（非战斗节点剧目，单场不适用）", active=False)
            continue
        if scope == "elite_only" and node_type != 2:
            log(f"剧目：{name}（仅紧急作战生效，当前节点不触发）", active=False)
            continue
        if cid == TEMP_OPERATOR_CAPSULE_ID:
            log(
                f"剧目：{name}（{row.get('usage') or ''}，通过临时干员接入）",
                "roguelike_topic_table",
            )
            continue
        built = capsule_buffs(cid)
        if built:
            outer.extend(built)
            note = (
                "；若入场护盾已含该临时生命，请避免重复计入"
                if cid == "rogue_1_capsule_1"
                else ""
            )
            src = (
                "buff_template_data:rogue_1_encore_vultres_kill"
                if cid == "rogue_1_capsule_15"
                else "roguelike_topic_table"
            )
            log(f"剧目：{name}（{row.get('usage') or ''}{note}）", src)
        else:
            log(
                f"剧目：{name}（探索/战后或入场资源项，单场不适用）",
                active=False,
            )

    return dict(
        schema="arkrogue-background-effects-v1",
        rule_set="rogue_1-v1",
        source_mode="reconstructed",
        outer_buffs=outer,
        runes=[],
        provenance=provenance,
    )
