"""Black Forest specification fields and battle diagnostics."""

from functools import cache
from arkrogue.spec.battle_configuration import catalog_collection

import copy
import json
from pathlib import Path

from arkrogue.spec.topics.resources import battle_resources
from arkrogue.spec.topics.selection import _selections, _entry_targets

from arkrogue.spec.topics.rogue_6.box_layout import compile_boxes
from arkrogue.spec.battle_configuration import ENTRY_SCHEMA
from arkrogue.spec.topics.rogue_6.exploration_context import region_kind
from arkrogue.spec.relic_inputs import relic_inputs
from arkrogue.spec.topics import shared
from arkrogue.spec.topics.rogue_6.triggered_scraps import SCRAPS, WHITE_FISH
from arkrogue.spec.topics.rogue_6.validation import (
    _exploration_state,
    inventory_value_required,
)
from arkrogue.spec.stage_selection import resolve_stage_selection
from .stages import (
    EXPLORER_RELIC_SPECS,
    RELIC_STAGE_RULES,
    ending_relic_hints,
    explorer_relic_options,
    final_stage_id,
)
from .relic_rules import relic_rules as relic_rules
from .summary import (
    battle_squad_description,
    relic_estimated_effect as relic_estimated_effect,
    summarize as summarize,
)

from arkrogue.spec.diagnostics import issue, pointer


from arkrogue.spec.compiler import (
    resolve_stage,
    _operators,
    has_hunting_variant,
)
from .brief_rules import (
    BRIEF_RESOURCE_FIELDS as BRIEF_RESOURCE_FIELDS,
    brief_global_modifiers as brief_global_modifiers,
)
from .validation import default_topic_options as default_topic_options
from .entry import expand as expand
from .catalog_views import catalog_rows as catalog_rows, stage_summary as stage_summary


squad_description = battle_squad_description

ID = "rogue_6"
DEFAULT_STAGE_ID = "ro6_n_1_2"
DEFAULT_INITIAL_STATE = {
    "initialHp": 8,
    "initialMaxHp": 8,
    "initialShield": 0,
    "initialGold": 8,
    "initialPopulation": 6,
}
NAME = "沉沦者的黑流树海"
battle_master_chars = frozenset({"char_4230_mcnist"})
brief_resource_fields = BRIEF_RESOURCE_FIELDS


resources = battle_resources(ID)


def _exploration(value, catalog, diagnostics):
    settings = {
        "difficulty_id": None,
        "zone_id": None,
        "main_weather_id": None,
        "sub_weather_id": None,
        "floor": None,
        "zone_index": None,
        "normal_zone_visits": None,
        "in_weather": False,
        "is_weather_source": False,
        "variations": [],
        "developments": [],
        **value,
    }
    grade = settings.pop("grade", None)
    if grade is not None:
        grades = [
            key
            for key, row in catalog.data.get("extensions", {})
            .get("exploration", {})
            .get("difficulties", {})
            .items()
            if row["definition"]
            and row["definition"]["modeDifficulty"] == 2
            and row["definition"]["grade"] == grade
        ]
        if len(grades) != 1:
            diagnostics.add(
                "/topic/exploration/grade", "当前目录没有唯一匹配的保密等级"
            )
        else:
            settings["difficulty_id"] = grades[0]
    if not settings["in_weather"]:
        settings["is_weather_source"] = False
    diagnostics.check(
        "/topic/exploration",
        lambda: _exploration_state(
            settings,
            catalog,
            report=lambda field, message: diagnostics.add(
                "/topic/exploration" + ("/" + field if field else ""), message
            ),
        ),
    )
    return settings


