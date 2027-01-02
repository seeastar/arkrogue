"""Task commands share one explicit task name and stable candidate references."""

from pathlib import Path
import sqlite3

from arkrogue.tasks.store import open_task, encode
from arkrogue.tasks.presentation import report_text, summary_text, compare, event_text
from arkrogue.app.task_execution import setup, freeze, candidate, recover, environment
from .app import add_runtime_flags
from .json_input import json_path


def register(commands):
    def command(name, help):
        parser = commands.add_parser(name, help=help, allow_abbrev=False)
        parser.set_defaults(strategy_task=True)
        parser.add_argument("task", nargs="?" if name == "storage" else None)
        parser.add_argument("--json", action="store_true")
        return parser

    new = command("new", "锁定战斗规格、目标和允许调整的参数")
    new.add_argument("--spec", required=True, type=json_path)
    new.add_argument("--goal", choices=("win", "zero-loss"), default="win")
    new.add_argument("--allow-temp-loss", action="store_true")
    old = command("import", "导入旧研究目录，保留原件")
    old.add_argument("source", type=Path)
    old.add_argument("--plans", type=Path)
    old.add_argument("--preview", action="store_true")
    for parser in (new, old):
        parser.add_argument("--allow", help="逗号分隔的可调 Lua 参数")
    command("resume", "查看基准、结论、历史与未决场次").add_argument(
        "--all", action="store_true"
    )
    command("close", "退出本任务空闲的无头 Player")
    command("recover", "核对归档，默认不开战").add_argument(
        "--continue", dest="resume", action="store_true", help="继续尚未提交的场次"
    )
    storage = command("storage", "盘点任务存储，默认仅预览")
    storage.add_argument("--budget-mib", type=int)
    storage.add_argument("--apply", action="store_true")
    show = command("show", "查询轮次、候选、单位与事件")
    show.add_argument("ref")
    show.add_argument(
        "--event", help="first-loss、loss、death、action、error、unit、hp、exit 等"
    )
    show.add_argument("--unit")
    show.add_argument("--instance", type=int)
    show.add_argument("--frames", help="包含两端，例如 4800..5000")
    show.add_argument("--below", type=float)
    show.add_argument("--limit", type=int, default=20)
    show.add_argument("--offset", type=int, default=0)
    diff = command("compare", "对比候选的参数与战斗事实")
    diff.add_argument("refs", nargs="+")
    for parser in (show, diff):
        parser.add_argument("--seed", type=int)
        parser.add_argument("--attempt", type=int)
    note = command("note", "记录经验、机制、突破或放弃理由")
    note.add_argument(
        "--kind",
        choices=("fact", "lesson", "rejected", "breakthrough", "handoff"),
        default="lesson",
    )
    note.add_argument("--condition")
    note.add_argument("--protect", action="store_true")
    for parser in (note, command("select", "明确选择基准并记录理由")):
        parser.add_argument("ref")
        parser.add_argument("--reason", required=True)
    trial = command("try", "提交 Lua 策略或按基准变化执行固定候选")
    search = command("search", "在给定范围与场次预算内搜索")
    for parser in (trial, search):
        parser.add_argument(
            "--trace-unit", action="append", help="详细追踪的单位编号，可重复"
        )
        parser.add_argument("--trace-window", help="追踪窗口，例如 4800-5000")
        parser.add_argument("--script", type=Path)
        parser.add_argument("--params", type=json_path)
        parser.add_argument("--base")
        parser.add_argument("--plan", type=json_path)
        parser.add_argument(
            "--vary", action="append", help="如 delay=33,35 或 delay=30..40"
        )
        parser.add_argument(
            "--set", dest="sets", action="append", help="固定改动 key=value"
        )
        parser.add_argument("--budget", type=int)
        parser.add_argument("--cutoff", type=int)
        parser.add_argument("--full", action="store_true")
        parser.add_argument("--preview", action="store_true")
        parser.add_argument("--force", action="store_true")
        parser.add_argument("--request-id")
    verify = command("verify", "重新执行脚本或执行轴，独立统计")
    verify.add_argument("--mode", choices=("script", "replay"), default="script")
    verify.add_argument("--standard-render", action="store_true")
    verify.add_argument("--jitter-frames", type=int, default=0)
    verify.add_argument("--samples", type=int, default=5)
    for parser in (trial, search, verify):
        parser.add_argument("--workers", type=int, choices=range(1, 17), default=3)
        parser.add_argument("--speed-scale", type=float, default=None)
        add_runtime_flags(parser)
        parser.add_argument("--seeds")
    export = command("export", "导出攻略、脚本、参数、输入和复验依据")
    export.add_argument("--out", type=Path, required=True)
    for parser in (verify, export):
        parser.add_argument("ref", nargs="?")


