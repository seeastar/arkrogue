"""A single-writer, crash-readable evidence journal for ordinary Player battles.

This is not the original operation record and does not certify an axis. Requests,
queue acknowledgements, observed effects and terminal outcomes are distinct facts.
"""

from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import stat
from threading import RLock
from uuid import uuid4

from arkrogue.core.battle_wire import encode_battle_input
from arkrogue.core.files import atomic_json
from arkrogue.core.layout import os_path
from arkrogue.core.wire_ids import INPUT_FILE_LIMIT

_ID = re.compile(r"[0-9a-f]{32}")
_SHA = re.compile(r"[0-9a-f]{64}")
_TOKEN = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_MAX_RECORDS = 4096
_MAX_BYTES = 2 << 20
_MAX_LINE = 8192
_LOG = "evidence.ndjson"
# Projection intentionally omits raw inputs, command lines, paths and dumps.
_FIELDS = {
    "operation": "command cmd op request_id target char_id instance_uid unit_uid card_uid row col direction requested_frame frames to_frame while_paused",
    "receipt": "command cmd operation request_id status accepted_frame requested_frame consumed_frame effect_frame trigger_frame paused_frame reason char_id card_uid instance_uid unit_uid skill_id skill_ready sp activation_frame target_uid duration_seconds",
    "snapshot": "state paused elapsed_seconds active_wave wave_count life_point cost pending_ops",
    "event": "event sequence phase elapsed_seconds wave collection instance_uid id target_uid source_uid from_frame evidence cause scope disappeared in_skill_state mode_index before_life after_life before_temp_life after_temp_life before_hp after_hp outcome",
    "gap": "reason",
}
_FIELDS = {kind: names.split() for kind, names in _FIELDS.items()}
_CRITICAL = {"enemy_reached_exit", "life_decreased", "unit_left_collection"}
_OUTCOMES = {"win": "win", "clear": "win", "lose": "lose", "fail": "lose"}


def _uint(value, high=(1 << 64) - 1):
    return type(value) is int and 0 <= value <= high


def _token(value):
    return isinstance(value, str) and _TOKEN.fullmatch(value) is not None


def _project(kind, payload):
    return {
        key: v
        for key in _FIELDS[kind]
        if key in payload
        and (
            (v := payload[key]) is None
            or isinstance(v, bool)
            or (type(v) is int and -(1 << 63) <= v < 1 << 64)
            or (type(v) is float and math.isfinite(v))
            or _token(v)
        )
    }


