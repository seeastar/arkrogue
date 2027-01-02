"""Coordinate scouting, Lua batches and axis playback."""

from pathlib import Path

from .validation import _battle_request


def scout(
    self,
    spec=None,
    *,
    frozen=None,
    pid=None,
    speed_scale=None,
    clock_mode=None,
    client_clock=None,
    runtime_config=None,
    runtime_options=None,
    sample_interval=15,
    task_binding=None,
):
    from arkrogue.player.scout import read_report, wait_for_record

    if type(sample_interval) is not int or not 1 <= sample_interval < 2**31:
        raise ValueError("采样间隔必须是正整数且小于 2^31")
    snapshot = self._frozen(_battle_request(spec, frozen))
    request = dict(kind="frozen", value=snapshot, scout_interval=sample_interval)
    if pid is None:
        opts, resolved_speed = self._resolve_runtime(
            headless=True,
            speed_scale=speed_scale,
            default_det_speed=16.0,
            clock_mode=clock_mode,
            client_clock=client_clock,
            runtime_config=runtime_config,
            runtime_options=runtime_options,
        )
        events = []
        self._run(
            request,
            resident=False,
            headless=True,
            speed_scale=resolved_speed,
            client_clock=opts.client_clock,
            runtime_options=opts,
            publish=events.append,
            battle_timeout=600,
        )
        finished = events[-1]
    else:
        options = {"task_binding": task_binding} if task_binding else {}
        status = self.session(pid=pid, **options)
        if not status.get("headless"):
            raise ValueError("空过侦察需要无头常驻 Player")
        if speed_scale is not None and speed_scale != status["speed_scale"]:
            raise ValueError("指定倍率与常驻 Player 启动倍率不一致")
        if any(
            v is not None
            for v in (clock_mode, client_clock, runtime_config, runtime_options)
        ):
            opts, _ = self._resolve_runtime(
                headless=True,
                speed_scale=speed_scale
                if speed_scale is not None
                else (
                    status["speed_scale"]
                    if clock_mode == "deterministic" or client_clock is False
                    else None
                ),
                default_det_speed=16.0,
                clock_mode=clock_mode,
                client_clock=client_clock,
                runtime_config=runtime_config,
                runtime_options=runtime_options,
            )
            if bool(status.get("client_clock", False)) != opts.client_clock:
                raise ValueError("常驻 Player 的时钟模式与当前请求不一致")
            if (
                status.get("runtime_fingerprint") is not None
                and status["runtime_fingerprint"] != opts.fingerprint()
            ):
                raise ValueError("常驻 Player 的运行优化配置与当前请求不一致")
        accepted = self.session("start", pid=pid, **request, **options)
        finished = wait_for_record(
            lambda: self.session(pid=pid, **options), pid, accepted["session"]
        )
    return read_report(finished, snapshot, sample_interval)


