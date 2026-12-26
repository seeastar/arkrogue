"""Persistent research run store, pre-submission registration, and archive recovery."""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import time
from uuid import uuid4

from arkrogue.core.files import atomic_json
from arkrogue.core.state_access import file_lock as _exclusive_lock
from arkrogue.player.ledger import record_experiment
from arkrogue.player.lua_runner import load_lua_script, validate_lua_report
from arkrogue.player.sweep import encode_params
from arkrogue.player.report_analysis import analyze_lua_report

_STABLE_TMP_SUFFIX = ".tmp"
_ACTIVE_STATES = frozenset({"pending", "submitted"})
_JOURNAL_JSONL = "journal.jsonl"
_JOURNAL_MD = "journal.md"
_NOTE_KINDS = ("round", "fact", "lesson", "rejected")
_NOTE_PREFIX = {"fact": "F", "lesson": "L", "rejected": "X", "round": "R"}
_ROUND_VERDICTS = ("solved", "partial", "unsolved", "invalid")
_ROUND_VERDICT_LABELS = {
    "solved": "本轮已解决",
    "partial": "本轮部分改善",
    "unsolved": "本轮未解决",
    "invalid": "实验无效/前提未成立",
}
_DEFAULT_RECENT_ROUNDS = 5
_FINGERPRINT_FIELDS = (
    "tool_version",
    "adapter_profile",
    "material_version",
    "manifest_sha256",
    "catalog_sha256",
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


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


def canonical_json_sha256(value: dict) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256(payload).hexdigest()


def _atomic_bytes(path: Path, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid4().hex}.tmp")
    try:
        with tmp.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _read_json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _safe_relative(path: Path, base: Path | None) -> str:
    resolved = path.resolve()
    if base is not None:
        try:
            return resolved.relative_to(base.resolve()).as_posix()
        except ValueError:
            pass
    return str(resolved)


def _resolve_ref(ref: str | None, base: Path | None) -> Path | None:
    if not ref:
        return None
    candidate = Path(ref)
    if candidate.is_absolute() or base is None:
        return candidate
    return base / candidate


def wait_for_stable_json(
    path: Path, *, timeout: float = 15.0, poll_interval: float = 0.2
) -> dict | None:
    """Wait until a JSON file exists without a sibling .tmp file and parses cleanly."""
    path = Path(path)
    tmp_path = path.with_name(path.name + _STABLE_TMP_SUFFIX)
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


def _ledger_runs_dir(ledger_path: Path) -> Path:
    ledger_path = Path(ledger_path)
    return ledger_path.with_name(ledger_path.stem + ".runs")


def _completed_run_ids(ledger_path: Path) -> set[str]:
    if not ledger_path.is_file():
        return set()
    ids = set()
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        run_id = entry.get("run_id") or entry.get("experiment_id")
        if run_id:
            ids.add(str(run_id))
    return ids


def _existing_entries(ledger_path: Path) -> list[dict]:
    if not ledger_path.is_file():
        return []
    entries = []
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict):
            entries.append(data)
    return entries


class ResearchStore:
    """Portable research directory or ledger-backed pre-submission run registry."""

    def __init__(
        self,
        *,
        research_dir: Path | None = None,
        ledger_path: Path | None = None,
    ):
        if research_dir is None and ledger_path is None:
            raise ValueError("需要指定 research_dir 或 ledger_path")
        self.research_dir = Path(research_dir).resolve() if research_dir else None
        if ledger_path is not None:
            self.ledger_path = Path(ledger_path).resolve()
        else:
            self.ledger_path = self.research_dir / "experiments.jsonl"
        self.runs_dir = (
            self.research_dir / "runs"
            if self.research_dir is not None
            else _ledger_runs_dir(self.ledger_path)
        )

    @property
    def base_dir(self) -> Path:
        return (
            self.research_dir
            if self.research_dir is not None
            else self.ledger_path.parent
        )

    def ensure_layout(self) -> None:
        if self.research_dir is not None:
            (self.research_dir / "sources").mkdir(parents=True, exist_ok=True)
            (self.research_dir / "runs").mkdir(parents=True, exist_ok=True)
            task_path = self.research_dir / "task.json"
            if not task_path.exists():
                atomic_json(
                    task_path,
                    {
                        "schema": "arkrogue-research-task-v1",
                        "created_utc": _utc_now(),
                        "goal": "zero_loss",
                    },
                )
        else:
            self.ledger_path.parent.mkdir(parents=True, exist_ok=True)

    def run_dir(self, run_id: str) -> Path:
        return self.runs_dir / run_id

    def _load_source_environment(self) -> dict | None:
        if self.research_dir is None:
            return None
        env_path = self.research_dir / "sources" / "environment.json"
        if not env_path.is_file():
            return None
        try:
            data = _read_json(env_path)
            return data if isinstance(data, dict) else None
        except (OSError, ValueError):
            return None

    def preregister_run(
        self,
        *,
        script_path: Path,
        frozen: dict,
        params: dict | None = None,
        spec: dict | None = None,
        hypothesis: str = "",
        mode: str = "run",
        speed_scale: float | None = None,
        headless: bool | None = None,
        trace: dict | None = None,
        verification_mode: str | None = None,
        parent_run_id: str | None = None,
        sample: int | None = None,
        jitter_frames: int = 0,
        run_id: str | None = None,
    ) -> dict:
        """Persist immutable run inputs before sending start to Player."""
        self.ensure_layout()
        run_id = run_id or uuid4().hex
        script_path = Path(script_path).resolve()
        raw_script = script_path.read_bytes()
        script_sha = sha256(raw_script).hexdigest()
        params_sha = canonical_params_sha256(params)
        frozen_sha = canonical_json_sha256(frozen)
        target = self.run_dir(run_id)
        target.mkdir(parents=True, exist_ok=True)
        _atomic_bytes(target / "solve.lua", raw_script)
        atomic_json(target / "frozen.json", frozen)
        if spec is not None:
            atomic_json(target / "spec.json", spec)
        environment = self._load_source_environment()
        request = {
            "schema": "arkrogue-run-request-v1",
            "run_id": run_id,
            "experiment_id": run_id,
            "parent_run_id": parent_run_id,
            "created_utc": _utc_now(),
            "updated_utc": _utc_now(),
            "state": "pending",
            "mode": mode,
            "sample": sample,
            "jitter_frames": jitter_frames,
            "hypothesis": hypothesis,
            "params": params,
            "params_sha256": params_sha,
            "speed_scale": speed_scale,
            "headless": headless,
            "trace": trace,
            "verification_mode": verification_mode,
            "script_path": str(script_path),
            "script_copy": _safe_relative(target / "solve.lua", self.base_dir),
            "script_sha256": script_sha,
            "frozen_copy": _safe_relative(target / "frozen.json", self.base_dir),
            "frozen_sha256": frozen_sha,
            "spec_copy": _safe_relative(target / "spec.json", self.base_dir)
            if spec is not None
            else None,
            "binding": {"pid": None, "launch_id": None, "session": None},
            "reason": None,
            "report_ref": None,
            "archive_ref": None,
            "summary_ref": None,
        }
        if environment is not None:
            request["environment"] = environment
        atomic_json(target / "request.json", request)
        return request

    def load_request(self, run_id: str) -> dict:
        return _read_json(self.run_dir(run_id) / "request.json")

    def bind_run(
        self,
        run_id: str,
        *,
        pid: int | None,
        session: int | None,
        launch_id: str | None = None,
    ) -> dict:
        request = self.load_request(run_id)
        request["binding"] = {
            "pid": pid,
            "launch_id": launch_id,
            "session": session,
        }
        request["state"] = "submitted"
        request["updated_utc"] = _utc_now()
        atomic_json(self.run_dir(run_id) / "request.json", request)
        return request

    def mark_state(self, run_id: str, state: str, *, reason: str | None = None) -> dict:
        request = self.load_request(run_id)
        if request["state"] == "completed":
            return request
        request["state"] = state
        request["reason"] = reason
        request["updated_utc"] = _utc_now()
        atomic_json(self.run_dir(run_id) / "request.json", request)
        return request

    def complete_run(
        self,
        run_id: str,
        *,
        report: dict,
        frozen: dict | None = None,
        archive_path: Path | None = None,
        report_path: Path | None = None,
        out_path: Path | None = None,
        copy_raw: bool = True,
    ) -> dict | None:
        """Idempotently publish summary, raw report copy and exactly one ledger row."""
        lock_path = self.runs_dir / ".ledger.lock"
        with _exclusive_lock(lock_path):
            request = self.load_request(run_id)
            target = self.run_dir(run_id)
            if frozen is None:
                frozen_file = target / "frozen.json"
                if frozen_file.is_file():
                    frozen = _read_json(frozen_file)
            if frozen is None:
                raise ValueError(f"运行 {run_id} 缺少 frozen.json")

            if all(
                k in report
                for k in (
                    "integrity",
                    "goal_losses",
                    "departure_summary",
                    "progress",
                    "anomalies",
                )
            ):
                analysis = {
                    "integrity": report["integrity"],
                    "goal_losses": report["goal_losses"],
                    "departure_summary": report["departure_summary"],
                    "progress": report["progress"],
                    "anomalies": report["anomalies"],
                }
            else:
                analysis = analyze_lua_report(report)
            summary = {
                "schema": "arkrogue-run-summary-v1",
                "run_id": run_id,
                "experiment_id": run_id,
                "completed_utc": _utc_now(),
                "params_sha256": request.get("params_sha256"),
                "script_sha256": report.get("script_sha256"),
                "snapshot_sha256": report.get("snapshot_sha256"),
                "integrity": analysis["integrity"],
                "goal_losses": analysis["goal_losses"],
                "departure_summary": analysis["departure_summary"],
                "progress": analysis["progress"],
            }
            if request.get("environment") is not None:
                summary["environment"] = request["environment"]
            atomic_json(target / "summary.json", summary)

            saved_report = None
            raw_dir = target / "raw"
            if copy_raw and self.research_dir is not None:
                raw_dir.mkdir(parents=True, exist_ok=True)
                if archive_path is not None and Path(archive_path).is_file():
                    dst_arch = raw_dir / Path(archive_path).name
                    if dst_arch.resolve() != Path(archive_path).resolve():
                        _atomic_bytes(dst_arch, Path(archive_path).read_bytes())
                    request["archive_ref"] = _safe_relative(dst_arch, self.base_dir)
                dst_report = raw_dir / (
                    Path(report_path).name if report_path else f"{run_id}.lua.json"
                )
                if report_path is not None and Path(report_path).is_file():
                    if dst_report.resolve() != Path(report_path).resolve():
                        _atomic_bytes(dst_report, Path(report_path).read_bytes())
                else:
                    atomic_json(dst_report, report, compact=True)
                saved_report = dst_report
            elif report_path is not None and Path(report_path).is_file():
                saved_report = Path(report_path)

            if out_path is not None:
                atomic_json(out_path, report, compact=True)
            if saved_report is None:
                saved_report = target / "report.json"
                atomic_json(saved_report, report, compact=True)

            report_ref = _safe_relative(saved_report, self.base_dir)
            request["report_ref"] = report_ref
            request["summary_ref"] = _safe_relative(
                target / "summary.json", self.base_dir
            )

            existing = _completed_run_ids(self.ledger_path)
            entry = None
            if run_id not in existing:
                report_for_ledger = {
                    **report,
                    "progress": analysis["progress"],
                    "anomalies": analysis["anomalies"],
                }
                entry = record_experiment(
                    self.ledger_path,
                    request.get("hypothesis") or "",
                    request.get("mode") or "run",
                    frozen,
                    report_for_ledger,
                    saved_report,
                    params=request.get("params"),
                    sample=request.get("sample"),
                    jitter_frames=int(request.get("jitter_frames") or 0),
                    run_id=run_id,
                    experiment_id=run_id,
                    params_sha256=request.get("params_sha256"),
                    integrity=analysis["integrity"],
                    goal_losses=analysis["goal_losses"],
                    departure_summary=analysis["departure_summary"],
                    report_ref=report_ref,
                    archive_ref=request.get("archive_ref"),
                    skip_write_report=saved_report.is_file(),
                )
            else:
                for row in _existing_entries(self.ledger_path):
                    if (row.get("run_id") or row.get("experiment_id")) == run_id:
                        entry = row
                        break

            request["state"] = "completed"
            request["updated_utc"] = _utc_now()
            atomic_json(target / "request.json", request)
            return entry

    def list_requests(self, *, states: set[str] | None = None) -> list[dict]:
        if not self.runs_dir.is_dir():
            return []
        result = []
        for req_path in sorted(self.runs_dir.glob("*/request.json")):
            try:
                req = _read_json(req_path)
            except (OSError, ValueError):
                continue
            if states is None or req.get("state") in states:
                result.append(req)
        return result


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


