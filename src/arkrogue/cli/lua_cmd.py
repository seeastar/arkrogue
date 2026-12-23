"""CLI subcommands for executing and verifying native Lua battle scripts."""

from hashlib import sha256
import json
from pathlib import Path
import random
import re
from tempfile import TemporaryDirectory
from uuid import uuid4

from arkrogue.cli.json_input import json_path
from arkrogue.cli.session_cmd import instance_count
from arkrogue.cli.report_cmd import add_report_commands, report_command
from arkrogue.player.ledger import history, history_table
from arkrogue.player.research_store import (
    ResearchStore,
    canonical_params_sha256,
    format_recover_report,
    recover_runs,
    verified_params,
)
from arkrogue.player.sweep import ranking_table, rank_key, eligible, encode_params

from arkrogue.core.files import atomic_json
from arkrogue.core.wire_ids import BATTLE_INPUT_SCHEMA
from arkrogue.player.lua_runner import (
    analyze_lua_report,
    compile_replay_lua,
    wrap_script_with_jitter,
    first_divergence_frame,
    format_human_guide,
    jitter_executed_axis,
    diagnosis_brief,
    load_lua_script,
    summarize_verification,
)


def _parse_pids(value):
    pids = [int(x) for x in value.split(",")]
    if (
        not 1 <= len(pids) <= 16
        or len(set(pids)) != len(pids)
        or not all(0 < p <= 0xFFFFFFFF for p in pids)
    ):
        raise ValueError("PID 无效")
    return pids


def _pool_options(args):
    return dict(
        pid=getattr(args, "pid", None),
        pids=getattr(args, "pids", None),
        use_residents=getattr(args, "use_residents", False),
        workers=getattr(args, "workers", 1),
    )


def _speed_scale(value):
    scale = float(value)
    if not 1 <= scale <= 100:
        raise ValueError("倍率须在 1 到 100 之间")
    return scale


def add_lua_commands(commands):
    lua = commands.add_parser("lua", help="运行与复验 Native 内嵌 Lua 5.4 战术脚本")
    sub = lua.add_subparsers(dest="lua_action", required=True, metavar="动作")

    add_report_commands(sub)
    history_parser = sub.add_parser("history", help="查看最近的实验记录")
    history_src = history_parser.add_mutually_exclusive_group(required=True)
    history_src.add_argument("--ledger", type=Path)
    history_src.add_argument("--research-dir", type=Path)
    history_parser.add_argument("--limit", type=int, default=20)
    recover_parser = sub.add_parser(
        "recover", help="核对待恢复实验与归档目录，幂等补账而不重开战斗"
    )
    recover_parser.add_argument("--research-dir", type=Path, help="研究目录")
    recover_parser.add_argument("--ledger", type=Path, help="实验账本 JSONL")
    recover_parser.add_argument(
        "--records-dir", type=Path, help="Player 归档目录（默认 <state>/records）"
    )
    recover_parser.add_argument(
        "--import-history",
        action="store_true",
        help="将无账目且校验完整的独立历史场次显式导入为 unverified",
    )
    recover_parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    sweep = sub.add_parser("sweep", help="固定编队并行比较脚本和参数网格")
    sweep.add_argument("script", type=Path, nargs="?")
    sweep.add_argument("--spec", type=Path, required=True)
    sweep.add_argument("--grid", type=Path, required=True)
    sweep.add_argument("--speed-scale", type=_speed_scale, default=16)
    sweep.add_argument("--verify-top", type=int, default=0)
    sweep.add_argument("--out", type=Path)
    sweep.add_argument("--json", action="store_true")

    run = sub.add_parser("run", help="执行 Lua 战术脚本并导出战报与可读作业")
    run.add_argument("script", type=Path, help="Lua 战术脚本路径（.lua）")
    trace = run.add_mutually_exclusive_group()
    trace.add_argument(
        "--trace-unit", action="append", help="详细追踪的单位编号，可重复"
    )
    trace.add_argument("--no-trace", action="store_true", help="关闭详细追踪（默认）")
    run.add_argument("--trace-window", help="追踪帧区间，包含两端，例如 600-900")
    run.add_argument("--params", help="JSON 对象或文件路径")
    run.add_argument(
        "--param", action="append", default=[], help="追加或覆盖单个参数 k=v，可重复"
    )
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
    for parser in (sweep, verify):
        parser.add_argument(
            "--workers",
            type=instance_count,
            default=1,
            help="临时或自动选择的无头实例数",
        )
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--pid", type=int)
        group.add_argument("--pids", type=_parse_pids)
        group.add_argument("--use-residents", action="store_true")
    for parser in (run, sweep, verify):
        parser.add_argument("--ledger", type=Path, help="追加实验记录的 JSONL 文件")
        parser.add_argument(
            "--research-dir",
            type=Path,
            help="统一研究目录（支持提交前预登记与断点恢复）",
        )
        parser.add_argument("--hypothesis", default="", help="本轮实验假设")
    verify.add_argument("report", type=Path, help="Lua v1/v2 战报 JSON")
    verify.add_argument("--mode", choices=("replay", "script"), default="replay")
    verify.add_argument("--script", type=Path, help="动态复跑时指定原脚本副本")
    verify.add_argument("--params", help="动态复跑时补充原参数对象或文件路径")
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
        "--jitter-frames",
        type=int,
        default=0,
        help="回放时间偏移 ±N 帧，动态脚本操作延迟 0 至 N 帧",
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
    return json.loads(json_path(str(path)).read_bytes())


