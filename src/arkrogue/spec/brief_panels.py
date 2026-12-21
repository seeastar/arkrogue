"""Estimate entry attributes from catalog data, stage runes and compiled buffs."""

from collections import Counter, defaultdict
import math

from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.briefing_groups import active_level_runes
from arkrogue.spec.descriptions import _eligible_candidates, render_description
from arkrogue.spec.operator_attributes import FIELDS, FLOAT_FIELDS, operator_attributes
from arkrogue.spec.operator_profiles import entry_for
from arkrogue.spec.topics.effect_estimates import _bb_values
from arkrogue.spec.topics.effects import ENEMY_PROFESSIONS

_PROFESSIONS = {
    1: "warrior",
    2: "sniper",
    4: "tank",
    8: "medic",
    16: "support",
    32: "caster",
    64: "special",
    512: "pioneer",
}
_ENEMY_SCALES = {
    "enemy_atk_down": "atk",
    "enemy_max_hp_down": "max_hp",
    "enemy_def_down": "def",
    "enemy_move_speed_down": "move_speed",
}
_ENEMY_FIELDS = (
    "hp",
    "atk",
    "def",
    "magic_resistance",
    "move_speed",
    "mass",
    "attack_speed",
    "base_attack_time",
)
_CHAR_INT_FIELDS = {
    "hp" if key == "max_hp" else key
    for name, key in FIELDS.values()
    if name not in FLOAT_FIELDS
}
_RESOURCE_KEYS = {
    "rogue_5_gold": "gold",
    "rogue_6_gold": "gold",
    "rogue_5_shield": "shield",
    "rogue_6_shield": "shield",
}
_ECONOMY = {
    "level_init_cost_add": "initial_cost",
    "level_init_cost_add_by_layer": "initial_cost",
    "level_cost_increase_time_mul": "cost_increase_time",
    "level_char_limit_add": "character_limit",
    "layer_level_char_limit_add": "character_limit",
    "level_max_cost_set": "max_cost",
    "level_max_cost_add": "max_cost",
    "level_life_point_add": "max_life_point",
}
_NON_PANEL_KEYS = {
    *_ECONOMY,
    "ban_buff",
    "battle_extra_gold_per_layer",
    "battle_extra_reward",
    "change_shop_slot_pool",
    "change_stage",
    "deck_card_buff",
    "enemy_dynamic_ability_new",
    "env_gbuff_new",
    "env_gbuff_new_with_verify",
    "env_system_new",
    "global_forbid_location",
    "global_lifepoint",
    "immediate_cost",
    "immediate_reward",
    "immediate_reward_on_collection_complete",
    "immediate_reward_on_weather_clear",
    "item_cover_set",
    "layer_after_battle_data",
    "layer_after_perfect_battle",
    "layer_meet_node_types",
    "layer_node_in",
    "layer_pass_stage",
    "layer_scrap_owned",
    "layer_zone_end_battle",
    "layer_zone_in_up_elite_down",
    "level_enemy_replace",
    "level_hidden_group_disable",
    "level_hidden_group_enable",
    "level_hidden_group_enable_layer",
    "level_life_point_modify_add",
    "limited_direct_upgrade",
    "map_gen_delta",
    "misc_add_env_system",
    "misc_shuffle_deck_cost",
    "next_recruit_upgrade_char_buff",
    "player_level_rewards",
    "push_message",
    "random_node_clear_on_vehicle_move",
    "recruit_cost",
    "recruit_cost_sub_profession",
    "relic_layer_reward",
    "shop_discount_item",
    "shop_refresh_cost_node",
    "unlock_node",
    "up_reward",
    "upgrade_cost",
    "upgrade_cost_sub_profession",
    "vehicle_move_no_ap_cost",
    "zone_clear_reward",
    "zone_into_buff",
    "zone_into_reward",
}
_KNOWN_SELECTORS = {
    "char",
    "profession",
    "sub_profession",
    "buildable",
    "side",
    "enemy",
    "enemy_exclude",
    "enemy_level_type",
    "tag",
    "slot_indices",
    "emergency_only",
    "profession_mask",
    "buildable_mask",
}