def _iter_archive_candidates(
    records_dir: Path,
) -> tuple[list[tuple[Path, Path]], list[dict]]:
    records_dir = Path(records_dir)
    if not records_dir.is_dir():
        return [], []
    pairs = []
    singles = []
    seen_stems = set()
    for path in sorted(records_dir.glob("player-*.json")):
        if path.name.endswith(".lua.json") or path.name.endswith(".scout.json"):
            continue
        lua_path = path.with_suffix(".lua.json")
        seen_stems.add(lua_path.name)
        if lua_path.is_file():
            pairs.append((path, lua_path))
        else:
            singles.append(
                {
                    "kind": "archive_without_lua_report",
                    "archive": str(path.resolve()),
                    "missing": str(lua_path.resolve()),
                }
            )
    for lua_path in sorted(records_dir.glob("player-*.lua.json")):
        if lua_path.name in seen_stems:
            continue
        archive_path = lua_path.with_name(lua_path.name[: -len(".lua.json")] + ".json")
        singles.append(
            {
                "kind": "lua_report_without_archive",
                "report": str(lua_path.resolve()),
                "missing": str(archive_path.resolve()),
            }
        )
    return pairs, singles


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
    matches = []
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        pairs, _ = _iter_archive_candidates(records_dir)
        matches.clear()
        for archive_path, report_path in pairs:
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