def _rogue_six(spec, catalog, diagnostics, stage_details):
    data = catalog.data
    options = default_topic_options()
    topic = spec.get("topic", {}) if diagnostics.usable("/topic", subtree=False) else {}
    selection = None
    if diagnostics.usable("/stage"):
        stage = spec["stage"]
        selection = diagnostics.check(
            "/stage",
            lambda: resolve_stage(
                stage["id"],
                data,
                hunting=topic.get("is_hunting")
                if diagnostics.usable("/topic/is_hunting")
                else None,
            ),
        )
    operators, battle_operators, warnings = _operators(spec, catalog, diagnostics)
    squad, relics = _selections(spec, catalog, diagnostics)
    if "exploration" in topic and diagnostics.usable("/topic/exploration"):
        options["exploration"] = _exploration(
            topic["exploration"], catalog, diagnostics
        )
    if "box_layout" in spec and diagnostics.usable("/box_layout"):
        options["box_layout"] = spec["box_layout"]
    if "active_tool" in topic and diagnostics.usable("/topic/active_tool"):
        options["active_tool"] = topic["active_tool"]
    if "wind_direction" in topic and diagnostics.usable("/topic/wind_direction"):
        options["wind_direction"] = topic["wind_direction"]
    if "blackflow_group" in topic and diagnostics.usable("/topic/blackflow_group"):
        options["blackflow_group"] = topic["blackflow_group"]
    if "scraps" in topic and diagnostics.usable("/topic/scraps"):
        scraps = topic["scraps"]
        for key in scraps["items"]:
            if key not in data.get("extensions", {}).get("scraps", {}):
                diagnostics.add(
                    pointer(("topic", "scraps", "items", key)),
                    "当前目录中没有该零件编号",
                )
        options.update(
            scrap_inventory={
                "count": sum(scraps["items"].values()),
                "limit": scraps["limit"],
                "value": scraps["value"],
            },
            scrap_items=scraps["items"],
            used_move_scrap=scraps.get("used_move_scrap", False),
        )
    entry = shared.empty_entry_state()
    if "special_enemies" in spec and diagnostics.usable("/special_enemies"):
        entry["special_enemies"] = spec["special_enemies"]
    if "random_spawns" in spec and diagnostics.usable("/random_spawns"):
        entry["random_spawns"] = spec["random_spawns"]
    _entry_targets(spec, entry, options, catalog, battle_operators, relics, diagnostics)
    initial = {
        "hp": 8,
        "max_hp": 8,
        "shield": 0,
        "gold": 8,
        "remain_population": 6,
    }
    values = spec.get("entry", {})
    if isinstance(values, dict):
        for key in initial:
            if key in values and diagnostics.usable(f"/entry/{key}"):
                initial[key] = values[key]
        if "initial_cost" in values and diagnostics.usable("/entry/initial_cost"):
            entry["initial_cost"] = values["initial_cost"]
    if (
        diagnostics.usable("/entry/hp")
        and diagnostics.usable("/entry/max_hp")
        and initial["hp"] > initial["max_hp"]
    ):
        diagnostics.add("/entry/hp", "目标生命值不能超过入场生命上限")
    if selection is not None:
        stage_id = resolve_stage_selection(data, selection)["stage_id"]
        stage_id = diagnostics.check(
            "/stage", lambda: final_stage_id(data, stage_id, relics)
        )
        if stage_id is not None:
            if "box_layout" in options:
                diagnostics.check(
                    "/box_layout",
                    lambda: compile_boxes(
                        options["box_layout"],
                        stage_id,
                        catalog,
                        stage_details=stage_details,
                    ),
                )
            if "special_enemies" in spec and diagnostics.usable("/special_enemies"):
                diagnostics.check(
                    "/special_enemies",
                    lambda: shared._entry_special_enemies(
                        entry["special_enemies"], stage_id, stage_details
                    ),
                )
            if "random_spawns" in spec and diagnostics.usable("/random_spawns"):
                diagnostics.check(
                    "/random_spawns",
                    lambda: shared._entry_random_spawns(
                        entry["random_spawns"], stage_id, stage_details
                    ),
                )
    if (
        "wind_direction" in options
        and diagnostics.usable("/topic/exploration")
        and not (options["exploration"] or {}).get("in_weather")
    ):
        diagnostics.add("/topic/wind_direction", "仅在本场沙尘环境生效时可以指定风向")
    if (
        "blackflow_group" in options
        and diagnostics.usable("/topic/exploration")
        and not (options["exploration"] or {}).get("in_weather")
    ):
        diagnostics.add(
            "/topic/blackflow_group", "仅在本场黑流地脉生效时可以指定出怪组"
        )
    config = {
        "schema": ENTRY_SCHEMA,
        "material_version": data["material_version"],
        "topic_id": "rogue_6",
        "stage_selection": selection,
        "operators": operators,
        "roguelike": {
            **initial,
            "seed": spec.get("seed", 1),
            "entry": entry,
            "topic_options": options,
            "relics": relics,
            "squad": squad,
        },
    }
    return config, warnings