def _sources(rogue, catalog):
    for name in ("generated_effects", "topic_entry"):
        group = rogue.get(name) or {}
        yield name, None, group.get("outer_buffs") or (), None
    for field, selected in (
        ("squads", [rogue.get("squad")]),
        ("relics", rogue.get("relics", ())),
    ):
        for index, choice in enumerate(selected):
            if choice:
                item = catalog_collection(catalog.data, field)[choice["id"]]
                yield (
                    choice["id"],
                    index if field == "relics" else None,
                    item.get("buffs") or (),
                    choice.get("layer"),
                )
    extras = (rogue.get("topic_entry") or {}).get("extra_buffs")
    if extras:
        definitions = catalog.data["extensions"]["exploration"]["extra_definitions"]
        for choice in extras:
            buffs = definitions[choice["id"]]["buffs"]
            layer = choice["layer"]
            for buff in buffs:
                if buff["key"] == "copper_unlock_layer":
                    maximum = _bb_values(buff).get("max")
                    if maximum and maximum > 0:
                        layer = min(layer, maximum)
            yield choice["id"], None, buffs, layer


def _scrap_inventory(rogue):
    topic_entry = rogue.get("topic_entry") or {}
    scraps = topic_entry.get("scrap_inventory")
    if scraps is None:
        scraps = topic_entry.get("scraps") or {}
    return scraps


def _resource_amount(rogue, res_key):
    field = _RESOURCE_KEYS.get(res_key)
    if not field:
        return None
    entry = rogue.get("entry") or {}
    amount = rogue.get(field)
    if amount is None:
        amount = entry.get(field) or 0
    return int(amount)


def _extract_selectors(values):
    selectors = {
        k[9:]: v.lower().split("|")
        for k, v in values.items()
        if k.startswith("selector.") and isinstance(v, str)
    }
    stats = {k: v for k, v in values.items() if not k.startswith("selector.")}
    return selectors, stats


def _stat_fields(side):
    if side == "enemy":
        return set(_ENEMY_FIELDS) | {"max_hp", "mass_level"}
    return {v for _, v in FIELDS.values()}


def _normalize_stat(name):
    if name == "max_hp":
        return "hp"
    if name == "mass_level":
        return "mass"
    return name


def _numeric_stats(stats, allowed):
    return (
        bool(stats)
        and set(stats) <= allowed
        and all(isinstance(v, (int, float)) for v in stats.values())
    )


def _relic_layer_sum(rogue, relic_id):
    return sum(
        choice.get("layer") or 0
        for choice in rogue.get("relics") or ()
        if choice and choice.get("id") == relic_id
    )


def _is_trap_only(selectors):
    return selectors.get("profession") == ["trap"] or (
        "char" in selectors
        and all(name.startswith("trap_") for name in selectors["char"])
    )