def _attempt_id(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("会话记录 ID 必须为 32 位小写十六进制")
    return value


def _checked(path, *, directory=False):
    """Do not traverse junctions/symlinks, special devices or linked data files."""
    path = os_path(path)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return path
    if (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or not (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)
        or (not directory and info.st_nlink != 1)
    ):
        raise ValueError("会话记录不是数据目录下的普通文件或目录")
    return path


def _root(state, *, create=False):
    directory = Path(state).resolve()
    for name in ("records", "interactive"):
        directory = _checked(directory / name, directory=True)
        if create:
            directory.mkdir(parents=True, exist_ok=True)
    return directory


def _small_json(path, limit):
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("会话记录超过字节上限")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("会话记录格式无效")
    return value


class SessionHistory:
    """One coordinator owns one writer; results can be read by other processes."""

    @classmethod
    def begin(cls, state, *, pid, frozen):
        if not _uint(pid, 0xFFFFFFFF) or pid == 0:
            raise ValueError("Player PID 必须为正整数")
        if not isinstance(frozen, dict):
            frozen = _small_json(Path(frozen), INPUT_FILE_LIMIT)
        # Same wire bytes as the host; no copy of the account or input is retained.
        digest = sha256(encode_battle_input(frozen)).hexdigest()
        stage = frozen.get("stage")
        rogue = frozen.get("roguelike")
        stage_id = stage.get("id") if isinstance(stage, dict) else None
        seed = rogue.get("seed") if isinstance(rogue, dict) else None
        material = frozen.get("material_version")
        manifest = frozen.get("source_manifest_sha256")
        self = cls()
        self.state = Path(state).resolve()
        self.attempt_id = uuid4().hex
        root = _root(self.state, create=True)
        self.directory = root / self.attempt_id
        self.directory.mkdir(mode=0o700)
        self.pid = pid
        self.session = None
        self.prepared_digest = None
        self.lock = RLock()
        self.seq = self.size = 0
        self.sealed = self.capped = False
        self.event_cursor = None
        atomic_json(
            self.directory / "input.json",
            {
                "schema": "arkrogue-interactive-input-v1",
                "attempt_id": self.attempt_id,
                "pid": pid,
                "input_sha256": digest,
                "stage_id": stage_id if _token(stage_id) else None,
                "requested_seed": seed if _uint(seed) else None,
                "material_version": material if _token(material) else None,
                "source_manifest_sha256": manifest
                if isinstance(manifest, str) and _SHA.fullmatch(manifest)
                else None,
            },
        )
        (self.directory / _LOG).touch(exist_ok=False)
        atomic_json(_checked(root / "latest.json"), {"attempt_id": self.attempt_id})
        return self

    def _append(self, kind, data, frame=None):
        # A newline is the commit delimiter. A torn write cannot become a row.
        row = {
            "attempt_id": self.attempt_id,
            "seq": self.seq + 1,
            "session": self.session,
            "kind": kind,
            "frame": frame,
            "data": data,
        }
        line = (
            json.dumps(
                row, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ).encode()
            + b"\n"
        )
        if len(line) > _MAX_LINE:
            raise ValueError("单条会话证据超限")
        directory = _checked(_root(self.state) / self.attempt_id, directory=True)
        path = _checked(directory / _LOG)
        with path.open("r+b") as stream:
            if stream.seek(0, os.SEEK_END) != self.size:
                raise ValueError("会话记录已被改动，拒绝拼接")
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())
        self.seq += 1
        self.size += len(line)

    def bind(self, session_id, *, prepared_input_sha256=None):
        with self.lock:
            if not _uint(session_id) or not session_id or self.sealed:
                raise ValueError("无法绑定 Player 会话")
            if prepared_input_sha256 is not None and (
                not isinstance(prepared_input_sha256, str)
                or not _SHA.fullmatch(prepared_input_sha256)
            ):
                raise ValueError("准备输入摘要无效")
            if self.session is not None:
                if (self.session, self.prepared_digest) != (
                    session_id,
                    prepared_input_sha256,
                ):
                    raise ValueError("不可复用其他局的记录")
                return
            self._append(
                "bind",
                {
                    "session_id": session_id,
                    "prepared_input_sha256": prepared_input_sha256,
                },
            )
            self.session, self.prepared_digest = session_id, prepared_input_sha256

    def record(self, kind, payload, *, frame=None, session_id=None):
        """Store one bounded, session-scoped fact; return False for stale/unlogged data."""
        if kind not in _FIELDS or not isinstance(payload, dict):
            raise ValueError("未知会话记录类型或无效内容")
        with self.lock:
            if self.sealed or self.capped or (kind != "gap" and self.session is None):
                return False
            for actual, expected in (
                (session_id, self.session),
                (payload.get("session"), self.session),
                (payload.get("pid"), self.pid),
            ):
                if actual is not None and (not _uint(actual) or actual != expected):
                    return False
            if (
                self.prepared_digest
                and payload.get("snapshot_sha256") is not None
                and payload["snapshot_sha256"] != self.prepared_digest
            ):
                return False
            if self.seq >= _MAX_RECORDS or self.size + _MAX_LINE > _MAX_BYTES:
                self._append("gap", {"reason": "journal_limit"})
                self.capped = True
                return False
            if frame is None:
                frame = payload.get("frame")
            if kind == "snapshot" and isinstance(frame, dict):
                payload = {**payload, **frame}
                frame = frame.get("number")
            if not _uint(frame, 0xFFFFFFFF):
                frame = None
            data = _project(kind, payload)
            if not data:
                return False
            cursor = data.get("sequence") if kind == "event" else None
            if cursor is not None and (
                not _uint(cursor)
                or (self.event_cursor is not None and cursor <= self.event_cursor)
            ):
                return False
            self._append(kind, data, frame)
            if cursor is not None:
                self.event_cursor = cursor
            return True

    def finish(self, reason, *, outcome=None):
        with self.lock:
            if not _token(reason):
                raise ValueError("会话结束原因须为稳定代码")
            if not self.sealed:
                battle_outcome = (
                    _OUTCOMES.get(outcome, "unknown")
                    if self.session is not None
                    else "unknown"
                )
                if (
                    reason == "completed"
                    and self.session is not None
                    and outcome == "user_ended"
                ):
                    # A scoped archive can identify a non-natural ending even if
                    # the coordinator never received the end request itself.
                    reason = "user_ended"
                self._append("end", {"reason": reason, "outcome": battle_outcome})
                self.sealed = True
            return read_session_result(self.state, self.attempt_id)


