"""Account for task storage and reclaim only verified, unprotected report files."""

from contextlib import ExitStack
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3

from arkrogue.core.files import atomic_json
from arkrogue.core.state_access import file_lock
from .store import digest, open_task, root_for


@dataclass(order=True, frozen=True)
class _Report:
    created: int
    task: str
    uid: str
    size: int
    checksum: str
    pending: bool


def _bytes(root):
    if root.is_symlink() or root.is_junction() or not root.is_dir():
        return 0
    total = 0
    for path in root.iterdir():
        if path.is_symlink() or path.is_junction():
            continue
        if path.is_dir():
            total += _bytes(path)
        elif path.is_file():
            total += path.stat().st_size
    return total


def _inventory(task, automatic):
    root, db = task.root, task.db
    if (
        task.info["name"] != root.name
        or (root / "task.sqlite").resolve() != root / "task.sqlite"
    ):
        raise ValueError("任务目录与数据库身份不符")
    unfinished = {
        n
        for n, data in db.execute("select n,data from rounds")
        if json.loads(data).get("status") != "finished"
    }
    pinned = {
        source
        for n, protected, source in db.execute(
            "select n,protected,json_extract(cast(data as text),'$.source') from runs where size=0"
        )
        if source and (protected or n in unfinished)
    }
    pending = {}
    if db.execute("select 1 from sqlite_master where name='report_cleanup'").fetchone():
        pending = dict(db.execute("select id,checksum from report_cleanup"))
    totals = dict(ordinary_bytes=0, protected_bytes=0, excluded_bytes=0)
    candidates = []
    for uid, n, status, protected, size, checksum, created, temporary in db.execute(
        "select id,n,status,protected,size,checksum,created,"
        "json_extract(cast(data as text),'$.temporary') from runs where size>0"
    ):
        if protected:
            totals["protected_bytes"] += size
        elif (
            status != "finished"
            or n in unfinished
            or not checksum
            or uid in pinned
            or temporary
        ):
            totals["excluded_bytes"] += size
        else:
            candidates.append(
                _Report(
                    created,
                    root.name,
                    uid,
                    size,
                    checksum,
                    pending.get(uid) == checksum and not task.report_path(uid).exists(),
                )
            )
            totals["ordinary_bytes"] += size
    if not automatic:
        totals.update(
            records_bytes=_bytes(task.records),
            database_bytes=(root / "task.sqlite").stat().st_size,
            inputs_bytes=_bytes(root / "inputs"),
            strategies_bytes=_bytes(root / "strategies"),
            exports_bytes=_bytes(root / "results"),
            reports_on_disk_bytes=_bytes(root / "reports"),
        )
    return totals, candidates