def run_lua(
    self,
    script_path,
    *,
    spec=None,
    frozen=None,
    pid=None,
    headless=True,
    speed_scale=None,
    clock_mode=None,
    client_clock=None,
    runtime_config=None,
    runtime_options=None,
    max_instructions=200000,
    params=None,
    trace=None,
    experiment_id=None,
    params_sha256=None,
    on_started=None,
    records_directory=None,
):
    from arkrogue.player.lua_runner import load_lua_script, read_lua_report
    from arkrogue.player.run_recovery import canonical_params_sha256
    from arkrogue.player.scout import wait_for_record
    from arkrogue.player.sweep import encode_params

    script = load_lua_script(script_path)
    if params is not None and params_sha256 is None:
        params_sha256 = canonical_params_sha256(params)
    script_payload = {
        **script,
        "max_instructions_per_tick": int(max_instructions),
    }
    if trace:
        script_payload["trace"] = trace
    if params is not None:
        script_payload["params_json"] = encode_params(params)
    if experiment_id is not None:
        script_payload["experiment_id"] = experiment_id
    if params_sha256 is not None:
        script_payload["params_sha256"] = params_sha256
    snapshot = self._frozen(_battle_request(spec, frozen))
    request = dict(kind="frozen", value=snapshot, lua_script=script_payload)
    records_dir = records_directory or self.state / "records"
    if pid is None:
        opts, resolved_speed = self._resolve_runtime(
            headless=headless,
            speed_scale=speed_scale,
            default_det_speed=16.0,
            clock_mode=clock_mode,
            client_clock=client_clock,
            runtime_config=runtime_config,
            runtime_options=runtime_options,
        )
        events = []
        bound = {}

        def _bound(accepted):
            bound.update(accepted)
            if on_started is not None:
                on_started(accepted)

        try:
            self._run(
                request,
                resident=False,
                headless=headless,
                speed_scale=resolved_speed,
                client_clock=opts.client_clock,
                runtime_options=opts,
                publish=events.append,
                battle_timeout=600,
                on_started=_bound,
                records_directory=records_directory,
            )
        except BaseException:
            if bound.get("pid") and bound.get("session"):
                from arkrogue.player.run_recovery import recover_bound_run

                recovered = recover_bound_run(
                    records_dir,
                    pid=bound["pid"],
                    session=bound["session"],
                    experiment_id=experiment_id,
                    expected_script_sha256=script["sha256"],
                    expected_frozen=snapshot,
                    expected_params_sha256=params_sha256,
                )
                if recovered is not None:
                    report = read_lua_report(
                        recovered,
                        snapshot,
                        script,
                        experiment_id=experiment_id,
                        params_sha256=params_sha256,
                    )
                    if params is not None:
                        report["params"] = params
                    report["_archive_path"] = recovered["record"]
                    report["_report_path"] = recovered["report_path"]
                    return report
            raise
        finished = events[-1]
    else:
        status = self.session(pid=pid)
        effective_headless = bool(status.get("headless", headless))
        effective_speed = (
            speed_scale
            if speed_scale is not None
            else (
                status.get("speed_scale")
                if (
                    clock_mode == "deterministic"
                    or client_clock is False
                    or (
                        runtime_options is not None and not runtime_options.client_clock
                    )
                )
                else None
            )
        )
        opts, _ = self._resolve_runtime(
            headless=effective_headless,
            speed_scale=effective_speed,
            default_det_speed=16.0,
            clock_mode=clock_mode,
            client_clock=client_clock,
            runtime_config=runtime_config,
            runtime_options=runtime_options,
        )
        if bool(status.get("client_clock", False)) != opts.client_clock:
            raise ValueError("常驻 Player 的时钟模式与当前请求不一致")
        if (
            status.get("runtime_fingerprint") is not None
            and status["runtime_fingerprint"] != opts.fingerprint()
        ):
            raise ValueError("常驻 Player 的运行优化配置与当前请求不一致")
        accepted = self.session("start", pid=pid, **request)
        if on_started is not None:
            on_started(accepted)
        finished = wait_for_record(
            lambda: self.session(pid=pid),
            pid,
            accepted["session"],
            records_dir=records_dir,
            experiment_id=experiment_id,
            expected_script_sha256=script["sha256"],
            expected_frozen=snapshot,
            expected_params_sha256=params_sha256,
        )
    report = read_lua_report(
        finished,
        snapshot,
        script,
        experiment_id=experiment_id,
        params_sha256=params_sha256,
    )
    if params is not None:
        report["params"] = params
    report["_archive_path"] = str(Path(finished["record"]).resolve())
    report["_report_path"] = str(
        Path(finished["record"]).with_suffix(".lua.json").resolve()
    )
    return report


