"""Expand a fixed roster grid, then rank completed Lua sessions."""

from collections import defaultdict
from copy import deepcopy
from itertools import product
import json

from .report_analysis import action_metrics


def encode_params(params):
    if not isinstance(params, dict):
        raise ValueError("Lua 参数必须是 JSON 对象")
    value = json.dumps(
        params, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    if len(value.encode()) > 32768:
        raise ValueError("Lua 参数超过 32 KiB")
    return value


_UNSET = object()


def grid_cases(spec, grid, *, default_script=_UNSET):
    """Keep three-field parameter expansion for callers without script metadata."""
    for candidate, selected, params, script, label in _expand(
        spec, grid, default_script, None
    ):
        if script is _UNSET and label is None:
            yield candidate, selected, params
        elif not script or script is _UNSET:
            raise ValueError("每个候选需要 script 或默认脚本")
        else:
            yield candidate, selected, params, script, label


def _expand(spec, grid, script, label):
    if not isinstance(spec, dict) or not isinstance(spec.get("operators"), list):
        raise ValueError("扫参需要指定编队的单场规格")
    if isinstance(grid, dict) and "seeds" in grid:
        seeds = grid["seeds"]
        if (
            not isinstance(seeds, list)
            or not seeds
            or any(type(s) is not int or not 0 <= s <= 2147483646 for s in seeds)
            or len(set(seeds)) != len(seeds)
        ):
            raise ValueError("seeds 必须是非空、不重复的整数数组，范围 0 至 2147483646")
        dimensions = {k: v for k, v in grid.items() if k != "seeds"}
        for candidate, selected, params, path, name in _expand(
            spec, dimensions, script, label
        ):
            for seed in seeds:
                yield {**candidate, "seed": seed}, selected, params, path, name
        return
    if isinstance(grid, dict) and "cases" in grid:
        cases = grid["cases"]
        if len(grid) != 1 or not isinstance(cases, list) or not cases:
            raise ValueError("cases 必须是单独的非空候选数组")
        for case in cases:
            if not isinstance(case, dict):
                raise ValueError("每个候选必须是对象")
            case = dict(case)
            structured = bool(
                case.keys() & {"script", "label", "params", "operator_overrides"}
            )
            for key in ("script", "label"):
                if key in case and (
                    not isinstance(case[key], str) or not case[key].strip()
                ):
                    raise ValueError(f"{key} 需要非空字符串")
            path = case.pop("script", script)
            name = case.pop("label", label)
            if not structured:
                case = {"params": case}
            if case.keys() - {"params", "operator_overrides"} or not all(
                isinstance(d, dict) for d in case.values()
            ):
                raise ValueError(
                    "候选可指定 script、label、params 和 operator_overrides，后两项必须是对象"
                )
            yield from _expand(
                spec,
                {k: {name: [v] for name, v in d.items()} for k, d in case.items()},
                path,
                name,
            )
        return
    if not isinstance(grid, dict) or grid.keys() - {"params", "operator_overrides"}:
        raise ValueError("网格只允许 params 和 operator_overrides")
    params = grid.get("params", {})
    overrides = grid.get("operator_overrides", {})
    if not isinstance(params, dict) or not isinstance(overrides, dict):
        raise ValueError("网格维度必须是对象")
    dimensions = [*overrides.values(), *params.values()]
    if any(not isinstance(values, list) or not values for values in dimensions):
        raise ValueError("每个扫描维度必须是非空数组")
    roster = [dict(id=op) if isinstance(op, str) else op for op in spec["operators"]]
    if any(
        not isinstance(op, dict) or not isinstance(op.get("id"), str) for op in roster
    ):
        raise ValueError("编队成员需要指定干员名称或编号")
    ids = [op["id"] for op in roster]
    for key, options in overrides.items():
        if ids.count(key) != 1:
            raise ValueError(f"编队内未找到唯一干员 {key}")
        for option in options:
            if not isinstance(option, dict) or option.keys() - {"skill", "module"}:
                raise ValueError("指定干员只允许调整 skill 和 module")
    for values in product(*dimensions):
        selected = dict(zip(overrides, values))
        arguments = dict(zip(params, values[len(overrides) :], strict=True))
        encode_params(arguments)
        candidate = deepcopy(spec)
        candidate["operators"] = [{**op, **selected.get(op["id"], {})} for op in roster]
        yield candidate, selected, arguments, script, label


def ranking_metrics(report):
    losses = report["goal_losses"]
    leaks = [e for e in report["anomalies"] if e.get("category") == "loss_exit"]
    metrics = report.get("progress", {})
    if "peak_actions_10s" not in metrics:
        metrics = action_metrics(report.get("executed_axis", []))
    return {
        **{
            key: metrics[key]
            for key in (
                "operator_action_count",
                "token_action_count",
                "peak_actions_10s",
            )
        },
        "loss_enemies": [{"frame": e["frame"], "id": e.get("id")} for e in leaks[:5]],
        "integrity": report["integrity"]["status"],
        "zero_loss_satisfied": losses["zero_loss_satisfied"],
        "first_loss_frame": min(
            (
                e["frame"]
                for e in losses["events"]
                if e["delta_life"] < 0 or e["delta_temp"] < 0
            ),
            default=None,
        ),
        "permanent_loss_total": losses["permanent_loss_total"],
        "temp_loss_total": losses["temp_loss_total"],
        "operator_deaths": sum(
            e.get("category") == "operator_died" for e in report["anomalies"]
        ),
        "loss_exit_count": len(leaks),
    }


def eligible(row):
    return row.get("integrity") == "complete" and row.get("config_match", True)


def candidate_key(selected, params, *, script_id=None, label=None):
    key = [selected, params]
    if script_id or label:
        key.extend([script_id, label])
    return json.dumps(key, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def aggregate_seed_runs(rows):
    groups = defaultdict(list)
    for row in rows:
        key = row.get("candidate_key") or candidate_key(
            row["operator_overrides"],
            row["params"],
            script_id=row.get("script"),
            label=row.get("label"),
        )
        groups[key].append(row)
    results = []
    for key, runs in groups.items():
        count = len(runs)
        complete = [r for r in runs if eligible(r)]
        wins = [r for r in complete if r["progress"]["outcome"] == "win"]
        zero = sum(r["zero_loss_satisfied"] is True for r in wins)
        measured = [r for r in runs if "error" not in r]
        results.append(
            dict(
                candidate_key=key,
                case=runs[0]["case"],
                script=runs[0].get("script"),
                label=runs[0].get("label"),
                params=runs[0]["params"],
                operator_overrides=runs[0]["operator_overrides"],
                runs=runs,
                seed_count=count,
                complete_rate=len(complete) / count,
                win_rate=len(wins) / count,
                zero_loss_rate=zero / count,
                zero_loss_count=zero,
                worst_permanent_loss=max(
                    (r["permanent_loss_total"] or 0 for r in measured), default=None
                ),
                worst_temp_loss=max(
                    (r["temp_loss_total"] or 0 for r in measured), default=None
                ),
                worst_total_loss=max(
                    (
                        (r["permanent_loss_total"] or 0) + (r["temp_loss_total"] or 0)
                        for r in measured
                    ),
                    default=None,
                ),
                min_first_loss_frame=min(
                    (
                        r["first_loss_frame"]
                        for r in measured
                        if r["first_loss_frame"] is not None
                    ),
                    default=None,
                ),
                operator_deaths=sum(r["operator_deaths"] for r in measured),
                action_count=sum(r["progress"]["action_count"] for r in measured),
            )
        )
    return results


def rank_key(row):
    if "seed_count" in row:
        first = row["min_first_loss_frame"]
        return (
            -row["complete_rate"],
            -row["zero_loss_rate"],
            -row["win_rate"],
            row["worst_total_loss"]
            if row["worst_total_loss"] is not None
            else float("inf"),
            -first if first is not None else -float("inf"),
            row["operator_deaths"],
            row["action_count"],
        )
    if "error" in row:
        return (3,)
    p = row["progress"]
    errors = p["action_error_count"] + p["assertion_failed_count"]
    deaths = row.get("operator_deaths", p["died_unit_count"])
    outcome = p["outcome"]
    verification = row.get("verification") or {}
    verified = (
        verification.get("passed", 0) > 0
        and verification["passed"] == verification["total"]
    )
    if outcome == "win":
        quality = (
            row.get("zero_loss_satisfied") is not True,
            not verified,
            bool(deaths),
            bool(errors),
            deaths,
            errors,
        )
    else:
        first = row.get("first_loss_frame")
        total = sum(
            row.get(key) or 0 for key in ("permanent_loss_total", "temp_loss_total")
        )
        quality = (
            -(first if first is not None else p["duration_frames"]),
            total,
            row.get("loss_exit_count", p["leaked_count"]),
            deaths,
            errors,
        )
    return (
        {"complete": 0, "incomplete": 2}.get(row.get("integrity"), 1),
        not row.get("config_match", True),
        {"win": 0, "lose": 1, "aborted": 2}.get(outcome, 3),
        quality,
        p["action_count"],
        p["duration_frames"],
    )


def annotate_neighbors(rows):
    """Compare adjacent grid points along one numeric dimension at a time."""
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        row.update(neighbor_zero_loss_rate=None, robustness="—")
        params = row["params"]
        keys = tuple(sorted(k for k, v in params.items() if type(v) in (int, float)))
        if not keys:
            continue
        fixed = json.dumps(
            [
                row.get("script"),
                row.get("label"),
                row["operator_overrides"],
                {k: v for k, v in params.items() if k not in keys},
            ],
            sort_keys=True,
        )
        groups[fixed, keys][tuple(params[k] for k in keys)].append(row)

    def zero_win(row):
        return (
            row["progress"]["outcome"] == "win" and row["zero_loss_satisfied"] is True
        )

    for points in groups.values():
        adjacent = defaultdict(set)
        for axis, values in enumerate(zip(*points)):
            ordered = sorted(set(values))
            for a, b in zip(ordered, ordered[1:]):
                adjacent[axis, a].add(b)
                adjacent[axis, b].add(a)
        usable = {
            point: all(zero_win(r) for r in runs)
            for point, runs in points.items()
            if all(eligible(r) and r["zero_loss_satisfied"] is not None for r in runs)
        }
        for point, runs in points.items():
            neighbors = [
                usable[other]
                for axis, value in enumerate(point)
                for nearby in adjacent[axis, value]
                if (other := point[:axis] + (nearby,) + point[axis + 1 :]) in usable
            ]
            if not neighbors:
                continue
            rate = sum(neighbors) / len(neighbors)
            for row in runs:
                if eligible(row):
                    row["neighbor_zero_loss_rate"] = rate
                    if zero_win(row):
                        row["robustness"] = "平台" if rate else "孤点"


def ranking_table(rows):
    lines = _ranking_lines(rows)
    if any(r.get("label") for r in rows) or len({r.get("script") for r in rows}) > 1:
        lines[0] += " 思路/脚本 |"
        lines[1] += "---|"
        for i, row in enumerate(rows, 2):
            name = row.get("label") or row.get("script") or "—"
            lines[i] += " " + name.replace("|", r"\|").replace("\n", " ") + " |"
    return "\n".join(lines)


def _ranking_lines(rows):
    if rows and "seed_count" in rows[0]:
        lines = [
            "| 排名 | 编号 | 完整率 | 零损率 | 胜率 | 最坏损失 | 最早扣点帧 | 干员阵亡 | 操作 | 复验 | 配置 |",
            "|---" * 11 + "|",
        ]
        for i, row in enumerate(rows, 1):
            config = json.dumps(
                [row["operator_overrides"], row["params"]], ensure_ascii=False
            ).replace("|", r"\|")
            errors = sum("error" in run for run in row["runs"])
            if errors:
                config += f" (error × {errors})"
            v = row.get("verification")
            verified = f"{v['passed']}/{v['total']}" if v else "—"
            first = row["min_first_loss_frame"]
            lines.append(
                f"| {i} | {row['case']} | {row['complete_rate']:.0%} | {row['zero_loss_count']}/{row['seed_count']} | {row['win_rate']:.0%} | {row['worst_total_loss']} | {first if first is not None else '—'} | {row['operator_deaths']} | {row['action_count']} | {verified} | {config} |"
            )
        return lines
    lines = [
        "| 排名 | 编号 | 结果 | 完整性 | 配置符合 | 永久/临时损失 | 扣点离场 | 干员阵亡 | 稳健性 | 干员/召唤操作 | 10 秒峰值 | 操作 | 帧数 | 复验 | 配置 |",
        "|---" * 15 + "|",
    ]
    for i, row in enumerate(rows, 1):
        p = row["progress"]
        config = json.dumps(
            [row["operator_overrides"], row["params"]], ensure_ascii=False
        ).replace("|", "\\|")
        v = row.get("verification")
        verified = f"{v['passed']}/{v['total']}" if v else "—"
        if "error" in row:
            message = row["error"].replace("|", r"\|").replace("\n", " ")
            lines.append(
                f"| {i} | {row['case']} | error | incomplete | 未确认 |"
                + " — |" * 9
                + f" {config} {message} |"
            )
            continue
        stability = row.get("robustness", "—")
        if stability != "—":
            stability += f" ({row['neighbor_zero_loss_rate']:.0%})"
        lines.append(
            f"| {i} | {row['case']} | {p['outcome']} | {row['integrity']} | {'是' if row['config_match'] else '未确认'} | {row['permanent_loss_total']}/{row['temp_loss_total']} | {row['loss_exit_count']} | {row['operator_deaths']} | {stability} | {row['operator_action_count']}/{row['token_action_count']} | {row['peak_actions_10s']} | {p['action_count']} | {p['duration_frames']} | {verified} | {config} |"
        )
    return lines
