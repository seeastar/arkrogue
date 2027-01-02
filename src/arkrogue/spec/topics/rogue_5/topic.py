"""Single-battle configuration for Sui."""

import copy
from arkrogue.spec.battle_configuration import (
    ENTRY_SCHEMA,
    ConfigurationError,
    catalog_collection,
)
from arkrogue.spec.compiler import _operator, _operators, resolve_stage, resolve_name
from arkrogue.spec.diagnostics import issue
from arkrogue.spec.operator_pool import battle_entry
from arkrogue.spec.stage_selection import resolve_stage_selection
from arkrogue.spec.catalog_views import catalog_rows as common_rows
from arkrogue.spec.relic_inputs import has_battle_effect
from .. import shared
from ..effect_estimates import estimate_copper_effect, estimate_relic_effect
from ..effects import development_has_battle_effect, format_development_description
from ..resources import battle_resources
from ..selection import _selections, _entry_targets
from ..stage_view import stage_summary as stage_summary
from ..box_layout import compile_boxes
from .schema import SCHEMA
from .effects import (
    BUXI_RELIC_ID,
    RESCUE_CAR_RELIC_ID,
    compile_effects,
    resolve_relics,
)
from .stages import (
    RELIC_STAGE_RULES,
    STOP_CHANGE_NOTES,
    SUI_BODY_RELIC_IDS,
    ending_relic_hints,
    exclusive_relic_groups,
    required_relics_for_stage,
    resolve_relic_stage,
)
from ..relic_stage_links import exclusive_group_warning, stage_rule_warnings

relic_estimated_effect = estimate_relic_effect

ID = "rogue_5"
NAME = "岁的界园志异"
DEFAULT_STAGE_ID = "ro5_n_1_1"
battle_master_chars = frozenset({"char_4195_radian"})
brief_resource_fields = {
    "rogue_5_gold": "gold",
    "rogue_5_shield": "shield",
}
DLC2_GRADE_18_STAGES = frozenset(
    {
        "ro5_n_4_1",
        "ro5_n_4_2",
        "ro5_n_4_3",
        "ro5_n_4_4",
        "ro5_n_4_5",
        "ro5_n_4_6",
        "ro5_e_4_1",
        "ro5_e_4_2",
        "ro5_e_4_3",
        "ro5_e_4_4",
        "ro5_e_4_5",
        "ro5_e_4_6",
        "ro5_n_5_1",
        "ro5_n_5_2",
        "ro5_n_5_3",
        "ro5_n_5_4",
        "ro5_n_5_5",
        "ro5_n_5_6",
        "ro5_e_5_1",
        "ro5_e_5_2",
        "ro5_e_5_3",
        "ro5_e_5_4",
        "ro5_e_5_5",
        "ro5_e_5_6",
        "ro5_n_6_1",
        "ro5_n_6_2",
        "ro5_e_6_1",
        "ro5_e_6_2",
        "ro5_n_7_1",
        "ro5_n_7_2",
        "ro5_e_7_1",
        "ro5_e_7_2",
        "ro5_b_4",
        "ro5_b_4_b",
        "ro5_b_5",
        "ro5_b_5_b",
        "ro5_b_6",
        "ro5_b_7",
    }
)
resources = battle_resources(ID)
supports_stage_preview = False


def auto_variant_rules(stage_id, levels):
    """Return declarative difficulty thresholds that switch map variants automatically."""
    dlc2_index = next(
        (i for i, level_id in enumerate(levels or ()) if "/dlc2/" in level_id.lower()),
        None,
    )
    if dlc2_index is None:
        return []
    if stage_id == "ro5_b_7":
        return [{"min_grade": 16, "variant": dlc2_index}]
    if stage_id in DLC2_GRADE_18_STAGES:
        return [{"min_grade": 18, "variant": dlc2_index}]
    return []


