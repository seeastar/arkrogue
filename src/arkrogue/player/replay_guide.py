"""Build a portable battle guide and render it without installed game data."""

from collections import Counter, defaultdict
from html import escape


_ACTIONS = {"SPAWN": "部署", "WITHDRAW": "撤退", "SKILL": "开启/切换技能"}
_DIRECTIONS = {"RIGHT": "向右", "LEFT": "向左", "UP": "向上", "DOWN": "向下"}


def _clock(seconds):
    minutes, rest = divmod(round(seconds * 100), 6000)
    return f"{minutes:02}:{rest // 100:02}.{rest % 100:02}"


def _steps(journal, names):
    metadata = journal["metadata"]
    operations = metadata.get("operationNames", {})
    directions = metadata.get("directionNames", {})
    if not all(
        isinstance(table, dict) and all(isinstance(v, str) for v in table.values())
        for table in (operations, directions)
    ):
        raise ValueError("作战记录的操作或方向名称映射无效")
    previous = None
    for index, log in enumerate(journal["logs"], 1):
        timestamp = log["timestamp"]
        char_id = log["signiture"]["charId"]
        operation = operations.get(str(log["op"]))
        direction = directions.get(str(log["direction"]))
        yield {
            "index": index,
            "timestamp": timestamp,
            "clock": _clock(timestamp),
            "approx_frame": round(timestamp * 30),
            "action": _ACTIONS.get(operation, f"操作 {log['op']}"),
            "char_id": char_id,
            "target_name": names.get(char_id, char_id),
            "row": log["pos"]["row"],
            "col": log["pos"]["col"],
            "direction": _DIRECTIONS.get(direction, f"方向 {log['direction']}")
            if operation == "SPAWN" or operation is None
            else "-",
            "extra_info": log["extraInfo"],
            "same_timestamp_as_prev": timestamp == previous,
        }
        previous = timestamp


def _item(value):
    return {"id": value} if isinstance(value, str) else value


def _operators(spec, frozen, summary, names):
    rogue = frozen.get("roguelike", {})
    roster = frozen.get("operators", spec.get("operators", []))
    temporary = rogue.get("topic_entry", {}).get("temporary_operators", [])
    emergency = Counter(
        rogue.get("entry", {}).get(
            "emergency_operators", spec.get("emergency_operators", [])
        )
    )
    details = summary.get("operators", [])
    favor_trust = summary.get("favor_trust") or {}
    raw = spec.get("operators", [])
    temporary_specs = spec.get("topic", {}).get("temporary_operators", [])
    compiled_roster = "operators" in frozen
    for i, value in enumerate([*roster, *temporary]):
        row = _item(value)
        key = row["id"]
        compiled_row = compiled_roster or i >= len(roster)
        selected = {
            **spec.get("defaults", {}),
            **(_item(raw[i]) if i < len(raw) else {}),
        }
        if i >= len(roster):
            position = i - len(roster)
            selected = (
                _item(temporary_specs[position])
                if position < len(temporary_specs)
                else {}
            )
        if i < len(details) and details[i]["id"] == key:
            selected.update(details[i])
        name = selected.get("name", key)
        if name == key:
            name = names.get(key, key)
        phase = row.get("phase", selected.get("phase", selected.get("elite")))
        phase_label = {0: "初始", 1: "精一", 2: "精二", "max": "最高精英阶段"}.get(
            phase, "默认阶段"
        )
        level = row.get("level", selected.get("level", "默认"))
        potential = (
            row["potential_rank"] + 1
            if "potential_rank" in row
            else selected.get("potential", "默认")
        )
        trust = selected.get("trust")
        if trust is None and "favor_battle_phase" in row:
            trust = favor_trust.get(row["favor_battle_phase"])
        trust_label = f"{trust}%" if trust is not None else "未知"
        module = row.get("module", selected.get("module"))
        if isinstance(module, dict):
            module = f"{names.get(module['id'], module['id'])} · {module['level']} 级"
        elif module == "max":
            module = "自动最高"
        skill_index = (
            row["skill_index"] + 1
            if "skill_index" in row
            else selected.get("skill_index", selected.get("skill"))
        )
        skill = "无" if skill_index == 0 else "默认"
        if skill_index:
            skill_name = names.get(row.get("skill_id"), row.get("skill_id"))
            skill = f"{skill_index} 技能" + (f"「{skill_name}」" if skill_name else "")
            if compiled_row and isinstance(row.get("skill_level"), int):
                rank = row["skill_level"]
                mastery = max(0, rank - 7)
            else:
                rank = row.get("skill_level", selected.get("skill_level"))
                mastery = selected.get(
                    "mastery", max(0, rank - 7) if isinstance(rank, int) else 0
                )
            if mastery in (1, 2, 3):
                skill += f"（专{'一二三'[mastery - 1]}）"
            elif rank:
                skill += f"（{rank} 级）"
        notes = []
        if i >= len(roster):
            notes.append("临时干员")
        elif emergency[key]:
            notes.append("应急干员")
            emergency[key] -= 1
        for master in row.get("battle_masters") or []:
            if isinstance(master, dict):
                notes.append(
                    f"{names.get(master['id'], master['id'])} {master['level']} 级"
                )
        yield {
            "id": key,
            "name": name,
            "training": f"{phase_label} {'满级' if level == 'max' else str(level) + ' 级'}",
            "potential_trust": f"潜 {potential} · 信赖 {trust_label}",
            "skill": skill,
            "module": module or "无",
            "notes": "、".join(notes),
        }


