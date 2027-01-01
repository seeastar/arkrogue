from collections import Counter
import json

from arkrogue.core.contracts import BOX_TYPES
from arkrogue.spec.briefing_groups import active_level_runes
from arkrogue.spec.random_spawns import (
    spawn_analysis_from_details,
    format_spawn_slots,
    has_wave_actions,
)


_RUNE_STAT_LABELS = {
    "max_hp": "生命",
    "atk": "攻击",
    "def": "防御",
    "magic_resistance": "法抗",
    "move_speed": "移速",
    "attack_speed": "攻速",
    "base_attack_time": "攻击间隔",
    "mass_level": "重量",
    "mass": "重量",
    "range_radius": "攻击范围",
    "cost": "部署费用",
    "respawn_time": "再部署时间",
}
_ENEMY_SCALE_RUNES = {
    "enemy_atk_down": "atk",
    "enemy_max_hp_down": "max_hp",
    "enemy_def_down": "def",
    "enemy_move_speed_down": "move_speed",
}
_LEVEL_ADD_RUNES = {
    "level_init_cost_add": "初始部署费用",
    "level_char_limit_add": "可同时部署人数",
    "level_life_point_add": "目标生命",
    "level_max_cost_add": "费用上限",
}
_IGNORED_EMERGENCY_RUNE_KEYS = frozenset(
    {
        "level_hidden_group_enable",
        "level_hidden_group_disable",
        "insert_token_card",
        "exclude_other_rune",
    }
)


def _rune_bb_map(rune):
    result = {}
    for row in rune.get("blackboard") or ():
        key = str(row.get("key") or "").casefold()
        if not key:
            continue
        value_str = row.get("valueStr")
        if isinstance(value_str, str) and value_str:
            result[key] = value_str
        elif isinstance(row.get("value"), (int, float)):
            result[key] = row["value"]
    return result


def _format_signed_number(value):
    num = round(float(value), 2)
    text = f"{num:g}"
    return f"+{text}" if num > 0 else text


def _format_scale_percent(scale):
    pct = round((float(scale) - 1.0) * 100.0, 1)
    if abs(pct) < 1e-6:
        return None
    text = f"{pct:g}"
    return f"+{text}%" if pct > 0 else f"{text}%"


def _rune_signature(rune):
    return json.dumps(
        {
            "key": str(rune.get("key") or "").casefold(),
            "blackboard": [
                (
                    str(row.get("key") or "").casefold(),
                    row.get("value"),
                    row.get("valueStr"),
                )
                for row in rune.get("blackboard") or ()
            ],
            "professionMask": rune.get("professionMask"),
            "buildableMask": rune.get("buildableMask"),
        },
        sort_keys=True,
        ensure_ascii=False,
    )


def _enemy_target_label(bb, enemy_names):
    raw_enemy = bb.get("enemy") or bb.get("selector.enemy")
    if isinstance(raw_enemy, str) and raw_enemy:
        ids = [tok for tok in raw_enemy.split("|") if tok]
        names = [enemy_names.get(eid, eid) for eid in ids]
        return "、".join(names)
    raw_level = bb.get("enemy_level_type") or bb.get("selector.enemy_level_type")
    if isinstance(raw_level, str) and raw_level:
        level_map = {"NORMAL": "普通敌人", "ELITE": "精英敌人", "BOSS": "领袖敌人"}
        parts = [level_map.get(tok.upper(), tok) for tok in raw_level.split("|") if tok]
        if parts:
            return "/".join(parts)
    return "全体敌人"


