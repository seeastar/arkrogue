"""Build an offline briefing from full stage declarations and a frozen battle."""

from collections import Counter
from math import hypot

from .brief_panels import build_economy
from .descriptions import render_description
from .operator_attributes import _interpolate
from .briefing_groups import already_enabled_groups
from .random_spawns import ACTION_TYPE_SPAWN

_BUILDABLE = {0: "NONE", 1: "MELEE", 2: "RANGED", 3: "ALL"}
# Same checkpoint types as the Player's battle inspection view.
_CHECKPOINT = {0: "MOVE", 1: "WAIT_FOR_SECONDS", 5: "DISAPPEAR", 6: "APPEAR_AT_POS"}


def _map(details):
    geometry = details["geometry"]
    data = geometry["mapData"]
    matrix = data["map"]
    forbidden = {
        (p["row"], p["col"]) for p in geometry.get("tilesDisallowToLocate") or ()
    }
    cells = []
    # The original matrix is drawn from top to bottom. Deployment rows start at the bottom.
    for row, line in enumerate(reversed(matrix)):
        for col, index in enumerate(line):
            tile = data["tiles"][index]
            build = _BUILDABLE.get(tile.get("buildableType"), "UNKNOWN")
            cells.append(
                {
                    "row": row,
                    "col": col,
                    "tile_key": tile["tileKey"],
                    "height_type": tile.get("heightType"),
                    "buildable_type": build,
                    "deployment_forbidden": (row, col) in forbidden or build == "NONE",
                    "passable_mask": tile.get("passableMask"),
                    "blackboard": tile.get("blackboard") or [],
                    "effects": tile.get("effects") or [],
                }
            )
    return {
        "width": len(matrix[0]),
        "height": len(matrix),
        "ascii": details["map_preview"]["grid"],
        "origin": "bottom_left",
        "tiles": cells,
        "tile_definitions": details.get("tile_definitions", {}),
        "effects": data.get("effects") or [],
    }


def _mechanics(data):
    if not data:
        return {}
    frames = data.get("frames") or []
    level = data.get("level") or (frames[-1]["level"] if frames else None)
    stats = {}
    for field, key in (
        ("maxHp", "hp"),
        ("atk", "atk"),
        ("def", "def"),
        ("magicResistance", "magic_resistance"),
        ("blockCnt", "block_cnt"),
        ("attackSpeed", "attack_speed"),
    ):
        stats[key] = (
            _interpolate(frames, level, field)
            if frames and all(f["data"].get(field) is not None for f in frames)
            else None
        )

    def rendered(item):
        return render_description(item.get("description"), item.get("blackboard"))[
            "text"
        ]

    return {
        "description": rendered(data),
        "level": level,
        "base_stats": stats,
        "talents": [
            {
                "name": t.get("name"),
                "description": rendered(t),
                "blackboard": t.get("blackboard") or [],
            }
            for t in data["talents"]
        ],
        "skills": [{**s, "description": rendered(s)} for s in data["skills"]],
        "tag_list": data.get("tag_list") or [],
        "position": data.get("position"),
        "profession": data.get("profession"),
    }


