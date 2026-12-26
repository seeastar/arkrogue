"""One-way migration from read-only research directories."""

from collections import defaultdict
import json
from pathlib import Path
import re
from uuid import uuid4

from arkrogue.player.research_store import match_archive_pair
from arkrogue.player.report_analysis import analyze_lua_report
from arkrogue.tasks.store import encode, digest, open_task, root_for, write
from arkrogue.tasks.plan import make_plan
from arkrogue.tasks.search import evaluate
from arkrogue.tasks.presentation import report_text


def load(path):
    return json.loads(path.read_bytes())


def lines(path):
    return (
        [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]
        if path.is_file()
        else []
    )


def inventory(source, plans):
    source = source.resolve(strict=True)
    if plans is None and source.name.startswith("research"):
        plans = source.with_name("plans" + source.name[len("research") :])
    paths = [
        p
        for p in source.rglob("*")
        if p.is_file()
        and not p.name.endswith(".lock")
        and p.resolve().is_relative_to(source)
    ]
    rankings = sorted(plans.glob("*summary*.json")) if plans and plans.is_dir() else []
    paths.extend(p for p in rankings if p.resolve().is_relative_to(plans.resolve()))
    files = {p: digest(p.read_bytes()) for p in sorted(paths)}
    return files, [p for p in rankings if p in files]


def locations(rankings, issues):
    index = defaultdict(list)
    for path in rankings:
        match = re.fullmatch(r"r(\d+)_summary\.json", path.name)
        if not match:
            continue
        try:
            for group in load(path)["runs"]:
                for record in group.get("runs", [group]):
                    # Absolute paths from the old machine are hints only.
                    old_path = Path(record.get("report", ""))
                    local = (
                        path.parent / path.stem / old_path.parent.name / old_path.name
                    )
                    if not local.is_file() or not local.resolve().is_relative_to(
                        path.parent.resolve()
                    ):
                        issues.append(
                            f"{path.name} 候选 {group['case']} 缺少可核实的排名战报"
                        )
                        continue
                    evidence = load(local)
                    if any(
                        evidence.get(k) != record.get(k)
                        for k in ("pid", "session", "params")
                    ):
                        issues.append(
                            f"{path.name} 候选 {group['case']} 排名与战报冲突"
                        )
                        continue
                    index[
                        evidence["experiment_id"],
                        evidence["script_sha256"],
                        record["pid"],
                        record["session"],
                        digest(encode(record["params"])),
                    ].append((int(match[1]), int(group["case"])))
        except (KeyError, ValueError, TypeError):
            issues.append(f"{path.name} 缺少可靠场次关联")
    return index