def recover_runs(
    *,
    research_dir: Path | None = None,
    ledger: Path | None = None,
    records_dir: Path | None = None,
    import_history: bool = False,
) -> dict:
    """Reconcile pending/submitted runs and detect orphan historical archive pairs."""
    store = (
        ResearchStore(research_dir=research_dir, ledger_path=ledger)
        if research_dir is not None or ledger is not None
        else None
    )
    entries = _existing_entries(store.ledger_path) if store is not None else []
    known_identities = {}
    known_snapshots: dict[str, list[dict]] = {}
    for entry in entries:
        snap = entry.get("snapshot_sha256")
        if snap:
            known_snapshots.setdefault(snap, []).append(entry)
        pid = entry.get("pid")
        session = entry.get("session")
        script_sha = entry.get("script_sha256")
        if pid is not None and session is not None:
            known_identities[(int(pid), int(session))] = entry
        if snap and script_sha:
            known_identities[(snap, script_sha)] = entry

    pairs, single_files = (
        _iter_archive_candidates(records_dir) if records_dir is not None else ([], [])
    )
    # Also inspect known snapshots inside archive pairs on disk (helps identify B vs A).
    pair_meta = []
    for archive_path, report_path in pairs:
        try:
            archive = _read_json(archive_path)
            report = _read_json(report_path)
        except (OSError, ValueError):
            single_files.append(
                {
                    "kind": "unreadable_archive_pair",
                    "archive": str(archive_path.resolve()),
                    "report": str(report_path.resolve()),
                }
            )
            continue
        pair_meta.append((archive_path, report_path, archive, report))
        snap = archive.get("snapshot_sha256")
        if snap and snap not in known_snapshots:
            known_snapshots[snap] = []

    claimed_pairs: set[Path] = set()
    recovered = []
    ambiguous = []
    missing_archives = []

    if store is not None:
        pending = store.list_requests(states=set(_ACTIVE_STATES))
        for req in pending:
            run_id = req["run_id"]
            frozen_path = _resolve_ref(req.get("frozen_copy"), store.base_dir)
            expected_frozen = (
                _read_json(frozen_path)
                if frozen_path and frozen_path.is_file()
                else None
            )
            matched_items = []
            for archive_path, report_path, cached_archive, cached_report in pair_meta:
                ok, _, archive, report = match_archive_pair(
                    archive_path,
                    report_path,
                    request=req,
                    expected_frozen=expected_frozen,
                    archive=cached_archive,
                    report=cached_report,
                )
                if ok and archive is not None and report is not None:
                    matched_items.append((archive_path, report_path, archive, report))
            if len(matched_items) == 1:
                archive_path, report_path, archive, report = matched_items[0]
                claimed_pairs.add(archive_path.resolve())
                try:
                    analysis = analyze_lua_report(report)
                    enriched = (
                        {
                            **report,
                            "unit_lifecycle": analysis["unit_lifecycle"],
                            "anomalies": analysis["anomalies"],
                            "progress": analysis["progress"],
                        }
                        if report.get("schema") == "arkrogue-lua-report-v1"
                        else {**report, **analysis}
                    )
                    validate_lua_report(enriched)
                except Exception as error:
                    ambiguous.append(
                        {
                            "run_id": run_id,
                            "reason": f"report_validation_failed: {error}",
                            "archive": str(archive_path.resolve()),
                            "report": str(report_path.resolve()),
                        }
                    )
                    continue
                entry = store.complete_run(
                    run_id,
                    report={
                        **enriched,
                        "params": req.get("params") or report.get("params", {}),
                    },
                    frozen=expected_frozen or archive.get("input"),
                    archive_path=archive_path,
                    report_path=report_path,
                )
                known_identities[(int(archive["pid"]), int(archive["session"]))] = (
                    entry or {}
                )
                known_identities[
                    (archive["snapshot_sha256"], report["script_sha256"])
                ] = entry or {}
                recovered.append(
                    {
                        "run_id": run_id,
                        "pid": archive["pid"],
                        "session": archive["session"],
                        "archive": str(archive_path.resolve()),
                        "report": str(report_path.resolve()),
                        "integrity_status": analysis["integrity"]["status"],
                        "ledger_entry_id": (entry or {}).get("run_id"),
                    }
                )
            elif len(matched_items) > 1:
                ambiguous.append(
                    {
                        "run_id": run_id,
                        "reason": "multiple_matching_archives",
                        "candidates": [
                            str(item[0].resolve()) for item in matched_items
                        ],
                    }
                )
            else:
                missing_archives.append(
                    {
                        "run_id": run_id,
                        "state": req.get("state"),
                        "binding": req.get("binding"),
                        "reason": (
                            "submitted_but_archive_missing"
                            if req.get("state") == "submitted"
                            else "interrupted_before_start_receipt"
                        ),
                    }
                )

    unmatched_archives = []
    imported = []
    # Index all archive pairs by snapshot_sha256 to explain same-input/different-script relations.
    all_pairs_by_snap: dict[str, list[dict]] = {}
    for archive_path, report_path, archive, report in pair_meta:
        snap = archive.get("snapshot_sha256")
        if snap:
            all_pairs_by_snap.setdefault(snap, []).append(
                {
                    "pid": archive.get("pid"),
                    "session": archive.get("session"),
                    "script_sha256": report.get("script_sha256"),
                    "archive": str(archive_path.resolve()),
                }
            )

    for archive_path, report_path, archive, report in pair_meta:
        if archive_path.resolve() in claimed_pairs:
            continue
        pid = archive.get("pid")
        session = archive.get("session")
        snap = archive.get("snapshot_sha256")
        script_sha = report.get("script_sha256")
        if (
            pid is not None
            and session is not None
            and (int(pid), int(session)) in known_identities
        ) or (snap and script_sha and (snap, script_sha) in known_identities):
            continue
        if (
            report.get("pid") != pid
            or report.get("session") != session
            or report.get("snapshot_sha256") != snap
        ):
            single_files.append(
                {
                    "kind": "mismatched_archive_pair",
                    "archive": str(archive_path.resolve()),
                    "report": str(report_path.resolve()),
                }
            )
            continue
        same_input_others = [
            item
            for item in all_pairs_by_snap.get(snap, ())
            if item["script_sha256"] != script_sha
        ]
        same_input_ledger = [
            row
            for row in known_snapshots.get(snap, ())
            if row.get("script_sha256") != script_sha
        ]
        if same_input_others or same_input_ledger:
            relation = "same_input_different_script"
        else:
            relation = "standalone_unrecorded"
        analysis = analyze_lua_report(report)
        info = {
            "pid": pid,
            "session": session,
            "snapshot_sha256": snap,
            "script_sha256": script_sha,
            "outcome": report.get("outcome"),
            "integrity_status": analysis["integrity"]["status"],
            "integrity_reasons": analysis["integrity"]["reasons"],
            "relation": relation,
            "params_known": "params" in report
            and isinstance(report.get("params"), dict),
            "archive": str(archive_path.resolve()),
            "report": str(report_path.resolve()),
            "same_input_other_archives": [
                {
                    "pid": o["pid"],
                    "session": o["session"],
                    "script_sha256": o["script_sha256"],
                }
                for o in same_input_others
            ],
            "note": (
                "未入账独立历史场次（与同目录或账本中其他场次输入相同但脚本哈希不同，严禁冒充同一脚本或参数）"
                if relation == "same_input_different_script"
                else "未入账独立历史场次"
            ),
        }
        if import_history and store is not None:
            frozen = archive.get("input")
            if isinstance(frozen, dict):
                run_id = f"hist-{pid}-{session}-{uuid4().hex[:8]}"
                store.ensure_layout()
                target = store.run_dir(run_id)
                target.mkdir(parents=True, exist_ok=True)
                atomic_json(target / "frozen.json", frozen)
                params_val = report.get("params") if info["params_known"] else None
                request = {
                    "schema": "arkrogue-run-request-v1",
                    "run_id": run_id,
                    "experiment_id": report.get("experiment_id") or run_id,
                    "parent_run_id": None,
                    "created_utc": _utc_now(),
                    "updated_utc": _utc_now(),
                    "state": "unverified",
                    "mode": "history_import",
                    "sample": None,
                    "jitter_frames": 0,
                    "hypothesis": info["note"],
                    "params": params_val,
                    "params_sha256": canonical_params_sha256(params_val),
                    "params_unknown": not info["params_known"],
                    "speed_scale": None,
                    "headless": None,
                    "script_path": report.get("script_path"),
                    "script_copy": None,
                    "script_sha256": script_sha,
                    "frozen_copy": _safe_relative(
                        target / "frozen.json", store.base_dir
                    ),
                    "frozen_sha256": canonical_json_sha256(frozen),
                    "spec_copy": None,
                    "binding": {"pid": pid, "launch_id": None, "session": session},
                    "reason": "params_unknown"
                    if not info["params_known"]
                    else "imported_history",
                    "report_ref": None,
                    "archive_ref": None,
                    "summary_ref": None,
                }
                atomic_json(target / "request.json", request)
                enriched = (
                    {
                        **report,
                        "unit_lifecycle": analysis["unit_lifecycle"],
                        "anomalies": analysis["anomalies"],
                        "progress": analysis["progress"],
                    }
                    if report.get("schema") == "arkrogue-lua-report-v1"
                    else {**report, **analysis}
                )
                entry = store.complete_run(
                    run_id,
                    report=enriched,
                    frozen=frozen,
                    archive_path=archive_path,
                    report_path=report_path,
                )
                imported.append(
                    {
                        **info,
                        "run_id": run_id,
                        "ledger_entry_id": (entry or {}).get("run_id"),
                    }
                )
                continue
        unmatched_archives.append(info)

    return {
        "schema": "arkrogue-lua-recover-v1",
        "new_battles_started": 0,
        "recovered": recovered,
        "imported": imported,
        "missing_archives": missing_archives,
        "ambiguous": ambiguous,
        "incomplete_pairs": single_files,
        "unmatched_archives": unmatched_archives,
    }


def format_recover_report(result: dict) -> str:
    lines = [
        "## 实验恢复与归档核对",
        f"新增战斗数：{result['new_battles_started']}",
        f"已恢复入账：{len(result['recovered'])}，已导入历史：{len(result['imported'])}，"
        f"缺失归档：{len(result['missing_archives'])}，歧义冲突：{len(result['ambiguous'])}，"
        f"单文件/损坏：{len(result['incomplete_pairs'])}，未入账独立归档：{len(result['unmatched_archives'])}",
    ]
    for title, key in (
        ("已恢复场次", "recovered"),
        ("已导入历史", "imported"),
        ("缺失归档", "missing_archives"),
        ("歧义冲突", "ambiguous"),
        ("单文件/损坏", "incomplete_pairs"),
        ("未入账独立归档", "unmatched_archives"),
    ):
        items = result.get(key) or ()
        if not items:
            continue
        lines.append(f"\n### {title}（{len(items)}）")
        for item in items:
            lines.append("- " + json.dumps(item, ensure_ascii=False))
    return "\n".join(lines)


def source_fingerprint(
    *,
    tool_version: str | None = None,
    adapter_profile: str | None = None,
    material_version: str | None = None,
    manifest_sha256: str | None = None,
    catalog_sha256: str | None = None,
) -> dict:
    """Build a normalized tool/material/catalog digest snapshot for cache checks."""
    return {
        "tool_version": tool_version,
        "adapter_profile": adapter_profile,
        "material_version": material_version,
        "manifest_sha256": manifest_sha256,
        "catalog_sha256": catalog_sha256,
    }


def _clean_fingerprint(value: dict | None) -> dict | None:
    if not isinstance(value, dict):
        return None
    if not any(value.get(field) is not None for field in _FINGERPRINT_FIELDS):
        return None
    return {field: value.get(field) for field in _FINGERPRINT_FIELDS}


def _evaluate_cache_validity(recorded: dict | None, current: dict | None) -> dict:
    rec = _clean_fingerprint(recorded)
    cur = _clean_fingerprint(current)
    if rec is None:
        return {
            "status": "unknown",
            "changed_fields": [],
            "unchecked_fields": list(_FINGERPRINT_FIELDS),
            "reason": "未记录工具/材料/目录摘要，无法判定缓存有效性",
        }
    if cur is None:
        return {
            "status": "not_checked",
            "changed_fields": [],
            "unchecked_fields": list(_FINGERPRINT_FIELDS),
            "reason": "当前无可用本地环境摘要，离线未核对缓存是否过期",
        }
    changed = []
    unchecked = []
    for field in _FINGERPRINT_FIELDS:
        old_val = rec.get(field)
        new_val = cur.get(field)
        if not old_val or not new_val:
            unchecked.append(field)
            continue
        if old_val != new_val:
            changed.append(field)
    if changed:
        return {
            "status": "stale",
            "changed_fields": changed,
            "unchecked_fields": unchecked,
            "reason": "环境摘要已变更：" + ", ".join(changed),
        }
    reason = "工具/材料/目录摘要与记录一致"
    if unchecked:
        reason = "无法确认缓存有效性（未核对：" + ", ".join(unchecked) + "）"
    return {
        "status": "unknown" if unchecked else "valid",
        "changed_fields": [],
        "unchecked_fields": unchecked,
        "reason": reason,
    }


def _rel_if_inside(path: Path | None, root: Path) -> str | None:
    if path is None:
        return None
    resolved = path.resolve()
    root_resolved = root.resolve()
    if resolved.is_relative_to(root_resolved):
        return resolved.relative_to(root_resolved).as_posix()
    return None


def _resolve_local_file(ref: str | None, root: Path) -> Path | None:
    if not ref:
        return None
    candidate = Path(ref)
    if not candidate.is_absolute():
        resolved = (root / candidate).resolve()
        if resolved.is_file() and resolved.is_relative_to(root.resolve()):
            return resolved
        return None
    return None