def _input_kwargs(args) -> dict:
    if args.frozen is not None:
        return {"frozen": _load_json(args.frozen)}
    value = _load_json(args.spec)
    if isinstance(value, dict) and value.get("schema") == BATTLE_INPUT_SCHEMA:
        return {"frozen": value}
    return {"spec": value}


def _entity_names(service, frozen, report):
    names = {
        u["id"]: u["name"]
        for u in report.get("unit_lifecycle", [])
        if u.get("name") and u["name"] != u["id"]
    }
    ids = {
        u["id"]
        for section in ("combat_stats", "events")
        for u in report.get(section, [])
        if u.get("id")
    }
    ids.update(
        a["target_id"] for a in report.get("executed_axis", []) if a.get("target_id")
    )
    if ids:
        try:
            resolved = service.entity_names(
                ids, topic_id=(frozen or {}).get("roguelike", {}).get("topic_id")
            )
        except (ValueError, RuntimeError, OSError):
            # Reports remain readable without installed materials.
            return names
        names = {**resolved, **names}
    return names


def _params(args):
    params = {}
    if args.params:
        text = args.params.strip()
        params = json.loads(text) if text.startswith("{") else _load_json(Path(text))
        if not isinstance(params, dict):
            raise ValueError("--params 需要 JSON 对象")
    for item in getattr(args, "param", []):
        key, sep, value = item.partition("=")
        if not sep or not key:
            raise ValueError("--param 需要 k=v")
        try:
            params[key] = (
                _load_json(Path(value))
                if value.startswith("@")
                or (value.endswith(".json") and Path(value).is_file())
                else json.loads(value)
            )
        except json.JSONDecodeError:
            if value.startswith("@") or value.endswith(".json"):
                raise
            params[key] = value
    return params


def _locked(method):
    from functools import wraps

    @wraps(method)
    def call(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)

    return call


class _BatchArchive:
    def __init__(self, args, metadata=None, jitter=0, parent_run_id=None):
        self.parent_run_id = parent_run_id
        self.store = _store_for(args)
        self.args = args
        self.metadata = metadata
        self.jitter = jitter
        from threading import Lock

        self.lock = Lock()
        self.ids = {}

    @_locked
    def failed(self, index, current, error):
        if self.store and index in self.ids:
            self.store.mark_state(self.ids[index], "unverified", reason=error["error"])

    @_locked
    def prepare(self, index, current, script):
        if not self.store:
            return script
        mode, extra = self.metadata[index] if self.metadata else ("sweep", {})
        standard = mode == "standard_render"
        req = self.store.preregister_run(
            script_path=Path(script["path"]),
            frozen=current,
            params=json.loads(script["params_json"]),
            hypothesis=self.args.hypothesis,
            mode=mode,
            parent_run_id=self.parent_run_id,
            verification_mode=getattr(self.args, "mode", "replay")
            if self.metadata
            else None,
            sample=extra.get("sample"),
            jitter_frames=self.jitter if mode == "jitter" else 0,
            speed_scale=1 if standard else self.args.speed_scale,
            headless=not standard,
        )
        if req["script_sha256"] != script["sha256"]:
            self.store.mark_state(req["run_id"], "failed", reason="script_changed")
            raise ValueError("提交前脚本已改变")
        self.ids[index] = req["run_id"]
        return {
            **script,
            "path": str(self.store.run_dir(req["run_id"]) / "solve.lua"),
            "experiment_id": req["run_id"],
        }

    @_locked
    def bind(self, script, pid, session):
        if self.store:
            self.store.bind_run(script["experiment_id"], pid=pid, session=session)

    @_locked
    def complete(self, index, current, report, out_path=None):
        archive = Path(report.pop("_archive_path"))
        raw = Path(report.pop("_report_path"))
        if self.store:
            self.store.complete_run(
                self.ids[index],
                frozen=current,
                report=report,
                archive_path=archive,
                report_path=raw,
                out_path=out_path,
            )
        elif out_path:
            atomic_json(out_path, report, compact=True)
        if self.store:
            req = self.store.load_request(self.ids[index])
            return str((self.store.base_dir / req["report_ref"]).resolve())
        return str(raw)


