"""Coordinate task snapshots and Player submission without changing Player v1."""

from contextlib import ExitStack
import gzip
import json
from pathlib import Path
from uuid import uuid4

from arkrogue.core.wire_ids import BATTLE_INPUT_SCHEMA
from arkrogue.player.lua_runner import (
    load_lua_script,
    read_lua_report,
    first_divergence_frame,
)
from arkrogue.player.research_store import match_archive_pair
from arkrogue.player.runtime_config import RuntimeOptions, resolve_runtime_options
from arkrogue.player.sweep import encode_params
from arkrogue.player.tactical_facts import facts
from arkrogue.player.task_pool import task_pool, task_status
from arkrogue.tasks.store import encode, digest, write, open_task
from arkrogue.tasks.plan import make_plan
from arkrogue.tasks.search import evaluate, rank, instrument


def freeze(service, spec):
    if not isinstance(spec, dict):
        raise ValueError("任务规格必须是 JSON 对象")
    kind = "frozen" if spec.get("schema") == BATTLE_INPUT_SCHEMA else "spec"
    return service._frozen(dict(kind=kind, value=spec))


def scout(
    service,
    name,
    spec,
    pid,
    speed,
    interval,
    *,
    task_root,
    clock_mode=None,
    runtime_config=None,
    runtime_options=None,
):
    if pid is not None:
        raise ValueError("任务侦察自动分配实例，不能指定 --pid")
    if runtime_options is None:
        opts, resolved_speed = resolve_runtime_options(
            state=service.state,
            config_path=runtime_config,
            headless=True,
            speed_scale=speed,
            default_det_speed=16.0,
            clock_mode=clock_mode,
        )
    else:
        opts = runtime_options
        resolved_speed = 1.0 if speed is None else float(speed)
    with open_task(task_root, name, writing=True) as task:
        if task.rows(pending=True):
            raise RuntimeError("请先恢复未决场次")
        snapshot = freeze(service, spec)
        if (
            task.info.get("initial")
            and digest(encode(snapshot)) != task.info["initial"]
        ):
            raise ValueError("侦察输入与任务不符")
        with task_pool(
            service.state,
            task.owner_id,
            snapshot["roguelike"]["topic_id"],
            1,
            resolved_speed,
            records_directory=task.records,
            runtime_options=opts,
            runtime_config=runtime_config,
        ) as targets:
            report = service.scout(
                frozen=snapshot,
                pid=targets[0],
                speed_scale=resolved_speed,
                runtime_options=opts,
                sample_interval=interval,
                task_binding=targets.bindings[targets[0]],
            )
        task.info["scout"] = task.input(encode(report))
        with task.db:
            task.db.execute("update task set data=?", (encode(task.info),))
        return report


def environment(service, frozen, runtime_options=None):
    result = dict(
        player=digest(
            (service.paths.dependencies / "player" / "ArkRoguePlayer.exe").read_bytes()
        ),
        analysis=1,
        **{
            k: frozen[k]
            for k in ("material_version", "catalog_sha256", "source_manifest_sha256")
        },
    )
    if runtime_options is not None:
        result["runtime_options"] = runtime_options.to_dict()
        result["runtime_fingerprint"] = runtime_options.fingerprint()
    return result


def candidate(task, ref):
    if not ref:
        raise ValueError("请先提交完整策略或选择基准")
    group = task.require(ref)
    if (
        len({r["ref"] for r in group}) != 1
        or len({(r.get("script"), encode(r.get("params"))) for r in group}) != 1
    ):
        raise ValueError("请指定单个候选，例如 1.1")
    if not all(
        r.get("matched") and r.get("complete") and r.get("script") and r.get("frozen")
        for r in group
    ):
        raise ValueError("候选缺少完整且配置相符的证据")
    return group


def plan_for(task, s):
    return make_plan(
        s["plan"],
        base=s["params"],
        allow=task.info["allow"],
        seed=s["default_seed"],
        goal=s["goal"],
        allow_temp_loss=s["allow_temp_loss"],
        search=s["kind"] == "search",
        **s["options"],
    )


