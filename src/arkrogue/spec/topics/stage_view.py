from collections import Counter

from arkrogue.core.contracts import BOX_TYPES
from arkrogue.spec.random_spawns import (
    analyze_stage_spawns,
    format_spawn_slots,
    has_wave_actions,
)


def _enemy_index(details):
    result = {}
    for row in details.get("enemies") or ():
        eid = row.get("id")
        if not eid:
            continue
        result[eid] = {
            "id": eid,
            "name": row.get("name") or eid,
            "level": row.get("level"),
            "condition": row.get("condition"),
        }
    return result


def _wave_spawn_counts(details):
    counts = Counter()
    for wave in details.get("waves") or ():
        for fragment in wave.get("fragments") or ():
            for action in fragment.get("actions") or ():
                if action.get("actionType", 0) == 0 and action.get("key"):
                    counts[action["key"]] += int(action.get("count") or 1)
    return counts


def diff_stage_variants(base_details, current_details):
    """Return a concise structural diff between a base stage and a variant stage."""
    if not isinstance(base_details, dict) or not isinstance(current_details, dict):
        return None
    diff = {}

    base_map = base_details.get("map_preview")
    cur_map = current_details.get("map_preview")
    if isinstance(base_map, dict) and isinstance(cur_map, dict):
        if (
            base_map.get("rows") != cur_map.get("rows")
            or base_map.get("cols") != cur_map.get("cols")
            or base_map.get("grid") != cur_map.get("grid")
        ):
            diff["terrain_changed"] = True

    base_enemies = _enemy_index(base_details)
    cur_enemies = _enemy_index(current_details)
    added = [
        {"id": row["id"], "name": row["name"], "level": row["level"]}
        for eid, row in cur_enemies.items()
        if eid not in base_enemies
    ]
    removed = [
        {"id": row["id"], "name": row["name"], "level": row["level"]}
        for eid, row in base_enemies.items()
        if eid not in cur_enemies
    ]
    changed = [
        {
            "id": row["id"],
            "name": row["name"],
            "from_level": base_enemies[eid]["level"],
            "to_level": row["level"],
        }
        for eid, row in cur_enemies.items()
        if eid in base_enemies
        and (
            base_enemies[eid]["level"] != row["level"]
            or base_enemies[eid]["condition"] != row["condition"]
        )
    ]
    if added:
        diff["enemies_added"] = added
    if removed:
        diff["enemies_removed"] = removed
    if changed:
        diff["enemies_changed"] = changed

    if "waves" in base_details and "waves" in current_details:
        base_spawns = _wave_spawn_counts(base_details)
        cur_spawns = _wave_spawn_counts(current_details)
        count_changes = [
            {
                "id": eid,
                "name": cur_enemies[eid]["name"],
                "from_count": base_spawns[eid],
                "to_count": cur_spawns[eid],
            }
            for eid in cur_enemies
            if eid in base_enemies
            and base_spawns.get(eid, 0) != cur_spawns.get(eid, 0)
            and (base_spawns.get(eid, 0) > 0 or cur_spawns.get(eid, 0) > 0)
        ]
        if count_changes:
            diff["spawn_counts_changed"] = count_changes

    if "devices" in base_details and "devices" in current_details:
        base_dev = Counter(
            row.get("name") or row.get("id")
            for row in base_details.get("devices") or ()
            if isinstance(row, dict)
        )
        cur_dev = Counter(
            row.get("name") or row.get("id")
            for row in current_details.get("devices") or ()
            if isinstance(row, dict)
        )
        dev_added = sorted(
            (
                {"name": name, "count": count}
                for name, count in (cur_dev - base_dev).items()
                if name
            ),
            key=lambda item: item["name"],
        )
        dev_removed = sorted(
            (
                {"name": name, "count": count}
                for name, count in (base_dev - cur_dev).items()
                if name
            ),
            key=lambda item: item["name"],
        )
        if dev_added:
            diff["devices_added"] = dev_added
        if dev_removed:
            diff["devices_removed"] = dev_removed
    elif "hidden_token_ids" in base_details and "hidden_token_ids" in current_details:
        base_tokens = set(base_details.get("hidden_token_ids") or ())
        cur_tokens = set(current_details.get("hidden_token_ids") or ())
        tok_added = sorted(cur_tokens - base_tokens)
        tok_removed = sorted(base_tokens - cur_tokens)
        if tok_added:
            diff["devices_added"] = [{"name": tid, "count": 1} for tid in tok_added]
        if tok_removed:
            diff["devices_removed"] = [{"name": tid, "count": 1} for tid in tok_removed]

    base_groups = set((base_details.get("hidden_groups") or {}).keys())
    cur_groups = set((current_details.get("hidden_groups") or {}).keys())
    groups_added = sorted(cur_groups - base_groups)
    groups_removed = sorted(base_groups - cur_groups)
    if groups_added:
        diff["hidden_groups_added"] = groups_added
    if groups_removed:
        diff["hidden_groups_removed"] = groups_removed

    return diff or None


def stage_summary(details):
    fields = ("id", "name", "level", "condition", "hidden_groups")
    enemies = [{key: row[key] for key in fields} for row in details["enemies"]]
    names = {row["id"]: row["name"] for row in enemies}
    box_candidates = [
        {**box, "type_name": box.get("type_name") or BOX_TYPES[box["type"]]}
        for box in details.get("box_candidates") or ()
    ]
    if has_wave_actions(details):
        analysis = analyze_stage_spawns(details)
        special_ids = set(analysis["special_event_ids"])
        events = [
            {**event, "enemy_name": names.get(event["enemy_id"], event["enemy_id"])}
            for event in details.get("events") or ()
            if event.get("id") in special_ids
        ]
        spawn_slots = format_spawn_slots(analysis, details)
        mixed_special_slots = analysis["mixed_special_slots"]
        unsupported_random_groups = analysis["unsupported_groups"]
    else:
        events = [
            {
                **event,
                "enemy_name": event.get("enemy_name")
                or names.get(event["enemy_id"], event["enemy_id"]),
            }
            for event in details.get("events") or ()
            if event.get("special") and event.get("special_selectable", True)
        ]
        spawn_slots = list(details.get("random_spawn_groups") or ())
        mixed_special_slots = dict(details.get("mixed_special_slots") or {})
        unsupported_random_groups = list(details.get("unsupported_random_groups") or ())

    result = {
        "box_candidates": box_candidates,
        "events": events,
        "hidden_groups": details.get("hidden_groups") or {},
        "random_spawn_groups": spawn_slots,
        "enemies": enemies,
    }
    if mixed_special_slots:
        result["mixed_special_slots"] = mixed_special_slots
    if unsupported_random_groups:
        result["unsupported_random_groups"] = unsupported_random_groups
    hidden_token_ids = list(details.get("hidden_token_ids") or ())
    if hidden_token_ids:
        result["hidden_token_ids"] = hidden_token_ids
    if details.get("map_preview") is not None:
        result["map_preview"] = details["map_preview"]
    return result
