"""Project a self-contained roguelike spec into the local battle compiler."""

import copy
from functools import cache

from arkrogue.spec.battle_configuration import (
    catalog_collection,
    ConfigurationError,
    operator_input,
    repeatable_operator,
)
from arkrogue.spec.configuration_summary import configuration_summary
from arkrogue.spec.operator_profiles import default_operator, entry_for
from arkrogue.spec.resolution.compiler import compile_configuration
from arkrogue.spec.resolution.models import identity
from arkrogue.spec.stage_selection import stage_choices
from arkrogue.core.contracts import validate, validator
from arkrogue.core.battle_wire import encode_battle_input

from arkrogue.spec.diagnostics import (
    SpecDiagnostics,
    issue,
    schema_issues,
    validation_result,
)


from arkrogue.core.errors import DomainError
from .topics.registry import get_topic

SPEC_SCHEMA = "cli/battle-spec.schema.json"


def resolve_name(value, rows, path, *, name_fields=("name",)):
    if value in rows:
        return value
    lookup = getattr(rows, "ids_with_name", None)
    if lookup is not None and name_fields == ("name",):
        matches = lookup(value)
    else:
        matches = [
            key
            for key, row in rows.items()
            if any(row.get(field) == value for field in name_fields)
        ]
    if len(matches) != 1:
        cause = "名称对应多个编号：" + "、".join(matches) if matches else "未找到"
        if not matches and isinstance(value, str) and value:
            from difflib import get_close_matches

            distinct_names = getattr(rows, "distinct_names", None)
            if distinct_names is not None and name_fields == ("name",):
                names = distinct_names()
            else:
                names = {
                    row[field]
                    for _, row in rows.items()
                    for field in name_fields
                    if isinstance(row.get(field), str)
                }
            nearby = get_close_matches(value, sorted(names), n=3, cutoff=0.5)
            if nearby:
                cause += "，相近名称：" + "、".join(nearby)
        raise ConfigurationError(f"{value}：{cause}", path=path)
    return matches[0]


def resolve_stage(value, catalog, *, hunting=None):
    entries = catalog["stage_selection"]["entries"]
    if value in entries:
        selected = entries[value]
    else:
        matches = {
            key: row
            for key, row in entries.items()
            if row["name"] == value
            and row["difficulty"] == "normal"
            and row["variant"] == "original"
            and (hunting is None or row.get("is_hunting") == hunting)
        }
        selected = matches[resolve_name(value, matches, "/stage/id")]
    selection = {
        key: selected[key] for key in ("category", "group_id", "difficulty", "variant")
    }
    layers = catalog["stage_selection"]["layers"]
    selection["layer"] = next(
        (layer for layer in selected["layers"] if layer in layers), next(iter(layers))
    )
    if hunting is not None or "is_hunting" in selected:
        selection["is_hunting"] = (
            selected.get("is_hunting") if hunting is None else hunting
        )
    if len(stage_choices(catalog, **selection)["items"]) != 1:
        raise ConfigurationError(
            "该关卡没有匹配的追猎选择，请核对关卡编号",
            path="/topic/is_hunting" if hunting is not None else "/stage",
        )
    return selection


def has_hunting_variant(catalog, selection):
    return bool(
        stage_choices(catalog, **{**selection, "is_hunting": False})["items"]
    ) and bool(stage_choices(catalog, **{**selection, "is_hunting": True})["items"])


def _battle_masters(row, operator, catalog, topic_id, path):
    selected = row.get("battle_masters", "max")
    if selected is None or selected == []:
        return []
    allowed_masters = frozenset()
    if topic_id:
        try:
            allowed_masters = getattr(
                get_topic(topic_id), "battle_master_chars", frozenset()
            )
        except DomainError:
            allowed_masters = frozenset()
    if operator["id"] not in allowed_masters:
        if "battle_masters" in row:
            raise ConfigurationError(
                "该干员在当前主题不能使用战斗精通", path=path + "/battle_masters"
            )
        return []
    if selected != "max":
        return selected
    masters = [
        {"id": key, "level": max(c["level"] for c in definition["candidates"])}
        for key, definition in sorted(catalog.master_definitions().items())
        if definition["charId"] == operator["id"]
    ]
    if not masters:
        raise ConfigurationError("缺少战斗精通数据", path=path + "/battle_masters")
    return masters


def resolve_potential(row, defaults, operator, catalog):
    if row.get("potential") is not None:
        return row["potential"]
    value = defaults.get("potential", operator["potential"])
    if type(value) is not int:
        raise ValueError("潜能参数无效")
    base = catalog_collection(catalog.data, "operators")[operator["id"]]
    return min(value, base["max_potential"])


