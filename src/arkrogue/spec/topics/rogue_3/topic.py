"""Single-battle configuration for Sami."""

import copy

from arkrogue.spec.battle_configuration import (
    ENTRY_SCHEMA,
    ConfigurationError,
    catalog_collection,
)
from arkrogue.spec.catalog_views import catalog_rows as common_rows
from arkrogue.spec.compiler import _operator, _operators, resolve_stage
from arkrogue.spec.operator_pool import battle_entry
from arkrogue.spec.stage_selection import resolve_stage_selection
from .. import shared
from ..effect_estimates import estimate_relic_effect
from ..effects import development_has_battle_effect, format_development_description
from ..resources import battle_resources
from ..selection import _entry_targets, _selections
from ..stage_view import stage_summary as stage_summary
from ..box_layout import compile_boxes
from .effects import (
    TEMP_EFFECT,
    TOTEM_NAMES,
    chaos_buffs,
    compile_effects,
    resolve_relics,
    variation_buffs,
)
from .stages import battle_stage, stage_hints as stage_hints
from .schema import SCHEMA

relic_estimated_effect = estimate_relic_effect
ID = "rogue_3"
NAME = "探索者的银凇止境"
DEFAULT_STAGE_ID = "ro3_n_1_1"
brief_resource_fields = {
    "rogue_3_gold": "gold",
    "rogue_3_shield": "shield",
    "rogue_3_population": "remain_population",
    "rogue_3_hp": "hp",
}
resources = battle_resources(ID, include_duel_panels=False)
supports_stage_preview = False


def describe():
    labels = {
        "exploration/grade": "挑战自然",
        "exploration/normal_zone_visits": "累计进入普通区域次数",
        "exploration/developments": "成长节点",
        "chaos": "坍缩范式",
        "variations": "冰原异变",
        "totem_effects": "密文宣告效果",
        "temporary_operators": "临时干员",
        "active_tool": "战术道具",
        "variant": "地图序号",
    }
    return dict(
        id=ID,
        name=NAME,
        experimental=True,
        capabilities=[
            "exploration",
            "box_layout",
            "special_enemies",
            "random_spawns",
            "chaos",
            "variations",
            "totem_effects",
            "temporary_operators",
        ],
        catalog_extensions=["exploration"],
        ui=dict(
            experimental=True,
            advanced_subtitle="挑战自然、坍缩范式、密文板与冰原异变",
            grade_label="挑战自然（难度）",
            grade_prefix="难度",
            entry_defaults=None,
            preserve_empty_arrays=[
                "exploration/developments",
                "chaos",
                "variations",
                "totem_effects",
                "temporary_operators",
            ],
            operator_flags=[],
            supports_level_variants=True,
            auto_fill_zone_from_layer=True,
            supports_box_layout=True,
            error_path_hints=[[v, "/topic/" + k] for k, v in labels.items()],
        ),
        topic_schema=copy.deepcopy(SCHEMA),
        fields=[
            dict(
                path="/topic/" + k,
                label=v,
                group={
                    "chaos": "坍缩范式与冰原异变",
                    "variations": "坍缩范式与冰原异变",
                    "totem_effects": "密文板",
                    "temporary_operators": "密文板",
                    "active_tool": "战术道具",
                }.get(k, "探索与成长"),
                source={
                    "exploration/grade": "exploration.grades",
                    "exploration/developments": "exploration.developments",
                    "active_tool": "exploration.active_tools",
                    "chaos": "exploration.chaos",
                    "totem_effects": "exploration.totem_effects",
                    "variations": "exploration.variations",
                }.get(k),
                description={
                    "exploration/normal_zone_visits": "难度 5 起必填，包含第一层，不计深埋迷境。",
                    "totem_effects": "选择本场生效的密文板效果。协语额外效果可与基础效果同时勾选。",
                    "temporary_operators": "精英干员临时加入编队时填写一名干员。",
                }.get(k, v),
            )
            for k, v in labels.items()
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
    squad, relics = _selections(spec, catalog, diagnostics, direct_band=True)
    grade = options["exploration"].get("grade", 0)
    if grade >= 5 and not options["exploration"].get("normal_zone_visits"):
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
        raise ConfigurationError("银凇目录中没有所选关卡", path="stage_id")
    row = stages[sid]
    operators, rogue, relics, squad = shared.shared_inputs(
        configuration, catalog, direct_band=True
    )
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
    exploration = options.setdefault("exploration", {})
    if "developments" in options:
        if "developments" in exploration:
            raise ConfigurationError("成长节点只能指定一次", path="/topic/developments")
        exploration["developments"] = options.pop("developments")
    ext = data["extensions"]["exploration"]
    grade = exploration.get("grade", 0)
    levels = [row["levelId"], *(row.get("levelReplaceIds") or [])]
    explicit_variant = options.get("variant")
    if explicit_variant is not None:
        if not 0 <= explicit_variant < len(levels):
            raise ConfigurationError(
                "该关卡没有所选地图变体", path="roguelike.topic_options.variant"
            )
        variant = explicit_variant
    else:
        variant = len(levels) - 1

    details = (
        (lambda key: stage_details(f"{key}@{variant}" if variant else key))
        if stage_details is not None
        else None
    )

    relics, changes = resolve_relics(relics, ext, grade, data)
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

    stage = battle_stage(sid, row, data, variant)
    if "stage_selection" in configuration:
        stage["selection"] = configuration["stage_selection"]
    effects = compile_effects(ext, options, data, changes)
    meta = {}
    temporary = options.get("temporary_operators", [])
    if bool(temporary) != (TEMP_EFFECT in options.get("totem_effects", [])):
        raise ConfigurationError(
            "临时干员与密文板 node_effect_R_E4_b 必须一起指定",
            path="/topic/temporary_operators",
        )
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
            "auto_variant": explicit_variant is None and len(levels) > 1,
        },
    )