def select_level_variant(stage_id, grade, levels, explicit_variant):
    if explicit_variant is not None:
        if not 0 <= explicit_variant < len(levels):
            raise ConfigurationError(
                "该关卡没有所选地图变体", path="roguelike.topic_options.variant"
            )
        return explicit_variant, False
    wants_dlc2 = (grade >= 16 and stage_id == "ro5_b_7") or (
        grade >= 18 and stage_id in DLC2_GRADE_18_STAGES
    )
    if wants_dlc2:
        rules = auto_variant_rules(stage_id, levels)
        matched = [rule for rule in rules if grade >= rule["min_grade"]]
        if matched:
            return matched[-1]["variant"], True
        raise ConfigurationError(
            f"当前材料缺少 {stage_id} 的高难度替换地图",
            path="roguelike.topic_options.variant",
        )
    return 0, False


def wrath_phase(grade):
    if grade >= 12:
        return "入髓"
    if grade >= 6:
        return "真切"
    return "朦胧"


def describe():
    fields = (
        (
            "/topic/exploration/grade",
            "请君入园",
            "探索与成长",
            "exploration.grades",
            "请君入园难度等级（0–18），决定基础敌人强化、入场状态与岁时阶段。",
        ),
        (
            "/topic/exploration/zone_id",
            "当前区域",
            "探索与成长",
            "exploration.zones",
            "当前所在探索区域。",
        ),
        (
            "/topic/exploration/normal_zone_visits",
            "累计进入普通区域次数",
            "探索与成长",
            None,
            "难度 4 起必填，用于计算经过普通区域的难度强化。",
        ),
        (
            "/topic/sky",
            "作战区域类型",
            "探索与成长",
            None,
            "普通区域或岁兽残识（进入岁兽残识时默认开启原版战斗失败保护与残识结算）。",
        ),
        (
            "/topic/temporary_operators",
            "残识支援干员",
            "探索与成长",
            None,
            "携带「罗德岛应急救援车」进入岁兽残识时，指定 1 名临时支援干员（支持 ID 或练度对象）。",
        ),
        (
            "/topic/exploration/developments",
            "古今学识",
            "探索与成长",
            "exploration.developments",
            "局外成长树节点，默认全选。",
        ),
        (
            "/topic/wrath",
            "岁时",
            "岁时",
            "exploration.wrath_groups",
            "根据请君入园难度自动对应朦胧 / 真切 / 入髓，也可勾选已醒觉。",
        ),
        (
            "/topic/copper/active_effects",
            "通宝与品相",
            "通宝",
            "exploration.copper_groups",
            "先选择通宝本体，再单独配置品相与生效层数。",
        ),
        shared.ACTIVE_TOOL_FIELD,
        ("/topic/variant", "地图版本", "关卡", None, "手动指定同关卡的替换地图序号。"),
        ("/topic/candle/holders", "伺烛客", "干员", None, "已燃烛的参战干员。"),
    )
    return dict(
        id=ID,
        name=NAME,
        experimental=True,
        capabilities=[
            "exploration",
            "box_layout",
            "special_enemies",
            "random_spawns",
            "copper",
            "wrath",
            "candle",
            "sky",
        ],
        operator_flags=["candle_holders"],
        catalog_extensions=["exploration"],
        ui={
            "experimental": True,
            "advanced_subtitle": "探索与成长、岁时、通宝、战术道具与入场状态",
            "grade_label": "请君入园（难度）",
            "grade_prefix": "难度",
            "entry_defaults": None,
            "preserve_empty_arrays": [
                "wrath",
                "extra_buffs",
                "enemy_hp_ratios",
                "exploration/developments",
                "candle/holders",
                "copper/active_effects",
                "temporary_operators",
            ],
            "operator_flags": [
                {
                    "key": "candle_holder",
                    "label": "伺烛客",
                    "badge_class": "badge-info",
                    "target": "topic:candle/holders",
                    "help": "标记为已燃烛的参战干员",
                }
            ],
            "supports_level_variants": True,
            "auto_fill_zone_from_layer": True,
            "supports_box_layout": True,
            "error_path_hints": [
                ["古今学识", "/topic/exploration/developments"],
                ["岁时", "/topic/wrath"],
                ["通宝", "/topic/copper/active_effects"],
                ["伺烛客", "/topic/candle/holders"],
                ["残识支援干员", "/topic/temporary_operators"],
            ],
        },
        topic_schema=copy.deepcopy(SCHEMA),
        fields=[
            dict(
                path=path,
                label=label,
                group=group,
                source=source,
                description=description,
            )
            for path, label, group, source, description in fields
        ],
    )


