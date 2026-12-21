"""Read native Lua battle reports without starting a Player."""

import json
from .json_input import json_path

from arkrogue.player.lua_runner import validate_lua_report, role_table, token_lines
from arkrogue.player.report_analysis import diff_reports, inspect_report


def add_report_commands(sub):
    inspect = sub.add_parser("inspect", help="按事件、单位或帧区间查看 Lua 战报")
    inspect.add_argument("report", type=json_path)
    inspect.add_argument(
        "--focus",
        default="summary",
        help="summary、death、leak、life、seconds:起始秒-结束秒、timeline、unit:标识、window:起始帧-结束帧",
    )
    inspect.add_argument(
        "--include-normal",
        action="store_true",
        help="展开已折叠的正常召唤物/装置退场、形态切换与无扣点离场事件",
    )
    inspect.add_argument("--fields", help="保留的顶层字段，用逗号分隔")
    inspect.add_argument("--limit", type=int, help="每个列表最多显示的记录数")
    inspect.add_argument("--offset", type=int, default=0, help="每个列表跳过的记录数")
    diff = sub.add_parser(
        "diff", help="对比两份 Lua 战报，按后者相对前者的变化判断方向"
    )
    diff.add_argument("report", type=json_path)
    diff.add_argument("other", type=json_path)
    for parser in (inspect, diff):
        parser.add_argument("--json", action="store_true", help="输出结构化 JSON")


def _read(path):
    report = json.loads(path.read_bytes())
    validate_lua_report(report)
    return report


def _value(item):
    if item is None:
        return "—"
    if isinstance(item, dict):
        return " ".join(f"{k}={_value(v)}" for k, v in item.items() if v is not None)
    return str(item).replace("|", r"\|").replace("\n", " ")


def _rows(title, rows, limit=None):
    if rows:
        yield f"\n### {title}（{len(rows)}）"
        for row in rows[:limit]:
            yield f"- {_value(row)}"
        if limit and len(rows) > limit:
            yield f"- 另有 {len(rows) - limit} 条，使用 --json 查看全部"