def _effect_warnings(spec, catalog, config, compiled):
    warnings = []
    topic = spec.get("topic", {})
    exploration = topic.get("exploration", {})
    requested_stage = resolve_stage_selection(catalog.data, config["stage_selection"])[
        "stage_id"
    ]
    actual_stage = compiled[0]["stage"]["id"]
    if requested_stage != actual_stage:
        relics_table = catalog_collection(catalog.data, "relics")
        stages_table = catalog_collection(catalog.data, "stages")
        actual_name = stages_table.get(actual_stage, {}).get("name", actual_stage)
        for relic_id, base, target in RELIC_STAGE_RULES:
            relic_name = relics_table.get(relic_id, {}).get("name", relic_id)
            if requested_stage == target and actual_stage == base:
                warnings.append(
                    issue(
                        "/stage",
                        "cli.stage_variant_relic_missing",
                        f"所选变体关卡需要携带「{relic_name}」，未携带时实际将进入基础关「{actual_name}」。",
                    )
                )
                break
            if requested_stage == base and actual_stage == target:
                warnings.append(
                    issue(
                        "/stage",
                        "cli.stage_variant_relic_active",
                        f"已携带「{relic_name}」，实际将自动进入变体关「{actual_name}」。",
                    )
                )
                break
    held_ids = {
        row.get("id")
        for row in (compiled[0]["roguelike"].get("relics") or ())
        if isinstance(row, dict)
    }
    held_explorer = [
        relic_id for relic_id, _, _ in EXPLORER_RELIC_SPECS if relic_id in held_ids
    ]
    if len(held_explorer) > 1:
        relics_table = catalog_collection(catalog.data, "relics")
        names = "、".join(
            f"「{relics_table.get(rid, {}).get('name', rid)}」" for rid in held_explorer
        )
        warnings.append(
            issue(
                "/relics",
                "cli.dlc1_explorer_relics_multiple",
                f"同时携带了多个探险者结局藏品（{names}）；按原版机制通常三选一，若包含「祭日之契」则会关闭探险者隐藏装置。",
            )
        )
    if actual_stage in ("ro6_b_5", "ro6_b_5_b") and not (
        held_ids & {"rogue_6_relic_final_1", "rogue_6_relic_final_2"}
    ):
        warnings.append(
            issue(
                "/relics",
                "cli.rogue_6_sandbox_relic_missing",
                "原版进入结局二首领关至少持有「沙盘α」或「沙盘β」其一；当前未携带，已按配置保留。",
            )
        )
    if actual_stage == "ro6_b_5_b" and "rogue_6_relic_final_8" not in held_ids:
        warnings.append(
            issue(
                "/relics",
                "cli.rogue_6_unstable_constant_relic_missing",
                "原版进入「失恒常量」（ro6_b_5_b）需持有「祭日之契」；当前未携带，已按配置保留。",
            )
        )
    if not exploration.get("in_weather"):
        if "main_weather_id" in exploration:
            warnings.append(
                issue(
                    "/topic/exploration/main_weather_id",
                    "cli.weather_uncovered",
                    "本场未处于天气覆盖范围，所选实托邦效果不会生效。",
                )
            )
        if exploration.get("is_weather_source"):
            warnings.append(
                issue(
                    "/topic/exploration/is_weather_source",
                    "cli.weather_source_ignored",
                    "本场未处于天气覆盖范围，天气源标记未计入。",
                )
            )
    rogue = config["roguelike"]
    selected = rogue["entry"]
    bindings = {row["id"] for row in selected["char_buffs"]}
    targets = {row["relic_id"] for row in selected["random_targets"]}
    metadata = relic_inputs(
        catalog, rules=relic_rules, relic_ids=(row["id"] for row in rogue["relics"])
    )
    for index, (source, relic) in enumerate(
        zip(spec.get("relics", []), rogue["relics"])
    ):
        key = relic["id"]
        inputs = metadata[key]
        name = catalog_collection(catalog.data, "relics")[key]["name"]
        path = f"/relics/{index}"
        if inputs["counter"] and isinstance(source, str):
            warnings.append(
                issue(
                    path,
                    "cli.relic_counter_default",
                    f"「{name}」的{inputs['counter']}沿用默认层数 1，可用对象明确填写 layer。",
                )
            )
        if inputs["zone_into_buff"] and "zone_into_visits" not in exploration:
            warnings.append(
                issue(
                    "/topic/exploration/zone_into_visits",
                    "cli.relic_visits_missing",
                    f"「{name}」缺少累计入区次数，本场未计入该入区增益。",
                )
            )
        if inputs["binding"] and inputs["binding"] not in bindings:
            warnings.append(
                issue(
                    "/entry/char_buffs",
                    "cli.relic_binding_missing",
                    f"「{name}」缺少既有受益干员，本场未计入这项绑定增益。",
                )
            )
        if inputs["random_target"] and key not in targets:
            warnings.append(
                issue(
                    "/entry/random_targets",
                    "cli.relic_target_missing",
                    f"「{name}」未指定受益干员，本场交由原版随机选择。",
                )
            )
    if "scraps" not in topic and inventory_value_required(rogue, catalog):
        warnings.append(
            issue(
                "/topic/scraps",
                "cli.scrap_value_default",
                "当前分队或藏品需要零件库存估值，本场沿用默认值 0。",
            )
        )
    scraps = topic.get("scraps", {})
    hunting = compiled[0]["stage"]["is_hunting"]
    for key in scraps.get("items", {}):
        if key in SCRAPS or key == WHITE_FISH:
            if hunting or not scraps.get("used_move_scrap"):
                reason = "本场为追猎关卡" if hunting else "本场未使用加工品进入"
                name = catalog.data["extensions"]["scraps"][key]["name"]
                warnings.append(
                    issue(
                        pointer(("topic", "scraps", "items", key)),
                        "cli.scrap_not_triggered",
                        f"{reason}，零件「{name}」的移动触发效果不会生效。",
                    )
                )
    return warnings


