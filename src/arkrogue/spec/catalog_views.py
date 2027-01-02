"""Build the common catalog views for external consumers."""

from arkrogue.spec.descriptions import plain, render_description, _eligible_candidates
from arkrogue.spec.brief_panels import _PROFESSIONS, panel_interval, skill_parameters
from arkrogue.spec.operator_attributes import FIELDS
from arkrogue.spec.relic_inputs import has_battle_effect, relic_inputs


def profile(row, operator):
    candidates = _eligible_candidates(row.get("trait"), operator)
    trait = candidates[-1] if candidates else {}
    return {
        "profession": _PROFESSIONS.get(row.get("profession")),
        "position": {1: "MELEE", 2: "RANGED", 3: "ALL"}.get(row.get("position")),
        "sub_profession": row.get("subProfessionId"),
        "rarity": row["rarity"] + 1 if row.get("rarity") is not None else None,
        "trait_description": render_description(
            trait.get("overrideDescripton") or row.get("description"),
            trait.get("blackboard"),
        )["text"],
    }


def _max_attributes(row):
    stats = row.get("max_attributes")
    if not stats:
        phases = row.get("phases")
        frames = phases and phases[-1].get("attributesKeyFrames")
        if not frames:
            return None
        stats = frames[-1]["data"]
    result = {
        "hp" if key == "max_hp" else key: stats.get(name)
        for name, key in FIELDS.values()
    }
    result["attack_interval"] = panel_interval(result)
    return result


def _blackboard_text(board):
    parts = []
    for item in board or ():
        if not isinstance(item, dict):
            continue
        for key in ("key", "valueStr", "value"):
            value = item.get(key)
            if value is not None:
                parts.append(str(value))
    return " ".join(parts)


def _module_search_text(module):
    phases = (module.get("battle_data") or {}).get("phases") or ()
    if not phases:
        return "", ""
    phase = max(phases, key=lambda item: item.get("equipLevel") or 0)
    descriptions = []
    boards = []
    for part in phase.get("parts") or ():
        for bundle_key in (
            "overrideTraitDataBundle",
            "addOrOverrideTalentDataBundle",
        ):
            for candidate in (part.get(bundle_key) or {}).get("candidates") or ():
                if not isinstance(candidate, dict):
                    continue
                if candidate.get("name"):
                    descriptions.append(str(candidate["name"]))
                raw = (
                    candidate.get("upgradeDescription")
                    or candidate.get("additionalDescription")
                    or candidate.get("overrideDescripton")
                    or candidate.get("description")
                )
                if raw:
                    descriptions.append(
                        render_description(raw, candidate.get("blackboard"))["text"]
                    )
                bb = _blackboard_text(candidate.get("blackboard"))
                if bb:
                    boards.append(bb)
    return " ".join(descriptions), " ".join(boards)


def _module_summary(module):
    return {
        "id": module["id"],
        "name": module["name"],
        "unlock_phase": module["unlock_phase"],
        "unlock_level": module["unlock_level"],
        "max_level": module["max_level"],
        "selectable": module["selectable"],
        "is_special": bool((module.get("raw") or {}).get("isSpecialEquip")),
    }


