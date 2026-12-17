"""Describe the original battle inputs consumed by relics."""

from arkrogue.spec.battle_configuration import catalog_collection

LAYER_BATTLE_KEYS = frozenset(
    {
        "global_buff_layer",
        "layer_char_attribute_add",
        "layer_char_attribute_mul",
        "layer_char_attribute_final_scaler",
        "layer_char_random_target_attribute",
        "level_init_cost_add_by_layer",
    }
)

_LAYER_SOURCE_LABELS = {
    "layer_battle_get_candle": "通过作战成为伺烛客次数",
    "layer_pass_sky_battle": "岁兽残识战斗/祸乱完成次数",
    "layer_select_choice": "事件升级层数",
    "layer_copper_owned": "钱盒内对应通宝数量",
    "layer_copper_draw": "累计投钱叠层数",
    "layer_teleport_in": "已进入岁兽残识次数",
    "layer_item_cost": "累计损失目标生命次数",
    "layer_after_battle_data": "战斗胜利叠层数",
    "layer_after_perfect_battle": "无漏战斗叠层数",
    "layer_pass_stage": "已完成指定作战次数",
    "layer_zone_end_battle": "追猎/区域终战叠层数",
    "layer_zone_in_up_elite_down": "获得后已进入区域次数",
}


def _blackboard_map(buff):
    return {
        pair["key"]: pair.get("valueStr")
        if pair.get("valueStr") is not None
        else pair.get("value")
        for pair in buff.get("blackboard") or ()
        if isinstance(pair, dict) and pair.get("key")
    }


def _infer_layer_meta(buffs):
    has_layer_battle = False
    state_driven = False
    max_values = []
    source_label = None
    for buff in buffs:
        key = buff.get("key") or ""
        bb = _blackboard_map(buff)
        if key in LAYER_BATTLE_KEYS:
            has_layer_battle = True
            if bb.get("stack_by_res"):
                state_driven = True
        if key in _LAYER_SOURCE_LABELS and source_label is None:
            source_label = _LAYER_SOURCE_LABELS[key]
        for limit_key in ("max", "max_stack_cnt"):
            raw = bb.get(limit_key)
            if isinstance(raw, (int, float)) and raw > 0 and raw == int(raw):
                max_values.append(int(raw))
    if not has_layer_battle:
        return {}
    if state_driven:
        return {"state_driven": True}
    meta = {"counter": source_label or "已累计层数"}
    if max_values:
        meta["layer_max"] = min(max_values)
    return meta


def relic_inputs(catalog, *, rules=None, relic_ids=None):
    relics = catalog_collection(catalog.data, "relics")
    entries = (
        relics.items()
        if relic_ids is None
        else [(key, relics[key]) for key in dict.fromkeys(relic_ids)]
    )
    if not entries:
        return {}
    bindings = {
        row.get("outerName") or row.get("name"): key
        for key, row in catalog.data.get("theme_inputs", {})
        .get("charBuffData", {})
        .items()
    }
    result = {}
    for key, row in entries:
        buffs = row.get("buffs", [])
        features = {b["key"] for b in buffs}
        binding = bindings.get(row["name"])
        inferred = _infer_layer_meta(buffs)
        entry = {
            "binding": binding,
            "random_target": bool(
                features
                & {"char_random_target_attribute", "layer_char_random_target_attribute"}
            ),
            "history_only": bool(
                features
                & {"layer_node_in", "layer_meet_node_types", "relic_layer_reward"}
            ),
            "zone_into_buff": "zone_into_buff" in features,
            **inferred,
        }
        if rules:
            for field, value in (rules(row, binding) or {}).items():
                if field == "state_driven":
                    entry[field] = bool(entry.get("state_driven")) or bool(value)
                elif field == "counter":
                    if value:
                        entry[field] = value
                    elif "counter" not in entry:
                        entry[field] = None
                else:
                    entry[field] = value
        result[key] = entry
    return result