def _effect_description(effect):
    parts = [
        effect.get("description"),
        effect.get("estimated_effect"),
        effect.get("condition"),
    ]
    if "layer" in effect:
        parts.append(f"{effect.get('counter_label') or '层数'} {effect['layer']}")
    if effect.get("targets"):
        parts.append("受益干员 " + "、".join(effect["targets"]))
    if effect.get("active") is False:
        parts.append("未生效")
    if effect.get("effect_status") != "active":
        parts.append(effect.get("effect_status_label"))
    return " · ".join(filter(None, parts))


def _modifiers(rogue, spec, summary, names):
    squad = _item(rogue.get("squad", spec.get("squad"))) or {}
    squad_name = names.get(squad.get("id"), squad.get("id", "无"))
    relics = []
    sections = defaultdict(list)
    for row in summary.get("effects", []):
        category = row["category"]
        name = names.get(row["name"], row["name"])
        description = _effect_description(row)
        if category == "藏品" and not row.get("targets"):
            relics.append({"name": name, "description": description})
        elif category == "分队":
            squad_name = name
        elif category not in ("既有增益", "藏品", "模组"):
            sections[category].append(
                name + (f"（{description}）" if description else "")
            )
    if not relics:
        for selected in rogue.get("relics", spec.get("relics", [])):
            item = _item(selected)
            relics.append(
                {
                    "name": names.get(item["id"], item["id"]),
                    "description": _effect_description(item),
                }
            )
    topic = spec.get("topic", {})
    exploration = rogue.get("exploration") or topic.get("exploration", {})
    for key, label in [
        ("floor", "楼层"),
        ("normal_zone_visits", "累计进入普通区域次数"),
    ]:
        if exploration.get(key) is not None:
            sections["区域强化"].append(f"{label} {exploration[key]}")
    for label, text in summary.get("topic_options", {}).items():
        sections[label].append(text)
    return squad_name, relics, {k: "；".join(v) for k, v in sections.items()}