def default_topic_options():
    return {"exploration": {"grade": 0}, "emergency_operators": []}


def initial_state(row):
    return {
        "hp": row["initialHp"],
        "max_hp": row["initialMaxHp"],
        "shield": row["initialShield"],
        "gold": row["initialGold"],
        "remain_population": row["initialPopulation"],
    }


def adapt_spec(spec, catalog, diagnostics, stage_details):
    if diagnostics.errors:
        return {}, []
    data = catalog.data
    options = {**default_topic_options(), **copy.deepcopy(spec.get("topic", {}))}
    selection = diagnostics.check(
        "/stage", lambda: resolve_stage(spec["stage"]["id"], data)
    )
    operators, roster, warnings = _operators(spec, catalog, diagnostics)
    squad, relics = _selections(spec, catalog, diagnostics)
    grade = options["exploration"].get("grade", 0)
    if grade >= 4 and not options["exploration"].get("normal_zone_visits"):
        diagnostics.add(
            "/topic/exploration/normal_zone_visits", "请填写实际累计进入普通区域的次数"
        )
    entry = shared.empty_entry_state()
    if "special_enemies" in spec:
        entry["special_enemies"] = spec["special_enemies"]
    if "random_spawns" in spec:
        entry["random_spawns"] = spec["random_spawns"]
    if "box_layout" in spec:
        options["box_layout"] = spec["box_layout"]
    holders = options.get("candle", {}).get("holders")
    if holders:
        for i, name in enumerate(holders):
            path = f"/topic/candle/holders/{i}"
            holders[i] = diagnostics.check(
                path,
                lambda: resolve_name(name, catalog_collection(data, "operators"), path),
            )
    _entry_targets(spec, entry, options, catalog, roster, relics, diagnostics)
    rows = data["theme_inputs"]["init"]
    defaults = next(
        (r for r in rows if r["modeId"] == 2 and r["modeGrade"] == grade), None
    )
    if defaults is None:
        diagnostics.add("/topic/exploration/grade", "当前材料没有该难度的入场状态")
        return {}, warnings
    initial = initial_state(defaults)
    initial.update(spec.get("entry", {}))
    if "initial_cost" in initial:
        entry["initial_cost"] = initial.pop("initial_cost")
    return dict(
        schema=ENTRY_SCHEMA,
        material_version=data["material_version"],
        topic_id=ID,
        stage_selection=selection,
        operators=operators,
        roguelike=dict(
            **initial,
            seed=spec.get("seed", 1),
            entry=entry,
            topic_options=options,
            relics=relics,
            squad=squad,
        ),
    ), warnings