def task_source(args):
    if not args.task and not args.source:
        raise ValueError("请提供输入或 --task")
    if args.task:
        if args.source:
            raise ValueError("输入文件与 --task 不能同时指定")
        with open_task(args.task_root, args.task) as task:
            task.read(task.info["spec"])
            args.source = task.path(task.info["spec"])
            if args.command == "range" and not args.scout and task.info.get("scout"):
                key = task.info["scout"]
                task.read(key)
                args.scout = task.path(key)


def show(args, task, publish):
    from arkrogue.player.tactical_facts import query

    rows = task.require(args.ref, args.seed, args.attempt)
    s = task.round(int(rows[0]["ref"].split(".")[0]))
    if any(
        value is not None
        for value in (args.event, args.frames, args.unit, args.instance, args.below)
    ):
        frames = None
        if args.frames:
            frames = tuple(map(int, args.frames.split("..")))
            if len(frames) != 2 or not 0 <= frames[0] <= frames[1]:
                raise ValueError("时间窗口格式为 起始帧..结束帧")
        result = []
        for row in rows:
            item = {
                k: row.get(k)
                for k in ("ref", "run_id", "seed", "attempt", "detail", "source_ref")
            }
            if row["detail"] == "available":
                item.update(
                    query(
                        task.bundle(row)["report"],
                        event=args.event,
                        unit=args.unit,
                        frames=frames,
                        instance=args.instance,
                        below=args.below,
                        limit=args.limit,
                        offset=args.offset,
                    )
                )
            else:
                item.update(
                    summary=True,
                    rerun=bool(row.get("script") and row.get("frozen")),
                    replay=False,
                )
            result.append(item)
        if args.json:
            publish(dict(schema="arkrogue-events-v1", results=result))
        else:
            print(event_text(result))
    elif args.json:
        publish(dict(schema="arkrogue-round-v1", summary=s, rows=rows))
    else:
        print(report_text(s, rows))