def sweep_lua(
    self,
    script_path=None,
    spec=None,
    grid=None,
    *,
    pid=None,
    speed_scale=None,
    clock_mode=None,
    client_clock=None,
    runtime_config=None,
    runtime_options=None,
    workers=1,
    pids=None,
    use_residents=False,
    on_error=None,
    on_result=None,
    prepare=None,
    on_started=None,
):
    from arkrogue.player.lua_runner import load_lua_script
    from arkrogue.player.sweep import (
        encode_params,
        grid_cases,
        aggregate_seed_runs,
        candidate_key,
        rank_key,
        ranking_metrics,
        annotate_neighbors,
    )
    from arkrogue.player.run_recovery import canonical_params_sha256

    scripts = {}
    selections = []
    jobs = []
    for candidate, selected, params, path, label in grid_cases(
        spec, grid, default_script=script_path
    ):
        if path not in scripts:
            scripts[path] = load_lua_script(path)
        script = scripts[path]
        frozen = self._frozen(dict(kind="spec", value=candidate))
        selections.append((selected, params, script["path"], label))
        jobs.append(
            (
                frozen,
                {
                    **script,
                    "params_json": encode_params(params),
                    "params_sha256": canonical_params_sha256(params),
                },
            )
        )
    rows = []

    def selection(index, frozen):
        selected, params, path, label = selections[index]
        return dict(
            case=index + 1,
            seed=frozen["roguelike"]["seed"],
            candidate_key=candidate_key(
                selected,
                params,
                script_id=path if len(scripts) > 1 else None,
                label=label,
            ),
            script=path,
            label=label,
            params=params,
            operator_overrides=selected,
        )

    def failed(index, frozen, error):
        if on_error:
            on_error(index, frozen, error)
        rows.append(
            dict(
                **selection(index, frozen),
                **error,
                config_match=False,
                progress={"outcome": "error"},
            )
        )

    def collect(index, frozen, finished, report):
        fields = selection(index, frozen)
        params = fields["params"]
        report["params"] = params
        row = dict(
            **fields,
            **ranking_metrics(report),
            config_match=report.get("params_sha256") == canonical_params_sha256(params),
            progress=report["progress"],
            pid=report["pid"],
            session=report["session"],
            report=str(Path(finished["record"]).with_suffix(".lua.json")),
        )
        if on_result:
            on_result(row, frozen, report)
        rows.append(row)

    self.run_lua_batch(
        jobs,
        collect,
        pid=pid,
        speed_scale=speed_scale,
        clock_mode=clock_mode,
        client_clock=client_clock,
        runtime_config=runtime_config,
        runtime_options=runtime_options,
        prepare=prepare,
        on_started=on_started,
        workers=workers,
        pids=pids,
        use_residents=use_residents,
        on_error=failed,
    )
    rows.sort(key=lambda r: r["case"])
    annotate_neighbors(rows)
    if len(grid.get("seeds", [])) > 1:
        rows = aggregate_seed_runs(rows)
    return sorted(rows, key=rank_key)


def run_lua_batch(
    self,
    jobs,
    collect,
    *,
    workers=1,
    pid=None,
    pids=None,
    use_residents=False,
    speed_scale=None,
    clock_mode=None,
    client_clock=None,
    runtime_config=None,
    runtime_options=None,
    prepare=None,
    on_started=None,
    on_error=None,
    postprocess=None,
):
    from arkrogue.player.pool import run_lua_pool

    opts, resolved_speed = self._resolve_runtime(
        headless=True,
        speed_scale=speed_scale,
        default_det_speed=16.0,
        clock_mode=clock_mode,
        client_clock=client_clock,
        runtime_config=runtime_config,
        runtime_options=runtime_options,
    )
    return run_lua_pool(
        self,
        jobs,
        collect,
        workers=workers,
        pid=pid,
        pids=pids,
        use_residents=use_residents,
        speed_scale=resolved_speed,
        runtime_options=opts,
        prepare=prepare,
        on_started=on_started,
        on_error=on_error,
        postprocess=postprocess,
    )


def replay_axis(self, frozen, context, *, publish, timeout):
    self._run(
        _battle_request(None, frozen),
        publish=publish,
        resident=False,
        axis=context,
        battle_timeout=timeout,
        control=False,
    )