def expand(configuration, catalog, *, stage_details, allow_unknown_zone_visits=False):
    shared.validate_header(
        configuration,
        catalog,
        optional=("stage_id", "stage_selection", "operator_pool", "topic_id"),
    )
    if ("stage_id" in configuration) == ("stage_selection" in configuration):
        raise ConfigurationError("须且只能指定一种关卡选择方式")
    data = catalog.data
    sid = (
        configuration.get("stage_id")
        or resolve_stage_selection(data, configuration["stage_selection"])["stage_id"]
    )
    stages = catalog_collection(data, "stages")
    if sid not in stages:
        raise ConfigurationError("界园目录中没有所选关卡", path="stage_id")
    row = stages[sid]
    operators, rogue, relics, squad = shared.shared_inputs(configuration, catalog)
    options = battle_entry(rogue.get("topic_options", {}), configuration, catalog)
    from jsonschema import Draft202012Validator

    public = {
        k: v
        for k, v in options.items()
        if k not in ("emergency_operators", "box_layout")
    }
    error = next(Draft202012Validator(SCHEMA).iter_errors(public), None)
    if error:
        raise ConfigurationError(error.message, path="roguelike.topic_options")
    exploration = options.get("exploration") or {}
    ext = data["extensions"]["exploration"]
    grade = exploration.get("grade", 0)
    levels = [row["levelId"], *(row.get("levelReplaceIds") or [])]
    variant, auto_variant = select_level_variant(
        sid, grade, levels, options.get("variant")
    )

    details = (
        (lambda key: stage_details(f"{key}@{variant}" if variant else key))
        if stage_details is not None
        else None
    )

    relics, changes = resolve_relics(relics, ext, grade, data)
    sid = resolve_relic_stage(data, sid, relics)
    row = stages[sid]
    levels = [row["levelId"], *(row.get("levelReplaceIds") or [])]
    variant, auto_variant = select_level_variant(
        sid, grade, levels, options.get("variant")
    )
    details = (
        (lambda key: stage_details(f"{key}@{variant}" if variant else key))
        if stage_details is not None
        else None
    )
    entry = shared.compile_entry_state(
        battle_entry(
            rogue.get("entry", shared.empty_entry_state()), configuration, catalog
        ),
        operators,
        relics,
        catalog,
        sid,
        stage_details=details,
        operator_sources=configuration["operators"],
    )
    entry["emergency_operators"] = shared.emergency_operator_targets(
        options.get("emergency_operators", []), operators, "emergency_operators"
    )
    boxes = compile_boxes(
        options.get("box_layout"),
        sid,
        catalog,
        stage_details=details,
        source_level_id=levels[variant],
    )
    if boxes is not None:
        entry["box_layout"] = boxes
    cat = data["stage_selection"]["entries"][sid]["category"]
    node = {"duel": 262144, "ev": 32}.get(
        cat, 4 if row["isBoss"] else 2 if row["isElite"] else 1
    )
    stage = dict(
        id=sid,
        code=row["code"],
        name=row["name"],
        level_id=levels[variant],
        difficulty=row["difficulty"],
        node_type=node,
        category=cat,
        is_hunting=False,
        node_context_source="prts_reconstruction",
        node_context_note=(
            f"界园节点按关卡分类重建，按难度自动选用替换地图序号 {variant}"
            if auto_variant
            else f"界园节点按关卡分类重建，原表地图序号 {variant}"
        ),
    )
    if "stage_selection" in configuration:
        stage["selection"] = configuration["stage_selection"]
    effects, meta, squad = compile_effects(
        ext, options, operators, squad, data, changes, sid, relics=relics
    )
    temporary = options.get("temporary_operators") or []
    if temporary:
        resolved = []
        for i, entry_spec in enumerate(temporary):
            path = f"/topic/temporary_operators/{i}"
            raw_op = {"id": entry_spec} if isinstance(entry_spec, str) else entry_spec
            try:
                selected = _operator(raw_op, {}, catalog, i, ID)
            except ConfigurationError as error:
                raise ConfigurationError(str(error), path=path) from error
            operator = shared.operator_input(selected, catalog, path)
            resolved.append(dict(operator, player_instance_id=len(operators) + i + 1))
        meta["temporary_operators"] = resolved
    squad_names = catalog_collection(data, "squads")
    relic_names = catalog_collection(data, "relics")
    for kind_tag, item in (
        *([("squad", squad)] if squad else []),
        *(("relic", relic) for relic in relics),
    ):
        display_name = (
            squad_names.get(item["id"]) or relic_names.get(item["id"]) or {}
        ).get("name") or item["id"]
        effects["provenance"].append(
            dict(
                rule=f"{display_name} ×{item['layer']}"
                if item["layer"] > 1
                else display_name,
                origin="original_definition",
                verification="实验性",
                kind=kind_tag,
                material_version=data["material_version"],
                source="roguelike_topic_table",
            )
        )
    frozen = {k: v for k, v in rogue.items() if k != "topic_options"}
    frozen.update(
        topic_id=ID,
        mode=2,
        relics=relics,
        squad=squad,
        entry=entry,
        **({"topic_entry": meta} if meta else {}),
        exploration=exploration,
        generated_effects=effects,
    )
    return (
        dict(stage=stage, operators=operators, roguelike=frozen),
        [],
        {
            "rules": effects["provenance"],
            "variant": variant,
            "auto_variant": auto_variant,
        },
    )


def validate_compiled(spec, compiled, diagnostics):
    if compiled[0]["roguelike"]["hp"] > compiled[0]["roguelike"]["max_hp"]:
        diagnostics.add("/entry/hp", "当前生命不能超过生命上限")