def command(args, service, load, publish):
    from arkrogue.tasks.storage import storage

    task_root = args.task_root
    name = args.task
    action = args.command
    try:
        if action == "storage":
            publish(
                storage(
                    task_root,
                    name,
                    state=service.state,
                    apply=args.apply,
                    budget_mib=args.budget_mib,
                )
            )
            return 0
        if action in ("new", "import"):
            allow = args.allow.split(",") if args.allow is not None else None
            if allow and (
                any(len(k.split()) != 1 or k != k.strip() for k in allow)
                or len(set(allow)) != len(allow)
            ):
                raise ValueError("允许调整的参数名不能为空、重复或含空白")
            if action == "import":
                from arkrogue.app.task_import import migrate

                publish(
                    migrate(
                        task_root, name, args.source, args.plans, args.preview, allow
                    )
                )
                return 0
            spec = load(args.spec)
            frozen = freeze(service, spec)
            with open_task(
                task_root,
                name,
                create=dict(
                    goal=args.goal,
                    allow_temp_loss=args.allow_temp_loss,
                    allow=allow or [],
                    environment=environment(service, frozen),
                ),
            ) as task:
                task.info.update(
                    spec=task.input(encode(spec)), initial=task.input(encode(frozen))
                )
                with task.db:
                    task.db.execute("update task set data=?", (encode(task.info),))
                task.refresh()
                publish(task.info)
            return 0
        with open_task(
            task_root,
            name,
            writing=action not in ("resume", "show", "compare", "export"),
        ) as task:
            if action == "show":
                show(args, task, publish)
            elif action == "compare":
                if len(args.refs) < 2:
                    raise ValueError("对比至少需要两个引用")
                rows = [
                    r
                    for ref in args.refs
                    for r in task.require(ref, args.seed, args.attempt)
                ]
                if args.json:
                    publish(
                        dict(
                            schema="arkrogue-comparison-v1",
                            comparison=compare(rows),
                            rows=rows,
                        )
                    )
                else:
                    print(compare(rows))
            elif action == "resume":
                result = task.resume()
                if args.all or args.json:
                    publish(result)
                else:
                    print(
                        f"{name} · 目标 {result['goal']} · 基准 {result['base'] or '未选择'} · 待恢复 {len(result['pending'])} 场"
                    )
                    for note in result["notes"][-5:]:
                        print(
                            note.get("ref", ""),
                            note.get("kind", ""),
                            note.get("condition") or "",
                            note.get("reason") or note.get("summary"),
                        )
                    for h in result["history"][-5:]:
                        print(
                            f"第 {h['round']} 轮 {h['kind']} · {h['status']} · 新跑 {h['executed']} · 引用 {h['reused']} · 达标 {h['qualified']}"
                        )
                    if result["issues"] or result["pending"]:
                        print("用 --all 查看缺项和未决场次")
            elif action in ("select", "note"):
                if not args.reason.strip():
                    raise ValueError("请说明理由")
                if action == "select":
                    group = candidate(task, args.ref)
                    if any(
                        r.get("detail") != "available" or r.get("mode") for r in group
                    ):
                        raise ValueError("请选择有完整记录的原始候选")
                    for row in group:
                        task.bundle(row)
                    note = dict(kind="select", ref=group[0]["ref"], reason=args.reason)
                else:
                    task.require(args.ref)
                    note = dict(
                        kind=args.kind,
                        ref=args.ref,
                        condition=args.condition,
                        reason=args.reason,
                    )
                task.note(
                    note,
                    action == "select" or args.protect or args.kind == "breakthrough",
                )
                task.refresh()
                publish(note)
            elif action == "recover":
                result = recover(service, task, args.resume)
                publish(result)
                if result["pending"] or any(
                    h["status"] == "running" for h in result["history"]
                ):
                    return 1
            elif action == "close":
                from arkrogue.player.task_pool import close_task

                publish(close_task(service.state, task.owner_id))
            elif action == "export":
                from arkrogue.app.task_delivery import export

                publish(export(task, args.ref, args.out))
            else:
                if args.speed_scale is not None and not 1 <= args.speed_scale <= 100:
                    raise ValueError("倍率应在 1 到 100 之间")
                if action == "verify":
                    from arkrogue.app.task_delivery import verify

                    s = verify(service, task, args)
                else:
                    from .lua_cmd import trace_options

                    s = setup(
                        service,
                        task,
                        action,
                        base=args.base,
                        script=args.script,
                        params=load(args.params) if args.params else None,
                        plan=load(args.plan) if args.plan else None,
                        options={
                            k: getattr(args, k)
                            for k in (
                                "vary",
                                "sets",
                                "seeds",
                                "budget",
                                "full",
                                "cutoff",
                            )
                        },
                        request=args.request_id,
                        workers=args.workers,
                        speed=args.speed_scale,
                        clock_mode=args.clock_mode,
                        runtime_config=args.runtime_config,
                        force=args.force,
                        preview=args.preview,
                        trace=trace_options(args),
                    )
                keys = "task round status executed reused wins qualified groups_passed incomplete aborted stop_reason report_ref budget size seeds attempts passed pass_rate task_rate failed zero_loss mode normal errors divergences standard jitter base"
                if args.json or getattr(args, "preview", False) or action == "verify":
                    publish(
                        dict(
                            schema="arkrogue-round-summary-v1",
                            **{k: s[k] for k in keys.split() if k in s},
                        )
                    )
                else:
                    print(summary_text(s, task.rows(s["round"])))
                if s["status"] != "finished" and not getattr(args, "preview", False):
                    return 1
        if action in ("try", "search", "verify") and not getattr(
            args, "preview", False
        ):
            storage(task_root, apply=True, automatic=True)
        return 0
    except ValueError as exc:
        raise ValueError(f"{action} {name or ''} 参数或输入不符合要求，{exc}") from exc
    except PermissionError as exc:
        raise RuntimeError(
            f"{action} {name or ''} 无法访问文件，{exc}。请检查权限或用 --task-root 指定可写任务目录"
        ) from exc
    except (sqlite3.Error, OSError, RuntimeError, KeyError) as exc:
        raise RuntimeError(f"{action} {name or ''} 执行失败，{exc}") from exc