def validate_compiled(spec, compiled, diagnostics):
    topic = spec.get("topic", {})
    if "wind_direction" in topic and not compiled[1]["wind_available"]:
        diagnostics.add("/topic/wind_direction", "仅在本场沙尘环境生效时可以指定风向")
    if "blackflow_group" in topic and not compiled[1].get("blackflow_available"):
        diagnostics.add(
            "/topic/blackflow_group", "仅在本场黑流地脉生效时可以指定出怪组"
        )


def stage_hints(catalog, selection, details):
    from arkrogue.spec.random_spawns import analyze_stage_spawns, has_wave_actions

    if has_wave_actions(details):
        special_count = len(analyze_stage_spawns(details)["special_event_ids"])
    else:
        special_count = sum(
            bool(row.get("special")) and row.get("special_selectable", True)
            for row in (details or {}).get("events", [])
            if isinstance(row, dict)
        )
    hints = {
        "has_hunting_variant": has_hunting_variant(catalog, selection),
        "box_candidate_count": len((details or {}).get("box_candidates", [])),
        "special_enemy_event_count": special_count,
    }
    explorer_relics = explorer_relic_options(catalog, details)
    if explorer_relics:
        hints["explorer_relics"] = explorer_relics
        hints["exclusive_relic_groups"] = [
            {
                "id": "rogue_6_dlc1_explorer",
                "title": "探险者结局藏品（DLC1 改版图三选一）",
                "note": "该 DLC1 改版图包含探险者隐藏装置，默认不开启；以下结局藏品可三选一切换（不强制携带即可开战）：",
                "options": explorer_relics,
            }
        ]
    stage_id = resolve_stage_selection(catalog, selection)["stage_id"]
    ending_hints = ending_relic_hints(catalog, stage_id)
    if ending_hints:
        hints["ending_relic_hints"] = ending_hints
    return hints


