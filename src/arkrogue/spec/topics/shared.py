"""Validate shared single-battle inputs before applying topic rules."""

from arkrogue.spec.battle_configuration import catalog_collection

from collections import Counter
import copy

from arkrogue.spec.battle_configuration import (
    ConfigurationError,
    ENTRY_SCHEMA,
    INT32_MAX,
    _object,
    _reference,
    _integer,
    _list,
    operator_input,
    repeatable_operator,
)


ENTRY_PATH = "configuration.roguelike.entry"


ACTIVE_TOOL_FIELD = (
    "/topic/active_tool",
    "战术道具",
    "战术道具",
    "exploration.active_tools",
    "可选择一件战术道具。藏品、通宝和关卡提供的装置独立生效。",
)


def _item(selected, entries, path, *, squad=False, direct_band=False):
    _object(selected, ("id", "layer"), path)
    item = _reference(selected["id"], entries, path + ".id")
    _integer(selected["layer"], path + ".layer")
    result = {
        "id": selected["id"],
        "layer": selected["layer"],
        "features": copy.deepcopy(item["buffs"]),
    }
    if squad:
        if item["band_ref"] is None and not direct_band:
            raise ConfigurationError(f"{path} 缺少原版 BAND 映射")
        result["relic_id"] = (item["band_ref"] or {"itemId": item["id"]})["itemId"]
    return result


def validate_header(configuration, catalog, *, optional):
    _object(
        configuration,
        ("schema", "material_version", "operators", "roguelike"),
        "configuration",
        optional=optional,
    )
    if configuration["schema"] != ENTRY_SCHEMA:
        raise ConfigurationError(
            "configuration.schema 不受支持",
            code="configuration.schema_unsupported",
            path="schema",
        )
    if configuration["material_version"] != catalog.data["material_version"]:
        raise ConfigurationError(
            "配置与正式内容目录的材料版本不一致",
            code="configuration.material_mismatch",
            path="material_version",
        )


def shared_inputs(
    configuration, catalog, *, optional=("entry", "topic_options"), direct_band=False
):
    _list(configuration["operators"], "configuration.operators")
    if not configuration["operators"]:
        raise ConfigurationError(
            "configuration.operators 不能为空；当前 Player 要求至少一名干员"
        )
    operators, seen = [], set()
    for index, selected in enumerate(configuration["operators"]):
        path = f"configuration.operators[{index}]"
        operator = operator_input(selected, catalog, path)
        if operator["base_id"] in seen and not repeatable_operator(
            operator["base_id"], catalog
        ):
            raise ConfigurationError(f"{path} 重复配置同一基础干员或其模板")
        seen.add(operator["base_id"])
        operators.append(operator)
    rogue = configuration["roguelike"]
    _object(
        rogue,
        (
            "seed",
            "hp",
            "max_hp",
            "shield",
            "gold",
            "remain_population",
            "relics",
            "squad",
        ),
        "configuration.roguelike",
        optional=optional,
    )
    _integer(rogue["seed"], "configuration.roguelike.seed", 0, INT32_MAX - 1)
    _integer(rogue["hp"], "configuration.roguelike.hp", 1)
    for name in ("shield", "gold", "remain_population"):
        _integer(rogue[name], "configuration.roguelike." + name)
    _integer(rogue["max_hp"], "configuration.roguelike.max_hp", 1)
    if rogue["hp"] > rogue["max_hp"]:
        raise ConfigurationError("configuration.roguelike.hp 不能超过 max_hp")
    _list(rogue["relics"], "configuration.roguelike.relics")
    relics = []
    for index, value in enumerate(rogue["relics"]):
        path = f"configuration.roguelike.relics[{index}]"
        item = _item(value, catalog_collection(catalog.data, "relics"), path)
        relics.append(item)
    squad = (
        None
        if rogue["squad"] is None
        else _item(
            rogue["squad"],
            catalog_collection(catalog.data, "squads"),
            "configuration.roguelike.squad",
            squad=True,
            direct_band=direct_band,
        )
    )
    return operators, rogue, relics, squad


def validate_entry_fields(value):
    _object(
        value,
        ("char_buffs",),
        ENTRY_PATH,
        optional=(
            "random_targets",
            "special_enemies",
            "random_spawns",
            "initial_cost",
        ),
    )