def effect_warnings(spec, catalog, config, compiled):
    warnings = []
    frozen = compiled[0]
    rogue = frozen["roguelike"]
    relics = rogue.get("relics") or ()
    held_ids = {row.get("id") for row in relics if isinstance(row, dict)}
    actual_stage = (frozen.get("stage") or {}).get("id")
    if actual_stage and config.get("stage_selection"):
        requested_stage = resolve_stage_selection(
            catalog.data, config["stage_selection"]
        )["stage_id"]
        warnings.extend(
            stage_rule_warnings(
                requested_stage,
                actual_stage,
                relics,
                catalog.data,
                RELIC_STAGE_RULES,
            )
        )
    sui_body_conflict = exclusive_group_warning(
        held_ids,
        catalog.data,
        relic_ids=SUI_BODY_RELIC_IDS,
        code="cli.rogue_5_sui_body_relics_multiple",
        message_template=(
            "同时携带了 {names}；原版中二选一，同时携带时「墨化残碑」会关闭岁躯袭击隐藏波次。"
        ),
    )
    if sui_body_conflict:
        warnings.append(sui_body_conflict)

    topic_entry = rogue.get("topic_entry") or {}
    exploration = rogue.get("exploration") or {}
    is_sky = topic_entry.get("sp_zone_node_type") == "SKY" or str(
        exploration.get("zone_id") or ""
    ).startswith("zone_sky_")
    if (
        BUXI_RELIC_ID in held_ids
        and not is_sky
        and not exploration.get("zone_id")
        and not any(
            str(item.get("id") or "").startswith("rogue_5_relic_final_7_")
            for item in (topic_entry.get("extra_buffs") or ())
        )
    ):
        warnings.append(
            issue(
                "/topic/exploration/zone_id",
                "cli.rogue_5_buxi_zone_missing",
                "已携带「不息」但未指定当前区域；非岁兽残识作战中伺烛客的逐层减益（第 3–8 层）需结合当前区域计算。",
            )
        )
    temp_ops = topic_entry.get("temporary_operators") or []
    if temp_ops and (RESCUE_CAR_RELIC_ID not in held_ids or not is_sky):
        warnings.append(
            issue(
                "/topic/temporary_operators",
                "cli.rogue_5_temp_op_condition_mismatch",
                "「罗德岛应急救援车」临时支援干员原版仅在携带该藏品且进入岁兽残识时生效；当前已保留配置供实验。",
            )
        )
    return warnings


def effect_hints(spec, catalog, config, compiled, details):
    hints = []
    frozen = compiled[0]
    rogue = frozen["roguelike"]
    held_ids = {
        row.get("id") for row in (rogue.get("relics") or ()) if isinstance(row, dict)
    }
    topic_entry = rogue.get("topic_entry") or {}
    exploration = rogue.get("exploration") or {}
    is_sky = topic_entry.get("sp_zone_node_type") == "SKY" or str(
        exploration.get("zone_id") or ""
    ).startswith("zone_sky_")

    for row in compiled[1]["rules"]:
        if row.get("kind") == "special_stage":
            hints.append(issue("/stage", "cli.special_stage", row["rule"]))
    stage_id = frozen["stage"]["id"]
    if stage_id in STOP_CHANGE_NOTES:
        hints.append(
            issue("/stage", "cli.rogue_5_stop_change_note", STOP_CHANGE_NOTES[stage_id])
        )
    if (
        RESCUE_CAR_RELIC_ID in held_ids
        and is_sky
        and not (topic_entry.get("temporary_operators") or ())
    ):
        hints.append(
            issue(
                "/topic/temporary_operators",
                "cli.rogue_5_rescue_car_temp_op",
                "已携带「罗德岛应急救援车」并处于岁兽残识，可通过 topic.temporary_operators 指定 1 名支援精英干员。",
            )
        )
    return hints


def stage_hints(catalog, selection, details):
    from arkrogue.spec.random_spawns import analyze_stage_spawns, has_wave_actions

    if has_wave_actions(details):
        special_count = len(analyze_stage_spawns(details)["special_event_ids"])
    else:
        special_count = sum(
            bool(r.get("special")) and r.get("special_selectable", True)
            for r in (details or {}).get("events", [])
            if isinstance(r, dict)
        )
    hints = dict(
        has_hunting_variant=False,
        box_candidate_count=len((details or {}).get("box_candidates", [])),
        special_enemy_event_count=special_count,
    )
    stage_id = resolve_stage_selection(catalog, selection)["stage_id"]
    ending_hints = ending_relic_hints(catalog, stage_id)
    if ending_hints:
        hints["ending_relic_hints"] = ending_hints
    groups = exclusive_relic_groups(catalog, details)
    if groups:
        hints["exclusive_relic_groups"] = groups
    return hints