def _effect_hints(spec, catalog, config, compiled, stage_details):
    topic = spec.get("topic", {})
    frozen, projection = compiled
    details = stage_details(frozen["stage"]["id"]) if stage_details is not None else {}
    map_hints = stage_hints(catalog.data, config["stage_selection"], details)
    exploration = frozen["roguelike"].get("exploration")
    from arkrogue.spec.random_spawns import spawn_analysis_from_details

    analysis = spawn_analysis_from_details(details)
    random_spawn_count = len(analysis["slots"])
    blackflow = projection.get("blackflow_weather") or {}
    blackflow_candidates = blackflow.get("candidate_counts") or {}
    blackflow_candidate_text = ", ".join(
        f"{group}({count}只)" for group, count in blackflow_candidates.items()
    )
    held_relic_ids = {
        row.get("id")
        for row in frozen["roguelike"].get("relics") or ()
        if isinstance(row, dict)
    }
    explorer_relics = map_hints.get("explorer_relics") or []
    enable_explorer_ids = {
        row["id"] for row in explorer_relics if row.get("mode") == "enable"
    }
    disable_explorer_ids = {
        row["id"] for row in explorer_relics if row.get("mode") == "disable"
    }
    has_enable_explorer = bool(held_relic_ids & enable_explorer_ids)
    has_disable_explorer = bool(held_relic_ids & disable_explorer_ids)
    explorer_hint_text = "、".join(
        f"「{row['name']}」（{row['effect']}）"
        for row in explorer_relics
        if row.get("mode") == "enable"
    )
    checks = (
        (
            map_hints["box_candidate_count"] and "box_layout" not in spec,
            "/box_layout",
            "box_layout",
            "本场有原版宝箱候选格，可用 catalog stage 查询并填写 box_layout。",
        ),
        (
            map_hints["special_enemy_event_count"] and "special_enemies" not in spec,
            "/special_enemies",
            "special_enemies",
            "本场有随机特殊敌人事件，可用 catalog stage 查询并填写 special_enemies。",
        ),
        (
            random_spawn_count and "random_spawns" not in spec,
            "/random_spawns",
            "random_spawns",
            f"本场有 {random_spawn_count} 组随机出怪槽位，可用 catalog stage 查询并填写 random_spawns。",
        ),
        (
            bool(explorer_relics)
            and not has_enable_explorer
            and not has_disable_explorer,
            "/relics",
            "dlc1_explorer_relics",
            f"该 DLC1 改版图包含探险者隐藏装置，默认不开启；可按需携带 {explorer_hint_text}，不携带也可正常开战。",
        ),
        (
            bool(explorer_relics) and has_disable_explorer,
            "/relics",
            "dlc1_explorer_disabled",
            "已携带「祭日之契」，本场探险者隐藏装置将保持关闭，且所有干员再部署时间 +50%。",
        ),
        (
            map_hints["has_hunting_variant"] and not frozen["stage"]["is_hunting"],
            "/topic/is_hunting",
            "hunting_variant",
            "当前关卡可选择追猎变种，可将 topic.is_hunting 设为 true。",
        ),
        (
            projection["wind_available"] and "wind_direction" not in topic,
            "/topic/wind_direction",
            "wind_direction",
            "本场沙尘环境生效，可用 wind_direction 指定风向。",
        ),
        (
            projection.get("blackflow_available")
            and "blackflow_group" not in topic
            and bool(blackflow_candidates),
            "/topic/blackflow_group",
            "blackflow_group",
            f"本场黑流地脉生效，可用 catalog stage 查询并用 blackflow_group 指定出怪组（候选：{blackflow_candidate_text}）。",
        ),
        (
            exploration
            and region_kind(exploration, catalog.data) == "portal"
            and "variations" not in topic.get("exploration", {}),
            "/topic/exploration/variations",
            "portal_variation",
            "本场处于黑潭，可选择一项乌托邦效果。",
        ),
    )
    return [
        issue(path, "cli." + code, message)
        for show, path, code, message in checks
        if show
    ]