def _operator(row, defaults, catalog, index, topic_id):
    path = f"/operators/{index}"
    key = resolve_name(
        row["id"], catalog_collection(catalog.data, "operators"), path + "/id"
    )
    template = row.get("template")
    try:
        entry = entry_for(catalog, key, template)
    except ConfigurationError as error:
        raise ConfigurationError(str(error), path=path + "/template") from error
    operator = default_operator(catalog, key, template)
    growth = {**defaults, **row}
    phase = growth.get("elite", "max")
    phase = operator["phase"] if phase == "max" else phase
    limit = entry["max_levels"].get(str(phase))
    if limit is None:
        raise ConfigurationError("该干员没有所选精英化阶段", path=path + "/elite")
    level = growth.get("level", "max")
    operator.update(
        phase=phase,
        level=limit if level == "max" else level,
        potential=resolve_potential(row, defaults, operator, catalog),
        trust=growth.get("trust", operator["trust"]),
    )
    if entry["skills"]:
        index = row.get("skill", operator["skill_index"])
        if type(index) is not int or not 1 <= index <= len(entry["skills"]):
            raise ConfigurationError("该干员没有所选技能", path=path + "/skill")
        skill = entry["skills"][index - 1]
        limit = next(
            (
                item
                for item in entry["skill_limits"]
                if item["skill_id"] == skill["skillId"]
            ),
            None,
        )
        if limit is None:
            raise ConfigurationError("该干员没有所选战斗技能", path=path + "/skill")
        matching_mastery = [
            tier
            for tier in (skill.get("specializeLevelUpData") or [])
            if _unlocked(tier["unlockCond"], operator)
        ][: limit["max_mastery"]]
        operator.update(
            skill_index=index,
            skill_level=row.get(
                "skill_level",
                min(defaults.get("skill_level", 7), limit["max_skill_level"]),
            ),
            mastery=row.get(
                "mastery", min(defaults.get("mastery", 0), len(matching_mastery))
            ),
        )
    elif "skill" in row or row.get("skill_level", 1) != 1 or row.get("mastery", 0):
        raise ConfigurationError("该干员没有战斗技能", path=path + "/skill")
    module = growth.get("module")
    if module == "max":
        for module_id in entry["module_ids"]:
            choice = catalog_collection(catalog.data, "modules")[module_id]
            if (
                choice["selectable"]
                and not choice["raw"]["isSpecialEquip"]
                and _unlocked(
                    {"phase": choice["unlock_phase"], "level": choice["unlock_level"]},
                    operator,
                )
            ):
                module = {"id": module_id, "level": choice["max_level"]}
                break
        else:
            module = None
    operator["module"] = module or None
    masters = _battle_masters(row, operator, catalog, topic_id, path)
    if masters:
        operator["battle_masters"] = masters
    return operator


def _module_alternatives(entry, operator, catalog):
    modules_col = catalog_collection(catalog.data, "modules")
    alternatives = []
    for module_id in entry["module_ids"]:
        choice = modules_col.get(module_id)
        if not choice:
            continue
        if (
            not choice["selectable"]
            or choice["char_id"] != entry["base_id"]
            or choice["template_id"] != operator["template_id"]
        ):
            continue
        is_special = bool(choice["raw"]["isSpecialEquip"])
        unlocked = _unlocked(
            {"phase": choice["unlock_phase"], "level": choice["unlock_level"]},
            operator,
        )
        topic_compatible = True
        note = ""
        if is_special:
            phases = choice.get("battle_data", {}).get("phases") or ()
            phase = next(
                (p for p in phases if p["equipLevel"] == choice["max_level"]),
                phases[-1] if phases else None,
            )
            game_tags = {
                part["validInGameTag"]
                for part in (phase or {}).get("parts") or ()
                if part.get("validInGameTag")
            }
            if game_tags and "roguelike" not in game_tags:
                topic_compatible = False
                note = f"仅适配模式：{', '.join(sorted(game_tags))}"
            else:
                note = '特限模组（module="max" 会默认排除）'
        if not unlocked:
            req_phase = choice["unlock_phase"]
            req_level = choice["unlock_level"]
            unlock_note = f"需精英化 {req_phase} 等级 {req_level}"
            note = f"{note}；{unlock_note}" if note else unlock_note
        alternatives.append(
            {
                "id": module_id,
                "name": choice["name"],
                "max_level": choice["max_level"],
                "is_special": is_special,
                "topic_compatible": topic_compatible,
                "unlocked": unlocked,
                "note": note,
            }
        )
    return alternatives


