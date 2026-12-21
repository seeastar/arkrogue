"""Unified wave spawn ownership analysis, compilation, and label formatting."""

from __future__ import annotations

from arkrogue.core.contracts import BOX_TYPES, SPECIAL_ENEMIES
from arkrogue.spec.battle_configuration import ConfigurationError

# Verified original Torappu wave actionType values across all random spawn groups.
ACTION_TYPE_SPAWN = 0
ACTION_TYPE_ACTIVATE_PREDEFINED = 6
ACTION_TYPE_EMPTY = 13
SUPPORTED_RANDOM_ACTION_TYPES = frozenset(
    {ACTION_TYPE_SPAWN, ACTION_TYPE_ACTIVATE_PREDEFINED, ACTION_TYPE_EMPTY}
)


def _map_height(geometry):
    map_data = (geometry or {}).get("mapData") or {}
    matrix = map_data.get("map")
    if isinstance(matrix, list) and matrix:
        return len(matrix)
    height = map_data.get("height")
    return height if isinstance(height, int) and height > 0 else None


def _predefined_positions(geometry):
    positions = {}
    for field in ("predefines", "hardPredefines"):
        for token in ((geometry or {}).get(field) or {}).get("tokenInsts") or ():
            alias = token.get("alias")
            pos = token.get("position")
            if (
                isinstance(alias, str)
                and alias
                and isinstance(pos, dict)
                and isinstance(pos.get("row"), int)
                and isinstance(pos.get("col"), int)
            ):
                positions.setdefault(alias, (pos["row"], pos["col"]))
    return positions


def _action_position(action, geometry, predefined_pos):
    action_type = action.get("actionType", ACTION_TYPE_SPAWN)
    if action_type == ACTION_TYPE_SPAWN:
        routes = (geometry or {}).get(
            "extraRoutes" if action.get("useExtraRoute") else "routes"
        )
        index = action.get("routeIndex")
        if (
            isinstance(routes, (list, tuple))
            and type(index) is int
            and 0 <= index < len(routes)
            and isinstance(routes[index], dict)
        ):
            pos = routes[index].get("startPosition")
            if (
                isinstance(pos, dict)
                and isinstance(pos.get("row"), int)
                and isinstance(pos.get("col"), int)
            ):
                return (pos["row"], pos["col"])
    elif action_type == ACTION_TYPE_ACTIVATE_PREDEFINED:
        key = action.get("key") or ""
        if key in predefined_pos:
            return predefined_pos[key]
    return None


def _format_position(pos, map_height):
    row, col = pos
    if map_height and map_height >= 3:
        if row >= (map_height * 2) // 3:
            side = "上侧"
        elif row < map_height // 3:
            side = "下侧"
        else:
            side = "中路"
        return f"({row},{col}){side}"
    return f"({row},{col})"


def _action_disabled_by_hidden(action, hidden_groups):
    group = action.get("hiddenGroup")
    return bool(group and hidden_groups.get(group) is False)


def _display_name(key, enemy_names, device_names):
    if not key:
        return ""
    if key in enemy_names:
        return enemy_names[key]
    base = key.split("#", 1)[0]
    if key in device_names:
        return device_names[key]
    if base in device_names:
        return device_names[base]
    return base


def _effective_rows(rows, hidden_groups):
    result = []
    for coord, action in rows:
        if _action_disabled_by_hidden(action, hidden_groups):
            continue
        action_type = action.get("actionType", ACTION_TYPE_SPAWN)
        key = action.get("key")
        count = action.get("count", 0)
        if (
            action_type == ACTION_TYPE_EMPTY
            or not isinstance(key, str)
            or not key
            or count <= 0
        ):
            continue
        result.append((coord, action, key))
    return result


