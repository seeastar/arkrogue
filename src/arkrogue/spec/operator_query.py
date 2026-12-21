"""Inspect a catalog operator without constructing a battle."""

from .battle_configuration import catalog_collection
from .brief_panels import _skill, _template, _talents
from .catalog_views import profile
from .compiler import resolve_name
from .descriptions import operator_details, range_warnings
from .operator_profiles import default_operator, entry_for


def resolve_operator(catalog, identifier):
    if not identifier:
        raise ValueError("请填写干员编号或名称")
    templates = catalog_collection(catalog.data, "templates")
    if identifier in templates:
        return templates[identifier]["base_id"], identifier
    return resolve_name(
        identifier, catalog_collection(catalog.data, "operators"), "/op"
    ), None


def operator_batch(
    catalog, roster, *, include=None, compact=False, limit=None, **options
):
    """Read catalog profiles in roster order, without compiling a stage."""
    sections = {"skills", "talents", "modules"}
    requested = sections if include is None else set(include)
    if not requested or not requested <= sections:
        raise ValueError("--include 仅支持 skills、talents、modules")
    rows = []
    for index, item in enumerate(roster[:limit]):
        ref = item if isinstance(item, dict) else {"id": item}
        identifier = ref.get("id")
        if not isinstance(identifier, str) or not identifier:
            raise ValueError(f"编队第 {index + 1} 项缺少干员编号或名称")
        if "template" in ref:
            template = ref["template"]
            if not isinstance(template, str) or not template:
                raise ValueError(f"编队第 {index + 1} 项的职业模板编号无效")
            base, _ = resolve_operator(catalog, identifier)
            entry_for(catalog, base, template)
            identifier = template
        row = operator_detail(catalog, identifier, **options)
        for section in sections - requested:
            del row[section]
        if compact:
            for field in ("max_levels", "description", "attack_range_tiles"):
                row.pop(field, None)
            for detail in row.get("skills", []) + row.get("talents", []):
                for field in ("blackboard", "attack_range_tiles"):
                    detail.pop(field, None)
            for module in row.get("modules", []):
                tier = module["levels"][-1]
                module["levels"] = [
                    {
                        key: tier[key]
                        for key in ("level", "description", "allowed", "reason")
                    }
                ]
        rows.append(row)
    return rows


def _module(entry, catalog, selection):
    if not selection:
        return None
    if isinstance(selection, dict):
        key, level = selection["id"], selection["level"]
    else:
        key, _, level = selection.partition(":")
        level = int(level) if level else None
    modules = catalog_collection(catalog.data, "modules")
    choices = {k: modules[k] for k in entry["module_ids"]}
    key = resolve_name(key, choices, "/module")
    if not choices[key]["selectable"]:
        raise ValueError("该模组不可装备")
    return {"id": key, "level": choices[key]["max_level"] if level is None else level}


def operator_detail(
    catalog,
    identifier,
    *,
    ranges=None,
    level=None,
    mastery=None,
    module=None,
    selected=None,
):
    ranges = ranges or {}
    key, template = resolve_operator(catalog, identifier)
    op = default_operator(catalog, key, template)
    entry = entry_for(catalog, key, template)
    if selected:
        op.update(
            phase=selected["phase"],
            level=selected["level"],
            potential=selected["potential_rank"] + 1,
        )
        if module is None:
            module = selected.get("module")
    if level is not None:
        op["level"] = level
    if not 1 <= op["level"] <= entry["max_levels"][str(op["phase"])]:
        raise ValueError("干员等级超出当前阶段上限")
    if mastery is not None and not 0 <= mastery <= 3:
        raise ValueError("专精必须为 0 至 3")
    op["module"] = _module(entry, catalog, module)
    details = operator_details(op, catalog, archive=True)
    effective = {}
    if choice := op["module"]:
        effective = next(
            (
                tier
                for m in details["modules"]
                if m["id"] == choice["id"]
                for tier in m["levels"]
                if tier["level"] == choice["level"]
            ),
            None,
        )
        if not effective or (
            not effective["allowed"] and choice != (selected or {}).get("module")
        ):
            raise ValueError((effective or {}).get("reason") or "模组等级无效")
    base_id = entry["phases"][op["phase"]].get("rangeId")
    talents = _talents(entry, {**op, "potential_rank": op["potential"] - 1})
    warnings = list(effective.get("dynamic_range_warnings", []))
    for t in talents:
        warnings.extend(range_warnings(t["description"], t["blackboard"]))
    skills = []
    for s in details["skills"]:
        allowed = [item["tier"] for item in s["levels"] if item["allowed"]]
        tier = max(allowed, default=1)
        if mastery is not None:
            tier = min(tier, 7 + mastery)
        if selected and s["id"] == selected["skill_id"]:
            tier = selected["skill_level"]
        skill = _skill({"skill_id": s["id"], "skill_level": tier}, catalog, ranges)
        skills.append(
            {
                **skill,
                "index": s["index"],
                "unlocked": tier in allowed,
                "dynamic_range_warnings": range_warnings(
                    skill["description"], skill["blackboard"]
                )
                if not skill["range_id"]
                else [],
            }
        )
    return {
        **details,
        **profile(entry, op),
        "id": template or key,
        "base_id": key,
        "phase": op["phase"],
        "level": op["level"],
        "potential": op["potential"],
        "trust": op["trust"],
        "module": op["module"],
        "talents": talents,
        "skills": skills,
        "base_range_id": base_id,
        **_template(effective.get("range_id") or base_id, ranges),
        "range_source": "module" if effective.get("range_id") else "phase",
        "dynamic_range_warnings": list(dict.fromkeys(warnings)),
    }