def resolve_module_diagnostics(raw_row, defaults, operator, catalog):
    """Build transparent module_resolution diagnostics without altering selection semantics."""
    entry = entry_for(catalog, operator["id"], operator["template_id"])
    alternatives = _module_alternatives(entry, operator, catalog)
    if isinstance(raw_row, dict) and "module" in raw_row:
        requested = {"value": raw_row["module"], "source": "operator"}
    elif isinstance(defaults, dict) and "module" in defaults:
        requested = {"value": defaults["module"], "source": "defaults"}
    else:
        requested = {"value": None, "source": "omitted"}

    selected = operator.get("module")
    effective = None
    if selected is not None:
        info = catalog_collection(catalog.data, "modules")[selected["id"]]
        effective = {
            "id": selected["id"],
            "level": selected["level"],
            "name": info["name"],
            "is_special": bool(info["raw"]["isSpecialEquip"]),
        }

    excluded_specials = [
        alt
        for alt in alternatives
        if alt["is_special"] and alt["topic_compatible"] and alt["unlocked"]
    ]
    warn = False
    if effective is not None:
        status = "equipped"
        if (
            requested["value"] == "max"
            and excluded_specials
            and not effective["is_special"]
        ):
            special_ids = "、".join(alt["id"] for alt in excluded_specials)
            reason = (
                f"已装备常规模组 {effective['id']} {effective['level']} 级；"
                f'请求 module="max" 已按规则排除特限模组 {special_ids}。'
            )
            warn = True
        else:
            reason = f"已装备模组 {effective['id']} {effective['level']} 级。"
    elif requested["value"] is None and requested["source"] in ("operator", "defaults"):
        status = "disabled"
        reason = f"已按 {requested['source']} 配置显式关闭模组。"
    elif not alternatives:
        status = "none_available"
        reason = "该干员当前无可选战斗模组。"
    elif requested["value"] == "max" and excluded_specials:
        status = "excluded_special_by_max"
        special_ids = "、".join(alt["id"] for alt in excluded_specials)
        reason = (
            f'请求 module="max"，已按规则排除特限模组 {special_ids}，'
            "且无其他已解锁常规模组，因此实际未装备模组。"
        )
        warn = True
    elif not any(
        alt["topic_compatible"] and not alt["is_special"] and alt["unlocked"]
        for alt in alternatives
    ):
        status = "unlocked_insufficient"
        reason = "当前练度未解锁任何可用常规模组，因此实际未装备模组。"
    else:
        status = "disabled"
        reason = (
            "未指定模组，因此实际未装备模组。"
            if requested["source"] == "omitted"
            else "实际未装备模组。"
        )

    resolution = {
        "requested": requested,
        "effective": effective,
        "status": status,
        "reason": reason,
        "available_alternatives": alternatives,
    }
    return resolution, warn


def _unlocked(condition, operator):
    return not condition or (operator["phase"], operator["level"]) >= (
        condition["phase"],
        condition["level"],
    )


def _selection(value, rows, path):
    if isinstance(value, str):
        value = {"id": value, "layer": 1}
    return {**value, "id": resolve_name(value["id"], rows, path)}


def _operators(spec, catalog, diagnostics):
    defaults = spec.get("defaults", {})
    if not isinstance(defaults, dict):
        defaults = {}
    defaults = {
        key: value
        for key, value in defaults.items()
        if diagnostics.usable(f"/defaults/{key}")
    }
    operators, battle_operators, warnings = [], [], []
    seen = set()
    if not diagnostics.usable("/operators", subtree=False):
        return operators, battle_operators, warnings
    for index, row in enumerate(spec["operators"]):
        path = f"/operators/{index}"
        if not diagnostics.usable(path):
            continue
        operator = diagnostics.check(
            path, lambda: _operator(row, defaults, catalog, index, spec.get("topic_id"))
        )
        if operator is None:
            continue
        frozen = diagnostics.check(
            path,
            lambda: operator_input(
                operator, catalog, f"configuration.operators[{index}]"
            ),
        )
        operators.append(operator)
        if frozen is not None:
            key = frozen["base_id"]
            if key in seen and not repeatable_operator(key, catalog):
                diagnostics.add(path + "/id", "重复配置同一基础干员或其模板")
            seen.add(key)
            battle_operators.append(frozen)
        for field in ("skill_level", "mastery", "potential"):
            if (
                field in defaults
                and field not in row
                and operator[field] < defaults[field]
            ):
                name = catalog_collection(catalog.data, "operators")[operator["id"]][
                    "name"
                ]
                warnings.append(
                    issue(
                        path + "/" + field,
                        "cli.default_clamped",
                        f"{name}的 {field} 受练度或技能上限限制，从 defaults 的 {defaults[field]} 调整为 {operator[field]}。",
                    )
                )
    return operators, battle_operators, warnings