def _load_optional_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = _read_json(path)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _index_local_runs(root: Path) -> dict:
    runs_dir = root / "runs"
    by_run_id: dict[str, dict] = {}
    by_snap_script: dict[tuple[str, str], list[dict]] = {}
    by_snapshot: dict[str, list[dict]] = {}
    if not runs_dir.is_dir():
        return {
            "by_run_id": by_run_id,
            "by_snap_script": by_snap_script,
            "by_snapshot": by_snapshot,
        }
    for directory in sorted(runs_dir.iterdir()):
        if not directory.is_dir():
            continue
        run_id = directory.name
        req = _load_optional_json(directory / "request.json")
        summary = _load_optional_json(directory / "summary.json")
        report_path = _resolve_local_file((req or {}).get("report_ref"), root)
        if report_path is None:
            raw_dir = directory / "raw"
            raw_reports = sorted(raw_dir.glob("*.lua.json")) if raw_dir.is_dir() else []
            if len(raw_reports) == 1:
                report_path = raw_reports[0].resolve()
            elif (directory / "report.json").is_file():
                report_path = (directory / "report.json").resolve()
        archive_path = _resolve_local_file((req or {}).get("archive_ref"), root)
        if archive_path is None:
            raw_dir = directory / "raw"
            raw_archives = (
                [
                    p
                    for p in sorted(raw_dir.glob("player-*.json"))
                    if not p.name.endswith(".lua.json")
                    and not p.name.endswith(".scout.json")
                ]
                if raw_dir.is_dir()
                else []
            )
            if len(raw_archives) == 1:
                archive_path = raw_archives[0].resolve()
        script_path = _resolve_local_file((req or {}).get("script_copy"), root)
        if script_path is None and (directory / "solve.lua").is_file():
            script_path = (directory / "solve.lua").resolve()
        frozen_path = _resolve_local_file((req or {}).get("frozen_copy"), root)
        if frozen_path is None and (directory / "frozen.json").is_file():
            frozen_path = (directory / "frozen.json").resolve()
        summary_path = (
            (directory / "summary.json").resolve()
            if (directory / "summary.json").is_file()
            else None
        )
        snap_sha = (summary or {}).get("snapshot_sha256")
        script_sha = (req or {}).get("script_sha256") or (summary or {}).get(
            "script_sha256"
        )
        if (snap_sha is None or script_sha is None) and report_path is not None:
            rep = _load_optional_json(report_path)
            if rep is not None:
                snap_sha = snap_sha or rep.get("snapshot_sha256")
                script_sha = script_sha or rep.get("script_sha256")
        item = {
            "run_id": run_id,
            "dir": directory.resolve(),
            "request": req,
            "summary": summary,
            "report_path": report_path,
            "archive_path": archive_path,
            "script_path": script_path,
            "frozen_path": frozen_path,
            "summary_path": summary_path,
            "snapshot_sha256": snap_sha,
            "script_sha256": script_sha,
        }
        by_run_id[run_id] = item
        if snap_sha:
            by_snapshot.setdefault(snap_sha, []).append(item)
            if script_sha:
                by_snap_script.setdefault((snap_sha, script_sha), []).append(item)
    return {
        "by_run_id": by_run_id,
        "by_snap_script": by_snap_script,
        "by_snapshot": by_snapshot,
    }


def verified_params(params: dict | None, expected_sha256: str | None) -> dict:
    if params is None and expected_sha256 == canonical_params_sha256({}):
        params = {}
    if params is None or (
        expected_sha256 and canonical_params_sha256(params) != expected_sha256
    ):
        raise ValueError("原参数缺失或摘要不匹配，请用 --params 提供原参数")
    encode_params(params)
    return params


def _script_matches(path: Path | None, digest: str | None) -> bool:
    if not path or not digest:
        return False
    try:
        return load_lua_script(path)["sha256"] == digest
    except (OSError, ValueError):
        return False


def _inspect_replay_capabilities(
    *,
    script_path: Path | None,
    expected_script_sha256: str | None,
    report_path: Path | None,
    frozen_path: Path | None,
    request: dict,
    params_sha256: str | None,
) -> tuple[bool, list[str], str]:
    report = _load_optional_json(report_path) if report_path else None
    available = _script_matches(script_path, expected_script_sha256)
    if not report:
        return available, [], "缺少可读取的战报"
    caps = ["analyze"]
    if isinstance(report.get("executed_axis"), list):
        caps.append("replay")
    fallback = "仅可分析/动作回放" if "replay" in caps else "仅可分析"
    if not available or report.get("script_sha256") != expected_script_sha256:
        return False, caps, f"脚本缺失或摘要不匹配，{fallback}"
    frozen = _load_optional_json(frozen_path) if frozen_path else None
    if not frozen or canonical_json_sha256(frozen) != request.get("frozen_sha256"):
        return True, caps, f"冻结输入缺失或摘要不匹配，{fallback}"
    params = report.get("params")
    if params is None and report.get("experiment_id") == request.get("experiment_id"):
        params = request.get("params")
    try:
        params = verified_params(params, report.get("params_sha256"))
        verified_params(params, params_sha256)
    except ValueError as error:
        return True, caps, f"{error}，{fallback}"
    caps.append("script")
    return True, caps, "支持" + fallback.removeprefix("仅可") + "与动态复跑"


def _resolve_migrated_ref(
    raw_ref: str | None,
    root: Path,
    *,
    run_id: str | None,
    snapshot_sha256: str | None,
    script_sha256: str | None,
    index: dict,
    kind: str,
) -> tuple[Path | None, str | None, dict | None]:
    """Resolve a report/archive reference relative to root, mapping stale absolute paths by hash."""
    field = "report_path" if kind == "report" else "archive_path"
    local = _resolve_local_file(raw_ref, root)
    if local is not None:
        return local, _rel_if_inside(local, root), None
    basis = None
    matched = None
    if run_id and run_id in index["by_run_id"]:
        candidate = index["by_run_id"][run_id]
        if candidate[field] is not None:
            matched = candidate[field]
            basis = "run_id"
    if matched is None and snapshot_sha256 and script_sha256:
        candidates = [
            item
            for item in index["by_snap_script"].get(
                (snapshot_sha256, script_sha256), ()
            )
            if item[field] is not None
        ]
        if len(candidates) == 1:
            matched = candidates[0][field]
            basis = "snapshot_and_script_sha256"
    if matched is not None:
        rel = _rel_if_inside(matched, root)
        migration = (
            {
                "run_id": run_id,
                "kind": kind,
                "original_ref": raw_ref,
                "mapped_ref": rel,
                "basis": basis,
            }
            if raw_ref and raw_ref != rel
            else None
        )
        return matched, rel, migration
    if raw_ref and Path(raw_ref).is_absolute():
        candidate = Path(raw_ref)
        if candidate.is_file():
            return candidate, raw_ref, None
    return None, None, None


def init_research(
    research_dir: Path,
    *,
    spec: dict | None = None,
    frozen: dict | None = None,
    goal: str = "zero_loss",
    allow_temp_loss: bool = False,
    hypothesis: str = "",
    allowed_variables: list[str] | None = None,
    source_info: dict | None = None,
    overwrite: bool = False,
) -> dict:
    """Initialize a portable research directory with task.json and sources/ snapshots."""
    if not goal or not isinstance(goal, str):
        raise ValueError("研究目标 goal 不能为空")
    root = Path(research_dir).resolve()
    (root / "sources").mkdir(parents=True, exist_ok=True)
    (root / "runs").mkdir(parents=True, exist_ok=True)
    task_path = root / "task.json"
    existing = _load_optional_json(task_path)
    if existing and not overwrite:
        if spec is not None and existing.get("spec_sha256"):
            if canonical_json_sha256(spec) != existing.get("spec_sha256"):
                raise ValueError(
                    "研究目录已绑定不同规格；请使用新目录或显式传入 --overwrite"
                )
        if frozen is not None and existing.get("frozen_sha256"):
            if canonical_json_sha256(frozen) != existing.get("frozen_sha256"):
                raise ValueError(
                    "研究目录已绑定不同冻结输入；请使用新目录或显式传入 --overwrite"
                )

    now = _utc_now()
    spec_ref = existing.get("spec_ref") if existing and not overwrite else None
    spec_sha = existing.get("spec_sha256") if existing and not overwrite else None
    if spec is not None:
        atomic_json(root / "sources" / "spec.json", spec)
        spec_ref = "sources/spec.json"
        spec_sha = canonical_json_sha256(spec)

    frozen_ref = existing.get("frozen_ref") if existing and not overwrite else None
    frozen_sha = existing.get("frozen_sha256") if existing and not overwrite else None
    if frozen is not None:
        atomic_json(root / "sources" / "frozen.json", frozen)
        frozen_ref = "sources/frozen.json"
        frozen_sha = canonical_json_sha256(frozen)

    sources_ref = existing.get("sources_ref") if existing and not overwrite else None
    environment = (
        _clean_fingerprint(source_info)
        if source_info is not None
        else (existing.get("environment") if existing and not overwrite else None)
    )
    if source_info is not None:
        env_doc = {
            "schema": "arkrogue-research-sources-v1",
            "recorded_utc": now,
            **source_info,
        }
        atomic_json(root / "sources" / "environment.json", env_doc)
        sources_ref = "sources/environment.json"

    task = {
        "schema": "arkrogue-research-task-v1",
        "created_utc": (
            existing.get("created_utc")
            if existing and existing.get("created_utc")
            else now
        ),
        "updated_utc": now,
        "goal": goal,
        "allow_temp_loss": bool(allow_temp_loss),
        "hypothesis": hypothesis
        or (existing.get("hypothesis", "") if existing and not overwrite else ""),
        "allowed_variables": (
            list(dict.fromkeys(allowed_variables))
            if allowed_variables is not None
            else (
                existing.get("allowed_variables", [])
                if existing and not overwrite
                else []
            )
        ),
        "spec_ref": spec_ref,
        "spec_sha256": spec_sha,
        "frozen_ref": frozen_ref,
        "frozen_sha256": frozen_sha,
        "sources_ref": sources_ref,
        "environment": environment,
    }
    atomic_json(task_path, task)
    render_research_journal(root, current_environment=environment)
    return {"research_dir": str(root), "task": task, "journal_ref": _JOURNAL_MD}


