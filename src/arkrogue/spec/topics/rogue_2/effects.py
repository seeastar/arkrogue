"""水月与深蓝之树难度、区域强化、成长节点、启示与回响规则。"""

from arkrogue.spec.battle_configuration import ConfigurationError
from .. import targets
from ..effects import (
    DevelopmentEffects,
    ZoneGrowth,
    _enemy_buff,
    _global,
    _record,
    _trap_buff,
)

# 波涛迭起 0–18 每进入新区域（含第 1 层，不含绀碧摇篮）的攻血强化百分比（来源：roguelike_topic_table addDesc）。
RATES_ATK = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 20, 20, 20)
RATES_HP = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 20, 25, 30)

CASUAL_RELIC_ID = "rogue_2_relic_grace_52"
ENROLL3_ENV_SYSTEM = "env_027_rogue2enroll3"

# 仅战斗生效的启示（其余 4 项 virtue_3/7/10/14 为指挥经验或随机藏品，标为不适用）。
_BATTLE_VIRTUE_KEYS = frozenset(
    {
        "global_buff_normal",
        "char_ability_new",
        "char_attribute_add",
        "char_attribute_mul",
    }
)


def default_san(mode, grade):
    if mode == "casual":
        return 100
    penalty = 15 * int(grade >= 6) + 15 * int(grade >= 10)
    return max(0, 100 - penalty)


def san_label(san_ranges, san):
    """Return matching sanRange description from original table (threshold descending)."""
    ordered = sorted(san_ranges, key=lambda r: r["sanMax"], reverse=True)
    # Table stores sanMax: 100 (通明), 99 (摇曳), 49 (暗淡), 0 (寂灭).
    for row in ordered:
        if row["sanMax"] == 100 and san >= 100:
            return row["description"]
        if row["sanMax"] == 99 and 50 <= san <= 99:
            return row["description"]
        if row["sanMax"] == 49 and 1 <= san <= 49:
            return row["description"]
        if row["sanMax"] == 0 and san <= 0:
            return row["description"]
    return ""


def _ep_damage_buff(scale):
    return _global("rogue_2_ep_damage_scale", ep_damage_scale=scale)


