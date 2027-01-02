"""Single-battle configuration for Mizuki & Caerula Arbor (rogue_2)."""

import copy

from arkrogue.spec.battle_configuration import (
    ENTRY_SCHEMA,
    ConfigurationError,
    catalog_collection,
)
from arkrogue.spec.catalog_views import catalog_rows as common_rows
from arkrogue.spec.compiler import _operators, resolve_stage
from arkrogue.spec.diagnostics import issue
from arkrogue.spec.operator_pool import battle_entry
from arkrogue.spec.stage_selection import resolve_stage_selection
from .. import shared
from ..box_layout import compile_boxes
from ..effect_estimates import estimate_relic_effect
from ..effects import development_has_battle_effect, format_development_description
from ..resources import battle_resources
from ..selection import _entry_targets, _selections
from ..stage_view import stage_summary as stage_summary
from .effects import CASUAL_RELIC_ID, compile_effects, default_san, san_label
from .schema import SCHEMA
from .stages import (
    ENDING_4_BRANCH_IDS,
    KNIGHT_DISABLE_RELIC_ID,
    KNIGHT_ENABLE_RELIC_ID,
    RELIC_STAGE_RULES,
    battle_stage,
    resolve_relic_stage,
    stage_hints as stage_hints,
)
from ..relic_stage_links import exclusive_group_warning, stage_rule_warnings

relic_estimated_effect = estimate_relic_effect
ID = "rogue_2"
NAME = "水月与深蓝之树"
DEFAULT_STAGE_ID = "ro2_n_1_1"
brief_resource_fields = {
    "rogue_2_gold": "gold",
    "rogue_2_shield": "shield",
    "rogue_2_population": "remain_population",
    "rogue_2_hp": "hp",
}
resources = battle_resources(ID, include_duel_panels=False)
supports_stage_preview = False


def extra_buff_display_meta(ext):
    return {
        key: {"category": "战斗骰子", "name": row["name"]}
        for key, row in (ext.get("dice_battle_relics") or {}).items()
    }