def _original_strategy(args, baseline, store):
    run_id = baseline.get("experiment_id")
    directory = json_path(args.report).parent
    sources = (
        [directory.parent if directory.name == "raw" else directory] if run_id else []
    )
    if store and run_id and Path(run_id).name == run_id and run_id != "..":
        sources.append(store.run_dir(run_id))
    params = _params(args) if args.params else baseline.get("params")
    paths = [args.script] if args.script else []
    for directory in sources:
        request = directory / "request.json"
        if request.is_file():
            req = _load_json(request)
            if req.get("experiment_id") == run_id and req.get(
                "script_sha256"
            ) == baseline.get("script_sha256"):
                if params is None:
                    params = req.get("params")
                if not args.script:
                    paths.append(directory / "solve.lua")
    if not args.script and baseline.get("script_path"):
        paths.append(Path(baseline["script_path"]))
    params = verified_params(params, baseline.get("params_sha256"))
    for path in paths:
        if path.is_file() and load_lua_script(path)["sha256"] == baseline.get(
            "script_sha256"
        ):
            return path, params
    raise ValueError("原脚本缺失或摘要不匹配，请用 --script 提供原脚本")


def _verify(service, args, baseline, frozen, *, standard, jitter, samples, seeds=None):
    strategy = getattr(args, "mode", "replay")
    dynamic = strategy == "script"
    if (
        not dynamic
        and getattr(args, "lua_action", None) == "verify"
        and (args.script or args.params)
    ):
        raise ValueError("--script 和 --params 仅用于 --mode script")
    metadata = []
    archive = _BatchArchive(args, metadata, jitter, baseline.get("experiment_id"))
    original, params = (
        _original_strategy(args, baseline, archive.store) if dynamic else (None, {})
    )
    actions = baseline.get("executed_axis")
    if not isinstance(actions, list):
        raise ValueError("输入文件缺少 executed_axis 列表")
    if jitter < 0 or (jitter and samples < 1):
        raise ValueError("微扰帧数不能为负，采样次数必须为正")
    runs = []
    seed = frozen["roguelike"]["seed"]
    with TemporaryDirectory(prefix="arkrogue-lua-verify-", dir=service.state) as tmp:
        jobs = []

        def replay(mode, axis, run_seed, **extra):
            if mode == "jitter" and not dynamic:
                extra["frame_shifts"] = [
                    {
                        key: a[key]
                        for key in ("orig_frame", "frame", "delta", "kind", "target_id")
                    }
                    for a in axis
                ]
            script = Path(tmp) / f"{mode}_{len(jobs)}.lua"
            if dynamic and mode == "jitter":
                raw = original.read_bytes()
                if sha256(raw).hexdigest() != baseline["script_sha256"]:
                    raise ValueError("复跑前脚本已改变")
                extra["rng_seed"] = run_seed + extra["sample"]
                source = wrap_script_with_jitter(
                    raw.decode("utf-8-sig"),
                    jitter_frames=jitter,
                    rng_seed=extra["rng_seed"],
                )
                script.write_text(source, encoding="utf-8", newline="\n")
            elif dynamic:
                script = original
            else:
                source = compile_replay_lua(
                    axis, retry_frames=2 * jitter if mode == "jitter" else 0
                )
                script.write_text(source, encoding="utf-8", newline="\n")
            payload = {
                **load_lua_script(script),
                "params_json": encode_params(params),
                "params_sha256": canonical_params_sha256(params),
            }
            if (
                dynamic
                and mode != "jitter"
                and payload["sha256"] != baseline["script_sha256"]
            ):
                raise ValueError("复跑前脚本已改变")
            current = {**frozen, "roguelike": {**frozen["roguelike"], "seed": run_seed}}
            if mode == "standard_render":
                metadata.append((mode, extra))
                payload = archive.prepare(0, current, payload)
                rep = service.run_lua(
                    payload["path"],
                    frozen=current,
                    headless=False,
                    speed_scale=1.0,
                    params=params,
                    experiment_id=payload.get("experiment_id"),
                    on_started=lambda accepted: archive.bind(
                        payload, accepted["pid"], accepted["session"]
                    ),
                )
                runs.append(save(0, mode, current, rep, extra))
                metadata.clear()
            else:
                jobs.append((current, payload))
                metadata.append((mode, extra))

        def save(index, mode, current, rep, extra):
            run_seed = current["roguelike"]["seed"]
            rep["params"] = params
            path = archive.complete(index, current, rep)
            result = dict(
                mode=mode,
                seed=run_seed,
                jitter_frames=jitter if mode == "jitter" else 0,
                outcome=rep["outcome"],
                duration_frames=rep["duration_frames"],
                diagnosis_brief=diagnosis_brief(
                    rep, None if dynamic else extra.get("frame_shifts", actions)
                ),
                **extra,
            )
            result["progress"] = rep["progress"]
            result.update(
                report=path,
                integrity=rep["integrity"]["status"],
                zero_loss_satisfied=rep["goal_losses"]["zero_loss_satisfied"],
            )
            if mode in {"standard_render", "headless"}:
                result["first_divergence_frame"] = first_divergence_frame(
                    actions, rep["executed_axis"], baseline, rep
                )

            return result

        if standard or (not jitter and not seeds):
            replay("standard_render" if standard else "headless", actions, seed)
        if jitter:
            rng = random.Random(seed)
            for index in range(samples):
                replay(
                    "jitter",
                    actions
                    if dynamic
                    else jitter_executed_axis(actions, jitter_frames=jitter, rng=rng),
                    seed,
                    sample=index + 1,
                )
        if seeds:
            for token in seeds.split(","):
                replay("seed", actions, int(token.strip()))

        def failed(index, current, error):
            archive.failed(index, current, error)
            mode, extra = metadata[index]
            runs.append(
                dict(
                    mode=mode,
                    seed=current["roguelike"]["seed"],
                    outcome="error",
                    **error,
                    **extra,
                )
            )

        def collect(index, current, finished, rep):
            mode, extra = metadata[index]
            runs.append(save(index, mode, current, rep, extra))

        service.run_lua_batch(
            jobs,
            collect,
            speed_scale=args.speed_scale,
            prepare=archive.prepare,
            on_started=archive.bind,
            **_pool_options(args),
            on_error=failed,
        )
    return {"mode": strategy, **summarize_verification(runs)}