def _load_journal_notes(root: Path) -> list[dict]:
    path = root / _JOURNAL_JSONL
    if not path.is_file():
        return []
    notes = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("note_id"):
            notes.append(item)
    return notes


def _next_note_id(notes: list[dict], kind: str) -> str:
    prefix = _NOTE_PREFIX[kind]
    max_seq = 0
    for item in notes:
        nid = str(item.get("note_id") or "")
        if nid.startswith(prefix) and nid[len(prefix) :].isdigit():
            max_seq = max(max_seq, int(nid[len(prefix) :]))
    return f"{prefix}{max_seq + 1}"


def _next_round_number(notes: list[dict]) -> int:
    max_round = 0
    for item in notes:
        if item.get("kind") != "round":
            continue
        val = item.get("round_number")
        if isinstance(val, int) and val > max_round:
            max_round = val
    return max_round + 1


def _evaluate_note_staleness(
    note: dict,
    *,
    task: dict | None,
    current_environment: dict | None,
) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if isinstance(task, dict):
        cur_spec = task.get("spec_sha256")
        rec_spec = note.get("spec_sha256")
        if cur_spec and rec_spec and cur_spec != rec_spec:
            reasons.append("规格已变更")
        cur_frozen = task.get("frozen_sha256")
        rec_frozen = note.get("frozen_sha256")
        if cur_frozen and rec_frozen and cur_frozen != rec_frozen:
            reasons.append("冻结输入已变更")
    rec_env = note.get("environment")
    env_check = _evaluate_cache_validity(rec_env, current_environment)
    if env_check["status"] == "stale":
        reasons.append(env_check["reason"])
    return bool(reasons), reasons


def _short_run_id(run_id: str) -> str:
    return run_id[:8] if len(run_id) > 8 else run_id


def _format_evidence_badges(note: dict, *, max_runs: int = 3) -> str:
    parts: list[str] = []
    run_ev = list(note.get("run_evidence") or ())
    if run_ev:
        shown = run_ev[:max_runs]
        run_tags = []
        for item in shown:
            rid = _short_run_id(str(item.get("run_id") or "?"))
            outcome = item.get("outcome") or "?"
            integrity = item.get("integrity_status") or "unknown"
            tag = f"run:{rid}({outcome}"
            if integrity != "complete":
                tag += f",不完整:{integrity}"
            elif item.get("zero_loss_satisfied") is True:
                tag += ",零损"
            tag += ")"
            run_tags.append(tag)
        if len(run_ev) > max_runs:
            run_text = f"{', '.join(run_tags)} 等 {len(run_ev)} 场"
        else:
            run_text = ", ".join(run_tags)
        parts.append(run_text)
    for ev in note.get("evidence") or ():
        parts.append(str(ev))
    return ", ".join(parts)


def _format_verdict_badge(note: dict) -> str:
    verdict = str(note.get("verdict") or "").strip()
    label = _ROUND_VERDICT_LABELS.get(verdict)
    return f"[{label}]" if label else ""


def _format_note_flags(note: dict) -> str:
    flags: list[str] = []
    if note.get("stale"):
        reasons = "；".join(note.get("stale_reasons") or ())
        flags.append(f"[可能过时: {reasons}]" if reasons else "[可能过时]")
    if note.get("has_incomplete_run"):
        flags.append("[含不完整战报]")
    return (" " + " ".join(flags)) if flags else ""


def _analyze_journal(
    root: Path,
    *,
    task: dict | None,
    current_environment: dict | None = None,
    recent_rounds: int = _DEFAULT_RECENT_ROUNDS,
) -> dict:
    if recent_rounds < 1:
        raise ValueError("--recent-rounds 必须为正整数")
    raw_notes = _load_journal_notes(root)
    superseded_by: dict[str, list[str]] = {}
    for item in raw_notes:
        nid = str(item.get("note_id") or "")
        for target_id in item.get("supersedes") or ():
            superseded_by.setdefault(str(target_id), []).append(nid)

    enriched: list[dict] = []
    for item in raw_notes:
        nid = str(item.get("note_id") or "")
        stale, stale_reasons = _evaluate_note_staleness(
            item, task=task, current_environment=current_environment
        )
        run_evidence = item.get("run_evidence") or []
        has_incomplete = any(
            (ev.get("integrity_status") or "unknown") != "complete"
            for ev in run_evidence
        )
        by_ids = superseded_by.get(nid, [])
        status = "superseded" if by_ids else "active"
        enriched.append(
            {
                **item,
                "status": status,
                "superseded_by": by_ids,
                "stale": stale,
                "stale_reasons": stale_reasons,
                "has_incomplete_run": has_incomplete,
            }
        )

    active_facts = [
        n for n in enriched if n.get("kind") == "fact" and n["status"] == "active"
    ]
    active_lessons = [
        n for n in enriched if n.get("kind") == "lesson" and n["status"] == "active"
    ]
    active_rejected = [
        n for n in enriched if n.get("kind") == "rejected" and n["status"] == "active"
    ]
    all_rounds = [n for n in enriched if n.get("kind") == "round"]
    superseded_notes = [n for n in enriched if n["status"] == "superseded"]

    return {
        "journal_ref": _JOURNAL_MD,
        "journal_exists": (root / _JOURNAL_MD).is_file(),
        "counts": {
            "total": len(enriched),
            "active_facts": len(active_facts),
            "active_lessons": len(active_lessons),
            "active_rejected": len(active_rejected),
            "rounds": len(all_rounds),
            "superseded": len(superseded_notes),
            "stale": sum(1 for n in enriched if n["stale"] and n["status"] == "active"),
            "incomplete_evidence": sum(
                1
                for n in enriched
                if n["has_incomplete_run"] and n["status"] == "active"
            ),
        },
        "active_facts": active_facts,
        "active_lessons": active_lessons,
        "active_rejected": active_rejected,
        "recent_rounds": all_rounds[-recent_rounds:],
        "all_rounds": all_rounds,
        "superseded_notes": superseded_notes,
    }


