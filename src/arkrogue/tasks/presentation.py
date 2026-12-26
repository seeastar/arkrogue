"""Render task records without opening a Player or the detailed report."""

import json
from collections import defaultdict


_STOPS = {
    "candidates_exhausted": "已试完允许的组合",
    "budget_exhausted": "剩余额度不足",
    "insufficient_evidence": "缺少可比较的证据",
    "no_improvement": "相邻组合没有改善",
    "interrupted": "用户中断",
    "error": "执行异常",
    "imported": "历史导入",
    "verification_complete": "复验结束",
    "pending": "等待恢复",
}


def _short(value, limit=100):
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return text[: limit - 1] + "…" if len(text) > limit else text


def _value(row, key):
    if row.get(key) is not None:
        return row[key]
    return "无" if row.get("availability", {}).get(key) == "not_applicable" else "未知"


def _label(row):
    text = f"{row['ref']}（种子 {_value(row, 'seed')}"
    if row.get("attempt", 1) > 1:
        text += f"，第 {row['attempt']} 次"
    return text + "）"


def _groups(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["ref"]].append(row)
    return groups


def _known(row):
    return row.get("matched") is True and row.get("complete") is True


def _event_line(event, item):
    prefix = f"第 {item['frame']} 帧 " if "frame" in item else ""
    unit = f"{item.get('id') or item.get('target_id') or '未知单位'}（实例 {_value(item, 'instance_uid')}）"
    if event in ("first-loss", "loss"):
        if item.get("source") == "snapshot_diff":
            prefix = f"第 {item['frame_from']} 至 {item['frame']} 帧采样差异 "
        exits = "、".join(
            f"{r.get('id')}（实例 {_value(r, 'instance_uid')}）"
            for r in item.get("same_frame_exited_enemies", ())
        )
        return (
            f"{prefix}永久生命 {_value(item, 'before_life')} → {_value(item, 'after_life')}，"
            f"临时生命 {_value(item, 'before_temp')} → {_value(item, 'after_temp')}"
            + (f"，关联离场 {exits}" if exits else "")
        )
    if event == "death":
        hit = item.get("last_observed_hit")
        return f"{prefix}{unit} 阵亡" + (
            f"，最后观测命中来自 {hit.get('source_id')}（第 {hit['frame']} 帧）"
            if hit
            else ""
        )
    if event == "unit":
        info = [unit]
        for key, name in (
            ("deployed_frame", "部署帧"),
            ("ended_frame", "离场帧"),
            ("departure_category", "离场分类"),
            ("damage_dealt", "伤害"),
            ("healing_done", "治疗"),
            ("damage_taken", "承伤"),
            ("skill_activation_count", "技能次数"),
            ("skill_active_frames", "技能帧数"),
            ("min_observed_hp_ratio", "最低采样生命比例"),
            ("min_observed_frame", "最低采样帧"),
            ("first_observed_below", "首次低于门槛帧"),
        ):
            if item.get(key) is not None:
                info.append(f"{name} {item[key]}")
        return "，".join(info)
    return _short(item, 300)


def event_text(results):
    lines = []
    labels = {
        "known": "可查",
        "incomplete": "记录不完整",
        "not_recorded": "未采集",
        "expired": "明细已清理",
    }
    for result in results:
        state = result.get("availability", result.get("detail"))
        title = f"{_label(result)} {labels.get(state, state)}"
        if "items" not in result:
            lines.append(
                title + "，仍可查看摘要" + ("和重跑" if result.get("rerun") else "")
            )
            continue
        lines.append(f"{title}，共 {result['total']} 条，省略 {result['omitted']} 条")
        lines.extend(_event_line(result["event"], item) for item in result["items"])
    return "\n".join(lines)


