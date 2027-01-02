"""Start battles and coordinate Player sessions, observation and control."""

import hashlib
from pathlib import Path
import time

from arkrogue.core.errors import DomainError

from .validation import _battle_request


def _start(
    self,
    prepare_battle_input,
    /,
    host,
    resources,
    version,
    request,
    topic_id,
    *,
    axis=None,
    captures=None,
    **caches,
):
    from arkrogue.assets.planning.mode_spec import battle_resource_mode
    from arkrogue.core.battle_wire import encode_battle_input

    prevalidated_frozen = caches.pop("prevalidated_frozen", None)
    idle = host.require_idle()
    if (
        prevalidated_frozen is not None
        and request is not None
        and request.get("value") is prevalidated_frozen
    ):
        frozen = prevalidated_frozen
    else:
        frozen = self._frozen(request)
    if battle_resource_mode(frozen) != topic_id:
        raise DomainError(
            f"常驻 Player 使用主题 {topic_id}，请启动对应主题的会话",
            code="player.topic_mismatch",
            path="/roguelike/topic_id",
        )
    input_key = hashlib.sha256(encode_battle_input(frozen)).hexdigest()
    ready = host.find_ready(input_key)
    if ready is not None:
        record = Path(ready["prepared"])
    else:
        record = prepare_battle_input(
            resources, version, frozen, progress=self.progress, **caches
        )
        host.forget_preparations([record])
        host.connect(record, self.progress, input_key=input_key)
    if request.get("replay") is not None:
        return host.start(record, replay=request["replay"])
    if request.get("lua_script") is not None:
        return host.start(record, lua_script=request["lua_script"])
    if request.get("scout_interval") is not None:
        return host.start(record, scout_interval=request["scout_interval"])
    if axis is None:
        accepted = host.start(record)
        if captures is not None and "roguelike" in frozen:
            original = (
                request["value"]
                if request["kind"] == "spec"
                else request.get("source_spec")
            )
            captures[accepted["session"]] = (frozen, original)
        return accepted
    from arkrogue.core.wire_ids import INPUT_FILE_LIMIT
    from arkrogue.player.axis import load_axis_json

    data, _ = load_axis_json(record, INPUT_FILE_LIMIT)
    digest = data["snapshot_sha256"]
    axis["identity"]["prepared_input_sha256"] = digest
    try:
        accepted = host.start(record, axis=axis["request"])
    except (OSError, RuntimeError, ValueError):
        # A rejected reply can still identify a new session that failed after
        # binding. Preserve only a matching Player status, not a guess.
        status = host.snapshot()
        session = status.get("session")
        if (
            type(session) is int
            and session > idle["session"]
            and status.get("pid") == axis["identity"]["pid"]
            and status.get("snapshot_sha256") == digest
        ):
            axis["identity"]["session"] = session
        raise
    axis["identity"]["session"] = accepted["session"]
    return accepted


def freeze_normal(self, identifier, operators, *, hard=False, seed=0):
    from arkrogue.core.state_access import state_lease
    from arkrogue.player.normal import normal_input
    from arkrogue.spec.compiler import compile_roster

    with state_lease(self.state, shared=True):
        version = self._version()
        stage = self.stage_catalog().resolve(identifier, hard=hard)
        common = self._catalogs.catalog_common(version)
        return normal_input(
            stage,
            compile_roster(operators, common),
            seed,
            material_version=version.material_version,
            manifest_sha256=version.manifest_sha256,
            catalog_sha256=common.sha256,
        )


def run_normal(
    self,
    identifier,
    operators,
    *,
    hard=False,
    seed=0,
    script_path=None,
    publish=None,
    **flags,
):
    from arkrogue.player.lua_runner import load_lua_script, read_lua_report

    frozen = self.freeze_normal(identifier, operators, hard=hard, seed=seed)
    request = {"kind": "normal", "value": frozen}
    if script_path is not None:
        request["lua_script"] = load_lua_script(script_path)
    if flags.get("headless"):
        flags.setdefault("battle_timeout", 600)

    def dispatch(event):
        if event["event"] == "finished" and "lua_script" in request:
            read_lua_report(event, frozen, request["lua_script"])
            event = {
                **event,
                "report": str(Path(event["record"]).with_suffix(".lua.json")),
            }
        if publish:
            publish(event)

    self._run(request, publish=dispatch, resident=False, **flags)


def run(
    self,
    spec=None,
    *,
    frozen=None,
    source_spec=None,
    publish=None,
    pause=False,
    **flags,
):
    if pause and not flags.get("control"):
        raise ValueError("--pause-on-start 需要 --enable-control")
    self._run(
        {**_battle_request(spec, frozen), "source_spec": source_spec},
        publish=publish,
        resident=False,
        pause=pause,
        **flags,
    )


