"""Compact, deterministic views of the offline briefing."""

from collections import defaultdict


def mechanism(device):
    texts = [device.get("description")]
    for field in ("talents", "skills"):
        texts.extend(row.get("description") for row in device.get(field, []))
    return "；".join(dict.fromkeys(t for t in texts if t))


def tactical_summary(map_data, devices, waves, timeline, panels, route_count):
    special = []
    for d in devices:
        text = mechanism(d)
        if text or d.get("talents") or d["field"] == "box_layout":
            special.append(
                {
                    **{
                        k: d.get(k)
                        for k in (
                            "id",
                            "alias",
                            "name",
                            "row",
                            "col",
                            "hidden",
                            "base_stats",
                        )
                    },
                    "mechanism": text,
                }
            )
    cells = defaultdict(list)
    for tile in map_data["tiles"]:
        key = tile["tile_key"]
        if key not in {
            "tile_road",
            "tile_floor",
            "tile_wall",
            "tile_forbidden",
            "tile_empty",
        }:
            cells[key].append([tile["row"], tile["col"]])
    tiles = [
        {
            "tile_key": key,
            **map_data["tile_definitions"].get(key, {}),
            "coordinates": coords,
        }
        for key, coords in cells.items()
    ]
    rules = {
        "high_defense": lambda e: (e.get("def") or 0) >= 1000,
        "high_resistance": lambda e: (e.get("magic_resistance") or 0) >= 50,
        "boss": lambda e: e.get("is_boss"),
        "multi_phase": lambda e: (e.get("mode_count") or 0) > 1,
        "flying": lambda e: e.get("motion_mode") == "FLY",
        "ranged": lambda e: e.get("attack_type_name") in ("ranged", "all"),
        "abilities": lambda e: e.get("abilities"),
    }
    counts = [
        sum(
            a["count"]
            for f in w["fragments"]
            for a in f["actions"]
            if a["enemy_id"] and a["managed"] and not a["random"] and a["count"] > 0
        )
        for w in waves
    ]
    return {
        "special_devices": special,
        "special_tiles": tiles,
        "enemy_highlights": {
            k: [e["id"] for e in panels["enemies"] if match(e)]
            for k, match in rules.items()
        },
        "wave_overview": {
            "wave_counts": counts,
            "total_spawns": len(timeline["spawns"]),
            "route_count": route_count,
            "peak": timeline["peak"],
        },
    }


def _short(value, size):
    text = " ".join((value or "").split())
    return text if len(text) <= size else text[:size] + "…"


def format_summary(brief):
    for compact in (False, True):
        lines = _summary_lines(brief, compact)
        text = "\n".join(line.rstrip() for line in lines)
        if len(text.encode()) <= 3072:
            return text
    # Retain the map, wave timing and warnings even on exceptionally large maps.
    note = "部分条目已省略，按需查询 tactical_summary 和 panels。"
    remaining = 3072 - len(note.encode()) - 1
    keep = set()
    first = True
    for i, line in enumerate(lines):
        if not line.startswith("- ") or first:
            keep.add(i)
            remaining -= len(line.encode()) + 1
        first = line.startswith("## ")
    for i, line in enumerate(lines):
        size = len(line.encode()) + 1
        if i not in keep and size <= remaining:
            keep.add(i)
            remaining -= size
    body = "\n".join(lines[i] for i in sorted(keep))
    return (
        body.encode()[: 3072 - len(note.encode()) - 1].decode(errors="ignore")
        + "\n"
        + note
    )


