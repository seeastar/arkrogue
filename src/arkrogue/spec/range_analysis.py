"""Static tile coverage. Coordinates are (row, column) from the bottom left."""

from .operator_query import operator_detail, resolve_operator
from .tactical import mechanism

DIRECTIONS = ("up", "right", "down", "left")


def rotate_offset(row, col, base_dir, target_dir):
    turns = (DIRECTIONS.index(target_dir) - base_dir) % 4
    for _ in range(turns):
        row, col = -col, row
    return row, col


def _point(item):
    return item["row"], item["col"]


def resolve_operator_ranges(
    catalog,
    op,
    *,
    ranges,
    operators=(),
    module=None,
    override_range_id=None,
    extra_relative_tiles=(),
):
    name, sep, index = op.partition(":")
    key, template = resolve_operator(catalog, name)
    matches = [
        o
        for o in operators
        if o["id"] == key and (not template or o["template_id"] == template)
    ]
    if len(matches) > 1:
        raise ValueError("编队中存在多个匹配的干员，请指定唯一模板")
    selected = matches[0] if matches else None
    identifier = (selected or {}).get("template_id") or name
    detail = operator_detail(
        catalog, identifier, ranges=ranges, module=module, selected=selected
    )
    skills = detail["skills"]
    if sep:
        idx = int(index)
    elif selected:
        idx = next(
            (s["index"] for s in skills if s["id"] == selected["skill_id"]), None
        )
    else:
        idx = 1 if skills else None
    skill = {}
    if idx is not None:
        if not 1 <= idx <= len(skills) or not skills[idx - 1]["unlocked"]:
            raise ValueError("所选技能不存在或未解锁")
        skill = skills[idx - 1]
    normal = override_range_id or detail["range_id"]
    active = override_range_id or skill.get("range_id") or normal
    for rid in (normal, active):
        if rid not in ranges:
            raise ValueError(f"缺少匹配版本的范围模板 {rid}，无法判断覆盖")
    return {
        "id": detail["id"],
        "position": detail["position"],
        "module": detail["module"],
        "skill_index": idx,
        "range_id": normal,
        "skill_range_id": active,
        "range_source": "override" if override_range_id else detail["range_source"],
        "dynamic_range_warnings": detail["dynamic_range_warnings"]
        + skill.get("dynamic_range_warnings", []),
        "extra_relative_tiles": extra_relative_tiles,
        "templates": {"normal": ranges[normal], "skill": ranges[active]},
    }


def _line(start, end):
    # Compare the next horizontal and vertical grid boundary crossing times.
    r, c = start
    dr, dc = end[0] - r, end[1] - c
    nr, nc = abs(dr), abs(dc)
    i = j = 0
    while i < nr or j < nc:
        diff = (2 * i + 1) * nc - (2 * j + 1) * nr
        if diff <= 0:
            r += 1 if dr > 0 else -1
            i += 1
        if diff >= 0:
            c += 1 if dc > 0 else -1
            j += 1
        yield r, c


def _route_cells(route):
    previous = None
    cells = set()
    for node in route["nodes"]:
        if node["kind"] in ("DISAPPEAR", "APPEAR_AT_POS", "UNKNOWN"):
            previous = None
        if "row" in node:
            current = _point(node)
            cells.add(current)
            if previous is not None:
                cells.update(_line(previous, current))
            previous = current
    return cells


def _legal(tile, position):
    build = tile["buildable_type"]
    return (
        not tile["deployment_forbidden"]
        and build in ("MELEE", "RANGED", "ALL")
        and position in ("MELEE", "RANGED", "ALL")
        and (position == build or "ALL" in (position, build))
    )


def _coverage(origin, direction, profile, board):
    result = {}
    for mode, template in profile["templates"].items():
        offsets = {
            rotate_offset(*_point(g), template["direction"], direction)
            for g in template["grids"]
        }
        offsets.update(
            rotate_offset(r, c, 1, direction)
            for r, c in profile["extra_relative_tiles"]
        )
        result[mode] = {(origin[0] + r, origin[1] + c) for r, c in offsets} & board
    return result


def _metadata(profile):
    return {k: v for k, v in profile.items() if k != "templates"}


def _routes(brief):
    return {(r["extra"], r["route_index"]): _route_cells(r) for r in brief["routes"]}


def check_placement(brief, profile, *, row, col, direction):
    board = {_point(t): t for t in brief["map"]["tiles"]}
    origin = row, col
    if origin not in board or not _legal(board[origin], profile["position"]):
        raise ValueError("该格无法部署所选干员")
    areas = _coverage(origin, direction, profile, board.keys())
    hits = []
    for d in brief["devices"]:
        flags = {mode: _point(d) in area for mode, area in areas.items()}
        if any(flags.values()):
            hits.append(
                {
                    **{
                        k: d[k] for k in ("name", "id", "alias", "row", "col", "hidden")
                    },
                    "mechanism": mechanism(d),
                    **flags,
                }
            )
    routes = []
    for (extra, index), cells in _routes(brief).items():
        counts = {mode: len(cells & area) for mode, area in areas.items()}
        if any(counts.values()):
            routes.append({"extra": extra, "route_index": index, **counts})
    return {
        **_metadata(profile),
        "row": row,
        "col": col,
        "dir": direction,
        "hit_devices": hits,
        "covered_routes": routes,
        **{mode + "_tiles": sorted(area) for mode, area in areas.items()},
    }


def find_placements(
    brief,
    profile,
    *,
    cover=(),
    avoid=(),
    avoid_device=(),
    cover_route=(),
    scope="both",
    limit=20,
):
    if limit < 0 or scope not in ("normal", "skill", "both"):
        raise ValueError("站位筛选范围或数量上限无效")
    board = {_point(t): t for t in brief["map"]["tiles"]}
    forbidden = set(avoid)
    for value in avoid_device:
        targets = {
            _point(d)
            for d in brief["devices"]
            if value in (d["id"], d["name"], d["alias"], d.get("source_alias"))
        }
        if not targets:
            raise ValueError(f"未找到要避让的装置 {value}")
        forbidden.update(targets)
    if (set(cover) | forbidden) - board.keys():
        raise ValueError("目标或禁区超出地图边界")
    routes = _routes(brief)
    required = {(False, i) for i in cover_route}
    if not required <= routes.keys():
        raise ValueError("未找到指定普通路线")
    scoring = set().union(*(routes[k] for k in required or routes))
    results = []
    for origin, tile in board.items():
        if not _legal(tile, profile["position"]):
            continue
        for direction in DIRECTIONS:
            areas = _coverage(origin, direction, profile, board.keys())
            active = list(areas.values()) if scope == "both" else [areas[scope]]
            if any(
                forbidden & area
                or not set(cover) <= area
                or any(not area & routes[k] for k in required)
                for area in active
            ):
                continue
            score = min(len(area & scoring) for area in active)
            results.append(
                {
                    "row": origin[0],
                    "col": origin[1],
                    "dir": direction,
                    "covered_route_tiles": score,
                }
            )
    results.sort(key=lambda r: -r["covered_route_tiles"])
    return {
        **_metadata(profile),
        "scope": scope,
        "total": len(results),
        "placements": results[:limit],
    }
