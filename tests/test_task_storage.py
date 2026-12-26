import shutil
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from uuid import uuid4

from arkrogue.core.runtime_paths import PROGRAM, resolve_task_root
from arkrogue.tasks.storage import storage
from arkrogue.tasks.store import open_task


class StorageTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name).resolve()

    def create(self, name):
        with open_task(self.state, name, create={"goal": "win"}) as task:
            task.save_round({"round": 1, "status": "finished"})
            task.save_round({"round": 2, "status": "running"})
            task.input(b"return 1", ".lua")
            for ref in ("1.1", "1.2", "2.1"):
                row = dict(
                    run_id=uuid4().hex,
                    status="finished",
                    ref=ref,
                    seed=10,
                    attempt=1,
                    facts={"win": True},
                )
                task.save(row)
                task.archive(row, {"number": ref})
            task.note(dict(kind="select", ref="1.2"), protect=True)
            return task.report_path(task.require("1.1")[0]["run_id"])

    def test_program_default_and_explicit_root(self):
        self.assertEqual(resolve_task_root(), PROGRAM / ".local" / "tasks")
        self.assertEqual(resolve_task_root("custom"), Path.cwd() / "custom")
        self.assertEqual(resolve_task_root(self.state), self.state)

    def test_copied_task_has_independent_locks_player_and_budget(self):
        original = self.create("same")
        other = self.state / "another-root"
        shutil.copytree(self.state / "same", other / "same")
        with (
            open_task(self.state, "same", writing=True) as a,
            open_task(other, "same", writing=True) as b,
        ):
            self.assertEqual(a.info["id"], b.info["id"])
            self.assertNotEqual(a.owner_id, b.owner_id)
            (b.records / "pending.json").write_bytes(b"{}")
        result = storage(other, apply=True, budget_mib=0)
        self.assertEqual(result["task_records_bytes"], 2)
        self.assertFalse((other / original.relative_to(self.state)).exists())
        self.assertTrue(original.is_file())
        self.assertEqual(storage(self.state)["budget_mib"], 2048)
        self.assertEqual(storage(self.state)["task_records_bytes"], 0)

    def test_preview_global_budget_filter_and_protected_evidence(self):
        one, two = self.create("one"), self.create("two")
        preview = storage(self.state, budget_mib=0)
        self.assertEqual([r["task"] for r in preview["selected"]], ["one", "two"])
        self.assertTrue(one.exists() and two.exists())
        self.assertEqual(storage(self.state)["budget_mib"], 2048)
        result = storage(self.state, "one", apply=True, budget_mib=0)
        self.assertFalse(result["issues"])
        self.assertTrue(result["released_bytes"])
        self.assertFalse(one.exists())
        self.assertTrue(two.exists())
        self.assertEqual(
            storage(self.state, apply=True, automatic=True)["ordinary_bytes"], 0
        )
        self.assertFalse(two.exists())
        with open_task(self.state, "one") as task:
            expired = task.require("1.1")[0]
            self.assertEqual(expired["detail"], "expired")
            self.assertTrue(expired["facts"]["win"])
            self.assertEqual(task.bundle(task.require("1.2")[0]), {"number": "1.2"})
            self.assertEqual(task.bundle(task.require("2.1")[0]), {"number": "2.1"})
            self.assertTrue(list((task.root / "inputs").iterdir()))

    def test_changed_file_and_busy_task_are_not_removed(self):
        one, two = self.create("one"), self.create("two")
        one.write_bytes(bytes(one.stat().st_size))
        with open_task(self.state, "two", writing=True):
            result = storage(self.state, apply=True, budget_mib=0)
        self.assertEqual(len(result["issues"]), 2)
        self.assertTrue(one.exists() and two.exists())

    def test_unfinished_round_pins_reused_source_until_completion(self):
        source = self.create("one")
        with open_task(self.state, "one", writing=True) as task:
            task.save(
                dict(
                    run_id=uuid4().hex,
                    source=source.name.split(".")[0],
                    ref="2.2",
                    status="reused",
                    attempt=1,
                    seed=10,
                )
            )
        self.assertEqual(
            storage(self.state, apply=True, budget_mib=0)["released_bytes"], 0
        )
        self.assertTrue(source.exists())
        with open_task(self.state, "one", writing=True) as task:
            task.save_round({"round": 2, "status": "finished"})
            task.note(dict(kind="select", ref="2.2"), protect=True)
        storage(self.state, apply=True)
        self.assertTrue(source.exists())

    def test_active_read_and_interrupted_unlink(self):
        one = self.create("one")
        with open_task(self.state, "one") as task:
            row = task.require("1.1")[0]
            result = storage(self.state, apply=True, budget_mib=0)
            self.assertTrue(result["issues"])
            self.assertEqual(task.bundle(row), {"number": "1.1"})
        # Reproduce the durable state immediately after unlink but before commit.
        with sqlite3.connect(one.parent.parent / "task.sqlite") as db:
            db.execute(
                "create table if not exists report_cleanup(id text primary key,checksum text not null)"
            )
            db.execute(
                "insert or replace into report_cleanup select id,checksum from runs where id=?",
                (row["run_id"],),
            )
        db.close()
        one.unlink()
        result = storage(self.state, apply=True)
        self.assertEqual(result["released_bytes"], 0)
        self.assertFalse(result["issues"])
        with open_task(self.state, "one") as task:
            self.assertEqual(task.require("1.1")[0]["detail"], "expired")
        self.assertEqual(storage(self.state)["selected"], [])