def _devices(details, difficulty, layout):
    geometry = details["geometry"]
    names = {d["id"]: d["name"] for d in details["devices"]}
    mechanics = {
        (d.get("field"), d.get("alias"), d["id"]): _mechanics(d.get("mechanics"))
        for d in details["devices"]
    }
    replaced = set(layout.get("replace_types", []))
    devices, cards, removed = [], [], set()
    for field in ("predefines", "hardPredefines"):
        source = geometry.get(field) or {}
        for token in source.get("tokenInsts") or ():
            key = token["inst"]["characterKey"]
            if key in replaced:
                removed.add(token["alias"])
                continue
            if field == "hardPredefines" and difficulty != 2:
                continue
            devices.append(
                {
                    "id": key,
                    "name": names.get(key, key),
                    **mechanics.get((field, token["alias"], key), {}),
                    "field": field,
                    "alias": token["alias"],
                    **token["position"],
                    "hidden": token["hidden"],
                    "direction": token.get("direction"),
                    "blackboard": token.get("overrideSkillBlackboard") or [],
                }
            )
        if field == "predefines" or difficulty == 2:
            for kind in ("tokenCards", "characterCards"):
                for card in source.get(kind) or ():
                    cards.append(
                        {
                            "field": field,
                            "kind": kind,
                            "id": card["inst"]["characterKey"],
                            "initial_count": card.get("initialCnt"),
                            "hidden": card.get("hidden"),
                            "alias": card.get("alias"),
                            "blackboard": card.get("overrideSkillBlackboard") or [],
                        }
                    )
    # ConfigureBoxes replaces every original candidate and rewrites the branch key.
    for index, box in enumerate(layout.get("boxes", [])):
        key = box["type"]
        alias = f"ark_player_box_{index}"
        source = geometry.get(box["source_field"]) or {}
        template = next(
            (
                t
                for t in source.get("tokenInsts") or ()
                if t["alias"] == box["source_alias"]
                and t["inst"]["characterKey"] == key
            ),
            None,
        )
        board = (
            None
            if template is None
            else [
                {**pair, "valueStr": alias}
                if pair["key"] == "branch_id" and box.get("branch_id")
                else pair
                for pair in template.get("overrideSkillBlackboard") or ()
            ]
        )
        devices.append(
            {
                "id": key,
                "name": names.get(key, key),
                **mechanics.get((box["source_field"], box["source_alias"], key), {}),
                "field": "box_layout",
                "alias": alias,
                "row": box["row"],
                "col": box["col"],
                "hidden": False,
                "source_alias": box["source_alias"],
                "blackboard": board,
            }
        )
    return devices, cards, removed


def _route(route, index, extra):
    nodes = [{"kind": "START", **route["startPosition"]}]
    for point in route.get("checkpoints") or ():
        code = point["type"]
        node = {
            "kind": _CHECKPOINT.get(code, "UNKNOWN"),
            "type": code,
            "time": point["time"],
        }
        if code in (0, 6):
            node.update(point["position"])
        nodes.append(node)
    nodes.append({"kind": "END", **route["endPosition"]})
    return {
        "route_index": index,
        "extra": extra,
        "motion_mode": route.get("motionMode"),
        "nodes": nodes,
    }


def _arrival_times(route, speed, start):
    """Interpolate between declared nodes only. Stop at unmodelled wait conditions."""
    if not route or not speed or speed <= 0:
        return None
    position = route["nodes"][0]
    times = [round(start, 3)]
    for node in route["nodes"][1:]:
        kind = node["kind"]
        if kind in ("MOVE", "END"):
            start += (
                hypot(node["row"] - position["row"], node["col"] - position["col"])
                / speed
            )
            position = node
        elif kind == "WAIT_FOR_SECONDS":
            start += node["time"]
        elif kind == "APPEAR_AT_POS":
            position = node
        elif kind != "DISAPPEAR":
            return None
        times.append(round(start, 3))
    return times


def _peak(changes):
    active = peak = 0
    moments = []
    for second, change in sorted(changes.items()):
        active += change
        if active > peak:
            peak = active
            moments = [second]
        elif active == peak and change > 0:
            moments.append(second)
    return {"count": peak, "seconds": moments}


def _actions(details, entry, groups, removed):
    selection = entry.get("random_spawns") or {}
    disabled = set(selection.get("disable_actions", []))
    enabled = set(selection.get("enable_actions", []))
    for wi, wave in enumerate(details["waves"]):
        fragments = []
        for fi, fragment in enumerate(wave.get("fragments") or ()):
            actions = []
            for ai, action in enumerate(fragment.get("actions") or ()):
                coord = f"{wi}:{fi}:{ai}"
                if coord in disabled or action.get("key") in removed:
                    continue
                if any(
                    row.get("hiddenGroup") and row["hiddenGroup"] not in groups
                    for row in (wave, fragment, action)
                ):
                    continue
                spawn = action["actionType"] == ACTION_TYPE_SPAWN
                random = coord not in enabled and bool(
                    action.get("randomSpawnGroupKey")
                    or action.get("randomSpawnGroupPackKey")
                )
                actions.append(
                    {
                        "id": coord,
                        "action_type": action["actionType"],
                        "key": action.get("key"),
                        "enemy_id": action.get("key") if spawn else None,
                        "count": action["count"],
                        "pre_delay": action["preDelay"],
                        "interval": action["interval"],
                        "route_index": action.get("routeIndex"),
                        "extra": bool(action.get("useExtraRoute")),
                        "random": random,
                        "random_group": action.get("randomSpawnGroupKey"),
                        "random_pack": action.get("randomSpawnGroupPackKey"),
                        "managed": action.get("managedByScheduler"),
                        "block_fragment": action.get("blockFragment"),
                        "dont_block_wave": action.get("dontBlockWave"),
                    }
                )
            fragments.append(
                {"fragment": fi, "pre_delay": fragment["preDelay"], "actions": actions}
            )
        yield {
            "wave": wi,
            "pre_delay": wave["preDelay"],
            "post_delay": wave["postDelay"],
            "max_wait": wave.get("maxTimeWaitingForNextWave"),
            "fragments": fragments,
        }


