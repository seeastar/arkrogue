"""Lua script execution report validation, human guide formatting, and replay verification."""

from hashlib import sha256
import json
from pathlib import Path
import random
import re

from arkrogue.core.contracts import validate
from arkrogue.player.report_analysis import analyze_lua_report, summarize_roster_roles

LUA_SCRIPT_LIMIT = 262144
LUA_REPORT_V1_SCHEMA = "cli/lua-report.schema.json"
LUA_REPORT_V2_SCHEMA = "cli/lua-report-v2.schema.json"
_DIRECTIONS_ZH = {"up": "朝上", "right": "朝右", "down": "朝下", "left": "朝左"}


def validate_lua_report(report: dict) -> str:
    """Validate a Lua battle report against v1 or v2 schema based on its schema tag."""
    schema_tag = report.get("schema")
    if schema_tag == "arkrogue-lua-report-v2":
        validate(LUA_REPORT_V2_SCHEMA, report)
        return LUA_REPORT_V2_SCHEMA
    if schema_tag == "arkrogue-lua-report-v1":
        validate(LUA_REPORT_V1_SCHEMA, report)
        return LUA_REPORT_V1_SCHEMA
    raise ValueError(f"不支持的 Lua 战报 schema：{schema_tag!r}")


def load_lua_script(path) -> dict:
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"找不到 Lua 脚本：{resolved}")
    raw = resolved.read_bytes()
    if len(raw) > LUA_SCRIPT_LIMIT:
        raise ValueError(f"Lua 脚本超过 256 KiB 上限：{resolved}")
    return {"path": str(resolved), "sha256": sha256(raw).hexdigest()}


def read_lua_report(
    finished,
    snapshot,
    script,
    *,
    experiment_id: str | None = None,
    params_sha256: str | None = None,
    include_raw: bool = False,
) -> dict | tuple[dict, dict, dict]:
    path = Path(finished["record"])
    archive = json.loads(path.read_bytes())
    raw_report = json.loads(path.with_suffix(".lua.json").read_bytes())
    report = raw_report
    if (
        any(
            report.get(k) != finished[k] or archive.get(k) != finished[k]
            for k in ("pid", "session")
        )
        or report.get("snapshot_sha256") != archive.get("snapshot_sha256")
        or report.get("script_sha256") != script["sha256"]
        or archive.get("input") != snapshot
    ):
        raise ValueError("Lua 战报与本场输入、脚本或归档不匹配")
    if experiment_id is not None:
        if (
            report.get("experiment_id") is not None
            and report.get("experiment_id") != experiment_id
        ) or (
            archive.get("experiment_id") is not None
            and archive.get("experiment_id") != experiment_id
        ):
            raise ValueError("Lua 战报或归档的 experiment_id 与本场提交不匹配")
    if (
        params_sha256 is not None
        and report.get("params_sha256") is not None
        and report.get("params_sha256") != params_sha256
    ):
        raise ValueError("Lua 战报的 params_sha256 与本场提交不匹配")
    analysis = analyze_lua_report(report)
    if report.get("schema") == "arkrogue-lua-report-v1":
        v1_enriched = {
            **report,
            "unit_lifecycle": analysis["unit_lifecycle"],
            "anomalies": analysis["anomalies"],
            "progress": analysis["progress"],
        }
        validate_lua_report(v1_enriched)
        result = {
            **v1_enriched,
            "integrity": analysis["integrity"],
            "goal_losses": analysis["goal_losses"],
            "departure_summary": analysis["departure_summary"],
        }
        return (result, archive, raw_report) if include_raw else result
    report = {**report, **analysis}
    validate_lua_report(report)
    return (report, archive, raw_report) if include_raw else report


def _format_clock(seconds) -> str:
    if seconds is None:
        return "--:--"
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


