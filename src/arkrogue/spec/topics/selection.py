"""Resolve common relic, squad and character choices before topic expansion."""

from collections import Counter
from arkrogue.spec.battle_configuration import catalog_collection
from arkrogue.spec.compiler import _selection, resolve_name
from arkrogue.spec.topics import shared


def _selections(spec, catalog, diagnostics, *, direct_band=False):
    data = catalog.data
    squad = None
    if spec.get("squad") is not None and diagnostics.usable("/squad"):
        squad = diagnostics.check(
            "/squad",
            lambda: _selection(
                spec["squad"], catalog_collection(data, "squads"), "/squad"
            ),
        )
        if squad is not None:
            diagnostics.check(
                "/squad",
                lambda: shared._item(
                    squad,
                    catalog_collection(data, "squads"),
                    "configuration.roguelike.squad",
                    squad=True,
                    direct_band=direct_band,
                ),
            )
    relics = []
    if diagnostics.usable("/relics", subtree=False):
        for index, value in enumerate(spec.get("relics", [])):
            path = f"/relics/{index}"
            if diagnostics.usable(path):
                choice = diagnostics.check(
                    path,
                    lambda: _selection(value, catalog_collection(data, "relics"), path),
                )
                if choice is not None:
                    relics.append(choice)
    return squad, relics


def _targets(
    rows, path, definitions, field, catalog, diagnostics, *, name_fields=("name",)
):
    targets = []
    for index, row in enumerate(rows):
        item_path = f"{path}/{index}"
        if not diagnostics.usable(item_path):
            continue
        errors_before = len(diagnostics.errors)
        key = diagnostics.check(
            item_path,
            lambda: resolve_name(
                row[field],
                definitions,
                item_path + "/" + field,
                name_fields=name_fields,
            ),
        )
        operators = []
        for slot, value in enumerate(row["operators"]):
            target_path = f"{item_path}/operators/{slot}"
            operators.append(
                diagnostics.check(
                    target_path,
                    lambda: resolve_name(
                        value,
                        catalog_collection(catalog.data, "operators"),
                        target_path,
                    ),
                )
            )
        if len(diagnostics.errors) == errors_before:
            targets.append((index, {field: key, "operators": operators}))
    return targets


def _entry_targets(
    spec, entry, options, catalog, battle_operators, relics, diagnostics
):
    data = catalog.data
    value = spec.get("entry", {})
    if not isinstance(value, dict):
        value = {}
    valid_roster = isinstance(spec.get("operators"), list) and len(
        battle_operators
    ) == len(spec["operators"])
    relics_complete = isinstance(spec.get("relics", []), list) and len(relics) == len(
        spec.get("relics", [])
    )
    selected = [
        {**relic, "features": catalog_collection(data, "relics")[relic["id"]]["buffs"]}
        for relic in relics
    ]
    emergency_path = "/emergency_operators"
    if diagnostics.usable(emergency_path, subtree=False):
        slots = Counter(row["base_id"] for row in battle_operators)
        for index, value_id in enumerate(spec.get("emergency_operators", [])):
            path = f"{emergency_path}/{index}"
            if not diagnostics.usable(path):
                continue
            key = diagnostics.check(
                path,
                lambda: resolve_name(
                    value_id, catalog_collection(data, "operators"), path
                ),
            )
            if key is not None:
                options["emergency_operators"].append(key)
                if valid_roster and slots[key] <= 0:
                    diagnostics.add(
                        path, "该干员不在出战编队中，或标记次数超过实际编队人数"
                    )
                slots[key] -= 1
    for field, key, definitions, name_fields in (
        (
            "char_buffs",
            "id",
            data["theme_inputs"]["charBuffData"],
            ("name", "outerName"),
        ),
        ("random_targets", "relic_id", catalog_collection(data, "relics"), ("name",)),
    ):
        path = f"/entry/{field}"
        if not diagnostics.usable(path, subtree=False):
            continue
        rows = _targets(
            value.get(field, []),
            path,
            definitions,
            key,
            catalog,
            diagnostics,
            name_fields=name_fields,
        )
        seen = set()
        for index, row in rows:
            item_path = f"{path}/{index}"
            identifier = row[key]
            if identifier in seen:
                diagnostics.add(
                    item_path + "/" + key, "重复配置，请合并同一来源的受益干员"
                )
            seen.add(identifier)
            entry[field].append(row)
            if valid_roster and (field == "char_buffs" or relics_complete):
                if field == "char_buffs":
                    diagnostics.check(
                        item_path,
                        lambda: shared._entry_char_buffs(
                            [row], battle_operators, catalog, start_index=index
                        ),
                    )
                else:
                    diagnostics.check(
                        item_path,
                        lambda: shared._entry_random_targets(
                            [row], battle_operators, selected, start_index=index
                        ),
                    )