def compile_entry_state(
    value,
    operators,
    relics,
    catalog,
    stage_id,
    *,
    stage_details,
    operator_sources=None,
):
    validate_entry_fields(value)
    buffs = _entry_char_buffs(
        value["char_buffs"], operators, catalog, operator_sources=operator_sources
    )
    random_targets = _entry_random_targets(
        value.get("random_targets", []),
        operators,
        relics,
        operator_sources=operator_sources,
    )
    special_input = value.get("special_enemies", {"stage_id": stage_id, "events": []})
    random_input = value.get("random_spawns")
    special, compiled_spawns = _compile_entry_spawns(
        special_input, random_input, stage_id, stage_details
    )
    result = {
        "char_buffs": buffs,
        "random_targets": random_targets,
        "special_enemies": special,
    }
    if compiled_spawns is not None:
        result["random_spawns"] = compiled_spawns
    if "initial_cost" in value:
        cost = value["initial_cost"]
        _integer(cost, ENTRY_PATH + ".initial_cost")
        result["initial_cost"] = cost
    return result


def _roster_slots(operators):
    if isinstance(operators, dict):
        return list(operators), {key: [i] for i, key in enumerate(operators)}
    slots_by_id = {}
    base_ids = []
    for index, row in enumerate(operators):
        identifier = row["base_id"]
        base_ids.append(identifier)
        slots_by_id.setdefault(identifier, []).append(index)
    return base_ids, slots_by_id


def resolve_operator_targets(
    value,
    operators,
    path,
    *,
    operator_indices=None,
    source_inst_ids=None,
    operator_sources=None,
):
    """Resolve configured target IDs (and optional slot/instance IDs) to roster slots."""
    _list(value, path)
    base_ids, slots_by_id = _roster_slots(operators)
    has_duplicates = any(len(slots) > 1 for slots in slots_by_id.values())

    if source_inst_ids is not None:
        _list(source_inst_ids, path)
        if len(source_inst_ids) != len(value):
            raise ConfigurationError(f"{path} 实例标识数量与干员列表不一致", path=path)
        if operator_sources is None:
            raise ConfigurationError(f"{path} 缺少编队实例来源映射", path=path)
        inst_to_slot = {
            row["source_inst_id"]: idx
            for idx, row in enumerate(operator_sources)
            if type(row.get("source_inst_id")) is int
        }
        resolved_indices, seen_slots = [], set()
        for index, (key, inst_id) in enumerate(zip(value, source_inst_ids)):
            if type(key) is not str or key not in slots_by_id:
                raise ConfigurationError(
                    f"{path}[{index}] 绑定的干员不在本场出战编队：{key!r}；请清理离队绑定或重新选择目标"
                )
            slot = inst_to_slot.get(inst_id) if type(inst_id) is int else None
            if slot is None or base_ids[slot] != key:
                raise ConfigurationError(
                    f"{path}[{index}] 绑定的干员实例不在本场出战编队：{inst_id!r}"
                )
            if slot in seen_slots:
                raise ConfigurationError(f"{path} 重复绑定同一干员实例：{key}")
            seen_slots.add(slot)
            resolved_indices.append(slot)
        emit_indices = (
            resolved_indices if has_duplicates or operator_indices is not None else None
        )
        return list(value), emit_indices

    if operator_indices is not None:
        _list(operator_indices, path)
        if len(operator_indices) != len(value):
            raise ConfigurationError(f"{path} 槽位索引数量与干员列表不一致", path=path)
        resolved_indices, seen_slots = [], set()
        for index, (key, slot) in enumerate(zip(value, operator_indices)):
            if type(key) is not str or key not in slots_by_id:
                raise ConfigurationError(
                    f"{path}[{index}] 绑定的干员不在本场出战编队：{key!r}；请清理离队绑定或重新选择目标"
                )
            if type(slot) is not int or not 0 <= slot < len(base_ids):
                raise ConfigurationError(f"{path}[{index}] 干员槽位索引超出编队范围")
            if base_ids[slot] != key:
                raise ConfigurationError(f"{path}[{index}] 干员槽位索引与干员身份不符")
            if slot in seen_slots:
                raise ConfigurationError(f"{path} 重复绑定同一干员槽位：{key}")
            seen_slots.add(slot)
            resolved_indices.append(slot)
        return list(value), resolved_indices

    seen = set()
    resolved_indices = []
    for index, key in enumerate(value):
        if type(key) is str and key not in slots_by_id:
            raise ConfigurationError(
                f"{path}[{index}] 绑定的干员不在本场出战编队：{key!r}；请清理离队绑定或重新选择目标"
            )
        _reference(key, slots_by_id, f"{path}[{index}]")
        if key in seen:
            raise ConfigurationError(f"{path} 重复绑定同一干员：{key}")
        seen.add(key)
        slots = slots_by_id[key]
        if len(slots) > 1:
            raise ConfigurationError(
                f"{path}[{index}] 指定的干员 {key!r} 在编队中存在多个实例，请明确指定目标实例"
            )
        resolved_indices.append(slots[0])
    return list(value), None