def setup(
    service,
    task,
    kind,
    *,
    base,
    script,
    params,
    plan,
    options,
    request,
    workers,
    speed,
    force,
    preview=False,
    trace=None,
    clock_mode=None,
    runtime_config=None,
    runtime_options=None,
):
    if request is not None:
        if not request.strip():
            raise ValueError("请求标识不能为空")
        prior = next((s for s in task.rounds() if s.get("request") == request), None)
        if prior:
            return prior
    if task.rows(pending=True) or any(s["status"] == "running" for s in task.rounds()):
        raise RuntimeError("存在未决提交，请先 recover")
    base = base or task.info.get("base")
    previous = candidate(task, base)[0] if base else {}
    if params is not None and previous:
        if not isinstance(params, dict):
            raise ValueError("起始参数必须是 JSON 对象")
        original = previous["params"]
        changed = {
            k
            for k in params.keys() | original.keys()
            if k not in params or k not in original or params[k] != original[k]
        }
        if changed - set(task.info["allow"]):
            raise ValueError("完整参数包含任务未允许调整的键")
    if not script and not previous:
        raise ValueError("首次试验请提供 --script 和起始参数")
    raw = script.read_bytes() if script else task.read(previous["script"], ".lua")
    if plan is not None and not isinstance(plan, dict):
        raise ValueError("搜索计划必须是 JSON 对象")
    if runtime_options is None:
        round_opts, resolved_speed = resolve_runtime_options(
            state=service.state,
            config_path=runtime_config,
            headless=True,
            speed_scale=speed,
            default_det_speed=16.0,
            clock_mode=clock_mode,
        )
    else:
        round_opts = runtime_options
        resolved_speed = 1.0 if speed is None else float(speed)
    spec = json.loads(task.read(task.info.get("initial") or task.info["spec"]))
    frozen = freeze(service, spec)
    env = environment(service, frozen, runtime_options=round_opts)
    if task.info.get("initial") and task.info["initial"] != digest(encode(frozen)):
        raise ValueError("当前环境编译的输入与任务锁定的输入不同")
    n = 1 + max((s["round"] for s in task.rounds()), default=0)
    s = dict(
        task=task.info["name"],
        round=n,
        kind=kind,
        status="running",
        request=request,
        base=base,
        base_params=previous.get("params", {}),
        params=params if params is not None else previous.get("params", {}),
        goal=task.info["goal"],
        allow_temp_loss=task.info["allow_temp_loss"],
        default_seed=frozen["roguelike"]["seed"],
        plan=plan,
        options=options,
        environment=env,
        runtime_options=round_opts.to_dict(),
        runtime_config=(
            str(Path(runtime_config).resolve()) if runtime_config is not None else None
        ),
        trace=trace,
        workers=workers,
        speed=resolved_speed,
        force=force,
        vary=(plan or {}).get("vary") or options.get("vary") or [],
        executed=0,
        reused=0,
        wins=0,
        qualified=0,
        incomplete=0,
        stop_reason="pending",
        report_ref=f"{task.info['name']}/{n}",
    )
    p = plan_for(task, s)
    if trace and p.cutoff is not None:
        raise ValueError("详细追踪需要完整执行，请加 --full 并移除截止帧")
    if kind == "search" and not p.dimensions:
        raise ValueError("搜索需要 --vary 或计划中的候选范围")
    actual = instrument(p, raw.decode("utf-8")).encode()
    if max(len(actual), len(raw)) > 256 * 1024:
        raise ValueError("Lua 脚本超过 256 KiB")
    s.update(
        seeds=p.seeds,
        budget=p.budget,
        size=p.size,
        cutoff=p.cutoff,
        require=p.require,
        order=p.order,
    )
    encode_params(s["params"])
    if preview:
        s["status"] = "preview"
        return s
    s.update(
        script=task.input(raw, ".lua"),
        actual=task.input(actual, ".lua"),
        snapshot=task.input(encode(frozen)),
    )
    if script:
        path = task.root / "strategies" / (s["script"] + ".lua")
        if not path.exists():
            write(path, raw)
    task.save_round(s)
    return execute(service, task, s)


def snapshot_for(task, s, seed):
    value = json.loads(task.read(s["snapshot"]))
    value["roguelike"]["seed"] = seed
    return task.input(encode(value))