def analyze_stage_spawns(details, *, include_traps=True):
    """Analyze original stage waves and assign each random group a single owner.

    Ownership rules (mutually exclusive):
    - Fixed actions (no randomSpawnGroupKey / pack) -> original runtime.
    - Pure box groups -> box_layout.
    - Pure special-enemy random groups -> special_enemies.
    - Normal, mixed (normal + special), and supported trap random groups -> random_spawns.
    - Groups with unverified actionType -> unsupported_groups (original runtime).
    """
    empty = {
        "special_event_ids": [],
        "fixed_special_event_ids": [],
        "mixed_special_slots": {},
        "slots": [],
        "unsupported_groups": [],
    }
    if not isinstance(details, dict) or not isinstance(details.get("waves"), list):
        return empty

    waves = details["waves"]
    hidden_groups = details.get("hidden_groups") or {}

    special_event_ids = []
    fixed_special_event_ids = []
    seen_special_ids = set()
    mixed_special_slots = {}
    slots = []
    unsupported_groups = []

    for wave_index, wave in enumerate(waves):
        wave_slots = []
        for fragment_index, fragment in enumerate(wave.get("fragments") or ()):
            actions = fragment.get("actions") or ()
            by_group = {}
            group_order = []
            by_pack = {}

            # A pack member can inherit its random group from another action.
            grouped_packs = {
                a["randomSpawnGroupPackKey"]
                for a in actions
                if a.get("randomSpawnGroupKey") and a.get("randomSpawnGroupPackKey")
            }
            for action_index, action in enumerate(actions):
                coord = f"{wave_index}:{fragment_index}:{action_index}"
                rg = action.get("randomSpawnGroupKey") or ""
                rp = action.get("randomSpawnGroupPackKey") or ""
                if (
                    not rg
                    and rp not in grouped_packs
                    and action.get("actionType", ACTION_TYPE_SPAWN) == ACTION_TYPE_SPAWN
                    and action.get("key") in SPECIAL_ENEMIES
                    and not _action_disabled_by_hidden(action, hidden_groups)
                ):
                    fixed_special_event_ids.append(coord)
                if rp:
                    by_pack.setdefault(rp, []).append((coord, action))
                if rg:
                    if rg not in by_group:
                        group_order.append(rg)
                        by_group[rg] = []
                    by_group[rg].append((coord, action))

            for group_key in group_order:
                slot_id = f"{wave_index}:{fragment_index}:{group_key}"
                main_rows = by_group[group_key]
                pack_keys = []
                seen_packs = set()
                for _, action in main_rows:
                    rp = action.get("randomSpawnGroupPackKey") or ""
                    if rp and rp not in seen_packs:
                        seen_packs.add(rp)
                        pack_keys.append(rp)

                if pack_keys:
                    all_rows = [
                        row
                        for pack_key in pack_keys
                        for row in by_pack.get(pack_key, ())
                    ]
                else:
                    all_rows = main_rows

                if all(
                    _action_disabled_by_hidden(action, hidden_groups)
                    for _, action in all_rows
                ):
                    continue

                bad_types = sorted(
                    {
                        action.get("actionType", ACTION_TYPE_SPAWN)
                        for _, action in all_rows
                        if action.get("actionType", ACTION_TYPE_SPAWN)
                        not in SUPPORTED_RANDOM_ACTION_TYPES
                    }
                )
                if bad_types:
                    unsupported_groups.append(
                        {
                            "id": slot_id,
                            "action_types": bad_types,
                            "reason": "包含未核实的原版动作类型，保留原版调度",
                        }
                    )
                    continue

                effective = _effective_rows(all_rows, hidden_groups)
                if not effective:
                    continue

                effective_keys = [key for _, _, key in effective]
                if all(key.split("#", 1)[0] in BOX_TYPES for key in effective_keys):
                    continue

                if all(key in SPECIAL_ENEMIES for key in effective_keys):
                    for coord, _, _ in effective:
                        if coord not in seen_special_ids:
                            seen_special_ids.add(coord)
                            special_event_ids.append(coord)
                    continue

                if not include_traps and any(
                    action.get("actionType", ACTION_TYPE_SPAWN)
                    == ACTION_TYPE_ACTIVATE_PREDEFINED
                    for _, action in all_rows
                ):
                    continue

                options = []
                if pack_keys:
                    kind = "pack"
                    for pack_key in pack_keys:
                        pack_rows = by_pack.get(pack_key, [])
                        options.append(
                            {
                                "id": f"pack:{pack_key}",
                                "pack_key": pack_key,
                                "action_ids": [coord for coord, _ in pack_rows],
                                "_actions": [action for _, action in pack_rows],
                            }
                        )
                else:
                    kind = "action"
                    for coord, action in main_rows:
                        if _action_disabled_by_hidden(action, hidden_groups):
                            continue
                        options.append(
                            {
                                "id": coord,
                                "action_ids": [coord],
                                "_actions": [action],
                            }
                        )

                if len(options) <= 1:
                    continue

                for coord, _, key in effective:
                    if key in SPECIAL_ENEMIES:
                        mixed_special_slots[coord] = slot_id

                wave_slots.append(
                    {
                        "id": slot_id,
                        "group_key": group_key,
                        "wave": wave_index,
                        "fragment": fragment_index,
                        "kind": kind,
                        "options": options,
                    }
                )

        # Merge linked pack slots within the same wave that share an identical
        # pack_key set across distinct group_keys (e.g. paired duel spawns).
        pack_groups = {}
        for slot in wave_slots:
            if slot["kind"] == "pack":
                sig = frozenset(opt["pack_key"] for opt in slot["options"])
                pack_groups.setdefault(sig, []).append(slot)

        merged_ids = {}
        emitted = set()
        for slot in wave_slots:
            if slot["id"] in emitted:
                continue
            if slot["kind"] == "pack":
                sig = frozenset(opt["pack_key"] for opt in slot["options"])
                peers = pack_groups.get(sig, ())
                distinct_keys = {p["group_key"] for p in peers}
                if len(peers) > 1 and len(distinct_keys) == len(peers):
                    merged_gk = "+".join(p["group_key"] for p in peers)
                    merged_id = f"{wave_index}:{peers[0]['fragment']}:{merged_gk}"
                    by_pk_per_peer = [
                        {o["pack_key"]: o for o in p["options"]} for p in peers
                    ]
                    merged_options = []
                    for base_opt in peers[0]["options"]:
                        pk = base_opt["pack_key"]
                        action_ids = []
                        merged_actions = []
                        for peer_map in by_pk_per_peer:
                            peer_opt = peer_map[pk]
                            action_ids.extend(peer_opt["action_ids"])
                            merged_actions.extend(peer_opt["_actions"])
                        merged_options.append(
                            {
                                "id": f"pack:{pk}",
                                "pack_key": pk,
                                "action_ids": action_ids,
                                "_actions": merged_actions,
                            }
                        )
                    for peer in peers:
                        emitted.add(peer["id"])
                        merged_ids[peer["id"]] = merged_id
                    slots.append(
                        {
                            "id": merged_id,
                            "group_key": merged_gk,
                            "wave": wave_index,
                            "fragment": peers[0]["fragment"],
                            "kind": "pack",
                            "options": merged_options,
                        }
                    )
                    continue
            emitted.add(slot["id"])
            slots.append(slot)

        if merged_ids:
            for coord, old_slot_id in list(mixed_special_slots.items()):
                if old_slot_id in merged_ids:
                    mixed_special_slots[coord] = merged_ids[old_slot_id]

    return {
        "special_event_ids": special_event_ids,
        "fixed_special_event_ids": fixed_special_event_ids,
        "mixed_special_slots": mixed_special_slots,
        "slots": slots,
        "unsupported_groups": unsupported_groups,
    }