def role_table(roles, *, compact=False):
    if not roles:
        return
    yield "## 干员职责速览"
    yield ""
    yield (
        "| 干员 | 输出（含召唤） | 承伤（含召唤） | 治疗 | 击杀 | 技能次数 / 累计帧 | 阵亡帧及最后命中 |"
        + ("" if compact else " 本体 / 召唤输出 | 物 / 法 / 真 / 元素 | 主要目标 |")
    )
    yield "|---" * (7 if compact else 10) + "|"
    for role in roles:
        total = role["total"]
        dealt = total["damage_dealt"]
        taken = total["damage_taken"]
        deaths = (
            "、".join(
                f"{d['frame']} {d.get('source_name') or '来源未知'}"
                for d in role["deaths"]
            )
            or "—"
        )
        row = f"| {role['name']} | {dealt['total']:.0f} ({dealt['share']:.1%}) | {taken['total']:.0f} ({taken['share']:.1%}) | {total['healing_done']:.0f} | {total['kills']} | {total['skill_activation_count']} / {total['skill_active_frames']} | {deaths} |"
        if not compact:
            types = " / ".join(
                f"{dealt[k]:.0f}" for k in ("physical", "arts", "true", "elemental")
            )
            targets = "、".join(t["name"] for t in total["top_targets"]) or "—"
            row += f" {role['body']['damage_dealt']['total']:.0f} / {role['tokens']['damage_dealt']['total']:.0f} | {types} | {targets} |"
        yield row


def token_lines(tokens):
    for t in tokens:
        yield f"{t['name']} ×{t['count']}，存活 {t['survived']}，承伤 {t['damage_taken']:.0f}"