def reserve(task, s, p, c, params):
    rows = []
    for seed in p.seeds:
        frozen = snapshot_for(task, s, seed)
        cache = digest(
            encode(
                [
                    task.info["id"],
                    frozen,
                    s["script"],
                    s["actual"],
                    params,
                    s["environment"],
                    s["speed"],
                    s["cutoff"],
                    *([s["trace"]] if s.get("trace") else []),
                ]
            )
        )
        hit = None if s["force"] else task.cached(cache)
        row = dict(
            ref=f"{s['round']}.{c}",
            seed=seed,
            attempt=1,
            run_id=uuid4().hex,
            params=params,
            script=s["script"],
            actual=s["actual"],
            frozen=frozen,
            environment=s["environment"],
            trace=s.get("trace"),
            speed=s["speed"],
            status="reserved",
            cache=cache,
            reused=False,
        )
        if (
            hit
            and (hit.get("normal") or hit.get("stop_type") == "system")
            and evaluate(p, hit) is not None
            and (
                not p.order
                or all(hit.get(rule["metric"]) is not None for rule in p.order)
            )
        ):
            hit.pop("rank", None)
            row = {
                **hit,
                **row,
                "reused": True,
                "source": hit["run_id"],
                "source_ref": hit["ref"],
                "status": "reused",
                "qualified": evaluate(p, hit),
            }
        rows.append(row)
    return rows


def payload(task, row):
    task.read(row["actual"], ".lua")
    return (
        json.loads(task.read(row["frozen"])),
        dict(
            **load_lua_script(task.path(row["actual"], ".lua")),
            **({"trace": row["trace"]} if row.get("trace") else {}),
            params_json=encode_params(row["params"]),
            params_sha256=digest(encode(row["params"])),
            experiment_id=row["run_id"],
        ),
    )


def paired(task, row, path, *, archive=None, raw=None):
    if (
        path.parent != task.records
        or path.is_symlink()
        or path.with_suffix(".lua.json").is_symlink()
    ):
        raise ValueError("原始战报不在当前任务目录内")
    snapshot, script = payload(task, row)
    ok, reason, archive, raw = match_archive_pair(
        path,
        path.with_suffix(".lua.json"),
        expected_frozen=snapshot,
        expected_pid=row.get("pid"),
        expected_session=row.get("session"),
        expected_experiment_id=row["run_id"],
        expected_script_sha256=row["actual"],
        expected_params_sha256=script["params_sha256"],
        archive=archive,
        report=raw,
    )
    if not ok:
        raise ValueError(f"场次 {row['ref']} 归档配对失败，{reason}")
    if any(item.get("experiment_id") != row["run_id"] for item in (archive, raw)):
        raise ValueError(f"场次 {row['ref']} 试验标识不符")
    if raw.get("params_sha256") != script["params_sha256"]:
        raise ValueError(f"场次 {row['ref']} 参数摘要不符")
    # Lua reports the script's termination reason separately from the battle outcome.
    outcome = archive.get("outcome")
    if raw.get("aborted") and outcome == "user_ended":
        outcome = "aborted"
    elif raw.get("script_error"):
        outcome = "script_error"
    if raw.get("outcome") != outcome:
        raise ValueError(f"场次 {row['ref']} 战报结果与归档不符")
    return archive, raw


def cleanup(task, row, *, verified_bundle=None):
    if not row.get("temporary"):
        return
    records = task.records
    path = records / row["temporary"]
    if (
        records.resolve() != records
        or path.resolve().parent != records.resolve()
        or not path.name.startswith("player-")
    ):
        return
    if verified_bundle is not None:
        for file, key in ((path.with_suffix(".lua.json"), "report"), (path, "archive")):
            if (
                file.is_file()
                and not file.is_symlink()
                and verified_bundle[key].get("experiment_id") == row["run_id"]
            ):
                file.unlink()
    else:
        bundle = task.bundle(row)
        for file, key in ((path.with_suffix(".lua.json"), "report"), (path, "archive")):
            if (
                file.is_file()
                and not file.is_symlink()
                and json.loads(file.read_bytes()) == bundle[key]
                and bundle[key].get("experiment_id") == row["run_id"]
            ):
                file.unlink()
    if not path.exists() and not path.with_suffix(".lua.json").exists():
        row.pop("temporary")
        task.save(row)