def _summarize_option(
    actions,
    *,
    enemy_names,
    mimic_targets,
    summon_targets,
    device_names,
    geometry,
    predefined_pos,
    hidden_groups,
):
    counts = {}
    order = []
    mimic_list = []
    seen_mimics = set()
    summon_list = []
    seen_summons = set()
    positions = []
    seen_pos = set()
    first_spawn = None
    delays = []
    has_trap = False

    for action in actions:
        if _action_disabled_by_hidden(action, hidden_groups):
            continue
        action_type = action.get("actionType", ACTION_TYPE_SPAWN)
        key = str(action.get("key") or "")
        count = action.get("count", 0)
        delay = action.get("preDelay") or 0
        if isinstance(delay, (int, float)):
            delays.append(round(float(delay), 1))
        pos = _action_position(action, geometry, predefined_pos)
        if pos is not None and pos not in seen_pos:
            seen_pos.add(pos)
            positions.append({"row": pos[0], "col": pos[1]})
        if action_type == ACTION_TYPE_EMPTY or not key or count <= 0:
            continue
        if action_type == ACTION_TYPE_ACTIVATE_PREDEFINED:
            has_trap = True
        mimic = mimic_targets.get(key)
        if mimic and mimic not in seen_mimics:
            seen_mimics.add(mimic)
            mimic_list.append(mimic)
        summon = summon_targets.get(key)
        if summon and summon not in seen_summons:
            seen_summons.add(summon)
            summon_list.append(summon)
        name = _display_name(key, enemy_names, device_names)
        if first_spawn is None and pos is not None:
            first_spawn = (name, pos)
        if name not in counts:
            order.append(name)
            counts[name] = 0
        counts[name] += count

    if not order:
        base_label = "不刷新"
    else:
        parts = [
            f"{name} ×{counts[name]}"
            if counts[name] > 1 or not has_trap
            else f"装置：{name}"
            for name in order[:4]
        ]
        if len(order) > 4:
            parts.append(f"等 {len(order)} 种")
        base_label = "、".join(parts)
        if has_trap and positions:
            base_label = f"{base_label} ({positions[0]['row']},{positions[0]['col']})"

    return {
        "base_label": base_label,
        "enemies": [{"name": name, "count": counts[name]} for name in order],
        "mimic_targets": mimic_list,
        "summon_targets": summon_list,
        "first_spawn": first_spawn,
        "positions": positions,
        "delay": min(delays) if delays else 0.0,
        "has_trap": has_trap,
    }


