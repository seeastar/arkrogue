import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from arkrogue.core.state_access import acquire_runtime_slot, file_lock, state_lease
from arkrogue.assets.deploy.connection import _deploy_boot_config
from arkrogue.assets.manager import AssetManager


class ConcurrencyTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def child(self, code):
        return subprocess.Popen(
            [
                sys.executable,
                "-c",
                "from arkrogue.core.state_access import *; import sys; root=Path(sys.argv[1]); "
                + code,
                str(self.root),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def test_shared_and_exclusive(self):
        with state_lease(self.root, shared=True):
            with self.assertRaises(OSError), state_lease(self.root):
                self.fail()
            for shared in (True, False):
                child = self.child(
                    f"lease=state_lease(root,shared={shared});lease.__enter__()"
                )
                _, error = child.communicate(timeout=10)
                self.assertEqual(child.returncode == 0, shared, error)
        with state_lease(self.root), state_lease(self.root, shared=True):
            child = self.child("lease=state_lease(root,shared=True);lease.__enter__()")
            child.communicate(timeout=10)
            self.assertNotEqual(child.returncode, 0)

    def test_slots_and_file_lock(self):
        with (
            file_lock(self.root / "test.lock"),
            acquire_runtime_slot(self.root) as first,
        ):
            self.assertEqual(first.directory.name, "player")
            child = self.child(
                "slot=acquire_runtime_slot(root);print(slot.__enter__().directory.name,flush=True);lock=file_lock(root/'test.lock');lock.__enter__();print('done')"
            )
            self.assertEqual(child.stdout.readline().strip(), "player-w1")
            with self.assertRaises(subprocess.TimeoutExpired):
                child.wait(0.15)
            with (
                self.assertRaises(RuntimeError),
                acquire_runtime_slot(self.root, max_slots=2),
            ):
                self.fail()
        self.assertEqual(child.communicate(timeout=10)[0].strip(), "done")
        with acquire_runtime_slot(self.root) as again:
            self.assertEqual(first, again)

    def test_concurrent_file_lock_append(self):
        code = """
import json
import time

print("ready", flush=True)
for index in range(12):
    row = json.dumps([worker, index, str(worker) * 8192])
    with file_lock(root / "append.lock"), (root / "rows.jsonl").open("a") as stream:
        stream.write(row[:4096])
        stream.flush()
        time.sleep(0.001)
        print(row[4096:], file=stream)
"""
        with file_lock(self.root / "append.lock"):
            children = [self.child(f"worker={worker}\n" + code) for worker in range(4)]
            for child in children:
                self.assertEqual(child.stdout.readline().strip(), "ready")
        for child in children:
            _, error = child.communicate(timeout=20)
            self.assertEqual(child.returncode, 0, error)
        rows = (self.root / "rows.jsonl").read_text().splitlines()
        self.assertEqual(len(rows), 48)
        records = []
        for line in rows:
            worker, index, payload = json.loads(line)
            self.assertEqual(payload, str(worker) * 8192)
            records.append((worker, index))
        self.assertCountEqual(records, [(w, i) for w in range(4) for i in range(12)])

    def test_boot_copy_and_slot_cleanup(self):
        from hashlib import sha256
        from _winapi import CreateJunction

        manager = AssetManager(state=self.root)
        slot = manager.layout.runtime_slot(1)
        slot.mkdir(parents=True)
        source = self.root / "source"
        raw = b"single-instance=\nother=1\n"
        source.write_bytes(raw)
        target = slot / "boot.config"
        target.hardlink_to(source)
        row = dict(sha256=sha256(raw).hexdigest())
        _deploy_boot_config(source, target, row)
        self.assertEqual(source.read_bytes(), raw)
        self.assertEqual(target.read_bytes(), b"other=1\n")
        self.assertEqual(row["sha256"], sha256(target.read_bytes()).hexdigest())
        (slot / "prepared-resources.json").write_text("{}")
        (slot / "ArkRoguePlayer.exe").touch()
        store = manager.layout.stores / "test"
        store.mkdir(parents=True)
        CreateJunction(str(store), str(slot / "resources"))
        plan = manager.plan_cleanup()
        self.assertIn("runtime/player-w1", plan.targets)
        manager.cleanup(plan)
        self.assertFalse(slot.exists())
        self.assertTrue(store.is_dir())