def complete(task, s, row, path, report, *, finished=None):
    raw_archive = finished.get("_archive") if isinstance(finished, dict) else None
    raw_report = finished.get("_raw_report") if isinstance(finished, dict) else None
    precompressed = (
        finished.get("_precompressed") if isinstance(finished, dict) else None
    )
    archive, raw = paired(task, row, path, archive=raw_archive, raw=raw_report)
    row.update(facts(dict(report, config_match=True)))
    row.update(
        status="finished", temporary=path.name, pid=raw["pid"], session=raw["session"]
    )
    if row.get("aborted") and (row["script"] == row["actual"] or s["kind"] == "verify"):
        row["stop_type"] = "strategy"
    elif row.get("aborted"):
        row["stop_type"] = (
            "system"
            if row["aborted"].get("reason", "").startswith("arkr:")
            else "strategy"
        )
    if s["kind"] == "verify" and row["seed"] == s["default_seed"] and not s["jitter"]:
        original = task.bundle(task.require(s["parent"])[0])["report"]
        row["divergence"] = first_divergence_frame(
            original["executed_axis"], raw["executed_axis"], original, raw
        )
    row["qualified"] = evaluate(plan_for(task, s), row)
    row["task_met"] = evaluate(
        make_plan(
            None,
            base={},
            allow=[],
            seed=row["seed"],
            goal=s["goal"],
            allow_temp_loss=s["allow_temp_loss"],
        ),
        row,
    )
    row.pop("error", None)
    bundle = dict(archive=archive, report=raw)
    task.archive(row, bundle, precompressed=precompressed)
    cleanup(task, row, verified_bundle=bundle)


def submit(service, task, s, rows, *, shared_targets=None):
    if not rows:
        return
    jobs = [payload(task, row) for row in rows]
    by_id = {row["run_id"]: row for row in rows}

    def prepare(i, current, script):
        rows[i]["status"] = "pending"
        task.save(rows[i])
        return script

    def started(script, pid, session):
        row = by_id[script["experiment_id"]]
        row.update(status="submitted", pid=pid, session=session)
        if targets:
            row["launch_id"] = targets.bindings[pid]["launch_id"]
        task.save(row)

    def postprocess(i, current, finished, report):
        raw_archive = finished.get("_archive") if isinstance(finished, dict) else None
        raw_report = finished.get("_raw_report") if isinstance(finished, dict) else None
        if raw_archive is not None and raw_report is not None:
            raw_bytes = encode(dict(archive=raw_archive, report=raw_report))
            compressed = gzip.compress(raw_bytes, compresslevel=5, mtime=0)
            finished["_precompressed"] = (compressed, digest(compressed))

    def collect(i, current, finished, report):
        complete(
            task, s, rows[i], Path(report["_archive_path"]), report, finished=finished
        )

    def failed(i, current, error):
        rows[i]["error"] = error["error"]
        task.save(rows[i])

    topic = jobs[0][0]["roguelike"]["topic_id"]
    round_opts = (
        RuntimeOptions.from_dict(s["runtime_options"])
        if s.get("runtime_options")
        else None
    )
    if s.get("standard"):
        targets = None
        standard_opts = round_opts or RuntimeOptions(
            clock_mode="client",
            unlock_fps=False,
            skip_audio_middleware=False,
            spine_skip="none",
            fast_gc=False,
            manual_tick=False,
        )
        for i, (current, script) in enumerate(jobs):
            prepare(i, current, script)
            report = service.run_lua(
                script["path"],
                frozen=current,
                headless=False,
                records_directory=task.records,
                speed_scale=1.0,
                runtime_options=standard_opts,
                params=rows[i]["params"],
                experiment_id=rows[i]["run_id"],
                on_started=lambda a: started(script, a["pid"], a["session"]),
            )
            collect(i, current, None, report)
    elif shared_targets is not None:
        targets = shared_targets
        service.run_lua_batch(
            jobs,
            collect,
            pids=targets,
            workers=len(targets),
            speed_scale=s["speed"],
            runtime_options=round_opts,
            prepare=prepare,
            on_started=started,
            on_error=failed,
            postprocess=postprocess,
        )
    else:
        with task_pool(
            service.state,
            task.owner_id,
            topic,
            min(len(rows), s["workers"]),
            s["speed"],
            records_directory=task.records,
            runtime_options=round_opts,
            runtime_config=s.get("runtime_config"),
        ) as targets:
            service.run_lua_batch(
                jobs,
                collect,
                pids=targets,
                workers=len(targets),
                speed_scale=s["speed"],
                runtime_options=round_opts,
                prepare=prepare,
                on_started=started,
                on_error=failed,
                postprocess=postprocess,
            )
    if any(row["status"] != "finished" for row in rows):
        raise RuntimeError("部分场次待核实，请使用 recover")


