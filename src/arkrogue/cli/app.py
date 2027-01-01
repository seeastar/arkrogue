"""Command-line interface for local roguelike battles."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import sys

from .json_input import json_path, module_argument

ArkRogue = None


def _load(path):
    from arkrogue.core.wire_ids import INPUT_FILE_LIMIT

    with path.open("rb") as stream:
        value = stream.read(INPUT_FILE_LIMIT + 1)
    if len(value) > INPUT_FILE_LIMIT:
        raise ValueError(f"输入超出字节上限：{path}")
    return json.loads(value)


def _publish(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False), flush=True)


def _source(parser, *, named=False):
    inputs = parser.add_mutually_exclusive_group()
    if named:
        inputs.add_argument(
            "--spec", type=json_path, help="arkrogue-spec-v1 单场规格 JSON"
        )
    else:
        inputs.add_argument(
            "spec", type=json_path, nargs="?", help="arkrogue-spec-v1 单场规格 JSON"
        )
    inputs.add_argument(
        "--frozen", type=json_path, help="已冻结的 arkrogue-battle-input-v1 JSON"
    )


def _speed_scale(value):
    scale = float(value)
    if not 1 <= scale <= 100:
        raise argparse.ArgumentTypeError("倍率须在 1 到 100 之间")
    return scale


def add_runtime_flags(parser):
    clock = parser.add_mutually_exclusive_group()
    clock.add_argument(
        "--client-clock",
        dest="clock_mode",
        action="store_const",
        const="client",
        help="使用完整 Unity 客户端时钟（默认，isDeterministic=false，60Hz 固定步长，无头自动解锁帧率）",
    )
    clock.add_argument(
        "--deterministic",
        dest="clock_mode",
        action="store_const",
        const="deterministic",
        help="使用确定性高速时钟（isDeterministic=true，支持 --speed-scale 倍速粗筛）",
    )
    parser.add_argument(
        "--runtime-config",
        type=json_path,
        help="arkrogue-runtime-config-v1 运行优化配置文件路径（默认尝试读取 <state>/runtime-config.json）",
    )


def _battle_flags(parser):
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--headless", action="store_true", help="后台静音运行并自动结算")
    parser.add_argument(
        "--speed-scale",
        type=_speed_scale,
        default=None,
        help="战斗时间倍率（1 到 100；client 模式下固定 1，--deterministic 下可加速）",
    )
    add_runtime_flags(parser)
    parser.add_argument(
        "--enable-control", action="store_true", help="启用 BattleDevChannel 实时控制"
    )
    parser.add_argument(
        "--enable-diagnostics",
        action="store_true",
        help="启用原版日志、BGM 与资源诊断采集",
    )
    mode.add_argument(
        "--review-result", action="store_true", help="保留原版结算界面，等待窗口内确认"
    )


def _validation_flags(parser, *, battle=False):
    parser.add_argument("--strict", action="store_true", help="存在生效警告时拒绝通过")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出完整校验结果")
    if battle:
        parser.add_argument(
            "--dry-run", action="store_true", help="仅执行战前校验，不启动或提交战斗"
        )


def _parser():
    from arkrogue.spec.topics.extensions import OPTIONAL_TOPICS
    from .session_cmd import add_session_commands, instance_count
    from .axis_cmd import add_axis_commands
    from .lua_cmd import add_lua_commands
    from .task_cmd import register as register_tasks

    parser = argparse.ArgumentParser(
        prog="arkrogue",
        description="《明日方舟》集成战略单场独立战斗命令行工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "环境与目录\n  setup 初始化环境，catalog 查询可用配置。\n\n"
            "战前配置与手操开战\n  validate 检查规格，run 打开单场窗口，serve / start 复用窗口，session 管理会话。\n\n"
            "自动化、AI Agent 与帧级控制\n  observe 读取战斗状态，control 通过启用控制的 Player 操作战斗。\n\n"
            "所有命令均可使用 --state <目录> 指定材料与缓存位置。\n攻略命令可用 --task-root <目录> 指定任务根目录，默认使用程序目录下的 .local/tasks。"
        ),
    )
    parser.add_argument(
        "--extension", choices=tuple(OPTIONAL_TOPICS), help="启用实验性单场玩法扩展"
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="命令")
    setup = commands.add_parser(
        "setup", help="初始化客户端材料、目录、Unity 运行时与公共环境"
    )
    setup.add_argument(
        "--client", type=Path, help="本机官方 PC 客户端目录（默认自动探测）"
    )
    setup.add_argument(
        "--unity-runtime",
        type=Path,
        help="空白 Unity 2021.3.39f1 Built Player 目录或归档 ZIP",
    )
    setup.add_argument(
        "--no-download", action="store_true", help="缺少缓存时禁止联网下载 Unity 运行包"
    )
    normal = commands.add_parser("normal", help="启动普通关卡单场战斗")
    normal.add_argument("identifier", help="关卡标识或唯一显示编号")
    normal.add_argument(
        "--op",
        action="append",
        required=True,
        help="干员编号或名称，可追加 :技能序号，可重复",
    )
    normal.add_argument("--hard", action="store_true", help="选择突袭变体")
    normal.add_argument("--seed", type=int, default=0)
    normal.add_argument("--lua", help="执行单场 Lua 脚本并校验战报")
    _battle_flags(normal)

    stages = commands.add_parser("stages", help="查询原版关卡表与地图索引")
    stages.add_argument("--mode", choices=("normal", "roguelike"), default="normal")
    stages.add_argument(
        "--preview", action="store_true", help="校验关卡资源并读取地图与敌人预览"
    )
    stages.add_argument("identifier", nargs="?", help="唯一关卡标识或显示编号")
    stages.add_argument("--hard", action="store_true", help="查询该关卡声明的突袭变体")
    stages.add_argument(
        "--list", action="store_true", help="列出全部条目及资源索引状态"
    )
    catalog = commands.add_parser("catalog", help="查询主题、关卡、干员与藏品目录")
    catalog.add_argument(
        "kind",
        metavar="类别",
        help="topics、topic、stages、stage、operator、operators、relics、squads 或主题声明的类别",
    )
    catalog.add_argument("identifier", nargs="?", help="主题、干员或关卡标识")
    catalog.add_argument("--topic", help="主题标识")
    batch = catalog.add_mutually_exclusive_group()
    batch.add_argument("--ids", help="按逗号分隔的干员编号或名称批量查询")
    batch.add_argument("--spec", type=json_path, help="从规格读取编队与职业模板")
    catalog.add_argument(
        "--include", help="批量详情栏目，以逗号分隔 skills,talents,modules"
    )
    catalog.add_argument("--compact", action="store_true", help="精简批量详情")
    catalog.add_argument("--profession")
    catalog.add_argument(
        "--position", type=str.upper, choices=("MELEE", "RANGED", "ALL")
    )
    catalog.add_argument("--level", type=int)
    catalog.add_argument("--mastery", type=int)
    catalog.add_argument("--module")
    catalog.add_argument("--query", help="按关键词过滤目录")
    catalog.add_argument("--limit", type=int, help="最多返回的条数")
    catalog.add_argument(
        "--full", action="store_true", help="包含完整波次、路线和地图数据"
    )
    catalog.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    status = commands.add_parser("status", help="查看本地环境与常驻 Player")
    status.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    draft = commands.add_parser("draft", help="根据关卡、干员和可选配置起草规格")
    _quick_flags(draft, required=True)
    draft.add_argument("--out", type=Path, help="将规格保存为 JSON 文件")
    draft.add_argument("--validate", action="store_true", help="同时运行战前校验")
    _validation_flags(draft)
    validate = commands.add_parser("validate", help="校验单场规格 JSON 并预览生效摘要")
    validate.add_argument("spec", type=json_path, help="arkrogue-spec-v1 规格文件路径")
    _validation_flags(validate)
    run = commands.add_parser("run", help="运行单场战斗并在归档结束后退出")
    _source(run)
    _battle_flags(run)
    _validation_flags(run, battle=True)
    run.add_argument(
        "--pause-on-start",
        action="store_true",
        help="战斗进入可操作状态后自动暂停（需与 --enable-control 同用）",
    )
    _quick_flags(run)
    serve = commands.add_parser("serve", help="启动常驻 Player 等待多场战斗提交")
    _source(serve, named=True)
    _battle_flags(serve)
    serve.add_argument("--count", type=instance_count, help="并行启动的后台常驻实例数")
    serve.add_argument("--topic", help="指定常驻 Player 的主题")
    serve.add_argument("--task-records", type=Path, help=argparse.SUPPRESS)
    serve.add_argument("--task-owner", help=argparse.SUPPRESS)
    serve.add_argument(
        "--detach", action="store_true", help="在后台启动，就绪后返回终端"
    )
    start = commands.add_parser("start", help="向常驻 Player 提交下一场战斗")
    start.add_argument(
        "--pid",
        type=int,
        help="目标 Player 进程 PID（默认查找当前数据目录的唯一常驻会话）",
    )
    _source(start)
    _quick_flags(start)
    _validation_flags(start, battle=True)
    from .range_cmd import register_range

    from .calc_cmd import register_calc

    register_calc(commands)
    register_range(commands)
    brief = commands.add_parser("brief", help="生成战前静态简报")
    brief.add_argument(
        "--roster-options", action="store_true", help="列出编队可选技能与模组"
    )
    brief.add_argument("--summary", action="store_true", help="输出紧凑战前摘要")
    brief.add_argument("source", nargs="?", help="规格、冻结输入文件或关卡编号")
    scout = commands.add_parser("scout", help="无头空过一场并记录事件与位置")
    scout.add_argument("source", nargs="?", help="规格或冻结输入文件")
    scout.add_argument("--pid", type=int, help="使用指定的无头常驻 Player")
    scout.add_argument(
        "--speed-scale",
        type=_speed_scale,
        help="战斗时间倍率（仅 --deterministic 支持 >1，默认 16；client 模式固定 1）",
    )
    add_runtime_flags(scout)
    scout.add_argument(
        "--sample-interval", type=int, default=15, help="位置采样间隔，单位为逻辑帧"
    )
    for command in (brief, scout):
        command.add_argument("--task")
        command.add_argument("--json", action="store_true", help="在终端输出完整 JSON")
        command.add_argument("--out", type=Path, help="将完整 JSON 写入文件")
    add_session_commands(commands)
    add_axis_commands(commands)
    add_lua_commands(commands)
    register_tasks(commands)
    ui = commands.add_parser("ui", help="启动本地浏览器可视化配置与开战界面")
    ui.add_argument(
        "--host",
        default="127.0.0.1",
        help="监听地址（仅限本机回环，默认 127.0.0.1）",
    )
    ui.add_argument(
        "--port",
        type=int,
        default=0,
        help="监听端口（默认 0，自动分配空闲端口）",
    )
    ui.add_argument(
        "--no-browser",
        action="store_true",
        help="启动服务但不自动打开系统浏览器",
    )
    return parser


def _quick_flags(parser, *, required=False):
    parser.add_argument("--topic", help="选择主题")
    parser.add_argument("--stage", required=required, help="选择关卡编号或唯一中文名")
    parser.add_argument(
        "--op",
        action="append",
        required=required,
        help="干员编号或名称，可用 干员:技能序号，可重复",
    )
    parser.add_argument("--squad", help="分队编号或名称")
    parser.add_argument(
        "--relic", action="append", help="藏品编号或名称，可用 藏品:层数，可重复"
    )
    parser.add_argument("--level", help="干员等级（整数或 max）")
    parser.add_argument("--mastery", type=int, help="干员技能专精等级（0–3）")
    parser.add_argument(
        "--module", help="模组（0、max 或包含 id 和 level 的 JSON 对象）"
    )
    parser.add_argument("--trust", type=int, help="干员信赖百分比（0–200）")
    parser.add_argument("--seed", type=int, help="随机种子（0–2147483646）")


def _growth(args):
    result = {
        key: getattr(args, key)
        for key in ("level", "mastery", "module", "trust")
        if getattr(args, key, None) is not None
    }
    if "level" in result and result["level"] != "max":
        result["level"] = int(result["level"])
    if "module" in result and result["module"] != "max":
        result["module"] = module_argument(result["module"], growth=True)
    return result


def _draft(args, service):
    if not args.stage or not args.op:
        raise ValueError("快捷规格需要同时填写 --stage 和至少一个 --op")
    return service.draft_spec(
        args.topic,
        stage=args.stage,
        operators=args.op,
        defaults=_growth(args) or None,
        squad=args.squad,
        relics=args.relic,
        seed=args.seed,
    )


def _battle_request(args, service):
    quick_roster = any(
        getattr(args, name, None) is not None for name in ("op", "squad", "relic")
    )
    overrides = {
        **_growth(args),
        **{
            key: getattr(args, key)
            for key in ("stage", "seed")
            if getattr(args, key, None) is not None
        },
    }
    if args.frozen:
        if quick_roster or overrides or (args.command != "serve" and args.topic):
            raise ValueError("冻结输入不能叠加快捷规格参数")
        return {"kind": "frozen", "value": _load(args.frozen)}
    if args.spec:
        if quick_roster or (args.command != "serve" and args.topic):
            raise ValueError("规格文件不能与 --topic、--op、--squad 或 --relic 混用")
        return {"kind": "spec", "value": _load(args.spec), "overrides": overrides}
    if args.command == "serve":
        return None
    return {"kind": "spec", "value": _draft(args, service)}


def _print_report(result, args, *, stream):
    from .report import format_validation_report

    output = (
        json.dumps(result, ensure_ascii=False, allow_nan=False)
        if args.json
        else format_validation_report(result, strict=args.strict)
    )
    print(output, file=stream, flush=True)


def _rejected(result, strict):
    return not result["valid"] or (strict and bool(result["warnings"]))


def _host_flags(args, service=None):
    from arkrogue.player.runtime_config import resolve_runtime_options

    runtime_options, speed_scale = resolve_runtime_options(
        state=service.state if service is not None else None,
        config_path=args.runtime_config,
        headless=args.headless,
        speed_scale=args.speed_scale,
        default_det_speed=1.0,
        clock_mode=args.clock_mode,
        enable_diagnostics=args.enable_diagnostics,
    )
    return {
        "headless": args.headless,
        "speed_scale": speed_scale,
        "client_clock": runtime_options.client_clock,
        "runtime_options": runtime_options,
        "control": args.enable_control,
        "diagnostics": args.enable_diagnostics,
        "review": args.review_result,
        "publish": _publish,
    }


def main(argv=None):
    from arkrogue.core.runtime_paths import resolve_task_root

    # Accept both directory options before or after any subcommand.
    location = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    location.add_argument("--state", type=Path)
    location.add_argument("--task-root", type=Path)
    paths, remaining = location.parse_known_args(argv)
    parser = _parser()
    args = parser.parse_args(remaining)
    from arkrogue.core.errors import RemoteError, diagnostic

    def progress(message, *unused, **details):
        print(message, file=sys.stderr, flush=True)

    stack = ExitStack()
    try:
        if args.extension:
            from arkrogue.spec.topics.extensions import activate_extension

            stack.enter_context(activate_extension(args.extension))
        service_type = ArkRogue
        if service_type is None:
            from arkrogue import ArkRogue as service_type

        if args.command == "axis":
            from .axis_cmd import axis_command

            return axis_command(
                args,
                state=paths.state,
                service_factory=lambda: service_type(
                    state=paths.state, progress=progress
                ),
                publish=_publish,
            )
        if args.command == "ui":
            from arkrogue.ui import run_ui_server

            return run_ui_server(
                state=paths.state,
                host=args.host,
                port=args.port,
                open_browser=not args.no_browser,
            )
        args.task_root = resolve_task_root(paths.task_root)
        service = service_type(state=paths.state, progress=progress)
        stack.callback(service.close)
        if args.extension and args.command in {
            "catalog",
            "validate",
            "draft",
            "run",
            "serve",
            "start",
            "lua",
        }:
            service.ensure_catalogs_up_to_date(missing_topic=args.extension)
        if getattr(args, "strategy_task", False):
            from .task_cmd import command

            service.progress = lambda *a, **kw: None
            return command(args, service, _load, _publish)
        if args.command in ("calc", "range", "brief", "scout"):
            from .task_cmd import task_source

            task_source(args)
        if args.command == "calc":
            from .calc_cmd import calculate

            _publish(calculate(args, service, _load))
        elif args.command == "range":
            from .range_cmd import range_command

            range_command(args, service, _load, _publish)
        elif args.command in {"brief", "scout"}:
            from arkrogue.core.files import atomic_json
            from arkrogue.core.wire_ids import BATTLE_INPUT_SCHEMA

            source = json_path(args.source)
            if args.out and args.out.resolve() == source.resolve():
                raise ValueError("输出路径不能覆盖输入")
            if args.command == "brief" and not source.exists() and not source.suffix:
                result = service.brief(
                    stage_id=str(args.source),
                    include_roster_options=args.roster_options,
                )
            else:
                value = _load(source)
                frozen = (
                    isinstance(value, dict)
                    and value.get("schema") == BATTLE_INPUT_SCHEMA
                )
                inputs = {"frozen" if frozen else "spec": value}
                if args.command == "brief":
                    result = service.brief(
                        **inputs, include_roster_options=args.roster_options
                    )
                elif args.task:
                    from arkrogue.task_execution import scout

                    result = scout(
                        service,
                        args.task,
                        value,
                        args.pid,
                        args.speed_scale,
                        args.sample_interval,
                        clock_mode=args.clock_mode,
                        runtime_config=args.runtime_config,
                        task_root=args.task_root,
                    )
                else:
                    result = service.scout(
                        **inputs,
                        pid=args.pid,
                        speed_scale=args.speed_scale,
                        clock_mode=args.clock_mode,
                        runtime_config=args.runtime_config,
                        sample_interval=args.sample_interval,
                    )
            if args.out:
                atomic_json(args.out, result)
            if args.command == "brief" and args.summary:
                from arkrogue.spec.tactical import format_summary

                print(format_summary(result))
            elif args.json or not args.out:
                _publish(result)
            else:
                print(args.out)
        elif args.command == "setup":
            _publish(
                service.setup(
                    client=args.client,
                    unity_runtime=args.unity_runtime,
                    allow_download=not args.no_download,
                )
            )
        elif args.command == "normal":
            service.run_normal(
                args.identifier,
                args.op,
                hard=args.hard,
                seed=args.seed,
                script_path=args.lua,
                **_host_flags(args, service),
            )
        elif args.command == "stages":
            if args.preview:
                if args.mode != "normal" or not args.identifier or args.list:
                    parser.error("--preview 仅用于单个普通关卡")
                _publish(service.preview_stage(args.identifier, hard=args.hard))
                return 0
            if args.mode != "normal":
                if args.identifier or args.hard:
                    parser.error("关卡标识和 --hard 仅用于普通关卡表")
                _publish(service.discover_topics(include_stages=args.list))
                return 0
            if args.hard and not args.identifier:
                parser.error("--hard 需要指定关卡")
            if args.list and args.identifier:
                parser.error("--list 不能与关卡标识同时使用")
            catalog = service.stage_catalog()
            result = catalog.summary()
            if args.identifier:
                result["stage"] = catalog.resolve(
                    args.identifier, hard=args.hard
                ).describe()
            elif args.list:
                result["stages"] = [row.describe() for row in catalog.stages.values()]
            _publish(result)
        elif args.command == "status":
            result = service.status()
            if args.json:
                _publish(result)
            else:
                from .report import format_status

                print(format_status(result))
        elif args.command == "catalog":
            if args.identifier and args.kind not in {"topic", "stage", "operator"}:
                raise ValueError("只有 topic、operator 和 stage 接受位置标识")
            if (
                args.identifier
                and args.kind == "topic"
                and args.topic
                and args.identifier != args.topic
            ):
                raise ValueError("主题标识与 --topic 不一致")
            batch_options = {}
            if args.ids is not None or args.spec is not None:
                if args.kind != "operators":
                    raise ValueError("--ids 和 --spec 仅用于 catalog operators")
                if args.spec is not None:
                    spec = _load(args.spec)
                    roster = spec.get("operators") if isinstance(spec, dict) else None
                    if not isinstance(roster, list) or not roster:
                        raise ValueError("--spec 需要非空的 operators 数组")
                else:
                    roster = [item.strip() for item in args.ids.split(",")]
                batch_options = dict(
                    roster=roster,
                    compact=args.compact,
                    include=None
                    if args.include is None
                    else [part.strip() for part in args.include.split(",")],
                )
            elif args.include is not None or args.compact:
                raise ValueError("--include 和 --compact 需要指定 --ids 或 --spec")
            args.module = module_argument(args.module)
            result = service.query_catalog(
                args.kind,
                args.identifier,
                topic_id=args.topic,
                full=args.full,
                **batch_options,
                **{
                    k: v
                    for k in ("profession", "position", "level", "mastery", "module")
                    if (v := getattr(args, k)) is not None
                },
                query=args.query,
                limit=args.limit,
            )
            grouped = (
                isinstance(result, dict)
                and result
                and all(
                    isinstance(rows, list)
                    and all(isinstance(row, dict) for row in rows)
                    for rows in result.values()
                )
            )
            if args.kind in ("operators", "operator") and not args.json:
                from .report import format_operators

                print(format_operators(result))
            elif grouped and not args.json:
                from .report import format_catalog_groups

                fields = service.describe_topic(args.topic)["fields"]
                print(format_catalog_groups(args.kind, result, fields))
            elif args.json or isinstance(result, dict):
                _publish(result)
            else:
                for row in result:
                    label = row.get("id") or row.get("stage_id") or row.get("name")
                    print(label, row.get("name", label), sep="\t")
        elif args.command == "draft":
            spec = _draft(args, service)
            result = service.validate(spec) if args.validate else None
            rejected = result is not None and _rejected(result, args.strict)
            if args.out and not rejected:
                from arkrogue.core.files import atomic_json

                atomic_json(args.out, spec)
            if args.json and result is not None:
                _publish({"spec": spec, "validation": result})
            elif not args.out or args.json:
                _publish(spec)
            elif not rejected:
                print(f"已保存规格 {args.out}")
            if result is not None and not args.json:
                _print_report(result, args, stream=sys.stderr)
            return int(rejected)
        elif args.command == "validate":
            result = service.validate(_load(args.spec))
            _print_report(result, args, stream=sys.stdout)
            return int(_rejected(result, args.strict))
        elif args.command == "serve":
            if args.task_owner is not None and (
                not args.task_owner
                or not args.task_records
                or not args.headless
                or args.enable_control
                or args.detach
                or args.spec
                or args.frozen
                or not args.topic
            ):
                raise ValueError("任务管理的 Player 需要指定主题并以无头空闲模式启动")
            if args.count is not None and (not args.detach or args.spec or args.frozen):
                raise ValueError("--count 需要 --detach 且不能指定 --spec 或 --frozen")
            flags = _host_flags(args, service)
            if args.detach:
                from arkrogue.player.resident import launch_detached

                foreground = []
                tokens = iter(remaining)
                for arg in tokens:
                    option, sep, _ = arg.partition("=")
                    if option.startswith("--d") and "--detach".startswith(option):
                        continue
                    if option.startswith("--c") and "--count".startswith(option):
                        if not sep:
                            next(tokens)
                        continue
                    foreground.append(arg)
                _publish(
                    launch_detached(service.state, foreground, count=args.count or 1)
                )
            else:
                request = _battle_request(args, service)
                source = {} if request is None else {request["kind"]: request["value"]}
                if args.task_owner is not None:
                    flags["task_id"] = args.task_owner
                    flags["records_directory"] = args.task_records
                service.serve(topic_id=args.topic, **source, **flags)
        elif args.command in {"run", "start"}:
            request = _battle_request(args, service)
            result = service.validate_request(request)
            rejected = _rejected(result, args.strict)
            if args.dry_run or rejected:
                _print_report(
                    result, args, stream=sys.stdout if args.dry_run else sys.stderr
                )
                return int(rejected)
            from .report import format_preflight_stderr

            print(format_preflight_stderr(result), file=sys.stderr, flush=True)
            if args.command == "run":
                service.run(
                    frozen=result["battle_input"],
                    pause=args.pause_on_start,
                    **_host_flags(args, service),
                )
            else:
                _publish(service.start(frozen=result["battle_input"], pid=args.pid))
        elif args.command == "lua":
            from .lua_cmd import lua_command

            return lua_command(args, service, _publish)
        else:
            from .session_cmd import session_command

            session_command(args, service, _publish)
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, ValueError) as error:
        item = (
            error.diagnostic
            if isinstance(error, RemoteError)
            else diagnostic(
                error,
                domain="cli",
                phase=args.command,
            )
        )
        print(json.dumps(item.to_dict(), ensure_ascii=False), file=sys.stderr)
        return (
            2
            if getattr(args, "strategy_task", False) and isinstance(error, ValueError)
            else 1
        )
    finally:
        stack.close()
    return 0
