"""Player-facing sources of modifiers; no final attribute recomputation."""

from arkrogue.spec.battle_configuration import catalog_collection

from collections import Counter, defaultdict, deque

from arkrogue.spec.descriptions import plain, operator_details
from arkrogue.spec.relic_inputs import classify_relic_status, relic_inputs
from arkrogue.spec.topics.registry import get_topic


def _operator_labels(operators, catalog):
    counts = Counter(row["id"] for row in operators)
    seen = Counter()
    labels = []
    for row in operators:
        name = catalog_collection(catalog.data, "operators")[row["id"]]["name"]
        if counts[row["id"]] > 1:
            seen[row["id"]] += 1
            labels.append(f"{name} · #{seen[row['id']]}")
        else:
            labels.append(name)
    return labels


def _target_labels(selected, operator_labels, catalog):
    indices = selected.get("operator_indices")
    if indices is not None:
        return [
            operator_labels[index]
            if 0 <= index < len(operator_labels)
            else catalog_collection(catalog.data, "operators")[
                selected["operators"][pos]
            ]["name"]
            for pos, index in enumerate(indices)
        ]
    return [
        catalog_collection(catalog.data, "operators")[key]["name"]
        for key in selected["operators"]
    ]


def configuration_summary(configuration, catalog, *, compiled=None):
    if compiled is None:
        from arkrogue.spec.resolution.compiler import compile_configuration

        compiled = compile_configuration(configuration, catalog)
    snapshot, projection = compiled
    stage_id = snapshot["stage"]["id"]
    stage = catalog_collection(catalog.data, "stages")[stage_id]
    rogue = snapshot["roguelike"]
    sources = list(projection.get("topic_effects", []))
    topic = get_topic(rogue["topic_id"])
    topic_summary = topic.summarize(configuration, catalog, compiled, sources)

    if rogue["squad"]:
        describe_squad = getattr(topic, "squad_description", None)
        squad = catalog_collection(catalog.data, "squads")[rogue["squad"]["id"]]
        sources.append(
            {
                "category": "分队",
                "name": squad["name"],
                "description": (
                    describe_squad(squad["id"], squad.get("usage"))
                    if describe_squad
                    else plain(squad.get("usage"))
                ),
                "targets": [],
            }
        )
    input_descriptions = relic_inputs(
        catalog,
        rules=getattr(topic, "relic_rules", None),
        relic_ids=(row["id"] for row in rogue["relics"]),
    )
    estimate_relic = getattr(topic, "relic_estimated_effect", None)
    for selected in rogue["relics"]:
        item = catalog_collection(catalog.data, "relics")[selected["id"]]
        relic_meta = input_descriptions[selected["id"]]
        estimated = (
            estimate_relic(item, relic_meta, rogue)
            if callable(estimate_relic)
            else None
        )
        effect_status, effect_status_label = classify_relic_status(
            item, relic_meta, rogue
        )
        sources.append(
            {
                "category": "藏品",
                "id": selected["id"],
                "name": item["name"],
                "description": plain(item.get("usage")),
                "effect_status": effect_status,
                "effect_status_label": effect_status_label,
                **(
                    {
                        "layer": selected["layer"],
                        "counter_label": relic_meta["counter"],
                    }
                    if relic_meta.get("counter")
                    else {}
                ),
                **({"estimated_effect": estimated} if estimated else {}),
                "targets": [],
            }
        )
    battle_labels = _operator_labels(snapshot["operators"], catalog)
    for selected in rogue.get("entry", {}).get("char_buffs") or []:
        item = catalog.data["theme_inputs"]["charBuffData"][selected["id"]]
        sources.append(
            {
                "category": "既有增益",
                "name": item.get("outerName") or item.get("name") or "干员增益",
                "description": plain(item.get("functionDesc")),
                "targets": _target_labels(selected, battle_labels, catalog),
            }
        )
    for selected in rogue.get("entry", {}).get("random_targets", []):
        item = catalog_collection(catalog.data, "relics")[selected["relic_id"]]
        sources.append(
            {
                "category": "藏品",
                "name": item["name"] + " · 指定受益者",
                "description": plain(item.get("usage")),
                "targets": _target_labels(selected, battle_labels, catalog),
            }
        )
    battle_queues = defaultdict(deque)
    for index, row in enumerate(snapshot["operators"]):
        battle_queues[row["id"], row.get("template_id") or row["id"]].append(
            battle_labels[index]
        )
    for operator in configuration["operators"]:
        queue = battle_queues.get(
            (operator["id"], operator.get("template_id") or operator["id"])
        )
        if not queue:
            continue
        target_label = queue.popleft()
        if operator["module"]:
            details = operator_details(operator, catalog)
            module = next(
                m for m in details["modules"] if m["id"] == operator["module"]["id"]
            )
            level = next(
                row
                for row in module["levels"]
                if row["level"] == operator["module"]["level"]
            )
            names = {
                "atk": "攻击",
                "def": "防御",
                "max_hp": "生命",
                "attack_speed": "攻击速度",
                "magic_resistance": "法抗",
                "block_cnt": "阻挡数",
                "cost": "部署费用",
                "respawn_time": "再部署时间",
            }
            attributes = "，".join(
                f"{names.get(a['name'], a['name'])} {a['value']:+g}"
                for a in level["attributes"]
            )
            sources.append(
                {
                    "category": "模组",
                    "operator_id": operator["id"],
                    "name": f"{module['name']} · {operator['module']['level']}级",
                    "description": "；".join(
                        filter(None, [attributes, level["description"]])
                    ),
                    "targets": [target_label],
                }
            )
    issue = None
    return {
        **topic_summary,
        "stage": {
            "id": stage_id,
            "name": stage["name"],
            "difficulty": stage["difficulty"],
        },
        "operators": [
            {"id": op["id"], "name": battle_labels[index]}
            for index, op in enumerate(snapshot["operators"])
        ],
        "relic_count": len(rogue["relics"]),
        "effects": sources,
        "issue": issue,
    }


