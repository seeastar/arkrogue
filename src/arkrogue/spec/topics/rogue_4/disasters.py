"""Translate Sarkaz disaster (era) states into original battle effects."""

from .. import targets
from ..effects import (
    CHAR_PROFESSIONS,
    _enemy_buff,
    _global,
    _record,
    _trap_buff,
)


def _disaster_group(disaster_id):
    parts = disaster_id.split("_")
    # rogue_4_disaster_<n>_<a|b|c> -> rogue_4_disaster_<n>
    if len(parts) >= 5:
        return "_".join(parts[:4])
    return disaster_id


def _calamity_trigger(details):
    if not details or "waves" not in details or "geometry" not in details:
        return False, "缺少地图数据，无法核对额外年代之刺"
    actions = [
        action
        for wave in details["waves"]
        for fragment in wave.get("fragments") or []
        for action in fragment.get("actions") or []
        if action.get("hiddenGroup") == "calamity"
    ]
    if not actions:
        return False, "本图没有额外年代之刺的波次动作"
    predefines = details["geometry"].get("predefines") or {}
    spikes = {
        token["alias"]
        for token in predefines.get("tokenInsts") or []
        if token.get("hidden")
        and token.get("alias")
        and (token.get("inst") or {}).get("characterKey") == "trap_760_skztzs"
    }
    if any(
        action.get("actionType") != 6 or action.get("key") not in spikes
        for action in actions
    ):
        return False, "地图动作与年代之刺装置不匹配，未启用额外刷点"
    return True, "按本图波次启用额外年代之刺"


def apply_disaster(row, outer, log, *, map_details=None):
    identity = row["id"]
    group = _disaster_group(identity)
    level = int(row.get("level") or 1)
    level_name = row.get("levelName") or ""
    desc = row.get("functionDesc") or ""
    name = f"{row.get('name') or identity} · {level_name} · {desc}"

    if level not in (1, 2, 3):
        return False

    if group == "rogue_4_disaster_7":
        log(name, "不适用", "original_definition")
        return True

    if group == "rogue_4_disaster_1":
        bonus = (1.0, 1.5, 2.0)[level - 1]
        outer.append(
            _record(
                "char_attribute_mul",
                max_hp=bonus,
                **{"selector.profession": "trap", "selector.char": "trap_760_skztzs"},
            )
        )
        outer.append(
            _record(
                "enemy_attribute_mul",
                max_hp=bonus,
                **{"selector.enemy": "enemy_2073_skzrck"},
            )
        )
        enabled, message = _calamity_trigger(map_details)
        if enabled:
            outer.append(_record("level_hidden_group_enable", key="calamity"))
        log(f"{name}（{message}）", kind="map_trigger", origin="original_definition")
        return True

    if group == "rogue_4_disaster_2":
        scale = (1.2, 1.35, 1.5)[level - 1]
        outer.append(
            _enemy_buff(
                "enemy_atk_down",
                atk=scale,
                **{"selector.tag": "sarkaz"},
            )
        )
        # 参考实现按年代分派，此效果的数字后缀与年代编号不同。
        outer.append(_global("rogue_4_disaster_buff_8"))
        log(name, kind="map_trigger", origin="reference_reconstruction")
        return True

    if group == "rogue_4_disaster_3":
        ratio = (0.25, 0.5, 0.7)[level - 1]
        outer.append(
            _global(
                "deploy_damage_except_trap[once]",
                hp_ratio=ratio,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif group == "rogue_4_disaster_4":
        cost = (2, 3, 5)[level - 1]
        outer.append(
            _record(
                "char_attribute_add",
                cost=cost,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif group == "rogue_4_disaster_5":
        scale = (1.2, 1.3, 1.5)[level - 1]
        outer.append(
            _enemy_buff(
                "enemy_max_hp_down",
                max_hp=scale,
                exclude=targets.COMMON_EXCLUSIONS,
            )
        )
        outer.append(
            _trap_buff(
                "enemy_max_hp_down",
                targets.BASE_HP_TRAPS,
                max_hp=scale,
            )
        )
    elif group == "rogue_4_disaster_6":
        outer.append(_record("level_char_limit_add", value=-level))
    elif group == "rogue_4_disaster_8":
        bonus = (0.2, 0.3, 0.5)[level - 1]
        outer.append(
            _record(
                "char_attribute_mul",
                max_hp=bonus,
                **{"selector.profession": CHAR_PROFESSIONS},
            )
        )
    elif group == "rogue_4_disaster_9":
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
    else:
        return False

    log(name, origin="original_definition")
    return True