def normalize_spec(spec):
    result = copy.deepcopy(spec)
    if isinstance(result.get("stage"), str):
        result["stage"] = {"id": result["stage"]}
    if isinstance(result.get("operators"), list):
        result["operators"] = [
            {"id": row} if isinstance(row, str) else row for row in result["operators"]
        ]
    return result


def apply_spec_overrides(spec, overrides):
    result = normalize_spec(spec)
    if "stage" in overrides:
        result["stage"] = {"id": overrides["stage"]}
    if "seed" in overrides:
        result["seed"] = overrides["seed"]
    if isinstance(result.get("operators"), list):
        growth = {
            key: overrides[key]
            for key in ("level", "mastery", "module", "trust")
            if key in overrides
        }
        for operator in result["operators"]:
            if isinstance(operator, dict):
                operator.update(growth)
    return result


def inspect_spec(spec, catalog, *, overrides=None, stage_details=None):
    """Check independent inputs before freezing a battle and describing its effects."""
    from jsonschema import Draft202012Validator

    schema = validator(SPEC_SCHEMA)
    schema_errors = schema_issues(schema, spec, "cli.spec_invalid")
    if not isinstance(spec, dict):
        return validation_result(schema_errors)
    if overrides:
        spec = apply_spec_overrides(spec, overrides)
        schema_errors += [
            item
            for item in schema_issues(schema, spec, "cli.spec_invalid")
            if item not in schema_errors
        ]

    details = cache(stage_details) if stage_details is not None else None
    diagnostics = SpecDiagnostics(schema_errors)
    if not diagnostics.usable("/topic_id"):
        return validation_result(diagnostics.errors)
    topic = diagnostics.check("/topic_id", lambda: get_topic(spec["topic_id"]))
    if topic is None:
        return validation_result(diagnostics.errors)
    if catalog.data.get("topic_id", spec["topic_id"]) != spec["topic_id"]:
        diagnostics.add("/topic_id", "规格主题与内容目录主题不一致")
        return validation_result(diagnostics.errors)
    topic_schema = Draft202012Validator(topic.describe()["topic_schema"])
    schema_errors.extend(
        schema_issues(
            topic_schema, spec.get("topic", {}), "cli.spec_invalid", prefix=("topic",)
        )
    )
    diagnostics = SpecDiagnostics(schema_errors)
    spec = normalize_spec(spec)
    config, warnings = topic.adapt_spec(spec, catalog, diagnostics, details)
    if diagnostics.errors:
        return validation_result(diagnostics.errors)
    compiled = diagnostics.check(
        "/",
        lambda: compile_configuration(
            config,
            catalog,
            config_sha256=identity(spec),
            stage_details=details,
            allow_unknown_zone_visits=True,
        ),
    )
    if compiled is None:
        return validation_result(diagnostics.errors)
    topic.validate_compiled(spec, compiled, diagnostics)
    if diagnostics.errors:
        return validation_result(diagnostics.errors)
    frozen = compiled[0]
    if diagnostics.check("/", lambda: encode_battle_input(frozen)) is None:
        return validation_result(diagnostics.errors)
    warnings.extend(topic.effect_warnings(spec, catalog, config, compiled))
    hints = topic.effect_hints(
        spec,
        catalog,
        config,
        compiled,
        details,
    )
    summary = configuration_summary(config, catalog, compiled=compiled)
    from .active_tools import device_sources

    if catalog.data.get("extensions", {}).get("exploration", {}).get("active_tools"):
        stage_key = frozen["stage"]["id"]
        if variant := compiled[1].get("variant"):
            stage_key += f"@{variant}"
        current = details(stage_key) if details else {}
        summary["effects"][:0] = device_sources(frozen, catalog, current)
    defaults = spec.get("defaults") if isinstance(spec.get("defaults"), dict) else {}
    raw_operators = (
        spec.get("operators") if isinstance(spec.get("operators"), list) else []
    )
    op_names = catalog_collection(catalog.data, "operators")
    for idx, (row, operator) in enumerate(
        zip(summary["operators"], config["operators"])
    ):
        if operator.get("battle_masters"):
            row["battle_masters"] = operator["battle_masters"]
        row.update(
            {
                field: operator[field]
                for field in (
                    "phase",
                    "level",
                    "potential",
                    "trust",
                    "skill_index",
                    "skill_level",
                    "mastery",
                    "module",
                )
            }
        )
        raw_row = raw_operators[idx] if idx < len(raw_operators) else {}
        resolution, should_warn = resolve_module_diagnostics(
            raw_row, defaults, operator, catalog
        )
        row["module_resolution"] = resolution
        if should_warn:
            op_name = op_names[operator["id"]]["name"]
            warnings.append(
                issue(
                    f"/operators/{idx}/module",
                    "cli.module_special_excluded_by_max",
                    f"{op_name}：{resolution['reason']}",
                )
            )
    return validation_result(
        warnings=warnings, hints=hints, summary=summary, battle_input=frozen
    )


