"""Offline tactical estimates from the effective stage panels."""

import json

from arkrogue.spec import calc
from .json_input import json_path


def register_calc(commands):
    actions = commands.add_parser("calc", help="按战前面板估算战术数值").add_subparsers(
        dest="action", required=True
    )
    for action, label in (
        ("dps", "单目标普攻伤害"),
        ("survival", "持续承伤"),
        ("cost", "部署费用"),
        ("skill", "技能时间窗"),
    ):
        parser = actions.add_parser(action, help=label)
        parser.add_argument("--task")
        parser.add_argument(
            "source", nargs="?", type=json_path, help="战前简报或规格文件"
        )
        if action == "cost":
            parser.add_argument(
                "--events", required=True, help="费用事件 JSON 数组或文件"
            )
            continue
        parser.add_argument("--op", required=True, help="干员名称或编号")
        if action == "skill":
            parser.add_argument(
                "--deploy-at", type=float, required=True, help="部署秒数"
            )
            parser.add_argument("--waves", help="波次时间段，例 18-21,35-40")
            continue
        parser.add_argument("--enemy", required=True, help="敌人名称或编号")
        parser.add_argument(
            "--damage-type",
            choices=("physical", "arts", "true"),
            default="physical",
            help="攻击方伤害类型，默认物理",
        )
        if action == "dps":
            parser.add_argument("--window", type=float, default=20)
        else:
            parser.add_argument("--duration", type=float, default=20)
            parser.add_argument("--healer", help="按普攻面板估算单体治疗")


def _lookup(rows, key):
    matches = [
        row for row in rows if key in (row["id"], row["name"], row.get("template_id"))
    ]
    if len(matches) != 1:
        raise ValueError(f"简报中没有唯一匹配的单位 {key}，请核对编号和名称")
    return matches[0]


def _cost(brief, source):
    economy = (brief.get("economy") or {}).get("effective")
    if not economy:
        raise ValueError("简报缺少关卡费用数据")
    events = json.loads(
        source if source.lstrip().startswith("[") else json_path(source).read_bytes()
    )
    if not isinstance(events, list) or not all(isinstance(e, dict) for e in events):
        raise ValueError("--events 需要 JSON 事件数组")
    for event in events:
        if event["type"] in ("deploy", "retreat"):
            unit = _lookup(brief["panels"]["operators"], event["id"])
            event["id"] = unit.get("template_id") or unit["id"]
            if event["type"] == "deploy":
                event.setdefault("cost", unit["cost"])
    return calc.simulate_cost_timeline(
        economy["initial_cost"],
        economy["cost_increase_time"],
        events,
        max_cost=economy["max_cost"],
        character_limit=economy["character_limit"],
    )


def _skill(op, args):
    skill = op["skill"]
    if not skill:
        raise ValueError("该干员没有携带技能")
    if skill["is_ammo"]:
        raise ValueError("弹药技能的持续时间取决于实战消耗，无法按固定秒数推算")
    waves = []
    if args.waves:
        for pair in args.waves.split(","):
            start, end = map(float, pair.split("-"))
            waves.append((start, end))
    return calc.skill_windows(
        args.deploy_at,
        skill["initial_sp"],
        skill["sp_cost"],
        skill["duration"],
        sp_type=skill["sp_type_name"],
        attack_interval_sec=op.get("attack_interval"),
        wave_windows=waves,
        horizon=max([180, args.deploy_at + 180, *[end for _, end in waves]]),
    )


def _estimate(brief, args):
    if args.action == "cost":
        return _cost(brief, args.events)
    operators = brief["panels"]["operators"]
    op = _lookup(operators, args.op)
    if args.action == "skill":
        return _skill(op, args)
    enemy = _lookup(brief["panels"]["enemies"], args.enemy)
    attacker, target = (op, enemy) if args.action == "dps" else (enemy, op)
    damage = {
        "damage_type": args.damage_type,
        "target_def": target["def"],
        "target_res": target["magic_resistance"],
    }
    if args.action == "dps":
        result = calc.dps_summary(
            attacker["atk"],
            attacker["base_attack_time"],
            attack_speed=attacker["attack_speed"],
            target_hp=target["hp"],
            window=args.window,
            **damage,
        )
    else:
        hits = [
            {
                "damage_per_hit": calc.hit_damage(attacker["atk"], **damage),
                "interval": attacker["attack_interval"],
            }
        ]
        heals = []
        if args.healer:
            healer = _lookup(operators, args.healer)
            heals.append(
                {"heal_per_hit": healer["atk"], "interval": healer["attack_interval"]}
            )
        result = calc.survival_check(
            target["hp"], hits, heals=heals, duration=args.duration
        )
    return {"damage_type": args.damage_type, **result}


def calculate(args, service, load):
    data = load(args.source)
    if not isinstance(data, dict):
        raise ValueError("需要战前简报或战斗规格")
    brief = (
        data
        if data.get("schema") == "arkrogue-stage-briefing-v1"
        else service.brief(data)
    )
    try:
        return _estimate(brief, args)
    except (KeyError, TypeError, OverflowError) as error:
        raise ValueError(
            f"面板数据或计算参数缺失或无效，请检查事件或重新生成简报（{error}）"
        ) from error