def _highlight(summary, rows):
    errors = [r for r in rows if r.get("error") or r.get("first_error")]
    if errors:
        row = errors[0]
        return (
            f"{_label(row)} 出现异常，{_short(row.get('error') or row['first_error'])}"
        )
    unknown = next((row for row in rows if not _known(row)), None)
    if unknown:
        reason = "配置不符或未经核实" if not unknown.get("matched") else "记录不完整"
        return f"{_label(unknown)} {reason}，无法判定是否达标"
    permanent = summary.get("allow_temp_loss") or any(
        rule["metric"] == "permanent_loss" and "through_frame" in rule
        for rule in summary.get("require", [])
    )
    target = "first_permanent_loss" if permanent else "first_loss"
    title = "首次永久扣点" if target == "first_permanent_loss" else "首次扣点"
    failed = [
        r for r in rows if r.get("qualified") is False and r.get(target) is not None
    ]
    if failed:
        row = max(failed, key=lambda r: r[target])
        return (
            f"未达标样本中，{_label(row)} {title}最晚，在第 {row[target]} 帧，"
            f"永久损失 {_value(row, 'permanent_loss')} 点"
        )
    if not rows:
        return "本轮没有可查看的场次"
    row = next((r for r in rows if r.get("qualified") is False), rows[0])
    return f"{_label(row)} 永久损失 {_value(row, 'permanent_loss')} 点，临时损失 {_value(row, 'temporary_loss')} 点，干员阵亡 {_value(row, 'operator_deaths')} 次"


def summary_text(summary, rows):
    task, number = summary["task"], summary["round"]
    stop = summary.get("stop_reason") or summary.get("status", "未知")
    errors = (
        sum(r.get("errors") or 0 for r in rows)
        if rows and all(r.get("errors") is not None for r in rows)
        else "未知"
    )
    groups = _groups(rows)
    top = next((g for g in groups.values() if g[0].get("rank") == 1), None)
    detail = []
    if top and (len(groups) > 1 or len(top) > 1):
        detail.append(
            _coverage(
                top, summary.get("seeds") or [r["seed"] for r in top]
            ).removeprefix("- ")
        )
    if summary.get("aborted"):
        detail.append(f"中止 {summary['aborted']} 场，阶段结论与整局结果分列")
    return "\n".join(
        [
            f"{task} 第 {number} 轮 · 新跑 {_value(summary, 'executed')} 场 · 引用 {_value(summary, 'reused')} 场 · {_value(summary, 'wins')} 胜 · 达标 {_value(summary, 'qualified')} · 记录不完整 {_value(summary, 'incomplete')} 场",
            _highlight(summary, rows),
            *detail,
            f"操作或脚本错误 {errors} 次 · {_STOPS.get(stop, stop)} · 查看报告 arkr show {task} {number}",
        ]
    )


def _changes(params, base):
    return "，".join(
        f"{k}={_short(params[k], 40)}" if k in params else f"{k} 未设置"
        for k in sorted(params.keys() | base.keys())
        if k not in params or k not in base or params[k] != base[k]
    )


