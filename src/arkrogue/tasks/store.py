"""Task-local immutable inputs, round snapshots and recoverable battle records."""

from contextlib import contextmanager, nullcontext
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from uuid import uuid4

from arkrogue.core.files import atomic_output
from arkrogue.core.state_access import file_lock


def encode(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()


def digest(raw):
    return sha256(raw).hexdigest()


def write(path, raw):
    with atomic_output(path, binary=True) as stream:
        stream.write(raw)


def root_for(task_root, name):
    if (
        not re.fullmatch(r"[\w-][\w.-]{0,63}", name)
        or name.endswith(".")
        or re.fullmatch(
            r"con|prn|aux|nul|(?:com|lpt)[0-9¹²³]", name.split(".")[0], re.I
        )
    ):
        raise ValueError("任务短名无效或为 Windows 保留名称")
    root = Path(task_root).absolute() / name
    if root.resolve() != root:
        raise ValueError("任务目录不能通过链接访问")
    return root


@contextmanager
def open_task(task_root, name, *, create=None, writing=False):
    root = root_for(task_root, name)
    if create is not None:
        root.parent.mkdir(parents=True, exist_ok=True)
        with file_lock(root.parent / ".create.lock"):
            if any(p.name.casefold() == name.casefold() for p in root.parent.iterdir()):
                raise ValueError("任务已存在，不能覆盖")
            root.mkdir()
            for folder in ("inputs", "reports", "strategies", "results", "records"):
                (root / folder).mkdir()
    elif not (root / "task.sqlite").is_file():
        raise ValueError(f"找不到任务 {name}")
    with (
        file_lock(root / ".writer.lock", timeout=0)
        if writing or create
        else nullcontext()
    ):
        db = sqlite3.connect(root / "task.sqlite", timeout=10, check_same_thread=False)
        try:
            db.execute("pragma foreign_keys=on")
            if create is not None:
                db.executescript("""
                create table task(data blob not null);
                create table rounds(n integer primary key, request text unique, data blob not null);
                create table runs(id text primary key, n integer references rounds, c integer, seed integer,
                  attempt integer, status text, cache text, data blob, protected text, size integer default 0,
                  checksum text, created integer, unique(n,c,seed,attempt));
                create index cache_idx on runs(cache,status);
                create table notes(data blob);
                pragma user_version=1;
                """)
                with db:
                    db.execute(
                        "insert into task values(?)",
                        (encode(dict(create, id=uuid4().hex, name=name)),),
                    )
            if db.execute("pragma user_version").fetchone()[0] != 1:
                raise ValueError("任务格式版本不受支持")
            if not writing and create is None:
                db.execute("pragma query_only=on")
                db.execute("begin")
            yield Task(root, db)
        finally:
            db.close()


class Task:
    def __init__(self, root, db):
        self.root = root
        self.db = db
        self.info = json.loads(db.execute("select data from task").fetchone()[0])

    @property
    def records(self):
        path = self.root / "records"
        if path.resolve() != path:
            raise ValueError("任务战报目录不能通过链接访问")
        return path

    @property
    def owner_id(self):
        # A copied task keeps its database ID but must use its own Player.
        return digest(encode([self.info["id"], os.path.normcase(str(self.records))]))

    def input(self, raw, suffix=".json"):
        key = digest(raw)
        path = self.path(key, suffix)
        if not path.exists():
            write(path, raw)
        elif digest(path.read_bytes()) != key:
            raise ValueError("已保存的输入损坏")
        return key

    def path(self, key, suffix=".json"):
        if not key or not re.fullmatch("[a-f0-9]{64}", key):
            raise ValueError("缺少有效输入摘要")
        path = self.root / "inputs" / (key + suffix)
        if path.resolve() != path.absolute():
            raise ValueError("输入文件不能通过链接访问")
        return path

    def read(self, key, suffix=".json"):
        raw = self.path(key, suffix).read_bytes()
        if digest(raw) != key:
            raise ValueError("输入内容与摘要不符")
        return raw

    def rounds(self):
        return [
            json.loads(data)
            for (data,) in self.db.execute("select data from rounds order by n")
        ]

    def round(self, n):
        item = self.db.execute("select data from rounds where n=?", (n,)).fetchone()
        if not item:
            raise ValueError(f"找不到轮次 {n}")
        return json.loads(item[0])

    def save_round(self, summary, runs=()):
        with self.db:
            self.db.execute(
                "insert into rounds values(?,?,?) on conflict(n) do update set data=excluded.data",
                (summary["round"], summary.get("request"), encode(summary)),
            )
            if runs:
                self.save_group(runs)

    def save(self, row):
        self.save_group([row])

    def save_group(self, rows):
        with self.db:
            for row in rows:
                self.db.execute(
                    """insert into runs(id,n,c,seed,attempt,status,cache,data,protected,created)
            values(?,?,?,?,?,?,?,?,?,?) on conflict(id) do update set status=excluded.status,data=excluded.data""",
                    (
                        row["run_id"],
                        *map(int, row["ref"].split(".")),
                        row["seed"],
                        row["attempt"],
                        row["status"],
                        row.get("cache"),
                        encode(row),
                        row.get("protected"),
                        time.time_ns(),
                    ),
                )

    def rows(self, ref=None, seed=None, attempt=None, *, pending=False):
        filters = {}
        if ref is not None:
            parts = str(ref).split(".")
            if (
                re.fullmatch(r"[1-9]\d*(?:\.[1-9]\d*)?", str(ref))
                and len(str(ref)) < 19
            ):
                filters.update(zip(("n", "c"), map(int, parts)))
            else:
                filters["id"] = str(ref)
        if seed is not None:
            filters["seed"] = seed
        if attempt is not None:
            filters["attempt"] = attempt
        sql = "select data,protected,size,checksum from runs where " + (
            "status in ('reserved','pending','submitted')" if pending else "1"
        )
        sql += "".join(f" and {k}=?" for k in filters) + " order by n,c,seed,attempt"
        raw_rows = [
            (json.loads(data), protected, size, checksum)
            for data, protected, size, checksum in self.db.execute(
                sql, list(filters.values())
            )
        ]
        source_ids = {row["source"] for row, _, _, _ in raw_rows if row.get("source")}
        source_meta = {}
        if source_ids:
            ordered = sorted(source_ids)
            for start in range(0, len(ordered), 900):
                chunk = ordered[start : start + 900]
                placeholders = ",".join("?" for _ in chunk)
                for sid, s_protected, s_size, s_checksum in self.db.execute(
                    f"select id,protected,size,checksum from runs where id in ({placeholders})",
                    chunk,
                ):
                    source_meta[sid] = (s_protected, s_size, s_checksum)
        rows = []
        for row, protected, size, checksum in raw_rows:
            if row.get("source"):
                protected, size, checksum = source_meta[row["source"]]
            rows.append(
                dict(
                    row,
                    protected=protected,
                    detail="available"
                    if size
                    else "expired"
                    if checksum
                    else "not_recorded",
                )
            )
        return rows

    def require(self, *args):
        rows = self.rows(*args)
        if not rows:
            raise ValueError("未找到指定场次")
        return rows

    def cached(self, key):
        result = self.db.execute(
            "select data from runs where cache=? and status='finished' order by created desc limit 1",
            (key,),
        ).fetchone()
        return json.loads(result[0]) if result else None

    def report_path(self, uid):
        if not re.fullmatch("[0-9a-f]{32}", uid):
            raise ValueError("场次编号无效")
        path = self.root / "reports" / (uid + ".json.gz")
        if path.resolve() != path.absolute():
            raise ValueError("战报不能通过链接访问")
        return path

    def archive(self, row, bundle, *, precompressed=None):
        uid = row["run_id"]
        if precompressed is not None:
            compressed, compressed_digest = precompressed
        else:
            raw = encode(bundle)
            compressed = gzip.compress(raw, compresslevel=5, mtime=0)
            compressed_digest = digest(compressed)
        path = self.report_path(uid)
        if path.exists():
            existing_bytes = path.read_bytes()
            if (
                digest(existing_bytes) != compressed_digest
                and json.loads(gzip.decompress(existing_bytes)) != bundle
            ):
                raise ValueError("已有归档与恢复内容冲突，未覆盖")
        with atomic_output(path, binary=True) as stream:
            stream.write(compressed)
            stream.flush()
            if digest(Path(stream.name).read_bytes()) != compressed_digest:
                raise OSError("压缩战报核验失败")
        with self.db:
            self.db.execute(
                "update runs set data=?,status=?,size=?,checksum=? where id=?",
                (encode(row), row["status"], len(compressed), compressed_digest, uid),
            )

    def bundle(self, row):
        uid = row.get("source") or row["run_id"]
        checksum, size = self.db.execute(
            "select checksum,size from runs where id=?", (uid,)
        ).fetchone()
        if not size:
            raise ValueError("明细已清理或未归档")
        raw = self.report_path(uid).read_bytes()
        if digest(raw) != checksum:
            raise ValueError("战报摘要不符")
        return json.loads(gzip.decompress(raw))

    def protect(self, row, reason):
        with self.db:
            self.db.execute(
                "update runs set protected=coalesce(protected,?) where id=?",
                (reason, row.get("source") or row["run_id"]),
            )

    def note(self, note, protect=False):
        with self.db:
            if note.get("kind") == "select":
                self.info["base"] = note["ref"]
                self.db.execute("update task set data=?", (encode(self.info),))
            if protect:
                for row in self.require(note["ref"]):
                    self.db.execute(
                        "update runs set protected=? where id=?",
                        (note["kind"], row.get("source") or row["run_id"]),
                    )
            self.db.execute("insert into notes values(?)", (encode(note),))

    def resume(self):
        history = []
        for s in self.rounds():
            if s["status"] == "running":
                rows = self.rows(s["round"])
                s.update(
                    executed=sum(
                        r["status"] in ("finished", "submitted") for r in rows
                    ),
                    reused=sum(bool(r.get("reused")) for r in rows),
                    qualified=sum(r.get("qualified") is True for r in rows),
                    reserved=sum(r["status"] in ("reserved", "pending") for r in rows),
                )
            history.append(
                {
                    k: s.get(k)
                    for k in (
                        "round",
                        "kind",
                        "status",
                        "executed",
                        "reused",
                        "qualified",
                        "stop_reason",
                        "reserved",
                        "budget",
                    )
                }
            )
        return dict(
            task=self.info["name"],
            goal=self.info.get("goal"),
            base=self.info.get("base"),
            notes=[
                json.loads(data)
                for (data,) in self.db.execute("select data from notes")
            ],
            pending=[
                {k: r.get(k) for k in ("ref", "seed", "run_id", "status", "error")}
                for r in self.rows(pending=True)
            ],
            history=history,
            issues=self.info.get("issues", []),
        )

    def refresh(self):
        state = self.resume()
        lines = [
            f"# {state['task']}",
            f"基准 {state['base'] or '未选择'}",
            f"待恢复 {len(state['pending'])} 场",
        ]
        for note in state["notes"]:
            lines.append(
                f"- {note.get('ref', '')} {note.get('kind', '')} {note.get('reason') or note.get('summary') or note.get('takeaway') or encode(note).decode()}"
            )
        write(self.root / "summary.md", ("\n\n".join(lines) + "\n").encode())
