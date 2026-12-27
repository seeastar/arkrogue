"""Independent verification and portable evidence for an explicitly selected tactic."""

import json
from pathlib import Path
import random
from uuid import uuid4

from arkrogue.player.lua_runner import (
    compile_replay_lua,
    format_human_guide,
    jitter_executed_axis,
    wrap_script_with_jitter,
)
from arkrogue.player.runtime_config import (
    RuntimeOptions,
    default_runtime_options,
    resolve_runtime_options,
)
from arkrogue.tasks.store import digest, encode, write
from arkrogue.task_execution import (
    candidate,
    execute,
    freeze,
    environment,
    plan_for,
    setup,
)


def baseline(task, ref):
    group = candidate(task, ref or task.info.get("base"))
    spec = json.loads(task.read(task.info["spec"]))
    seed = spec.get("seed", spec.get("roguelike", {}).get("seed"))
    if seed is None and task.info.get("initial"):
        seed = json.loads(task.read(task.info["initial"]))["roguelike"]["seed"]
    row = next((r for r in group if r["seed"] == seed), None)
    if not row or row.get("mode") or not row.get("normal") or not row["win"]:
        raise ValueError("需要原任务种子下正常通关的完整候选")
    report = task.bundle(row)["report"]
    if (
        not isinstance(report.get("executed_axis"), list)
        or report.get("script_sha256") != row["script"]
        or report.get("params_sha256") != digest(encode(row["params"]))
    ):
        raise ValueError("缺少原始执行轴，或脚本与参数身份不符，请先完整重跑")
    return row, report


def verify(service, task, args):
    if task.rows(pending=True) or any(s["status"] == "running" for s in task.rounds()):
        raise RuntimeError("请先恢复未决场次")
    jitter = args.jitter_frames
    if (
        jitter < 0
        or args.samples < 1
        or (args.standard_render and (jitter or args.seeds))
    ):
        raise ValueError("标准渲染须单独执行，微扰帧数非负、样本数为正")
    ref = args.ref or task.info.get("base")
    group = candidate(task, ref)
    clock_mode = getattr(args, "clock_mode", None)
    runtime_config = getattr(args, "runtime_config", None)
    if args.standard_render:
        if clock_mode == "deterministic":
            raise ValueError(
                "标准渲染固定使用 client 时钟，不能与 --deterministic 同用"
            )
        if args.speed_scale is not None and float(args.speed_scale) != 1.0:
            raise ValueError("标准渲染固定使用 1 倍速")
        verify_opts = RuntimeOptions(
            clock_mode="client",
            unlock_fps=False,
            skip_audio_middleware=False,
            spine_skip="none",
            fast_gc=False,
            manual_tick=False,
        )
        verify_speed = 1.0
    else:
        verify_opts, verify_speed = resolve_runtime_options(
            state=service.state,
            config_path=runtime_config,
            headless=True,
            speed_scale=args.speed_scale,
            default_det_speed=16.0,
            clock_mode=clock_mode,
        )
    if any(
        r.get("stop_type") == "system" or r.get("actual", r["script"]) != r["script"]
        for r in group
    ):
        rerun_opts = (
            default_runtime_options(clock_mode="client", headless=True)
            if args.standard_render
            else verify_opts
        )
        full = setup(
            service,
            task,
            "try",
            base=ref,
            script=None,
            params=None,
            plan=None,
            options={"full": True},
            request=None,
            workers=1,
            speed=1.0 if args.standard_render else verify_speed,
            runtime_options=rerun_opts,
            runtime_config=None if args.standard_render else runtime_config,
            force=True,
        )
        ref = f"{full['round']}.1"
    row, report = baseline(task, ref)
    frozen = freeze(service, json.loads(task.read(row["frozen"])))
    env = environment(service, frozen, runtime_options=verify_opts)
    if (row.get("environment") or {}).get("player", env["player"]) != env["player"]:
        raise ValueError("Player 版本变化，请先完整重跑")
    script = task.read(row["script"], ".lua")
    n = task.rounds()[-1]["round"] + 1
    params = row["params"] if args.mode == "script" else {}
    s = dict(
        task=task.info["name"],
        round=n,
        kind="verify",
        status="running",
        base=row["ref"],
        parent=row.get("source") or row["run_id"],
        base_params=row["params"],
        params=params,
        goal=task.info["goal"],
        allow_temp_loss=task.info["allow_temp_loss"],
        default_seed=row["seed"],
        plan=None,
        options={"seeds": args.seeds, "full": True},
        environment=env,
        runtime_options=verify_opts.to_dict(),
        runtime_config=(
            str(Path(runtime_config).resolve()) if runtime_config is not None else None
        ),
        workers=args.workers,
        speed=verify_speed,
        standard=args.standard_render,
        mode=args.mode,
        jitter=jitter,
        snapshot=row["frozen"],
        report_ref=f"{task.info['name']}/{n}",
        executed=0,
        reused=0,
        wins=0,
        qualified=0,
        incomplete=0,
    )
    plan = plan_for(task, s)
    samples = args.samples if jitter else 1
    s.update(seeds=plan.seeds, budget=len(plan.seeds) * samples, size=1)
    runs = []
    for seed in plan.seeds:
        current = {**frozen, "roguelike": {**frozen["roguelike"], "seed": seed}}
        rng = random.Random(seed)
        for attempt in range(1, samples + 1):
            if args.mode == "script":
                actual = (
                    wrap_script_with_jitter(
                        script.decode("utf-8-sig"),
                        jitter_frames=jitter,
                        rng_seed=seed + attempt,
                    ).encode()
                    if jitter
                    else script
                )
            else:
                axis = report["executed_axis"]
                if jitter:
                    axis = jitter_executed_axis(axis, jitter_frames=jitter, rng=rng)
                actual = compile_replay_lua(axis, retry_frames=2 * jitter).encode()
            runs.append(
                dict(
                    ref=f"{n}.1",
                    seed=seed,
                    attempt=attempt,
                    run_id=uuid4().hex,
                    params=params,
                    script=row["script"],
                    actual=task.input(actual, ".lua"),
                    frozen=task.input(encode(current)),
                    environment=env,
                    status="reserved",
                    reused=False,
                    protected="verify",
                    mode=args.mode,
                    speed=s["speed"],
                    parent=s["parent"],
                )
            )
    task.save_round(s, runs)
    task.protect(row, "verification_source")
    return execute(service, task, s)