def migrate(task_root, name, source, plans=None, preview=False, allow=None):
    from arkrogue.player.tactical_facts import facts

    source = source.resolve(strict=True)
    files, rankings = inventory(source, plans)
    fingerprint = digest(encode([(p.name, h) for p, h in files.items()]))
    root = root_for(task_root, name)
    if root.resolve().is_relative_to(source):
        raise ValueError("导入目标不能位于原目录中")
    if root.exists() and not preview:
        with open_task(task_root, name) as task:
            if task.info.get("origin") == fingerprint and task.info.get("imported"):
                return dict(
                    task=name,
                    added=0,
                    total=len(task.rows()),
                    issues=task.info["issues"],
                )
            raise ValueError("任务已存在，不能合并不同来源")
    if source / "task.json" not in files:
        raise ValueError("缺少 task.json")
    old = load(source / "task.json")
    issues = []
    index = locations(rankings, issues)
    notes = lines(source / "journal.jsonl") if source / "journal.jsonl" in files else []
    ledger = (
        lines(source / "experiments.jsonl")
        if source / "experiments.jsonl" in files
        else []
    )
    spec = None
    for kind in ("spec", "frozen"):
        path = source / "sources" / (kind + ".json")
        if path in files:
            value = load(path)
            if digest(encode(value)) == old.get(kind + "_sha256"):
                spec = value
                break
            issues.append(f"{kind} 摘要不符")
    if not spec:
        issues.append("缺少可核实的固定输入，仅支持离线查询")
    info = dict(
        origin=fingerprint,
        goal=old.get("goal", "win").replace("_", "-"),
        allow_temp_loss=old.get("allow_temp_loss", False),
        allow=allow if allow is not None else old.get("allowed_variables", []),
        environment=old.get("environment"),
        issues=issues,
        hypothesis=old.get("hypothesis"),
        spec=digest(encode(spec)) if spec else None,
    )
    requests = [
        (p.parent, load(p))
        for p in files
        if p.name == "request.json" and p.parent.parent == source / "runs"
    ]
    requests.sort(key=lambda item: item[1].get("created_utc", ""))
    entries = {}
    extra = max((n for values in index.values() for n, _ in values), default=0)
    used = set()
    for folder, q in requests:
        uid = q.get("run_id", "")
        if (
            uid != folder.name
            or not re.fullmatch("[a-f0-9]{32}", uid)
            or q.get("experiment_id") != uid
        ):
            issues.append(f"{folder.name} 身份不明确")
            continue
        binding = q.get("binding") or {}
        key = (
            uid,
            q.get("script_sha256"),
            binding.get("pid"),
            binding.get("session"),
            q.get("params_sha256"),
        )
        refs = index.get(key, [])
        if len(refs) == 1 and refs[0] not in used:
            n, c = refs[0]
        else:
            extra += 1
            n, c = extra, 1
            issues.append(f"{uid} 无唯一原轮次，单列为 {n}.1")
        used.add((n, c))
        script = folder / "solve.lua"
        frozen = folder / "frozen.json"
        if script not in files or files[script] != q.get("script_sha256"):
            issues.append(f"{uid} 脚本缺失或摘要不符")
            script = None
        if frozen not in files or digest(encode(load(frozen))) != q.get(
            "frozen_sha256"
        ):
            issues.append(f"{uid} 冻结输入缺失或摘要不符")
            frozen = None
        report = folder / "raw" / Path(q.get("report_ref") or "-").name
        archive = folder / "raw" / Path(q.get("archive_ref") or "-").name
        if report not in files or archive not in files:
            issues.append(f"{uid} 缺少配对归档")
        entries[uid] = (n, c, q, script, frozen, report, archive)
    for item in ledger:
        if item.get("run_id") not in entries:
            issues.append(f"账本 {item.get('run_id')} 缺少可核实的请求")
    selection = (
        load(source / "selection.json") if source / "selection.json" in files else {}
    )
    result = dict(
        task=name,
        runs=len(entries),
        notes=len(notes),
        issues=issues,
        source_bytes=sum(p.stat().st_size for p in files),
        selection=selection.get("run_id"),
    )
    if preview:
        return result
    staging = "import-" + uuid4().hex
    with open_task(task_root, staging, create=info) as task:
        task.info.update(name=name)
        if spec:
            task.input(encode(spec))
        grouped = defaultdict(list)
        for uid, (n, c, q, script, frozen, report, archive) in entries.items():
            snapshot = load(frozen) if frozen else None
            params = q.get("params")
            seed = snapshot["roguelike"]["seed"] if snapshot else None
            row = dict(
                run_id=uid,
                ref=f"{n}.{c}",
                seed=seed,
                attempt=1,
                params=params,
                status="unverified",
                script=task.input(script.read_bytes(), ".lua") if script else None,
                frozen=task.input(encode(snapshot)) if snapshot else None,
                environment=q.get("environment"),
                matched=None,
                qualified=None,
                reused=False,
                legacy_mode=q.get("mode"),
            )
            if not grouped[n]:
                task.save_round(
                    dict(round=n, kind="import", task=name, status="importing")
                )
            grouped[n].append(row)
            task.save(row)
            if report not in files:
                continue
            raw = load(report)
            paired = (
                archive in files
                and match_archive_pair(
                    archive, report, request=q, expected_frozen=snapshot
                )[0]
            )
            if raw.get("experiment_id") != uid or not paired:
                issues.append(f"{uid} 战报身份未核实")
                if raw.get("experiment_id") != uid:
                    continue
            matched = bool(
                paired
                and script
                and frozen
                and isinstance(params, dict)
                and digest(encode(params))
                == raw.get("params_sha256")
                == q.get("params_sha256")
            )
            enriched = {**raw, **analyze_lua_report(raw), "config_match": matched}
            row.update(facts(enriched))
            row.update(matched=matched, status="finished" if matched else "unverified")
            if matched and info["goal"] in ("win", "zero-loss"):
                goal = make_plan(
                    None,
                    base={},
                    allow=[],
                    seed=seed,
                    goal=info["goal"],
                    allow_temp_loss=info["allow_temp_loss"],
                )
                row["qualified"] = row["task_met"] = evaluate(goal, row)
            if script:
                editable = task.root / "strategies" / (row["script"] + ".lua")
                if not editable.exists():
                    write(editable, script.read_bytes())
            task.archive(
                row, dict(report=raw, archive=load(archive) if paired else None)
            )
            if uid == selection.get("run_id"):
                if (
                    matched
                    and row["complete"]
                    and all(
                        selection.get(k) == raw.get(k)
                        for k in ("snapshot_sha256", "params_sha256", "script_sha256")
                    )
                ):
                    task.note(
                        dict(
                            kind="select",
                            ref=row["ref"],
                            reason=selection.get("reason"),
                        ),
                        True,
                    )
                else:
                    issues.append("原基准证据不符，未选择")
        if selection and not task.info.get("base"):
            issues.append("未找到可核实的原基准")
        for n, rows in grouped.items():
            task.save_round(
                dict(
                    task=name,
                    round=n,
                    kind="import",
                    status="finished",
                    executed=len(rows),
                    reused=0,
                    wins=sum(bool(r.get("win")) for r in rows),
                    qualified=sum(bool(r.get("qualified")) for r in rows),
                    incomplete=sum(not r.get("complete") for r in rows),
                    stop_reason="imported",
                    goal=info["goal"],
                    allow_temp_loss=info["allow_temp_loss"],
                    seeds=sorted({r["seed"] for r in rows if r["seed"] is not None}),
                    budget=len(rows),
                    base=None,
                    vary={},
                )
            )
        if inventory(source, plans)[0] != files:
            raise ValueError("导入期间原件发生变化，未发布任务")
        task.info.update(imported=True, issues=issues)
        with task.db:
            task.db.executemany(
                "insert into notes values(?)", [(encode(note),) for note in notes]
            )
            task.db.execute("update task set data=?", (encode(task.info),))
        task.refresh()
        if grouped:
            n = max(grouped)
            write(
                task.root / "latest.md",
                (report_text(task.round(n), task.rows(n)) + "\n").encode(),
            )
        write(task.root / "import.json", encode(result))
    task.root.rename(root)
    return result