def extra_buff_display_meta(ext):
    copper_items = ext.get("copper_items") or {}
    gilds = ext.get("gild") or {}
    meta = {}
    for cid, row in (ext.get("copper") or {}).items():
        group_id = row.get("groupId") or cid
        item_info = copper_items.get(group_id) or {}
        copper_name = item_info.get("name")
        copper_usage = item_info.get("usage") or ""
        gild_id = row.get("gildTypeId")
        gild_info = gilds.get(gild_id) or {} if gild_id else {}
        gild_name = gild_info.get("gildName") or gild_info.get("name")
        gild_desc = (
            gild_info.get("gildDesc")
            or gild_info.get("description")
            or gild_info.get("desc")
            or ""
        )
        for buff_id in row.get("buffItemIdList") or ():
            if buff_id.startswith("rogue_5_gild_bat_"):
                if gild_name:
                    meta.setdefault(
                        buff_id,
                        {
                            "category": "品相",
                            "name": f"品相·{gild_name}",
                            "description": gild_desc,
                        },
                    )
            elif copper_name:
                entry = {
                    "category": "通宝",
                    "name": copper_name,
                    "description": copper_usage,
                }
                if gild_id is None:
                    meta[buff_id] = entry
                else:
                    meta.setdefault(buff_id, entry)
    return meta


def summarize(configuration, catalog, compiled, sources):
    rules = compiled[1]["rules"]
    for r in rules:
        if r.get("kind") in {"squad", "relic", "extra_buff"}:
            continue
        if r.get("verification") == "未接入":
            continue
        sources.append(
            dict(
                category="界园",
                name=r["rule"],
                description="",
                targets=[],
            )
        )
    rogue = compiled[0]["roguelike"]
    extras = rogue.get("topic_entry", {}).get("extra_buffs") or []
    if extras:
        ext = (
            catalog.data.get("extensions", {}).get("exploration", {})
            if hasattr(catalog, "data")
            else {}
        )
        display_meta = extra_buff_display_meta(ext)
        extra_defs = ext.get("extra_definitions") or {}
        for item in extras:
            bid = item["id"]
            if bid in ext.get("active_tools", {}) or bid.startswith(
                "rogue_5_relic_final_7_"
            ):
                continue
            layer = item.get("layer", 1)
            info = display_meta.get(
                bid, {"category": "附加效果", "name": bid, "description": ""}
            )
            extra_def = extra_defs.get(bid)
            estimated = estimate_copper_effect(extra_def, layer, rogue)
            has_layer_scaling = any(
                (b.get("key") or "")
                in {
                    "copper_unlock_layer",
                    "layer_char_attribute_add",
                    "layer_char_attribute_mul",
                    "global_buff_layer",
                }
                for b in ((extra_def or {}).get("buffs") or ())
            )
            sources.append(
                {
                    "category": info["category"],
                    "id": bid,
                    "name": info["name"],
                    "description": info["description"],
                    **({"layer": layer} if has_layer_scaling or layer > 1 else {}),
                    **({"estimated_effect": estimated} if estimated else {}),
                    "targets": [],
                }
            )
    return {
        "experimental": True,
        "rules": rules,
        "verification": {
            state: sum(r["verification"] == state for r in rules)
            for state in ("已对照", "已实测", "实验性", "未接入", "不适用")
        },
        "variant": compiled[1]["variant"],
        "auto_variant": compiled[1].get("auto_variant", False),
        "exploration": rogue["exploration"],
    }


def _wrath_branch_label(desc):
    text = str(desc or "").strip()
    for profession in ("先锋", "近卫", "重装", "狙击", "术师", "医疗", "辅助", "特种"):
        if profession in text:
            return profession
    return text[:10] if text else ""


