"""Build the common catalog views for external consumers."""

from arkrogue.spec.descriptions import plain, render_description, _eligible_candidates
from arkrogue.spec.brief_panels import _PROFESSIONS, panel_interval, skill_parameters
from arkrogue.spec.operator_attributes import FIELDS
from arkrogue.spec.relic_inputs import relic_inputs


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
                {
                    field: data["modules"][module_id][field]
                    for field in (
                        "id",
                        "name",
                        "unlock_phase",
                        "unlock_level",
                        "max_level",
                        "selectable",
                    )
                }
                for module_id in row["module_ids"]
            ],
        }

        if query:
            fields = {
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
            for i, bundle in enumerate(row.get("talents") or [], 1):
                for t in _eligible_candidates(bundle, dev):
                    fields[f"天赋{i}"] = (t.get("name") or "") + render_description(
                        t.get("description"), t.get("blackboard")
                    )["text"]
            for skill in result["skills"]:
                fields[f"技能{skill['index']}"] = skill["name"] + (
                    skill["description"] or ""
                )
            for m in result["modules"]:
                fields["模组 " + m["id"]] = m["name"]
            matches = set()
            for term in query.casefold().split():
                hits = [k for k, v in fields.items() if term in v.casefold()]
                if not hits:
                    return None
                matches.update(hits)
            result["matched_in"] = [k for k in fields if k in matches]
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
