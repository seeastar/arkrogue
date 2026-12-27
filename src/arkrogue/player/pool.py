"""Schedule Lua battles on independent temporary or resident Players."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue
from threading import Lock

from .lua_runner import read_lua_report
from .resident import find_idle_residents
from .scout import wait_for_record
from .task_pool import TaskTargets


def _targets(
    state, topic, speed, workers, pid, pids, use_residents, runtime_options=None
):
    if type(workers) is not int or not 1 <= workers <= 16:
        raise ValueError("--workers 范围为 1 至 16")
    if sum((pid is not None, pids is not None, use_residents)) > 1:
        raise ValueError("--pid、--pids、--use-residents 不能同时指定")
    if pid is not None:
        pids = [pid]
    if pids is None and not use_residents:
        return [None] * workers
    if pids is not None and (
        not 1 <= len(pids) <= 16
        or any(type(p) is not int or not 0 < p <= 0xFFFFFFFF for p in pids)
        or len(set(pids)) != len(pids)
    ):
        raise ValueError("请指定 1 至 16 个不重复的有效 PID")
    if isinstance(pids, TaskTargets):
        if pids.topic_id != topic or pids.speed != speed:
            raise ValueError("任务 Player 的主题或倍率不匹配")
        if (
            runtime_options is not None
            and pids.runtime_fingerprint is not None
            and pids.runtime_fingerprint != runtime_options.fingerprint()
        ):
            raise ValueError("任务 Player 的运行优化配置不匹配")
        return list(pids.bindings)
    idle = find_idle_residents(
        state,
        topic_id=topic,
        speed_scale=speed,
        pids=pids,
        runtime_options=runtime_options,
    )
    if not idle:
        raise ValueError("没有主题、倍率与运行配置一致的空闲无头常驻 Player")
    if pids:
        return [p for p in pids if p in idle]
    return idle[:workers]


def _report(records_directory, status, pid, session, frozen, script):
    # wait_for_record recovers an archive bound to this session on disconnect.
    finished = wait_for_record(
        status,
        pid,
        session,
        records_dir=records_directory,
        experiment_id=script.get("experiment_id"),
        expected_script_sha256=script["sha256"],
        expected_frozen=frozen,
        expected_params_sha256=script.get("params_sha256"),
    )
    loaded = read_lua_report(
        finished,
        frozen,
        script,
        experiment_id=script.get("experiment_id"),
        params_sha256=script.get("params_sha256"),
        include_raw=True,
    )
    if isinstance(loaded, tuple):
        report, raw_archive, raw_report = loaded
        finished = {
            **finished,
            "_archive": raw_archive,
            "_raw_report": raw_report,
        }
    else:
        report = loaded
    report["_archive_path"] = str(finished["record"])
    report["_report_path"] = str(Path(finished["record"]).with_suffix(".lua.json"))
    return finished, report


def run_lua_pool(
    service,
    jobs,
    collect,
    *,
    workers=1,
    pid=None,
    pids=None,
    use_residents=False,
    speed_scale=None,
    runtime_options=None,
    prepare=None,
    on_started=None,
    on_error=None,
    postprocess=None,
):
    if not jobs:
        return
    topic = jobs[0][0]["roguelike"]["topic_id"]
    resolved_speed = speed_scale
    if runtime_options is None and resolved_speed is None:
        from .runtime_config import resolve_runtime_options

        runtime_options, resolved_speed = resolve_runtime_options(
            state=service.state,
            headless=True,
            speed_scale=None,
            default_det_speed=16.0,
        )
    elif resolved_speed is None:
        resolved_speed = 1.0 if runtime_options.client_clock else 16.0
    targets = _targets(
        service.state,
        topic,
        resolved_speed,
        workers,
        pid,
        pids,
        use_residents,
        runtime_options=runtime_options,
    )
    records_directory = (
        pids.records_directory
        if isinstance(pids, TaskTargets)
        else service.state / "records"
    )
    pending = Queue()
    for index in range(len(jobs)):
        pending.put(index)
    callbacks = Lock()
    failures = []
    failed_jobs = []
    callback_errors = []
    results = {}
    next_index = 0

    def invoke(callback, *args):
        try:
            return callback(*args)
        except (OSError, RuntimeError, ValueError) as error:
            callback_errors.append(error)
            raise

    def deliver(index, finished=None, report=None, error=None):
        nonlocal next_index
        with callbacks:
            results[index] = (finished, report, error)
            while next_index in results:
                done, value, issue = results.pop(next_index)
                current = jobs[next_index][0]
                if issue is None:
                    invoke(collect, next_index, current, done, value)
                elif on_error:
                    invoke(on_error, next_index, current, issue)
                if issue is not None:
                    failed_jobs.append(issue)
                next_index += 1

    def consume(start, status):
        player = status()["pid"]
        while not callback_errors:
            try:
                index = pending.get_nowait()
            except Empty:
                return
            frozen, script = jobs[index]
            with callbacks:
                if prepare:
                    script = invoke(prepare, index, frozen, script)
            try:
                accepted = start(dict(kind="frozen", value=frozen, lua_script=script))
                with callbacks:
                    if on_started:
                        invoke(on_started, script, player, accepted["session"])
                finished, report = _report(
                    records_directory,
                    status,
                    player,
                    accepted["session"],
                    frozen,
                    script,
                )
                if postprocess is not None:
                    postprocess(index, frozen, finished, report)
            except (OSError, RuntimeError, ValueError) as error:
                deliver(
                    index,
                    error=dict(error=str(error), integrity="incomplete", pid=player),
                )
                raise
            deliver(index, finished, report)
            if finished.get("recovered") and not pending.empty():
                from .protocol import PlayerState

                current = status()
                if (
                    current.get("pid") != player
                    or current.get("state") != PlayerState.EnvironmentReady
                ):
                    raise RuntimeError("已恢复归档，原 Player 不再空闲")

    def worker(target):
        for attempt in range(2):
            if pending.empty() or callback_errors:
                return
            try:
                if target is None:
                    run_kwargs = dict(
                        resident=True,
                        headless=True,
                        speed_scale=resolved_speed,
                        topic_id=topic,
                        publish=None,
                        batch=consume,
                    )
                    if runtime_options is not None:
                        run_kwargs["runtime_options"] = runtime_options
                    service._run(None, **run_kwargs)
                else:
                    options = {}
                    if isinstance(pids, TaskTargets):
                        options["task_binding"] = pids.bindings[target]
                    consume(
                        lambda request: service.session(
                            "start", pid=target, **request, **options
                        ),
                        lambda: service.session(pid=target, **options),
                    )
                return
            except (OSError, RuntimeError, ValueError) as error:
                with callbacks:
                    failures.append(error)
                if target is not None or attempt:
                    return

    targets = targets[: len(jobs)]
    with ThreadPoolExecutor(len(targets)) as pool:
        list(pool.map(worker, targets))
    if callback_errors:
        raise callback_errors[0]
    if next_index != len(jobs) or (
        failed_jobs and (not on_error or len(failed_jobs) == len(jobs))
    ):
        raise RuntimeError(
            f"批次未完成，已处理 {next_index}/{len(jobs)} 场：{failures[-1]}"
        ) from failures[-1]
