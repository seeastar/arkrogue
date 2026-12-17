"""Translate resolved seasonal states into original battle effects."""

from .. import targets
from ..effects import (
    CHAR_PROFESSIONS,
    _enemy_buff,
    _global,
    _record,
    _trap_buff,
)

WRATH_1_PROFESSIONS = {
    "rogue_5_wrath_1_a_1": "warrior",
    "rogue_5_wrath_1_a_2": "sniper",
    "rogue_5_wrath_1_a_3": "support",
    "rogue_5_wrath_1_a_4": "caster",
    "rogue_5_wrath_1_a_5": "special",
    "rogue_5_wrath_1_a_6": "pioneer",
    "rogue_5_wrath_1_b_1": "warrior|support",
    "rogue_5_wrath_1_b_2": "special|sniper",
    "rogue_5_wrath_1_b_3": "caster|pioneer",
    "rogue_5_wrath_1_c_1": "warrior|support|special",
    "rogue_5_wrath_1_c_2": "pioneer|sniper|caster",
}


def apply_wrath(row, outer, log):
    identity = row["id"]
    group = row["group"]
    level = row["level"]
    pacified = bool(row["isPacified"])
    name = f"{row['name']} · {row['levelName']} · {row['functionDesc']}"

    def buff(key, **values):
        outer.append(_global(key, **values))

    if group == "rogue_5_wrath_3" or (group == "rogue_5_wrath_4" and not pacified):
        log(name, "不适用", "original_definition")
        return True

    if group == "rogue_5_wrath_1":
        if pacified:
            buff(
                "periodic_damage[enemy]",
                **{"selector.tag": "animated", "damage": 1, "interval": 1},
            )
        else:
            professions = WRATH_1_PROFESSIONS.get(identity)
            if not professions:
                return False
            outer.append(
                _record(
                    "level_add_enemy_data",
                    enemy_key="enemy_2101_dyspll",
                    enemy_level=0,
                )
            )
            buff(
                "rogue_5_character_first_deploy_with_enemy",
                enemy_key="enemy_2101_dyspll",
                cnt=1,
                **{"selector.profession": professions},
            )
    elif group == "rogue_5_wrath_2":
        if pacified:
            outer.append(
                _record(
                    "deck_card_buff",
                    **{
                        "selector.profession": CHAR_PROFESSIONS,
                        "value": -6,
                        "card_buff_life_type": 5,
                    },
                )
            )
        elif level in (1, 2, 3):
            outer.append(
                _record(
                    "char_cost_add",
                    **{"selector.profession": CHAR_PROFESSIONS, "cost": 1 + level},
                )
            )
        else:
            return False
    elif group == "rogue_5_wrath_4":
        outer.append(_record("level_life_point_add", value=1))
        log(
            name + "（若入场护盾已含该临时生命，请避免重复计入）",
            origin="original_definition",
        )
        return True
    elif group == "rogue_5_wrath_5":
        if pacified:
            outer.append(
                _record(
                    "char_skill_cost_mul",
                    **{"selector.profession": CHAR_PROFESSIONS, "scale": 0.95},
                )
            )
        elif level in (1, 2, 3):
            buff(
                "rogue_5_character_deploy_lose_sp",
                prob=1,
                sp=level / 10,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        else:
            return False
    elif group == "rogue_5_wrath_6":
        if pacified:
            buff(
                "rogue_5_character_in_candle_holder_common_buff",
                max_hp=0.1,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        elif level in (1, 2, 3):
            buff(
                "rogue_5_character_deploy_attribute_down",
                prob=0.15 if level == 3 else 0.1,
                max_hp=-(level + 1) / 10,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        else:
            return False
    elif group == "rogue_5_wrath_7":
        if pacified:
            buff(
                "rogue_5_character_in_candle_holder_common_buff",
                atk=0.1,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        elif level in (1, 2, 3):
            buff(
                "rogue_5_enemy_speg_weather",
                prob=0,
                damage_scale=(1.1, 1.15, 1.25)[level - 1],
            )
        else:
            return False
    elif group == "rogue_5_wrath_8":
        if pacified:
            buff("enemy_atk_down", **{"selector.tag": "animated", "atk": 0.95})
        elif level in (1, 2, 3):
            scale = (1.1, 1.2, 1.3)[level - 1]
            buff("enemy_max_hp_down", **{"selector.tag": "animated", "max_hp": scale})
            buff("enemy_atk_down", **{"selector.tag": "animated", "atk": scale})
        else:
            return False
    elif group == "rogue_5_wrath_9":
        if pacified:
            buff(
                "rogue_5_first_attack_with_stun",
                stun=1,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        elif level in (1, 2, 3):
            buff(
                "rogue_5_character_random_add_stun",
                prob=0.005 if level == 1 else 0.01,
                stun=1 if level == 3 else 0.5,
            )
        else:
            return False
    elif group == "rogue_5_wrath_10":
        if not pacified and level not in (1, 2, 3):
            return False
        buff("rogue_5_enemy_take_damage_random_sleep", prob=0.01, sleep=5)
        if pacified:
            for kind in ("phy", "mag", "pure"):
                outer.append(
                    _enemy_buff(
                        f"enemy_damage_scale[{kind}]",
                        damage_scale=1.05,
                        exclude=targets.COMMON_EXCLUSIONS,
                    )
                )
                outer.append(
                    _trap_buff(
                        f"enemy_damage_scale[{kind}]",
                        targets.BASE_HP_TRAPS,
                        damage_scale=1.05,
                    )
                )
    elif group == "rogue_5_wrath_11":
        if not pacified and level not in (1, 2, 3):
            return False
        outer.append(
            _record(
                "char_ability_new",
                **{
                    "selector.profession": CHAR_PROFESSIONS,
                    "key": "emptyeffect",
                    "effect": "common_spine_hide",
                },
            )
        )
        if pacified:
            outer.append(_record("level_init_cost_add", value=3))
    elif group == "rogue_5_wrath_12":
        if pacified:
            buff(
                "rogue_5_sp_recovery_with_tag[exclude_self]",
                interval=3,
                sp_value=1,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        elif level in (1, 2, 3):
            buff(
                "rogue_5_sp_recovery_with_tag",
                interval=5 - level,
                sp_value=1,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        else:
            return False
    else:
        return False

    log(name, origin="original_definition")
    return True