def validate_compiled(spec, compiled, diagnostics):
    if compiled[0]["roguelike"]["hp"] > compiled[0]["roguelike"]["max_hp"]:
        diagnostics.add("/entry/hp", "当前生命不能超过生命上限")


def effect_warnings(spec, catalog, config, compiled):
    return []


def effect_hints(spec, catalog, config, compiled, details):
    return []


def summarize(configuration, catalog, compiled, sources):
    rules = compiled[1]["rules"]
    for r in rules:
        if r.get("kind") in {"squad", "relic", "portal_relics"}:
            continue
        if r.get("verification") in {"未接入", "不适用"}:
            continue
        sources.append(
            dict(
                category="银凇",
                name=r["rule"],
                description="",
                targets=[],
            )
        )
    rogue = compiled[0]["roguelike"]
    return {
        "experimental": True,
        "rules": rules,
        "verification": {
            state: sum(r["verification"] == state for r in rules)
            for state in ("已对照", "已实测", "实验性", "未接入", "不适用")
        },
        "variant": compiled[1]["variant"],
        "auto_variant": compiled[1]["auto_variant"],
        "exploration": rogue["exploration"],
    }


def catalog_rows(kind, catalog):
    if kind != "exploration":
        return common_rows(kind, catalog)
    ext = catalog.data["extensions"]["exploration"]
    initial = {
        row["modeGrade"]: row
        for row in catalog.data["theme_inputs"]["init"]
        if row["modeId"] == 2
    }
    grades = []
    for i in range(16):
        topic_ext = ext["difficulties"][f"2:{i}"].get("topic_extension") or {}
        grades.append(
            dict(
                grade=i,
                entry=initial_state(initial[i]),
                difficulty_id=f"2:{i}",
                description=ext["difficulties"][f"2:{i}"]["definition"]["ruleDesc"],
                relic_dev_level=topic_ext.get("relicDevLevel") or "",
            )
        )
    dev_table = ext["developments"]
    diff_infos = ext["gates"]
    return dict(
        active_tools=list(ext["active_tools"].values()),
        grades=grades,
        grade_details=grades,
        zones=[],
        chaos=[
            dict(
                id=k,
                name=v["name"],
                description=v["functionDesc"],
                family=v["prevChaosId"] or k,
                battle_effect=bool(chaos_buffs(k)),
            )
            for k, v in ext["chaos"].items()
        ],
        variations=[
            dict(
                id=k,
                name=(
                    "行商异变"
                    if k == "variation_shop"
                    else "庇护异变"
                    if k == "variation_shelter"
                    else f"冰原异变 {v.get('outerName') or k.rsplit('_', 1)[-1]}"
                ),
                description=v["desc"],
                battle_effect=bool(variation_buffs(k)),
            )
            for k, v in ext["variations"].items()
        ],
        totem_effects=[
            dict(
                id=k,
                battle_effect=k in TOTEM_NAMES and k != "node_effect_B_E1_a",
                name=TOTEM_NAMES.get(k, k + "（仅探索）"),
                group="_".join(k.split("_")[:-1]) if "_" in k else k,
                kind="synergy" if k.endswith(("_b", "_c")) else "base",
                description=(
                    "协语附加效果，可与同色基础密文板同时勾选"
                    if k.endswith(("_b", "_c"))
                    else "基础密文板战斗效果"
                    if k in TOTEM_NAMES and k != "node_effect_B_E1_a"
                    else "仅探索适用，单场战斗无直接数值效果"
                ),
            )
            for k, v in ext["totem_effects"].items()
        ],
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
                battle_effect=development_has_battle_effect(r, is_gate=k in diff_infos),
            )
            for k, r in dev_table.items()
        ],
    )
