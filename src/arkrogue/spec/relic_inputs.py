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


_EXPLORATION_ONLY_KEYS = frozenset(
    {
        "immediate_reward",
        "immediate_cost",
        "up_reward",
        "gain_on_perfect",
        "force_path_gen",
        "map_gen_delta",
        "map_gen_change_zone",
        "unlock_node",
        "set_force_reroll_type",
        "disaster_rate_up",
        "change_fragment_type_weight",
        "immediate_reward_on_collection_complete",
        "ban_buff",
        "push_message",
        "scrap_broken_on_use",
        "battle_fail_protect",
        "default_boss_set",
        "change_stage",
        "set_dynamic_param",
        "layer_node_in",
        "layer_meet_node_types",
        "relic_layer_reward",
        "change_reward",
        "copper_exchange",
        "copper_exchange_cond",
        "copper_layer_reward",
        "copper_unlock_layer",
        "copper_gain_count_down",
        "copper_clear_count_down",
        "copper_pop_out_prob",
        "shop_discount_rarity",
        "battle_extra_drop",
        "battle_extra_reward",
        "node_finish_reward",
        "node_finish_cost",
        "unlock_system",
        "set_choice_dynamic_param",
        "set_force_reroll_type_copper",
        "extra_gain_on_gain_add",
        "convert_a_to_b",
        "gift_on_sacrifice",
        "gift_on_buy",
        "expedition_extra_pool_reward",
        "secret_into_reward_once",
        "player_level_up",
        "count_a_extra_b",
    }
)

_HIDDEN_GROUP_KEYS = frozenset(
    {
        "level_hidden_group_enable",
        "level_hidden_group_disable",
    }
)

_ZONE_OR_NODE_KEYS = frozenset(
    {
        "layer_portal_change_layer",
        "spzone_battle_temp_char",
        "zone_into_reward",
    }
)

RELIC_STATUS_LABELS = {
    "active": "本场直接生效",
    "needs_target": "需指定受益干员",
    "needs_history": "需填写历史层数或资源",
    "needs_hidden_group": "依赖地图隐藏组",
    "needs_zone_or_node": "依赖特定区域或节点",
    "exploration_or_settlement": "仅探索或战后结算",
    "unverified": "已接入待实测",
    "unimplemented": "战斗效果未接入",
}


def has_battle_effect(item):
    """Return whether a relic or extra buff definition carries any in-battle effect."""
    buffs = (item or {}).get("buffs") or ()
    keys = {b.get("key") for b in buffs if isinstance(b, dict) and b.get("key")}
    if not keys:
        return False
    non_explore_keys = keys - _EXPLORATION_ONLY_KEYS
    if not non_explore_keys:
        return False
    if non_explore_keys == {"char_attribute_mul"} and all(
        all((p.get("value") or 0) == 0 for p in (b.get("blackboard") or ()))
        for b in buffs
        if b.get("key") == "char_attribute_mul"
    ):
        return False
    return True


def classify_relic_status(item, relic_meta, rogue, *, stage_details=None):
    """Classify how a selected relic takes effect in the current single battle."""
    buffs = item.get("buffs") or ()
    keys = {b.get("key") for b in buffs if isinstance(b, dict) and b.get("key")}
    entry = (rogue or {}).get("entry") or {}
    exploration = (rogue or {}).get("exploration") or {}

    if not has_battle_effect(item):
        return "exploration_or_settlement", RELIC_STATUS_LABELS[
            "exploration_or_settlement"
        ]

    non_explore_keys = keys - _EXPLORATION_ONLY_KEYS

    if isinstance(relic_meta, dict):
        binding = relic_meta.get("binding")
        if binding:
            bound_ids = {row.get("id") for row in (entry.get("char_buffs") or ())}
            if binding not in bound_ids:
                return "needs_target", RELIC_STATUS_LABELS["needs_target"]
        if relic_meta.get("random_target"):
            target_relics = {
                row.get("relic_id") for row in (entry.get("random_targets") or ())
            }
            if item.get("id") not in target_relics:
                return "needs_target", "随机受益干员（可指定）"
        if relic_meta.get("zone_into_buff") and "zone_into_visits" not in exploration:
            return "needs_history", RELIC_STATUS_LABELS["needs_history"]
        if relic_meta.get("counter") or relic_meta.get("state_driven"):
            return "needs_history", RELIC_STATUS_LABELS["needs_history"]

    if keys & _ZONE_OR_NODE_KEYS:
        if "spzone_battle_temp_char" in keys:
            return "needs_zone_or_node", RELIC_STATUS_LABELS["needs_zone_or_node"]
        if "layer_portal_change_layer" in keys and not exploration.get("zone_id"):
            return "needs_zone_or_node", RELIC_STATUS_LABELS["needs_zone_or_node"]
        if "zone_into_reward" in keys and not exploration.get("zone_id"):
            return "needs_zone_or_node", RELIC_STATUS_LABELS["needs_zone_or_node"]

    # Pure hidden-group toggle relics (no direct combat stat buff).
    if non_explore_keys <= _HIDDEN_GROUP_KEYS:
        return "needs_hidden_group", RELIC_STATUS_LABELS["needs_hidden_group"]

    return "active", RELIC_STATUS_LABELS["active"]
