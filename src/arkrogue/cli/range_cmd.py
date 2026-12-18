"""Offline range query commands."""

from pathlib import Path
from arkrogue.core.wire_ids import BATTLE_INPUT_SCHEMA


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
        parser.add_argument("source", help="规格、冻结输入或关卡编号")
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
    find.add_argument("--limit", type=int, default=20)


def range_command(args, service, load, publish):
    path = Path(args.source)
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
        module=args.module,
        override_range_id=args.range_id,
        extra_relative_tiles=args.extra_tiles,
    )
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
        print(f"共 {result['total']} 个站位，按路线覆盖格数排序")
        for p in result["placements"]:
            print(f"({p['row']},{p['col']}) {p['dir']} {p['covered_route_tiles']} 格")
    else:
        print("普攻", result["normal_tiles"])
        print("技能", result["skill_tiles"])
        print("覆盖路线数", len(result["covered_routes"]))
        for d in result["hit_devices"]:
            print(
                f"{d['name']} ({d['row']},{d['col']}) 普攻 {d['normal']} 技能 {d['skill']} {d['mechanism']}"
            )