def _entry(rogue, entry, names, operators):
    values = {**entry, **rogue}
    result = {
        "目标生命": f"{values.get('hp', '默认')} / {values.get('max_hp', '默认')}",
        "护盾": str(values.get("shield", "默认")),
        "源石锭": str(values.get("gold", "默认")),
        "希望": str(values.get("remain_population", "默认")),
        "初始费用": str(entry.get("initial_cost", "默认")),
    }
    for key, label in [
        ("char_buffs", "既有增益"),
        ("random_targets", "藏品指定受益者"),
    ]:
        descriptions = []
        for item in entry.get(key, []):
            identity = item.get("id") or item.get("relic_id")
            if not identity:
                index = item["relic_index"]
                relics = rogue.get("relics", [])
                identity = (
                    relics[index]["id"]
                    if index < len(relics)
                    else f"第 {index + 1} 件藏品"
                )
            targets = [names.get(k, k) for k in item["operators"]]
            if item.get("operator_indices") and all(
                0 <= i < len(operators) for i in item["operator_indices"]
            ):
                targets = [operators[i]["name"] for i in item["operator_indices"]]
            descriptions.append(
                f"{names.get(identity, identity)} → {'、'.join(targets)}"
            )
        if descriptions:
            result[label] = "；".join(descriptions)
    return result


def _overrides(spec, entry, names):
    boxes = entry.get("box_layout", spec.get("box_layout", {})).get("boxes", [])
    events = entry.get("special_enemies", spec.get("special_enemies", {})).get(
        "events", []
    )
    random = spec.get("random_spawns", {}) if spec else entry.get("random_spawns", {})
    selections = [
        f"{key}={value}" for key, value in random.get("selections", {}).items()
    ]
    for key, label in [("enable_actions", "启用"), ("disable_actions", "禁用")]:
        if random.get(key):
            selections.append(label + " " + "、".join(random[key]))
    return {
        "宝箱摆放": "、".join(
            f"({b['row']}, {b['col']}) {names.get(b['type'], b['type'])}" for b in boxes
        )
        or "无",
        "特殊敌人事件": "、".join(names.get(event, event) for event in events)
        or "默认",
        "随机刷怪选择": "、".join(selections) or "按种子随机",
    }


def build_replay_guide(
    ops_record,
    *,
    spec=None,
    frozen=None,
    summary=None,
    operator_rows=None,
    entity_names=None,
):
    spec, frozen, summary = spec or {}, frozen or {}, summary or {}
    names = dict(entity_names or {})
    rogue = frozen.get("roguelike", {})
    topic = spec.get("topic", {})
    exploration = (
        rogue.get("exploration")
        or summary.get("exploration")
        or topic.get("exploration", {})
    )
    if not isinstance(exploration, dict):
        raise ValueError("回放规格的探索配置无效")
    grade = summary.get("resolved_grade")
    if grade is None:
        grade = exploration.get("grade")
    if grade is None:
        raw = topic.get("exploration") or {}
        if not isinstance(raw, dict):
            raise ValueError("回放规格的探索配置无效")
        grade = raw.get("grade", topic.get("grade"))
    stage = (
        frozen.get("stage") or summary.get("stage") or _item(spec.get("stage")) or {}
    )
    variant = summary.get("variant", topic.get("variant"))
    operators = (
        operator_rows
        if operator_rows is not None
        else list(_operators(spec, frozen, summary, names))
    )
    for row in operators:
        names.setdefault(row["id"], row["name"])
    squad, relics, sections = _modifiers(rogue, spec, summary, names)
    entry = rogue.get("entry", spec.get("entry", {}))
    setup = {
        "stage": stage,
        "grade": grade,
        "difficulty": f"N{grade}" if grade is not None else "",
        "variant": f"替换地图 {variant}"
        if variant
        else ("原始地图" if frozen or variant == 0 else "默认地图"),
        "seed": ops_record["journal"]["randomSeed"],
        "duel_confirmation_frame": ops_record.get("duel_confirmation", {}).get("frame"),
        "squad": squad,
        "relics": relics,
        "operators": operators,
        "entry": _entry(rogue, entry, names, operators),
        "topic_sections": sections,
        "stage_overrides": _overrides(spec, entry, names),
    }
    return {"setup": setup, "steps": list(_steps(ops_record["journal"], names))}


def _text(value):
    return (
        escape(" ".join(str(value).split()), quote=False)
        .replace("|", "｜")
        .replace("`", "｀")
        .replace("[", "［")
    )