def _format_emergency_rune(rune, enemy_names):
    key = str(rune.get("key") or "").casefold()
    if not key or key in _IGNORED_EMERGENCY_RUNE_KEYS:
        return None
    bb = _rune_bb_map(rune)
    if key == "enemy_attribute_mul":
        parts = []
        for stat_key, label in _RUNE_STAT_LABELS.items():
            val = bb.get(stat_key)
            if isinstance(val, (int, float)):
                pct = _format_scale_percent(val)
                if pct:
                    parts.append(f"{label} {pct}")
        if parts:
            return f"{_enemy_target_label(bb, enemy_names)}：{'，'.join(parts)}"
        return None
    if key in _ENEMY_SCALE_RUNES:
        stat_key = _ENEMY_SCALE_RUNES[key]
        val = bb.get(stat_key)
        if isinstance(val, (int, float)):
            pct = _format_scale_percent(val)
            if pct:
                return f"{_enemy_target_label(bb, enemy_names)}：{_RUNE_STAT_LABELS[stat_key]} {pct}"
        return None
    if key == "enemy_attribute_add":
        parts = []
        for stat_key, label in _RUNE_STAT_LABELS.items():
            val = bb.get(stat_key)
            if isinstance(val, (int, float)) and abs(val) > 1e-6:
                parts.append(f"{label} {_format_signed_number(val)}")
        if parts:
            return f"{_enemy_target_label(bb, enemy_names)}：{'，'.join(parts)}"
        return None
    if key == "enemy_weight_add" and isinstance(bb.get("value"), (int, float)):
        if abs(bb["value"]) > 1e-6:
            return f"{_enemy_target_label(bb, enemy_names)}：重量 {_format_signed_number(bb['value'])}"
        return None
    if key == "enemy_attackradius_mul" and isinstance(bb.get("scale"), (int, float)):
        pct = _format_scale_percent(bb["scale"])
        if pct:
            return f"{_enemy_target_label(bb, enemy_names)}：攻击范围 {pct}"
        return None
    if key in ("enemy_change_key", "level_enemy_replace"):
        if key == "level_enemy_replace":
            src = bb.get("key")
            dst = bb.get("value")
        else:
            src = bb.get("enemy") or bb.get("selector.enemy")
            dst = bb.get("key") or bb.get("target_key")
        if isinstance(src, str) and src and isinstance(dst, str) and dst:
            return (
                f"敌人替换：{enemy_names.get(src, src)} → {enemy_names.get(dst, dst)}"
            )
        return None
    if key in _LEVEL_ADD_RUNES and isinstance(bb.get("value"), (int, float)):
        if abs(bb["value"]) > 1e-6:
            return f"{_LEVEL_ADD_RUNES[key]} {_format_signed_number(bb['value'])}"
        return None
    if key == "char_attribute_mul":
        parts = []
        for stat_key, label in _RUNE_STAT_LABELS.items():
            val = bb.get(stat_key)
            if isinstance(val, (int, float)):
                pct = _format_scale_percent(val)
                if pct:
                    parts.append(f"{label} {pct}")
        if parts:
            return f"我方单位：{'，'.join(parts)}"
        return None
    if key == "char_attribute_add":
        parts = []
        for stat_key, label in _RUNE_STAT_LABELS.items():
            val = bb.get(stat_key)
            if isinstance(val, (int, float)) and abs(val) > 1e-6:
                parts.append(f"{label} {_format_signed_number(val)}")
        if parts:
            return f"我方单位：{'，'.join(parts)}"
        return None
    if key == "char_cost_add" and isinstance(bb.get("value"), (int, float)):
        if abs(bb["value"]) > 1e-6:
            return f"我方部署费用 {_format_signed_number(bb['value'])}"
        return None
    if key == "char_respawntime_mul" and isinstance(bb.get("scale"), (int, float)):
        pct = _format_scale_percent(bb["scale"])
        if pct:
            return f"我方再部署时间 {pct}"
        return None
    return None


def _extract_emergency_rune_notes(normal_details, emergency_details, enemy_names):
    normal_sigs = Counter(
        _rune_signature(r) for r in active_level_runes(normal_details, 1)
    )
    notes = []
    seen = set()
    for rune in active_level_runes(emergency_details, 2):
        sig = _rune_signature(rune)
        if normal_sigs[sig] > 0:
            normal_sigs[sig] -= 1
            continue
        note = _format_emergency_rune(rune, enemy_names)
        if note and note not in seen:
            seen.add(note)
            notes.append(note)
    return notes


def _effective_wave_spawn_counts(details, difficulty=None):
    """Count effective enemy spawns per enemy key, excluding disabled hidden groups and boxes."""
    hidden_groups = dict(details.get("hidden_groups") or {})
    if difficulty is not None and isinstance(details.get("geometry"), dict):
        for rune in active_level_runes(details, difficulty):
            if str(rune.get("key") or "").casefold() == "level_hidden_group_disable":
                group = _rune_bb_map(rune).get("key")
                if isinstance(group, str) and group:
                    hidden_groups[group] = False
    counts = Counter()
    for wave in details.get("waves") or ():
        wg = wave.get("hiddenGroup")
        if wg and hidden_groups.get(wg) is False:
            continue
        for fragment in wave.get("fragments") or ():
            fg = fragment.get("hiddenGroup")
            if fg and hidden_groups.get(fg) is False:
                continue
            for action in fragment.get("actions") or ():
                ag = action.get("hiddenGroup")
                if ag and hidden_groups.get(ag) is False:
                    continue
                if action.get("actionType", 0) != 0:
                    continue
                key = action.get("key")
                count = int(action.get("count") or 0)
                if not isinstance(key, str) or not key or count <= 0:
                    continue
                if key.split("#", 1)[0] in BOX_TYPES:
                    continue
                counts[key] += count
    return counts


def _stage_device_counts(details):
    if "stage_devices" in details:
        return Counter(
            row.get("name") or row.get("id")
            for row in details.get("stage_devices") or ()
            if isinstance(row, dict) and (row.get("name") or row.get("id"))
        )
    return Counter()


def _clean_elite_desc(elite_desc):
    if not isinstance(elite_desc, str):
        return ""
    text = elite_desc.strip()
    for prefix in ("附加条件：", "附加条件:"):
        if text.startswith(prefix):
            text = text[len(prefix) :].strip()
            break
    return text


