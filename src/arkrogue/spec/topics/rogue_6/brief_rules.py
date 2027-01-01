"""Topic-specific pre-battle briefing modifier rules for Black Forest."""

BRIEF_RESOURCE_FIELDS = {
    "rogue_6_gold": "gold",
    "rogue_6_shield": "shield",
}


def _scrap_inventory(rogue):
    topic_entry = rogue.get("topic_entry") or {}
    scraps = topic_entry.get("scrap_inventory")
    if scraps is None:
        scraps = topic_entry.get("scraps") or {}
    return scraps


def _relic_layer_sum(rogue, relic_id):
    return sum(
        choice.get("layer") or 0
        for choice in rogue.get("relics") or ()
        if choice and choice.get("id") == relic_id
    )


def _numeric_stats(stats, allowed):
    return (
        bool(stats)
        and set(stats) <= allowed
        and all(isinstance(v, (int, float)) for v in stats.values())
    )


def brief_global_modifiers(
    buff_kind,
    global_key,
    stats,
    selectors,
    rogue,
    layer,
    *,
    char_fields,
    enemy_fields,
):
    """Map Black Forest global buff keys to panel modifiers.

    Returns ``None`` if ``global_key`` is not owned by this topic, or a list
    (possibly empty) once handled so callers do not mark it as skipped.
    """
    if buff_kind == "global_buff_normal":
        if global_key == "rogue_6_enemy_hp_savage" and isinstance(
            stats.get("max_hp"), (int, float)
        ):
            return [("enemy", selectors, 2, "mul", {"max_hp": stats["max_hp"]})]
        if global_key == "rogue_6_relic_inventory":
            count = int(_scrap_inventory(rogue).get("count") or 0)
            attrs = {
                k: v * count
                for k, v in stats.items()
                if k in char_fields and isinstance(v, (int, float))
            }
            if attrs:
                return [("char", selectors, 2, "mul", attrs)]
            return None
        if global_key == "rogue_6_relic_inventory_value":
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
                    if k in char_fields and isinstance(v, (int, float))
                }
                if attrs:
                    return [("char", selectors, 2, "mul", attrs)]
            return None
        if global_key == "rogue_6_relic_inventory_cost":
            scraps = _scrap_inventory(rogue)
            free = max(0, int(scraps.get("limit") or 0) - int(scraps.get("count") or 0))
            req = stats.get("cnt")
            val = stats.get("value")
            if isinstance(req, (int, float)) and isinstance(val, (int, float)):
                if free >= req:
                    return [("char", selectors, 2, "add", {"cost": val})]
                return []
            return None
        if global_key == "rogue_6_relic_employ":
            attrs = {
                k: v
                for k, v in stats.items()
                if k in char_fields and isinstance(v, (int, float))
            }
            if attrs:
                return [
                    (
                        "char",
                        {**selectors, "emergency_only": True},
                        2,
                        "mul",
                        attrs,
                    )
                ]
            return None
        if global_key == "rogue_6_from_other_layer" and isinstance(
            stats.get("magic_resistance_layer"), (int, float)
        ):
            layers = _relic_layer_sum(rogue, "rogue_6_relic_fight_30")
            return [
                (
                    "char",
                    selectors,
                    2,
                    "add",
                    {"magic_resistance": stats["magic_resistance_layer"] * layers},
                )
            ]
        return None

    if buff_kind == "global_buff_layer":
        if global_key == "rogue_6_enemy_layer_multi" and layer is not None:
            enemy_stats = {k: v for k, v in stats.items() if k in enemy_fields}
            if _numeric_stats(enemy_stats, enemy_fields):
                attrs = {k: v * layer for k, v in enemy_stats.items()}
                return [("enemy", selectors, 2, "mul", attrs)]
        return None

    return None