def render_research_journal(
    research_dir: Path, *, current_environment: dict | None = None
) -> Path:
    """Atomically render research_dir/journal.md from journal.jsonl."""
    root = Path(research_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    task = _load_optional_json(root / "task.json")
    sources_env = _load_optional_json(root / "sources" / "environment.json")
    env = current_environment or sources_env or (task or {}).get("environment")
    analysis = _analyze_journal(root, task=task, current_environment=env)

    lines = [
        "<!-- 此文件由 arkrogue research note 自动生成，请勿手改以免被覆盖；写入请使用 arkrogue research note -->",
        "# 研究日志（战术经验库与防死循环速查）",
        "",
        f"- 目标：{(task or {}).get('goal') or '未初始化'}",
        f"- 统计：有效事实 {analysis['counts']['active_facts']} 条 · "
        f"有效经验 {analysis['counts']['active_lessons']} 条 · "
        f"有效已否决假设 {analysis['counts']['active_rejected']} 条 · "
        f"轮次复盘 {analysis['counts']['rounds']} 轮 · "
        f"已推翻归档 {analysis['counts']['superseded']} 条",
        "",
        "## 一、已核实事实（当前有效）",
        "",
    ]
    if analysis["active_facts"]:
        for item in analysis["active_facts"]:
            cond = f"（前提：{item['condition']}）" if item.get("condition") else ""
            ev = _format_evidence_badges(item)
            ev_text = f"｜证据：`{ev}`" if ev else ""
            sup_text = (
                f"｜推翻：{', '.join(item['supersedes'])}"
                if item.get("supersedes")
                else ""
            )
            lines.append(
                f"- **`{item['note_id']}`** {item['summary']}{cond}{ev_text}{sup_text}"
                f"{_format_note_flags(item)}"
            )
    else:
        lines.append("（暂无记录）")

    lines.extend(
        [
            "",
            "## 二、已验证有效经验与打法规律（当前有效）",
            "",
            "> 即使整局未通关，只要某轮解决了本轮要解决的局部问题，有效改动也应沉淀于此并保留。",
            "",
        ]
    )
    if analysis["active_lessons"]:
        for item in analysis["active_lessons"]:
            cond = f"（适用：{item['condition']}）" if item.get("condition") else ""
            ev = _format_evidence_badges(item)
            ev_text = f"｜证据：`{ev}`" if ev else ""
            sup_text = (
                f"｜推翻：{', '.join(item['supersedes'])}"
                if item.get("supersedes")
                else ""
            )
            lines.append(
                f"- **`{item['note_id']}`** {item['summary']}{cond}{ev_text}{sup_text}"
                f"{_format_note_flags(item)}"
            )
    else:
        lines.append("（暂无记录）")

    lines.extend(
        [
            "",
            "## 三、特定前提下已否决假设（当前有效）",
            "",
            "> 仅禁止在**相同前提**下重复验证；若发现新变量或新前提，请用 `--supersede <id>` 显式重开。",
            "",
        ]
    )
    if analysis["active_rejected"]:
        for item in analysis["active_rejected"]:
            cond = item.get("condition") or "未注明前提"
            ev = _format_evidence_badges(item)
            ev_text = f"｜证据：`{ev}`" if ev else ""
            sup_text = (
                f"｜推翻：{', '.join(item['supersedes'])}"
                if item.get("supersedes")
                else ""
            )
            lines.append(
                f"- **`{item['note_id']}`** [前提：{cond}] {item['summary']}"
                f"{ev_text}{sup_text}{_format_note_flags(item)}"
            )
    else:
        lines.append("（暂无记录）")

    lines.extend(["", "## 四、轮次复盘时间线", ""])
    if analysis["all_rounds"]:
        for item in analysis["all_rounds"]:
            rnum = item.get("round_number")
            title_suffix = f"（第 {rnum} 轮）" if rnum is not None else ""
            verdict_badge = _format_verdict_badge(item)
            verdict_text = f" {verdict_badge}" if verdict_badge else ""
            status_tag = (
                f" [已被 {', '.join(item['superseded_by'])} 推翻]"
                if item["status"] == "superseded"
                else ""
            )
            lines.append(
                f"### `{item['note_id']}`{title_suffix}{verdict_text} {item['created_utc']}"
                f"{status_tag}{_format_note_flags(item)}"
            )
            if item.get("condition"):
                lines.append(f"- **前提/变更**：{item['condition']}")
            if item.get("problem"):
                lines.append(f"- **本轮问题**：{item['problem']}")
            if item.get("solution"):
                lines.append(f"- **采取方案**：{item['solution']}")
            if item.get("result"):
                lines.append(f"- **实测结果**：{item['result']}")
            elif item.get("summary"):
                lines.append(f"- **摘要**：{item['summary']}")
            if item.get("cause"):
                lines.append(f"- **实测根因**：{item['cause']}")
            if item.get("takeaway"):
                lines.append(f"- **本轮经验**：{item['takeaway']}")
            if item.get("supersedes"):
                lines.append(f"- **推翻/重开**：{', '.join(item['supersedes'])}")
            ev = _format_evidence_badges(item)
            if ev:
                lines.append(f"- **关联证据**：`{ev}`")
            lines.append("")
    else:
        lines.append("（暂无轮次复盘记录）")

    if analysis["superseded_notes"]:
        lines.extend(["", "## 五、已推翻/历史记录归档", ""])
        for item in analysis["superseded_notes"]:
            cond = f"（原前提：{item['condition']}）" if item.get("condition") else ""
            text = (
                item.get("summary") or item.get("result") or item.get("problem") or ""
            )
            lines.append(
                f"- ~~`{item['note_id']}`~~ ({item['kind']}) {text}{cond} "
                f"→ 已被 `{', '.join(item['superseded_by'])}` 推翻/重开"
            )

    content = "\n".join(lines).rstrip() + "\n"
    target = root / _JOURNAL_MD
    _atomic_bytes(target, content.encode("utf-8"))
    return target


def append_research_note(
    research_dir: Path,
    *,
    kind: str,
    summary: str = "",
    condition: str = "",
    problem: str = "",
    solution: str = "",
    result: str = "",
    verdict: str = "",
    cause: str = "",
    takeaway: str = "",
    round_number: int | None = None,
    run_ids: list[str] | None = None,
    evidence: list[str] | None = None,
    supersedes: list[str] | None = None,
    current_environment: dict | None = None,
) -> dict:
    """Append a structured research note to journal.jsonl and re-render journal.md."""
    if kind not in _NOTE_KINDS:
        raise ValueError(
            f"不支持的记录类型：{kind!r}（可选：{', '.join(_NOTE_KINDS)}）"
        )
    root = Path(research_dir).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"找不到研究目录：{root}")

    summary = (summary or "").strip()
    condition = (condition or "").strip()
    problem = (problem or "").strip()
    solution = (solution or "").strip()
    result = (result or "").strip()
    verdict = (verdict or "").strip()
    cause = (cause or "").strip()
    takeaway = (takeaway or "").strip()

    if verdict:
        if kind != "round":
            raise ValueError("--verdict 仅适用于 --kind round")
        if verdict not in _ROUND_VERDICTS:
            raise ValueError(
                f"不支持的 --verdict：{verdict!r}（可选：{', '.join(_ROUND_VERDICTS)}）"
            )

    if kind == "round":
        filled = sum(bool(v) for v in (problem, solution, result))
        if filled < 2 and not (summary and filled >= 1):
            raise ValueError(
                "记录 round 至少需填写 --problem、--solution、--result 中的两项"
            )
        if round_number is not None and round_number < 1:
            raise ValueError("--round 必须为正整数")
        if not summary:
            summary = takeaway or result or problem or solution
    else:
        if not summary:
            raise ValueError(f"记录 {kind} 必须填写 --summary")

    clean_runs = list(
        dict.fromkeys(r.strip() for r in (run_ids or ()) if r and r.strip())
    )
    clean_evidence = list(
        dict.fromkeys(e.strip() for e in (evidence or ()) if e and e.strip())
    )
    clean_supersedes = list(
        dict.fromkeys(s.strip() for s in (supersedes or ()) if s and s.strip())
    )

    warnings: list[str] = []
    if kind == "rejected" and not condition:
        warnings.append(
            "rejected 未填写 --condition（失败前提），建议补充以避免后续误判或过早剪枝"
        )
    if kind == "round":
        if not verdict:
            warnings.append(
                "round 未填写 --verdict（solved/partial/unsolved/invalid），建议区分本轮目标是否解决与整局胜负"
            )
        if not cause:
            warnings.append(
                "round 未填写 --cause（实测根因），建议结合 lua inspect 写明阵亡/漏怪/回转根因，避免纯记账"
            )

    lock_path = root / ".journal.lock"
    with _exclusive_lock(lock_path):
        existing_notes = _load_journal_notes(root)
        existing_ids = {str(n.get("note_id")) for n in existing_notes}
        for target_id in clean_supersedes:
            if target_id not in existing_ids:
                raise ValueError(f"找不到要推翻的记录编号：{target_id}")

        run_evidence: list[dict] = []
        if clean_runs:
            index = _index_local_runs(root)
            ledger_by_run = {
                str(row.get("run_id") or row.get("experiment_id") or ""): row
                for row in _existing_entries(root / "experiments.jsonl")
            }
            for rid in clean_runs:
                local = index["by_run_id"].get(rid)
                ledger_row = ledger_by_run.get(rid)
                if local is None and ledger_row is None:
                    raise ValueError(f"研究目录中找不到关联的运行记录：{rid}")
                summary_doc = (local or {}).get("summary") or {}
                integrity = (
                    summary_doc.get("integrity")
                    or (ledger_row or {}).get("integrity")
                    or {}
                )
                integrity_status = integrity.get("status") or "unknown"
                progress = (
                    summary_doc.get("progress")
                    or (ledger_row or {}).get("progress")
                    or {}
                )
                goal_losses = (
                    summary_doc.get("goal_losses")
                    or (ledger_row or {}).get("goal_losses")
                    or {}
                )
                run_evidence.append(
                    {
                        "run_id": rid,
                        "outcome": progress.get("outcome"),
                        "integrity_status": integrity_status,
                        "zero_loss_satisfied": goal_losses.get("zero_loss_satisfied"),
                    }
                )
                if integrity_status != "complete":
                    warnings.append(
                        f"关联运行 {rid} 的数据完整性为 {integrity_status}，结论仅供参考，不得作为终局或零损失依据"
                    )

        task = _load_optional_json(root / "task.json") or {}
        sources_env = _load_optional_json(root / "sources" / "environment.json")
        note_env = _clean_fingerprint(
            current_environment or sources_env or task.get("environment")
        )
        note_id = _next_note_id(existing_notes, kind)
        resolved_round = (
            (
                round_number
                if round_number is not None
                else _next_round_number(existing_notes)
            )
            if kind == "round"
            else None
        )
        entry = {
            "schema": "arkrogue-research-note-v1",
            "note_id": note_id,
            "kind": kind,
            "created_utc": _utc_now(),
            "summary": summary,
            "condition": condition,
            "problem": problem if kind == "round" else "",
            "solution": solution if kind == "round" else "",
            "result": result if kind == "round" else "",
            "verdict": verdict if kind == "round" else "",
            "cause": cause if kind == "round" else "",
            "takeaway": takeaway if kind == "round" else "",
            "round_number": resolved_round,
            "supersedes": clean_supersedes,
            "run_ids": clean_runs,
            "run_evidence": run_evidence,
            "evidence": clean_evidence,
            "warnings": warnings,
            "spec_sha256": task.get("spec_sha256"),
            "frozen_sha256": task.get("frozen_sha256"),
            "environment": note_env,
        }
        journal_path = root / _JOURNAL_JSONL
        with journal_path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(
                json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"
            )
        rendered_path = render_research_journal(
            root, current_environment=current_environment
        )

    return {
        "schema": "arkrogue-research-note-result-v1",
        "research_dir": str(root),
        "entry": entry,
        "warnings": warnings,
        "journal_ref": _JOURNAL_MD,
        "journal_path": str(rendered_path),
    }