def _disambiguate_option_labels(options, map_height):
    by_base = {}
    for opt in options:
        by_base.setdefault(opt["base_label"], []).append(opt)

    for opt in options:
        label = opt["base_label"]
        siblings = by_base[label]
        if len(siblings) > 1:
            first_spawns = [s.get("first_spawn") for s in siblings]
            use_first_spawn = (
                len(opt.get("enemies") or ()) > 1
                and all(fs is not None for fs in first_spawns)
                and len(set(first_spawns)) > 1
            )
            if use_first_spawn:
                first_name, first_pos = opt["first_spawn"]
                label = (
                    f"{label} · {first_name}起点 "
                    f"{_format_position(first_pos, map_height)}"
                )
            elif opt["positions"]:
                pos_text = "/".join(
                    _format_position((p["row"], p["col"]), map_height)
                    for p in opt["positions"][:2]
                )
                label = f"{label} · {pos_text}"
            else:
                label = f"{label} ({opt['id']})"
        opt["label"] = label

    by_label = {}
    for opt in options:
        by_label.setdefault(opt["label"], []).append(opt)

    for label, group in by_label.items():
        if len(group) <= 1:
            continue
        mimic_tags = ["/".join((opt.get("mimic_targets") or ())[:2]) for opt in group]
        if all(mimic_tags) and len(set(mimic_tags)) == len(group):
            for opt, tag in zip(group, mimic_tags):
                opt["label"] = f"{label}（模仿：{tag}）"
            continue
        summon_tags = ["/".join((opt.get("summon_targets") or ())[:2]) for opt in group]
        if all(summon_tags) and len(set(summon_tags)) == len(group):
            for opt, tag in zip(group, summon_tags):
                opt["label"] = f"{label}（关联：{tag}）"
            continue
        for opt in group:
            suffix = opt.get("pack_key") or opt["id"]
            opt["label"] = f"{label}（{suffix}）"

    for opt in options:
        opt.pop("base_label", None)
        opt.pop("mimic_targets", None)
        opt.pop("summon_targets", None)
        opt.pop("first_spawn", None)


