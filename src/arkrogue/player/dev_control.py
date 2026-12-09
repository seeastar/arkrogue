"""开发态战斗控制与 T6 只读诊断客户端（连接 \\\\.\\pipe\\ArkRogueDev.<pid>）。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import math
import re
import time
import uuid
from typing import Any, Callable


from arkrogue.core.contracts import validate
from arkrogue.player.protocol import DEV_CHANNEL_SCHEMA as DEV_SCHEMA
from .control_options import DIRECTIONS, SPEED_LEVELS

DEV_CONTRACT = "player/dev-channel.schema.json"
REQUEST_LIMIT_BYTES = 16384
RESPONSE_BUFFER_BYTES = 131072


class DevCommandError(RuntimeError):
    """Player 开发态通道返回的业务或通信错误。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        cmd: str = "",
        response: dict[str, Any] | None = None,
    ):
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.message = message
        self.cmd = cmd
        self.response = response


def _call_dev_pipe(
    pipe: str, message: str, *, timeout_ms: int = 5000
) -> dict[str, Any]:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    call = kernel.CallNamedPipeW
    call.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.DWORD,
    ]
    call.restype = wintypes.BOOL

    payload = message.encode("utf-8")
    if len(payload) > REQUEST_LIMIT_BYTES:
        raise ValueError("Player 开发指令超过 16 KiB 上限")
    output = ctypes.create_string_buffer(RESPONSE_BUFFER_BYTES)
    count = wintypes.DWORD()
    if not call(
        pipe,
        ctypes.c_char_p(payload),
        len(payload),
        output,
        len(output),
        ctypes.byref(count),
        timeout_ms,
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return json.loads(output.raw[: count.value].decode("utf-8"))


def _target_selector(target: str | int, *, uid_key: str, id_key: str) -> dict[str, Any]:
    if type(target) is int:
        if target <= 0 or target >= 2**32:
            raise ValueError(f"{uid_key} 必须为正整数 (uint32)")
        return {uid_key: target}
    if isinstance(target, str):
        text = target.strip()
        if not text:
            raise ValueError("目标标识不能为空")
        if text.isdigit():
            uid = int(text)
            if uid <= 0 or uid >= 2**32:
                raise ValueError(f"{uid_key} 必须为正整数 (uint32)")
            return {uid_key: uid}
        return {id_key: text}
    raise ValueError("目标标识必须为字符串或整数")


_NUMERIC_EXPR_RE = re.compile(
    r"^\s*(cost|frame|elapsed|elapsed_seconds|enemies|remaining_enemies|life|life_point|char_cnt|remaining_character_cnt)\s*(>=|<=|==|!=|>|<)\s*(-?\d+(?:\.\d+)?)\s*$"
)

_FIELD_MAP = {
    "cost": "cost",
    "frame": "frame",
    "elapsed": "elapsed_seconds",
    "elapsed_seconds": "elapsed_seconds",
    "enemies": "remaining_enemies",
    "remaining_enemies": "remaining_enemies",
    "life": "life_point",
    "life_point": "life_point",
    "char_cnt": "remaining_character_cnt",
    "remaining_character_cnt": "remaining_character_cnt",
}


def compile_predicate(
    condition: str | Callable[[dict[str, Any]], bool],
) -> Callable[[dict[str, Any]], bool]:
    """将简明条件字符串编译为态势断言函数。"""
    if callable(condition):
        return condition
    if not isinstance(condition, str) or not condition.strip():
        raise ValueError("wait 条件不能为空")
    text = condition.strip()
    if text == "finished":
        return lambda st: (not st.get("is_playing")) or st.get("state") != "Running"

    if text.startswith("skill:"):
        target = text[len("skill:") :].strip()
        if not target:
            raise ValueError("skill: 条件缺少目标标识")
        uid_match = int(target) if target.isdigit() else None

        def _skill_ready(st: dict[str, Any]) -> bool:
            for unit in st.get("characters", []):
                if uid_match is not None and unit.get("instance_uid") == uid_match:
                    return bool(unit.get("skill_ready"))
                if uid_match is None and unit.get("id") == target:
                    if unit.get("skill_ready"):
                        return True
            return False

        return _skill_ready

    if text.startswith("ready:"):
        target = text[len("ready:") :].strip()
        if not target:
            raise ValueError("ready: 条件缺少目标标识")
        uid_match = int(target) if target.isdigit() else None

        def _card_ready(st: dict[str, Any]) -> bool:
            for card in st.get("hand", []):
                if uid_match is not None and card.get("unique_id") == uid_match:
                    return bool(card.get("ready_to_spawn"))
                if uid_match is None and card.get("char_id") == target:
                    if card.get("ready_to_spawn"):
                        return True
            return False

        return _card_ready

    if text.startswith("unit:"):
        target = text[len("unit:") :].strip()
        if not target:
            raise ValueError("unit: 条件缺少目标标识")
        uid_match = int(target) if target.isdigit() else None

        def _unit_alive(st: dict[str, Any]) -> bool:
            for unit in st.get("characters", []):
                if uid_match is not None and unit.get("instance_uid") == uid_match:
                    return True
                if uid_match is None and unit.get("id") == target:
                    return True
            return False

        return _unit_alive

    if text.startswith("enemy:"):
        target = text[len("enemy:") :].strip()
        if not target:
            raise ValueError("enemy: 条件缺少目标标识")
        uid_match = int(target) if target.isdigit() else None

        def _enemy_alive(st: dict[str, Any]) -> bool:
            for enemy in st.get("enemies", []):
                if uid_match is not None and enemy.get("instance_uid") == uid_match:
                    return True
                if uid_match is None and enemy.get("id") == target:
                    return True
            return False

        return _enemy_alive

    if text.startswith("mode:"):
        body = text[len("mode:") :].strip()
        if "=" not in body:
            raise ValueError("mode: 条件格式应为 mode:<enemy_id|uid>=<mode_index>")
        target_raw, mode_raw = body.rsplit("=", 1)
        target = target_raw.strip()
        mode_text = mode_raw.strip()
        if not target or not mode_text:
            raise ValueError("mode: 条件缺少目标标识或形态编号")
        try:
            expected_mode = int(mode_text)
        except ValueError as err:
            raise ValueError(f"mode: 形态编号必须为整数: {mode_text!r}") from err
        uid_match = int(target) if target.isdigit() else None

        def _enemy_mode(st: dict[str, Any]) -> bool:
            for enemy in st.get("enemies", []):
                matched = (
                    enemy.get("instance_uid") == uid_match
                    if uid_match is not None
                    else enemy.get("id") == target
                )
                if matched and enemy.get("mode_index") == expected_mode:
                    return True
            return False

        return _enemy_mode

    if text.startswith("bgm:"):
        needle = text[len("bgm:") :].strip().lower()
        if not needle:
            raise ValueError("bgm: 条件缺少子串")

        def _bgm_matches(st: dict[str, Any]) -> bool:
            summary = st.get("diagnostics_summary")
            if not isinstance(summary, dict):
                return False
            current = summary.get("current_bgm")
            return isinstance(current, str) and needle in current.lower()

        return _bgm_matches

    match = _NUMERIC_EXPR_RE.match(text)
    if match:
        field_alias, op, raw_num = match.groups()
        field = _FIELD_MAP[field_alias]
        target_val = float(raw_num) if "." in raw_num else int(raw_num)

        def _compare(st: dict[str, Any]) -> bool:
            actual = st.get(field)
            if actual is None:
                return False
            if op == ">=":
                return actual >= target_val
            if op == "<=":
                return actual <= target_val
            if op == "==":
                return actual == target_val
            if op == "!=":
                return actual != target_val
            if op == ">":
                return actual > target_val
            return actual < target_val

        return _compare

    raise ValueError(f"不支持的 wait 条件表达式: {condition}")


def validate_dev_response(
    response: dict[str, Any], *, expected_pid: int | None = None
) -> dict[str, Any]:
    if not isinstance(response, dict):
        raise ValueError("Player 开发响应必须为 JSON 对象")
    if response.get("schema") != DEV_SCHEMA:
        raise ValueError(f"Player 开发响应 schema 不匹配: {response.get('schema')!r}")
    ok = response.get("ok")
    if type(ok) is not bool:
        raise ValueError("Player 开发响应缺少有效 ok 字段")
    pid = response.get("pid")
    if expected_pid is not None and pid != expected_pid:
        raise ValueError(
            f"Player 开发响应 pid 不匹配: expected={expected_pid}, actual={pid}"
        )
    validate(DEV_CONTRACT, response, code="player.dev_response_invalid")
    if not ok:
        raise DevCommandError(
            str(response.get("error") or "command_failed"),
            str(response.get("message") or ""),
            cmd=str(response.get("cmd") or ""),
            response=response,
        )
    return response


class BattleDevClient:
    """无状态开发态战斗控制与 T6 只读诊断客户端。"""

    def __init__(self, pid: int, transport=_call_dev_pipe, *, current_session=None):
        if type(pid) is not int or pid <= 0:
            raise ValueError("Player pid 必须为正整数")
        self.pid = pid
        self._pipe = rf"\\.\pipe\ArkRogueDev.{pid}"
        self._transport = transport
        self._current_session = current_session
        self._frame_contract = False

    def _request(self, payload: dict[str, Any]) -> dict[str, Any]:
        write = payload["cmd"] in {
            "deploy",
            "skill",
            "withdraw",
            "pause",
            "resume",
            "step",
            "speed",
            "breakpoint",
        }
        if (
            payload.get("while_paused")
            or "to_frame" in payload
            or payload["cmd"] == "breakpoint"
        ):
            if not self._frame_contract:
                try:
                    capability = self._request({"cmd": "capabilities"})
                except DevCommandError as err:
                    if err.code != "invalid_command":
                        raise
                    capability = {}
                if capability.get("control_contract") != "frame-evidence-v1":
                    raise DevCommandError(
                        "frame_control_unsupported",
                        "此 Player 未声明逐帧控制契约；未发送操作",
                    )
                self._frame_contract = True
        if write:
            payload = {**payload, "request_id": uuid.uuid4().hex}
            if self._current_session is not None:
                payload["session"] = self._current_session()
        wire = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
        if len(wire.encode("utf-8")) > REQUEST_LIMIT_BYTES:
            raise ValueError("Player 开发指令超过 16 KiB 上限")
        validate(DEV_CONTRACT, payload, code="player.dev_request_invalid")
        try:
            raw = self._transport(self._pipe, wire)
        except (OSError, TimeoutError, ValueError) as err:
            if not write:
                raise
            raise DevCommandError(
                "control_outcome_unknown",
                f"未收到已验证的回执，请查询 {payload['request_id']}，不要重发",
                cmd=payload["cmd"],
                response={
                    "request_id": payload["request_id"],
                    "session": payload.get("session"),
                },
            ) from err
        if isinstance(raw, dict) and raw.get("receipt") is not None:
            target = payload.get("request_id") or payload.get("id")
            row = raw["receipt"]
            if (
                not isinstance(row, dict)
                or row.get("request_id") != target
                or (
                    write
                    and "session" in payload
                    and row.get("session") != payload["session"]
                )
            ):
                raise DevCommandError(
                    "receipt_identity_mismatch",
                    "请求身份或战局不匹配；不能证明执行结果",
                    cmd=payload["cmd"],
                )
        result = validate_dev_response(raw, expected_pid=self.pid)
        if result["cmd"] != payload["cmd"]:
            raise DevCommandError(
                "response_command_mismatch", "当前操作与回执不匹配", cmd=payload["cmd"]
            )
        return result

    def session_identity(self) -> int:
        # The coordinator owns the authenticated lifecycle pipe. A regular CLI
        # client pins the live session through its own read-only dev channel.
        try:
            result = self._request({"cmd": "capabilities"})
        except DevCommandError as error:
            if error.code != "invalid_command":
                raise
            result = self.state()
        session = result.get("session")
        if type(session) is not int or session < 0:
            raise DevCommandError(
                "session_identity_unavailable", "无法确认开发通道的本局身份；未发送操作"
            )
        return session

    def receipt(self, request_id: str) -> dict[str, Any]:
        if not isinstance(request_id, str) or not re.fullmatch(
            r"[a-f0-9]{32}", request_id
        ):
            raise ValueError("回执 ID 必须为 32 位小写十六进制数")
        return self._request({"cmd": "receipt", "id": request_id})

    def _await_receipt(self, result, *, timeout, poll_interval=0.05):
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("timeout 必须为非负有限秒数")
        row = result.get("receipt")
        if row is None:
            raise DevCommandError(
                "receipt_unavailable",
                "此 Player 未提供请求回执；不能确认生效",
                response=result,
            )
        deadline = time.monotonic() + timeout
        while row["status"] in {"accepted", "queued"}:
            if time.monotonic() >= deadline:
                raise DevCommandError(
                    "receipt_timeout",
                    f"未观察到操作生效：{row['request_id']}；请查回执，不要重试",
                    response={**result, "receipt": row},
                )
            time.sleep(min(poll_interval, max(0.0, deadline - time.monotonic())))
            previous = row
            row = self.receipt(row["request_id"])["receipt"]
            if (
                row["session"] != previous["session"]
                or row["operation"] != previous["operation"]
            ):
                raise DevCommandError(
                    "receipt_identity_mismatch", "回执不属于原请求战局", response=result
                )
        return {**result, "receipt": row, "confirmed": row["status"] == "applied"}

    def state(self) -> dict[str, Any]:
        return self._request({"cmd": "state"})

    def map(self) -> dict[str, Any]:
        return self._request({"cmd": "map"})

    def diagnostics(self, after: int = 0) -> dict[str, Any]:
        if type(after) is not int or after < 0:
            raise ValueError("diagnostics after 必须为非负整数")
        return self._request({"cmd": "diagnostics", "after": after})

    def diagnostics_all(
        self, after: int = 0, *, max_pages: int = 100
    ) -> dict[str, Any]:
        if type(after) is not int or after < 0:
            raise ValueError("diagnostics after 必须为非负整数")
        if max_pages <= 0:
            raise ValueError("max_pages 必须大于 0")
        cursor = after
        logs: list[dict[str, Any]] = []
        resource_failures: list[dict[str, Any]] = []
        gap = False
        last_page: dict[str, Any] = {}
        for _ in range(max_pages):
            page = self.diagnostics(cursor)
            last_page = page
            if page.get("gap"):
                gap = True
            logs.extend(page.get("logs", []))
            resource_failures.extend(page.get("resource_failures", []))
            next_cursor = page.get("next_cursor", cursor)
            if not page.get("has_more"):
                cursor = next_cursor
                break
            if next_cursor <= cursor:
                raise DevCommandError(
                    "invalid_cursor_progress",
                    f"诊断分页游标未前进: cursor={cursor}, next_cursor={next_cursor}",
                    cmd="diagnostics",
                    response=page,
                )
            cursor = next_cursor
        return {
            "schema": DEV_SCHEMA,
            "ok": True,
            "cmd": "diagnostics",
            "pid": self.pid,
            "summary": last_page.get("summary", {}),
            "oldest_sequence": last_page.get("oldest_sequence", 0),
            "latest_sequence": last_page.get("latest_sequence", 0),
            "gap": gap,
            "bgm_history": last_page.get("bgm_history", []),
            "logs": logs,
            "resource_failures": resource_failures,
            "next_cursor": cursor,
            "has_more": bool(last_page.get("has_more", False)),
        }

    def pause(self) -> dict[str, Any]:
        return self._request({"cmd": "pause"})

    def resume(self) -> dict[str, Any]:
        return self._request({"cmd": "resume"})

    def speed(self, level: str) -> dict[str, Any]:
        norm = str(level).strip().lower()
        if norm not in SPEED_LEVELS:
            raise ValueError(f"speed 必须为 {SPEED_LEVELS} 之一")
        return self._request({"cmd": "speed", "level": norm})

    def step(
        self,
        *,
        frames: int | None = None,
        seconds: float | None = None,
        to_frame: int | None = None,
        wait: bool = True,
        timeout: float = 30.0,
        poll_interval: float = 0.05,
    ) -> dict[str, Any]:
        if sum(x is not None for x in (frames, seconds, to_frame)) != 1:
            raise ValueError("step 必须且只能指定 frames、seconds 或 to_frame 之一")
        payload: dict[str, Any] = {"cmd": "step"}
        if frames is not None:
            if type(frames) is not int or not 1 <= frames <= 18000:
                raise ValueError("step frames 必须在 1..18000 之间")
            payload["frames"] = frames
        elif to_frame is not None:
            if type(to_frame) is not int or not 0 <= to_frame < 2**32:
                raise ValueError("to_frame 必须是 uint32 范围的绝对帧号")
            payload["to_frame"] = to_frame
        else:
            val = float(seconds)
            if not 0.03 <= val <= 600.0:
                raise ValueError("step seconds 必须在 0.03..600.0 之间")
            payload["seconds"] = val
        res = self._request(payload)
        if not wait:
            return res

        # The native receipt is bound to this session and command. Never claim
        # another client's pause, an overshoot, or a terminal result as success.
        if res.get("receipt") is not None:
            final = self._await_receipt(
                res, timeout=timeout, poll_interval=poll_interval
            )
            state = self.state()
            # Late inspection can race with end/start on the same PID.
            same_session = state.get("session") == final["receipt"]["session"]
            return {**final, "state": state if same_session else None}

        deadline = time.monotonic() + timeout
        last_state: dict[str, Any] = {}
        while True:
            last_state = self.state()
            if (
                not last_state.get("stepping")
                or last_state.get("state") != "Running"
                or not last_state.get("is_playing")
            ):
                return {**res, "state": last_state}
            if time.monotonic() >= deadline:
                hint = (
                    "（战斗仍处于暂停状态，可能存在其他原版暂停键或模态面板）"
                    if last_state.get("paused")
                    else ""
                )
                raise DevCommandError(
                    "step_timeout",
                    f"等待 step 完成超时 ({timeout:.1f}s){hint}",
                    cmd="step",
                    response=last_state,
                )
            time.sleep(poll_interval)

    def deploy(
        self,
        target: str | int,
        row: int,
        col: int,
        direction: str,
        *,
        confirm: bool = False,
        confirm_frames: int = 2,
        while_paused: bool = False,
        wait: bool = False,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        if type(row) is not int or type(col) is not int:
            raise ValueError("row 与 col 必须为整数")
        norm_dir = str(direction).strip().lower()
        if norm_dir not in DIRECTIONS:
            raise ValueError(f"direction 必须为 {DIRECTIONS} 之一")
        selector = _target_selector(target, uid_key="card_uid", id_key="char_id")
        res = self._request(
            {
                "cmd": "deploy",
                **selector,
                "row": row,
                "col": col,
                "direction": norm_dir,
                "while_paused": while_paused,
            }
        )
        # Legacy confirm now waits for evidence, never advances the battle itself.
        return self._await_receipt(res, timeout=timeout) if wait or confirm else res

    def skill(
        self,
        unit: str | int,
        extra: str = "",
        *,
        confirm: bool = False,
        confirm_frames: int = 2,
        while_paused: bool = False,
        wait: bool = False,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        selector = _target_selector(unit, uid_key="unit_uid", id_key="char_id")
        res = self._request(
            {
                "cmd": "skill",
                **selector,
                "extra": str(extra),
                "while_paused": while_paused,
            }
        )
        # Legacy confirm now waits for evidence, never advances the battle itself.
        return self._await_receipt(res, timeout=timeout) if wait or confirm else res

    def withdraw(
        self,
        unit: str | int,
        *,
        confirm: bool = False,
        confirm_frames: int = 2,
        while_paused: bool = False,
        wait: bool = False,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        selector = _target_selector(unit, uid_key="unit_uid", id_key="char_id")
        res = self._request(
            {"cmd": "withdraw", **selector, "while_paused": while_paused}
        )
        # Legacy confirm now waits for evidence, never advances the battle itself.
        return self._await_receipt(res, timeout=timeout) if wait or confirm else res

    def wait_until(
        self,
        predicate: str | Callable[[dict[str, Any]], bool],
        *,
        timeout: float = 60.0,
        poll_interval: float = 0.1,
        speed: str | None = None,
    ) -> dict[str, Any]:
        if isinstance(predicate, str):
            expr = predicate.strip()
            if (
                expr.startswith("enemy_spawn:")
                or expr.startswith("unit_dead:")
                or expr in {"leak", "leak>=1"}
            ):
                if expr.startswith("enemy_spawn:"):
                    kind, key, target = "enemy_spawn", "enemy_id", expr.split(":", 1)[1]
                elif expr.startswith("unit_dead:"):
                    uid = expr.split(":", 1)[1]
                    if (
                        not uid.isascii()
                        or not uid.isdecimal()
                        or not 0 < int(uid) < 2**32
                    ):
                        raise ValueError(
                            "unit_dead 断点必须指定本局我方实例 UID（不是干员 ID）"
                        )
                    kind, key, target = "unit_dead", "unit_uid", int(uid)
                else:
                    kind, key, target = "leak", None, None
                req = {"cmd": "breakpoint", "kind": kind}
                if key is not None:
                    req[key] = target
                result = self._await_receipt(
                    self._request(req), timeout=timeout, poll_interval=poll_interval
                )
                return {**result, "matched": result["receipt"]["status"] == "applied"}
        fn = compile_predicate(predicate)
        st = self.state()
        if fn(st):
            if (
                st.get("state") == "Running"
                and st.get("is_playing")
                and not st.get("paused")
            ):
                self.pause()
                st = self.state()
            return {
                "matched": True,
                "terminated": st.get("state") != "Running" or not st.get("is_playing"),
                "state": st,
            }

        if st.get("state") != "Running" or not st.get("is_playing"):
            return {"matched": False, "terminated": True, "state": st}

        if speed is not None:
            self.speed(speed)
        if st.get("paused"):
            self.resume()

        deadline = time.monotonic() + timeout
        while True:
            time.sleep(poll_interval)
            st = self.state()
            if fn(st):
                if (
                    st.get("state") == "Running"
                    and st.get("is_playing")
                    and not st.get("paused")
                ):
                    self.pause()
                    st = self.state()
                return {
                    "matched": True,
                    "terminated": st.get("state") != "Running"
                    or not st.get("is_playing"),
                    "state": st,
                }
            if st.get("state") != "Running" or not st.get("is_playing"):
                return {"matched": False, "terminated": True, "state": st}
            if time.monotonic() >= deadline:
                try:
                    if not st.get("paused"):
                        self.pause()
                except DevCommandError:
                    pass
                raise DevCommandError(
                    "wait_timeout",
                    f"等待条件超时 ({timeout:.1f}s)",
                    cmd="wait",
                    response=st,
                )


def render_ascii_map(map_data: dict[str, Any]) -> str:
    """将 map 响应渲染为带行列坐标的紧凑 ASCII 网格。"""
    width = int(map_data.get("width", 0))
    height = int(map_data.get("height", 0))
    tiles = {(t["row"], t["col"]): t for t in map_data.get("tiles", [])}

    def _cell(tile: dict[str, Any] | None) -> str:
        if tile is None:
            return "  "
        if tile.get("occupied_uid") is not None:
            return "@ "
        if tile.get("is_start"):
            return "S "
        if tile.get("is_end"):
            return "E "
        if tile.get("is_hidden"):
            return "? "
        btype = tile.get("buildable_type")
        if btype == "MELEE":
            return "+ "
        if btype == "RANGED":
            return "= "
        if btype == "ALL":
            return "* "
        return "# "

    lines = [f"Map {width}x{height} (row 0 at bottom -> top = {height - 1}):"]
    header = "    " + "".join(f"{c:<2}" for c in range(width))
    lines.append(header.rstrip())
    for r in range(height - 1, -1, -1):
        row_cells = "".join(_cell(tiles.get((r, c))) for c in range(width))
        lines.append(f"{r:>2}: {row_cells.rstrip()}")
    lines.append(
        "Legend: +=MELEE ==RANGED *=ALL #=UNBUILDABLE S=START E=END @=OCCUPIED ?=HIDDEN"
    )
    return "\n".join(lines)


def format_state_summary(st: dict[str, Any]) -> str:
    """将 state 响应格式化为极简可读文本。"""
    lines = [
        f"state={st.get('state')} stage={st.get('stage_id')} playing={st.get('is_playing')} "
        f"paused={st.get('paused')} speed={st.get('speed_level')} "
        f"frame={st.get('frame')} t={st.get('elapsed_seconds')} pending={st.get('pending_ops')}",
        f"cost={st.get('cost')}/{st.get('max_cost')} life={st.get('life_point')}(+{st.get('temp_life_point')}) "
        f"deploy_rem={st.get('remaining_character_cnt')}/{st.get('character_limit')} "
        f"enemies_rem={st.get('remaining_enemies')}",
    ]
    hand = st.get("hand", [])
    if hand:
        lines.append("Hand:")
        for c in hand:
            lines.append(
                f"  uid={c['unique_id']} {c['char_id']} cost={c['cost']} state={c['state']} "
                f"rem={c['remaining_cnt']} cd={c['respawn_remaining']} ready={c['ready_to_spawn']}"
            )
    chars = st.get("characters", [])
    if chars:
        lines.append("Characters:")
        for u in chars:
            pos = u["grid_pos"]
            sk = (
                f"skill={u['skill_id']} sp={u['sp']}/{u['max_sp']} ready={u['skill_ready']}"
                if u.get("skill_id")
                else "no_skill"
            )
            lines.append(
                f"  uid={u['instance_uid']} {u['id']} ({pos['row']},{pos['col']}) dir={u['direction']} "
                f"hp={u['hp']}/{u['max_hp']} {sk}"
            )
    enemies = st.get("enemies", [])
    if enemies:
        lines.append("Enemies:")
        for e in enemies:
            pos = e["grid_pos"]
            lines.append(
                f"  uid={e['instance_uid']} {e['id']} ({pos['row']},{pos['col']}) "
                f"hp={e['hp']}/{e['max_hp']} mode={e['mode_index']}"
            )
    diag = st.get("diagnostics_summary")
    if diag:
        lines.append(
            f"Diagnostics: bgm={diag.get('current_bgm')!r} switches={diag.get('bgm_switch_count')} "
            f"err={diag.get('log_error_count')} exc={diag.get('log_exception_count')} "
            f"res_fail={diag.get('resource_failure_count')}"
        )
    return "\n".join(lines)


def format_diagnostics_summary(diag: dict[str, Any]) -> str:
    summary = diag.get("summary", {})
    lines = [
        f"bgm={summary.get('current_bgm')!r} switches={summary.get('bgm_switch_count', 0)} "
        f"errors={summary.get('log_error_count', 0)} exceptions={summary.get('log_exception_count', 0)} "
        f"resource_failures={summary.get('resource_failure_count', 0)} "
        f"next_cursor={diag.get('next_cursor', 0)} has_more={diag.get('has_more', False)}"
    ]
    for entry in diag.get("bgm_history", []):
        lines.append(
            f"  BGM [s={entry['session']} f={entry['frame']}] {entry['bank_name']}"
        )
    for entry in diag.get("logs", []):
        lines.append(
            f"  LOG #{entry['sequence']} [{entry['level']}] {entry['message']}"
        )
    for entry in diag.get("resource_failures", []):
        lines.append(f"  RES #{entry['sequence']} [{entry['source']}] {entry['path']}")
    return "\n".join(lines)