def serve(self, spec=None, *, frozen=None, topic_id=None, publish=None, **flags):
    request = (
        _battle_request(spec, frozen)
        if spec is not None or frozen is not None
        else None
    )
    self._run(request, publish=publish, resident=True, topic_id=topic_id, **flags)


def start(self, spec=None, *, frozen=None, pid=None, source_spec=None):
    snapshot = self._frozen(_battle_request(spec, frozen))
    source = spec if spec is not None else source_spec
    return self.session(
        "start",
        pid=pid,
        kind="frozen",
        value=snapshot,
        **({"source_spec": source} if source is not None else {}),
    )


def session(
    self,
    discover_resident_pid,
    submit,
    /,
    action="status",
    *,
    pid=None,
    all_sessions=False,
    **data,
):
    if all_sessions:
        from arkrogue.player.resident import list_resident_sessions

        if action != "quit" or pid is not None:
            raise ValueError("--all 仅用于 session quit，且不能与 --pid 同用")
        results = []
        for item in list_resident_sessions(self.state):
            target = item["pid"]
            try:
                results.append(
                    dict(pid=target, result=self.session("quit", pid=target))
                )
            except (OSError, RuntimeError, ValueError) as error:
                results.append(dict(pid=target, error=str(error)))
        return {"sessions": results}
    if action not in {"status", "start", "end", "restart", "quit"}:
        raise ValueError("未知会话操作")
    pid = pid if pid is not None else discover_resident_pid(self.state)
    send = submit
    if send is None:
        from arkrogue.player.resident import submit as send

    return send(self.state, pid, {"operation": action, **data})


def observe(self, action="snapshot", *args, pid=None, **options):
    if action not in {"snapshot", "units", "cards", "devices", "waves", "events"}:
        raise ValueError("未知观察操作")
    return self._session_client(pid, action, args, options)


def control(self, action, *args, pid=None, **options):
    if action not in {
        "map",
        "state",
        "pause",
        "resume",
        "speed",
        "step",
        "deploy",
        "skill",
        "withdraw",
        "wait_until",
        "diagnostics",
    }:
        raise ValueError("未知战斗控制操作")
    return self._session_client(pid, action, args, options)


def _session_client(self, discover_resident_pid, pid, action, args, options):
    from arkrogue.player.session_client import BattleSessionClient

    pid = pid if pid is not None else discover_resident_pid(self.state)
    return getattr(BattleSessionClient(pid), action)(*args, **options)


