"""CLI subcommands for executing and verifying native Lua battle scripts."""

import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory

from arkrogue.core.files import atomic_json
from arkrogue.core.wire_ids import BATTLE_INPUT_SCHEMA
from arkrogue.player.lua_runner import (
    analyze_lua_report,
    compile_replay_lua,
    first_divergence_frame,
    format_human_guide,
    jitter_executed_axis,
    summarize_verification,
)


def _speed_scale(value):
    scale = float(value)
    if not 1 <= scale <= 32:
        raise ValueError("倍率须在 1 到 32 之间")
    return scale


def add_lua_commands(commands):
    lua = commands.add_parser("lua", help="运行与复验 Native 内嵌 Lua 5.4 战术脚本")
    sub = lua.add_subparsers(dest="lua_action", required=True, metavar="动作")

    run = sub.add_parser("run", help="执行 Lua 战术脚本并导出战报与可读作业")
    run.add_argument("script", type=Path, help="Lua 战术脚本路径（.lua）")
    inputs = run.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--spec", type=Path, help="arkrogue-spec-v1 单场规格 JSON")
    inputs.add_argument(
        "--frozen", type=Path, help="已冻结的 arkrogue-battle-input-v1 JSON"
    )
    run.add_argument("--pid", type=int, help="复用指定的常驻 Player PID")
    run.add_argument("--headless", action="store_true", help="独立启动时使用无头模式")
    run.add_argument(
        "--speed-scale", type=_speed_scale, default=16.0, help="战斗时间倍率（默认 16）"
    )
    run.add_argument(
        "--max-instructions",
        type=int,
        default=200000,
        help="单逻辑帧最大 Lua 指令数（默认 200000）",
    )
    run.add_argument("--out", type=Path, help="将完整战报 JSON 写入文件")
    run.add_argument("--guide-out", type=Path, help="将人类可读作业 Markdown 写入文件")
    run.add_argument("--json", action="store_true", help="以 JSON 输出完整战报")

    verify = sub.add_parser(
        "verify", help="对 Lua 战报或执行轴进行标准模式、微扰与多随机种子复验"
    )
    verify.add_argument("report", type=Path, help="arkrogue-lua-report-v1 战报 JSON")
    inputs_v = verify.add_mutually_exclusive_group(required=True)
    inputs_v.add_argument("--spec", type=Path, help="arkrogue-spec-v1 单场规格 JSON")
    inputs_v.add_argument(
        "--frozen", type=Path, help="已冻结的 arkrogue-battle-input-v1 JSON"
    )
    verify.add_argument(
        "--standard-render",
        action="store_true",
        help="在标准渲染 1x 模式下执行一次确定性终验",
    )
    verify.add_argument(
        "--jitter-frames", type=int, default=0, help="对执行轴施加 ±N 帧随机微扰"
    )
    verify.add_argument(
        "--samples", type=int, default=3, help="微扰测试采样次数（默认 3）"
    )
    verify.add_argument("--seeds", help="逗号分隔的额外随机种子列表（如 101,202,303）")
    verify.add_argument(
        "--speed-scale",
        type=_speed_scale,
        default=16.0,
        help="无头复验时的时间倍率（默认 16）",
    )
    verify.add_argument("--out", type=Path, help="将复验汇总 JSON 写入文件")
    verify.add_argument("--json", action="store_true", help="以 JSON 输出复验汇总")


def _load_json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _input_kwargs(args) -> dict:
    if args.frozen is not None:
        return {"frozen": _load_json(args.frozen)}
    value = _load_json(args.spec)
    if isinstance(value, dict) and value.get("schema") == BATTLE_INPUT_SCHEMA:
        return {"frozen": value}
    return {"spec": value}


def _operator_names(service) -> dict[str, str]:
    try:
        rows = service.query_catalog("operators")
        return {
            row["id"]: row["name"]
            for row in rows
            if isinstance(row, dict) and row.get("id") and row.get("name")
        }
    except Exception:
        return {}


