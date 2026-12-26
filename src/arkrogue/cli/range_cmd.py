"""Offline range query commands."""

import json

from arkrogue.core.contracts import validate
from arkrogue.core.wire_ids import BATTLE_INPUT_SCHEMA
from .json_input import json_path, module_argument


def _coordinate(value):
    row, col = value.split(",")
    return int(row), int(col)


def register_range(commands):
    actions = commands.add_parser(
        "range", help="离线分析攻击范围与站位"
    ).add_subparsers(dest="action", required=True)
    check = actions.add_parser("check", help="检查指定站位")
    find = actions.add_parser("find", help="查找满足覆盖与避让条件的站位")
    for parser in (check, find):
        parser.add_argument("--task")
        parser.add_argument("source", nargs="?", help="规格、冻结输入或关卡编号")
        parser.add_argument(
            "--op", required=True, help="干员名称或编号，可加 :技能序号"
        )
        parser.add_argument("--module", help="模组名称或编号，可加 :等级")
        parser.add_argument("--range-id", help="推演两种状态使用的范围模板")
        parser.add_argument(
            "--extra-tiles",
            action="append",
            type=_coordinate,
            default=[],
            metavar="R,C",
            help="增加朝右时的相对格，可重复",
        )
        parser.add_argument("--scout", type=json_path, help="侦察战报")
        parser.add_argument(
            "--target-enemy", action="append", default=[], help="敌人编号或名称，可重复"
        )
        parser.add_argument("--json", action="store_true")
    check.add_argument("--row", type=int, required=True)
    check.add_argument("--col", type=int, required=True)
    check.add_argument("--dir", choices=("up", "right", "down", "left"), required=True)
    for option, kind in (
        ("--cover", _coordinate),
        ("--avoid", _coordinate),
        ("--avoid-device", str),
        ("--cover-route", int),
    ):
        find.add_argument(option, type=kind, action="append", default=[])
    find.add_argument("--scope", choices=("normal", "skill", "both"), default="both")
    find.add_argument(
        "--sort-by", choices=("route_tiles", "target_frames", "peak_enemies")
    )
    find.add_argument("--limit", type=int, default=20)


def range_command(args, service, load, publish):
    path = json_path(args.source)
    if not path.exists() and not path.suffix:
        inputs = {"stage_id": args.source}
    else:
        data = load(path)
        inputs = {
            "frozen"
            if isinstance(data, dict) and data.get("schema") == BATTLE_INPUT_SCHEMA
            else "spec": data
        }
    inputs.update(
        op=args.op,
        module=module_argument(args.module),
        override_range_id=args.range_id,
        extra_relative_tiles=args.extra_tiles,
    )
    if args.scout:
        scout = json.loads(args.scout.read_bytes())
        validate("cli/scout-report.schema.json", scout)
        inputs["scout"] = scout
    if args.target_enemy:
        inputs["target_enemy"] = args.target_enemy
    if args.action == "check":
        result = service.check_range(
            **inputs, row=args.row, col=args.col, direction=args.dir
        )
    else:
        result = service.find_range(
            **inputs,
            cover=args.cover,
            avoid=args.avoid,
            avoid_device=args.avoid_device,
            cover_route=args.cover_route,
            scope=args.scope,
            limit=args.limit,
            sort_by=args.sort_by,
        )
    if args.json:
        publish(result)
        return
    print(
        f"{result['id']} 普攻 {result['range_id']} ({result['range_source']}) 技能 {result['skill_range_id']}"
    )
    for note in result["dynamic_range_warnings"]:
        print("动态范围需实测", note)
    if args.action == "find":
        sort = args.sort_by or ("target_frames" if args.scout else "route_tiles")
        label = {
            "route_tiles": "路线覆盖格数",
            "target_frames": "累计覆盖帧数",
            "peak_enemies": "同时覆盖敌人数峰值",
        }[sort]
        print(f"共 {result['total']} 个站位，按{label}排序")
        for p in result["placements"]:
            print(f"({p['row']},{p['col']}) {p['dir']} {p['covered_route_tiles']} 格")
            if args.scout:
                _print_engagement(p)
    else:
        if args.scout:
            _print_engagement(result, windows=True)
        print("普攻", result["normal_tiles"])
        print("技能", result["skill_tiles"])
        print("覆盖路线数", len(result["covered_routes"]))
        for d in result["hit_devices"]:
            print(
                f"{d['name']} ({d['row']},{d['col']}) 普攻 {d['normal']} 技能 {d['skill']} {d['mechanism']}"
            )


def _print_engagement(result, *, windows=False):
    for mode, label in (("normal", "普攻"), ("skill", "技能")):
        stats = result[mode]
        peak = stats["peak_frame"]
        suffix = f"（第 {peak} 帧）" if peak is not None else ""
        print(
            f"  {label}累计 {stats['total_target_frames']} 帧，峰值 {stats['peak_concurrent_enemies']} 人{suffix}"
        )
        if windows:
            for row in stats["enemy_windows"]:
                print(
                    f"    {row['id']} #{row['instance_uid']} [{row['enter_frame']}, {row['leave_frame']}) {row['seconds']:.2f} 秒"
                )
