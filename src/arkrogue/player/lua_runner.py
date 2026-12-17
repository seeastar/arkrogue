"""Lua script execution report validation, human guide formatting, and replay verification."""

from hashlib import sha256
import json
from pathlib import Path
import random

from arkrogue.core.contracts import validate

LUA_SCRIPT_LIMIT = 262144
_DIRECTIONS_ZH = {"up": "朝上", "right": "朝右", "down": "朝下", "left": "朝左"}


def load_lua_script(path) -> dict:
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"找不到 Lua 脚本：{resolved}")
    raw = resolved.read_bytes()
    if len(raw) > LUA_SCRIPT_LIMIT:
        raise ValueError(f"Lua 脚本超过 256 KiB 上限：{resolved}")
    return {"path": str(resolved), "sha256": sha256(raw).hexdigest()}


def read_lua_report(finished, snapshot, script) -> dict:
    path = Path(finished["record"])
    archive = json.loads(path.read_bytes())
    report = json.loads(path.with_suffix(".lua.json").read_bytes())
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
    analysis = analyze_lua_report(report)
    report = {**report, **analysis}
    validate("cli/lua-report.schema.json", report)
    return report


def analyze_lua_report(report: dict, names: dict | None = None) -> dict:
    """Compute per-unit lifecycle and highlight unscripted departures or anomalies."""
    names = names or {}
    events = report.get("events") or ()
    axis = report.get("executed_axis") or ()
    withdraw_frames: dict[int, list[int]] = {}
    for act in axis:
        if act.get("kind") == "withdraw" and act.get("instance_uid"):
            withdraw_frames.setdefault(int(act["instance_uid"]), []).append(
                int(act["frame"])
            )

    def _matched_script_withdraw(uid: int, frame: int) -> bool:
        return any(abs(frame - f) <= 2 for f in withdraw_frames.get(uid, ()))

    def _nearby_action(frame: int) -> dict | None:
        best = None
        for act in axis:
            af = int(act["frame"])
            if frame - 15 <= af <= frame:
                best = act
        if best is None:
            return None
        return {
            "frame": best["frame"],
            "kind": best["kind"],
            "target_id": best["target_id"],
            "instance_uid": best.get("instance_uid"),
            "reason": best.get("reason") or "",
        }

    lifecycle_by_uid: dict[int, dict] = {}
    lifecycle: list[dict] = []
    anomalies: list[dict] = []

    for event in events:
        kind = event.get("kind")
        frame = int(event.get("frame") or 0)
        if kind == "unit_deployed":
            uid = int(event["instance_uid"])
            unit_id = event["id"]
            if uid not in lifecycle_by_uid:
                row = {
                    "instance_uid": uid,
                    "id": unit_id,
                    "name": names.get(unit_id, unit_id),
                    "deployed_frame": frame,
                    "ended_frame": None,
                    "end_kind": None,
                    "finish_reason": None,
                    "by_script": False,
                    "survived": True,
                }
                lifecycle_by_uid[uid] = row
                lifecycle.append(row)
        elif kind in ("unit_withdrawn", "unit_removed", "unit_died"):
            uid = int(event["instance_uid"])
            unit_id = event["id"]
            reason = event.get("finish_reason")
            by_script = (
                kind == "unit_withdrawn"
                and reason in (4, None)
                and _matched_script_withdraw(uid, frame)
            )
            row = lifecycle_by_uid.get(uid)
            if row is None:
                row = {
                    "instance_uid": uid,
                    "id": unit_id,
                    "name": names.get(unit_id, unit_id),
                    "deployed_frame": None,
                    "ended_frame": frame,
                    "end_kind": kind,
                    "finish_reason": reason,
                    "by_script": by_script,
                    "survived": False,
                }
                lifecycle_by_uid[uid] = row
                lifecycle.append(row)
            else:
                row["ended_frame"] = frame
                row["end_kind"] = kind
                row["finish_reason"] = reason
                row["by_script"] = by_script
                row["survived"] = False
            if not by_script:
                anomalies.append(
                    {
                        "frame": frame,
                        "kind": "unscripted_unit_departure",
                        "instance_uid": uid,
                        "id": unit_id,
                        "name": names.get(unit_id, unit_id),
                        "end_kind": kind,
                        "finish_reason": reason,
                        "nearby_script_action": _nearby_action(frame),
                    }
                )
        elif kind == "assertion_failed":
            anomalies.append(
                {
                    "frame": frame,
                    "kind": "assertion_failed",
                    "message": event.get("message") or "",
                }
            )
        elif kind == "enemy_leaked":
            anomalies.append(
                {
                    "frame": frame,
                    "kind": "enemy_leaked",
                    "instance_uid": event.get("instance_uid"),
                    "id": event.get("id"),
                    "hp": event.get("hp"),
                }
            )

    diag = report.get("failure_diagnosis") or {}
    for err in diag.get("action_errors") or ():
        anomalies.append(
            {
                "frame": int(err.get("frame") or 0),
                "kind": "action_error",
                "action_kind": err.get("kind"),
                "code": err.get("code"),
                "message": err.get("message") or "",
            }
        )

    anomalies.sort(key=lambda item: item["frame"])
    return {"unit_lifecycle": lifecycle, "anomalies": anomalies}


