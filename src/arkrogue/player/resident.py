"""Forward start requests to the CLI process holding the data-directory lease."""

import hmac
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
from urllib.error import HTTPError
from uuid import uuid4

from arkrogue.core.errors import DomainError, RemoteError, diagnostic
from arkrogue.core.files import atomic_json
from arkrogue.core.state_access import process_running
from arkrogue.core.wire_ids import INPUT_FILE_LIMIT


def _valid_pid(pid):
    return type(pid) is int and 0 < pid <= 0xFFFFFFFF


def _session_directory(state):
    return Path(state) / "cache" / "cli-sessions"


def _descriptor(state, pid):
    if not _valid_pid(pid):
        raise ValueError("Player PID 必须为正整数")
    return _session_directory(state) / f"{pid}.json"


def _resident_sessions(state, *, prune=True):
    for path in _session_directory(state).glob("*.json"):
        if not (path.stem.isascii() and path.stem.isdecimal() and len(path.stem) <= 10):
            continue
        pid = int(path.stem)
        if not _valid_pid(pid) or str(pid) != path.stem:
            continue
        if not process_running(pid):
            if prune:
                path.unlink(missing_ok=True)
            continue
        try:
            data = json.loads(path.read_bytes())
        except (FileNotFoundError, ValueError):
            continue
        coordinator = data.get("coordinator_pid") if isinstance(data, dict) else None
        if not _valid_pid(coordinator):
            continue
        if not process_running(coordinator):
            if prune:
                path.unlink(missing_ok=True)
        elif data.get("resident") is True:
            yield pid, data


def list_resident_sessions(state, *, prune=True):
    return [
        dict(
            pid=pid,
            **{
                k: data.get(k)
                for k in (
                    "topic_id",
                    "headless",
                    "speed_scale",
                    "client_clock",
                    "clock_mode",
                    "runtime_fingerprint",
                    "runtime_slot",
                    "state",
                )
            },
        )
        for pid, data in sorted(_resident_sessions(state, prune=prune))
        if data.get("task_id") is None
    ]


def find_idle_residents(
    state,
    *,
    topic_id,
    headless=True,
    speed_scale=None,
    pids=None,
    client_clock=None,
    runtime_options=None,
):
    from .protocol import PlayerState

    expected_fp = runtime_options.fingerprint() if runtime_options is not None else None
    if client_clock is None and runtime_options is not None:
        client_clock = runtime_options.client_clock

    result = []
    for item in list_resident_sessions(state):
        pid = item["pid"]
        if item["topic_id"] != topic_id or (pids is not None and pid not in pids):
            continue
        try:
            status = submit(state, pid, {"operation": "status"})
        except (OSError, ValueError, RuntimeError):
            continue
        if (
            status.get("state") != PlayerState.EnvironmentReady
            or status.get("headless") != headless
            or (speed_scale is not None and status.get("speed_scale") != speed_scale)
        ):
            continue
        if expected_fp is not None and status.get("runtime_fingerprint") is not None:
            if status.get("runtime_fingerprint") != expected_fp:
                continue
        elif client_clock is not None:
            if bool(status.get("client_clock", False)) != bool(client_clock):
                continue
        result.append(pid)
    return result


def discover_resident_pid(state):
    pids = [item["pid"] for item in list_resident_sessions(state)]
    if not pids:
        raise RuntimeError("未找到运行中的常驻 Player，请先执行 arkrogue serve")
    if len(pids) > 1:
        candidates = "、".join(map(str, pids))
        raise RuntimeError(
            f"发现多个常驻 Player（{candidates}），请用 --pid <PID> 指定目标"
        )
    return pids[0]


def ensure_no_resident_session(state):
    pids = sorted(pid for pid, _ in _resident_sessions(state))
    if pids:
        candidates = "、".join(map(str, pids))
        raise DomainError(
            f"当前数据目录已有运行中的常驻 Player（PID {candidates}）",
            code="cli.resident_already_running",
            phase="serve",
            recovery="直接执行 arkrogue start 提交战斗，或先执行 arkrogue session quit 退出当前会话。",
        )