def select_baseline(
    research_dir: Path,
    run_id: str,
    *,
    reason: str,
    current_environment: dict | None = None,
    allow_incomplete: bool = False,
) -> dict:
    """Pin a verified run inside research_dir/selection.json using relative references."""
    if not run_id or not isinstance(run_id, str):
        raise ValueError("请指定有效的 --run")
    if not reason or not reason.strip():
        raise ValueError("请填写 --reason 说明基准选择理由")
    root = Path(research_dir).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"找不到研究目录：{root}")
    index = _index_local_runs(root)
    ledger_path = root / "experiments.jsonl"
    entries = _existing_entries(ledger_path)
    entry = next(
        (
            row
            for row in reversed(entries)
            if (row.get("run_id") or row.get("experiment_id")) == run_id
        ),
        None,
    )
    local = index["by_run_id"].get(run_id)
    if entry is None and local is None:
        raise ValueError(f"研究目录中找不到运行记录：{run_id}")

    req = (local or {}).get("request") or {}
    summary = (local or {}).get("summary") or {}
    integrity = summary.get("integrity") or (entry or {}).get("integrity") or {}
    integrity_status = integrity.get("status") or "unknown"
    if integrity_status != "complete" and not allow_incomplete:
        raise ValueError(
            f"运行 {run_id} 的数据完整性为 {integrity_status}，禁止设为基准"
        )

    snap_sha = (local or {}).get("snapshot_sha256") or (entry or {}).get(
        "snapshot_sha256"
    )
    script_sha = (local or {}).get("script_sha256") or (entry or {}).get(
        "script_sha256"
    )
    params_sha = (
        req.get("params_sha256")
        or summary.get("params_sha256")
        or (entry or {}).get("params_sha256")
    )
    report_path, report_ref, _ = _resolve_migrated_ref(
        req.get("report_ref") or (entry or {}).get("report"),
        root,
        run_id=run_id,
        snapshot_sha256=snap_sha,
        script_sha256=script_sha,
        index=index,
        kind="report",
    )
    _, archive_ref, _ = _resolve_migrated_ref(
        req.get("archive_ref") or (entry or {}).get("archive"),
        root,
        run_id=run_id,
        snapshot_sha256=snap_sha,
        script_sha256=script_sha,
        index=index,
        kind="archive",
    )
    script_path = (local or {}).get("script_path")
    script_available, replay_capabilities, capability_note = (
        _inspect_replay_capabilities(
            script_path=script_path,
            expected_script_sha256=script_sha,
            report_path=report_path,
            frozen_path=(local or {}).get("frozen_path"),
            request=req,
            params_sha256=params_sha,
        )
    )
    goal_losses = summary.get("goal_losses") or (entry or {}).get("goal_losses") or {}
    progress = summary.get("progress") or (entry or {}).get("progress") or {}
    recorded_env = (
        summary.get("environment")
        or req.get("environment")
        or (_load_optional_json(root / "sources" / "environment.json"))
    )
    selection = {
        "schema": "arkrogue-research-selection-v1",
        "selected_utc": _utc_now(),
        "run_id": run_id,
        "experiment_id": req.get("experiment_id")
        or (entry or {}).get("experiment_id")
        or run_id,
        "reason": reason.strip(),
        "outcome": progress.get("outcome"),
        "integrity_status": integrity_status,
        "zero_loss_satisfied": goal_losses.get("zero_loss_satisfied"),
        "snapshot_sha256": snap_sha,
        "script_sha256": script_sha,
        "params_sha256": params_sha,
        "params_unknown": bool(req.get("params_unknown", False)),
        "report_ref": report_ref,
        "archive_ref": archive_ref,
        "script_copy": _rel_if_inside(script_path, root),
        "frozen_copy": _rel_if_inside((local or {}).get("frozen_path"), root),
        "summary_ref": _rel_if_inside((local or {}).get("summary_path"), root),
        "script_available": script_available,
        "replay_capabilities": replay_capabilities,
        "capability_note": capability_note,
        "source_environment": _clean_fingerprint(recorded_env),
        "cache_validity": _evaluate_cache_validity(recorded_env, current_environment),
    }
    atomic_json(root / "selection.json", selection)
    return selection


def summarize_research(
    research_dir: Path,
    *,
    current_environment: dict | None = None,
    recent_rounds: int = _DEFAULT_RECENT_ROUNDS,
) -> dict:
    """Summarize progress, selection, cache validity, pending runs, hypotheses and journal offline."""
    root = Path(research_dir).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"找不到研究目录：{root}")
    task = _load_optional_json(root / "task.json")
    sources_env = _load_optional_json(root / "sources" / "environment.json")
    recorded_env = sources_env or (task or {}).get("environment")
    selection_raw = _load_optional_json(root / "selection.json")
    journal = _analyze_journal(
        root,
        task=task,
        current_environment=current_environment,
        recent_rounds=recent_rounds,
    )
    index = _index_local_runs(root)
    entries = _existing_entries(root / "experiments.jsonl")

    entry_by_run: dict[str, dict] = {}
    migrated_refs: list[dict] = []
    for row in entries:
        rid = str(row.get("run_id") or row.get("experiment_id") or "")
        snap_sha = row.get("snapshot_sha256")
        script_sha = row.get("script_sha256")
        _, _, rep_mig = _resolve_migrated_ref(
            row.get("report"),
            root,
            run_id=rid or None,
            snapshot_sha256=snap_sha,
            script_sha256=script_sha,
            index=index,
            kind="report",
        )
        if rep_mig is not None:
            migrated_refs.append(rep_mig)
        _, _, arch_mig = _resolve_migrated_ref(
            row.get("archive"),
            root,
            run_id=rid or None,
            snapshot_sha256=snap_sha,
            script_sha256=script_sha,
            index=index,
            kind="archive",
        )
        if arch_mig is not None:
            migrated_refs.append(arch_mig)
        if rid:
            entry_by_run[rid] = row

    all_run_ids = sorted(set(index["by_run_id"]) | set(entry_by_run))
    counts = {
        "total_runs": len(all_run_ids),
        "completed": 0,
        "complete_runs": 0,
        "incomplete_runs": 0,
        "unknown_integrity_runs": 0,
        "wins": 0,
        "zero_loss_wins": 0,
        "pending": 0,
        "submitted": 0,
        "unverified": 0,
        "failed": 0,
        "script_missing_runs": 0,
        "stale_runs": 0,
    }
    pending_runs = []
    hypotheses: dict[str, dict] = {}

    for rid in all_run_ids:
        local = index["by_run_id"].get(rid) or {}
        req = local.get("request") or {}
        summary = local.get("summary") or {}
        entry = entry_by_run.get(rid) or {}
        state = req.get("state") or ("completed" if entry else "unknown")
        if state in ("pending", "submitted", "unverified", "failed", "completed"):
            counts[state] += 1
        integrity = summary.get("integrity") or entry.get("integrity") or {}
        status = integrity.get("status")
        goal_losses = summary.get("goal_losses") or entry.get("goal_losses") or {}
        progress = summary.get("progress") or entry.get("progress") or {}
        if state == "completed" or entry:
            if status == "complete":
                counts["complete_runs"] += 1
            elif status == "incomplete":
                counts["incomplete_runs"] += 1
            else:
                counts["unknown_integrity_runs"] += 1
            if progress.get("outcome") == "win":
                counts["wins"] += 1
                if (
                    status == "complete"
                    and goal_losses.get("zero_loss_satisfied") is True
                ):
                    counts["zero_loss_wins"] += 1
        snap_sha = local.get("snapshot_sha256") or entry.get("snapshot_sha256")
        script_sha = local.get("script_sha256") or entry.get("script_sha256")
        report_path, _, _ = _resolve_migrated_ref(
            req.get("report_ref") or entry.get("report"),
            root,
            run_id=rid,
            snapshot_sha256=snap_sha,
            script_sha256=script_sha,
            index=index,
            kind="report",
        )
        script_available = _script_matches(local.get("script_path"), script_sha)
        if not script_available and (report_path is not None or state == "completed"):
            counts["script_missing_runs"] += 1
        run_env = summary.get("environment") or req.get("environment") or recorded_env
        if _evaluate_cache_validity(run_env, current_environment)["status"] == "stale":
            counts["stale_runs"] += 1

        if state in _ACTIVE_STATES:
            pending_runs.append(
                {
                    "run_id": rid,
                    "state": state,
                    "mode": req.get("mode"),
                    "hypothesis": req.get("hypothesis") or "",
                    "binding": req.get("binding"),
                    "script_available": script_available,
                }
            )
        hyp = (req.get("hypothesis") or entry.get("hypothesis") or "").strip()
        if hyp:
            bucket = hypotheses.setdefault(
                hyp, {"hypothesis": hyp, "run_ids": [], "states": [], "verified": False}
            )
            bucket["run_ids"].append(rid)
            bucket["states"].append(state)
            if state == "completed" and status == "complete":
                bucket["verified"] = True

    unverified_hypotheses = [
        {
            "hypothesis": item["hypothesis"],
            "run_ids": item["run_ids"],
            "states": sorted(set(item["states"])),
        }
        for item in hypotheses.values()
        if not item["verified"]
    ]

    selection = None
    if selection_raw is not None:
        sel_rid = selection_raw.get("run_id")
        sel_local = index["by_run_id"].get(sel_rid) or {}
        sel_entry = entry_by_run.get(sel_rid) or {}
        sel_snap = selection_raw.get("snapshot_sha256") or sel_local.get(
            "snapshot_sha256"
        )
        sel_script_sha = selection_raw.get("script_sha256") or sel_local.get(
            "script_sha256"
        )
        sel_report_path, sel_report_ref, sel_rep_mig = _resolve_migrated_ref(
            selection_raw.get("report_ref") or sel_entry.get("report"),
            root,
            run_id=sel_rid,
            snapshot_sha256=sel_snap,
            script_sha256=sel_script_sha,
            index=index,
            kind="report",
        )
        if sel_rep_mig is not None:
            migrated_refs.append(sel_rep_mig)
        _, sel_archive_ref, sel_arch_mig = _resolve_migrated_ref(
            selection_raw.get("archive_ref") or sel_entry.get("archive"),
            root,
            run_id=sel_rid,
            snapshot_sha256=sel_snap,
            script_sha256=sel_script_sha,
            index=index,
            kind="archive",
        )
        if sel_arch_mig is not None:
            migrated_refs.append(sel_arch_mig)
        sel_script_path = _resolve_local_file(
            selection_raw.get("script_copy"), root
        ) or sel_local.get("script_path")
        sel_frozen_path = _resolve_local_file(
            selection_raw.get("frozen_copy"), root
        ) or sel_local.get("frozen_path")
        sel_script_ok, sel_caps, sel_note = _inspect_replay_capabilities(
            script_path=sel_script_path,
            expected_script_sha256=sel_script_sha,
            report_path=sel_report_path,
            frozen_path=sel_frozen_path,
            request=sel_local.get("request") or {},
            params_sha256=selection_raw.get("params_sha256"),
        )
        sel_env = selection_raw.get("source_environment") or recorded_env
        sel_cache = _evaluate_cache_validity(sel_env, current_environment)
        selection = {
            **selection_raw,
            "report_ref": sel_report_ref,
            "archive_ref": sel_archive_ref,
            "script_copy": _rel_if_inside(sel_script_path, root),
            "frozen_copy": _rel_if_inside(sel_frozen_path, root),
            "script_available": sel_script_ok,
            "replay_capabilities": sel_caps,
            "capability_note": sel_note,
            "cache_validity": sel_cache,
        }

    cache_validity = _evaluate_cache_validity(recorded_env, current_environment)
    next_actions = []
    if pending_runs:
        next_actions.append(f"存在 {len(pending_runs)} 场待恢复运行，需核对原始归档")
    if cache_validity["status"] == "stale":
        next_actions.append(
            f"环境摘要已变更（{', '.join(cache_validity['changed_fields'])}），历史缓存与旧基准需在新环境下复验后再采信"
        )
    elif cache_validity["status"] != "valid":
        next_actions.append(cache_validity["reason"])
    if selection is None:
        if counts["complete_runs"] > 0:
            next_actions.append("尚未固化基准，导入任务后可用 arkr select 选择候选")
        else:
            next_actions.append("尚无完整运行记录，可先执行战前分析或运行首场实验")
    elif "script" not in selection["replay_capabilities"]:
        next_actions.append("当前基准不可动态复跑：" + selection["capability_note"])
    if unverified_hypotheses:
        next_actions.append(f"有 {len(unverified_hypotheses)} 条待核实假设需要继续验证")
    if not next_actions:
        next_actions.append("当前研究目录状态完整，可继续基于基准推进验证或撰写结论")

    return {
        "schema": "arkrogue-research-status-v1",
        "research_dir": str(root),
        "task": task,
        "recorded_environment": _clean_fingerprint(recorded_env),
        "current_environment": _clean_fingerprint(current_environment),
        "cache_validity": cache_validity,
        "selection": selection,
        "counts": counts,
        "pending_runs": pending_runs,
        "unverified_hypotheses": unverified_hypotheses,
        "migrated_refs": migrated_refs,
        "journal": {
            "journal_ref": journal["journal_ref"],
            "journal_exists": journal["journal_exists"],
            "recent_rounds_limit": recent_rounds,
            "counts": journal["counts"],
            "active_facts": journal["active_facts"],
            "active_lessons": journal["active_lessons"],
            "active_rejected": journal["active_rejected"],
            "recent_rounds": journal["recent_rounds"],
        },
        "next_actions": next_actions,
    }