def summarize_frozen_input(snapshot):
    rogue = snapshot["roguelike"]
    entry, generated = rogue.get("entry", {}), rogue.get("generated_effects", {})
    references = [("藏品", row["id"]) for row in rogue["relics"]]
    references.extend(
        ("附加效果", f"{item['id']} ×{item['layer']}")
        for item in rogue.get("topic_entry", {}).get("extra_buffs", [])
    )
    if rogue["squad"]:
        references.insert(0, ("分队", rogue["squad"]["id"]))
    references.extend(("既有增益", row["id"]) for row in entry.get("char_buffs", []))
    references.extend(
        ("背景增益", row["key"]) for row in generated.get("outer_buffs", [])
    )
    references.extend(("背景规则", row["key"]) for row in generated.get("runes", []))
    references.extend(
        ("主题增益", row["key"])
        for row in rogue.get("topic_entry", {}).get("outer_buffs", [])
    )
    references.extend(
        ("规则包", row["id"] or f"第 {index} 项")
        for index, row in enumerate(snapshot.get("rune_packages", []), 1)
    )
    return {
        **(
            {"rules": generated["provenance"]}
            if any("verification" in row for row in generated.get("provenance", []))
            else {}
        ),
        "stage": snapshot["stage"],
        "operators": [
            {"id": row["id"], "name": row["id"]} for row in snapshot["operators"]
        ],
        "effects": [
            {"category": category, "name": name} for category, name in references
        ],
    }


def _extract_operator_rows(source):
    if not isinstance(source, dict):
        return []
    if isinstance(source.get("input"), dict):
        return _extract_operator_rows(source["input"])
    if isinstance(source.get("battle_input"), dict):
        return _extract_operator_rows(source["battle_input"])
    if isinstance(source.get("summary"), dict):
        return _extract_operator_rows(source["summary"])
    defaults = (
        source.get("defaults") if isinstance(source.get("defaults"), dict) else {}
    )
    rows = []
    for row in source.get("operators") or ():
        if isinstance(row, str):
            rows.append({**defaults, "id": row})
        elif isinstance(row, dict) and defaults:
            rows.append({**defaults, **row})
        else:
            rows.append(row)
    return rows


def _normalize_operator_config(row):
    if isinstance(row, str):
        return {"id": row}
    op_id = row.get("id")
    # Battle input uses 0-based skill_index and potential_rank; summary/spec use 1-based.
    if "potential_rank" in row:
        potential = int(row["potential_rank"]) + 1
        skill_index = (
            int(row["skill_index"]) + 1
            if row.get("skill_index") is not None and int(row["skill_index"]) >= 0
            else None
        )
        effective_skill_level = row.get("skill_level")
    elif "skill_index" in row:
        potential = row.get("potential")
        skill_index = row.get("skill_index")
        base_lvl = row.get("skill_level")
        mastery = row.get("mastery") or 0
        effective_skill_level = (base_lvl + mastery) if base_lvl is not None else None
    else:
        potential = row.get("potential")
        skill_index = row.get("skill")
        base_lvl = row.get("skill_level")
        mastery = row.get("mastery") or 0
        effective_skill_level = (base_lvl + mastery) if base_lvl is not None else None
    module = row.get("module")
    norm_module = (
        {"id": module["id"], "level": module["level"]}
        if isinstance(module, dict) and "id" in module and "level" in module
        else module
    )
    return {
        "id": op_id,
        "potential": potential,
        "skill_index": skill_index,
        "effective_skill_level": effective_skill_level,
        "module": norm_module,
    }


def compare_operator_configs(spec_or_summary, battle_input_or_archive):
    """Compare operator skill, potential, mastery/level and module across representations."""
    left_rows = [
        _normalize_operator_config(r) for r in _extract_operator_rows(spec_or_summary)
    ]
    right_rows = [
        _normalize_operator_config(r)
        for r in _extract_operator_rows(battle_input_or_archive)
    ]
    comparisons = []
    differences = []
    for idx in range(max(len(left_rows), len(right_rows))):
        left = left_rows[idx] if idx < len(left_rows) else None
        right = right_rows[idx] if idx < len(right_rows) else None
        diffs = []
        if left is None or right is None:
            diffs.append("operator_count_mismatch")
        else:
            for field in (
                "id",
                "potential",
                "skill_index",
                "effective_skill_level",
                "module",
            ):
                lv, rv = left.get(field), right.get(field)
                if field == "module":
                    if lv == "max":
                        continue
                    if lv != rv:
                        diffs.append(field)
                elif lv is not None and rv is not None and lv != rv:
                    diffs.append(field)
        item = {
            "index": idx,
            "id": (left or right or {}).get("id"),
            "expected": left,
            "actual": right,
            "differing_fields": diffs,
            "matched": not diffs,
        }
        comparisons.append(item)
        if diffs:
            differences.append(item)
    return {
        "matched": not differences,
        "operators": comparisons,
        "differences": differences,
    }
