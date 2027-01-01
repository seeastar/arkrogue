"""Translate Sarkaz consumable fragment buffs (F_01..F_31) into battle effects."""

from ..effects import CHAR_PROFESSIONS, _global, _record
from ..relic_stage_links import stage_hidden_groups

_SETTLEMENT_FRAGMENTS = frozenset(
    {
        "rogue_4_fragment_F_06",
        "rogue_4_fragment_F_15",
        "rogue_4_fragment_F_16",
        "rogue_4_fragment_F_17",
        "rogue_4_fragment_F_18",
    }
)

_HIDDEN_GROUPS = {
    "rogue_4_fragment_F_08": "hidden_door",
    "rogue_4_fragment_F_27": "box_1",
    "rogue_4_fragment_F_28": "box_3",
    "rogue_4_fragment_F_29": "hidden_window",
}


_HIDDEN_GROUP_LABELS = {
    "hidden_door": "门",
    "box_1": "1 个迷珍飞械",
    "box_3": "3 个迷珍飞械",
    "hidden_window": "窗",
}


def apply_fragment_buff(row, outer, log, *, map_details=None):
    identity = row["id"]
    name = row.get("name") or identity
    desc = row.get("desc") or ""
    label = f"构想·{name} · {desc}" if desc else f"构想·{name}"

    if identity in _SETTLEMENT_FRAGMENTS:
        log(label, "不适用", "original_definition")
        return True

    if identity in _HIDDEN_GROUPS:
        group_key = _HIDDEN_GROUPS[identity]
        if map_details is not None:
            available = stage_hidden_groups(map_details)
            if group_key not in available:
                target_label = _HIDDEN_GROUP_LABELS.get(group_key, group_key)
                log(
                    f"{label}（当前地图版本缺少对应隐藏组 {group_key}，{target_label}不会出现）",
                    "不适用",
                    "original_definition",
                    kind="fragment_map_trigger",
                )
                return True
        outer.append(_record("level_hidden_group_enable", key=group_key))
    elif identity == "rogue_4_fragment_F_01":
        outer.append(_global("damage_block[stack]"))
    elif identity == "rogue_4_fragment_F_02":
        outer.append(
            _record(
                "char_attribute_add",
                attack_speed=35,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_03":
        outer.append(
            _global(
                "rogue_2_camouflage",
                **{
                    "selector.profession": CHAR_PROFESSIONS,
                    "selector.buildable": "ranged",
                },
            )
        )
    elif identity == "rogue_4_fragment_F_04":
        outer.append(
            _global(
                "rogue_3_atk_speed_boost[when_take_dmg]",
                attack_speed=50,
                duration=5,
                **{
                    "selector.profession": CHAR_PROFESSIONS,
                    "selector.buildable": "melee",
                },
            )
        )
    elif identity in ("rogue_4_fragment_F_05", "rogue_4_fragment_F_07"):
        outer.append(
            _record(
                "char_attribute_add",
                base_force_level=2 if identity == "rogue_4_fragment_F_05" else 1,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_09":
        outer.append(_record("level_char_limit_add", value=1))
    elif identity == "rogue_4_fragment_F_10":
        outer.append(
            _record(
                "char_attribute_mul",
                max_hp=0.15,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_11":
        outer.append(
            _record(
                "char_attribute_mul",
                max_hp=0.3,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_12":
        outer.append(
            _record(
                "char_attribute_mul",
                atk=0.1,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_13":
        outer.append(
            _record(
                "char_attribute_mul",
                atk=0.2,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_14":
        outer.append(
            _record(
                "char_attribute_mul",
                atk=0.3,
                max_hp=0.5,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_19":
        outer.append(
            _record(
                "char_attribute_add",
                attack_speed=15,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_20":
        outer.append(
            _record(
                "char_attribute_mul",
                respawn_time=-0.2,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_21":
        outer.append(
            _record(
                "char_attribute_add",
                cost=-2,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_22":
        outer.append(
            _record(
                "char_attribute_add",
                cost=-3,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_23":
        outer.append(
            _global(
                "hp_recovery_per_sec_by_max_hp_ratio[add_limited]",
                hp_ratio=0.02,
                duration=20,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_24":
        outer.append(
            _global(
                "hp_recovery_per_sec_by_max_hp_ratio[add_limited]",
                hp_ratio=0.05,
                duration=20,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_25":
        outer.append(
            _record(
                "char_attribute_mul",
                max_hp=-0.5,
                **{"selector.profession": "trap", "selector.char": "trap_760_skztzs"},
            )
        )
    elif identity == "rogue_4_fragment_F_26":
        outer.append(
            _record(
                "char_random_target_attribute",
                cnt=3,
                **{
                    "selector.profession": CHAR_PROFESSIONS,
                    "addition@attack_speed": 100,
                    "multiplier@def": 0.5,
                    "addition@magic_resistance": 25,
                },
            )
        )
    elif identity == "rogue_4_fragment_F_30":
        outer.append(
            _global(
                "rogue_4_addon_element_dmg",
                ep_damage_ratio=0.05,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif identity == "rogue_4_fragment_F_31":
        outer.append(
            _global(
                "rogue_4_dmg_during_abnormal_states",
                ep_damage=200,
            )
        )
    else:
        return False

    log(label, origin="original_definition")
    return True