def requires_stage_details(spec, catalog=None):
    del catalog
    box_layout = spec.get("box_layout")
    if isinstance(box_layout, dict) and box_layout.get("boxes"):
        return True
    exploration = (spec.get("topic") or {}).get("exploration")
    if not isinstance(exploration, dict):
        return False
    weather_id = exploration.get("main_weather_id")
    return (
        isinstance(weather_id, str)
        and weather_id.startswith("rogue_6_weather_1_")
        and exploration.get("in_weather") is True
    )


adapt_spec = _rogue_six
effect_warnings = _effect_warnings
effect_hints = _effect_hints
supports_stage_preview = True


_FIELDS = (
    (
        "/topic/exploration/grade",
        "保密等级",
        "探索与成长",
        "exploration.grades",
        "保密等级（0–18），决定敌人属性强化、实托邦阶段与实托邦方针启用门槛。",
    ),
    (
        "/topic/exploration/zone_id",
        "区域",
        "探索与成长",
        "exploration.zones",
        "当前所在探索区域（选择普通区域自动推算楼层与入区次数；选择黑潭后可配置乌托邦）。",
    ),
    (
        "/topic/exploration/normal_zone_visits",
        "累计进入普通区域次数",
        "探索与成长",
        None,
        "含本次进入，用于计算随经过普通区域递增的难度强化（黑潭不计）。",
    ),
    (
        "/topic/exploration/zone_into_visits",
        "获得藏品后进入区域次数",
        "探索与成长",
        None,
        "仅携带“进入区域触发加成”类藏品（如襁褓巨龙）时需要填写。",
    ),
    (
        "/topic/exploration/region_kind",
        "区域类型",
        "探索与成长",
        None,
        "普通区域或特殊/传送区域（如黑潭）；选择区域后自动对应。",
    ),
    (
        "/topic/exploration/floor",
        "楼层",
        "探索与成长",
        None,
        "当前显示楼层（仅用于区域位置记录，不直接参与区域强化计算）。",
    ),
    (
        "/topic/exploration/zone_index",
        "区域序号",
        "探索与成长",
        None,
        "原版区域序号（从 0 起，随区域选择自动同步）。",
    ),
    (
        "/topic/exploration/variations",
        "乌托邦",
        "探索与成长",
        "exploration.variations",
        "黑潭区域的乌托邦效果（仅黑潭生效，至多选择 1 项；标记「仅探索」的条目无战斗内数值效果）。",
    ),
    (
        "/topic/exploration/developments",
        "生命游戏",
        "探索与成长",
        "exploration.developments",
        "局外成长树节点，默认全选。",
    ),
    (
        "/topic/exploration/main_weather_id",
        "实托邦理念",
        "天气",
        "exploration.main_weathers",
        "本层生效的实托邦理念（按保密等级自动对应早/中/晚期，需同时开启天气覆盖）。",
    ),
    (
        "/topic/exploration/in_weather",
        "天气覆盖",
        "天气",
        None,
        "当前节点处于实托邦覆盖范围内时开启。",
    ),
    (
        "/topic/exploration/is_weather_source",
        "位于天气源",
        "天气",
        None,
        "当前节点为实托邦源点时开启（需同时勾选天气覆盖）。",
    ),
    ("/topic/wind_direction", "风向", "天气", None, "只有沙尘天气生效时才能指定。"),
    (
        "/topic/blackflow_group",
        "黑流地脉出怪组",
        "天气",
        None,
        "只有黑流地脉天气生效时才能指定，留空不额外开启猎犬隐藏组。",
    ),
    (
        "/topic/exploration/sub_weather_id",
        "实托邦方针",
        "天气",
        "exploration.sub_weathers",
        "保密等级 6 起启用的实托邦方针（均为过节点探索收益/代价，由入场资源承接）。",
    ),
    (
        "/topic/scraps/items",
        "零件与数量",
        "零件",
        "scraps",
        "当前持有的零件库存与数量，用于加工品移动触发与关联藏品估算。",
    ),
    (
        "/topic/scraps/limit",
        "库存容量",
        "零件",
        None,
        "零件箱总容量，供「空床」等按空余格数加成的藏品使用。",
    ),
    (
        "/topic/scraps/value",
        "库存估值",
        "零件",
        None,
        "零件总估值，供「树海贵宾套餐」等按估值加成的藏品使用。",
    ),
    (
        "/topic/scraps/used_move_scrap",
        "使用加工品进入",
        "零件",
        None,
        "勾选表示本场由加工品移动进入，将触发被动零件的攻速/护盾加成（追猎关不触发）。",
    ),
    shared.ACTIVE_TOOL_FIELD,
    (
        "/topic/is_hunting",
        "追猎",
        "关卡",
        "stage.hints.has_hunting_variant",
        "只在关卡有可用追猎变种时生效。",
    ),
)