def difficulty(mode, grade, visits, outer, log, *, has_casual_relic=False):
    if mode == "casual":
        # 浪静风平（modeDifficulty=1）：静音小队（攻防 +35%，生命 +45%）。
        if has_casual_relic:
            log(
                "浪静风平：静音小队已由藏品 rogue_2_relic_grace_52 提供，跳过重复叠加",
                "roguelike_topic_table",
            )
            return
        outer.append(
            _record("char_attribute_mul", atk=0.35, max_hp=0.45, **{"def": 0.35})
        )
        log(
            "浪静风平：静音小队（所有我方单位攻击/防御 +35%，生命 +45%）",
            "roguelike_topic_table",
        )
        return

    if grade >= 1 and not visits:
        raise ConfigurationError(
            "难度 1 起请填写累计进入普通区域的次数（含第 1 层，不含绀碧摇篮）",
            path="/topic/exploration/normal_zone_visits",
        )

    atk_rate = RATES_ATK[grade]
    hp_rate = RATES_HP[grade]
    if grade >= 1:
        try:
            growth = ZoneGrowth.from_percent(atk_rate, hp_rate).cumulative(visits)
        except OverflowError as error:
            raise ConfigurationError("累计区域倍率超出数值范围") from error
        outer.append(
            _enemy_buff(
                "enemy_atk_down",
                atk=growth.atk,
                exclude=targets.ZONE_ATK_EXCLUSIONS,
            )
        )
        outer.append(
            _enemy_buff(
                "enemy_max_hp_down",
                max_hp=growth.max_hp,
                exclude=targets.ZONE_HP_EXCLUSIONS,
            )
        )
        outer.append(_trap_buff("enemy_atk_down", targets.ZONE_TRAPS, atk=growth.atk))
        outer.append(
            _trap_buff("enemy_max_hp_down", targets.ZONE_TRAPS, max_hp=growth.max_hp)
        )
        log(
            f"波涛迭起 {grade}，区域强化攻击 +{atk_rate}% / 生命 +{hp_rate}%，普通区域 {visits} 次",
            "roguelike_topic_table",
        )
    else:
        log("波涛迭起 0（无额外惩罚）", "roguelike_topic_table")

    ep_tiers = int(grade >= 1) + int(grade >= 8) + int(grade >= 13)
    if ep_tiers:
        # 每档元素损伤提高 15%，按叠乘系数记录（待独立 Player 验证黑板键名与叠加方式）。
        outer.append(_ep_damage_buff(round(1.15**ep_tiers, 6)))
        log(
            f"受到的元素损伤提高 15% ×{ep_tiers} 档",
            "buff_template_data:rogue_2_ep_damage_scale",
        )

    if grade >= 2:
        log(
            "第三层初始随机获得 1 个遭诅古物（仅探索）",
            "roguelike_topic_table",
            active=False,
        )

    res_bonus = 10 * (int(grade >= 3) + int(grade >= 12))
    if res_bonus:
        outer.append(
            _record(
                "enemy_attribute_add",
                magic_resistance=res_bonus,
                **{"selector.enemy_exclude": targets.COMMON_EXCLUSIONS},
            )
        )
        log(f"所有敌人法术抗性 +{res_bonus}", "roguelike_topic_table")

    if grade >= 4:
        log(
            "招募 3 星及以上干员时希望消耗 +1（仅探索）",
            "roguelike_topic_table",
            active=False,
        )

    if grade >= 5:
        outer.append(
            _enemy_buff(
                "enemy_atk_down",
                level="BOSS",
                atk=1.15,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        outer.append(
            _enemy_buff(
                "enemy_def_down",
                level="BOSS",
                **{"def": 1.15},
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        log("所有领袖单位攻击力和防御力额外 +15%", "roguelike_topic_table")

    if grade >= 6:
        san_loss = 15 * (int(grade >= 6) + int(grade >= 10))
        log(f"初始灯火 −{san_loss}（反映在默认灯火值）", "roguelike_topic_table")

    if grade >= 7:
        outer.append(
            _enemy_buff(
                "enemy_move_speed_down",
                move_speed=1.15,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        log("所有敌人移动速度 +15%", "roguelike_topic_table")

    if grade >= 9:
        outer.append(
            _record(
                "enemy_attribute_add",
                attack_speed=15,
                **{"selector.enemy_exclude": targets.COMMON_EXCLUSIONS},
            )
        )
        log("所有敌人攻击速度 +15", "roguelike_topic_table")

    if grade >= 11:
        outer.append(
            _enemy_buff(
                "enemy_max_hp_down",
                level="ELITE|BOSS",
                max_hp=1.2,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        log("所有精英和领袖单位生命值 +20%", "roguelike_topic_table")

    if grade >= 14:
        outer.append(_record("level_char_limit_add", value=-1))
        log("可同时部署人数 −1", "roguelike_topic_table")

    if grade >= 15:
        outer.append(
            _enemy_buff(
                "enemy_atk_down",
                level="ELITE|BOSS",
                atk=1.2,
                exclude=targets.COMMON_EXCLUSIONS,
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
        outer.append(
            _enemy_buff(
                "enemy_max_hp_down",
                level="ELITE|BOSS",
                max_hp=1.2,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        log(
            "所有精英和领袖单位攻击力、防御力和生命值额外 +20%", "roguelike_topic_table"
        )

    if grade >= 16:
        outer.append(_record("misc_add_env_system", key=ENROLL3_ENV_SYSTEM))
        log(
            "获得收藏品「养育者基因种」（已挂载 env_027_rogue2enroll3 驱动同化进化与排异反应）",
            f"env_system:{ENROLL3_ENV_SYSTEM}",
        )

    if grade >= 17:
        log(
            "组合排异反应取代基础排异反应（请在 char_buffs 中选用对应组合项）",
            "roguelike_topic_table",
            active=False,
        )

    if grade >= 18:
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


def variation_buffs(key):
    return {
        "rogue_2_variation_2": [
            _record("char_attribute_add", attack_speed=50),
            _record(
                "enemy_attribute_add",
                attack_speed=50,
                **{
                    "selector.enemy_level_type": "NORMAL|ELITE",
                    "selector.enemy_exclude": targets.COMMON_EXCLUSIONS,
                },
            ),
            _global(
                "heal_scale",
                heal_scale=0.3,
                **{"selector.side": "ALLY"},
            ),
        ],
        "rogue_2_variation_5": [
            _record(
                "enemy_attribute_add",
                magic_resistance=15,
                **{"selector.enemy_exclude": targets.COMMON_EXCLUSIONS},
            ),
        ],
        "rogue_2_variation_6": [
            _enemy_buff(
                "enemy_def_down",
                **{"def": 1.5},
                exclude=targets.COMMON_EXCLUSIONS,
            ),
        ],
    }.get(key, [])


def growth(ext, selected, override):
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
    if override:
        fields = dict(
            attack_percent="display_bat_attack",
            defense_percent="display_bat_def",
            hp_percent="display_bat_max_hp",
            deployment_slots="display_bat_char_limit",
        )
        totals.override({fields[k]: v for k, v in override.items()})
    return list(totals.records())


def _has_shared_data_char_buff(char_buffs):
    return any(
        feature.get("key") == "char_shared_data"
        for buff in (char_buffs or ())
        for feature in (buff.get("features") or ())
    )


def compile_effects(ext, options, data, *, relics=(), char_buffs=()):
    exp = options.get("exploration") or {}
    mode = options.get("mode", "normal")
    grade = 0 if mode == "casual" else exp.get("grade", 0)
    visits = exp.get("normal_zone_visits")
    has_casual_relic = any(item.get("id") == CASUAL_RELIC_ID for item in relics)
    outer = []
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

    difficulty(mode, grade, visits, outer, log, has_casual_relic=has_casual_relic)

    if not (mode == "normal" and grade >= 16) and _has_shared_data_char_buff(
        char_buffs
    ):
        outer.append(_record("misc_add_env_system", key=ENROLL3_ENV_SYSTEM))
        log(
            "检测到 N16+/进化排异反应（已挂载 env_027_rogue2enroll3 驱动共享黑板效果）",
            f"env_system:{ENROLL3_ENV_SYSTEM}",
        )

    bonuses = growth(
        ext, exp.get("developments", []), options.get("development_override")
    )
    outer.extend(bonuses)
    if bonuses:
        log("认知塑造（成长节点）属性与部署上限")
    if options.get("development_override"):
        log("手动指定成长加成", "/topic/development_override")
        trace[-1].update(
            origin="manual_override", parameters=options["development_override"]
        )

    for key in options.get("variations", []):
        row = ext["variations"].get(key)
        if not row:
            raise ConfigurationError(f"未知回响 {key}", path="/topic/variations")
        buffs = variation_buffs(key)
        outer.extend(buffs)
        log(
            f"{row['innerName']}：{row['functionDesc']}",
            "buff_template_data:heal_scale"
            if key == "rogue_2_variation_2"
            else "roguelike_topic_table",
            active=bool(buffs),
        )

    for key in options.get("squad_buffs", []):
        row = ext["squad_buffs"].get(key)
        if not row:
            raise ConfigurationError(f"未知启示 {key}", path="/topic/squad_buffs")
        buffs = [
            b for b in (row.get("buffs") or []) if b.get("key") in _BATTLE_VIRTUE_KEYS
        ]
        outer.extend(buffs)
        log(
            f"{row['innerName']}：{row['functionDesc']}",
            "roguelike_topic_table",
            active=bool(buffs),
        )

    return dict(
        schema="arkrogue-background-effects-v1",
        rule_set="rl02-v1",
        outer_buffs=outer,
        runes=[],
        source_mode="reconstructed",
        provenance=trace,
    )