def format_research_summary(result: dict, *, resume: bool = False) -> str:
    title = "研究续研摘要" if resume else "研究目录状态"
    task = result.get("task") or {}
    cache = result["cache_validity"]
    counts = result["counts"]
    journal = result.get("journal") or {}
    jcounts = journal.get("counts") or {}
    lines = [
        f"## {title}",
        f"- 研究目录：{result['research_dir']}",
        f"- 目标：{task.get('goal') or '未初始化'}"
        + ("（允许临时/护盾损失）" if task.get("allow_temp_loss") else ""),
        f"- 缓存有效性：{cache['status']}（{cache['reason']}）",
        (
            f"- 运行统计：总计 {counts['total_runs']}，已完成 {counts['completed']} "
            f"（完整 {counts['complete_runs']} / 不完整 {counts['incomplete_runs']}），"
            f"胜局 {counts['wins']}（零损失 {counts['zero_loss_wins']}），"
            f"待恢复 {counts['pending'] + counts['submitted']}"
            + (
                f"，缺脚本 {counts['script_missing_runs']}"
                if counts["script_missing_runs"]
                else ""
            )
        ),
        (
            f"- 研究日志：有效事实 {jcounts.get('active_facts', 0)}，"
            f"有效经验 {jcounts.get('active_lessons', 0)}，"
            f"已否决假设 {jcounts.get('active_rejected', 0)}，"
            f"轮次复盘 {jcounts.get('rounds', 0)}，"
            f"已推翻 {jcounts.get('superseded', 0)}"
            + (f"，可能过时 {jcounts['stale']}" if jcounts.get("stale") else "")
            + f"（详见 `{journal.get('journal_ref', _JOURNAL_MD)}`）"
        ),
    ]
    if task.get("spec_ref"):
        lines.append(f"- 规格引用：{task['spec_ref']}")
    selection = result.get("selection")
    if selection:
        lines.extend(
            [
                "",
                "### 当前基准",
                f"- run_id：`{selection['run_id']}`（结果 `{selection.get('outcome')}`，完整性 `{selection.get('integrity_status')}`，零损失 `{selection.get('zero_loss_satisfied')}`）",
                f"- 理由：{selection['reason']}",
                f"- 能力：{selection['capability_note']}（{', '.join(selection['replay_capabilities']) or '无'}）",
                f"- 基准缓存：{selection['cache_validity']['status']}（{selection['cache_validity']['reason']}）",
            ]
        )
    else:
        lines.append("- 当前基准：未选择")
    if result["pending_runs"]:
        lines.append(f"\n### 待恢复场次（{len(result['pending_runs'])}）")
        for row in result["pending_runs"]:
            lines.append(
                f"- `{row['run_id']}` state=`{row['state']}` hypothesis={row['hypothesis'] or '—'}"
            )
    if result["unverified_hypotheses"]:
        lines.append(f"\n### 待核实假设（{len(result['unverified_hypotheses'])}）")
        for row in result["unverified_hypotheses"]:
            lines.append(
                f"- {row['hypothesis']}（runs: {', '.join(row['run_ids'])}，states: {', '.join(row['states'])}）"
            )
    if result["migrated_refs"]:
        lines.append(f"\n### 已按哈希映射的历史路径（{len(result['migrated_refs'])}）")
        for row in result["migrated_refs"]:
            lines.append(
                f"- `{row['run_id']}` {row['kind']}: `{row['mapped_ref']}`（依据 `{row['basis']}`）"
            )
    active_facts = journal.get("active_facts") or ()
    active_lessons = journal.get("active_lessons") or ()
    active_rejected = journal.get("active_rejected") or ()
    recent_rounds = journal.get("recent_rounds") or ()
    if active_facts:
        lines.append(f"\n### 已核实事实（当前有效 {len(active_facts)} 条）")
        for item in active_facts:
            cond = f"（前提：{item['condition']}）" if item.get("condition") else ""
            ev = _format_evidence_badges(item)
            ev_text = f"｜证据：{ev}" if ev else ""
            lines.append(
                f"- `{item['note_id']}` {item['summary']}{cond}{ev_text}"
                f"{_format_note_flags(item)}"
            )
    if active_lessons:
        lines.append(f"\n### 已验证有效经验（当前有效 {len(active_lessons)} 条）")
        for item in active_lessons:
            cond = f"（适用：{item['condition']}）" if item.get("condition") else ""
            ev = _format_evidence_badges(item)
            ev_text = f"｜证据：{ev}" if ev else ""
            lines.append(
                f"- `{item['note_id']}` {item['summary']}{cond}{ev_text}"
                f"{_format_note_flags(item)}"
            )
    if active_rejected:
        lines.append(
            f"\n### 已否决假设（当前有效 {len(active_rejected)} 条，改变前提可用 --supersede 重开）"
        )
        for item in active_rejected:
            cond = item.get("condition") or "未注明前提"
            ev = _format_evidence_badges(item)
            ev_text = f"｜证据：{ev}" if ev else ""
            lines.append(
                f"- `{item['note_id']}` [前提：{cond}] {item['summary']}{ev_text}"
                f"{_format_note_flags(item)}"
            )
    if recent_rounds:
        total_rounds = jcounts.get("rounds", len(recent_rounds))
        limit = journal.get("recent_rounds_limit", _DEFAULT_RECENT_ROUNDS)
        lines.append(
            f"\n### 最近轮次复盘（展示最近 {len(recent_rounds)} / 共 {total_rounds} 轮，上限 {limit}，全量见 `{journal.get('journal_ref', _JOURNAL_MD)}`）"
        )
        for item in recent_rounds:
            rnum = item.get("round_number")
            verdict_badge = _format_verdict_badge(item)
            head = (
                f"`{item['note_id']}`"
                + (f" 第{rnum}轮" if rnum is not None else "")
                + (f" {verdict_badge}" if verdict_badge else "")
            )
            parts = []
            if item.get("problem"):
                parts.append(f"问题：{item['problem']}")
            if item.get("solution"):
                parts.append(f"方案：{item['solution']}")
            if item.get("result"):
                parts.append(f"结果：{item['result']}")
            if item.get("cause"):
                parts.append(f"根因：{item['cause']}")
            if item.get("takeaway"):
                parts.append(f"经验：{item['takeaway']}")
            body = "；".join(parts) if parts else item.get("summary", "")
            lines.append(f"- {head}：{body}{_format_note_flags(item)}")
    lines.append("\n### 下一步建议")
    for step in result["next_actions"]:
        lines.append(f"- {step}")
    return "\n".join(lines)
