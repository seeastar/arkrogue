"""Collect a completed scout from the same Player session as its battle archive."""

import json
from pathlib import Path
import time

from arkrogue.core.contracts import validate
from arkrogue.core.errors import DomainError

from .protocol import PlayerState


def wait_for_record(
    status,
    pid,
    session,
    timeout=600,
    *,
    records_dir=None,
    experiment_id=None,
    expected_script_sha256=None,
    expected_frozen=None,
    expected_params_sha256=None,
    transient_retries=6,
    on_progress=None,
):
    deadline = time.monotonic() + timeout
    last_stage = None
    retries_left = max(0, int(transient_retries))
    attempt = 0
    poll_interval = 0.03

    def _try_recover(reason):
        if records_dir is not None:
            from .research_store import recover_bound_run

            recovered = recover_bound_run(
                Path(records_dir),
                pid=pid,
                session=session,
                experiment_id=experiment_id,
                expected_script_sha256=expected_script_sha256,
                expected_frozen=expected_frozen,
                expected_params_sha256=expected_params_sha256,
                timeout=15.0,
            )
            if recovered is not None:
                return recovered
        hint = "。攻略任务可用 `arkr recover <任务名>` 核对原场次归档。"
        raise RuntimeError(f"{reason}（最后阶段：{last_stage}）{hint}")

    while time.monotonic() < deadline:
        try:
            current = status()
            attempt = 0
        except OSError as error:
            winerr = getattr(error, "winerror", None)
            if winerr in (231, 10054, 121) and retries_left > 0:
                retries_left -= 1
                attempt += 1
                time.sleep(min(2.0, 0.2 * (2 ** (attempt - 1))))
                continue
            return _try_recover(f"等待归档时通信中断：{error}")
        except RuntimeError as error:
            if records_dir is None:
                raise
            return _try_recover(f"等待归档期间 Player 退出：{error}")
        except DomainError as error:
            if error.code == "player.communication_failed" and retries_left > 0:
                retries_left -= 1
                attempt += 1
                time.sleep(min(2.0, 0.2 * (2 ** (attempt - 1))))
                continue
            return _try_recover(f"等待归档时通信失败：{error}")
        if current.get("pipe_busy"):
            last_stage = f"pipe_busy({current.get('pipe_busy_seconds')}s)"
            time.sleep(0.25)
            continue
        last_stage = f"state={current.get('state')} phase={current.get('phase')}"
        if on_progress is not None:
            on_progress(current)
        if current.get("pid") != pid or current.get("session") != session:
            return _try_recover("等待归档期间 Player 或场次已改变")
        if current["state"] in (PlayerState.Failed, "stopped"):
            return _try_recover(current.get("request_error") or "Player 未完成当前场次")
        if current["state"] == PlayerState.EnvironmentReady:
            if current.get("last_record_session") != session:
                return _try_recover("场次结束但状态未返回本场记录")
            return {"pid": pid, "session": session, "record": current["last_record"]}
        time.sleep(poll_interval)
        poll_interval = min(0.15, poll_interval * 2.0)
    return _try_recover("等待战斗归档超时")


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