def _detached_failure(log_path):
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if (
            isinstance(payload, dict)
            and payload.get("schema") == "arkrogue-diagnostic-v1"
        ):
            context = payload.get("context")
            note = f"log={log_path}"
            enriched = {
                **payload,
                "context": f"{context}; {note}" if context else note,
            }
            try:
                return RemoteError(enriched)
            except DomainError:
                return None
    return None


def launch_detached(state, arguments, *, count=1):
    from concurrent.futures import ThreadPoolExecutor

    if not 1 <= count <= 16:
        raise ValueError("--count 范围为 1 至 16")
    if count == 1:
        return _launch_one(state, arguments)
    with ThreadPoolExecutor(count) as pool:
        futures = [pool.submit(_launch_one, state, arguments) for _ in range(count)]
    try:
        return {"sessions": [f.result() for f in futures]}
    except BaseException:
        for f in futures:
            if not f.exception():
                try:
                    submit(state, f.result()["pid"], {"operation": "quit"})
                except (OSError, ValueError, RuntimeError):
                    pass
        raise


def _launch_one(state, arguments):
    log_path = _session_directory(state) / f"serve-{uuid4().hex}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("xb") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                "-X",
                "utf8",
                "-m",
                "arkrogue",
                "--state",
                str(state),
                *arguments,
            ],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW
            | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    deadline = time.monotonic() + 300
    try:
        while time.monotonic() < deadline:
            code = process.poll()
            if code is not None:
                failure = _detached_failure(log_path)
                if failure is not None:
                    raise failure
                raise RuntimeError(
                    f"常驻 CLI 在就绪前退出（退出码 {code}），日志见 {log_path}"
                )
            for pid, session in _resident_sessions(state):
                if session["coordinator_pid"] == process.pid:
                    return {
                        "event": "listening",
                        "pid": pid,
                        "state": session["state"],
                        "log": str(log_path),
                    }
            time.sleep(0.2)
        raise TimeoutError(f"等待常驻 Player 就绪超过 300 秒，日志见 {log_path}")
    except BaseException:
        if process.poll() is None:
            # The coordinator owns the Player's kill-on-close job and the state lease.
            process.terminate()
            process.wait(timeout=5)
        raise


class _Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def do_POST(self):
        endpoint = self.server.endpoint
        if self.path != "/request" or not hmac.compare_digest(
            self.headers.get("Authorization", "").encode(),
            endpoint.token.encode(),
        ):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= INPUT_FILE_LIMIT * 3:
                raise ValueError("请求长度超出范围")
            request = json.loads(self.rfile.read(size))
            response = {"result": endpoint.dispatch(request)}
            code = 200
        except (OSError, ValueError, RuntimeError) as error:
            response = {
                "error": diagnostic(error, domain="cli", phase="session").to_dict()
            }
            code = 400
        body = json.dumps(response, ensure_ascii=False, allow_nan=False).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            # The caller may disconnect after submitting a request. Never replay it.
            return


