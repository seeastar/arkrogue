"""Shared dynamic effect estimators for relics and topic-specific buffs."""

_BB_STAT_LABELS = (
    ("attack_speed", "攻击速度", False),
    ("atk", "攻击力", True),
    ("def", "防御力", True),
    ("max_hp", "生命值", True),
    ("magic_resistance", "法术抗性", False),
)

_RESOURCE_KEYS = {
    "rogue_1_gold": ("gold", "源石锭"),
    "rogue_2_gold": ("gold", "源石锭"),
    "rogue_3_gold": ("gold", "源石锭"),
    "rogue_4_gold": ("gold", "源石锭"),
    "rogue_4_fragment": ("fragment_count", "构想"),
    "rogue_5_gold": ("gold", "源石锭"),
    "rogue_6_gold": ("gold", "源石锭"),
    "rogue_5_shield": ("shield", "护盾"),
    "rogue_6_shield": ("shield", "护盾"),
}


def _bb_values(buff):
    return {
        row["key"]: (
            row["valueStr"] if row.get("valueStr") is not None else row.get("value")
        )
        for row in (buff.get("blackboard") or ())
        if isinstance(row, dict) and row.get("key")
    }


def _step_from_blackboard(buffs):
    for key in ("stack_by_res_cnt", "count", "step", "gold", "unit", "value"):
        for buff in buffs or ():
            for row in buff.get("blackboard") or ():
                if (
                    isinstance(row, dict)
                    and row.get("key") == key
                    and isinstance(row.get("value"), (int, float))
                    and row["value"] > 0
                ):
                    return row["value"]
    return None


def _resource_from_blackboard(buffs):
    for buff in buffs or ():
        bb = _bb_values(buff)
        res = bb.get("stack_by_res")
        if isinstance(res, str) and res in _RESOURCE_KEYS:
            return _RESOURCE_KEYS[res]
    return ("gold", "源石锭")


def _format_stat(label, value, is_percent):
    if is_percent:
        return f"{label} {round(value * 100, 4):+g}%"
    return f"{label} {round(value, 4):+g}"


def _format_scaled_blackboard(buffs, stacks):
    parts = []
    for buff in buffs or ():
        key = buff.get("key") or ""
        bb = {
            row.get("key"): row.get("value")
            for row in (buff.get("blackboard") or ())
            if isinstance(row, dict) and isinstance(row.get("value"), (int, float))
        }
        if key == "level_init_cost_add_by_layer":
            per_stack = bb.get("value")
            if per_stack:
                parts.append(f"初始部署费用 {round(per_stack * stacks, 4):+g}")
            continue
        for stat_key, label, default_percent in _BB_STAT_LABELS:
            if stat_key in bb and bb[stat_key]:
                per_unit = bb[stat_key]
                val = per_unit * stacks
                if key in {"char_attribute_add", "layer_char_attribute_add"}:
                    is_pct = False
                elif key in {"char_attribute_mul", "layer_char_attribute_mul"}:
                    is_pct = True
                else:
                    is_pct = default_percent and abs(per_unit) <= 2
                parts.append(_format_stat(label, val, is_pct))
    return "、".join(parts)