def _build_wrath_groups(wrath_table):
    keys = set(wrath_table)
    concrete = [
        row
        for key, row in wrath_table.items()
        if not any(other.startswith(key + "_") for other in keys)
    ]
    grouped = {}
    for row in concrete:
        group_id = row["group"]
        bucket = grouped.setdefault(
            group_id,
            {
                "group": group_id,
                "name": row["name"],
                "pacified": None,
                "levels": {"1": [], "2": [], "3": []},
            },
        )
        if row.get("isPacified") or row.get("level") == 0:
            bucket["pacified"] = {
                "id": row["id"],
                "level_name": row.get("levelName") or "醒觉",
                "description": row.get("functionDesc") or "",
                "battle_effect": group_id != "rogue_5_wrath_3",
            }
        else:
            lvl = str(row.get("level") or 1)
            bucket["levels"].setdefault(lvl, []).append(
                {
                    "id": row["id"],
                    "level": row.get("level") or 1,
                    "level_name": row.get("levelName") or "",
                    "description": row.get("functionDesc") or "",
                    "branch_label": _wrath_branch_label(row.get("functionDesc")),
                    "battle_effect": group_id
                    not in ("rogue_5_wrath_3", "rogue_5_wrath_4"),
                }
            )
    for bucket in grouped.values():
        gid = bucket["group"]
        bucket["battle_effect"] = gid not in ("rogue_5_wrath_3", "rogue_5_wrath_4")
        bucket["pacified_battle_effect"] = gid != "rogue_5_wrath_3"
    return list(grouped.values())


def _build_copper_groups(ext):
    copper_table = ext.get("copper") or {}
    copper_items = ext.get("copper_items") or {}
    gilds_table = ext.get("gild") or {}
    extra_defs = ext.get("extra_definitions") or {}
    groups = {}
    group_buff_ids = {}
    for cid, row in copper_table.items():
        if not row.get("buffItemIdList"):
            continue
        gid = row.get("groupId") or cid
        item_meta = copper_items.get(gid) or {}
        bucket = groups.setdefault(
            gid,
            {
                "group_id": gid,
                "name": item_meta.get("name") or gid,
                "usage": item_meta.get("usage") or "",
                "description": item_meta.get("description") or "",
                "rarity": item_meta.get("rarity"),
                "base_id": None,
                "variants_by_gild": {},
            },
        )
        gild_id = row.get("gildTypeId")
        if not gild_id:
            if bucket["base_id"] is None:
                bucket["base_id"] = cid
        elif gild_id not in bucket["variants_by_gild"]:
            bucket["variants_by_gild"][gild_id] = cid
        group_buff_ids.setdefault(gid, set()).update(row.get("buffItemIdList") or ())

    # Original table occasionally assigns the un-gilded *_a row to a sibling groupId
    # (e.g. rogue_5_copper_U_2_a -> group rogue_5_copper_U_1). Re-attach it when valid.
    for gid, bucket in groups.items():
        if bucket["base_id"] is None:
            candidate = f"{gid}_a"
            raw_base = copper_table.get(candidate)
            if (
                isinstance(raw_base, dict)
                and raw_base.get("gildTypeId") is None
                and raw_base.get("buffItemIdList")
            ):
                bucket["base_id"] = candidate
                group_buff_ids.setdefault(gid, set()).update(
                    raw_base.get("buffItemIdList") or ()
                )

    for gid, bucket in groups.items():
        non_gild_buffs = [
            bid
            for bid in group_buff_ids.get(gid, ())
            if not bid.startswith("rogue_5_gild_bat_")
        ]
        is_battle = any(
            has_battle_effect(extra_defs.get(bid)) for bid in non_gild_buffs
        )
        bucket["battle_effect"] = is_battle
        bucket["effect_scope"] = "battle" if is_battle else "exploration"

    ordered_groups = sorted(
        groups.values(), key=lambda item: 0 if item["battle_effect"] else 1
    )
    gild_battle_map = {}
    for row in copper_table.values():
        gid = row.get("gildTypeId")
        if not gid:
            continue
        for bid in row.get("buffItemIdList") or ():
            if bid.startswith("rogue_5_gild_bat_"):
                if has_battle_effect(extra_defs.get(bid)):
                    gild_battle_map[gid] = True
                else:
                    gild_battle_map.setdefault(gid, False)
    gilds = [
        {
            "id": gid,
            "name": row.get("gildName") or row.get("name") or gid,
            "description": row.get("gildDesc")
            or row.get("description")
            or row.get("desc")
            or "",
            "battle_effect": bool(gild_battle_map.get(gid, False)),
        }
        for gid, row in gilds_table.items()
    ]
    return ordered_groups, gilds


