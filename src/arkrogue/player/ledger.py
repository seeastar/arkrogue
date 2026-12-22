"""One append-only record per completed experiment."""

from collections import deque
from datetime import UTC, datetime
import json
from pathlib import Path
from uuid import uuid4

from arkrogue.core.files import atomic_json


def _ledger_lock(ledger_path: Path):
    """Lightweight advisory lock helper shared with research_store."""
    from arkrogue.core.state_access import file_lock

    return file_lock(ledger_path.with_name(ledger_path.name + ".lock"))


def record_experiment(
    ledger,
    hypothesis,
    mode,
    frozen,
    report,
    path=None,
    params=None,
    *,
    sample=None,
    jitter_frames=0,
    run_id=None,
    experiment_id=None,
    params_sha256=None,
    integrity=None,
    goal_losses=None,
    departure_summary=None,
    report_ref=None,
    archive_ref=None,
    skip_write_report=False,
):
    run_id = run_id or uuid4().hex
    if ledger and mode == "run" and path and not skip_write_report:
        # Reusing --out must not replace the report referenced by an older row.
        atomic_json(path, report)
        path = None
    if not path and ledger:
        path = Path(ledger).with_suffix(".reports") / f"{run_id}.json"
    if path and not skip_write_report:
        atomic_json(path, report)
    if not ledger:
        return
    entry = {
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "run_id": run_id,
        "experiment_id": experiment_id or report.get("experiment_id") or run_id,
        "mode": mode,
        "sample": sample,
        "jitter_frames": jitter_frames,
        "hypothesis": hypothesis,
        "pid": report.get("pid"),
        "session": report.get("session"),
        "snapshot_sha256": report.get("snapshot_sha256"),
        "script_sha256": report.get("script_sha256"),
        "params_sha256": params_sha256 or report.get("params_sha256"),
        "operators": [
            {
                "id": op["id"],
                "skill": op["skill_index"] + 1,
                "module": op.get("module"),
                "module_status": (
                    op.get("module_status")
                    or ("equipped" if op.get("module") else "none")
                ),
            }
            for op in frozen["operators"]
        ],
        "stage": frozen["stage"]["id"],
        "seed": frozen["roguelike"]["seed"],
        "params": params if params is not None else report.get("params", {}),
        "progress": report["progress"],
        "integrity": integrity if integrity is not None else report.get("integrity"),
        "goal_losses": goal_losses
        if goal_losses is not None
        else report.get("goal_losses"),
        "departure_summary": (
            departure_summary
            if departure_summary is not None
            else report.get("departure_summary")
        ),
        "anomalies": report.get("anomalies", [])[:3],
        "aborted": report.get("aborted"),
        "script_error": report.get("script_error"),
        "report": report_ref or str(Path(path).resolve()),
        "archive": archive_ref,
    }
    ledger = Path(ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with (
        _ledger_lock(ledger),
        ledger.open("a", encoding="utf-8", newline="\n") as stream,
    ):
        stream.write(
            json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"
        )
    return entry


def history(path, limit=20):
    if limit < 1:
        raise ValueError("--limit 必须为正整数")
    with Path(path).open(encoding="utf-8") as stream:
        return [json.loads(line) for line in deque(stream, maxlen=limit)]


def _format_module(module) -> str:
    if not module:
        return "无模组"
    if isinstance(module, dict) and "id" in module:
        return f"{module['id']}:{module.get('level', '?')}"
    return str(module)


def _format_outcome(item) -> str:
    outcome = str(item["progress"]["outcome"])
    integrity = item.get("integrity")
    if isinstance(integrity, dict):
        status = integrity.get("status")
        if status and status != "complete":
            return f"{outcome} ({status})"
    return outcome


def _format_metrics(item) -> str:
    p = item["progress"]
    losses = item.get("goal_losses")
    deps = item.get("departure_summary")
    if isinstance(losses, dict) and isinstance(deps, dict):
        perm = losses.get("permanent_loss_total")
        temp = losses.get("temp_loss_total")
        loss_text = (
            "?"
            if perm is None and temp is None
            else f"{perm or 0}+{temp or 0}"
            if (temp or 0) > 0
            else str(perm if perm is not None else "?")
        )
        integrity = item.get("integrity")
        if isinstance(integrity, dict) and integrity.get("status") != "complete":
            loss_text += "(部分)"
        op_died = deps.get("operator_died", 0)
        return f"{loss_text} / {op_died} / {p['action_count']}"
    return f"{p['leaked_count']} / {p['died_unit_count']} / {p['action_count']}"


def history_table(entries):
    has_semantic = any(
        isinstance(item.get("goal_losses"), dict)
        and isinstance(item.get("departure_summary"), dict)
        for item in entries
    )
    metric_col = "耐久损 / 主力倒 / 操作" if has_semantic else "漏怪 / 倒地 / 操作"
    lines = [
        f"| 时间 (UTC) | 关卡 | 模式 | 假设 | 编队 | 参数 | 结果 | {metric_col} | 战报 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for item in entries:
        roster = ", ".join(
            f"{op['id']} S{op['skill']} {_format_module(op.get('module'))}"
            for op in item["operators"]
        )
        cells = [
            item["timestamp"],
            item["stage"],
            item["mode"] + (f" #{item['sample']}" if item.get("sample") else ""),
            item["hypothesis"],
            roster,
            json.dumps(item["params"], ensure_ascii=False),
            _format_outcome(item),
            _format_metrics(item),
            item["report"],
        ]
        lines.append(
            "| "
            + " | ".join(cell.replace("|", "\\|").replace("\n", " ") for cell in cells)
            + " |"
        )
    return "\n".join(lines)