def format_spawn_slots(analysis, details):
    """Build user-facing display labels for structured random spawn slots."""
    raw_slots = (analysis or {}).get("slots") or []
    if not raw_slots:
        return []

    geometry = (details or {}).get("geometry") or {}
    hidden_groups = (details or {}).get("hidden_groups") or {}
    enemy_names = {
        row["id"]: row.get("name") or row["id"]
        for row in (details or {}).get("enemies") or ()
        if isinstance(row, dict) and row.get("id")
    }
    mimic_targets = {
        row["id"]: row["mimic_target_name"]
        for row in (details or {}).get("enemies") or ()
        if isinstance(row, dict)
        and row.get("id")
        and isinstance(row.get("mimic_target_name"), str)
        and row["mimic_target_name"]
    }
    summon_targets = {
        row["id"]: row["summon_target_name"]
        for row in (details or {}).get("enemies") or ()
        if isinstance(row, dict)
        and row.get("id")
        and isinstance(row.get("summon_target_name"), str)
        and row["summon_target_name"]
    }
    device_names = {}
    for row in (details or {}).get("devices") or ():
        if isinstance(row, dict) and row.get("id"):
            name = row.get("name") or row["id"]
            device_names[row["id"]] = name
            if row.get("alias"):
                device_names[row["alias"]] = name

    map_height = _map_height(geometry)
    predefined_pos = _predefined_positions(geometry)

    formatted_slots = []
    for raw_slot in raw_slots:
        options = []
        for raw_opt in raw_slot["options"]:
            meta = _summarize_option(
                raw_opt["_actions"],
                enemy_names=enemy_names,
                mimic_targets=mimic_targets,
                summon_targets=summon_targets,
                device_names=device_names,
                geometry=geometry,
                predefined_pos=predefined_pos,
                hidden_groups=hidden_groups,
            )
            opt = {
                "id": raw_opt["id"],
                "action_ids": list(raw_opt["action_ids"]),
                **meta,
            }
            if "pack_key" in raw_opt:
                opt["pack_key"] = raw_opt["pack_key"]
            options.append(opt)

        _disambiguate_option_labels(options, map_height)
        min_delay = min(opt["delay"] for opt in options)
        delay_text = f"+{min_delay:g}s" if min_delay > 0 else ""
        has_trap = any(opt.get("has_trap") for opt in options)
        slot_positions = []
        seen_slot_pos = set()
        for opt in options:
            for pos in opt.get("positions") or ():
                key_pos = (pos["row"], pos["col"])
                if key_pos not in seen_slot_pos:
                    seen_slot_pos.add(key_pos)
                    slot_positions.append(pos)
            opt.pop("delay", None)
            opt.pop("has_trap", None)
        formatted_slots.append(
            {
                "id": raw_slot["id"],
                "group_key": raw_slot["group_key"],
                "wave": raw_slot["wave"],
                "fragment": raw_slot["fragment"],
                "kind": raw_slot["kind"],
                "label": "",
                "positions": slot_positions,
                "_delay_text": delay_text,
                "_has_trap": has_trap,
                "options": options,
            }
        )

    wave_totals = {}
    pair_totals = {}
    for slot in formatted_slots:
        wave_totals[slot["wave"]] = wave_totals.get(slot["wave"], 0) + 1
        pair = (slot["wave"], slot["group_key"])
        pair_totals[pair] = pair_totals.get(pair, 0) + 1

    wave_seen = {}
    pair_seen = {}
    for slot in formatted_slots:
        wave = slot["wave"]
        pair = (wave, slot["group_key"])
        delay_text = slot.pop("_delay_text")
        has_trap = slot.pop("_has_trap")
        kind_text = "装置" if has_trap else "出怪"
        delay_part = f"（片段内 {delay_text}）" if delay_text else ""
        if pair_totals[pair] > 1:
            seq = pair_seen.get(pair, 0) + 1
            pair_seen[pair] = seq
            slot["label"] = f"第 {wave + 1} 波 · 第 {seq} 段{delay_part}随机{kind_text}"
        elif wave_totals[wave] > 1:
            w_seq = wave_seen.get(wave, 0) + 1
            wave_seen[wave] = w_seq
            slot["label"] = (
                f"第 {wave + 1} 波 · 第 {w_seq} 组{delay_part}随机{kind_text}"
            )
        else:
            prefix = f"片段内 {delay_text} " if delay_text else ""
            slot["label"] = f"第 {wave + 1} 波 · {prefix}随机{kind_text}"

    return formatted_slots


def random_spawn_groups(details, *, include_traps=True):
    """Build selectable per-fragment random spawn slots from full stage details."""
    analysis = analyze_stage_spawns(details, include_traps=include_traps)
    return format_spawn_slots(analysis, details)