def _run(
    self,
    request,
    *,
    publish,
    resident,
    pause=False,
    topic_id=None,
    axis=None,
    batch=None,
    battle_timeout=None,
    on_started=None,
    task_id=None,
    **flags,
):
    from arkrogue.assets.conversion.store import close_conversion_session
    from arkrogue.assets.deploy.unity_runtime import resolve_unity_runtime
    from arkrogue.assets.planning.mode_spec import NORMAL_MODE, battle_resource_mode
    from arkrogue.assets.planning.planner import close_planning_cache
    from arkrogue.core.state_access import state_lease, acquire_runtime_slot
    from arkrogue.materials.verification import FileVerifier
    from arkrogue.player.resident import ResidentEndpoint

    publish = publish or (lambda value: None)
    flags = dict(flags)
    runtime_config = flags.pop("runtime_config", None)
    clock_mode = flags.pop("clock_mode", None)
    if flags.get("runtime_options") is None:
        opts, resolved_speed = self._resolve_runtime(
            headless=bool(flags.get("headless", False)),
            speed_scale=flags.get("speed_scale"),
            default_det_speed=1.0,
            clock_mode=clock_mode,
            client_clock=flags.get("client_clock"),
            runtime_config=runtime_config,
            enable_diagnostics=bool(flags.get("diagnostics", False)),
        )
        flags["runtime_options"] = opts
        flags["speed_scale"] = resolved_speed
        flags["client_clock"] = opts.client_clock

    with (
        state_lease(self.state, shared=True),
        acquire_runtime_slot(self.state) as slot,
    ):
        version = self._version()
        initial_frozen = None
        if request is not None:
            frozen = self._frozen(request)
            initial_frozen = frozen
            actual_topic = battle_resource_mode(frozen)
            if topic_id is not None and topic_id != actual_topic:
                raise ValueError("指定主题与战斗输入的主题不一致")
            topic_id = actual_topic
            if request["kind"] == "spec":
                request = {**request, "source_spec": request["value"]}
            if request["kind"] != "normal":
                request = {**request, "kind": "frozen", "value": frozen}
        elif topic_id != NORMAL_MODE:
            topic_id = self._topic(topic_id, version=version).ID
        with FileVerifier(self.state) as verifier:
            unity = resolve_unity_runtime(
                self.state, allow_download=False, verifier=verifier
            )
        resources = self._resources(unity, slot_index=slot.index)
        caches = {"planning_cache": {}, "conversion_session": {}} if resident else {}
        try:
            with self._host(
                resources,
                version,
                topic_id=topic_id,
                runtime_directory=slot.directory,
                **flags,
            ) as host:
                if axis is not None:
                    player = slot.directory / "ArkRoguePlayer.exe"
                    with player.open("rb") as stream:
                        axis["identity"]["player_build_sha256"] = hashlib.file_digest(
                            stream, "sha256"
                        ).hexdigest()
                    axis["identity"]["pid"] = host.snapshot()["pid"]

                captures = {} if not flags.get("headless") and batch is None else None

                def start(value, *, prevalidated_frozen=None):
                    return self._start(
                        host,
                        resources,
                        version,
                        value,
                        topic_id,
                        axis=axis,
                        captures=captures,
                        **(
                            {"prevalidated_frozen": prevalidated_frozen}
                            if prevalidated_frozen is not None
                            else {}
                        ),
                        **caches,
                    )

                if batch is not None:
                    return batch(start, host.refresh)
                accepted = (
                    start(request, prevalidated_frozen=initial_frozen)
                    if request is not None
                    else None
                )
                if accepted is not None and on_started is not None:
                    on_started(accepted)
                pid = host.snapshot()["pid"]
                with ResidentEndpoint(
                    self.state,
                    pid,
                    host,
                    start if resident else None,
                    topic_id=topic_id,
                    task_id=task_id,
                ) as endpoint:
                    try:
                        self._wait(
                            host,
                            endpoint,
                            accepted,
                            resident,
                            publish,
                            pause=pause,
                            review=flags.get("review", False),
                            captures=captures,
                            battle_timeout=battle_timeout,
                        )
                    except BaseException:
                        if axis is not None:
                            status = host.snapshot()
                            session = axis["identity"].get("session")
                            if (
                                session is not None
                                and status.get("last_record_session") == session
                                and status.get("last_record")
                            ):
                                publish(
                                    {
                                        "event": "finished",
                                        "session": session,
                                        "record": status["last_record"],
                                    }
                                )
                        raise
        finally:
            try:
                if resident:
                    try:
                        close_conversion_session(caches["conversion_session"])
                    finally:
                        close_planning_cache(caches["planning_cache"])
            finally:
                resources.close()


def _wait(
    self,
    host,
    endpoint,
    accepted,
    resident,
    publish,
    *,
    pause,
    review,
    captures=None,
    battle_timeout=None,
):
    from arkrogue.player.protocol import PlayerState
    from arkrogue.player.session_client import BattleSessionClient

    pid = endpoint.pid
    session = accepted["session"] if accepted else None
    announced = False
    deadline = time.monotonic() + 180
    battle_deadline = time.monotonic() + battle_timeout if battle_timeout else None
    if resident:
        publish({"event": "listening", "pid": pid, "state": host.snapshot()["state"]})
    while not endpoint.closing:
        status = host.refresh(confirm_failure=not review)
        current = status["state"]
        if endpoint.restart_from is not None:
            previous = endpoint.restart_from
            endpoint.restart_from = None
            if captures and previous in captures:
                captures[previous + 1] = captures[previous]
            if not resident:
                session = previous + 1
        if captures and status.get("last_record"):
            archived = status.get("last_record_session")
            if archived in captures:
                frozen, source = captures.pop(archived)
                try:
                    self._archive_replay(status["last_record"], frozen, source)
                except Exception as error:
                    self.progress(f"战斗已归档，自动保存回放失败：{error}")
        if current == PlayerState.Failed or (current == "stopped" and not resident):
            raise host.failure(
                status.get("request_error") or "Player 在归档前停止",
                code="player.battle_failed",
                phase="battle",
            )
        if current == "stopped":
            return
        if not resident and not announced and current == PlayerState.Running:
            if pause:
                client = BattleSessionClient(pid)
                if not client.state().get("is_playing"):
                    endpoint.poll()
                    if time.monotonic() > deadline:
                        raise TimeoutError("等待原版战斗进入可操作状态超时")
                    continue
                client.pause()
            publish({"event": "ready", "pid": pid, "session": session})
            announced = True
        if (
            not resident
            and current == PlayerState.EnvironmentReady
            and status.get("last_record_session") == session
        ):
            publish(
                {
                    "event": "finished",
                    "pid": pid,
                    "session": session,
                    "record": status["last_record"],
                }
            )
            return
        if not resident and not announced and time.monotonic() > deadline:
            raise TimeoutError("等待本场战斗开始超时")
        if battle_deadline is not None and time.monotonic() > battle_deadline:
            raise TimeoutError("等待战斗归档超时")
        endpoint.poll(status)
