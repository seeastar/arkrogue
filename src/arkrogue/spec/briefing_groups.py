"""Select active level groups from original runes and frozen battle effects."""


def _blackboard_values(rows):
    values = {}
    for row in rows or ():
        pair = values.setdefault(row["key"].casefold(), {})
        if row.get("valueStr"):
            pair.setdefault("valueStr", row["valueStr"])
        else:
            pair.setdefault("value", row.get("value"))
    return values


def _rune_matches_map(rune, tags):
    board = _blackboard_values(rune.get("blackboard"))
    raw_filter = board.get("filter_map_tag", {}).get("valueStr")
    if not raw_filter:
        return True
    declared = (rune.get("selector") or {}).get("mapTagFilter") or ()
    return not tags.isdisjoint(declared) or any(
        tag and tag in tags for tag in raw_filter.split("|")
    )


def active_level_runes(details, difficulty):
    """Return active original level runes filtered by difficulty, map tags and exclusions."""
    geometry = details.get("geometry") or {}
    tags = set((geometry.get("mapData") or {}).get("tags") or ())
    active = [
        rune
        for rune in geometry.get("runes") or ()
        if ((rune.get("difficultyMask") or 0) & difficulty) == difficulty
        and _rune_matches_map(rune, tags)
    ]
    excluded = set()
    for rune in active:
        key = str(rune.get("key") or "").casefold()
        if key == "exclude_other_rune":
            raw = (
                _blackboard_values(rune.get("blackboard"))
                .get("key", {})
                .get("valueStr")
            )
            if raw:
                excluded.update(filter(None, raw.split("|")))
    result = []
    for rune in active:
        key = str(rune.get("key") or "").casefold()
        if key == "exclude_other_rune":
            continue
        board = _blackboard_values(rune.get("blackboard"))
        alias = board.get("rune_alias", {}).get("valueStr")
        if alias and alias in excluded:
            continue
        result.append(rune)
    return result


def _active_level_runes(runes, difficulty, map_tags):
    return [
        (
            str(rune.get("key") or "").casefold(),
            _blackboard_values(rune.get("blackboard")),
        )
        for rune in active_level_runes(
            {"geometry": {"runes": runes, "mapData": {"tags": list(map_tags)}}},
            difficulty,
        )
    ]


def _layer_enabled_groups(feature, layer):
    if type(layer) is not int or layer <= 0:
        return []
    by_key = {}
    for row in feature.get("blackboard") or ():
        value = row.get("valueStr")
        if isinstance(value, str) and value:
            by_key.setdefault(row["key"].casefold(), value)
    return [
        by_key[f"group.{index}"]
        for index in range(1, layer + 1)
        if f"group.{index}" in by_key
    ]


def already_enabled_groups(details, difficulty, *, rogue=None, extra_records=()):
    """Collect hidden groups confirmed active from level runes or battle effects."""
    enabled = set()
    disabled = set()
    geometry = details.get("geometry") or {}
    tags = set((geometry.get("mapData") or {}).get("tags") or ())
    for key, board in _active_level_runes(geometry.get("runes"), difficulty, tags):
        group = board.get("key", {}).get("valueStr")
        if not group:
            continue
        if key == "level_hidden_group_enable":
            enabled.add(group)
        elif key == "level_hidden_group_disable":
            disabled.add(group)

    sources = []
    if rogue:
        for relic in rogue.get("relics") or ():
            sources.append((relic.get("layer", 0), relic.get("features") or ()))
        if squad := rogue.get("squad"):
            sources.append((squad.get("layer", 0), squad.get("features") or ()))
        for buff in (rogue.get("entry") or {}).get("char_buffs") or ():
            sources.append((0, buff.get("features") or ()))
        if topic_outer := (rogue.get("topic_entry") or {}).get("outer_buffs"):
            sources.append((0, topic_outer))
    if extra_records:
        sources.append((0, extra_records))

    for layer, features in sources:
        for feature in features:
            key = str(feature.get("key") or "").casefold()
            if key == "level_hidden_group_enable":
                group = (
                    _blackboard_values(feature.get("blackboard"))
                    .get("key", {})
                    .get("valueStr")
                )
                if group:
                    enabled.add(group)
            elif key == "level_hidden_group_enable_layer":
                enabled.update(_layer_enabled_groups(feature, layer))
            elif key == "level_hidden_group_disable":
                group = (
                    _blackboard_values(feature.get("blackboard"))
                    .get("key", {})
                    .get("valueStr")
                )
                if group:
                    disabled.add(group)
    return enabled - disabled
