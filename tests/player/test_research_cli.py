"""Tests for portable cross-session research directories and CLI commands."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from arkrogue.cli import app as cli_app
from arkrogue.tasks.store import digest, encode, open_task, write
from arkrogue.player.lua_runner import load_lua_script
from arkrogue.player.research_store import (
    ResearchStore,
    append_research_note,
    canonical_params_sha256,
    format_research_summary,
    init_research,
    select_baseline,
    source_fingerprint,
    summarize_research,
)


def _complete_report(
    *,
    run_id: str,
    script_sha: str,
    snap_sha: str,
    params_sha: str | None = None,
    outcome: str = "win",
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
        "outcome": outcome,
        "duration_frames": 300,
        "battle_end_frame": 300,
        "terminal_summary": {
            "frame": 300,
            "outcome": outcome,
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


def _incomplete_report(*, run_id: str, script_sha: str, snap_sha: str) -> dict:
    return {
        **_complete_report(
            run_id=run_id, script_sha=script_sha, snap_sha=snap_sha, outcome="lose"
        ),
        "battle_end_frame": None,
        "terminal_summary": None,
        "snapshots": [
            {
                "frame": 100,
                "tag": "unit_died",
                "state": {"life_point": 8, "temp_life_point": 0, "characters": []},
            }
        ],
    }


class ResearchStoreAndCliTests(unittest.TestCase):
    def test_relocated_research_dir_resumes_without_old_paths(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            old_dir = root / "old_research"
            new_dir = root / "moved_research"
            spec = {"stage": {"id": "ro6_n_1_2"}, "operators": [{"id": "char_a"}]}
            frozen = {
                "stage": {"id": "ro6_n_1_2"},
                "operators": [{"id": "char_a", "skill_index": 0, "module": None}],
                "roguelike": {"seed": 77},
            }
            snap_sha = sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()
            env_v1 = source_fingerprint(
                tool_version="0.2.0rc1",
                adapter_profile="pc-v29-2026-11-22",
                material_version="mat-v1",
                manifest_sha256="1" * 64,
                catalog_sha256="2" * 64,
            )
            env_v2 = {**env_v1, "catalog_sha256": "3" * 64}

            init_research(
                old_dir,
                spec=spec,
                goal="zero_loss",
                hypothesis="首波提前开技能",
                allowed_variables=["column", "skill"],
                source_info=env_v1,
            )
            script = root / "solve.lua"
            script.write_text("function main() end\n", encoding="utf-8")
            script_sha = load_lua_script(script)["sha256"]

            store = ResearchStore(research_dir=old_dir)
            req_ok = store.preregister_run(
                script_path=script,
                frozen=frozen,
                params={"column": 3},
                spec=spec,
                hypothesis="左移一格",
            )
            store.complete_run(
                req_ok["run_id"],
                report=_complete_report(
                    run_id=req_ok["run_id"],
                    script_sha=script_sha,
                    snap_sha=snap_sha,
                    params_sha=canonical_params_sha256({"column": 3}),
                ),
                frozen=frozen,
            )

            req_pending = store.preregister_run(
                script_path=script,
                frozen=frozen,
                params={"column": 4},
                hypothesis="右移待确认",
            )
            store.bind_run(req_pending["run_id"], pid=300, session=2, launch_id="L2")

            select_baseline(
                old_dir,
                req_ok["run_id"],
                reason="完整零损失通关",
                current_environment=env_v1,
            )

            # Copy the entire research directory and remove both old dir and original script.
            shutil.copytree(old_dir, new_dir)
            shutil.rmtree(old_dir)
            script.unlink()

            resumed = summarize_research(new_dir, current_environment=env_v1)
            self.assertEqual(resumed["cache_validity"]["status"], "valid")
            self.assertEqual(resumed["selection"]["run_id"], req_ok["run_id"])
            self.assertTrue(resumed["selection"]["script_available"])
            self.assertEqual(
                resumed["selection"]["replay_capabilities"],
                ["analyze", "replay", "script"],
            )
            copied_script = new_dir / resumed["selection"]["script_copy"]
            self.assertEqual(
                copied_script.read_text(encoding="utf-8"), "function main() end\n"
            )
            self.assertEqual(
                resumed["pending_runs"][0]["run_id"], req_pending["run_id"]
            )
            self.assertEqual(
                resumed["unverified_hypotheses"][0]["hypothesis"], "右移待确认"
            )
            self.assertEqual(resumed["counts"]["zero_loss_wins"], 1)

            request_path = new_dir / "runs" / req_ok["run_id"] / "request.json"
            request = json.loads(request_path.read_bytes())
            self.assertEqual(request["params"], {"column": 3})
            request_path.write_text(
                json.dumps({**request, "params": {}}), encoding="utf-8"
            )
            damaged = summarize_research(new_dir, current_environment=env_v1)
            self.assertTrue(damaged["selection"]["script_available"])
            self.assertNotIn("script", damaged["selection"]["replay_capabilities"])
            self.assertIn("原参数", damaged["selection"]["capability_note"])
            self.assertIn("不可动态复跑", str(damaged["next_actions"]))
            request_path.write_text(json.dumps(request), encoding="utf-8")
            (new_dir / resumed["selection"]["frozen_copy"]).write_text(
                '{"changed": true}', encoding="utf-8"
            )
            damaged = summarize_research(new_dir, current_environment=env_v1)
            self.assertNotIn("script", damaged["selection"]["replay_capabilities"])
            self.assertIn("冻结输入", damaged["selection"]["capability_note"])

            stale = summarize_research(new_dir, current_environment=env_v2)
            self.assertEqual(stale["cache_validity"]["status"], "stale")
            self.assertEqual(
                stale["cache_validity"]["changed_fields"], ["catalog_sha256"]
            )
            self.assertEqual(stale["selection"]["cache_validity"]["status"], "stale")

    def test_legacy_absolute_paths_map_by_hash_and_flag_missing_script(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            research_dir = root / "research"
            init_research(
                research_dir,
                spec={"stage": {"id": "s1"}},
                source_info=source_fingerprint(tool_version="0.2.0rc1"),
            )
            snap_sha = "a" * 64
            script_sha_1 = "b" * 64
            script_sha_2 = "c" * 64

            # Run 1 mapped by run_id, script missing -> analyze/replay only.
            r1_dir = research_dir / "runs" / "hist-1" / "raw"
            r1_dir.mkdir(parents=True)
            (r1_dir / "player-1-1.lua.json").write_text(
                json.dumps(
                    _complete_report(
                        run_id="hist-1", script_sha=script_sha_1, snap_sha=snap_sha
                    )
                ),
                encoding="utf-8",
            )
            # Run 2 mapped by (snapshot_sha256, script_sha256) when ledger row uses a different id.
            r2_dir = research_dir / "runs" / "local-copy" / "raw"
            r2_dir.mkdir(parents=True)
            (r2_dir / "player-2-1.lua.json").write_text(
                json.dumps(
                    _complete_report(
                        run_id="local-copy", script_sha=script_sha_2, snap_sha=snap_sha
                    )
                ),
                encoding="utf-8",
            )
            ledger_rows = [
                {
                    "run_id": "hist-1",
                    "snapshot_sha256": snap_sha,
                    "script_sha256": script_sha_1,
                    "integrity": {"status": "complete"},
                    "goal_losses": {"zero_loss_satisfied": True},
                    "progress": {"outcome": "win"},
                    "report": "/legacy/missing/hist-1.lua.json",
                },
                {
                    "run_id": "legacy-id",
                    "snapshot_sha256": snap_sha,
                    "script_sha256": script_sha_2,
                    "integrity": {"status": "complete"},
                    "goal_losses": {"zero_loss_satisfied": True},
                    "progress": {"outcome": "win"},
                    "report": "/legacy/missing/legacy.lua.json",
                },
            ]
            (research_dir / "experiments.jsonl").write_text(
                "\n".join(json.dumps(row) for row in ledger_rows) + "\n",
                encoding="utf-8",
            )

            selection = select_baseline(
                research_dir, "hist-1", reason="历史归档分析基准"
            )
            self.assertFalse(selection["script_available"])
            self.assertEqual(selection["replay_capabilities"], ["analyze", "replay"])
            self.assertIn("仅可分析/动作回放", selection["capability_note"])

            resumed = summarize_research(research_dir)
            bases = {m["run_id"]: m["basis"] for m in resumed["migrated_refs"]}
            self.assertEqual(bases["hist-1"], "run_id")
            self.assertEqual(bases["legacy-id"], "snapshot_and_script_sha256")
            self.assertEqual(resumed["counts"]["script_missing_runs"], 3)

    def test_select_rejects_incomplete_and_init_rejects_spec_mismatch(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            research_dir = root / "research"
            init_research(research_dir, spec={"stage": {"id": "s1"}})
            with self.assertRaises(ValueError):
                init_research(research_dir, spec={"stage": {"id": "s2"}})
            init_research(research_dir, spec={"stage": {"id": "s2"}}, overwrite=True)

            script = root / "solve.lua"
            script.write_text("function main() end\n", encoding="utf-8")
            script_sha = load_lua_script(script)["sha256"]
            frozen = {
                "stage": {"id": "s2"},
                "operators": [],
                "roguelike": {"seed": 1},
            }
            store = ResearchStore(research_dir=research_dir)
            req = store.preregister_run(script_path=script, frozen=frozen)
            store.complete_run(
                req["run_id"],
                report=_incomplete_report(
                    run_id=req["run_id"], script_sha=script_sha, snap_sha="d" * 64
                ),
                frozen=frozen,
            )
            with self.assertRaises(ValueError):
                select_baseline(research_dir, req["run_id"], reason="不应允许")
            allowed = select_baseline(
                research_dir,
                req["run_id"],
                reason="仅排查",
                allow_incomplete=True,
            )
            self.assertEqual(allowed["integrity_status"], "incomplete")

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
            env = source_fingerprint(tool_version="0.2.0rc1", adapter_profile="test")
            old = init_research(
                source,
                spec=spec,
                goal="zero_loss",
                allowed_variables=["col"],
                source_info=env,
            )
            self.assertEqual(old["task"]["spec_ref"], "sources/spec.json")
            self.assertEqual(old["task"]["allowed_variables"], ["col"])
            legacy = summarize_research(source, current_environment=env)
            self.assertEqual(legacy["cache_validity"]["status"], "unknown")
            self.assertEqual(
                legacy["cache_validity"]["unchecked_fields"],
                ["material_version", "manifest_sha256", "catalog_sha256"],
            )
            self.assertTrue(legacy["next_actions"])
            self.assertTrue((source / "journal.md").is_file())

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

    def test_research_journal_note_supersede_stale_and_recent_rounds(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            research_dir = root / "study"
            moved_dir = root / "moved_study"
            spec_v1 = {"stage": {"id": "ro6_n_1_2"}, "operators": [{"id": "char_a"}]}
            spec_v2 = {
                "stage": {"id": "ro6_n_1_2"},
                "operators": [{"id": "char_a", "skill": 2}],
            }
            frozen = {
                "stage": {"id": "ro6_n_1_2"},
                "operators": [{"id": "char_a", "skill_index": 0, "module": None}],
                "roguelike": {"seed": 7},
            }
            env_v1 = source_fingerprint(
                tool_version="0.2.0rc1",
                adapter_profile="pc-v29-2026-11-22",
                material_version="mat-v1",
                manifest_sha256="1" * 64,
                catalog_sha256="2" * 64,
            )
            env_v2 = {**env_v1, "catalog_sha256": "9" * 64}

            init_res = init_research(
                research_dir, spec=spec_v1, goal="zero_loss", source_info=env_v1
            )
            self.assertEqual(init_res["journal_ref"], "journal.md")
            self.assertTrue((research_dir / "journal.md").is_file())

            script = root / "solve.lua"
            script.write_text("function main() end\n", encoding="utf-8")
            script_sha = load_lua_script(script)["sha256"]
            store = ResearchStore(research_dir=research_dir)
            req_ok = store.preregister_run(script_path=script, frozen=frozen)
            store.complete_run(
                req_ok["run_id"],
                report=_complete_report(
                    run_id=req_ok["run_id"],
                    script_sha=script_sha,
                    snap_sha="a" * 64,
                    outcome="lose",
                ),
                frozen=frozen,
            )
            req_inc = store.preregister_run(script_path=script, frozen=frozen)
            store.complete_run(
                req_inc["run_id"],
                report=_incomplete_report(
                    run_id=req_inc["run_id"],
                    script_sha=script_sha,
                    snap_sha="b" * 64,
                ),
                frozen=frozen,
            )

            # 写入 fact / rejected（含软警告）与校验不存在的 run_id / supersede
            fact_res = append_research_note(
                research_dir,
                kind="fact",
                summary="右路精英防御1800，物理平A收益极低",
                evidence=["brief", "calc"],
                current_environment=env_v1,
            )
            self.assertEqual(fact_res["entry"]["note_id"], "F1")
            self.assertEqual(fact_res["warnings"], [])

            rej_warn = append_research_note(
                research_dir,
                kind="rejected",
                summary="单先锋前压费用断档",
                run_ids=[req_inc["run_id"]],
                current_environment=env_v1,
            )
            self.assertEqual(rej_warn["entry"]["note_id"], "X1")
            self.assertEqual(len(rej_warn["warnings"]), 2)
            self.assertTrue(any("condition" in w for w in rej_warn["warnings"]))
            self.assertTrue(any("incomplete" in w for w in rej_warn["warnings"]))

            with self.assertRaises(ValueError):
                append_research_note(
                    research_dir,
                    kind="fact",
                    summary="引用不存在的运行",
                    run_ids=["nonexistent-run"],
                )
            with self.assertRaises(ValueError):
                append_research_note(
                    research_dir,
                    kind="fact",
                    summary="引用不存在的旧记录",
                    supersedes=["X99"],
                )

            # 凭新前提推翻 X1 并连续写入 8 轮复盘
            reopen_res = append_research_note(
                research_dir,
                kind="round",
                condition="改用投锋回费后重开前压方案",
                problem="此前单先锋费用断档",
                solution="改为投锋快速回费",
                result="第18秒费用充足，首波站稳",
                run_ids=[req_ok["run_id"]],
                supersedes=["X1"],
                current_environment=env_v1,
            )
            self.assertEqual(reopen_res["entry"]["note_id"], "R1")
            self.assertEqual(reopen_res["entry"]["round_number"], 1)

            for idx in range(2, 9):
                res = append_research_note(
                    research_dir,
                    kind="round",
                    problem=f"第{idx}轮问题",
                    solution=f"第{idx}轮方案",
                    result=f"第{idx}轮结论",
                    current_environment=env_v1,
                )
                self.assertEqual(res["entry"]["note_id"], f"R{idx}")
                self.assertEqual(res["entry"]["round_number"], idx)

            journal_md = (research_dir / "journal.md").read_text(encoding="utf-8")
            self.assertIn("`F1`", journal_md)
            self.assertIn("已被 `R1` 推翻/重开", journal_md)
            self.assertIn("第 8 轮", journal_md)

            # 分层防膨胀：默认展示全部有效 fact/rejected + 最近 5 轮
            summary_default = summarize_research(
                research_dir, current_environment=env_v1
            )
            jdoc = summary_default["journal"]
            self.assertEqual(jdoc["counts"]["active_facts"], 1)
            self.assertEqual(jdoc["counts"]["active_rejected"], 0)
            self.assertEqual(jdoc["counts"]["rounds"], 8)
            self.assertEqual(jdoc["counts"]["superseded"], 1)
            self.assertEqual(
                [r["note_id"] for r in jdoc["recent_rounds"]],
                ["R4", "R5", "R6", "R7", "R8"],
            )
            text_resume = format_research_summary(summary_default, resume=True)
            self.assertIn("`F1`", text_resume)
            self.assertNotIn("`X1`", text_resume)
            self.assertIn("`R4`", text_resume)
            self.assertNotIn("`R1`", text_resume)

            # 规格或环境变更后自动标记 stale，且整体迁移后离线可读
            init_research(
                research_dir,
                spec=spec_v2,
                goal="zero_loss",
                source_info=env_v2,
                overwrite=True,
            )
            shutil.copytree(research_dir, moved_dir)
            summary_moved = summarize_research(
                moved_dir, current_environment=env_v2, recent_rounds=3
            )
            self.assertEqual(
                [r["note_id"] for r in summary_moved["journal"]["recent_rounds"]],
                ["R6", "R7", "R8"],
            )
            self.assertTrue(summary_moved["journal"]["active_facts"][0]["stale"])
            self.assertGreaterEqual(summary_moved["journal"]["counts"]["stale"], 1)

    def test_task_note_and_legacy_decision_after_relocation(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            state = root / "state"
            source = root / "study"
            init_research(source, spec={"stage": {"id": "ro6_n_1_2"}})
            decision = append_research_note(
                source,
                kind="rejected",
                condition="右高台无奶单守",
                summary="第35秒被狙击集火击倒",
                evidence=["scout"],
            )
            self.assertEqual(decision["entry"]["note_id"], "X1")
            self.assertEqual(decision["warnings"], [])
            rendered = format_research_summary(summarize_research(source), resume=True)
            self.assertIn("已否决假设（当前有效 1 条", rendered)
            self.assertIn("右高台无奶单守", rendered)

            script = root / "solve.lua"
            script.write_bytes(b"function main() end\n")
            frozen = {
                "roguelike": {"seed": 77},
                "stage": {"id": "ro6_n_1_2"},
                "operators": [{"id": "char_a", "skill_index": 0, "module": None}],
            }
            store = ResearchStore(research_dir=source)
            req = store.preregister_run(
                script_path=script, frozen=frozen, params={"delay": 34}
            )
            uid = req["run_id"]
            store.bind_run(uid, pid=120, session=3)
            report = _complete_report(
                run_id=uid,
                script_sha=req["script_sha256"],
                snap_sha=req["frozen_sha256"],
                params_sha=req["params_sha256"],
            )
            archive = root / "archive.json"
            archive.write_bytes(
                json.dumps(
                    dict(
                        pid=120,
                        session=3,
                        input=frozen,
                        experiment_id=uid,
                        snapshot_sha256=req["frozen_sha256"],
                    )
                ).encode()
            )
            store.complete_run(uid, report=report, frozen=frozen, archive_path=archive)
            select_baseline(source, uid, reason="保留原始开局")
            self._task_cli(state, "import", "study", source, "--json")
            moved = root / "relocated"
            state.rename(moved)
            source.rename(root / "unavailable")
            script.unlink()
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
            init_research(source, spec={"stage": {"id": "ro6_n_1_2"}})
            script = root / "solve.lua"
            script.write_bytes(b"function main() end\n")
            store = ResearchStore(research_dir=source)
            req = store.preregister_run(
                script_path=script,
                frozen={"roguelike": {"seed": 77}},
                params={"delay": 34},
            )
            store.bind_run(req["run_id"], pid=120, session=3)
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

    def test_lesson_verdict_cause_short_runs_and_legacy_journal(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            research_dir = root / "study"
            spec = {"stage": {"id": "ro6_n_1_2"}, "operators": [{"id": "char_a"}]}
            frozen = {
                "stage": {"id": "ro6_n_1_2"},
                "operators": [{"id": "char_a", "skill_index": 0, "module": None}],
                "roguelike": {"seed": 12345},
            }
            init_research(research_dir, spec=spec, goal="zero_loss")

            script = root / "solve.lua"
            script.write_text("function main() end\n", encoding="utf-8")
            script_sha = load_lua_script(script)["sha256"]
            store = ResearchStore(research_dir=research_dir)
            run_ids = []
            for idx in range(5):
                req = store.preregister_run(script_path=script, frozen=frozen)
                store.complete_run(
                    req["run_id"],
                    report=_complete_report(
                        run_id=req["run_id"],
                        script_sha=script_sha,
                        snap_sha=f"{idx}" * 64,
                        outcome="lose",
                    ),
                    frozen=frozen,
                )
                run_ids.append(req["run_id"])

            # 模拟旧格式 journal.jsonl 记录（无 verdict/cause/takeaway 字段）
            legacy_entry = {
                "schema": "arkrogue-research-note-v1",
                "note_id": "R1",
                "kind": "round",
                "created_utc": "2026-12-23T00:00:00+00:00",
                "summary": "旧格式记录",
                "condition": "",
                "problem": "旧轮次问题",
                "solution": "旧轮次方案",
                "result": "旧轮次结果",
                "round_number": 1,
                "supersedes": [],
                "run_ids": run_ids,
                "run_evidence": [
                    {
                        "run_id": rid,
                        "outcome": "lose",
                        "integrity_status": "complete",
                        "zero_loss_satisfied": False,
                    }
                    for rid in run_ids
                ],
                "evidence": [],
                "warnings": [],
                "spec_sha256": None,
                "frozen_sha256": None,
                "environment": None,
            }
            (research_dir / "journal.jsonl").write_text(
                json.dumps(legacy_entry, ensure_ascii=False) + "\n", encoding="utf-8"
            )

            # 整局 lose 但本轮目标 solved，且非 round 传 verdict 报错
            with self.assertRaises(ValueError):
                append_research_note(
                    research_dir,
                    kind="lesson",
                    summary="非法 verdict",
                    verdict="solved",
                )

            round_warn = append_research_note(
                research_dir,
                kind="round",
                problem="只记账不写根因",
                solution="微调站位",
                result="仍败",
            )
            self.assertEqual(round_warn["entry"]["note_id"], "R2")
            self.assertEqual(len(round_warn["warnings"]), 2)
            self.assertTrue(any("--verdict" in w for w in round_warn["warnings"]))
            self.assertTrue(any("--cause" in w for w in round_warn["warnings"]))

            solved_round = append_research_note(
                research_dir,
                kind="round",
                verdict="solved",
                problem="避免召唤物占位阻挡部署",
                solution="把维什戴尔放到最后部署",
                result="五人全部落地，整局仍败于后段",
                cause="占位冲突已解决，后段失守是因为爆发偏晚",
                takeaway="保留维什戴尔后置顺序",
                run_ids=run_ids,
            )
            self.assertEqual(solved_round["entry"]["note_id"], "R3")
            self.assertEqual(solved_round["warnings"], [])

            lesson_res = append_research_note(
                research_dir,
                kind="lesson",
                condition="五人编队含维什戴尔",
                summary="维什戴尔须后于其余四人部署防召唤物占位",
                run_ids=[run_ids[0]],
            )
            self.assertEqual(lesson_res["entry"]["note_id"], "L1")

            journal_md = (research_dir / "journal.md").read_text(encoding="utf-8")
            self.assertIn("已验证有效经验与打法规律", journal_md)
            self.assertIn("`L1`", journal_md)
            self.assertIn("[本轮已解决]", journal_md)
            self.assertIn("实测根因", journal_md)
            self.assertIn("本轮经验", journal_md)
            # 超过 3 个 run_id 使用 8 位短 ID 并折叠为“等 5 场”，不输出完整 32 位哈希
            self.assertIn("等 5 场", journal_md)
            self.assertIn(run_ids[0][:8], journal_md)
            self.assertNotIn(run_ids[0], journal_md)

            summary = summarize_research(research_dir)
            self.assertEqual(summary["journal"]["counts"]["active_lessons"], 1)
            resume_text = format_research_summary(summary, resume=True)
            self.assertIn("已验证有效经验（当前有效 1 条）", resume_text)
            self.assertIn("[本轮已解决]", resume_text)
            self.assertIn("根因：占位冲突已解决", resume_text)
            self.assertIn("经验：保留维什戴尔后置顺序", resume_text)

            # supersede 推翻 L1 后移出有效经验区
            append_research_note(
                research_dir,
                kind="lesson",
                summary="更换站位后无需后置维什戴尔",
                supersedes=["L1"],
            )
            summary_after = summarize_research(research_dir)
            self.assertEqual(
                [
                    item["note_id"]
                    for item in summary_after["journal"]["active_lessons"]
                ],
                ["L2"],
            )


if __name__ == "__main__":
    unittest.main()