def _store_for(args) -> ResearchStore | None:
    research_dir = getattr(args, "research_dir", None)
    ledger = getattr(args, "ledger", None)
    if research_dir is None and ledger is None:
        return None
    return ResearchStore(research_dir=research_dir, ledger_path=ledger)


def _sweep(args, service):
    if args.verify_top < 0:
        raise ValueError("--verify-top 不得为负数")
    directory = (
        args.out.parent / args.out.stem if args.out else service.state / "sweeps"
    ) / uuid4().hex
    archive = _BatchArchive(args)

    def save(row, frozen, report):
        path = directory / f"{row['case']}.lua.json"
        archive.complete(row["case"] - 1, frozen, report, path)
        source = path.with_suffix(".input.json")
        atomic_json(source, frozen)
        row.update(report=str(path.resolve()), frozen=str(source.resolve()))

    grid = _load_json(args.grid)
    if isinstance(grid, dict) and isinstance(grid.get("cases"), list):
        for case in grid["cases"]:
            if (
                isinstance(case, dict)
                and isinstance(case.get("script"), str)
                and case["script"].strip()
            ):
                path = args.grid.parent / case["script"]
                if path.is_file():
                    case["script"] = str(path.resolve())
    rows = service.sweep_lua(
        args.script,
        _load_json(args.spec),
        grid,
        **_pool_options(args),
        on_error=archive.failed,
        speed_scale=args.speed_scale,
        on_result=save,
        prepare=archive.prepare,
        on_started=archive.bind,
    )

    def winning(row):
        return all(
            eligible(r) and r["progress"]["outcome"] == "win"
            for r in row.get("runs", [row])
        )

    for row in [r for r in rows if winning(r)][: args.verify_top]:
        for run in row.get("runs", [row]):
            run["verification"] = _verify(
                service,
                args,
                _load_json(Path(run["report"])),
                _load_json(Path(run["frozen"])),
                standard=True,
                jitter=3,
                samples=5,
            )
        if "runs" in row:
            row["verification"] = {
                key: sum(r["verification"][key] for r in row["runs"])
                for key in ("passed", "total")
            }
    rows.sort(key=rank_key)
    return {"schema": "arkrogue-lua-sweep-v1", "runs": rows}


