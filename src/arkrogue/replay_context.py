"""Resolve replay display names at the application boundary."""

from arkrogue.core.contracts import BOX_TYPES
from arkrogue.player.replay_guide import build_replay_guide
from arkrogue.spec.battle_configuration import catalog_collection


def _catalog_labels(rows, names):
    if isinstance(rows, list):
        for row in rows:
            _catalog_labels(row, names)
    elif isinstance(rows, dict):
        if isinstance(rows.get("id"), str) and rows.get("name"):
            names[rows["id"]] = rows["name"]
        for key, value in rows.items():
            if isinstance(value, dict) and value.get("buffName"):
                names[key] = value["buffName"]
            if isinstance(value, (list, dict)):
                _catalog_labels(value, names)


def _display(value, names):
    if isinstance(value, list):
        return "、".join(_display(v, names) for v in value)
    if isinstance(value, dict):
        return "、".join(
            f"{names.get(k, k)} {_display(v, names)}" for k, v in value.items()
        )
    if isinstance(value, bool):
        return "是" if value else "否"
    return names.get(value, str(value))


def _topic_options(topic, catalog, spec, rogue, names):
    descriptor = topic.describe()
    for kind in descriptor.get("catalog_extensions", []):
        _catalog_labels(topic.catalog_rows(kind, catalog), names)
    values = {**rogue.get("topic_entry", {}), **spec.get("topic", {})}
    exploration = {**(rogue.get("exploration") or {}), **values.get("exploration", {})}
    if "developments" in values:
        exploration["developments"] = values["developments"]
    values = {
        **values,
        "exploration": exploration,
        "developments": exploration.get("developments"),
    }
    result = {}
    labels = {
        **names,
        "UP": "向上",
        "DOWN": "向下",
        "RIGHT": "向右",
        "LEFT": "向左",
        "normal": "普通",
        "portal": "特殊区域",
        "casual": "浪静风平",
        "layer": "层数",
        "id": "编号",
        "ratio": "剩余生命比例",
        "attack_percent": "攻击百分比",
        "defense_percent": "防御百分比",
        "hp_percent": "生命百分比",
        "deployment_slots": "部署上限",
    }
    for field in descriptor["fields"]:
        path = field["path"].removeprefix("/topic/")
        if path in {
            "variant",
            "temporary_operators",
            "exploration/grade",
            "exploration/floor",
            "exploration/normal_zone_visits",
        }:
            continue
        value = values
        for key in path.split("/"):
            value = value.get(key) if isinstance(value, dict) else None
        if value not in (None, "", [], {}):
            result[field["label"]] = _display(value, labels)
    return result


def _roster_names(catalog, roster, names):
    operators = catalog_collection(catalog.data, "operators")
    modules = catalog_collection(catalog.data, "modules")
    skills = catalog_collection(catalog.data, "skills")
    for row in roster:
        key = row["id"]
        names[key] = operators.get(key, {}).get("name", key)
        if skill := row.get("skill_id"):
            levels = skills.get(skill, {}).get("levels", [])
            if levels:
                names[skill] = levels[min(len(levels), row["skill_level"]) - 1]["name"]
        if module := row.get("module"):
            key = module["id"]
            names[key] = modules.get(key, {}).get("name", key)
        if row.get("battle_masters"):
            definitions = catalog.master_definitions()
            for master in row["battle_masters"]:
                key = master["id"]
                candidates = definitions.get(key, {}).get("candidates", [])
                for candidate in candidates:
                    if candidate["level"] == master["level"] and candidate.get("name"):
                        names[key] = candidate["name"]


def build_session_guide(app, ops_record, *, spec, frozen, summary):
    rogue, stage = frozen["roguelike"], frozen["stage"]
    version = app._version()
    topic = app._topic(rogue["topic_id"], version=version)
    catalog = app._catalogs.catalog(version, topic_id=topic.ID, read_only=True)
    entry = rogue.get("entry", {})
    names = dict(BOX_TYPES)
    _roster_names(
        catalog,
        [
            *frozen["operators"],
            *rogue.get("topic_entry", {}).get("temporary_operators", []),
        ],
        names,
    )
    for field, items in (
        ("squads", [rogue["squad"]] if rogue["squad"] else []),
        ("relics", rogue["relics"]),
    ):
        rows = catalog_collection(catalog.data, field)
        for item in items:
            key = item["id"]
            names[key] = rows.get(key, {}).get("name", key)
    for buff in entry.get("char_buffs", []):
        key = buff["id"]
        item = catalog.data.get("theme_inputs", {}).get("charBuffData", {}).get(key, {})
        names[key] = item.get("outerName") or item.get("name") or key
    identifiers = {log["signiture"]["charId"] for log in ops_record["journal"]["logs"]}
    identifiers.update(b["type"] for b in entry.get("box_layout", {}).get("boxes", []))
    if missing := identifiers - names.keys():
        names.update(app.entity_names(missing, topic_id=topic.ID))
    stage_id = stage["id"]
    stage_row = catalog_collection(catalog.data, "stages").get(stage_id, {})
    levels = [stage_row.get("levelId"), *(stage_row.get("levelReplaceIds") or [])]
    variant = (
        levels.index(stage["level_id"])
        if stage["level_id"] in levels
        else summary.get("variant", 0)
    )
    if entry.get("special_enemies", {}).get("events"):
        details = app._catalogs.stage_details(
            version,
            catalog,
            f"{stage_id}@{variant}" if variant else stage_id,
            read_only=True,
        )
        enemies = {row["id"]: row["name"] for row in details["enemies"]}
        for event in details["events"]:
            enemy = event["enemy_id"]
            names[event["id"]] = f"{enemies.get(enemy, enemy)}（{event['id']}）"
    options = _topic_options(topic, catalog, spec or {}, rogue, names)
    exploration = rogue.get("exploration") or {}
    grade = exploration.get("grade")
    if grade is None and (difficulty_id := exploration.get("difficulty_id")):
        difficulties = (
            catalog.data.get("extensions", {})
            .get("exploration", {})
            .get("difficulties", {})
        )
        definition = difficulties.get(difficulty_id, {}).get("definition") or {}
        grade = definition.get("grade")
    by_percent = catalog.data.get("favor", {}).get("by_percent") or {}
    favor_trust = {
        row["battle_phase"]: int(percent)
        for percent, row in sorted(by_percent.items(), key=lambda item: int(item[0]))
    }
    return build_replay_guide(
        ops_record,
        spec=spec,
        frozen=frozen,
        entity_names=names,
        summary={
            **summary,
            "variant": variant,
            "topic_options": options,
            "resolved_grade": grade,
            "favor_trust": favor_trust,
        },
    )