def emergency_operator_targets(value, operators, path):
    """Validate emergency operator entries matching original employCharDict multiplicity."""
    _list(value, path)
    _, slots_by_id = _roster_slots(operators)
    seen_counts = Counter()
    for index, key in enumerate(value):
        if type(key) is str and key not in slots_by_id:
            raise ConfigurationError(
                f"{path}[{index}] 绑定的干员不在本场出战编队：{key!r}；请清理离队绑定或重新选择目标"
            )
        _reference(key, slots_by_id, f"{path}[{index}]")
        seen_counts[key] += 1
        if seen_counts[key] > len(slots_by_id[key]):
            raise ConfigurationError(f"{path} 重复绑定同一干员：{key}")
    return list(value)


def operator_targets(value, operators, path):
    targets, _ = resolve_operator_targets(value, operators, path)
    return targets


def _entry_char_buffs(
    value, selected, catalog, *, operator_sources=None, start_index=0
):
    path = ENTRY_PATH + ".char_buffs"
    _list(value, path)
    definitions = catalog.data["theme_inputs"]["charBuffData"]
    buffs, seen = [], set()
    for index, buff in enumerate(value, start_index):
        item_path = f"{path}[{index}]"
        _object(
            buff,
            ("id", "operators"),
            item_path,
            optional=("operator_indices", "source_inst_ids"),
        )
        definition = _reference(buff["id"], definitions, item_path + ".id")
        if buff["id"] in seen:
            raise ConfigurationError(f"{item_path} 既有增益重复，请合并受益干员")
        seen.add(buff["id"])
        targets, indices = resolve_operator_targets(
            buff["operators"],
            selected,
            item_path + ".operators",
            operator_indices=buff.get("operator_indices"),
            source_inst_ids=buff.get("source_inst_ids"),
            operator_sources=operator_sources,
        )
        if not targets:
            raise ConfigurationError(f"{item_path}.operators 不能为空")
        entry = {
            "id": buff["id"],
            "operators": targets,
            "features": copy.deepcopy(definition["buffs"]),
        }
        if indices is not None:
            entry["operator_indices"] = indices
        buffs.append(entry)
    return buffs


def _entry_random_targets(
    value, selected, relics, *, operator_sources=None, start_index=0
):
    path = ENTRY_PATH + ".random_targets"
    random_targets, seen = [], set()
    _list(value, path)
    _, slots_by_id = _roster_slots(selected)
    roster_size = len(selected)
    for index, override in enumerate(value, start_index):
        item_path = f"{path}[{index}]"
        _object(
            override,
            ("relic_id", "operators"),
            item_path,
            optional=(
                "relic_index",
                "feature_index",
                "operator_indices",
                "source_inst_ids",
            ),
        )
        matches = [
            i for i, row in enumerate(relics) if row["id"] == override["relic_id"]
        ]
        if not matches:
            raise ConfigurationError(f"{item_path}.relic_id 不是当前目录中已持有的藏品")
        relic_index = override.get("relic_index")
        if relic_index is None:
            if len(matches) != 1:
                raise ConfigurationError(
                    f"{item_path} 旧选择无法唯一对应藏品实例，请重新指定"
                )
            relic_index = matches[0]
        if type(relic_index) is not int or relic_index not in matches:
            raise ConfigurationError(f"{item_path} 藏品实例与编号不匹配")
        relic = relics[relic_index]
        candidates = [
            i
            for i, feature in enumerate(relic["features"])
            if feature["key"]
            in {"char_random_target_attribute", "layer_char_random_target_attribute"}
        ]
        feature_index = override.get("feature_index")
        if feature_index is None and len(candidates) == 1:
            feature_index = candidates[0]
        identity = (relic_index, feature_index)
        if (
            type(feature_index) is not int
            or feature_index not in candidates
            or identity in seen
        ):
            raise ConfigurationError(
                f"{item_path} 没有唯一的可指定随机目标效果或重复配置"
            )
        seen.add(identity)
        feature = relic["features"][feature_index]
        blackboard = {row["key"]: row for row in feature["blackboard"]}
        count = blackboard["cnt"]["value"]
        if count is None or count != int(count) or count < 1:
            raise ConfigurationError(f"{item_path} 缺少已确认的原版目标数量")
        targets, indices = resolve_operator_targets(
            override["operators"],
            selected,
            item_path + ".operators",
            operator_indices=override.get("operator_indices"),
            source_inst_ids=override.get("source_inst_ids"),
            operator_sources=operator_sources,
        )
        expected = min(int(count), roster_size)
        if len(targets) != expected:
            raise ConfigurationError(
                f"{item_path} 必须选择原版要求的 {expected} 名不同干员"
            )
        entry = {
            "relic_id": relic["id"],
            "relic_index": relic_index,
            "feature_index": feature_index,
            "feature_key": feature["key"],
            "operators": targets,
        }
        if indices is not None:
            entry["operator_indices"] = indices
        random_targets.append(entry)
    return random_targets