def lua_command(args, service, publish):
    if args.lua_action == "run":
        report = service.run_lua(
            args.script,
            **_input_kwargs(args),
            pid=args.pid,
            headless=args.headless,
            speed_scale=args.speed_scale,
            max_instructions=args.max_instructions,
        )
        names = _operator_names(service)
        report = {**report, **analyze_lua_report(report, names=names)}
        if args.out:
            atomic_json(args.out, report)
        if args.guide_out:
            args.guide_out.parent.mkdir(parents=True, exist_ok=True)
            args.guide_out.write_text(
                format_human_guide(report, names=names),
                encoding="utf-8",
            )
        if args.json or not args.out:
            publish(report)
        else:
            print(args.out)
        return 0

    baseline = _load_json(args.report)
    actions = baseline.get("executed_axis")
    if not isinstance(actions, list):
        raise ValueError("输入文件缺少 executed_axis 列表")
    base_kwargs = _input_kwargs(args)
    frozen = service._frozen(
        {"kind": "frozen", "value": base_kwargs["frozen"]}
        if "frozen" in base_kwargs
        else {"kind": "spec", "value": base_kwargs["spec"]}
    )
    runs = []
    with TemporaryDirectory(prefix="arkrogue-lua-verify-") as tmp:
        tmp_dir = Path(tmp)
        if args.standard_render or (args.jitter_frames == 0 and not args.seeds):
            script_path = tmp_dir / "replay_standard.lua"
            script_path.write_text(compile_replay_lua(actions), encoding="utf-8")
            rep = service.run_lua(
                script_path,
                frozen=frozen,
                headless=not args.standard_render,
                speed_scale=1.0 if args.standard_render else args.speed_scale,
            )
            runs.append(
                {
                    "mode": "standard_render" if args.standard_render else "headless",
                    "seed": frozen["roguelike"]["seed"],
                    "jitter_frames": 0,
                    "outcome": rep["outcome"],
                    "duration_frames": rep["duration_frames"],
                    "first_divergence_frame": first_divergence_frame(
                        actions, rep["executed_axis"]
                    ),
                }
            )
        if args.jitter_frames > 0:
            rng = random.Random(frozen["roguelike"]["seed"])
            for sample_idx in range(args.samples):
                jittered = jitter_executed_axis(
                    actions, jitter_frames=args.jitter_frames, rng=rng
                )
                script_path = tmp_dir / f"replay_jitter_{sample_idx}.lua"
                script_path.write_text(compile_replay_lua(jittered), encoding="utf-8")
                rep = service.run_lua(
                    script_path,
                    frozen=frozen,
                    headless=True,
                    speed_scale=args.speed_scale,
                )
                runs.append(
                    {
                        "mode": "jitter",
                        "sample": sample_idx + 1,
                        "seed": frozen["roguelike"]["seed"],
                        "jitter_frames": args.jitter_frames,
                        "outcome": rep["outcome"],
                        "duration_frames": rep["duration_frames"],
                    }
                )
        if args.seeds:
            script_path = tmp_dir / "replay_seed.lua"
            script_path.write_text(compile_replay_lua(actions), encoding="utf-8")
            for token in args.seeds.split(","):
                seed_val = int(token.strip())
                cloned = json.loads(json.dumps(frozen))
                cloned["roguelike"]["seed"] = seed_val
                rep = service.run_lua(
                    script_path,
                    frozen=cloned,
                    headless=True,
                    speed_scale=args.speed_scale,
                )
                runs.append(
                    {
                        "mode": "seed",
                        "seed": seed_val,
                        "jitter_frames": 0,
                        "outcome": rep["outcome"],
                        "duration_frames": rep["duration_frames"],
                    }
                )
    summary = summarize_verification(runs)
    if args.out:
        atomic_json(args.out, summary)
    if args.json or not args.out:
        publish(summary)
    else:
        print(args.out)
    return 0
