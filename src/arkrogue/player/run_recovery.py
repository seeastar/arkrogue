"""Verify Lua parameters and recover a battle from its archive and report."""

from collections.abc import Iterator
from hashlib import sha256
import json
from pathlib import Path
import time


def canonical_params_sha256(params: dict | None) -> str | None:
    if params is None:
        return None
    payload = json.dumps(
        params,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256(payload).hexdigest()


def verified_params(params: dict | None, expected_sha256: str | None) -> dict:
    from .sweep import encode_params

    if params is None and expected_sha256 == canonical_params_sha256({}):
        params = {}
    if params is None or (
        expected_sha256 and canonical_params_sha256(params) != expected_sha256
    ):
        raise ValueError("原参数缺失或摘要不匹配，请用 --params 提供原参数")
    encode_params(params)
    return params


def _read_json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def wait_for_stable_json(
    path: Path, *, timeout: float = 15.0, poll_interval: float = 0.2
) -> dict | None:
    """Wait until a JSON file exists without a sibling .tmp file and parses cleanly."""
    path = Path(path)
    tmp_path = path.with_name(path.name + ".tmp")
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        if path.is_file() and not tmp_path.exists():
            try:
                data = _read_json(path)
                if isinstance(data, dict):
                    return data
            except (OSError, ValueError):
                pass
        if time.monotonic() >= deadline:
            return None
        time.sleep(poll_interval)


def match_archive_pair(
    archive_path: Path,
    report_path: Path,
    *,
    request: dict | None = None,
    expected_frozen: dict | None = None,
    expected_script_sha256: str | None = None,
    expected_experiment_id: str | None = None,
    expected_params_sha256: str | None = None,
    expected_pid: int | None = None,
    expected_session: int | None = None,
    wait_timeout: float = 0.0,
    archive: dict | None = None,
    report: dict | None = None,
) -> tuple[bool, str, dict | None, dict | None]:
    """Strictly verify archive/report pair identity. Never match by latest mtime or path."""
    archive_path = Path(archive_path)
    report_path = Path(report_path)
    if archive is None or report is None:
        if not archive_path.is_file() or not report_path.is_file():
            return False, "missing_pair_file", None, None
        if wait_timeout > 0:
            archive = wait_for_stable_json(archive_path, timeout=wait_timeout)
            report = wait_for_stable_json(report_path, timeout=wait_timeout)
        else:
            try:
                archive = _read_json(archive_path)
                report = _read_json(report_path)
            except (OSError, ValueError):
                return False, "unreadable_or_incomplete_json", None, None
    if archive is None or report is None:
        return False, "unstable_or_unreadable_json", None, None

    if any(
        archive.get(k) is None or report.get(k) != archive.get(k)
        for k in ("pid", "session", "snapshot_sha256")
    ):
        return False, "pair_identity_mismatch", archive, report

    if request is not None:
        binding = request.get("binding") or {}
        if expected_pid is None:
            expected_pid = binding.get("pid")
        if expected_session is None:
            expected_session = binding.get("session")
        if expected_experiment_id is None:
            expected_experiment_id = request.get("experiment_id") or request.get(
                "run_id"
            )
        if expected_script_sha256 is None:
            expected_script_sha256 = request.get("script_sha256")
        if expected_params_sha256 is None:
            expected_params_sha256 = request.get("params_sha256")

    # Prefer exact experiment_id when present on either side.
    rep_exp = report.get("experiment_id")
    arch_exp = archive.get("experiment_id")
    if expected_experiment_id is not None:
        if rep_exp is not None and rep_exp != expected_experiment_id:
            return False, "experiment_id_mismatch", archive, report
        if arch_exp is not None and arch_exp != expected_experiment_id:
            return False, "experiment_id_mismatch", archive, report

    if expected_pid is not None and archive.get("pid") != expected_pid:
        return False, "pid_mismatch", archive, report
    if expected_session is not None and archive.get("session") != expected_session:
        return False, "session_mismatch", archive, report
    if (
        expected_script_sha256 is not None
        and report.get("script_sha256") != expected_script_sha256
    ):
        return False, "different_script_sha256", archive, report
    if expected_frozen is not None and archive.get("input") != expected_frozen:
        return False, "frozen_input_mismatch", archive, report
    if (
        expected_params_sha256 is not None
        and report.get("params_sha256") is not None
        and report.get("params_sha256") != expected_params_sha256
    ):
        return False, "params_sha256_mismatch", archive, report

    # Without experiment_id, require strong evidence across binding/input/script.
    if (
        request is not None
        and rep_exp != expected_experiment_id
        and arch_exp != expected_experiment_id
    ):
        if expected_frozen is None or expected_script_sha256 is None:
            return False, "insufficient_identity_evidence", archive, report
        if expected_pid is None or expected_session is None:
            return False, "unbound_request_missing_experiment_id", archive, report

    return True, "matched", archive, report


def _iter_archive_candidates(records_dir: Path) -> Iterator[tuple[Path, Path]]:
    for archive in sorted(records_dir.glob("player-*.json")):
        if archive.name.endswith((".lua.json", ".scout.json")):
            continue
        report = archive.with_suffix(".lua.json")
        if report.is_file():
            yield archive, report


def recover_bound_run(
    records_dir: Path,
    *,
    pid: int,
    session: int,
    experiment_id: str | None = None,
    expected_script_sha256: str | None = None,
    expected_frozen: dict | None = None,
    expected_params_sha256: str | None = None,
    timeout: float = 15.0,
) -> dict | None:
    """Recover a single bound battle archive pair if it was written to disk cleanly."""
    records_dir = Path(records_dir)
    if not records_dir.is_dir():
        return None
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        matches = []
        for archive_path, report_path in _iter_archive_candidates(records_dir):
            ok, _, archive, _ = match_archive_pair(
                archive_path,
                report_path,
                expected_pid=pid,
                expected_session=session,
                expected_experiment_id=experiment_id,
                expected_script_sha256=expected_script_sha256,
                expected_frozen=expected_frozen,
                expected_params_sha256=expected_params_sha256,
                wait_timeout=0.5,
            )
            if ok and archive is not None:
                matches.append((archive_path, report_path))
        if len(matches) == 1:
            archive_path, report_path = matches[0]
            return {
                "pid": pid,
                "session": session,
                "record": str(archive_path.resolve()),
                "report_path": str(report_path.resolve()),
                "recovered": True,
            }
        if len(matches) > 1:
            return None
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.25)