def _summary_lines(brief, compact):
    data = brief["tactical_summary"]
    board = brief["map"]
    panels = brief["panels"]
    lines = [
        f"# {brief['stage'].get('name', '')} {brief['stage']['id']} · 左下角 (0,0)，行向上，列向右",
        "~~~",
        "  " + "".join(str(i % 10) for i in range(board["width"])),
    ]
    lines.extend(
        f"{board['height'] - 1 - i:2}{line}" for i, line in enumerate(board["ascii"])
    )
    lines.append("~~~")
    if economy := brief.get("economy"):
        values = economy["effective"]

        def show(key):
            value = values.get(key)
            return f"{value:g}" if value is not None else "?"

        rate = values.get("cost_per_second")
        recovery = (
            f"{rate:.2f}/秒（{show('cost_increase_time')}秒/费）"
            if rate is not None
            else "未知"
        )
        changed = any(values[k] != v for k, v in economy["base"].items())
        life = economy.get("entry_life") or {}
        entry = (
            f" · 入场 {life['hp']}/{life['max_hp']}"
            if life.get("hp") is not None and life.get("max_hp") is not None
            else ""
        )
        lines.append(
            f"费用 初始 {show('initial_cost')} / 上限 {show('max_cost')} / 自然回费 {recovery} · 部署上限 {show('character_limit')} · 关卡生命 {show('max_life_point')}{entry}"
            + ("（含入场修正）" if changed else "")
        )
    lines.append("## 装置与地形")
    grouped = defaultdict(list)
    for d in data["special_devices"]:
        stats = d.get("base_stats") or {}
        group = (
            d["id"],
            d["name"],
            d["hidden"],
            stats.get("hp"),
            stats.get("def"),
            d["mechanism"],
        )
        grouped[group].append(f"({d['row']},{d['col']})")
    for (_, name, hidden, hp, defense, text), positions in grouped.items():
        label = "（隐藏）" if hidden else ""
        lines.append(
            f"- {name}{label} {' '.join(positions)} 基础生命 {hp if hp is not None else '?'} 防御 {defense if defense is not None else '?'} {_short(text, 50 if compact else 80)}"
        )
    for t in data["special_tiles"]:
        coords = " ".join(f"({r},{c})" for r, c in t["coordinates"])
        lines.append(
            f"- {t.get('name') or t['tile_key']} {_short(coords, 50) if compact else coords} {_short(t.get('description'), 24 if compact else 50)}"
        )
    lines.append("## 敌人 · 生命/攻击/防御/法抗（估算）")

    def priority(e):
        return (
            bool(e.get("is_boss")),
            e.get("class_type") == 1,
            bool(e.get("abilities")),
        )

    for e in sorted(panels["enemies"], key=priority, reverse=True):
        tags = []
        if e.get("class_type") in (1, 2):
            tags.append("首领" if e.get("is_boss") else "精英")
        if e.get("motion_mode") == "FLY":
            tags.append("飞行")
        if e.get("attack_type_name") in ("ranged", "all"):
            tags.append("远程")
        if (e.get("mode_count") or 0) > 1:
            tags.append(f"{e['mode_count']}阶段")
        if (e.get("condition") or "").startswith("条件"):
            tags.append("条件")
        stats = "/".join(
            str(round(e[k], 2)).removesuffix(".0") if e.get(k) is not None else "?"
            for k in ("hp", "atk", "def", "magic_resistance")
        )
        lines.append(
            f"- {e.get('name') or e['id']} {stats} {' '.join(tags)} {_short('；'.join(e.get('abilities') or []), 9 if compact else 23)}"
        )
    wave = data["wave_overview"]
    peak = wave["peak"]
    lines.append(
        f"## 确定出怪 {wave['total_spawns']}，分波 {wave['wave_counts']}，路线 {wave['route_count']}，估算并发峰值 {peak['count']}（首次 {round(peak['seconds'][0], 1) if peak['seconds'] else '?'} 秒）"
    )
    for op in panels.get("operators", []):
        skill = op.get("skill") or {}
        if compact:
            lines.append(
                f"- {op['name']} {skill.get('name', '')} {_short(skill.get('description') or op.get('trait_description'), 10)}"
            )
            continue
        lines.append(
            f"- {op['name']} {_short(op.get('trait_description'), 18)} {skill.get('name', '')} {_short(skill.get('description'), 30)}"
        )
    skipped = panels.get("unmodeled_effects")
    if skipped:
        effects = ", ".join(dict.fromkeys(x["key"] for x in skipped))
        lines.append(
            "未计入估算的效果 " + (_short(effects, 180) if compact else effects)
        )
    return lines