def _timeline(waves, routes, enemies):
    speed = {row["id"]: row.get("move_speed") for row in enemies}
    changes = Counter()
    spawns = []
    clock = 0
    for wave in waves:
        clock += wave["pre_delay"]
        last_action = last_exit = clock
        for fragment in wave["fragments"]:
            clock += fragment["pre_delay"]
            next_fragment = clock
            for action in fragment["actions"]:
                if action["random"] or not action["managed"] or action["count"] <= 0:
                    continue
                first = clock + action["pre_delay"]
                last = first + (action["count"] - 1) * action["interval"]
                last_action = max(last_action, last)
                if action["block_fragment"]:
                    next_fragment = max(next_fragment, last)
                key = action["enemy_id"]
                if not key:
                    continue
                route = routes.get((action["extra"], action["route_index"]))
                for n in range(action["count"]):
                    start = round(first + n * action["interval"], 3)
                    arrivals = _arrival_times(route, speed.get(key), start)
                    end = arrivals[-1] if arrivals else None
                    if end is not None:
                        changes[start] += 1
                        changes[end] -= 1
                        if not action["dont_block_wave"]:
                            last_exit = max(last_exit, end)
                    spawns.append(
                        {
                            "action_id": action["id"],
                            "enemy_id": key,
                            "ordinal": n,
                            "spawn_seconds": start,
                            "spawn_frame": round(start * 30),
                            "node_seconds": arrivals,
                            "end_seconds": end,
                            "end_frame": round(end * 30) if end is not None else None,
                        }
                    )
            clock = next_fragment
        clock = max(clock, last_action)
        wait = wave["max_wait"]
        if wait is not None and wait >= 0:
            last_exit = min(last_exit, clock + wait)
        clock = max(clock, last_exit) + wave["post_delay"]
    return {
        "estimated": True,
        "assumptions": [
            "每秒按 30 帧估算。只计已确定且由波次调度的动作，按片段阻塞、波末等待上限和延迟推算。",
            "按基础移速直线连接路径节点，忽略寻路、偏移、变速、战斗与动态触发。终点未必是蓝门。",
            "移速、路线或等待条件不明时不估计到达时间，不计入并发峰值或波末等待。",
        ],
        "spawns": sorted(spawns, key=lambda s: s["spawn_seconds"]),
        "peak": _peak(changes),
    }


def build_briefing(battle_input, details, panels, catalog=None):
    """Accept only resolved stage details and already validated input."""
    stage = battle_input["stage"]
    rogue = battle_input.get("roguelike") or {}
    entry = rogue.get("entry") or {}
    difficulty = stage["difficulty"]
    effects = rogue.get("generated_effects") or {}
    groups = already_enabled_groups(
        details,
        difficulty,
        rogue=rogue,
        extra_records=[
            *(effects.get("runes") or []),
            *(effects.get("outer_buffs") or []),
        ],
    )
    devices, cards, removed = _devices(
        details, difficulty, entry.get("box_layout") or {}
    )
    waves = list(_actions(details, entry, groups, removed))
    routes = {
        (extra, i): _route(route, i, extra)
        for extra, field in ((False, "routes"), (True, "extraRoutes"))
        for i, route in enumerate(details["geometry"].get(field) or ())
    }
    from .active_tools import device_sources
    from .tactical import tactical_summary

    map_data = _map(details)
    timeline = _timeline(waves, routes, panels["enemies"])
    return {
        "device_sources": device_sources(battle_input, catalog, details),
        "tactical_summary": tactical_summary(
            map_data, devices, waves, timeline, panels, len(routes)
        ),
        "economy": build_economy(battle_input, details, catalog),
        "schema": "arkrogue-stage-briefing-v1",
        "stage": stage,
        "map": map_data,
        "devices": devices,
        "cards": cards,
        "waves": waves,
        "routes": list(routes.values()),
        "panels": panels,
        "timeline": timeline,
    }