def _trace_options(args):
    if not args.trace_unit and not args.trace_window:
        return None
    match = re.fullmatch(r"([0-9]+)-([0-9]+)", args.trace_window or "")
    if not match or not args.trace_unit:
        raise ValueError(
            "详细追踪需要同时指定 --trace-unit 和 --trace-window 起始帧-结束帧"
        )
    start, end = map(int, match.groups())
    ids = list(dict.fromkeys(args.trace_unit))
    if (
        start > end
        or end > 2147483647
        or len(ids) > 64
        or any(not i.strip() or len(i.encode()) > 128 for i in ids)
    ):
        raise ValueError(
            "追踪帧范围无效或单位编号超出限制（最多 64 个，每个 128 字节）"
        )
    return {"enabled": True, "unit_ids": ids, "window": [start, end]}


def lua_command(args, service, publish):
    if args.lua_action in ("inspect", "diff"):
        return report_command(
            args, publish, lambda report: _entity_names(service, None, report)
        )
    if args.lua_action == "history":
        ledger_path = (
            args.ledger
            if args.ledger is not None
            else args.research_dir / "experiments.jsonl"
        )
        print(history_table(history(ledger_path, args.limit)))
        return 0
    if args.lua_action == "recover":
        records_dir = (
            args.records_dir
            if args.records_dir is not None
            else service.state / "records"
        )
        if not args.research_dir and not args.ledger and not args.records_dir:
            raise ValueError(
                "recover 至少需要 --research-dir、--ledger 或 --records-dir"
            )
        result = recover_runs(
            research_dir=args.research_dir,
            ledger=args.ledger,
            records_dir=records_dir,
            import_history=args.import_history,
        )
        if args.json:
            publish(result)
        else:
            print(format_recover_report(result))
        return 0
    if args.hypothesis and not (args.ledger or args.research_dir):
        raise ValueError("--hypothesis 需要配合 --ledger 或 --research-dir")
    if args.lua_action == "sweep":
        result = _sweep(args, service)
        if args.out:
            atomic_json(args.out, result)
        if args.json:
            publish(result)
        else:
            print(ranking_table(result["runs"]))
            if args.out:
                print(args.out)
        return 0

    kind, value = next(iter(_input_kwargs(args).items()))
    frozen = service._frozen(dict(kind=kind, value=value))
    if args.lua_action == "run":
        params = _params(args)
        trace = _trace_options(args)
        store = _store_for(args)
        req = None
        if store is not None:
            req = store.preregister_run(
                script_path=args.script,
                frozen=frozen,
                params=params,
                spec=value if kind == "spec" else None,
                hypothesis=args.hypothesis,
                mode="run",
                trace=trace,
                speed_scale=args.speed_scale,
                headless=args.headless,
            )

        def _on_started(accepted):
            if store is not None and req is not None:
                store.bind_run(
                    req["run_id"],
                    pid=accepted.get("pid"),
                    session=accepted.get("session"),
                    launch_id=accepted.get("launch_id"),
                )

        try:
            report = service.run_lua(
                args.script,
                frozen=frozen,
                pid=args.pid,
                headless=args.headless,
                speed_scale=args.speed_scale,
                max_instructions=args.max_instructions,
                params=params,
                experiment_id=req["run_id"] if req is not None else None,
                params_sha256=req["params_sha256"] if req is not None else None,
                on_started=_on_started,
                trace=trace,
            )
        except BaseException as error:
            if store is not None and req is not None:
                store.mark_state(req["run_id"], "unverified", reason=str(error))
            raise
        archive_path = report.pop("_archive_path", None)
        report_path = report.pop("_report_path", None)
        names = _entity_names(service, frozen, report)
        result = {**report, **analyze_lua_report(report, names=names)}
        if store is not None and req is not None:
            store.complete_run(
                req["run_id"],
                report=result,
                frozen=frozen,
                archive_path=Path(archive_path) if archive_path else None,
                report_path=Path(report_path) if report_path else None,
                out_path=args.out,
            )
        elif args.out:
            atomic_json(args.out, result, compact=True)
        if args.guide_out:
            args.guide_out.parent.mkdir(parents=True, exist_ok=True)
            args.guide_out.write_text(
                format_human_guide(result, names=names), encoding="utf-8", newline="\n"
            )
    else:
        result = _verify(
            service,
            args,
            _load_json(args.report),
            frozen,
            standard=args.standard_render,
            jitter=args.jitter_frames,
            samples=args.samples,
            seeds=args.seeds,
        )
        if args.out:
            atomic_json(args.out, result)
    if args.json or not args.out:
        publish(result)
    else:
        print(args.out)
    return 0