def _global_modifier(source, key, stats, selectors, rogue, skipped):
    if key in _ENEMY_SCALES:
        field = _ENEMY_SCALES[key]
        if set(stats) == {field} and isinstance(stats[field], (int, float)):
            yield "enemy", selectors, 2, "scale", stats
            return
    if key == "enemy_lighter" and isinstance(stats.get("mass_level"), (int, float)):
        yield "enemy", selectors, 2, "add", {"mass": stats["mass_level"]}
        return
    if key == "rogue_6_enemy_hp_savage" and isinstance(
        stats.get("max_hp"), (int, float)
    ):
        yield "enemy", selectors, 2, "mul", {"max_hp": stats["max_hp"]}
        return
    if key == "rogue_6_relic_inventory":
        count = int(_scrap_inventory(rogue).get("count") or 0)
        attrs = {
            k: v * count
            for k, v in stats.items()
            if k in _stat_fields("char") and isinstance(v, (int, float))
        }
        if attrs:
            yield "char", selectors, 2, "mul", attrs
            return
    if key == "rogue_6_relic_inventory_value":
        inv_value = int(_scrap_inventory(rogue).get("value") or 0)
        step = stats.get("value")
        cap = stats.get("cnt_max")
        if isinstance(step, (int, float)) and step > 0:
            stacks = int(inv_value // step)
            if isinstance(cap, (int, float)) and cap >= 0:
                stacks = min(stacks, int(cap))
            attrs = {
                k: v * stacks
                for k, v in stats.items()
                if k in _stat_fields("char") and isinstance(v, (int, float))
            }
            if attrs:
                yield "char", selectors, 2, "mul", attrs
                return
    if key == "rogue_6_relic_inventory_cost":
        scraps = _scrap_inventory(rogue)
        free = max(0, int(scraps.get("limit") or 0) - int(scraps.get("count") or 0))
        req = stats.get("cnt")
        val = stats.get("value")
        if isinstance(req, (int, float)) and isinstance(val, (int, float)):
            if free >= req:
                yield "char", selectors, 2, "add", {"cost": val}
            return
    if key == "rogue_6_relic_employ":
        attrs = {
            k: v
            for k, v in stats.items()
            if k in _stat_fields("char") and isinstance(v, (int, float))
        }
        if attrs:
            yield (
                "char",
                {**selectors, "emergency_only": True},
                2,
                "mul",
                attrs,
            )
            return
    if key == "rogue_6_from_other_layer" and isinstance(
        stats.get("magic_resistance_layer"), (int, float)
    ):
        layers = _relic_layer_sum(rogue, "rogue_6_relic_fight_30")
        yield (
            "char",
            selectors,
            2,
            "add",
            {"magic_resistance": stats["magic_resistance_layer"] * layers},
        )
        return
    if key not in _NON_PANEL_KEYS:
        skipped.add((source, key))


def _bound_modifiers(rogue, catalog, skipped):
    entry = rogue.get("entry") or {}
    operators = rogue.get("operators") or ()
    for buff in entry.get("char_buffs") or ():
        indices = buff.get("operator_indices")
        selectors = (
            {"slot_indices": set(indices)}
            if indices is not None
            else {"char": [name.lower() for name in buff.get("operators") or ()]}
        )
        for feature in buff.get("features") or ():
            values = _bb_values(feature)
            key = feature["key"]
            if key == "char_attribute_final_scaler":
                if _numeric_stats(values, _stat_fields("char")):
                    yield "char", selectors, 1, "final_scaler", values
                    continue
            elif key in ("char_attribute_add", "char_attribute_mul"):
                if _numeric_stats(values, _stat_fields("char")):
                    yield "char", selectors, 1, key.rsplit("_", 1)[1], values
                    continue
            if key not in _NON_PANEL_KEYS:
                skipped.add((buff["id"], key))
    relics = rogue.get("relics") or ()
    for target in entry.get("random_targets") or ():
        relic_idx = target.get("relic_index")
        feat_idx = target.get("feature_index")
        if (
            type(relic_idx) is not int
            or not 0 <= relic_idx < len(relics)
            or type(feat_idx) is not int
        ):
            skipped.add(
                (
                    target.get("relic_id", "random_targets"),
                    target.get("feature_key", ""),
                )
            )
            continue
        choice = relics[relic_idx]
        item = catalog_collection(catalog.data, "relics").get(choice["id"])
        buffs = (item or {}).get("buffs") or ()
        if not 0 <= feat_idx < len(buffs):
            skipped.add((choice["id"], target.get("feature_key", "")))
            continue
        values = _bb_values(buffs[feat_idx])
        factor = (
            choice.get("layer", 1)
            if target.get("feature_key") == "layer_char_random_target_attribute"
            else 1
        )
        indices = target.get("operator_indices")
        selectors = (
            {"slot_indices": set(indices)}
            if indices is not None
            else {"char": [name.lower() for name in target.get("operators") or ()]}
        )
        muls = {
            k[11:]: v * factor
            for k, v in values.items()
            if k.startswith("multiplier@")
            and k[11:] in _stat_fields("char")
            and isinstance(v, (int, float))
        }
        if muls:
            yield "char", selectors, 1, "mul", muls
        else:
            skipped.add((choice["id"], target.get("feature_key", "")))
    del operators


def _runes(battle_input, details):
    difficulty = (battle_input.get("stage") or {}).get("difficulty") or 1
    runes = []
    for rune in active_level_runes(details, difficulty):
        runes.append(("level_rune", rune))
    generated = (
        (battle_input.get("roguelike") or {}).get("generated_effects") or {}
    ).get("runes") or ()
    for rune in generated:
        runes.append(("generated_rune", rune))
    return runes


def _economy_records(battle_input, details, catalog):
    for source, rune in _runes(battle_input, details):
        yield source, rune, None
    rogue = battle_input.get("roguelike") or {}
    for source, _, buffs, layer in _sources(rogue, catalog):
        for buff in buffs:
            yield source, buff, layer


def build_economy(battle_input, details, catalog):
    options = details["geometry"].get("options")
    if not options:
        return None
    base = {
        "initial_cost": options.get("initialCost"),
        "max_cost": options.get("maxCost"),
        "cost_increase_time": options.get("costIncreaseTime"),
        "character_limit": options.get("characterLimit"),
        "max_life_point": options.get("maxLifePoint"),
    }
    effective = base.copy()
    modifiers = []
    rogue = battle_input.get("roguelike") or {}
    entry = rogue.get("entry") or {}
    if "initial_cost" in entry:
        effective["initial_cost"] = entry["initial_cost"]
        modifiers.append(
            {
                "source": "entry",
                "key": "initial_cost",
                "field": "initial_cost",
                "value": entry["initial_cost"],
            }
        )
    notes = [
        "按符文与入场效果顺序估算，未计停止回费时段、局内条件回费及生命值动态变化。"
    ]
    for source, record, layer in _economy_records(battle_input, details, catalog):
        key = record["key"]
        field = _ECONOMY.get(key)
        if not field:
            if key.startswith("level_") and ("cost" in key or "life_point" in key):
                notes.append(f"未折算 {source} 的 {key}")
            continue
        board = _bb_values(record)
        if board.get("trig_type") or any(k.startswith("selector.") for k in board):
            notes.append(f"未折算有触发或筛选条件的 {source} 的 {key}")
            continue
        value = board.get("value")
        if key.endswith("_mul"):
            value = board.get("scale")
        elif field == "max_cost":
            value = board.get("max_cost", value)
        if key in ("level_init_cost_add_by_layer", "layer_level_char_limit_add"):
            if "stack_by_res" in board:
                amount = _resource_amount(rogue, board["stack_by_res"])
                step = board.get("stack_by_res_cnt")
                layer = (
                    int(amount // step)
                    if amount is not None
                    and isinstance(step, (float, int))
                    and step > 0
                    else None
                )
            value = (
                value * layer
                if layer is not None and isinstance(value, (float, int))
                else None
            )
        current = effective[field]
        if not isinstance(value, (float, int)) or (
            current is None and not key.endswith("_set")
        ):
            notes.append(f"缺少参数，未折算 {source} 的 {key}")
            continue
        if key.endswith("_set"):
            effective[field] = value
        elif key.endswith("_mul"):
            effective[field] *= value
        else:
            effective[field] += value
        modifiers.append({"source": source, "key": key, "field": field, "value": value})
    interval = effective["cost_increase_time"]
    effective["cost_per_second"] = (
        round(1 / interval, 4) if interval and interval > 0 else None
    )
    return {
        "estimated": True,
        "entry_life": {k: rogue.get(k) for k in ("hp", "max_hp", "shield")},
        "base": base,
        "effective": effective,
        "modifiers": modifiers,
        "notes": notes,
    }


def _rune_modifiers(battle_input, details, skipped):
    for source, rune in _runes(battle_input, details):
        key = rune["key"]
        if key in _NON_PANEL_KEYS:
            continue
        values = _bb_values(rune)
        values.pop("rune_alias", None)
        values.pop("filter_map_tag", None)
        selectors = {}
        if (
            isinstance(rune.get("professionMask"), int)
            and rune["professionMask"] != 1023
        ):
            selectors["profession_mask"] = rune["professionMask"]
        if isinstance(rune.get("buildableMask"), int) and rune["buildableMask"] != 3:
            selectors["buildable_mask"] = rune["buildableMask"]
        for field in (
            "char",
            "enemy",
            "enemy_exclude",
            "enemy_level_type",
            "tag",
            "profession",
            "sub_profession",
        ):
            raw = values.pop(field, None)
            if raw is None:
                raw = values.pop("selector." + field, None)
            if isinstance(raw, str) and raw:
                selectors[field] = raw.lower().split("|")
        if _is_trap_only(selectors):
            continue
        if key == "enemy_attribute_mul" and _numeric_stats(
            values, _stat_fields("enemy")
        ):
            yield "enemy", selectors, 1, "scale", values
        elif key == "enemy_attribute_add" and _numeric_stats(
            values, _stat_fields("enemy")
        ):
            yield "enemy", selectors, 1, "add", values
        elif key == "enemy_weight_add" and isinstance(
            values.get("value"), (int, float)
        ):
            yield "enemy", selectors, 1, "add", {"mass": values["value"]}
        elif key == "enemy_attackradius_mul" and isinstance(
            values.get("scale"), (int, float)
        ):
            yield "enemy", selectors, 1, "scale", {"range_radius": values["scale"]}
        elif key == "char_attribute_mul" and _numeric_stats(
            values, _stat_fields("char")
        ):
            yield "char", selectors, 1, "scale", values
        elif key == "char_attribute_add" and _numeric_stats(
            values, _stat_fields("char")
        ):
            yield "char", selectors, 1, "add", values
        elif key == "char_cost_add" and isinstance(values.get("value"), (int, float)):
            yield "char", selectors, 1, "add", {"cost": values["value"]}
        elif key == "char_respawntime_mul" and isinstance(
            values.get("scale"), (int, float)
        ):
            yield "char", selectors, 1, "scale", {"respawn_time": values["scale"]}
        else:
            skipped.add((source, key))


def _modifiers(rogue, catalog, skipped, bound_random_targets=()):
    for source, relic_index, buffs, layer in _sources(rogue, catalog):
        for feat_index, buff in enumerate(buffs):
            if (
                relic_index is not None
                and (relic_index, feat_index) in bound_random_targets
            ):
                continue
            values = _bb_values(buff)
            key = buff["key"]
            if key in _NON_PANEL_KEYS:
                continue
            global_key = None
            if key in ("global_buff_normal", "global_buff_layer"):
                global_key = values.pop("key", None)
            selectors, stats = _extract_selectors(values)
            if _is_trap_only(selectors):
                continue
            if len(stats) + len(selectors) != len(values) or not (
                selectors.keys() <= _KNOWN_SELECTORS
            ):
                skipped.add((source, global_key or key))
                continue
            if key == "global_buff_normal":
                yield from _global_modifier(
                    source, global_key or key, stats, selectors, rogue, skipped
                )
                continue
            if key == "global_buff_layer":
                if (
                    global_key == "rogue_6_enemy_layer_multi"
                    and layer is not None
                    and _numeric_stats(
                        {k: v for k, v in stats.items() if k in _stat_fields("enemy")},
                        _stat_fields("enemy"),
                    )
                ):
                    attrs = {
                        k: v * layer
                        for k, v in stats.items()
                        if k in _stat_fields("enemy")
                    }
                    yield "enemy", selectors, 2, "mul", attrs
                else:
                    skipped.add((source, global_key or key))
                continue
            if key == "char_attribute_final_scaler":
                if _numeric_stats(stats, _stat_fields("char")):
                    yield "char", selectors, 1, "final_scaler", stats
                    continue
            if key == "char_skill_cost_mul" and isinstance(
                stats.get("scale"), (int, float)
            ):
                yield (
                    "char",
                    selectors,
                    1,
                    "skill_cost_mul",
                    {"sp_cost": stats["scale"]},
                )
                continue
            if key in (
                "char_attribute_add",
                "char_attribute_mul",
                "layer_char_attribute_add",
                "layer_char_attribute_mul",
                "enemy_attribute_add",
            ):
                side = "enemy" if key.startswith("enemy_") else "char"
                res_key = stats.pop("stack_by_res", None)
                res_step = stats.pop("stack_by_res_cnt", None)
                if res_key is not None:
                    amount = _resource_amount(rogue, res_key)
                    factor = (
                        int(amount // res_step)
                        if amount is not None
                        and isinstance(res_step, (int, float))
                        and res_step > 0
                        else None
                    )
                else:
                    factor = layer if key.startswith("layer_") else 1
                if factor is not None and _numeric_stats(stats, _stat_fields(side)):
                    yield (
                        side,
                        selectors,
                        1,
                        key.rsplit("_", 1)[1],
                        {k: v * factor for k, v in stats.items()},
                    )
                    continue
            skipped.add((source, key))


def _matches(selectors, identity):
    for key, allowed in selectors.items():
        if key == "slot_indices":
            if identity.get("slot_index") not in allowed:
                return False
        elif key == "emergency_only":
            if bool(allowed) and not identity.get("emergency"):
                return False
        elif key == "profession_mask":
            bit = identity.get("profession_bit")
            if bit is None or not (allowed & bit):
                return False
        elif key == "buildable_mask":
            bit = identity.get("buildable_bit")
            if bit is None or not (allowed & bit):
                return False
        elif key == "side":
            if identity.get("side") not in allowed and "all" not in allowed:
                return False
        elif key == "enemy_exclude":
            if identity.get("enemy") in allowed:
                return False
        elif key == "profession" and "enemy" in identity:
            if set(allowed) != set(ENEMY_PROFESSIONS.split("|")):
                return False
        elif key == "tag":
            if set(allowed).isdisjoint(identity.get("tags", ())):
                return False
        elif identity.get(key) not in allowed:
            return False
    return True


def _apply_stage(values, add_map, mul_map, scale_map, final_map, *, round_ints):
    result = {}
    for field, value in values.items():
        if value is None:
            result[field] = None
            continue
        adjusted = (
            (value + round(add_map[field], 6))
            * round(1 + mul_map[field], 6)
            * round(scale_map[field], 6)
            * round(final_map[field], 6)
        )
        if round_ints and field in _CHAR_INT_FIELDS:
            result[field] = round(adjusted)
        else:
            result[field] = round(adjusted, 6)
    return result


def _apply(base, identity, modifiers):
    side = "enemy" if "enemy" in identity else "char"
    stages = {
        1: (
            defaultdict(float),
            defaultdict(float),
            defaultdict(lambda: 1.0),
            defaultdict(lambda: 1.0),
        ),
        2: (
            defaultdict(float),
            defaultdict(float),
            defaultdict(lambda: 1.0),
            defaultdict(lambda: 1.0),
        ),
    }
    skill_cost_scale = 1.0
    for target, selectors, stage, operation, stats in modifiers:
        if side != target or not _matches(selectors, identity):
            continue
        if operation == "skill_cost_mul":
            skill_cost_scale *= stats.get("sp_cost", 1.0)
            continue
        add_map, mul_map, scale_map, final_map = stages[stage]
        for name, value in stats.items():
            field = _normalize_stat(name)
            if operation == "scale":
                scale_map[field] *= value
            elif operation == "mul":
                mul_map[field] += value
            elif operation == "final_scaler":
                final_map[field] *= 1 + value
            else:
                add_map[field] += value
    stage1 = _apply_stage(base, *stages[1], round_ints=(side == "char"))
    result = _apply_stage(stage1, *stages[2], round_ints=False)
    if side == "char" and result.get("cost") is not None:
        result["cost"] = max(0, result["cost"])
    if side == "enemy" and result.get("mass") is not None:
        result["mass"] = max(0.0, result["mass"])
    result["attack_interval"] = panel_interval(result)
    return result, skill_cost_scale


def panel_interval(stats):
    base, speed = stats.get("base_attack_time"), stats.get("attack_speed")
    if base and base > 0 and speed and speed > 0:
        return round(base * 100 / speed, 4)
    return None


def _enemy(row, modifiers):
    base = {name: row.get(name) for name in _ENEMY_FIELDS}
    if row.get("range_radius") is not None and row["range_radius"] >= 0:
        base["range_radius"] = row["range_radius"]
    identity = {
        "side": "enemy",
        "enemy": row["id"].lower(),
        "enemy_level_type": {0: "normal", 1: "elite", 2: "boss"}.get(
            row.get("class_type") or 0
        ),
        "tags": [tag.lower() for tag in row.get("tags") or () if isinstance(tag, str)],
    }
    adjusted, _ = _apply(base, identity, modifiers)
    result = {
        **row,
        "base": {name: row.get(name) for name in _ENEMY_FIELDS},
        **adjusted,
        "is_boss": identity["enemy_level_type"] == "boss",
        "mode_count": row.get("mode_count"),
    }
    return result


def _template(range_id, ranges):
    template = ranges.get(range_id, {})
    return {
        "range_id": range_id,
        "range_direction": template.get("direction"),
        "attack_range_tiles": template.get("grids"),
    }


_SKILL_TYPES = {0: "passive", 1: "manual", 2: "auto"}
_DURATION_TYPES = {0: "none", 1: "ammo"}
_SP_TYPES = {
    1: "time",
    2: "attack",
    4: "taken_damage",
    8: "passive",
}


def _duration_mode(duration_type, duration):
    if duration_type == 1:
        return "ammo"
    if duration is None:
        return None
    if duration < 0:
        return "infinite"
    if duration == 0:
        return "instant"
    return "timed"


def _skill(operator, catalog, ranges, skill_cost_scale=1.0):
    if not operator["skill_id"]:
        return None
    skill = catalog_collection(catalog.data, "skills")[operator["skill_id"]]
    row = skill["levels"][operator["skill_level"] - 1]
    result = skill_parameters(row, skill_cost_scale)
    return {
        "id": operator["skill_id"],
        "level": operator["skill_level"],
        **result,
        **_template(row.get("rangeId"), ranges),
    }


def skill_parameters(row, skill_cost_scale=1.0):
    sp = row.get("spData") or {}
    base_sp_cost = sp.get("spCost")
    sp_cost = (
        math.floor(base_sp_cost * skill_cost_scale + 1e-6)
        if base_sp_cost is not None and skill_cost_scale != 1.0
        else base_sp_cost
    )
    raw_desc = row.get("description")
    rendered_desc = (
        render_description(raw_desc, row.get("blackboard"))["text"]
        if isinstance(raw_desc, str)
        else None
    )
    skill_type_code = row.get("skillType")
    duration_type_code = row.get("durationType")
    sp_type_code = sp.get("spType")
    duration = row.get("duration")
    result = {
        "name": row["name"],
        "description": rendered_desc,
        "skill_type": _SKILL_TYPES.get(skill_type_code, "unknown")
        if skill_type_code is not None
        else None,
        "duration_type": _DURATION_TYPES.get(duration_type_code, "unknown")
        if duration_type_code is not None
        else None,
        "duration_mode": _duration_mode(duration_type_code, duration),
        "is_ammo": duration_type_code == 1,
        "can_manual_stop": any(
            phrase in (rendered_desc or "")
            for phrase in (
                "手动停止",
                "手动关闭",
                "主动关闭",
                "随时停止",
                "主动停止",
                "手动结束",
            )
        ),
        "ammo_count": next(
            (
                item.get("value")
                for item in row.get("blackboard") or []
                if item.get("key", "").split("@")[-1] in {"trigger_time", "ammo"}
            ),
            None,
        )
        if duration_type_code == 1
        else None,
        "has_overload": isinstance(rendered_desc, str) and "过载" in rendered_desc,
        "initial_sp": sp.get("initSp"),
        "sp_cost": sp_cost,
        "sp_type": sp_type_code,
        "sp_type_name": _SP_TYPES.get(sp_type_code, "unknown")
        if sp_type_code is not None
        else None,
        "max_charges": sp.get("maxChargeTime"),
        "sp_increment": sp.get("increment"),
        "duration": duration,
        "blackboard": row.get("blackboard"),
    }
    if base_sp_cost != sp_cost:
        result["base_sp_cost"] = base_sp_cost
    return result


def _talents(entry, operator):
    dev_op = {
        "phase": operator["phase"],
        "level": operator["level"],
        "potential": operator["potential_rank"] + 1,
    }
    talents = []
    for index, bundle in enumerate(entry.get("talents") or ()):
        candidates = _eligible_candidates(bundle, dev_op)
        if not candidates or candidates[-1].get("isHideTalent"):
            continue
        candidate = candidates[-1]
        talents.append(
            {
                "index": index,
                "name": candidate.get("name") or f"天赋{index + 1}",
                "description": render_description(
                    candidate.get("description"), candidate.get("blackboard")
                )["text"],
                "blackboard": candidate.get("blackboard") or [],
                "token_key": candidate.get("tokenKey"),
            }
        )
    return talents


def _trust(operator, catalog):
    return next(
        (
            int(percent)
            for percent, row in catalog.data["favor"]["by_percent"].items()
            if row["battle_phase"] == operator["favor_battle_phase"]
        ),
        None,
    )


def _attributes(operator, entry, catalog):
    trust = _trust(operator, catalog)
    modules = []
    if selected := operator.get("module"):
        module = catalog_collection(catalog.data, "modules")[selected["id"]]
        phase = next(
            row
            for row in module["battle_data"]["phases"]
            if row["equipLevel"] == selected["level"]
        )
        attributes = [
            {"name": item["key"], "value": item["value"]}
            for item in phase.get("attributeBlackboard") or ()
        ]
        modules.append(
            {
                "id": selected["id"],
                "levels": [
                    {
                        "level": selected["level"],
                        "allowed": True,
                        "attributes": attributes,
                    }
                ],
            }
        )
    return operator_attributes(
        {**operator, "trust": trust, "potential": operator["potential_rank"] + 1},
        entry,
        catalog,
        modules,
    )


def _options(operator, catalog, ranges, scale):
    from .battle_configuration import ConfigurationError, _module
    from .descriptions import operator_details
    from .operator_profiles import tier_fields

    tier = operator["skill_level"]
    selected = {
        "id": operator["id"],
        "template_id": operator["template_id"],
        "phase": operator["phase"],
        "level": operator["level"],
        "potential": operator["potential_rank"] + 1,
        "trust": _trust(operator, catalog),
        "skill_index": operator["skill_index"] + 1 if operator["skill_id"] else None,
        **tier_fields(tier),
        "module": operator.get("module"),
    }
    details = operator_details(selected, catalog, archive=True)
    skills = []
    for skill in details["skills"]:
        if any(row["tier"] == tier and row["allowed"] for row in skill["levels"]):
            info = _skill(
                {"skill_id": skill["id"], "skill_level": tier}, catalog, ranges, scale
            )
            skills.append({"index": skill["index"], **info})
    modules = []
    for module in details["modules"]:
        levels = []
        for row in module["levels"]:
            if not row["allowed"]:
                continue
            if module["special"]:
                # Archive eligibility includes equipment for other game modes.
                choice = {"id": module["id"], "level": row["level"]}
                try:
                    _module(
                        {**selected, "module": choice},
                        entry_for(catalog, selected["id"], selected["template_id"]),
                        catalog,
                        "operator",
                    )
                except ConfigurationError:
                    continue
            levels.append(row)
        if levels:
            equipped_mod = selected.get("module")
            modules.append(
                {
                    "module_id": module["id"],
                    "name": module["name"],
                    "is_special": bool(module["special"]),
                    "equipped": bool(
                        equipped_mod and equipped_mod.get("id") == module["id"]
                    ),
                    "max_level": max(row["level"] for row in levels),
                    "levels": levels,
                }
            )
    return {
        "id": selected["id"],
        "template_id": selected["template_id"],
        "name": details["name"],
        "equipped_module": selected.get("module"),
        "skills": skills,
        "modules": modules,
    }


def _operator(
    operator, slot_index, emergency, catalog, modifiers, ranges, roster_options=None
):
    entry = entry_for(catalog, operator["id"], operator["template_id"])
    attrs = _attributes(operator, entry, catalog)
    base = {
        "hp" if key == "max_hp" else key: attrs.get(name)
        for name, key in FIELDS.values()
    }
    sub_prof = entry.get("subProfessionId")
    identity = {
        "side": "ally",
        "slot_index": slot_index,
        "emergency": emergency,
        "char": operator["id"].lower(),
        "profession": _PROFESSIONS.get(entry["profession"]),
        "profession_bit": entry.get("profession"),
        "sub_profession": sub_prof.lower() if isinstance(sub_prof, str) else None,
        "buildable": {1: "melee", 2: "ranged"}.get(entry.get("position")),
        "buildable_bit": entry.get("position"),
    }
    adjusted, skill_cost_scale = _apply(base, identity, modifiers)
    if roster_options is not None:
        roster_options.append(_options(operator, catalog, ranges, skill_cost_scale))
    raw_trait = entry.get("description")
    trait_desc = (
        render_description(raw_trait, None)["text"]
        if isinstance(raw_trait, str)
        else None
    )
    return {
        "id": operator["id"],
        "template_id": operator["template_id"],
        "name": entry["name"],
        "profession": identity["profession"],
        "sub_profession": identity["sub_profession"],
        "trait_description": trait_desc,
        "base": base,
        **adjusted,
        "issue": attrs.get("issue"),
        **_template(entry["phases"][operator["phase"]].get("rangeId"), ranges),
        "skill": _skill(operator, catalog, ranges, skill_cost_scale),
        "talents": _talents(entry, operator),
    }


def build_panels(battle_input, details, catalog, *, roster_options=None):
    snapshot = battle_input or {}
    rogue = snapshot.get("roguelike") or {}
    skipped = set()
    bound_random = {
        (target.get("relic_index"), target.get("feature_index"))
        for target in (rogue.get("entry") or {}).get("random_targets") or ()
    }
    modifiers = [
        *_modifiers(rogue, catalog, skipped, bound_random),
        *_bound_modifiers(rogue, catalog, skipped),
        *_rune_modifiers(snapshot, details, skipped),
    ]
    emergency_counts = Counter(
        (rogue.get("entry") or {}).get("emergency_operators") or ()
    )
    operators = []
    for index, op in enumerate(snapshot.get("operators", ())):
        base_id = op.get("base_id") or op["id"]
        is_emergency = emergency_counts[base_id] > 0
        if is_emergency:
            emergency_counts[base_id] -= 1
        operators.append(
            _operator(
                op,
                index,
                is_emergency,
                catalog,
                modifiers,
                details.get("ranges", {}),
                roster_options,
            )
        )
    return {
        "estimated": True,
        "scope": "按关卡覆盖、激活符文、干员养成、定向绑定及可静态识别的入场与动态资源效果估算。已附带干员已解锁天赋与原版首领阶段数（缺省材料时为 null）；未计局内条件触发效果。范围格保留原表的相对坐标和朝向，缺失时为 null。",
        "range_templates_available": bool(details.get("ranges")),
        "unmodeled_effects": [
            {"source": source, "key": key} for source, key in sorted(skipped)
        ],
        "enemies": [_enemy(row, modifiers) for row in details["enemies"]],
        "operators": operators,
    }
