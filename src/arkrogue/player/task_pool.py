"""Reserve task-owned, headless residents through their serial coordinators."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
import os
from pathlib import Path
from uuid import uuid4
import time

from arkrogue.core.state_access import acquire_runtime_slot, process_running

from .protocol import PlayerState
from .resident import _resident_sessions, _valid_pid, launch_detached, submit


IDLE_SECONDS = 600


def _root(state):
    return os.path.normcase(str(Path(state).resolve()))


def _idle(status):
    return (
        status.get("state") == PlayerState.EnvironmentReady
        and not status.get("connection_uncertain")
        and not status.get("pipe_busy")
        and not status.get("host_operation")
        and status.get("active_session") is None
    )


class TaskOwner:
    """Only the coordinator changes reservations, between native requests."""

    def __init__(self, state, task_id, topic_id, pid, status):
        if not (
            task_id
            and topic_id
            and status.get("headless") is True
            and status.get("launch_id")
            and status.get("pid") == pid
        ):
            raise ValueError("无法核实任务的无头 Player 身份")
        self.pid = pid
        self.identity = dict(
            task_id=task_id,
            state_root=_root(state),
            topic_id=topic_id,
            launch_id=status["launch_id"],
            speed_scale=status["speed_scale"],
            runtime_fingerprint=status.get("runtime_fingerprint"),
        )
        self.reservation = None
        self.idle_since = time.monotonic()

    def _matches(self, status):
        return (
            status.get("pid") == self.pid
            and status.get("launch_id") == self.identity["launch_id"]
            and status.get("headless") is True
            and status.get("speed_scale") == self.identity["speed_scale"]
            and status.get("runtime_fingerprint")
            == self.identity["runtime_fingerprint"]
        )

    def _release_abandoned(self):
        if self.reservation and not process_running(self.reservation[0]):
            self.reservation = None
            self.idle_since = time.monotonic()

    def expired(self, status):
        if not status or not self._matches(status) or not _idle(status):
            self.idle_since = None
            return False
        self._release_abandoned()
        if self.reservation:
            self.idle_since = None
            return False
        now = time.monotonic()
        if self.idle_since is None:
            self.idle_since = now
        return now - self.idle_since >= IDLE_SECONDS

    def check(self, request, status):
        binding = request.get("task_binding")
        if (
            not isinstance(binding, dict)
            or any(binding.get(k) != v for k, v in self.identity.items())
            or not self._matches(status)
        ):
            raise ValueError("任务、启动标识或 Player 条件不匹配")
        op = request.get("operation")
        if op == "status":
            return
        self._release_abandoned()
        if op in {"reserve", "start", "quit"} and not _idle(status):
            raise ValueError("任务 Player 尚未确认空闲")
        if op == "quit":
            if self.reservation:
                raise ValueError("任务 Player 已预留")
            return
        client = binding.get("client_pid")
        reservation = (client, binding.get("reservation"))
        if op == "reserve":
            if (
                not _valid_pid(client)
                or not process_running(client)
                or not reservation[1]
            ):
                raise ValueError("任务预留标识无效")
            if self.reservation and self.reservation != reservation:
                raise ValueError("任务 Player 已预留")
            self.reservation = reservation
        elif self.reservation != reservation:
            raise ValueError("任务未持有该 Player 的预留")
        elif op == "release":
            self.reservation = None
        elif op == "end":
            if (
                status.get("active_session") is None
                or request.get("session") != status["active_session"]
                or status.get("pipe_busy")
                or status.get("connection_uncertain")
            ):
                raise ValueError("不能确认要结束的任务场次")
        elif op != "start":
            raise ValueError("任务不支持此操作")
        self.idle_since = None


def _owned(state, task_id):
    if not isinstance(task_id, str) or not task_id:
        raise ValueError("缺少任务标识")
    root = _root(state)
    for pid, data in sorted(_resident_sessions(state)):
        if (
            data.get("task_id") == task_id
            and data.get("state_root") == root
            and data.get("headless") is True
            and data.get("launch_id")
        ):
            yield (
                pid,
                {
                    k: data.get(k)
                    for k in (
                        "task_id",
                        "state_root",
                        "launch_id",
                        "topic_id",
                        "speed_scale",
                        "runtime_fingerprint",
                    )
                },
            )


def task_status(state, task_id, pid, launch_id):
    identity = dict(_owned(state, task_id)).get(pid)
    if not identity or identity["launch_id"] != launch_id:
        raise ValueError("未找到启动标识一致的任务 Player")
    return submit(state, pid, dict(operation="status", task_binding=identity))


def close_task(state, task_id):
    closed, skipped = [], []
    for pid, binding in _owned(state, task_id):
        try:
            submit(state, pid, dict(operation="quit", task_binding=binding))
            closed.append(pid)
        except (OSError, ValueError, RuntimeError) as error:
            skipped.append(dict(pid=pid, reason=str(error)))
    return dict(closed=closed, skipped=skipped)


def _make_room(state, incompatible):
    """At full capacity release at most one verified idle resident of this task."""
    try:
        with acquire_runtime_slot(state):
            return
    except RuntimeError:
        pass
    for pid, identity in incompatible:
        try:
            submit(state, pid, dict(operation="quit", task_binding=identity))
            return
        except (OSError, ValueError, RuntimeError):
            continue


class TaskTargets(list):
    """PID-compatible targets carrying reservations for run_lua_batch."""

    def __init__(self, topic_id, speed, records_directory, runtime_fingerprint=None):
        self.records_directory = records_directory
        super().__init__()
        self.bindings = {}
        self.topic_id = topic_id
        self.speed = speed
        self.runtime_fingerprint = runtime_fingerprint

    def reserve(self, state, pid, identity):
        binding = dict(identity, client_pid=os.getpid(), reservation=uuid4().hex)
        submit(state, pid, dict(operation="reserve", task_binding=binding))
        self.bindings[pid] = binding
        self.append(pid)

    def release(self, state):
        for pid, binding in self.bindings.items():
            with suppress(OSError, ValueError, RuntimeError):
                submit(state, pid, dict(operation="release", task_binding=binding))
        self.bindings.clear()
        self.clear()


@contextmanager
def task_pool(
    state,
    task_id,
    topic_id,
    workers=3,
    speed=None,
    *,
    records_directory,
    runtime_options=None,
    runtime_config=None,
):
    from .runtime_config import resolve_runtime_options

    if type(workers) is not int or not 1 <= workers <= 16:
        raise ValueError("--workers 范围为 1 至 16")
    if runtime_options is None:
        effective_clock = (
            "deterministic" if (speed is not None and float(speed) != 1.0) else None
        )
        runtime_options, resolved_speed = resolve_runtime_options(
            state=state,
            config_path=runtime_config,
            headless=True,
            speed_scale=speed,
            default_det_speed=16.0,
            clock_mode=effective_clock,
        )
    else:
        resolved_speed = 1.0 if speed is None else float(speed)
    if type(resolved_speed) not in (int, float) or not 1 <= resolved_speed <= 100:
        raise ValueError("倍率须在 1 到 100 之间")
    expected_fp = runtime_options.fingerprint()
    targets = TaskTargets(
        topic_id, resolved_speed, records_directory, runtime_fingerprint=expected_fp
    )
    arguments = [
        "serve",
        "--topic",
        topic_id,
        "--headless",
        "--client-clock" if runtime_options.client_clock else "--deterministic",
        "--speed-scale",
        str(resolved_speed),
        *(
            ["--runtime-config", str(Path(runtime_config).resolve())]
            if runtime_config is not None
            else []
        ),
        "--task-owner",
        task_id,
        "--task-records",
        str(records_directory),
    ]
    try:
        incompatible = []
        for pid, identity in _owned(state, task_id):
            if (
                identity["topic_id"] != topic_id
                or identity["speed_scale"] != resolved_speed
                or (
                    identity.get("runtime_fingerprint") is not None
                    and identity.get("runtime_fingerprint") != expected_fp
                )
            ):
                incompatible.append((pid, identity))
                continue
            with suppress(OSError, ValueError, RuntimeError):
                targets.reserve(state, pid, identity)
            if len(targets) >= workers:
                break
        missing = workers - len(targets)
        if missing:
            if not targets and incompatible:
                _make_room(state, incompatible)
            # Each coordinator acquires its own runtime slot. Keep any successful
            # reservations if another task takes the remaining slots first.
            with ThreadPoolExecutor(missing) as pool:
                starts = [
                    pool.submit(launch_detached, state, arguments)
                    for _ in range(missing)
                ]
                for start in starts:
                    try:
                        pid = start.result()["pid"]
                        identity = dict(_owned(state, task_id)).get(pid)
                        if (
                            not identity
                            or identity["topic_id"] != topic_id
                            or identity["speed_scale"] != resolved_speed
                            or (
                                identity.get("runtime_fingerprint") is not None
                                and identity.get("runtime_fingerprint") != expected_fp
                            )
                        ):
                            raise RuntimeError("新启动的任务 Player 身份不匹配")
                        targets.reserve(state, pid, identity)
                    except (OSError, ValueError, RuntimeError) as error:
                        failure = error
            if not targets:
                raise failure
        yield targets
    finally:
        targets.release(state)