class ResidentEndpoint:
    def __init__(self, state, pid, host, start, *, topic_id=None, task_id=None):
        self.pid = pid
        self.host = host
        self.start = start
        self.topic_id = topic_id
        self.path = _descriptor(state, pid)
        self.token = secrets.token_hex(32)
        self.closing = False
        self.restart_from = None
        self.task = None
        if task_id is not None:
            from .task_pool import TaskOwner

            self.task = TaskOwner(state, task_id, topic_id, pid, host.snapshot())

    def __enter__(self):
        self.server = HTTPServer(("127.0.0.1", 0), _Handler)
        self.server.timeout = 0.2
        self.server.endpoint = self
        try:
            atomic_json(
                self.path,
                {
                    "port": self.server.server_port,
                    "token": self.token,
                    "coordinator_pid": os.getpid(),
                    "resident": self.start is not None,
                    "topic_id": self.topic_id,
                    "state": self.host.snapshot()["state"],
                    "runtime_slot": self.host.runtime_directory.name,
                    "headless": self.host.snapshot()["headless"],
                    "speed_scale": self.host.snapshot()["speed_scale"],
                    "client_clock": self.host.snapshot().get("client_clock", False),
                    "clock_mode": self.host.snapshot().get("clock_mode"),
                    "runtime_options": self.host.snapshot().get("runtime_options"),
                    "runtime_fingerprint": self.host.snapshot().get(
                        "runtime_fingerprint"
                    ),
                    **(self.task.identity if self.task else {}),
                },
            )
        except BaseException:
            self.server.server_close()
            raise
        return self

    def __exit__(self, *args):
        try:
            self.path.unlink(missing_ok=True)
        finally:
            self.server.server_close()

    def poll(self, status=None):
        if self.task and self.task.expired(status):
            self.closing = True
            self.host.close()
            return
        self.server.handle_request()

    def dispatch(self, request):
        if not isinstance(request, dict):
            raise ValueError("请求必须是 JSON 对象")
        operation = request.get("operation")
        if self.task:
            status = self.host.refresh()
            self.task.check(request, status)
            if operation in {"reserve", "release", "status"}:
                return status
        elif "task_binding" in request:
            raise ValueError("该 Player 不属于攻略任务")
        if operation == "start":
            if self.start is None:
                raise ValueError("请用 arkrogue serve 启动可提交后续战斗的会话")
            if request.get("kind") not in {"spec", "frozen"} or "value" not in request:
                raise ValueError("start 需要提供规格或冻结输入")
            return self.start(request)
        if operation == "status":
            return self.host.refresh()
        if operation == "quit" and self.start is not None:
            # Close the active battle before sending the native quit request.
            self.closing = True
            self.host.close()
            return self.host.snapshot()
        if operation in {"end", "restart", "quit"}:
            result = self.host.control(operation)
            if operation == "restart":
                # The native session number advances after cleanup completes.
                self.restart_from = result["session"]
            self.closing = operation == "quit"
            return result
        raise ValueError("未知会话操作")


_SUBMIT_LOCAL = threading.local()


def _cached_descriptor(state, pid):
    path = _descriptor(state, pid)
    try:
        st = path.stat()
    except FileNotFoundError as error:
        raise FileNotFoundError(
            f"在当前数据目录找不到 Player {pid} 的 CLI 会话"
        ) from error
    cache = getattr(_SUBMIT_LOCAL, "descriptors", None)
    if cache is None:
        cache = {}
        _SUBMIT_LOCAL.descriptors = cache
    key = (str(path), st.st_mtime_ns, st.st_size)
    cached = cache.get(str(path))
    if cached is not None and cached[0] == key:
        return cached[1]
    token = json.loads(path.read_bytes())
    cache[str(path)] = (key, token)
    return token


def _http_request(port: int, token_header: str, body: bytes) -> tuple[int, bytes]:
    headers = {
        "Authorization": token_header,
        "Content-Type": "application/json",
    }
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=600)
    try:
        conn.request("POST", "/request", body=body, headers=headers)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def submit(state, pid, payload):
    token = _cached_descriptor(state, pid)
    binding = payload.get("task_binding")
    if binding is not None and (
        token.get("task_id") != binding["task_id"]
        or token.get("launch_id") != binding["launch_id"]
    ):
        raise ValueError("任务或 Player 启动标识已改变")
    port = token["port"]
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("CLI 会话端口无效")
    body = json.dumps(
        payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")
    status, data = _http_request(port, token["token"], body)
    if status == 400:
        raise RemoteError(json.loads(data)["error"])
    if status >= 400:
        raise HTTPError(
            f"http://127.0.0.1:{port}/request", status, "HTTP Error", None, None
        )
    return json.loads(data)["result"]
