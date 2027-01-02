"""Regression tests for the native archive and Lua report boundary."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4

from arkrogue.app.task_execution import paired
from arkrogue.tasks.store import digest, encode, open_task, write


class TaskArchiveTests(TestCase):
    def test_lua_abort_preserves_native_outcome_and_requires_bound_evidence(self):
        with TemporaryDirectory() as folder:
            state = Path(folder).resolve()
            with open_task(state, "stage", create={"goal": "win"}) as task:
                snapshot = {"roguelike": {"seed": 12345}}
                params = {"delay": 35}
                uid = uuid4().hex
                script = task.input(b"return", ".lua")
                row = dict(
                    run_id=uid,
                    ref="1.1",
                    pid=101,
                    session=7,
                    params=params,
                    actual=script,
                    frozen=task.input(encode(snapshot)),
                )
                binding = dict(
                    pid=101, session=7, experiment_id=uid, snapshot_sha256="a" * 64
                )
                archive = dict(binding, input=snapshot, outcome="user_ended")
                report = dict(
                    binding,
                    script_sha256=script,
                    params_sha256=digest(encode(params)),
                    outcome="aborted",
                    aborted=dict(frame=4901, reason="arkr:cutoff:4900"),
                )
                path = task.records / "player-101-1-7.json"
                write(path, encode(archive))
                write(path.with_suffix(".lua.json"), encode(report))
                self.assertEqual(paired(task, row, path), (archive, report))
                outside = state / "records" / path.name
                write(outside, encode(archive))
                write(outside.with_suffix(".lua.json"), encode(report))
                with self.assertRaisesRegex(ValueError, "当前任务目录"):
                    paired(task, row, outside)
                for change in (
                    dict(aborted=None),
                    dict(outcome="win"),
                    dict(session=8),
                    dict(params_sha256=None),
                    dict(experiment_id=None),
                ):
                    with self.subTest(change=change), self.assertRaises(ValueError):
                        write(path.with_suffix(".lua.json"), encode(report | change))
                        paired(task, row, path)