def _build_zones(zones_table):
    import re

    merged = []
    seen = set()
    for zid, row in zones_table.items():
        name = row.get("name") or zid
        is_sky = zid.startswith("zone_sky_")
        floor = None
        if not is_sky:
            match = re.match(r"^zone_(\d+)", zid)
            if match:
                floor = int(match.group(1))
        dedup_key = (is_sky, floor, name)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        label = (
            f"岁兽残识 · {name}"
            if is_sky
            else (f"第 {floor} 层 · {name}" if floor else name)
        )
        merged.append(
            {
                **row,
                "id": zid,
                "name": name,
                "label": label,
                "floor": floor,
                "is_sky": is_sky,
            }
        )
    merged.sort(
        key=lambda item: (1 if item["is_sky"] else 0, item["floor"] or 99, item["id"])
    )
    return merged


def catalog_rows(kind, catalog):
    if kind == "stages":
        rows = []
        for entry in common_rows("stages", catalog):
            extra = {}
            req = required_relics_for_stage(catalog.data, entry["stage_id"])
            if req:
                extra["required_relics"] = req
            rules = auto_variant_rules(
                entry["stage_id"], entry.get("level_variants") or ()
            )
            if rules:
                extra["auto_variant_rules"] = rules
            rows.append({**entry, **extra} if extra else entry)
        return rows
    if kind == "squads":
        band_refs = (
            catalog.data.get("extensions", {})
            .get("exploration", {})
            .get("band_refs", {})
        )
        rows = []
        for row in common_rows("squads", catalog):
            ref = band_refs.get(row["id"]) or {}
            band_level = ref.get("bandLevel")
            rows.append(
                {
                    **row,
                    **({"band_level": band_level} if band_level is not None else {}),
                }
            )
        return rows
    if kind != "exploration":
        return common_rows(kind, catalog)
    ext = catalog.data["extensions"]["exploration"]
    initial = {
        row["modeGrade"]: row
        for row in catalog.data["theme_inputs"]["init"]
        if row["modeId"] == 2
    }
    grades = [
        dict(
            grade=i,
            entry=initial_state(initial[i]),
            difficulty_id=f"2:{i}",
            wrath_phase=wrath_phase(i),
            description=ext["difficulties"][f"2:{i}"]["definition"]["ruleDesc"],
        )
        for i in range(19)
    ]
    dev_table = ext["common_development"]["developments"]
    diff_infos = ext["common_development"].get("developmentsDifficultyNodeInfos") or {}
    copper_groups, gilds = _build_copper_groups(ext)
    return dict(
        active_tools=list(ext.get("active_tools", {}).values()),
        grades=grades,
        grade_details=grades,
        zones=_build_zones(ext["zones"]),
        developments=[
            dict(
                id=k,
                name=r["buffName"],
                front=r["frontNodeId"],
                front_names=[
                    (dev_table.get(fid) or {}).get("buffName") or fid
                    for fid in (r.get("frontNodeId") or [])
                ],
                description=format_development_description(r),
                effects=r["buffDisplayInfo"],
                enable_grade=(diff_infos.get(k) or {}).get("enableGrade"),
                enable_desc=(diff_infos.get(k) or {}).get("enableDesc") or "",
                battle_effect=development_has_battle_effect(
                    r, is_gate=k in diff_infos or k == "rogue_5_outbuff_57"
                ),
            )
            for k, r in dev_table.items()
        ],
        wrath=list(ext["wrath"].values()),
        wrath_groups=_build_wrath_groups(ext["wrath"]),
        copper=[r for r in ext["copper"].values() if r["buffItemIdList"]],
        copper_groups=copper_groups,
        gilds=gilds,
        extra_buffs=[
            {"id": k, "effects": [b["key"] for b in row["buffs"]]}
            for k, row in ext["extra_definitions"].items()
        ],
    )