def _format_clock(seconds) -> str:
    if seconds is None:
        return "--:--"
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


def format_human_guide(report: dict, names: dict | None = None) -> str:
    """Format executed Lua steps into a human-readable Markdown guide."""
    names = names or {}
    lines = [
        "# 作战作业步骤",
        "",
        f"- 结果：`{report['outcome']}`（总帧数：`{report['duration_frames']}`）",
        f"- 脚本：`{report['script_path']}`",
        "",
        "| 序号 | 时间 | 帧号 | 操作 | 触发说明 |",
        "| --- | --- | --- | --- | --- |",
    ]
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
        clock = _format_clock(step.get("time_seconds"))
        lines.append(f"| {index} | `{clock}` | `{step['frame']}` | {desc} | {reason} |")
    if not report.get("human_steps"):
        lines.append("| - | - | - | （无生效操作） | - |")

    analysis = analyze_lua_report(report, names=names)
    anomalies = analysis["anomalies"]
    lifecycle = analysis["unit_lifecycle"]

    lines.extend(["", "## 异常与机制告警", ""])
    if not anomalies:
        lines.append("- 无非预期离场、断言失败、动作失败或漏怪。")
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
            elif kind == "assertion_failed":
                lines.append(
                    f"- 第 `{item['frame']}` 帧：脚本断言失败 — {item['message']}"
                )
            elif kind == "enemy_leaked":
                lines.append(
                    f"- 第 `{item['frame']}` 帧：漏怪 `{item['id']}` (`uid={item['instance_uid']}`, 剩余 HP `{item['hp']}`)"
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
        result.append({**action, "frame": shifted})
    return result


def _lua_quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def compile_replay_lua(actions: list[dict]) -> str:
    """Compile an executed_axis sequence into a deterministic Lua replay script."""
    lines = [
        "-- Auto-generated deterministic replay script from executed_axis",
        "function main()",
        "    local handles = {}",
    ]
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
    baseline_axis: list[dict], replay_axis: list[dict]
) -> int | None:
    for left, right in zip(baseline_axis, replay_axis):
        if (
            left["frame"] != right["frame"]
            or left["kind"] != right["kind"]
            or left["target_id"] != right["target_id"]
        ):
            return min(left["frame"], right["frame"])
    if len(baseline_axis) != len(replay_axis):
        extra = (
            baseline_axis[len(replay_axis)]
            if len(baseline_axis) > len(replay_axis)
            else replay_axis[len(baseline_axis)]
        )
        return extra["frame"]
    return None


def summarize_verification(runs: list[dict]) -> dict:
    total = len(runs)
    passed = sum(1 for row in runs if row.get("outcome") == "win")
    return {
        "schema": "arkrogue-lua-verify-v1",
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "runs": runs,
    }