@cache
def _topic_schema():
    return json.loads(Path(__file__).with_name("topic.schema.json").read_bytes())


def describe():
    return {
        "id": ID,
        "name": NAME,
        "capabilities": [
            "hunting",
            "exploration",
            "scraps",
            "wind_direction",
            "blackflow_group",
            "box_layout",
            "special_enemies",
            "random_spawns",
        ],
        "operator_flags": ["emergency_operators"],
        "catalog_extensions": ["exploration", "scraps"],
        "ui": {
            "experimental": False,
            "advanced_subtitle": "探索与成长、天气、零件、战术道具与入场状态",
            "grade_label": "保密等级（难度）",
            "grade_prefix": "保密等级",
            "entry_defaults": {
                "hp": 8,
                "max_hp": 8,
                "shield": 0,
                "gold": 8,
                "remain_population": 6,
            },
            "preserve_empty_arrays": [],
            "operator_flags": [
                {
                    "key": "emergency",
                    "label": "应急干员",
                    "badge_class": "badge-warn",
                    "target": "root:emergency_operators",
                    "help": "标记为临时应急招募干员",
                }
            ],
            "supports_level_variants": False,
            "auto_fill_zone_from_layer": True,
            "supports_box_layout": True,
            "error_path_hints": [
                ["rogue_6_difficulty_", "/topic/exploration/grade"],
                ["生命游戏", "/topic/exploration/developments"],
                ["实托邦方针", "/topic/exploration/sub_weather_id"],
                ["实托邦", "/topic/exploration/main_weather_id"],
                ["乌托邦", "/topic/exploration/variations"],
                ["黑流地脉", "/topic/blackflow_group"],
            ],
        },
        "topic_schema": copy.deepcopy(_topic_schema()),
        "fields": [
            {
                "path": path,
                "label": label,
                "group": group,
                "source": source,
                "description": description,
            }
            for path, label, group, source, description in _FIELDS
        ],
    }


def normalize_profile_options(options, catalog):
    from .exploration_context import normalize_weather

    if options.get("exploration") is not None:
        options["exploration"] = normalize_weather(options["exploration"], catalog.data)
