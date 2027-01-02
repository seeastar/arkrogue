"""Test task recovery and importing archived runs through the CLI."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from arkrogue.cli import app as cli_app
from arkrogue.tasks.store import digest, encode, open_task, write


def _write_legacy_task(source, spec, **options):
    write(source / "sources" / "spec.json", encode(spec))
    write(
        source / "task.json", encode(dict(spec_sha256=digest(encode(spec)), **options))
    )


def _write_legacy_run(source, frozen):
    uid = uuid4().hex
    folder = source / "runs" / uid
    script = b"function main() end\n"
    params = {"delay": 34}
    request = dict(
        run_id=uid,
        experiment_id=uid,
        binding=dict(pid=120, session=3),
        script_sha256=digest(script),
        frozen_sha256=digest(encode(frozen)),
        params=params,
        params_sha256=digest(encode(params)),
        report_ref=f"runs/{uid}/raw/player.lua.json",
        archive_ref=f"runs/{uid}/raw/player.json",
    )
    write(folder / "request.json", encode(request))
    write(folder / "solve.lua", script)
    write(folder / "frozen.json", encode(frozen))
    return request


def _complete_report(
    *,
    run_id: str,
    script_sha: str,
    snap_sha: str,
    params_sha: str,
) -> dict:
    return {
        "schema": "arkrogue-lua-report-v2",
        "pid": 120,
        "session": 3,
        "snapshot_sha256": snap_sha,
        "script_path": "solve.lua",
        "script_sha256": script_sha,
        "experiment_id": run_id,
        "params_sha256": params_sha,
        "outcome": "win",
        "duration_frames": 300,
        "battle_end_frame": 300,
        "terminal_summary": {
            "frame": 300,
            "outcome": "win",
            "life_point": 8,
            "temp_life_point": 0,
            "max_life_point": 8,
            "remaining_enemies": 0,
            "snapshot_captured": True,
        },
        "recorder_diagnostics": {
            "first_error": None,
            "error_count": 0,
            "skipped_callbacks": {},
            "last_tick_frame": 300,
            "last_snapshot_frame": 300,
            "terminal_present": True,
            "truncated_sections": [],
        },
        "script_error": None,
        "failure_diagnosis": None,
        "executed_axis": [
            {
                "action_id": "a1",
                "frame": 60,
                "seq": 1,
                "phase": "paused_ui",
                "kind": "deploy",
                "target_id": "char_a",
                "instance_uid": 1,
                "card_uid": 1,
                "row": 1,
                "col": 2,
                "direction": "right",
                "extra": None,
                "reason": "开局站位",
            }
        ],
        "human_steps": [],
        "events": [],
        "snapshots": [
            {
                "frame": 0,
                "tag": "start",
                "state": {"life_point": 8, "temp_life_point": 0, "characters": []},
            },
            {
                "frame": 300,
                "tag": "terminal",
                "state": {"life_point": 8, "temp_life_point": 0, "characters": []},
            },
        ],
    }


class TaskCliTests(unittest.TestCase):
    def _task_cli(self, task_root, *args, success=True):
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = cli_app.main(
                [
                    "--state",
                    str(task_root.parent / "runtime"),
                    "--task-root",
                    str(task_root),
                    *map(str, args),
                ]
            )
        if not success:
            self.assertNotEqual(code, 0)
            return errors.getvalue()
        self.assertEqual(code, 0, errors.getvalue())
        if "--json" in args:
            return json.loads(output.getvalue())
        return output.getvalue()

    def test_read_only_task_lock_does_not_redirect_writes_to_state(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve() / "custom"
            with open_task(root, "stage", create={"goal": "win"}) as task:
                lock = task.root / ".writer.lock"
            lock.chmod(0o444)
            try:
                error = self._task_cli(root, "recover", "stage", success=False)
                self.assertIn("--task-root", error)
                self.assertFalse((root.parent / "runtime" / "tasks").exists())
                self.assertFalse((task.root / "summary.md").exists())
            finally:
                lock.chmod(0o666)

    def test_recover_uses_only_task_records_and_preserves_invalid_pairs(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve() / "custom"
            uid = uuid4().hex
            snapshot = {"roguelike": {"seed": 12345}}
            with open_task(root, "stage", create={"goal": "win", "allow": []}) as task:
                script = task.input(b"return", ".lua")
                task.save_round(
                    dict(
                        round=1,
                        status="interrupted",
                        kind="try",
                        goal="win",
                        allow_temp_loss=False,
                        options={},
                        plan=None,
                        params={},
                        default_seed=12345,
                    )
                )
                task.save(
                    dict(
                        run_id=uid,
                        ref="1.1",
                        pid=120,
                        session=3,
                        params={},
                        seed=12345,
                        attempt=1,
                        status="submitted",
                        actual=script,
                        script=script,
                        frozen=task.input(encode(snapshot)),
                    )
                )
                path = task.records / "player-120-1-3.json"
            report = _complete_report(
                run_id=uid,
                script_sha=script,
                snap_sha="a" * 64,
                params_sha=digest(encode({})),
            )
            archive = dict(
                pid=120,
                session=3,
                experiment_id=uid,
                snapshot_sha256="a" * 64,
                input=snapshot,
                outcome="win",
            )
            external = root.parent / "runtime" / "records" / path.name
            write(external, encode(archive))
            write(external.with_suffix(".lua.json"), encode(report))
            write(path, encode(archive))
            raw = path.with_suffix(".lua.json")
            write(raw, encode(report | {"session": 4}))
            self._task_cli(root, "recover", "stage", "--json", success=False)
            pending = self._task_cli(root, "resume", "stage", "--json")
            self.assertEqual(pending["pending"][0]["run_id"], uid)
            self.assertEqual(pending["pending"][0]["error"], "未找到唯一匹配归档")
            self.assertTrue(path.exists() and raw.exists())
            write(raw, encode(report))
            done = self._task_cli(root, "recover", "stage", "--json")
            self.assertEqual(done["pending"], [])
            self.assertFalse(path.exists() or raw.exists())
            self.assertTrue(
                external.exists() and external.with_suffix(".lua.json").exists()
            )
            with open_task(root, "stage") as task:
                self.assertEqual(task.bundle(task.require("1.1")[0])["report"], report)

    def test_task_import_and_resume_without_materials(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            state = root / "data"
            source = root / "study"
            spec = {"stage": {"id": "ro6_n_1_2"}}
            env = dict(tool_version="0.2.0rc1", adapter_profile="test")
            _write_legacy_task(
                source,
                spec,
                goal="zero_loss",
                allowed_variables=["col"],
                environment=env,
            )

            def originals():
                return {
                    path.relative_to(source): path.read_bytes()
                    for path in source.rglob("*")
                    if path.is_file()
                }

            before = originals()
            preview = self._task_cli(
                state, "import", "pot6", source, "--preview", "--json"
            )
            self.assertFalse((state / "pot6").exists())
            self.assertEqual(
                preview, self._task_cli(state, "import", "pot6", source, "--json")
            )
            self.assertEqual(
                self._task_cli(state, "import", "pot6", source, "--json")["added"], 0
            )
            self.assertEqual(before, originals())
            status = self._task_cli(state, "resume", "pot6", "--json")
            self.assertEqual(status["goal"], "zero-loss")
            self.assertIsNone(status["base"])
            with open_task(state, "pot6") as task:
                self.assertEqual(task.info["environment"], env)
                self.assertEqual(task.info["allow"], ["col"])
                self.assertEqual(json.loads(task.read(task.info["spec"])), spec)
                self.assertTrue((task.root / "summary.md").is_file())
            (source / "sources" / "spec.json").write_bytes(b"{}")
            self.assertTrue(
                self._task_cli(state, "import", "pot6", source, success=False)
            )
            self.assertEqual(status, self._task_cli(state, "resume", "pot6", "--json"))

    def test_task_note_and_legacy_decision_after_relocation(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            state = root / "state"
            source = root / "study"
            _write_legacy_task(source, {"stage": {"id": "ro6_n_1_2"}})
            decision = dict(
                note_id="X1",
                kind="rejected",
                condition="右高台无奶单守",
                summary="第35秒被狙击集火击倒",
                evidence=["scout"],
            )
            write(source / "journal.jsonl", encode(decision) + b"\n")
            frozen = {
                "roguelike": {"seed": 77},
                "stage": {"id": "ro6_n_1_2"},
                "operators": [{"id": "char_a", "skill_index": 0, "module": None}],
            }
            req = _write_legacy_run(source, frozen)
            uid = req["run_id"]
            report = _complete_report(
                run_id=uid,
                script_sha=req["script_sha256"],
                snap_sha=req["frozen_sha256"],
                params_sha=req["params_sha256"],
            )
            archive = dict(
                pid=120,
                session=3,
                input=frozen,
                experiment_id=uid,
                snapshot_sha256=req["frozen_sha256"],
            )
            selection = dict(
                run_id=uid,
                reason="保留原始开局",
                snapshot_sha256=req["frozen_sha256"],
                script_sha256=req["script_sha256"],
                params_sha256=req["params_sha256"],
            )
            write(source / req["archive_ref"], encode(archive))
            write(source / req["report_ref"], encode(report))
            write(source / "selection.json", encode(selection))
            self._task_cli(state, "import", "study", source, "--json")
            moved = root / "relocated"
            state.rename(moved)
            source.rename(root / "unavailable")
            first = self._task_cli(moved, "resume", "study", "--json")
            self.assertEqual(first["base"], "1.1")
            self.assertEqual(first["notes"][-1]["note_id"], "X1")
            self.assertEqual(first["notes"][-1]["condition"], "右高台无奶单守")
            with open_task(moved, "study") as task:
                row = task.require(first["base"])[0]
                self.assertTrue(row["protected"])
                self.assertTrue(row["matched"])
                self.assertEqual(task.bundle(row)["report"], report)
                self.assertEqual(
                    task.read(row["script"], ".lua"), b"function main() end\n"
                )
                self.assertEqual(json.loads(task.read(row["frozen"])), frozen)
            note = self._task_cli(
                moved,
                "note",
                "study",
                "1",
                "--kind",
                "rejected",
                "--condition",
                "先锋不撤退",
                "--reason",
                "后续费用不足",
                "--json",
            )
            self.assertEqual(note["kind"], "rejected")
            self.assertEqual(note["condition"], "先锋不撤退")
            self.assertTrue(
                self._task_cli(
                    moved,
                    "note",
                    "study",
                    "99",
                    "--reason",
                    "无对应轮次",
                    success=False,
                )
            )
            resumed = self._task_cli(moved, "resume", "study", "--json")
            self.assertEqual(resumed["base"], first["base"])
            self.assertEqual(resumed["notes"], [*first["notes"], note])
            summary = self._task_cli(moved, "resume", "study")
            self.assertIn("先锋不撤退", summary)
            self.assertIn("后续费用不足", summary)

    def test_missing_legacy_pair_stays_unverified_and_cannot_be_selected(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            source = root / "study"
            state = root / "state"
            _write_legacy_task(source, {"stage": {"id": "ro6_n_1_2"}})
            _write_legacy_run(source, {"roguelike": {"seed": 77}})
            result = self._task_cli(state, "import", "study", source, "--json")
            self.assertTrue(any("缺少配对归档" in issue for issue in result["issues"]))
            self.assertTrue(
                self._task_cli(
                    state,
                    "select",
                    "study",
                    "1.1",
                    "--reason",
                    "缺少证据",
                    success=False,
                )
            )
            status = self._task_cli(state, "resume", "study", "--json")
            self.assertIsNone(status["base"])
            self.assertEqual(status["pending"], [])
            self.assertEqual(status["issues"], result["issues"])
            with open_task(state, "study") as task:
                row = task.require("1.1")[0]
                self.assertEqual(row["status"], "unverified")
                self.assertIsNone(row["qualified"])
                self.assertEqual(row["detail"], "not_recorded")
