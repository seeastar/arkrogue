"""Single-battle configuration for Phantom & Crimson Solitaire (rogue_1)."""

import copy

from arkrogue.spec.battle_configuration import (
    ENTRY_SCHEMA,
    ConfigurationError,
    catalog_collection,
)
from arkrogue.spec.catalog_views import catalog_rows as common_rows
from arkrogue.spec.compiler import _operator, _operators, resolve_stage
from arkrogue.spec.diagnostics import issue
from arkrogue.spec.operator_pool import battle_entry
from arkrogue.spec.stage_selection import resolve_stage_selection
from .. import shared
from ..box_layout import compile_boxes
from ..effect_estimates import estimate_relic_effect
from ..effects import development_has_battle_effect, format_development_description
from ..relic_stage_links import stage_rule_warnings
from ..resources import battle_resources
from ..selection import _entry_targets, _selections
from ..stage_view import stage_summary as stage_summary
from .effects import (
    CASUAL_RELIC_ID,
    ELITE_ONLY_FUSIONS,
    RECONSTRUCTED_CAPSULES,
    RECONSTRUCTED_FUSIONS,
    RECONSTRUCTED_VARIATIONS,
    TEMP_OPERATOR_CAPSULE_ID,
    compile_effects,
)
from .schema import SCHEMA
from .stages import (
    RELIC_STAGE_RULES,
    battle_stage,
    resolve_relic_stage,
    stage_hints as stage_hints,
)

relic_estimated_effect = estimate_relic_effect
ID = "rogue_1"
NAME = "傀影与猩红孤钻"
DEFAULT_STAGE_ID = "ro1_n_1_1"
brief_resource_fields = {
    "rogue_1_gold": "gold",
    "rogue_1_shield": "shield",
    "rogue_1_population": "remain_population",
    "rogue_1_hp": "hp",
}
resources = battle_resources(ID, include_duel_panels=False)
supports_stage_preview = False


def describe():
    labels = {
        "mode": "模式",
        "exploration/grade": "正式调查难度",
        "exploration/zone_id": "当前区域",
        "exploration/developments": "成长节点（剧场准备）",
        "variations": "幻觉",
        "fusions": "幻觉融合",
        "capsules": "猩红剧目",
        "temporary_operators": "临时干员",
        "active_tool": "战术道具",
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
            "variations",
            "fusions",
            "capsules",
            "temporary_operators",
        ],
        catalog_extensions=["exploration"],
        ui=dict(
            experimental=True,
            advanced_subtitle="正式调查、剧场成长、幻觉与融合、猩红剧目",
            grade_label="正式调查（难度）",
            grade_prefix="难度",
            entry_defaults=None,
            preserve_empty_arrays=[
                "exploration/developments",
                "variations",
                "fusions",
                "capsules",
                "temporary_operators",
            ],
            operator_flags=[],
            supports_level_variants=False,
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
                    "variations": "幻觉与剧目",
                    "fusions": "幻觉与剧目",
                    "capsules": "幻觉与剧目",
                    "temporary_operators": "幻觉与剧目",
                    "active_tool": "战术道具",
                }.get(k, "探索与成长"),
                source={
                    "exploration/grade": "exploration.grades",
                    "exploration/zone_id": "exploration.zones",
                    "exploration/developments": "exploration.developments",
                    "variations": "exploration.variations",
                    "fusions": "exploration.fusions",
                    "capsules": "exploration.capsules",
                    "active_tool": "exploration.active_tools",
                }.get(k),
                description={
                    "mode": "正式调查（0–15）或古堡观光（静音小队，modeDifficulty=1）。",
                    "variations": "本层遭遇的幻觉（13 项，探索项标为不适用）。",
                    "fusions": "正式调查 11 级起的幻觉融合效果（7 项）。",
                    "capsules": "正式调查 6 级起的猩红剧目（26 项，按战斗节点筛选）。",
                    "temporary_operators": "剧目《赫里亚之辉》在紧急作战中临时加入编队的 1 名支援干员。",
                }.get(k, v),
            )
            for k, v in labels.items()
        ],
    )