def render_replay_guide_markdown(bundle):
    guide = bundle.get("guide") or build_replay_guide(
        bundle["replay"], spec=bundle.get("spec"), frozen=bundle.get("frozen")
    )
    source, setup, steps = bundle["source"], guide["setup"], guide["steps"]
    stage_name, stage_id = _text(source["stage_name"]), _text(source["stage_id"])
    outcome = "胜利" if source["outcome"] == "win" else "失败"
    duration = _clock(source["play_time_seconds"])
    difficulty = setup["difficulty"] or (
        f"N{source['grade']}" if source.get("grade") is not None else ""
    )
    mode = {1: "普通作战", 2: "紧急作战"}.get(setup["stage"].get("difficulty"))
    variants = " · ".join(_text(v) for v in (difficulty, mode, setup["variant"]) if v)
    duel = setup["duel_confirmation_frame"]
    confirm = f"第 {duel} 帧" if duel is not None else "无"
    lines = [
        f"# {stage_name}（`{stage_id}`）作战配置与操作轴",
        "",
        f"- **主题 / 关卡**：{_text(source['topic_name'])}（`{_text(source['topic_id'])}`） · {stage_name}（`{stage_id}`）",
        f"- **难度 / 变体**：{variants}",
        f"- **结算结果**：{outcome}（剩余生命 `{source['remaining_life_point']}`，战斗时长 `{duration}`，总操作 `{len(steps)}` 步）",
        f"- **随机种子**：`{setup['seed']}`",
        f"- **狭路相逢选敌确认**：{confirm}",
        "",
        "> [!NOTE]",
        "> 时间为战斗逻辑时间，近似帧按每秒 30 帧估算。坐标为（行，列），左下角为 (0, 0)。",
        "> 原版代理只回放部署、撤退、技能和选敌确认，不重放暂停、倍速和视角操作。",
        "> 同帧连续操作或暂停切卡可能改变执行顺序或延后一帧。跨热更新版本也可能导致回放偏离原局。",
        "",
        f"## 一、参战干员与练度（{len(setup['operators'])} 人）",
        "",
        "| 序号 | 干员 | 练度 | 潜能 / 信赖 | 携带技能 | 模组 | 备注 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for i, row in enumerate(setup["operators"], 1):
        fields = " | ".join(
            _text(row[k])
            for k in ("training", "potential_trust", "skill", "module", "notes")
        )
        lines.append(f"| {i} | **{_text(row['name'])}** | {fields} |")
    lines.extend(
        [
            "",
            "## 二、分队、藏品与开战前配置",
            "",
            f"- **分队**：{_text(setup['squad'])}",
            f"- **藏品（{len(setup['relics'])} 件）**",
        ]
    )
    for row in setup["relics"]:
        description = f"（{_text(row['description'])}）" if row["description"] else ""
        lines.append(f"  - **{_text(row['name'])}**{description}")
    for key, label in [
        ("entry", "入场初始状态"),
        ("topic_sections", "主题专属配置"),
        ("stage_overrides", "关卡随机与装置覆盖"),
    ]:
        if setup[key]:
            lines.append(f"- **{label}**")
            lines.extend(
                f"  - **{_text(k)}**：{_text(v)}" for k, v in setup[key].items()
            )
    lines.extend(
        [
            "",
            f"## 三、操作轴（共 {len(steps)} 步）",
            "",
            "| 序号 | 时间 | 近似帧 | 操作 | 坐标 | 朝向 | 备注 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in steps:
        note = "⚠ 与上步同时间戳" if row["same_timestamp_as_prev"] else ""
        lines.append(
            f"| {row['index']} | `{_text(row['clock'])}` | `~{row['approx_frame']}` | "
            f"{_text(row['action'])} **{_text(row['target_name'])}** | `({row['row']}, {row['col']})` | {_text(row['direction'])} | {note} |"
        )
    return "\n".join(lines) + "\n"