def export(task, ref, out):
    row, report = baseline(task, ref)
    uid = row.get("source") or row["run_id"]
    rounds = [
        s for s in task.rounds() if s.get("parent") == uid and s["kind"] == "verify"
    ]
    if not rounds or not any(s["status"] == "finished" for s in rounds):
        raise ValueError("此候选尚未复验，请先运行 verify")
    files = {
        "plan.lua": task.read(row["script"], ".lua"),
        "params.json": encode(row["params"]),
        "frozen.json": task.read(row["frozen"]),
        "spec.json": task.read(task.info["spec"]),
    }
    lines = [
        "# "
        + (
            "复验存在未通过或未完成的样本"
            if any(s.get("failed") or s["status"] != "finished" for s in rounds)
            else "复验记录与操作步骤"
        ),
        "",
        format_human_guide(report),
        "",
        "## 复验记录",
        f"候选 {row['ref']}，场次 {uid}，任务目标 {task.info['goal']}。",
    ]
    evidence = []
    for s in rounds:
        rows = task.rows(s["round"])
        evidence.extend(rows)
        for attempt in rows:
            if attempt.get("actual") and attempt["actual"] != row["script"]:
                key = attempt["actual"]
                files[f"scripts/{key}.lua"] = task.read(key, ".lua")
        lines.append(
            f"- 第 {s['round']} 轮 {s['mode']}，{'标准渲染' if s['standard'] else '无头'}，微扰 {s['jitter']} 帧，尝试 {len(rows)} 场，通过 {s.get('passed', '待核实')} 场，任务达标 {s.get('qualified', 0)} 场。未通过 {s.get('failed', [])}"
        )
        for attempt in rows:
            if attempt.get("divergence") is not None:
                lines.append(
                    f"  - {attempt['ref']} 第 {attempt['attempt']} 次尝试从第 {attempt['divergence']} 帧起与基准不同。"
                )
    for label, test in (
        ("标准渲染", lambda s: s["standard"]),
        ("脚本微扰", lambda s: s["mode"] == "script" and s["jitter"]),
        ("回放微扰", lambda s: s["mode"] == "replay" and s["jitter"]),
    ):
        if not any(test(s) and s["status"] == "finished" for s in rounds):
            lines.append(f"- {label}未完成")
    files["guide.md"] = ("\n".join(lines) + "\n").encode()
    files["verification.json"] = encode(
        dict(schema="arkrogue-delivery-v1", baseline=row, rounds=rounds, runs=evidence)
    )
    out.mkdir(parents=True, exist_ok=False)
    for name, raw in files.items():
        write(out / name, raw)
    for r in [row, *evidence]:
        if r["detail"] == "available":
            task.bundle(r)
            path = task.report_path(r.get("source") or r["run_id"])
            write(out / "reports" / path.name, path.read_bytes())
    return dict(out=str(out), ref=row["ref"], attempts=len(evidence))