def _validate_special_enemies_shape(special, stage_id, path):
    if special is None:
        raise ConfigurationError(
            "请确认本场特殊敌人出场选择，也可以明确选择不出场", path=path
        )
    _object(special, ("stage_id", "events"), path)
    _list(special["events"], path + ".events")
    if special["events"]:
        if special["stage_id"] != stage_id:
            raise ConfigurationError("特殊敌人选择属于其他地图，请重新选择", path=path)
        return copy.deepcopy(special)
    if special["stage_id"] is not None and special["stage_id"] != stage_id:
        raise ConfigurationError("特殊敌人选择属于其他地图，请重新选择", path=path)
    return {"stage_id": stage_id, "events": []}


def _validate_random_spawns_shape(random_spawns, stage_id, path):
    if random_spawns is None:
        return {}
    _object(random_spawns, ("stage_id", "selections"), path)
    selections = random_spawns["selections"]
    if type(selections) is not dict:
        raise ConfigurationError(
            "随机出怪配置 selections 必须是对象", path=path + ".selections"
        )
    if random_spawns["stage_id"] != stage_id:
        raise ConfigurationError("随机出怪配置属于其他地图，请重新选择", path=path)
    return selections


def _compile_entry_spawns(special, random_spawns, stage_id, stage_details):
    from arkrogue.spec.random_spawns import (
        compile_spawn_actions,
        spawn_analysis_from_details,
    )

    special_path = ENTRY_PATH + ".special_enemies"
    random_path = ENTRY_PATH + ".random_spawns"
    normalized_special = _validate_special_enemies_shape(
        special, stage_id, special_path
    )
    selections = _validate_random_spawns_shape(random_spawns, stage_id, random_path)

    if stage_details is None:
        if normalized_special["events"]:
            raise ConfigurationError(
                "特殊敌人选择需要当前关卡的原版地图资料", path=special_path
            )
        if selections:
            raise ConfigurationError(
                "随机出怪配置需要当前关卡的原版地图资料", path=random_path
            )
        return normalized_special, None

    details = stage_details(stage_id)
    if selections and (
        not isinstance(details, dict)
        or (
            not isinstance(details.get("waves"), list)
            and not isinstance(details.get("random_spawn_groups"), list)
        )
    ):
        raise ConfigurationError(
            f"关卡 {stage_id} 缺少随机出怪配置所需的波次或摘要数据", path=random_path
        )
    analysis = spawn_analysis_from_details(details)
    enable_actions, disable_actions = compile_spawn_actions(
        analysis,
        special_events=normalized_special["events"],
        random_selections=selections,
        special_path=special_path,
        random_path=random_path,
    )
    compiled = (
        {
            "stage_id": stage_id,
            "enable_actions": enable_actions,
            "disable_actions": disable_actions,
        }
        if enable_actions or disable_actions
        else None
    )
    return normalized_special, compiled


def _entry_special_enemies(special, stage_id, stage_details):
    normalized_special, _ = _compile_entry_spawns(
        special, None, stage_id, stage_details
    )
    return normalized_special


def _entry_random_spawns(random_spawns, stage_id, stage_details):
    _, compiled = _compile_entry_spawns(
        {"stage_id": stage_id, "events": []}, random_spawns, stage_id, stage_details
    )
    return compiled


def empty_entry_state():
    # 首版配置未表达这些状态，含义为没有既有增益、应急身份和零件库存。
    return {
        "char_buffs": [],
        "random_targets": [],
        "special_enemies": {"stage_id": None, "events": []},
    }