def _inspect_text(data, focus, include_normal=False, names=None):
    yield f"## 战报 · {focus}"
    for key in (
        "requested_range",
        "available_range",
        "missing_ranges",
        "start_state",
        "end_state",
        "pagination",
    ):
        if key in data:
            yield f"- {key} {_value(data[key])}"
    if focus == "summary":
        p = data["progress"]
        integrity = data["integrity"]
        losses = data["goal_losses"]
        deps = data["departure_summary"]
        yield (
            f"结果 **{p['outcome']}**，声明帧数 {p['duration_frames']}，完整性 **{integrity['status']}**"
            + (
                f"（原因：{', '.join(integrity['reasons'])}）"
                if integrity["reasons"]
                else ""
            )
        )
        if integrity["status"] != "complete":
            yield (
                f"时间线核对：声明 {integrity['reported_duration_frames']} / "
                f"终局 {integrity['battle_end_frame']} / 快照 {integrity['last_snapshot_frame']} / "
                f"常规事件 {integrity['last_regular_event_frame']} / 动作 {integrity['last_action_frame']} / "
                f"伤害 {integrity['max_observed_hit_frame']}；终局存在={integrity['terminal_present']}；"
                f"缺口={integrity['missing_ranges']}"
            )
            if integrity["affected_metrics"]:
                yield f"受影响指标：{', '.join(integrity['affected_metrics'])}"
        scope_note = "（仅已观测区间）" if integrity["status"] != "complete" else ""
        yield (
            f"目标损失{scope_note}：永久 {losses['permanent_loss_total']}（回血 {losses['recovered_permanent_total']}）、"
            f"临时/护盾 {losses['temp_loss_total']}（恢复 {losses['recovered_temp_total']}）、"
            f"无扣点离场 {losses['no_loss_exit_count']}、零损失={_value(losses['zero_loss_satisfied'])}"
        )
        yield (
            f"离场分类{scope_note}：主力阵亡 {deps['operator_died']}、干员撤退 {deps['operator_withdrawn']}、"
            f"召唤物/装置 {deps['token_or_trap_removed']}、形态切换/重生 {deps['form_switch_or_reborn']}、未知 {deps['unknown']}"
        )
        yield f"扣点离场 {p['loss_exit_count']}，干员阵亡 {p['operator_death_count']}，召唤物及装置死亡 {p['token_death_count']}。"
        yield f"操作 {p['action_count']} 次（干员 {p['operator_action_count']} / 召唤物及装置 {p['token_action_count']}，峰值 {p['peak_actions_10s']} 步/10 秒），每分钟 {_value(data['actions_per_minute'])} 次。操作错误 {p['action_error_count']}，断言失败 {p['assertion_failed_count']}，首次显著异常帧 {_value(p['first_anomaly_frame'])}。"
        if "damage_dealt" in p:
            yield f"我方输出 {p['damage_dealt']:.0f}，承伤 {p['damage_taken']:.0f}，治疗 {p['healing_done']:.0f}。"
            yield from role_table(data["roster_roles"])
        if data["enemy_summary"]:
            yield "\n## 敌方威胁\n"
            yield "| 敌人 | 数量 | 承伤 | 输出 | 击杀 | 扣点 / 无扣点离场 |"
            yield "|---|---|---|---|---|---|"
            for e in data["enemy_summary"]:
                yield f"| {e['name']} | {e['count']} | {e['damage_taken']:.0f} | {e['damage_dealt']:.0f} | {e['kills']} | {e['loss_exit_count']} / {e['no_loss_exit_count']} |"
        if data.get("aborted"):
            yield f"提前终止 {_value(data['aborted'])}"
        if data.get("normal_collapsed_count"):
            yield f"已折叠 {data['normal_collapsed_count']} 条正常机制/无扣点事件，使用 --include-normal 展开。"
        yield from _rows(
            "显著异常" if data.get("normal_collapsed_count") else "异常",
            data["anomalies"],
            None if include_normal else 12,
        )
        yield from _rows("等待中的协程", data["pending_coroutines"], 6)
        yield from _rows(
            "在场记录",
            [
                f"{u['name']} #{u['instance_uid']} · {_value(u['deployed_frame'])} 至 {_value(u['ended_frame'])} 帧 · {u['end_kind'] or '仍在场'}"
                for u in data["unit_lifecycle"]
                if include_normal or u["unit_kind"] not in ("token", "trap")
            ],
        )
        if not include_normal:
            yield from _rows("召唤物及装置", list(token_lines(data["token_summary"])))
        return
    if "incidents" in data:
        yield f"共 {len(data['incidents'])} 条记录"
        for item in data["incidents"]:
            yield f"\n### {_value(item['event'])}"
            for key, label in (("before", "事前"), ("at", "同帧"), ("after", "事后")):
                snap = item[key]
                if not snap:
                    yield f"- {label}无快照"
                    continue
                yield f"- {label}第 {snap['frame']} 帧，目标 {_value(snap['subject'])}"
                for team, name in (("characters", "我方"), ("enemies", "敌方")):
                    for unit in snap[team]:
                        yield f"  - {name} {_value(unit)}"
            for action in item["actions"]:
                yield f"- 邻近操作 {_value(action)}"
            stats = item["combat_stats"]
            if stats:
                for key in ("top_damage_sources", "damage_taken_by", "recent_hits"):
                    rows = stats.get(key, [])
                    if key == "recent_hits" and focus == "death":
                        rows = rows[-5:]
                    for row in rows:
                        if row.get("source_id") in (names or {}):
                            row = {**row, "source_name": names[row["source_id"]]}
                        yield f"- {key} {_value(row)}"
        return
    for key, label in (
        ("life", "耐久变化"),
        ("attack_trace", "攻击与目标变化"),
        ("unit_lifecycle", "在场记录"),
        ("combat_stats", "战斗统计"),
        ("events", "事件与日志"),
        ("actions", "操作"),
        ("snapshots", "快照"),
    ):
        yield from _rows(label, data.get(key, []))
    if not any(data.values()):
        yield "没有匹配的记录。"


def _diff_text(data):
    yield f"## 战报对比 · {data['direction']}"
    yield "|指标|A|B|变化|"
    yield "|---|---|---|---|"
    for k in dict.fromkeys([*data["a"], *data["b"]]):
        yield f"|{k}|{_value(data['a'].get(k))}|{_value(data['b'].get(k))}|{_value(data['delta'].get(k))}|"
    yield f"\n动作轴首次分叉 {_value(data['first_divergence'])}"
    yield from _rows("单位变化", data["unit_changes"])


def report_command(args, publish, resolve_names=None):
    report = _read(args.report)
    if args.lua_action == "inspect":
        names = (
            resolve_names(report)
            if resolve_names and args.focus in ("summary", "death", "leak")
            else {}
        )
        data = inspect_report(
            report,
            args.focus,
            names=names,
            include_normal=args.include_normal,
            fields=args.fields,
            limit=args.limit,
            offset=args.offset,
        )
        if args.fields is not None:
            lines = (f"- {key} {_value(value)}" for key, value in data.items())
        else:
            lines = _inspect_text(data, args.focus, args.include_normal, names)
    else:
        data = diff_reports(report, _read(args.other))
        lines = _diff_text(data)
    if args.json:
        publish(data)
    else:
        print("\n".join(lines))
    return 0