def compile_spec(spec, catalog, *, overrides=None, stage_details=None):
    """Return the frozen input and summary, raising the first validation failure."""
    result = inspect_spec(
        spec, catalog, overrides=overrides, stage_details=stage_details
    )
    if not result["valid"]:
        first = result["errors"][0]
        if first["code"] == "cli.spec_invalid":
            validate(SPEC_SCHEMA, spec, code="cli.spec_invalid")
            if overrides:
                validate(
                    SPEC_SCHEMA,
                    apply_spec_overrides(spec, overrides),
                    code="cli.spec_invalid",
                )
        raise ConfigurationError(
            first["message"], code=first["code"], path=first["path"]
        )
    return result["battle_input"], result["summary"]


def draft_operators(operators, catalog):
    rows = []
    for index, selected in enumerate(operators):
        path = f"/operators/{index}"
        row = {"id": selected} if isinstance(selected, str) else dict(selected)
        identifier = row["id"]
        name, separator, skill = identifier.rpartition(":")
        if separator and "skill" not in row:
            try:
                row["skill"] = int(skill)
            except ValueError as error:
                raise ConfigurationError(
                    "技能简写须使用干员:技能序号", path=path + "/skill"
                ) from error
            identifier = name
        row["id"] = resolve_name(
            identifier, catalog_collection(catalog.data, "operators"), path + "/id"
        )
        rows.append(row)
    return rows


def compile_roster(operators, catalog):
    diagnostics = SpecDiagnostics([])
    spec = {"operators": draft_operators(operators, catalog)}
    _, frozen, _ = _operators(spec, catalog, diagnostics)
    if diagnostics.errors:
        raise ValueError(diagnostics.errors[0]["message"])
    return frozen


def draft_spec(
    catalog,
    topic_id,
    *,
    stage,
    operators,
    defaults=None,
    squad=None,
    relics=None,
    seed=None,
    topic_options=None,
):
    """Resolve shorthand identifiers and build a specification ready for validation."""
    from jsonschema import Draft202012Validator

    topic = get_topic(topic_id)
    stage = stage if isinstance(stage, dict) else {"id": stage}
    spec = {
        "schema": "arkrogue-spec-v1",
        "topic_id": topic_id,
        "stage": stage,
        "operators": draft_operators(operators, catalog),
    }

    def item(value, rows, path):
        if isinstance(value, str):
            name, separator, layer = value.rpartition(":")
            if not separator:
                return resolve_name(value, rows, path)
            try:
                value = {"id": name, "layer": int(layer)}
            except ValueError as error:
                raise ConfigurationError(
                    "层数简写须使用名称:层数", path=path
                ) from error
        return _selection(value, rows, path)

    for key, value in (
        ("defaults", defaults),
        ("seed", seed),
        ("topic", topic_options),
    ):
        if value is not None:
            spec[key] = value
    if squad is not None:
        spec["squad"] = item(
            squad, catalog_collection(catalog.data, "squads"), "/squad"
        )
    if relics is not None:
        spec["relics"] = [
            item(value, catalog_collection(catalog.data, "relics"), f"/relics/{index}")
            for index, value in enumerate(relics)
        ]
    validate(SPEC_SCHEMA, spec, code="cli.spec_invalid")
    errors = schema_issues(
        Draft202012Validator(topic.describe()["topic_schema"]),
        spec.get("topic", {}),
        "cli.spec_invalid",
        prefix=("topic",),
    )
    if errors:
        first = errors[0]
        raise ConfigurationError(
            first["message"], code=first["code"], path=first["path"]
        )
    selection = resolve_stage(stage["id"], catalog.data)
    spec["stage"] = {
        "id": stage["id"]
        if stage["id"] in catalog_collection(catalog.data, "stages")
        else stage_choices(catalog.data, **selection)["items"][0]["stage_id"]
    }
    return spec
