"""List, preserve, inspect and play recorded battles."""

import json
from pathlib import Path

from arkrogue.core.files import atomic_output
from arkrogue.core.layout import os_path


def register_replay(commands):
    parser = commands.add_parser("replay", help="查看、保存或回放手操作战记录")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("file", nargs="?", type=Path, help="跨机回放包")
    source.add_argument("--latest", action="store_true", help="最近一场自动保存")
    source.add_argument("--id", help="记录编号")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--list", action="store_true", help="列出自动与永久记录")
    action.add_argument(
        "--save", action="store_true", help="将自动记录或外部包存为永久"
    )
    action.add_argument("--axis", action="store_true", help="打印 Markdown 操作轴")
    action.add_argument("--dry-run", action="store_true", help="编译并检查回放兼容性")
    parser.add_argument("--name", help="永久保存名称")
    parser.add_argument("--guide-out", type=Path, help="导出 Markdown 操作轴")
    parser.add_argument("--pid", type=int, help="提交到指定的常驻 Player")
    parser.add_argument("--json", action="store_true", help="输出 JSON")


def replay_command(args, service, publish):
    if args.name is not None and not args.save:
        raise ValueError("--name 仅用于 --save")
    if args.pid is not None and (
        args.list or args.save or args.axis or args.guide_out or args.dry_run
    ):
        raise ValueError("--pid 仅用于启动回放")
    if args.guide_out and (args.list or args.save or args.dry_run):
        raise ValueError("--guide-out 只能单独使用或与 --axis 同用")
    if args.list:
        if args.file or args.id or args.latest:
            raise ValueError("--list 不接受单场记录")
        records = service.list_replays()
        if args.json:
            publish(records)
        else:
            for key, label in (("auto", "自动保存"), ("saved", "永久保存")):
                print(f"{label}（{len(records[key])}）")
                for entry in records[key]:
                    print(
                        entry["id"],
                        entry["name"],
                        entry["source"]["outcome"],
                        entry["created_utc"],
                    )
        return
    if args.file:
        bundle = json.loads(os_path(args.file).read_bytes())
    elif not args.save:
        bucket = "auto"
        if args.id and any(
            row["id"] == args.id for row in service.list_replays()["saved"]
        ):
            bucket = "saved"
        bundle = service.get_replay(bucket, args.id)
    if args.save:
        saved = (
            service.save_permanent_replay(bundle, name=args.name)
            if args.file
            else service.promote_auto_replay(args.id, name=args.name)
        )
        if args.json:
            publish(saved)
        else:
            print("已永久保存", saved["id"], saved["name"])
    elif args.axis or args.guide_out:
        guide = service.render_replay_guide(bundle)
        if args.guide_out:
            with atomic_output(args.guide_out, binary=True) as stream:
                stream.write(guide["markdown"].encode("utf-8"))
        if args.json:
            publish(guide)
        elif args.axis:
            print(guide["markdown"], end="")
        else:
            print("已导出", args.guide_out)
    elif args.dry_run:
        report = service.inspect_replay(bundle)
        if args.json:
            publish(report)
        else:
            print("回放预检通过", *report["warnings"], sep="\n")
    elif args.pid is not None:
        publish(service.start_replay(bundle, pid=args.pid))
    else:
        service.run_replay(bundle, publish=publish)