def execute(service, task, s, *, offline=False):
    try:
        return _execute(service, task, s, offline)
    except (RuntimeError, OSError, ValueError, KeyboardInterrupt) as error:
        if s["status"] == "running":
            s.update(
                stop_reason="interrupted"
                if isinstance(error, KeyboardInterrupt)
                else "error",
                error=str(error),
            )
            task.save_round(s)
            task.refresh()
        if isinstance(error, KeyboardInterrupt):
            raise
        pending = ", ".join(
            f"{r['ref']}@{r['seed']}" for r in task.rows(s["round"], pending=True)
        )
        raise RuntimeError(
            f"第 {s['round']} 轮执行或归档失败，{error}。待恢复 {pending or '请核对轮次记录'}，使用 arkr recover {s['task']}"
        ) from error


def _execute(service, task, s, offline):
    p = plan_for(task, s)
    n = s["round"]
    existing = task.rows(n)
    if any(r["status"] in ("pending", "submitted") for r in existing):
        raise RuntimeError("提交状态未知，不能重复执行")
    round_opts = (
        RuntimeOptions.from_dict(s["runtime_options"])
        if s.get("runtime_options")
        else None
    )
    if not offline and (
        environment(
            service,
            freeze(service, json.loads(task.read(s["snapshot"]))),
            runtime_options=round_opts,
        )
        != s["environment"]
    ):
        raise ValueError("执行环境已变化，不能继续原轮次")
    if s["kind"] == "verify":
        if not existing or (
            offline and any(r["status"] == "reserved" for r in existing)
        ):
            return s
        submit(service, task, s, [r for r in existing if r["status"] == "reserved"])
        return finish(task, s, "verification_complete")
    batches = p.batches()
    used = c = 0
    with ExitStack() as pool_stack:
        shared_targets = None
        try:
            batch = next(batches)
            while True:
                groups = []
                limited = False
                for params in batch:
                    c += 1
                    group = [r for r in existing if r["ref"] == f"{n}.{c}"]
                    if group and (
                        len(group) != len(p.seeds)
                        or any(r["params"] != params for r in group)
                    ):
                        raise RuntimeError("恢复候选与原计划不一致")
                    if offline and (
                        not group or any(r["status"] == "reserved" for r in group)
                    ):
                        return s
                    rows = group or reserve(task, s, p, c, params)
                    cost = sum(not r["reused"] for r in rows)
                    if used + cost > p.budget:
                        limited = True
                        break
                    used += cost
                    if not group:
                        task.save_group(rows)
                    groups.append(rows)
                pending_rows = [
                    r for g in groups for r in g if r["status"] == "reserved"
                ]
                if pending_rows and not s.get("standard") and shared_targets is None:
                    topic = json.loads(task.read(pending_rows[0]["frozen"]))[
                        "roguelike"
                    ]["topic_id"]
                    shared_targets = pool_stack.enter_context(
                        task_pool(
                            service.state,
                            task.owner_id,
                            topic,
                            min(
                                max(
                                    len(pending_rows),
                                    p.budget - used + len(pending_rows),
                                ),
                                s["workers"],
                            ),
                            s["speed"],
                            records_directory=task.records,
                            runtime_options=round_opts,
                            runtime_config=s.get("runtime_config"),
                        )
                    )
                submit(
                    service,
                    task,
                    s,
                    pending_rows,
                    shared_targets=shared_targets,
                )
                if limited:
                    return finish(task, s, "budget_exhausted")
                batch = batches.send(groups)
        except StopIteration as end:
            return finish(task, s, end.value or "candidates_exhausted")


