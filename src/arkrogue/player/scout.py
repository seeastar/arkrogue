"""Collect a completed scout from the same Player session as its battle archive."""

import json
from pathlib import Path
import time

from arkrogue.core.contracts import validate

from .protocol import PlayerState


def wait_for_record(status, pid, session, timeout=600):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        current = status()
        if current.get("pid") != pid or current.get("session") != session:
            raise RuntimeError("等待侦察期间 Player 或场次已改变")
        if current["state"] in (PlayerState.Failed, "stopped"):
            raise RuntimeError(current.get("request_error") or "Player 未完成侦察")
        if current["state"] == PlayerState.EnvironmentReady:
            if current.get("last_record_session") != session:
                raise RuntimeError("侦察结束但未找到本场记录")
            return {"pid": pid, "session": session, "record": current["last_record"]}
        time.sleep(0.15)
    raise TimeoutError("等待空过侦察归档超时")


def read_report(finished, snapshot, sample_interval):
    path = Path(finished["record"])
    archive = json.loads(path.read_bytes())
    report = json.loads(path.with_suffix(".scout.json").read_bytes())
    if any(
        report.get(k) != finished[k] or archive.get(k) != finished[k]
        for k in ("pid", "session")
    ) or (
        report.get("snapshot_sha256") != archive.get("snapshot_sha256")
        or report.get("outcome") != archive.get("outcome")
        or report.get("sample_interval") != sample_interval
        or archive.get("input") != snapshot
    ):
        raise ValueError("侦察报告与本场输入或归档不匹配")
    if report.get("error"):
        raise RuntimeError(
            f"原版状态采集失败，报告位于 {path.with_suffix('.scout.json')}，原因是 {report['error']}"
        )
    validate("cli/scout-report.schema.json", report)
    if report["snapshots"][-1]["tag"] != "terminal":
        raise ValueError("侦察报告缺少终局快照")
    return report