def format_human_guide(report: dict, names: dict | None = None) -> str:
    """Format executed Lua steps into a human-readable Markdown guide."""
    names = names or {}
    analysis = analyze_lua_report(report, names=names)
    integrity = analysis["integrity"]
    goal_losses = analysis["goal_losses"]
    departure_summary = analysis["departure_summary"]
    duration_label = (
        f"`{report['duration_frames']}`"
        if integrity["status"] == "complete"
        else f"`{report['duration_frames']}`（数据不完整，不可用于 APM/存活排序）"
    )
    zero_loss_label = {
        True: "已核实零损失",
        False: f"未满足（永久损失 `{goal_losses['permanent_loss_total']}`，临时/护盾损失 `{goal_losses['temp_loss_total']}`）",
        None: "待核实（数据不完整或缺少耐久时间线）",
    }.get(goal_losses["zero_loss_satisfied"], "待核实")
    lines = [
        "# 作战作业步骤",
        "",
        f"- 结果：`{report['outcome']}`（总帧数：{duration_label}）",
        f"- 数据完整性：`{integrity['status']}`"
        + (
            f"（原因：`{', '.join(integrity['reasons'])}`）"
            if integrity["reasons"]
            else ""
        ),
        f"- 零损失核实：{zero_loss_label}",
        f"- 脚本：`{report['script_path']}`",
    ]
    p = analysis["progress"]
    summary = summarize_roster_roles(
        report, analysis["unit_lifecycle"], names, analysis["anomalies"]
    )
    lines.append(
        f"- 总操作 {p['action_count']} 步，干员 {p['operator_action_count']} / 召唤物及装置 {p['token_action_count']}，峰值密度 {p['peak_actions_10s']} 步/10 秒"
    )
    if integrity["status"] != "complete":
        missing_note = (
            f"缺失帧区间：`{integrity['missing_ranges']}`；以下损失/离场统计仅覆盖已观测区间。"
            if integrity.get("missing_ranges")
            else "以下损失/离场统计仅覆盖已观测区间。"
        )
        lines.extend(
            [
                "",
                "> [!WARNING]",
                f"> 本场战报数据不完整，不得据此宣称零损失通关、可靠 APM 或终局存活状态。{missing_note}",
            ]
        )
    lines.extend(["", *role_table(summary["roster_roles"], compact=True)])
    lines.extend(
        [
            "",
            "| 序号 | 时间 | 帧号 | 操作 | 触发说明 |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for index, step in enumerate(report.get("human_steps") or (), start=1):
        target = names.get(step["target_id"], step["target_id"])
        action = step["action"]
        if action == "deploy":
            direction = _DIRECTIONS_ZH.get(
                step.get("direction") or "", step.get("direction") or ""
            )
            desc = f"在 `({step['row']}, {step['col']})` {direction}部署 **{target}**"
        elif action == "skill":
            desc = f"开启/切换 **{target}** 技能"
        elif action == "withdraw":
            desc = f"撤退 **{target}**"
        elif action == "interact_device":
            if step.get("row") is not None and step.get("col") is not None:
                desc = f"交互 `({step['row']}, {step['col']})` 装置 **{target}**"
            else:
                desc = f"交互装置 **{target}**"
        else:
            desc = f"{action} {target}"
        reason = (step.get("reason") or "").replace("|", "\\|")
        reason = re.sub(
            r"\b(?:char|enemy|trap|token)_\w+", lambda m: names.get(m[0], m[0]), reason
        )
        clock = _format_clock(step.get("time_seconds"))
        lines.append(f"| {index} | `{clock}` | `{step['frame']}` | {desc} | {reason} |")
    if not report.get("human_steps"):
        lines.append("| - | - | - | （无生效操作） | - |")

    all_anomalies = analysis["anomalies"]
    anomalies = [item for item in all_anomalies if not item.get("normal")]
    collapsed = len(all_anomalies) - len(anomalies)
    lifecycle = analysis["unit_lifecycle"]

    lines.extend(["", "## 异常与机制告警", ""])
    if collapsed:
        lines.append(
            f"- 已折叠 `{collapsed}` 条正常机制/无扣点事件"
            f"（召唤物/装置退场 `{departure_summary['token_or_trap_removed']}`、"
            f"形态切换/重生 `{departure_summary['form_switch_or_reborn']}`、"
            f"无扣点敌人离场 `{goal_losses['no_loss_exit_count']}`）。"
        )
    if not anomalies:
        lines.append("- 无显著异常（无主力阵亡、扣点漏怪、断言失败或动作失败）。")
    else:
        for item in anomalies:
            kind = item["kind"]
            if kind == "unscripted_unit_departure":
                clue = ""
                near = item.get("nearby_script_action")
                if near:
                    clue = (
                        f"（紧随第 `{near['frame']}` 帧 "
                        f"`{near['kind']} {names.get(near['target_id'], near['target_id'])}` "
                        f"uid=`{near['instance_uid']}`）"
                    )
                lines.append(
                    f"- 第 `{item['frame']}` 帧：**{item['name']}** (`uid={item['instance_uid']}`) "
                    f"非脚本触发离场（`{item['end_kind']}`, `finish_reason={item['finish_reason']}`）{clue}"
                )
            elif kind == "script_error":
                lines.append(f"- 第 `{item['frame']}` 帧脚本出错，{item['message']}")
            elif kind == "assertion_failed":
                lines.append(
                    f"- 第 `{item['frame']}` 帧：脚本断言失败 — {item['message']}"
                )
            elif kind == "enemy_leaked":
                lines.append(
                    f"- 第 `{item['frame']}` 帧：漏怪 `{names.get(item['id'], item['id'])}` (`uid={item['instance_uid']}`, 剩余 HP `{item['hp']}`)"
                )
            elif kind == "action_error":
                lines.append(
                    f"- 第 `{item['frame']}` 帧：动作 `{item['action_kind']}` 失败（`{item['code']}`: {item['message']}）"
                )

    if lifecycle:
        lines.extend(
            [
                "",
                "## 场上单位生命周期",
                "",
                "| UID | 单位 | 部署帧 | 离场帧 | 离场类型 | 脚本主动撤退 |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for row in lifecycle:
            if row["unit_kind"] in ("token", "trap"):
                continue
            ended = (
                f"`{row['ended_frame']}`"
                if row["ended_frame"] is not None
                else "终局存活"
            )
            end_kind = (
                f"`{row['end_kind']}` (reason={row['finish_reason']})"
                if row["end_kind"]
                else "-"
            )
            by_script = (
                "是" if row["by_script"] else ("-" if row["survived"] else "**否**")
            )
            lines.append(
                f"| `{row['instance_uid']}` | **{row['name']}** | `{row['deployed_frame']}` | {ended} | {end_kind} | {by_script} |"
            )

    if summary["token_summary"]:
        lines.extend(
            [
                "",
                "### 召唤物及装置",
                "",
                *(f"- {line}" for line in token_lines(summary["token_summary"])),
            ]
        )
    return "\n".join(lines) + "\n"


def jitter_executed_axis(
    actions: list[dict], *, jitter_frames: int, rng: random.Random
) -> list[dict]:
    """Apply bounded +-N frame jitter while preserving non-decreasing frame order."""
    if jitter_frames < 0:
        raise ValueError("微扰帧数不能为负")
    result = []
    min_frame = 0
    for action in actions:
        delta = rng.randint(-jitter_frames, jitter_frames) if jitter_frames > 0 else 0
        shifted = max(min_frame, action["frame"] + delta)
        min_frame = shifted
        result.append(
            {
                **action,
                "frame": shifted,
                "orig_frame": action["frame"],
                "delta": shifted - action["frame"],
            }
        )
    return result


def _lua_quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def wrap_script_with_jitter(
    script_text: str, *, jitter_frames: int, rng_seed: int
) -> str:
    """Delay action entry without touching the strategy's random stream."""
    if jitter_frames < 0:
        raise ValueError("微扰帧数不能为负")
    if not jitter_frames:
        return script_text
    return (
        f"""do
    local state = {rng_seed % 2147483648}
    local depth = 0
    local function delay()
        if depth > 0 then return end
        state = (1103515245 * state + 12345) % 2147483648
        local frames = (state * {jitter_frames + 1}) // 2147483648
        if frames > 0 then api.wait_frames(frames) end
    end
    for _, name in ipairs({{"deploy", "skill", "withdraw", "interact_device"}}) do
        local action = api[name]
        api[name] = function(...)
            delay()
            return action(...)
        end
    end
    -- Trigger actions normally run outside a coroutine. Start immediately,
    -- then let the scheduler resume only actions that actually yielded.
    local register = when
    function when(name, predicate, action, opts)
        local running = false
        return register(name, function() return not running and predicate() end, function()
            local co = coroutine.create(action)
            local function step()
                local ok, err = coroutine.resume(co)
                if not ok then error(err, 0) end
                running = coroutine.status(co) ~= "dead"
            end
            step()
            if running then
                spawn(function()
                    while running do
                        api.wait_frames(1)
                        step()
                    end
                end, {{name = name}})
            end
        end, opts)
    end
    local batch = api.paused_batch
    api.paused_batch = function(fn)
        delay()
        depth = depth + 1
        local ok, err = pcall(batch, fn)
        depth = depth - 1
        if not ok then error(err, 0) end
    end
end
"""
        + script_text
    )


_RETRY = """    local pending = {card_not_ready=true, insufficient_cost=true,
                     skill_not_ready=true, deploy_limit_reached=true}
    local function _retry(check, ...)
        for i = 1, %d do
            local status = check(...)
            if status.ok or not pending[status.reason] then break end
            api.wait_frames(1)
        end
    end"""


def compile_replay_lua(actions: list[dict], *, retry_frames: int = 0) -> str:
    """Compile an executed_axis sequence into a deterministic Lua replay script."""
    lines = [
        "-- Auto-generated deterministic replay script from executed_axis",
        "function main()",
        "    local handles = {}",
    ]
    if retry_frames < 0:
        raise ValueError("重试帧数不能为负")
    if retry_frames:
        # Native actions record every failure. Poll readiness before committing once.
        lines.append(_RETRY % retry_frames)
    for action in actions:
        frame = int(action["frame"])
        kind = action["kind"]
        phase = _lua_quote(action.get("phase") or "paused_ui")
        reason = _lua_quote(action.get("reason") or "")
        lines.append(f"    api.wait_frame({frame})")
        if kind == "deploy":
            target = _lua_quote(action["target_id"])
            direction = _lua_quote(action.get("direction") or "right")
            uid = int(action.get("instance_uid") or 0)
            if retry_frames:
                lines.append(
                    f"    _retry(api.can_deploy, {target}, {int(action['row'])}, {int(action['col'])})"
                )
            call = (
                f"api.deploy({target}, {int(action['row'])}, {int(action['col'])}, "
                f"{direction}, {{ reason = {reason}, phase = {phase} }})"
            )
            if uid > 0:
                lines.append(f"    handles[{uid}] = {call}")
            else:
                lines.append(f"    {call}")
        elif kind == "skill":
            uid = int(action.get("instance_uid") or 0)
            extra = _lua_quote(action.get("extra") or "")
            ref = (
                f"handles[{uid}] or {_lua_quote(action['target_id'])}"
                if uid > 0
                else _lua_quote(action["target_id"])
            )
            if retry_frames:
                lines.append(f"    _retry(api.can_skill, {ref})")
            lines.append(
                f"    api.skill({ref}, {{ extra = {extra}, reason = {reason}, phase = {phase} }})"
            )
        elif kind == "withdraw":
            uid = int(action.get("instance_uid") or 0)
            ref = (
                f"handles[{uid}] or {_lua_quote(action['target_id'])}"
                if uid > 0
                else _lua_quote(action["target_id"])
            )
            lines.append(
                f"    api.withdraw({ref}, {{ reason = {reason}, phase = {phase} }})"
            )
        elif kind == "interact_device":
            extra = _lua_quote(action.get("extra") or "")
            if action.get("row") is not None and action.get("col") is not None:
                ref = f"{{ row = {int(action['row'])}, col = {int(action['col'])} }}"
            else:
                uid = int(action.get("instance_uid") or 0)
                ref = f"handles[{uid}] or {uid}"
            lines.append(
                f"    api.interact_device({ref}, {{ extra = {extra}, reason = {reason}, phase = {phase} }})"
            )
    lines.append("end")
    return "\n".join(lines) + "\n"


def first_divergence_frame(
    baseline_axis: list[dict], replay_axis: list[dict], baseline=None, replay=None
) -> int | None:
    for left, right in zip(baseline_axis, replay_axis):
        if any(
            left.get(key) != right.get(key)
            for key in (
                "frame",
                "kind",
                "target_id",
                "row",
                "col",
                "direction",
                "extra",
                "phase",
            )
        ):
            return min(left["frame"], right["frame"])
    if len(baseline_axis) != len(replay_axis):
        extra = (
            baseline_axis[len(replay_axis)]
            if len(baseline_axis) > len(replay_axis)
            else replay_axis[len(baseline_axis)]
        )
        return extra["frame"]
    if baseline and replay:
        left = baseline.get("terminal_summary") or {}
        right = replay.get("terminal_summary") or {}
        if any(
            baseline.get(k) != replay.get(k) for k in ("outcome", "duration_frames")
        ) or any(
            left[k] != right[k]
            for k in (
                "frame",
                "life_point",
                "temp_life_point",
                "max_life_point",
                "remaining_enemies",
                "outcome",
            )
            if k in left and k in right
        ):
            return min(
                (
                    f
                    for f in (
                        left.get("frame"),
                        right.get("frame"),
                        baseline.get("duration_frames"),
                        replay.get("duration_frames"),
                    )
                    if f is not None
                ),
                default=None,
            )
    return None


def diagnosis_brief(report, axis):
    errors = (report.get("failure_diagnosis") or {}).get("action_errors", [])
    error = dict(errors[0]) if errors else None
    if error and axis:
        candidates = [
            a
            for a in axis
            if a["frame"] == error["frame"] and a["kind"] == error["kind"]
        ]
        if len(candidates) > 1:
            identified = [
                a
                for a in candidates
                if a.get("target_id") and a["target_id"] in error.get("message", "")
            ]
            if identified:
                candidates = identified
        if len(candidates) == 1:
            action = candidates[0]
            error.update(
                target_id=action.get("target_id"),
                orig_frame=action.get("orig_frame", action["frame"]),
                delta=action.get("delta", 0),
            )
    loss = next(
        (
            e
            for e in report["goal_losses"]["events"]
            if e["delta_life"] < 0 or e["delta_temp"] < 0
        ),
        None,
    )
    first_loss = None
    if loss:
        enemies = loss["same_frame_exited_enemies"]
        first_loss = {
            "frame": loss["frame"],
            "enemy_id": enemies[0].get("id") if len(enemies) == 1 else None,
            "delta_life": loss["delta_life"],
            "delta_temp": loss["delta_temp"],
        }
    return {
        "first_action_error": error,
        "first_loss": first_loss,
        "operator_deaths": [
            {"frame": e["frame"], "id": e["id"]}
            for e in report["anomalies"]
            if e.get("category") == "operator_died"
        ],
    }


def summarize_verification(runs: list[dict]) -> dict:
    total = len(runs)
    complete = [r for r in runs if r.get("integrity", "complete") == "complete"]
    valid = [r for r in complete if r.get("outcome") in {"win", "lose"}]
    wins = [r for r in valid if r["outcome"] == "win"]
    passed = sum(
        not r.get("progress", {}).get("action_error_count")
        and not r.get("progress", {}).get("assertion_failed_count")
        and r.get("first_divergence_frame") is None
        for r in wins
    )
    return {
        "schema": "arkrogue-lua-verify-v1",
        "total_attempts": total,
        "valid_runs": len(valid),
        "wins": len(wins),
        "zero_loss_wins": sum(r.get("zero_loss_satisfied") is True for r in wins),
        "action_errors": sum(
            r.get("progress", {}).get("action_error_count", 0) for r in runs
        ),
        "incomplete_runs": total - len(complete),
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "runs": runs,
    }