def finish(task, s, reason):
    from arkrogue.tasks.presentation import report_text

    rows = task.rows(s["round"])
    groups = {}
    for row in rows:
        groups.setdefault(row["ref"], []).append(row)
    p = plan_for(task, s)
    ranked = [
        (key, group) for group in groups.values() if (key := rank(p, group)) is not None
    ]
    ranked_rows = []
    for i, (_, group) in enumerate(sorted(ranked, key=lambda item: item[0]), 1):
        for row in group:
            row["rank"] = i
            ranked_rows.append(row)
    if ranked_rows:
        task.save_group(ranked_rows)
    s.update(
        executed=sum(not r["reused"] for r in rows),
        reused=sum(r["reused"] for r in rows),
        wins=sum(r.get("win") is True for r in rows),
        qualified=sum(r.get("qualified") is True for r in rows),
        incomplete=sum(not r.get("complete") for r in rows),
        status="finished",
        stop_reason=reason,
        aborted=sum(bool(r.get("aborted")) for r in rows),
        groups_passed=sum(
            len(g) == len(p.seeds) and all(r.get("qualified") for r in g)
            for g in groups.values()
        ),
    )
    if s["kind"] == "verify":
        passed = [
            r
            for r in rows
            if r["complete"]
            and r["win"]
            and r["errors"] == 0
            and not r.get("assertions")
            and r.get("divergence") is None
        ]
        s.update(
            attempts=len(rows),
            normal=sum(bool(r["normal"]) for r in rows),
            divergences=sum(r.get("divergence") is not None for r in rows),
            errors=sum(r["errors"] for r in rows)
            if all(r["errors"] is not None for r in rows)
            else None,
            passed=len(passed),
            pass_rate=len(passed) / len(rows),
            task_rate=s["qualified"] / len(rows),
            zero_loss=sum(bool(r["strict_zero_loss"]) for r in rows),
            failed=[r["run_id"] for r in rows if r not in passed],
        )
    s.pop("error", None)
    task.save_round(s)
    write(task.root / "latest.md", (report_text(s, rows) + "\n").encode())
    task.refresh()
    return s


def recover(service, task, resume):
    records = task.records
    for row in task.rows():
        if row.get("temporary"):
            cleanup(task, row)
        if row["status"] not in ("submitted", "pending"):
            continue
        s = task.round(int(row["ref"].split(".")[0]))
        paths = []
        if row.get("launch_id"):
            try:
                status = task_status(
                    service.state, task.owner_id, row["pid"], row["launch_id"]
                )
                if status.get("active_session") == row["session"]:
                    continue
            except (ValueError, OSError, RuntimeError):
                pass
        for path in records.glob(
            f"player-{row.get('pid', '*')}-*-{row.get('session', '*')}.json"
        ):
            try:
                if json.loads(path.read_bytes()).get("experiment_id") == row["run_id"]:
                    paired(task, row, path)
                    paths.append(path)
            except (ValueError, OSError):
                continue
        if len(paths) == 1:
            path = paths[0]
            archive = json.loads(path.read_bytes())
            snapshot, script = payload(task, row)
            report = read_lua_report(
                dict(record=str(path), pid=archive["pid"], session=archive["session"]),
                snapshot,
                script,
                experiment_id=row["run_id"],
                params_sha256=script["params_sha256"],
            )
            complete(task, s, row, path, report)
        else:
            row["error"] = "未找到唯一匹配归档"
            task.save(row)
    for s in task.rounds():
        if s["status"] == "running" and not any(
            r["status"] in ("pending", "submitted") for r in task.rows(s["round"])
        ):
            execute(service, task, s, offline=not resume)
    rounds = task.rounds()
    if rounds and rounds[-1]["status"] == "finished":
        from arkrogue.tasks.presentation import report_text

        last = rounds[-1]
        write(
            task.root / "latest.md",
            (report_text(last, task.rows(last["round"])) + "\n").encode(),
        )
    task.refresh()
    return task.resume()