def operator_rows(data, *, query=None, profession=None, position=None):
    projection = getattr(data, "operator_projection", None)
    if projection is not None:
        data = projection()

    def details(key, row):
        skills = {skill["skill_id"]: skill for skill in row.get("skill_limits", [])}
        phase = max(map(int, row["max_levels"]), default=0)
        dev = {
            "phase": phase,
            "level": row["max_levels"].get(str(phase), 1),
            "potential": row["max_potential"],
        }
        result = {
            **profile(row, dev),
            "id": key,
            "name": row["name"],
            "attributes": _max_attributes(row),
            "max_levels": row["max_levels"],
            "max_potential": row["max_potential"],
            "skills": [
                {
                    **skills[skill_id],
                    "index": index,
                    **skill_parameters(data["skills"][skill_id]["levels"][-1]),
                }
                for index, skill in enumerate(row["skills"], 1)
                if (skill_id := skill["skillId"]) in skills
            ],
            "modules": [
                _module_summary(data["modules"][mid]) for mid in row["module_ids"]
            ],
        }

        if query:
            tag_fields = {}
            tags = [str(tag) for tag in (row.get("tagList") or ()) if tag]
            if tags:
                tag_fields["标签"] = " ".join(tags)
            desc_fields = {
                "档案": " ".join(
                    str(result.get(k))
                    for k in (
                        "id",
                        "name",
                        "profession",
                        "sub_profession",
                        "position",
                        "rarity",
                    )
                ),
                "特性": result["trait_description"],
            }
            bb_fields = {}
            trait_candidates = _eligible_candidates(row.get("trait"), dev)
            if trait_candidates:
                trait_bb = _blackboard_text(trait_candidates[-1].get("blackboard"))
                if trait_bb:
                    bb_fields["特性参数"] = trait_bb
            for i, bundle in enumerate(row.get("talents") or [], 1):
                for t in _eligible_candidates(bundle, dev):
                    desc_fields[f"天赋{i}"] = (
                        t.get("name") or ""
                    ) + render_description(t.get("description"), t.get("blackboard"))[
                        "text"
                    ]
                    talent_bb = _blackboard_text(t.get("blackboard"))
                    if talent_bb:
                        bb_fields[f"天赋{i}参数"] = talent_bb
            for skill in result["skills"]:
                desc_fields[f"技能{skill['index']}"] = skill["name"] + (
                    skill["description"] or ""
                )
                skill_bb = _blackboard_text(skill.get("blackboard"))
                if skill_bb:
                    bb_fields[f"技能{skill['index']}参数"] = skill_bb
            for m in result["modules"]:
                raw_mod = data["modules"][m["id"]]
                mod_desc, mod_bb = _module_search_text(raw_mod)
                desc_fields["模组 " + m["id"]] = (
                    f"{m['name']} {mod_desc}" if mod_desc else m["name"]
                )
                if mod_bb:
                    bb_fields["模组 " + m["id"] + "参数"] = mod_bb
            all_field_order = (*tag_fields, *desc_fields, *bb_fields)
            matches = set()
            sources_used = set()
            for term in query.casefold().split():
                tag_hits = [k for k, v in tag_fields.items() if term in v.casefold()]
                if tag_hits:
                    matches.update(tag_hits)
                    sources_used.add("structured_tag")
                    continue
                desc_hits = [k for k, v in desc_fields.items() if term in v.casefold()]
                if desc_hits:
                    matches.update(desc_hits)
                    sources_used.add("description_fallback")
                    continue
                bb_hits = [k for k, v in bb_fields.items() if term in v.casefold()]
                if bb_hits:
                    matches.update(bb_hits)
                    sources_used.add("blackboard")
                    continue
                return None
            result["matched_in"] = [k for k in all_field_order if k in matches]
            if "blackboard" in sources_used:
                result["match_source"] = "blackboard"
            elif "description_fallback" in sources_used:
                result["match_source"] = "description_fallback"
            else:
                result["match_source"] = "structured_tag"
        return result

    if query or profession or position:
        rows = []
        for group in ("operators", "templates"):
            for key, row in data[group].items():
                if (
                    profession
                    and _PROFESSIONS.get(row.get("profession")) != profession.lower()
                ):
                    continue
                if (
                    position
                    and {1: "MELEE", 2: "RANGED", 3: "ALL"}.get(row.get("position"))
                    != position.upper()
                ):
                    continue
                if result := details(key, row):
                    result["templates"] = []
                    rows.append(result)
        return rows
    return [
        {
            **details(key, row),
            "templates": [
                details(template, data["templates"][template])
                for template in row["template_ids"]
                if template in data["templates"]
            ],
        }
        for key, row in data["operators"].items()
    ]


def catalog_rows(kind, catalog, *, rules=None, squad_description=None):
    data = catalog.data
    if kind == "operators":
        return operator_rows(data)
    if kind == "stages":
        return list(data["stage_selection"]["entries"].values())
    if kind == "relics":
        inputs = relic_inputs(catalog, rules=rules)
        return [
            {
                "id": key,
                "name": row["name"],
                "description": plain(row.get("usage")),
                "battle_effect": has_battle_effect(row),
                "inputs": inputs[key],
            }
            for key, row in data["relics"].items()
        ]
    if kind == "squads":
        return [
            {
                "id": key,
                "name": row["name"],
                "description": (
                    squad_description(key, row.get("usage") or row.get("description"))
                    if squad_description
                    else plain(row.get("usage") or row.get("description"))
                ),
            }
            for key, row in data["squads"].items()
        ]
    raise ValueError(f"未知目录类别：{kind}")
