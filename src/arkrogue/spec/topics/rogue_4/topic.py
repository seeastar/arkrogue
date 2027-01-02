"""Single-battle configuration for Sarkaz (rogue_4)."""

import copy
import re

from arkrogue.spec.battle_configuration import (
    ENTRY_SCHEMA,
    ConfigurationError,
    catalog_collection,
)
from arkrogue.spec.catalog_views import catalog_rows as common_rows
from arkrogue.spec.compiler import _operators, resolve_name, resolve_stage
from arkrogue.spec.diagnostics import issue
from arkrogue.spec.operator_pool import battle_entry
from arkrogue.spec.stage_selection import resolve_stage_selection
from .. import shared
from ..effect_estimates import estimate_relic_effect
from ..effects import development_has_battle_effect, format_development_description
from ..resources import battle_resources
from ..selection import _entry_targets, _selections
from ..stage_view import stage_summary as stage_summary
from ..box_layout import compile_boxes
from .disasters import _disaster_group
from .effects import battle_relics, check_carrier_count, compile_effects, resolve_relics
from .fragments import _HIDDEN_GROUPS as _FRAGMENT_HIDDEN_GROUPS, _SETTLEMENT_FRAGMENTS
from .schema import SCHEMA
from .stages import (
    ENDING_FINAL_IDS,
    RELIC_STAGE_RULES,
    ending_relic_hints,
    exclusive_relic_groups,
    required_relics_for_stage,
    resolve_relic_stage,
)
from ..relic_stage_links import exclusive_group_warning, stage_rule_warnings

relic_estimated_effect = estimate_relic_effect

ID = "rogue_4"
NAME = "萨卡兹的无终奇语"
DEFAULT_STAGE_ID = "ro4_n_1_1"
brief_resource_fields = {
    "rogue_4_gold": "gold",
    "rogue_4_shield": "shield",
    "rogue_4_fragment": "fragment_count",
}
resources = battle_resources(ID, include_duel_panels=False)
supports_stage_preview = False


def disaster_phase(grade):
    if grade >= 12:
        return "鼎盛期"
    if grade >= 6:
        return "扩张期"
    return "成型期"