def _remove(task, item):
    db = task.db
    path = task.report_path(item.uid)
    if path.resolve() != path or path.is_symlink() or path.parent.is_junction():
        raise ValueError("战报路径不在受管目录内")
    row = db.execute(
        "select n,status,protected,size,checksum,data from runs where id=?", (item.uid,)
    ).fetchone()
    if row is None:
        raise ValueError("场次不存在")
    number, status, protected, size, checksum, data = row
    record = json.loads(data)
    if (
        protected
        or status != "finished"
        or task.round(number).get("status") != "finished"
        or record.get("run_id") != item.uid
        or record.get("source")
        or record.get("temporary")
        or (size, checksum) != (item.size, item.checksum)
    ):
        raise ValueError("场次归属、保护状态或归档已变化")
    # Commit the intent before touching the file. A missing file is recoverable
    # only when the previous attempt recorded the same id and digest.
    exists = path.exists()
    if exists:
        stat = path.stat()
        if (
            stat.st_nlink != 1
            or stat.st_size != size
            or digest(path.read_bytes()) != checksum
        ):
            raise ValueError("战报文件归属、大小或摘要不符")
    elif not item.pending:
        raise ValueError("未登记回收的战报缺失")
    with db:
        db.execute(
            "create table if not exists report_cleanup(id text primary key,checksum text not null)"
        )
        db.execute(
            "insert or replace into report_cleanup values(?,?)", (item.uid, checksum)
        )
    # Existing read snapshots hold a shared SQLite lock. Defer instead of
    # deleting a file a reader can still reference as available.
    with db:
        db.execute("begin exclusive")
        if exists:
            current = path.stat()
            if (
                path.resolve() != path
                or current.st_nlink != 1
                or (
                    current.st_dev,
                    current.st_ino,
                    current.st_size,
                    current.st_mtime_ns,
                )
                != (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
            ):
                raise ValueError("回收期间战报文件发生变化")
            path.unlink()
        db.execute("update runs set size=0 where id=?", (item.uid,))
        db.execute("delete from report_cleanup where id=?", (item.uid,))
    return size if exists else 0


def _manage(root, name, apply, budget_mib, automatic, state):
    config = root / "storage.json"
    if name is not None:
        requested = root_for(root, name)
        if not (requested / "task.sqlite").is_file():
            raise ValueError(f"找不到任务 {name}")
        name = requested.resolve().name
    override = budget_mib is not None
    if not override:
        budget_mib = (
            json.loads(config.read_bytes())["budget_mib"] if config.exists() else 2048
        )
    if type(budget_mib) is not int or budget_mib < 0:
        raise ValueError("普通战报容量必须是非负整数 MiB")
    budget = budget_mib * 1024**2
    if override and apply:
        atomic_json(config, dict(budget_mib=budget_mib))
    tasks = {}
    reports = []
    issues = []
    for path in sorted(root.iterdir()) if root.is_dir() else ():
        if not (path / "task.sqlite").is_file():
            continue
        try:
            with open_task(root, path.name) as task:
                totals, items = _inventory(task, automatic)
                tasks[path.name] = totals
                reports.extend(items)
        except (OSError, ValueError, sqlite3.Error) as exc:
            issues.append(dict(task=path.name, error=str(exc)))
    total = sum(item.size for item in reports)
    target = budget * 9 // 10 if total > budget else budget
    remaining = total
    selected = []
    for item in sorted(reports, key=lambda r: (not r.pending, r)):
        if remaining <= target and not item.pending:
            break
        remaining -= item.size
        if name is None or name == item.task:
            selected.append(item)
    released = 0
    if apply:
        for item in selected:
            try:
                with open_task(root, item.task, writing=True) as task:
                    task.db.execute("pragma busy_timeout=0")
                    removed = _remove(task, item)
                released += removed
                total -= item.size
                tasks[item.task]["ordinary_bytes"] -= item.size
                if not automatic:
                    tasks[item.task]["reports_on_disk_bytes"] -= removed
            except (OSError, ValueError, sqlite3.Error) as exc:
                issues.append(dict(task=item.task, run_id=item.uid, error=str(exc)))
    result = dict(
        schema="arkrogue-storage-v1",
        applied=apply,
        budget_mib=budget_mib,
        ordinary_bytes=total,
        over_budget_bytes=max(0, total - budget),
        selected_bytes=sum(item.size for item in selected),
        released_bytes=released,
        issues=issues,
        tasks=tasks if name is None else {name: tasks[name]} if name in tasks else {},
    )
    if not automatic:
        result.update(
            selected=[dict(task=r.task, run_id=r.uid, size=r.size) for r in selected],
            task_records_bytes=sum(t["records_bytes"] for t in tasks.values()),
        )
        if state is not None:
            result.update(
                records_bytes=_bytes(state / "records"),
                materials_bytes=_bytes(state / "materials"),
                cache_bytes=_bytes(state / "cache"),
            )
    return result


def storage(
    task_root, name=None, *, state=None, apply=False, budget_mib=None, automatic=False
):
    """Preview by default. A task filter never authorizes deletion in another task."""
    root = Path(task_root).absolute()
    if root.resolve() != root:
        raise ValueError("任务根目录不能通过链接访问")
    with ExitStack() as locks:
        if apply:
            try:
                locks.enter_context(file_lock(root / ".storage.lock", timeout=0))
            except OSError as exc:
                return dict(
                    schema="arkrogue-storage-v1",
                    applied=False,
                    issues=[dict(error=str(exc))],
                )
        return _manage(root, name, apply, budget_mib, automatic, state)