def _table(rows, base):
    variable = sorted(
        key
        for key in set().union(*(r.get("params") or {} for r in rows))
        if any((r.get("params") or {}).get(key) != base.get(key) for r in rows)
    )
    lines = [
        "| 候选与种子 | 参数变化 | 结果 | 达标 | 永久/临时损失 | 首次临时/永久扣点帧 | 阵亡 | 操作/10 秒峰值 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        params = row.get("params") or {}
        changes = _changes(params, base)
        if not changes:
            changes = "，".join(
                f"{key}={_short(params[key], 40)}" for key in variable if key in params
            )
        changes = changes.replace("|", "&#124;")
        verdict = {True: "是", False: "否", None: "未知"}[
            row.get("qualified") if _known(row) else None
        ]
        outcome = {"win": "胜", "lose": "败", "aborted": "中止"}.get(
            row.get("outcome"), row.get("outcome") or row.get("status", "未知")
        )
        lines.append(
            f"| {_label(row)} | {changes or '相同'} | {outcome} | {verdict} | "
            f"{_value(row, 'permanent_loss')}/{_value(row, 'temporary_loss')} | "
            f"{_value(row, 'first_temporary_loss')}/{_value(row, 'first_permanent_loss')} | "
            f"{_value(row, 'operator_deaths')} | {_value(row, 'actions')}/{_value(row, 'peak_actions')} |"
        )
    return lines


def _incident(row):
    events = row.get("losses") or []
    first = next((e for e in events if e.get("frame") == row.get("first_loss")), {})
    names = "、".join(
        x.get("id") or "未知" for x in first.get("same_frame_exited_enemies", [])
    )
    parts = []
    if names:
        parts.append(
            (
                "首次扣点观测区间离场 "
                if first.get("source") == "snapshot_diff"
                else "首次扣点关联离场 "
            )
            + names
        )
    deaths = row.get("deaths") or []
    if deaths:
        death = min(
            deaths, key=lambda d: abs(d["frame"] - (row.get("first_loss") or 0))
        )
        parts.append(f"第 {death['frame']} 帧 {death.get('id', '未知')} 阵亡")
    if row.get("first_error") or row.get("error"):
        parts.append("异常 " + _short(row.get("first_error") or row.get("error")))
    if row.get("aborted"):
        parts.append("中止 " + _short(row["aborted"]))
    if row.get("divergence") is not None:
        parts.append(f"第 {row['divergence']} 帧首次偏离基准")
    if row.get("detail") == "expired":
        parts.append("原战报明细已清理")
    if not _known(row):
        parts.append("记录不完整或配置未经核实")
    return f"- {_label(row)} " + "，".join(parts) if parts else ""


def _coverage(group, seeds):
    if group[0].get("mode"):
        failed = [
            f"{row['seed']}/{row.get('attempt', 1)}"
            for row in group
            if row.get("qualified") is not True
        ]
        return (
            f"- {group[0]['ref']} 任务达标 {len(group) - len(failed)}/{len(group)}"
            + ("，未达标或未核实的种子/尝试 " + "、".join(failed) if failed else "")
        )
    latest = {r.get("seed"): r for r in group}
    known = [
        latest[s]
        for s in seeds
        if s in latest and _known(latest[s]) and latest[s].get("qualified") is not None
    ]
    passed = sum(r["qualified"] for r in known)
    failed = [str(r["seed"]) for r in known if not r["qualified"]]
    return (
        f"- {group[0]['ref']} 已核实 {len(known)}/{len(seeds)}，达标 {passed}/{len(seeds)}，"
        f"未知 {len(seeds) - len(known)}"
        + ("，未达标种子 " + "、".join(failed) if failed else "")
    )


def report_text(summary, rows):
    task, number = summary["task"], summary["round"]
    groups = _groups(rows)
    seeds = summary.get("seeds") or list(dict.fromkeys(r.get("seed") for r in rows))
    selected = (
        list(groups)
        if len(groups) <= 3
        else sorted(groups, key=lambda ref: groups[ref][0].get("rank") or float("inf"))[
            :3
        ]
    )
    shown = [r for ref in selected for r in groups[ref]]
    base = summary.get("base_params")
    if base is None or not summary.get("base"):
        base = (rows[0].get("params") or {}) if rows else {}
        reference = f"参数对照为 {rows[0]['ref']}" if rows else "无参数对照"
    else:
        reference = f"参数对照为基准 {summary.get('base')}"
    stop = summary.get("stop_reason") or summary.get("status", "未知")
    scope = "全部候选" if len(groups) == len(selected) else "前三组或可用样本"
    if summary.get("kind") == "verify":
        scope = "复验样本"
    count = "导入" if summary.get("kind") == "import" else "实际执行"
    allowed = _short(summary["vary"]) if summary.get("vary") else "固定候选"
    goal = summary.get("goal") or "未记录"
    if goal == "win":
        goal = "通关"
    elif goal in ("zero_loss", "zero-loss"):
        goal = "永久无损通关" if summary.get("allow_temp_loss") else "严格零损通关"
    lines = [
        f"# {task} 第 {number} 轮",
        "",
        f"任务目标为{goal}。{reference}。",
        f"范围 {allowed}，已试 {len(groups)} 组，种子 {_short(seeds)}。",
        f"场次上限 {_value(summary, 'budget')}，{count} {_value(summary, 'executed')}，引用 {_value(summary, 'reused')}。停止原因为{_STOPS.get(stop, stop)}。",
        f"完整记录 {sum(bool(r.get('complete')) for r in rows)} 场，中止 {sum(r.get('outcome') == 'aborted' for r in rows)} 场，胜利 {sum(r.get('win') is True for r in rows)} 场，本轮条件达标 {sum(r.get('qualified') is True for r in rows)} 场。",
        "",
        f"## 候选比较（{scope}）",
        "",
        *(_coverage(groups[ref], seeds) for ref in selected),
    ]
    if summary.get("require"):
        lines.insert(
            3,
            f"本轮必要条件 {_short(summary['require'], 240)}，排序优先级 {_short(summary.get('order') or [])}。",
        )
    if summary.get("kind") == "verify":
        lines.insert(
            3,
            f"复验模式 {_value(summary, 'mode')}，{'标准渲染' if summary.get('standard') else '无头'}，微扰 {summary.get('jitter', 0)} 帧，尝试 {_value(summary, 'attempts')} 场，复验通过 {_value(summary, 'passed')} 场，严格零损胜局 {_value(summary, 'zero_loss')} 场。",
        )
    if len(groups) > len(selected):
        lines.append(f"另有 {len(groups) - len(selected)} 组未列出，可按候选编号查询。")
    if shown:
        if summary.get("mode") == "replay":
            base = {}
        lines.extend(["", *_table(shown[:9], base)])
        if len(shown) > 9:
            lines.append(f"另有 {len(shown) - 9} 场未逐一列出。")
    lines.extend(["", "## 关键事件", "", _highlight(summary, rows)])
    lines.extend(filter(None, (_incident(row) for row in shown[:3])))
    sources = [
        f"{_label(r)} 引用 {r.get('source_ref') or r.get('source')}"
        for r in rows
        if r.get("source")
    ]
    if sources:
        lines.append(
            "，".join(sources[:3])
            + (f"，另有 {len(sources) - 3} 条引用" if len(sources) > 3 else "")
        )
    lines.extend(
        [
            "",
            f"查询首次扣点可用 arkr show {task} {number} --event first-loss。未知值不按零计算。",
        ]
    )
    return "\n".join(lines)


def compare(rows):
    if len(rows) < 2:
        raise ValueError("比较至少需要两场记录")
    first = rows[0]
    groups = _groups(rows)
    references = groups[first["ref"]] if len(groups) > 1 else [first]
    by_seed = {(r.get("seed"), r.get("attempt", 1)): r for r in references}
    lines = [
        f"以 {first['ref']} 为对照，按相同种子和尝试序号比较。",
        *_table(rows, first.get("params") or {}),
    ]
    for row in rows[1:]:
        if len(groups) > 1 and row["ref"] == first["ref"]:
            continue
        base = by_seed.get((row.get("seed"), row.get("attempt", 1)))
        if base is None:
            lines.append(f"{_label(row)} 缺少同种子和尝试序号的对照，仅列观测值。")
            continue
        conditions = (
            ("seed", "种子"),
            ("frozen", "冻结输入"),
            ("environment", "环境"),
            ("script", "脚本"),
        )
        different = [
            label
            for key, label in conditions
            if base.get(key) is None or base[key] != row.get(key)
        ]
        if not _known(base) or not _known(row):
            different.append("运行配置或记录完整性")
        if base.get("trace") != row.get("trace") or base.get("speed") != row.get(
            "speed"
        ):
            different.append("追踪设置或倍率")
        if base.get("actual", base.get("script")) != row.get(
            "actual", row.get("script")
        ) or base.get("mode") != row.get("mode"):
            different.append("实际执行脚本或模式")
        if different:
            lines.append(
                f"{_label(row)} 的{'、'.join(different)}不同或未经核实，仅列观测值。"
            )
            continue
        changes = []
        for key, label in (
            ("first_temporary_loss", "首次临时扣点"),
            ("first_permanent_loss", "首次永久扣点"),
            ("operator_deaths", "阵亡次数"),
            ("actions", "操作数"),
            ("damage_dealt", "伤害"),
            ("healing_done", "治疗"),
        ):
            if row.get(key) is not None and base.get(key) is not None:
                delta = row[key] - base[key]
                if key.startswith("first_") and delta:
                    changes.append(
                        f"{label}{'晚' if delta > 0 else '早'} {abs(delta)} 帧"
                    )
                elif delta:
                    changes.append(
                        f"{label} {delta:+.2f}"
                        if isinstance(delta, float)
                        else f"{label} {delta:+}"
                    )
        if changes:
            lines.append(f"{_label(row)} " + "，".join(changes))
    return "\n".join(lines)