def diff_emergency_stage(normal_details, emergency_details, *, elite_desc=None):
    """Return structured emergency-vs-normal stage differences across all topics."""
    diff = {}
    cleaned_desc = _clean_elite_desc(elite_desc)
    if cleaned_desc:
        diff["elite_desc"] = cleaned_desc

    if not isinstance(normal_details, dict) or not isinstance(emergency_details, dict):
        return diff or None

    base_map = normal_details.get("map_preview")
    cur_map = emergency_details.get("map_preview")
    if isinstance(base_map, dict) and isinstance(cur_map, dict):
        if (
            base_map.get("rows") != cur_map.get("rows")
            or base_map.get("cols") != cur_map.get("cols")
            or base_map.get("grid") != cur_map.get("grid")
        ):
            diff["terrain_changed"] = True

    normal_enemies = _enemy_index(normal_details)
    emerg_enemies = _enemy_index(emergency_details)
    enemy_names = {
        **{eid: row["name"] for eid, row in normal_enemies.items()},
        **{eid: row["name"] for eid, row in emerg_enemies.items()},
    }

    rune_notes = _extract_emergency_rune_notes(
        normal_details, emergency_details, enemy_names
    )
    if rune_notes:
        diff["rune_notes"] = rune_notes

    if "waves" in normal_details and "waves" in emergency_details:
        normal_spawns = _effective_wave_spawn_counts(normal_details, difficulty=1)
        emerg_spawns = _effective_wave_spawn_counts(emergency_details, difficulty=2)
        all_ids = list(
            dict.fromkeys(
                [
                    *emerg_enemies,
                    *normal_enemies,
                    *emerg_spawns,
                    *normal_spawns,
                ]
            )
        )
        added = [
            {
                "id": eid,
                "name": enemy_names.get(eid, eid),
                "count": emerg_spawns[eid],
            }
            for eid in all_ids
            if normal_spawns.get(eid, 0) == 0 and emerg_spawns.get(eid, 0) > 0
        ]
        removed = [
            {
                "id": eid,
                "name": enemy_names.get(eid, eid),
                "count": normal_spawns[eid],
            }
            for eid in all_ids
            if normal_spawns.get(eid, 0) > 0 and emerg_spawns.get(eid, 0) == 0
        ]
        count_changes = [
            {
                "id": eid,
                "name": enemy_names.get(eid, eid),
                "from_count": normal_spawns[eid],
                "to_count": emerg_spawns[eid],
            }
            for eid in all_ids
            if normal_spawns.get(eid, 0) > 0
            and emerg_spawns.get(eid, 0) > 0
            and normal_spawns[eid] != emerg_spawns[eid]
        ]
        if added:
            diff["enemies_added"] = added
        if removed:
            diff["enemies_removed"] = removed
        if count_changes:
            diff["spawn_counts_changed"] = count_changes

    changed = [
        {
            "id": row["id"],
            "name": row["name"],
            "from_level": normal_enemies[eid]["level"],
            "to_level": row["level"],
        }
        for eid, row in emerg_enemies.items()
        if eid in normal_enemies
        and (
            normal_enemies[eid]["level"] != row["level"]
            or normal_enemies[eid]["condition"] != row["condition"]
        )
    ]
    if changed:
        diff["enemies_changed"] = changed

    normal_dev = _stage_device_counts(normal_details)
    emerg_dev = _stage_device_counts(emergency_details)
    dev_added = sorted(
        (
            {"name": name, "count": count}
            for name, count in (emerg_dev - normal_dev).items()
            if name
        ),
        key=lambda item: item["name"],
    )
    dev_removed = sorted(
        (
            {"name": name, "count": count}
            for name, count in (normal_dev - emerg_dev).items()
            if name
        ),
        key=lambda item: item["name"],
    )
    if dev_added:
        diff["devices_added"] = dev_added
    if dev_removed:
        diff["devices_removed"] = dev_removed

    return diff or None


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
    analysis = spawn_analysis_from_details(details)
    special_ids = set(analysis["special_event_ids"])
    events = [
        {
            **event,
            "enemy_name": event.get("enemy_name")
            or names.get(event["enemy_id"], event["enemy_id"]),
        }
        for event in details.get("events") or ()
        if event.get("id") in special_ids
    ]
    # An action may inherit a selectable group through its pack.
    for event in events:
        if event.get("special_selectable") is False:
            event["special_selectable"] = True
    spawn_slots = (
        format_spawn_slots(analysis, details)
        if has_wave_actions(details)
        else analysis["slots"]
    )
    mixed_special_slots = analysis["mixed_special_slots"]
    unsupported_random_groups = analysis["unsupported_groups"]

    result = {
        "box_candidates": box_candidates,
        "events": events,
        "hidden_groups": details.get("hidden_groups") or {},
        "random_spawn_groups": spawn_slots,
        "enemies": enemies,
    }
    if details.get("stage_devices"):
        result["stage_devices"] = details["stage_devices"]
    if analysis["fixed_special_event_ids"]:
        result["fixed_special_event_ids"] = analysis["fixed_special_event_ids"]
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