def default_topic_options():
    return {
        "mode": "normal",
        "exploration": {"grade": 0},
        "emergency_operators": [],
    }


def initial_state(row):
    hp = row["initialHp"]
    return {
        "hp": hp,
        "max_hp": row["initialMaxHp"] or hp,
        "shield": row["initialShield"],
        "gold": row["initialGold"],
        "remain_population": row["initialPopulation"],
    }


def _mode_id(mode):
    return 1 if mode == "casual" else 2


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
    mode = options.get("mode", "normal")
    grade = 0 if mode == "casual" else options["exploration"].get("grade", 0)
    entry = shared.empty_entry_state()
    if "special_enemies" in spec:
        entry["special_enemies"] = spec["special_enemies"]
    if "random_spawns" in spec:
        entry["random_spawns"] = spec["random_spawns"]
    if "box_layout" in spec:
        options["box_layout"] = spec["box_layout"]
    _entry_targets(spec, entry, options, catalog, roster, relics, diagnostics)
    rows = data["theme_inputs"]["init"]
    mode_id = _mode_id(mode)
    defaults = next(
        (r for r in rows if r["modeId"] == mode_id and r["modeGrade"] == grade), None
    )
    if defaults is None:
        diagnostics.add("/topic/exploration/grade", "当前材料没有该难度的入场状态")
        return {}, warnings
    initial = initial_state(defaults)
    for key, value in spec.get("entry", {}).items():
        if key not in ("char_buffs", "random_targets"):
            initial[key] = value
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
        raise ConfigurationError("傀影目录中没有所选关卡", path="stage_id")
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
    mode = options.get("mode", "normal")
    grade = 0 if mode == "casual" else exploration.get("grade", 0)
    sid = resolve_relic_stage(data, sid, relics)
    row = stages[sid]
    levels = [row["levelId"], *(row.get("levelReplaceIds") or [])]
    variant = 0

    details = stage_details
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
    effects = compile_effects(ext, options, data, stage=stage, relics=relics)

    meta = {}
    temporary = options.get("temporary_operators", [])
    has_temp_capsule = TEMP_OPERATOR_CAPSULE_ID in (options.get("capsules") or ())
    if temporary and not has_temp_capsule:
        raise ConfigurationError(
            "临时干员必须与猩红剧目《赫里亚之辉》（rogue_1_capsule_7）一起指定",
            path="/topic/temporary_operators",
        )
    if has_temp_capsule and stage["node_type"] == 2:
        if not temporary:
            raise ConfigurationError(
                "紧急作战中启用《赫里亚之辉》（rogue_1_capsule_7）须指定 1 名临时干员",
                path="/topic/temporary_operators",
            )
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
        exploration={**exploration, "grade": grade},
        generated_effects=effects,
    )
    return (
        dict(stage=stage, operators=operators, roguelike=frozen),
        [],
        {
            "rules": effects["provenance"],
            "variant": variant,
            "auto_variant": False,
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
    topic_opts = spec.get("topic") or {}
    stage = frozen.get("stage") or {}
    actual_stage = stage.get("id")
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
    if topic_opts.get("mode") == "casual":
        raw_grade = (topic_opts.get("exploration") or {}).get("grade", 0)
        if raw_grade:
            warnings.append(
                issue(
                    "/topic/exploration/grade",
                    "cli.casual_ignores_grade",
                    f"古堡观光模式固定按 modeDifficulty=1（静音小队）编译，已忽略正式调查难度 {raw_grade}",
                )
            )
        if CASUAL_RELIC_ID in held_ids:
            warnings.append(
                issue(
                    "/relics",
                    "cli.casual_duplicate_relic",
                    f"古堡观光模式已自动应用「“静音小队”」（{CASUAL_RELIC_ID}），无需重复携带；本次已自动去重",
                )
            )
    ext = catalog.data["extensions"]["exploration"]
    fusion_table = ext.get("fusions") or {}
    for fid in topic_opts.get("fusions") or ():
        if fid in ELITE_ONLY_FUSIONS and stage.get("node_type") != 2:
            row = fusion_table.get(fid) or {}
            warnings.append(
                issue(
                    "/topic/fusions",
                    "cli.rogue_1_fusion_elite_only",
                    f"幻觉融合「{row.get('name') or fid}」仅在紧急作战中生效，当前非紧急节点不会触发。",
                )
            )
    capsule_table = ext.get("capsules") or {}
    for cid in topic_opts.get("capsules") or ():
        row = capsule_table.get(cid)
        if (
            row
            and row.get("battle_scope") == "elite_only"
            and stage.get("node_type") != 2
        ):
            warnings.append(
                issue(
                    "/topic/capsules",
                    "cli.rogue_1_capsule_elite_only",
                    f"剧目「{row.get('name') or cid}」仅在紧急作战中生效，当前非紧急节点不会触发。",
                )
            )
    return warnings


def effect_hints(spec, catalog, config, compiled, details):
    return []


def summarize(configuration, catalog, compiled, sources):
    rules = compiled[1]["rules"]
    for r in rules:
        if r.get("kind") in {"squad", "relic"}:
            continue
        if r.get("verification") in {"未接入", "不适用"}:
            continue
        sources.append(
            dict(
                category="傀影",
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
        row = ext["difficulties"][f"2:{i}"]
        grades.append(
            dict(
                grade=i,
                entry=initial_state(initial[i]),
                difficulty_id=f"2:{i}",
                description=row["definition"]["ruleDesc"],
                add_description=row["definition"].get("addDesc") or "",
            )
        )
    portal_zones = set(ext.get("portal_zones") or [])
    zones = [
        dict(
            id=k,
            name=v["name"],
            floor=int(k.split("_")[1])
            if k.startswith("zone_") and k not in portal_zones
            else None,
            is_portal=k in portal_zones,
            is_special=k in portal_zones,
            region_kind="portal" if k in portal_zones else "normal",
            label=f"{v['name']}（特殊层）" if k in portal_zones else v["name"],
        )
        for k, v in (ext.get("zones") or {}).items()
    ]
    dev_table = ext["developments"]
    variations = [
        dict(
            id=k,
            name=v.get("innerName") or k,
            description=v.get("functionDesc") or "",
            variation_type=v.get("type"),
            battle_effect=k in RECONSTRUCTED_VARIATIONS,
        )
        for k, v in sorted(
            (ext.get("variations") or {}).items(),
            key=lambda kv: (
                int(kv[0].rsplit("_", 1)[-1])
                if kv[0].rsplit("_", 1)[-1].isdigit()
                else 999
            ),
        )
    ]
    fusions = [
        dict(
            id=k,
            name=v.get("name") or k,
            description=v.get("functionDesc") or "",
            variation_type=v.get("type"),
            battle_effect=k in RECONSTRUCTED_FUSIONS,
        )
        for k, v in sorted(
            (ext.get("fusions") or {}).items(),
            key=lambda kv: (
                int(kv[0].rsplit("_", 1)[-1])
                if kv[0].rsplit("_", 1)[-1].isdigit()
                else 999
            ),
        )
    ]
    capsules = [
        dict(
            id=k,
            name=v.get("name") or k,
            description=v.get("usage") or "",
            mask_type=v.get("mask_type"),
            is_crimson=bool(v.get("is_crimson")),
            battle_scope=v.get("battle_scope") or "non_battle",
            battle_effect=k in RECONSTRUCTED_CAPSULES,
        )
        for k, v in (ext.get("capsules") or {}).items()
    ]
    return dict(
        active_tools=list(ext["active_tools"].values()),
        grades=grades,
        grade_details=grades,
        zones=zones,
        variations=variations,
        fusions=fusions,
        capsules=capsules,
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
                battle_effect=development_has_battle_effect(r),
            )
            for k, r in dev_table.items()
        ],
    )