def has_wave_actions(details):
    """Return True when details carries populated original wave fragments."""
    if not isinstance(details, dict):
        return False
    waves = details.get("waves")
    return isinstance(waves, list) and any(
        isinstance(wave, dict) and wave.get("fragments") for wave in waves
    )


def spawn_analysis_from_details(details):
    """Obtain unified spawn ownership from full waves or cached stage summary."""
    if has_wave_actions(details):
        return analyze_stage_spawns(details)
    if not isinstance(details, dict):
        return analyze_stage_spawns(None)
    mixed_special_slots = dict(details.get("mixed_special_slots") or {})
    special_ids = []
    fixed_ids = list(details.get("fixed_special_event_ids") or ())
    for event in details.get("events") or ():
        if not isinstance(event, dict) or not event.get("special"):
            continue
        event_id = event.get("id")
        if not event_id or event_id in mixed_special_slots:
            continue
        if event.get("special_selectable", True):
            special_ids.append(event_id)
        elif event_id not in fixed_ids:
            fixed_ids.append(event_id)
    raw_slots = details.get("random_spawn_groups") or ()
    return {
        "special_event_ids": special_ids,
        "fixed_special_event_ids": fixed_ids,
        "mixed_special_slots": mixed_special_slots,
        "slots": list(raw_slots),
        "unsupported_groups": list(details.get("unsupported_random_groups") or ()),
    }


def compile_spawn_actions(
    analysis,
    *,
    special_events,
    random_selections,
    special_path="roguelike.entry.special_enemies",
    random_path="roguelike.entry.random_spawns",
):
    """Validate and compile special_enemies + random_spawns into flat action sets."""
    special_pool = list((analysis or {}).get("special_event_ids") or ())
    special_pool_set = set(special_pool)
    fixed_special_set = set((analysis or {}).get("fixed_special_event_ids") or ())
    mixed_map = (analysis or {}).get("mixed_special_slots") or {}
    slots = {slot["id"]: slot for slot in (analysis or {}).get("slots") or ()}

    seen_special = set()
    for event_id in special_events or ():
        if type(event_id) is not str:
            raise ConfigurationError(
                "特殊敌人选择不属于当前关卡的原版出场动作", path=special_path
            )
        if event_id in seen_special:
            raise ConfigurationError("特殊敌人出场动作重复", path=special_path)
        if event_id in mixed_map:
            slot_id = mixed_map[event_id]
            raise ConfigurationError(
                f"特殊敌人动作 {event_id} 属于混合随机组，请在 random_spawns 的槽位 {slot_id} 中选择",
                path=special_path,
            )
        if event_id not in special_pool_set and event_id not in fixed_special_set:
            raise ConfigurationError(
                "特殊敌人选择不属于当前关卡的可选独立特殊敌人动作",
                path=special_path,
            )
        seen_special.add(event_id)

    enable_actions = set()
    disable_actions = set()

    for coord in special_pool:
        if coord in seen_special:
            enable_actions.add(coord)
        else:
            disable_actions.add(coord)

    for slot_id, option_id in (random_selections or {}).items():
        if type(slot_id) is not str or slot_id not in slots:
            available = ", ".join(slots) if slots else "无"
            raise ConfigurationError(
                f"随机出怪槽位 {slot_id} 不属于当前关卡（可用槽位：{available}）",
                path=random_path,
            )
        slot = slots[slot_id]
        options = {opt["id"]: opt for opt in slot["options"]}
        if type(option_id) is not str or option_id not in options:
            available = ", ".join(
                f"{o['id']}({o['label']})" if o.get("label") else o["id"]
                for o in slot["options"]
            )
            raise ConfigurationError(
                f"随机出怪槽位 {slot_id} 不存在分支 {option_id}（可选：{available}）",
                path=random_path,
            )
        for opt in slot["options"]:
            target = enable_actions if opt["id"] == option_id else disable_actions
            target.update(opt["action_ids"])

    if enable_actions & disable_actions:
        raise ConfigurationError(
            "随机出怪与特殊敌人配置存在互相冲突的波次动作坐标", path=random_path
        )

    return sorted(enable_actions), sorted(disable_actions)