def describe():
    fields = (
        (
            "/topic/exploration/grade",
            "直面魂灵",
            "探索与成长",
            "exploration.grades",
            "直面魂灵难度等级（0–18），决定基础敌人强化、入场状态、年代阶段与思维负荷档位。",
        ),
        (
            "/topic/exploration/zone_id",
            "当前区域",
            "探索与成长",
            "exploration.zones",
            "携带断章专属藏品时必填。普通区域只计入论断层数，诡谲断章内同时启用专属效果。",
        ),
        (
            "/topic/exploration/normal_zone_visits",
            "累计进入普通区域次数",
            "探索与成长",
            None,
            "难度 5 起必填，用于计算经过普通区域的难度强化。",
        ),
        (
            "/topic/exploration/developments",
            "历史重构",
            "探索与成长",
            "exploration.developments",
            "局外成长树节点，默认全选。",
        ),
        (
            "/topic/disasters",
            "年代",
            "年代",
            "exploration.disaster_groups",
            "根据直面魂灵难度自动对应成型期（0–5）/ 扩张期（6–11）/ 鼎盛期（12–18）。",
        ),
        (
            "/topic/fragment/active_buffs",
            "构想消耗效果",
            "构想",
            "exploration.fragment_buffs",
            "本场战斗已消耗生效的构想效果（F_01–F_31）。",
        ),
        (
            "/topic/fragment/is_weight_limit",
            "思维负荷超载",
            "构想",
            None,
            "勾选后按当前难度施加对应的超载惩罚（N5+ 费用+2，N11+ 费用+3，N18 额外攻-20% 技力回复-20%）。",
        ),
        (
            "/topic/fragment/count",
            "持有构想数量",
            "构想",
            None,
            "写入原版 fragmentCount 字段，供相关藏品按层数折算。",
        ),
        (
            "/topic/fragment/has_inspiration",
            "本场使用了灵感",
            "构想",
            None,
            "勾选表示本场战前消耗了一缕灵感入场：触发「私人巫术终端」（攻速 +35）与「魂灵护送分队」（再部署 −12s）；未勾选时触发「原始痕迹」（费用 −6）。",
        ),
        shared.ACTIVE_TOOL_FIELD,
        (
            "/topic/variant",
            "地图版本",
            "关卡",
            None,
            "默认使用最新替换图。手动选择 0 使用原图，1 起按原表顺序选择替换图。",
        ),
        (
            "/topic/fragment/carry_operators",
            "负荷干员",
            "干员",
            None,
            "携带构想负荷的参战干员（最多 3 名）；单场战斗内仅在携带「未叙魔王残片」（负荷干员攻击力 −30%）等关联藏品时生效。",
        ),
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
            "disasters",
            "fragment",
        ],
        operator_flags=["fragment_carry_operators"],
        catalog_extensions=["exploration"],
        ui={
            "experimental": True,
            "advanced_subtitle": "探索与成长、年代、构想、战术道具与入场状态",
            "grade_label": "直面魂灵（难度）",
            "grade_prefix": "难度",
            "entry_defaults": None,
            "preserve_empty_arrays": [
                "disasters",
                "enemy_hp_ratios",
                "exploration/developments",
                "fragment/carry_operators",
                "fragment/active_buffs",
            ],
            "operator_flags": [
                {
                    "key": "fragment_carrier",
                    "limit_constant": "charWeightSlot",
                    "label": "负荷干员",
                    "badge_class": "badge-info",
                    "target": "topic:fragment/carry_operators",
                    "help": "携带构想负荷的参战干员（最多 3 名）；单场战斗内仅在携带「未叙魔王残片」（负荷干员攻击力 −30%）等关联藏品时生效。",
                }
            ],
            "supports_level_variants": True,
            "auto_fill_zone_from_layer": True,
            "supports_box_layout": True,
            "error_path_hints": [
                ["历史重构", "/topic/exploration/developments"],
                ["年代", "/topic/disasters"],
                ["构想", "/topic/fragment/active_buffs"],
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
    carriers = options.get("fragment", {}).get("carry_operators")
    if carriers:
        for i, name in enumerate(carriers):
            path = f"/topic/fragment/carry_operators/{i}"
            carriers[i] = diagnostics.check(
                path,
                lambda n=name, p=path: resolve_name(
                    n, catalog_collection(data, "operators"), p
                ),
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
        raise ConfigurationError("萨卡兹目录中没有所选关卡", path="stage_id")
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
    sid = resolve_relic_stage(data, sid, relics)
    row = stages[sid]
    levels = [row["levelId"], *(row.get("levelReplaceIds") or [])]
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
    relics, portal_notices = battle_relics(relics, entry, exploration, data)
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
        node_context_note=f"萨卡兹节点按关卡分类重建，原表地图序号 {variant}",
    )
    if "stage_selection" in configuration:
        stage["selection"] = configuration["stage_selection"]
    needs_map = (
        grade >= 13
        or any(
            _disaster_group(key) == "rogue_4_disaster_1"
            for key in options.get("disasters", [])
        )
        or any(
            key in _FRAGMENT_HIDDEN_GROUPS
            for key in (options.get("fragment") or {}).get("active_buffs") or ()
        )
    )
    effects, meta, squad = compile_effects(
        ext,
        options,
        operators,
        squad,
        data,
        changes,
        sid,
        map_details=details(sid) if needs_map and details else None,
        portal_notices=portal_notices,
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


def validate_frozen_entry(rogue, catalog):
    entry = rogue.get("topic_entry") or {}
    indices = entry.get("fragment_carry_operator_indices")
    path = "/roguelike/topic_entry/fragment_carry_operator_indices"
    try:
        check_carrier_count(catalog.data["extensions"]["exploration"], indices, path)
    except ConfigurationError as error:
        return [issue(path, error.code, f"{error}。请修改源规格并重新生成战斗输入。")]
    return []


def validate_compiled(spec, compiled, diagnostics):
    if compiled[0]["roguelike"]["hp"] > compiled[0]["roguelike"]["max_hp"]:
        diagnostics.add("/entry/hp", "当前生命不能超过生命上限")


def _relic_uses_carry_operators(relic_row):
    for buff in (relic_row or {}).get("buffs") or ():
        if buff.get("key") != "global_buff_normal":
            continue
        for pair in buff.get("blackboard") or ():
            val = pair.get("valueStr") or ""
            if "fragment_carry_char" in val:
                return True
    return False


def effect_warnings(spec, catalog, config, compiled):
    warnings = []
    frozen = compiled[0]
    relics = frozen["roguelike"].get("relics") or ()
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
    final_conflict = exclusive_group_warning(
        held_ids,
        catalog.data,
        relic_ids=ENDING_FINAL_IDS,
        code="cli.rogue_4_final_series_multiple",
        message_template=(
            "同时携带了多件终结系列藏品（{names}）；原版按阶段迭代持有，"
            "同时携带会叠加重复属性并可能同时开启普通与强化波次，请确认是否刻意实验。"
        ),
    )
    if final_conflict:
        warnings.append(final_conflict)

    relics_table = catalog_collection(catalog.data, "relics")
    carry_relic_names = [
        (relics_table.get(rid) or {}).get("name") or rid
        for rid in held_ids
        if _relic_uses_carry_operators(relics_table.get(rid))
    ]
    carriers = (frozen["roguelike"].get("topic_entry") or {}).get(
        "fragment_carry_operator_indices"
    )
    if carry_relic_names and not carriers:
        names = "、".join(f"「{n}」" for n in carry_relic_names)
        warnings.append(
            issue(
                "/topic/fragment/carry_operators",
                "cli.rogue_4_carry_operators_missing",
                f"已携带依赖负荷干员的藏品（{names}），但未指定负荷干员，相关减益本场不会命中任何干员。",
            )
        )
    elif carriers and not carry_relic_names:
        warnings.append(
            issue(
                "/topic/fragment/carry_operators",
                "cli.rogue_4_carry_operators_unused",
                "已指定负荷干员，但当前未携带依赖负荷干员的关联藏品（如「未叙魔王残片」）。",
            )
        )
    return warnings


def effect_hints(spec, catalog, config, compiled, details):
    paths = {
        "special_stage": "/stage",
        "boss_grade": "/topic/exploration/grade",
        "portal_relics": "/topic/exploration/zone_id",
        "exploration_only": "/topic/exploration/developments",
        "map_trigger": "/topic/disasters",
        "fragment_map_trigger": "/topic/fragment/active_buffs",
    }
    return [
        issue(paths[row["kind"]], "cli." + row["kind"], row["rule"])
        for row in compiled[1]["rules"]
        if row.get("kind") in paths
    ]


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
    ending_hints = ending_relic_hints(catalog, stage_id, details=details)
    if ending_hints:
        hints["ending_relic_hints"] = ending_hints
    groups = exclusive_relic_groups(catalog, stage_id)
    if groups:
        hints["exclusive_relic_groups"] = groups
    return hints


def summarize(configuration, catalog, compiled, sources):
    rules = compiled[1]["rules"]
    for r in rules:
        if r.get("kind") in {"squad", "relic", "portal_relics"}:
            continue
        if r.get("verification") in {"未接入", "不适用"}:
            continue
        sources.append(
            dict(
                category="萨卡兹",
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


def _build_disaster_groups(disasters_table):
    grouped = {}
    for row in disasters_table.values():
        gid = _disaster_group(row["id"])
        bucket = grouped.setdefault(
            gid,
            {
                "group": gid,
                "name": row.get("name") or gid,
                "battle_effect": gid != "rogue_4_disaster_7",
                "levels": {},
            },
        )
        lvl = str(int(row.get("level") or 1))
        bucket["levels"][lvl] = {
            "id": row["id"],
            "level": int(row.get("level") or 1),
            "level_name": row.get("levelName") or "",
            "description": row.get("functionDesc") or "",
        }
    return list(grouped.values())


def _build_zones(zones_table):
    merged = []
    for zid, row in zones_table.items():
        name = row.get("name") or zid
        is_portal = zid.startswith("zone_portal_")
        floor = None
        if not is_portal:
            match = re.match(r"^zone_(\d+)", zid)
            if match:
                floor = int(match.group(1))
        if is_portal:
            kind, _, number = zid.removeprefix("zone_portal_").rpartition("_")
            title = {
                "normal": "常规",
                "revival": "复活",
                "travel": "旅行",
                "end": "结局",
            }.get(kind, kind)
            label = f"{name} · {title} {number}"
        else:
            label = f"第 {floor} 层 · {name}" if floor else name
        merged.append(
            {
                **row,
                "id": zid,
                "name": name,
                "label": label,
                "floor": floor,
                "is_portal": is_portal,
            }
        )
    merged.sort(
        key=lambda item: (
            1 if item["is_portal"] else 0,
            item["floor"] or 99,
            item["id"],
        )
    )
    return merged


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
    """Map Sarkaz global buff keys to pre-battle briefing panel modifiers."""
    if (
        buff_kind == "global_buff_normal"
        and global_key == "modify_fragment_carry_char_attribute[atk]"
        and isinstance(stats.get("atk"), (int, float))
    ):
        indices = (rogue.get("topic_entry") or {}).get(
            "fragment_carry_operator_indices"
        )
        if not indices:
            return []
        return [
            (
                "char",
                {**selectors, "slot_indices": set(indices)},
                1,
                "mul",
                {"atk": stats["atk"]},
            )
        ]
    return None


def catalog_rows(kind, catalog):
    if kind == "stages":
        rows = []
        for entry in common_rows("stages", catalog):
            req = required_relics_for_stage(catalog.data, entry["stage_id"])
            rows.append({**entry, "required_relics": req} if req else entry)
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
    grades = []
    for i in range(19):
        topic_ext = ext["difficulties"][f"2:{i}"].get("topic_extension") or {}
        grades.append(
            dict(
                grade=i,
                entry=initial_state(initial[i]),
                difficulty_id=f"2:{i}",
                disaster_phase=disaster_phase(i),
                description=ext["difficulties"][f"2:{i}"]["definition"]["ruleDesc"],
                weight_limit_desc=topic_ext.get("weightStatusLimitDesc") or "",
                overweight_tier=topic_ext.get("leftOverweightDesc") or "",
                relic_dev_level=topic_ext.get("relicDevLevel") or "",
                buff_desc=list(topic_ext.get("buffDesc") or []),
            )
        )
    dev_table = ext["common_development"]["developments"]
    diff_infos = ext["common_development"].get("developmentsDifficultyNodeInfos") or {}
    disasters_table = ext["disasters"]
    fragment_buffs = []
    for row in (ext.get("fragment_buffs") or {}).values():
        if not row.get("is_consumable"):
            continue
        fid = row["id"]
        is_settlement = fid in _SETTLEMENT_FRAGMENTS
        status_tag = "仅结算" if is_settlement else None
        fragment_buffs.append(
            {**row, "status_tag": status_tag, "battle_effect": not is_settlement}
        )
    fragment_buffs.sort(key=lambda item: 0 if item["battle_effect"] else 1)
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
                description=format_development_description(r)
                + (
                    "（仅探索，单场不增加构想）"
                    if any(
                        d["displayType"] == "display_bat_conceive"
                        for d in r["buffDisplayInfo"] or []
                    )
                    else ""
                ),
                effects=r["buffDisplayInfo"],
                enable_grade=(diff_infos.get(k) or {}).get("enableGrade"),
                enable_desc=(diff_infos.get(k) or {}).get("enableDesc") or "",
                battle_effect=development_has_battle_effect(
                    r, is_gate=k in diff_infos or k == "rogue_4_outbuff_70"
                ),
            )
            for k, r in dev_table.items()
        ],
        disasters=list(disasters_table.values()),
        disaster_groups=_build_disaster_groups(disasters_table),
        fragment_buffs=fragment_buffs,
        fragment_consts=ext.get("fragment_consts") or {},
    )