def describe():
    labels = {
        "mode": "模式",
        "exploration/grade": "波涛迭起难度",
        "exploration/zone_id": "当前区域",
        "exploration/normal_zone_visits": "累计进入普通区域次数",
        "exploration/developments": "成长节点（认知塑造）",
        "san": "灯火值",
        "battle_dice": "战斗骰子",
        "dice_roll": "骰子点数序列",
        "squad_buffs": "启示",
        "variations": "回响（大群的呼唤）",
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
            "san",
            "dice_roll",
            "squad_buffs",
            "variations",
        ],
        catalog_extensions=["exploration"],
        ui=dict(
            experimental=True,
            advanced_subtitle="波涛迭起、灯火与骰子、排异反应、启示与回响",
            grade_label="波涛迭起（难度）",
            grade_prefix="难度",
            entry_defaults=None,
            preserve_empty_arrays=[
                "exploration/developments",
                "squad_buffs",
                "variations",
                "dice_roll",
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
                    "san": "灯火与骰子",
                    "battle_dice": "灯火与骰子",
                    "dice_roll": "灯火与骰子",
                    "squad_buffs": "启示与回响",
                    "variations": "启示与回响",
                    "active_tool": "战术道具",
                }.get(k, "探索与成长"),
                source={
                    "exploration/grade": "exploration.grades",
                    "exploration/zone_id": "exploration.zones",
                    "exploration/developments": "exploration.developments",
                    "active_tool": "exploration.active_tools",
                    "battle_dice": "exploration.dice_battle_relics",
                    "squad_buffs": "exploration.squad_buffs",
                    "variations": "exploration.variations",
                }.get(k),
                description={
                    "mode": "波涛迭起（0–18）或浪静风平（静音小队，modeDifficulty=1）。",
                    "exploration/normal_zone_visits": "波涛迭起难度 1 起必填，含第 1 层，不计绀碧摇篮。",
                    "san": "0 寂灭，1–49 暗淡，50–99 摇曳，100 通明；省略时按难度扣除初始灯火。",
                    "dice_roll": "预设战斗骰子点数（1–12，用逗号分隔）。",
                    "battle_dice": "可选六/八/十二面战斗骰子装置卡。",
                    "squad_buffs": "本场已激活的启示（经验与随机藏品项标为不适用）。",
                    "variations": "本层触发的大群的呼唤（回响）。",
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
    return {
        "hp": row["initialHp"],
        "max_hp": row["initialMaxHp"],
        "shield": row["initialShield"],
        "gold": row["initialGold"],
        "remain_population": row["initialPopulation"],
    }


def _battle_dice_faces(ext):
    faces = {}
    for row in (ext.get("dice") or {}).values():
        battle_id = row.get("battleDiceId")
        count = row.get("diceFaceCount")
        if battle_id and isinstance(count, int) and count > 0:
            faces[battle_id] = max(faces.get(battle_id, 0), count)
    return faces


def _dice_roll_face_error(ext, battle_dice, dice_roll):
    if not battle_dice or not dice_roll:
        return None
    max_faces = _battle_dice_faces(ext).get(battle_dice)
    if max_faces is None:
        return None
    overflow = [n for n in dice_roll if n > max_faces]
    if overflow:
        bad = "、".join(str(n) for n in overflow)
        return (
            f"骰子点数 {bad} 超过所选战斗骰子 {battle_dice} 的面数上限（1–{max_faces}）"
        )
    return None


def _char_buff_display_name(key, row, dup_names):
    name = row["outerName"]
    if name in dup_names and any(
        b.get("key") == "char_shared_data" for b in (row.get("buffs") or ())
    ):
        return f"{name}（同化进化 / N16+）"
    return name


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
    if (
        mode == "normal"
        and grade >= 1
        and not options["exploration"].get("normal_zone_visits")
    ):
        diagnostics.add(
            "/topic/exploration/normal_zone_visits",
            "难度 1 起请填写累计进入普通区域的次数（含第 1 层，不含绀碧摇篮）",
        )
    ext = data["extensions"]["exploration"]
    dice_error = _dice_roll_face_error(
        ext, options.get("battle_dice"), options.get("dice_roll")
    )
    if dice_error:
        diagnostics.add("/topic/dice_roll", dice_error)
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
        raise ConfigurationError("水月目录中没有所选关卡", path="stage_id")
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
    effects = compile_effects(
        ext, options, data, relics=relics, char_buffs=entry["char_buffs"]
    )

    meta = {}
    san = options.get("san")
    if san is None:
        san = default_san(mode, grade)
    meta["san"] = san
    dice_roll = options.get("dice_roll")
    if dice_roll:
        meta["dice_roll"] = list(dice_roll)
    battle_dice = options.get("battle_dice")
    if battle_dice:
        if battle_dice not in (ext.get("dice_battle_relics") or {}):
            raise ConfigurationError(
                f"未知战斗骰子 {battle_dice}", path="/topic/battle_dice"
            )
        dice_error = _dice_roll_face_error(ext, battle_dice, dice_roll)
        if dice_error:
            raise ConfigurationError(dice_error, path="/topic/dice_roll")
        meta.setdefault("extra_buffs", []).append({"id": battle_dice, "layer": 1})

    san_desc = san_label(ext.get("san_ranges") or [], san)
    effects["provenance"].append(
        dict(
            rule=f"灯火 {san}" + (f"（{san_desc}）" if san_desc else ""),
            origin="original_definition",
            source="roguelike_topic_table.modules.rogue_2.sanCheck",
            verification="实验性",
            material_version=data["material_version"],
        )
    )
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
        topic_entry=meta,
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


_BASE_MUTATION_IDS = frozenset(f"rogue_2_mutation_{i}" for i in range(1, 13))
_COMBO_MUTATION_IDS = frozenset(f"rogue_2_mutation_{i}" for i in range(13, 19))


def _mutation_tier(key):
    if key in _COMBO_MUTATION_IDS:
        return "combo_n17"
    if key == "rogue_2_mutation_19":
        return "evolution"
    if key in {f"rogue_2_mutation_{i}" for i in range(9, 13)}:
        return "evolved_n16"
    if key in {f"rogue_2_mutation_{i}" for i in range(5, 9)}:
        return "enhanced"
    return "base"


def effect_warnings(spec, catalog, config, compiled):
    warnings = []
    frozen = compiled[0]
    rogue = frozen["roguelike"]
    relics = rogue.get("relics") or ()
    held_ids = {row.get("id") for row in relics if isinstance(row, dict)}
    topic_opts = spec.get("topic") or {}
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
    branch_conflict = exclusive_group_warning(
        held_ids,
        catalog.data,
        relic_ids=ENDING_4_BRANCH_IDS,
        code="cli.rogue_2_ending4_branch_multiple",
        message_template=(
            "同时携带了多件结局四分支藏品（{names}）；原版中三选一持有，请确认是否刻意叠加测试。"
        ),
    )
    if branch_conflict:
        warnings.append(branch_conflict)
    if KNIGHT_DISABLE_RELIC_ID in held_ids and KNIGHT_ENABLE_RELIC_ID not in held_ids:
        warnings.append(
            issue(
                "/relics",
                "cli.rogue_2_knight_disable_without_enable",
                "已携带「退行的罗辛南特」但未携带「海潮的气息」；单独携带不会产生额外战斗效果。",
            )
        )
    if topic_opts.get("mode") == "casual":
        raw_grade = (topic_opts.get("exploration") or {}).get("grade", 0)
        if raw_grade:
            warnings.append(
                issue(
                    "/topic/exploration/grade",
                    "cli.casual_ignores_grade",
                    f"浪静风平模式固定按 modeDifficulty=1（静音小队）编译，已忽略波涛迭起难度 {raw_grade}",
                )
            )
        if CASUAL_RELIC_ID in held_ids:
            warnings.append(
                issue(
                    "/relics",
                    "cli.casual_duplicate_relic",
                    f"浪静风平模式已自动应用「静音小队」（{CASUAL_RELIC_ID}），无需重复携带；本次已自动去重",
                )
            )
    else:
        grade = (rogue.get("exploration") or {}).get("grade", 0)
        buff_ids = {
            row.get("id")
            for row in (rogue.get("entry") or {}).get("char_buffs") or ()
            if isinstance(row, dict)
        }
        if grade >= 17 and (buff_ids & _BASE_MUTATION_IDS):
            warnings.append(
                issue(
                    "/entry/char_buffs",
                    "cli.rogue_2_n17_base_mutation",
                    "波涛迭起 17 级起原版由组合排异反应（mutation_13–18）取代基础排异反应；请确认是否刻意选用旧版单项。",
                )
            )
        elif grade < 17 and (buff_ids & _COMBO_MUTATION_IDS):
            warnings.append(
                issue(
                    "/entry/char_buffs",
                    "cli.rogue_2_combo_mutation_low_grade",
                    "当前难度低于 17 级，组合排异反应在原版仅从波涛迭起 17 级起出现。",
                )
            )
    if topic_opts.get("dice_roll") and not topic_opts.get("battle_dice"):
        warnings.append(
            issue(
                "/topic/dice_roll",
                "cli.dice_roll_without_battle_dice",
                "已填写骰子点数序列但未选择战斗骰子，点数不会在战斗中消耗",
            )
        )
    return warnings


def effect_hints(spec, catalog, config, compiled, details):
    hints = []
    rogue = compiled[0]["roguelike"]
    held_ids = {
        row.get("id") for row in (rogue.get("relics") or ()) if isinstance(row, dict)
    }
    if KNIGHT_ENABLE_RELIC_ID in held_ids and KNIGHT_DISABLE_RELIC_ID in held_ids:
        hints.append(
            issue(
                "/relics",
                "cli.rogue_2_knight_disabled_by_rocinante",
                "同时携带「海潮的气息」与「退行的罗辛南特」：本场禁用【猎潮的骑士】出现，且第五层结局保持为「认知即重担」。",
            )
        )
    return hints


def summarize(configuration, catalog, compiled, sources):
    rules = compiled[1]["rules"]
    for r in rules:
        if r.get("kind") in {"squad", "relic"}:
            continue
        if r.get("verification") in {"未接入", "不适用"}:
            continue
        sources.append(
            dict(
                category="水月",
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
    for i in range(19):
        row = ext["difficulties"][f"2:{i}"]
        grades.append(
            dict(
                grade=i,
                entry=initial_state(initial[i]),
                difficulty_id=f"2:{i}",
                description=row["definition"]["ruleDesc"],
                add_description=row["definition"].get("addDesc") or "",
                default_san=default_san("normal", i),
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
    dice_faces = _battle_dice_faces(ext)
    char_buffs_raw = ext.get("char_buffs") or {}
    name_counts = {}
    for row in char_buffs_raw.values():
        name_counts[row["outerName"]] = name_counts.get(row["outerName"], 0) + 1
    dup_names = {name for name, count in name_counts.items() if count > 1}
    dev_table = ext["developments"]
    return dict(
        active_tools=list(ext["active_tools"].values()),
        grades=grades,
        grade_details=grades,
        zones=zones,
        san_ranges=ext.get("san_ranges") or [],
        dice_battle_relics=[
            {**row, "face_count": dice_faces.get(key)}
            for key, row in (ext.get("dice_battle_relics") or {}).items()
        ],
        char_buffs=[
            dict(
                id=k,
                name=_char_buff_display_name(k, v, dup_names),
                inner_name=v["innerName"],
                description=v["functionDesc"],
                buff_type=v["buffType"],
                tier=_mutation_tier(k),
            )
            for k, v in char_buffs_raw.items()
        ],
        squad_buffs=[
            dict(
                id=k,
                name=v["innerName"],
                description=v["functionDesc"],
                battle_effect=k
                not in {
                    "rogue_2_virtue_3",
                    "rogue_2_virtue_7",
                    "rogue_2_virtue_10",
                    "rogue_2_virtue_14",
                },
            )
            for k, v in (ext.get("squad_buffs") or {}).items()
        ],
        variations=[
            dict(
                id=k,
                name=v["innerName"],
                description=v["functionDesc"],
                battle_effect=k
                in {
                    "rogue_2_variation_2",
                    "rogue_2_variation_5",
                    "rogue_2_variation_6",
                },
            )
            for k, v in (ext.get("variations") or {}).items()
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
                battle_effect=development_has_battle_effect(r),
            )
            for k, r in dev_table.items()
        ],
    )
