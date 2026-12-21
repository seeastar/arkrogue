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


def grid_cases(spec, grid):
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
        for candidate, selected, params in grid_cases(spec, dimensions):
            for seed in seeds:
                yield {**candidate, "seed": seed}, selected, params
        return
    if isinstance(grid, dict) and "cases" in grid:
        cases = grid["cases"]
        if len(grid) != 1 or not isinstance(cases, list) or not cases:
            raise ValueError("cases 必须是单独的非空候选数组")
        for case in cases:
            if not isinstance(case, dict):
                raise ValueError("每个候选必须是对象")
            if not case.keys() & {"params", "operator_overrides"}:
                case = {"params": case}
            if case.keys() - {"params", "operator_overrides"} or not all(
                isinstance(d, dict) for d in case.values()
            ):
                raise ValueError("候选只允许 params 和 operator_overrides 对象")
            yield from grid_cases(
                spec, {k: {name: [v] for name, v in d.items()} for k, d in case.items()}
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
        yield candidate, selected, arguments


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


def candidate_key(selected, params):
    return json.dumps(
        [selected, params], sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )


def aggregate_seed_runs(rows):
    groups = defaultdict(list)
    for row in rows:
        key = candidate_key(row["operator_overrides"], row["params"])
        groups[key].append(row)
    results = []
    for key, runs in groups.items():
        count = len(runs)
        complete = [r for r in runs if eligible(r)]
        wins = [r for r in complete if r["progress"]["outcome"] == "win"]
        zero = sum(r["zero_loss_satisfied"] is True for r in wins)
        results.append(
            dict(
                candidate_key=key,
                case=runs[0]["case"],
                params=runs[0]["params"],
                operator_overrides=runs[0]["operator_overrides"],
                runs=runs,
                seed_count=count,
                complete_rate=len(complete) / count,
                win_rate=len(wins) / count,
                zero_loss_rate=zero / count,
                zero_loss_count=zero,
                worst_permanent_loss=max(r["permanent_loss_total"] or 0 for r in runs),
                worst_temp_loss=max(r["temp_loss_total"] or 0 for r in runs),
                worst_total_loss=max(
                    (r["permanent_loss_total"] or 0) + (r["temp_loss_total"] or 0)
                    for r in runs
                ),
                min_first_loss_frame=min(
                    (
                        r["first_loss_frame"]
                        for r in runs
                        if r["first_loss_frame"] is not None
                    ),
                    default=None,
                ),
                operator_deaths=sum(r["operator_deaths"] for r in runs),
                action_count=sum(r["progress"]["action_count"] for r in runs),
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
            row["worst_total_loss"],
            -first if first is not None else -float("inf"),
            row["operator_deaths"],
            row["action_count"],
        )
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
    if rows and "seed_count" in rows[0]:
        lines = [
            "| 排名 | 编号 | 完整率 | 零损率 | 胜率 | 最坏损失 | 最早扣点帧 | 干员阵亡 | 操作 | 复验 | 配置 |",
            "|---" * 11 + "|",
        ]
        for i, row in enumerate(rows, 1):
            config = row["candidate_key"].replace("|", "\\|")
            v = row.get("verification")
            verified = f"{v['passed']}/{v['total']}" if v else "—"
            first = row["min_first_loss_frame"]
            lines.append(
                f"| {i} | {row['case']} | {row['complete_rate']:.0%} | {row['zero_loss_count']}/{row['seed_count']} | {row['win_rate']:.0%} | {row['worst_total_loss']} | {first if first is not None else '—'} | {row['operator_deaths']} | {row['action_count']} | {verified} | {config} |"
            )
        return "\n".join(lines)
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
        stability = row.get("robustness", "—")
        if stability != "—":
            stability += f" ({row['neighbor_zero_loss_rate']:.0%})"
        lines.append(
            f"| {i} | {row['case']} | {p['outcome']} | {row['integrity']} | {'是' if row['config_match'] else '未确认'} | {row['permanent_loss_total']}/{row['temp_loss_total']} | {row['loss_exit_count']} | {row['operator_deaths']} | {stability} | {row['operator_action_count']}/{row['token_action_count']} | {row['peak_actions_10s']} | {p['action_count']} | {p['duration_frames']} | {verified} | {config} |"
        )
    return "\n".join(lines)