def estimate_relic_effect(item, relic_input, rogue):
    """Estimate dynamic relic bonus from settled entry state and original blackboard."""
    if not isinstance(relic_input, dict):
        return None
    buffs = item.get("buffs") or ()
    entry = rogue.get("entry") or {}
    topic_entry = rogue.get("topic_entry") or {}
    scraps = topic_entry.get("scrap_inventory")
    if scraps is None:
        scraps = topic_entry.get("scraps") or {}

    if relic_input.get("state_driven"):
        res_field, res_label = _resource_from_blackboard(buffs)
        amount = rogue.get(res_field)
        if amount is None:
            amount = topic_entry.get(res_field)
        if amount is None:
            amount = entry.get(res_field) or 0
        amount = int(amount)
        step = _step_from_blackboard(buffs)
        if step:
            stacks = int(amount // step)
            bonus = _format_scaled_blackboard(buffs, stacks)
            if bonus:
                return f"当前 {amount} {res_label}（{stacks} 档）→ 预计 {bonus}"
        return f"按当前入场{res_label}（{amount}）实时结算"

    inventory = relic_input.get("inventory")
    if inventory == "count":
        count = int(scraps.get("count") or 0)
        bonus = _format_scaled_blackboard(buffs, count)
        return (
            f"当前零件总数 {count} → 预计 {bonus}"
            if bonus
            else f"按当前零件总数（{count}）实时结算"
        )
    if inventory == "free":
        limit = int(scraps.get("limit") or 0)
        count = int(scraps.get("count") or 0)
        free = max(0, limit - count)
        bonus = _format_scaled_blackboard(buffs, free)
        return (
            f"当前零件空余格数 {free} → 预计 {bonus}"
            if bonus
            else f"按当前零件空余格数（{free}）实时结算"
        )
    if inventory == "value":
        value = int(scraps.get("value") or 0)
        step = _step_from_blackboard(buffs)
        if step:
            stacks = int(value // step)
            bonus = _format_scaled_blackboard(buffs, stacks)
            if bonus:
                return f"当前零件估值 {value}（{stacks} 档）→ 预计 {bonus}"
        return f"按当前零件总估值（{value}）实时结算"
    return None


def estimate_copper_effect(extra_def, layer, rogue):
    """Estimate dynamic bonus for a Sui copper/gild extra buff definition."""
    if not isinstance(extra_def, dict):
        return None
    buffs = extra_def.get("buffs") or ()
    if not buffs:
        return None

    # 1. Resource-driven copper buffs (e.g. 花-火上之灶 gold, 花-平沙之盾 shield)
    for buff in buffs:
        bb = _bb_values(buff)
        res = bb.get("stack_by_res")
        if isinstance(res, str) and res in _RESOURCE_KEYS:
            res_field, res_label = _RESOURCE_KEYS[res]
            entry = rogue.get("entry") or {}
            amount = rogue.get(res_field)
            if amount is None:
                amount = entry.get(res_field) or 0
            amount = int(amount)
            step = _step_from_blackboard((buff,))
            if step:
                stacks = int(amount // step)
                bonus = _format_scaled_blackboard((buff,), stacks)
                if bonus:
                    return f"当前 {amount} {res_label}（{stacks} 档）→ 预计 {bonus}"
            return f"按当前入场{res_label}（{amount}）实时结算"

    # 2. Layer-scaled copper buffs (e.g. 衡-志欲遂, 花-武人之争, 厉-寒窗志, 厉-左秉烛)
    has_layer_attr = any(
        (b.get("key") or "") in {"layer_char_attribute_add", "layer_char_attribute_mul"}
        for b in buffs
    )
    if not has_layer_attr:
        return None

    max_layer = None
    for buff in buffs:
        if buff.get("key") == "copper_unlock_layer":
            bb = _bb_values(buff)
            raw_max = bb.get("max")
            if isinstance(raw_max, (int, float)) and raw_max > 0:
                max_layer = int(raw_max)
                break

    effective = int(layer)
    if max_layer is not None:
        effective = min(effective, max_layer)

    add_totals = {}
    mul_totals = {}
    for buff in buffs:
        key = buff.get("key") or ""
        bb = {
            row.get("key"): row.get("value")
            for row in (buff.get("blackboard") or ())
            if isinstance(row, dict) and isinstance(row.get("value"), (int, float))
        }
        if key == "char_attribute_add":
            for stat_key, _, _ in _BB_STAT_LABELS:
                if stat_key in bb and bb[stat_key]:
                    add_totals[stat_key] = add_totals.get(stat_key, 0.0) + bb[stat_key]
        elif key == "layer_char_attribute_add":
            for stat_key, _, _ in _BB_STAT_LABELS:
                if stat_key in bb and bb[stat_key]:
                    add_totals[stat_key] = (
                        add_totals.get(stat_key, 0.0) + bb[stat_key] * effective
                    )
        elif key == "char_attribute_mul":
            for stat_key, _, _ in _BB_STAT_LABELS:
                if stat_key in bb and bb[stat_key]:
                    mul_totals[stat_key] = mul_totals.get(stat_key, 0.0) + bb[stat_key]
        elif key == "layer_char_attribute_mul":
            for stat_key, _, _ in _BB_STAT_LABELS:
                if stat_key in bb and bb[stat_key]:
                    mul_totals[stat_key] = (
                        mul_totals.get(stat_key, 0.0) + bb[stat_key] * effective
                    )

    parts = []
    for stat_key, label, _ in _BB_STAT_LABELS:
        if stat_key in add_totals:
            parts.append(_format_stat(label, add_totals[stat_key], False))
        if stat_key in mul_totals:
            parts.append(_format_stat(label, mul_totals[stat_key], True))
    if not parts:
        return None
    limit_note = (
        f"（上限 {max_layer} 层）" if max_layer is not None and max_layer < 900 else ""
    )
    return f"当前 {effective} 层{limit_note}→ 预计 {'、'.join(parts)}"