def read_session_result(state, attempt_id=None):
    """Recover only consecutive complete rows. No end row means live OR interrupted."""
    root = _root(state)
    if attempt_id is None:
        try:
            attempt_id = _small_json(_checked(root / "latest.json"), 1024).get(
                "attempt_id"
            )
        except FileNotFoundError as error:
            raise ValueError("没有已记录的普通战斗会话") from error
    directory = _checked(root / _attempt_id(attempt_id), directory=True)
    metadata = _small_json(_checked(directory / "input.json"), _MAX_LINE)
    if (
        metadata.get("schema") != "arkrogue-interactive-input-v1"
        or metadata.get("attempt_id") != attempt_id
        or not _uint(metadata.get("pid"), 0xFFFFFFFF)
        or metadata["pid"] == 0
        or not isinstance(metadata.get("input_sha256"), str)
        or not _SHA.fullmatch(metadata["input_sha256"])
    ):
        raise ValueError("会话输入摘要身份无效")
    path = _checked(directory / _LOG)
    result = {
        **metadata,
        "schema": "arkrogue-interactive-result-v1",
        "record_directory": str(directory),
        "record_path": str(path),
        "session": None,
        "prepared_input_sha256": None,
        "outcome": "unknown",
        "end_reason": "not_finalized",
        "tail_missing": True,
        "last_sequence": 0,
        "last_recorded_frame": None,
        # A receipt/event is not a complete frame snapshot.
        "last_complete_frame": None,
        "last_operation": None,
        "last_receipt": None,
        "last_applied_operation": None,
        "first_observed_critical_event": None,
        "gaps": [],
        # Current observation stream provides no exhaustive/dedicated end counters.
        "leak_count": None,
        "kill_count": None,
        "total_damage": None,
        "first_confirmed_leak_frame": None,
        "confirmed_death_units": None,
    }

    def gap(reason):
        if reason not in result["gaps"] and len(result["gaps"]) < 16:
            result["gaps"].append(reason)

    try:
        stream = path.open("rb")
    except FileNotFoundError:
        gap("journal_missing")
        return result
    with stream:
        while line := stream.readline(_MAX_LINE + 1):
            try:
                row = json.loads(line)
                if (
                    len(line) > _MAX_LINE
                    or not line.endswith(b"\n")
                    or stream.tell() > _MAX_BYTES + _MAX_LINE * 3
                    or result["last_sequence"] >= _MAX_RECORDS + 3
                    or not isinstance(row, dict)
                    or row.get("attempt_id") != attempt_id
                    or not _uint(row.get("seq"))
                    or row["seq"] != result["last_sequence"] + 1
                    or "session" not in row
                    or row["session"] != result["session"]
                    or (row["session"] is not None and not _uint(row["session"]))
                    or not isinstance(row.get("data"), dict)
                    or not result["tail_missing"]
                ):
                    raise ValueError
                kind, data, frame = row["kind"], row["data"], row["frame"]
                if frame is not None and not _uint(frame, 0xFFFFFFFF):
                    raise ValueError
                if kind == "bind":
                    session = data.get("session_id")
                    digest = data.get("prepared_input_sha256")
                    if (
                        result["session"] is not None
                        or not _uint(session)
                        or not session
                        or (
                            digest is not None
                            and (
                                not isinstance(digest, str)
                                or not _SHA.fullmatch(digest)
                            )
                        )
                    ):
                        raise ValueError
                    result.update(session=session, prepared_input_sha256=digest)
                elif kind == "end":
                    if (
                        not _token(data.get("reason"))
                        or data.get("outcome") not in {"win", "lose", "unknown"}
                        or (result["session"] is None and data["outcome"] != "unknown")
                    ):
                        raise ValueError
                    result.update(
                        end_reason=data["reason"],
                        outcome=data["outcome"],
                        tail_missing=False,
                    )
                elif kind in _FIELDS:
                    if (
                        kind != "gap" and result["session"] is None
                    ) or data != _project(kind, data):
                        raise ValueError
                    if kind == "gap":
                        gap(data.get("reason") or "unspecified_gap")
                    elif kind == "event" and data.get("event") == "capture_failed":
                        gap("capture_failed")
                    elif kind in ("operation", "receipt"):
                        result["last_" + kind] = {**data, "frame": frame}
                        effect = data.get("effect_frame")
                        previous = result["last_applied_operation"]
                        if (
                            kind == "receipt"
                            and data.get("status") == "applied"
                            and _uint(effect, 0xFFFFFFFF)
                            and _token(data.get("request_id"))
                            and (previous is None or effect >= previous["effect_frame"])
                        ):
                            result["last_applied_operation"] = {
                                **data,
                                "record_sequence": row["seq"],
                            }
                    elif kind == "snapshot" and frame is not None:
                        result["last_complete_frame"] = max(
                            frame, result["last_complete_frame"] or 0
                        )
                    elif (
                        kind == "event"
                        and data.get("event") in _CRITICAL
                        and result["first_observed_critical_event"] is None
                    ):
                        result["first_observed_critical_event"] = {
                            **data,
                            "frame": frame,
                        }
                    if kind in ("receipt", "snapshot", "event") and frame is not None:
                        result["last_recorded_frame"] = max(
                            frame, result["last_recorded_frame"] or 0
                        )
                else:
                    raise ValueError
                result["last_sequence"] = row["seq"]
            except (KeyError, UnicodeError, ValueError, TypeError, RecursionError):
                gap("invalid_or_incomplete_row")
                result["tail_missing"] = True
                break
    return result
