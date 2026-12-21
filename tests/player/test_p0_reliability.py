"""Regression tests for P0 reliability: v2 reports, integrity, modules, recovery and departures."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arkrogue.core.contracts import validate
from arkrogue.core.errors import DomainError
from arkrogue.player.control import PlayerClient
from arkrogue.player.ledger import history, history_table
from arkrogue.player.lua_runner import (
    format_human_guide,
    load_lua_script,
    read_lua_report,
    validate_lua_report,
)
from arkrogue.player.protocol import PROTOCOL_VERSION, PlayerState
from arkrogue.player.report_analysis import (
    analyze_goal_losses,
    analyze_lua_report,
    classify_departures,
    evaluate_integrity,
    inspect_report,
)
from arkrogue.player.research_store import (
    ResearchStore,
    canonical_params_sha256,
    recover_runs,
)
from arkrogue.player.scout import wait_for_record
from arkrogue.spec.compiler import resolve_module_diagnostics
from arkrogue.spec.configuration_summary import compare_operator_configs


def _make_v2_report(**overrides):
    base = {
        "schema": "arkrogue-lua-report-v2",
        "pid": 100,
        "session": 1,
        "snapshot_sha256": "a" * 64,
        "script_path": "solve.lua",
        "script_sha256": "b" * 64,
        "experiment_id": "exp123",
        "params_sha256": "c" * 64,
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
        "executed_axis": [],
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
    base.update(overrides)
    return base


class IntegrityAndV2SchemaTests(unittest.TestCase):
    def test_v2_schema_and_complete_status(self):
        report = _make_v2_report()
        analysis = analyze_lua_report(report)
        enriched = {**report, **analysis}
        self.assertEqual(validate_lua_report(enriched), "cli/lua-report-v2.schema.json")
        self.assertEqual(analysis["integrity"]["status"], "complete")
        self.assertTrue(analysis["goal_losses"]["zero_loss_satisfied"])

    def test_lua_session_start_optional_fields(self):
        validate(
            "player/lua-session-start.schema.json",
            {
                "schema": "arkrogue-lua-session-start-v1",
                "prepared": "prepared.json",
                "lua_script": {
                    "path": "solve.lua",
                    "sha256": "b" * 64,
                    "experiment_id": "run-001",
                    "params_sha256": "c" * 64,
                    "trace": {
                        "enabled": True,
                        "unit_ids": ["char_4230_mcnist"],
                        "window": [2800, 3200],
                    },
                },
            },
        )

    def test_incomplete_timeline_contradictions_and_no_fake_apm(self):
        report = {
            "schema": "arkrogue-lua-report-v1",
            "pid": 7112,
            "session": 3,
            "snapshot_sha256": "a" * 64,
            "script_path": "solve.lua",
            "script_sha256": "b" * 64,
            "outcome": "lose",
            "duration_frames": 3055,
            "script_error": None,
            "failure_diagnosis": None,
            "executed_axis": [
                {
                    "action_id": "lua_1",
                    "frame": 3661,
                    "seq": 0,
                    "phase": "paused_ui",
                    "kind": "skill",
                    "target_id": "char_a",
                    "instance_uid": 1,
                    "card_uid": 0,
                    "row": None,
                    "col": None,
                    "direction": None,
                    "extra": None,
                    "reason": "",
                }
            ],
            "human_steps": [],
            "events": [
                {"frame": 3038, "kind": "unit_died", "instance_uid": 2, "id": "token_x"}
            ],
            "snapshots": [
                {"frame": 3038, "tag": "unit_died", "state": {"life_point": 8}}
            ],
            "combat_stats": [
                {
                    "friendly": True,
                    "instance_uid": 1,
                    "id": "char_a",
                    "damage_dealt": {
                        "total": 1,
                        "physical": 1,
                        "arts": 0,
                        "true": 0,
                        "elemental": 0,
                        "unknown": 0,
                    },
                    "damage_taken": {
                        "total": 0,
                        "physical": 0,
                        "arts": 0,
                        "true": 0,
                        "elemental": 0,
                        "unknown": 0,
                    },
                    "healing_done": 0,
                    "healing_received": 0,
                    "kills": 0,
                    "recent_hits": [
                        {
                            "frame": 4420,
                            "source_uid": 1,
                            "source_id": "char_a",
                            "damage": 1,
                            "type": "physical",
                        }
                    ],
                }
            ],
        }
        integrity = evaluate_integrity(report)
        self.assertEqual(integrity["status"], "incomplete")
        self.assertIn("missing_terminal", integrity["reasons"])
        self.assertIn("action_after_duration", integrity["reasons"])
        self.assertIn("hit_after_duration", integrity["reasons"])
        self.assertEqual(integrity["missing_ranges"], [[3039, 4420]])
        summary = inspect_report(report, "summary")
        self.assertIsNone(summary["actions_per_minute"])
        self.assertIsNone(summary["goal_losses"]["zero_loss_satisfied"])
        guide = format_human_guide(report)
        self.assertIn("数据不完整", guide)

    def test_read_lua_report_retains_combat_error_as_incomplete(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            script_file = root / "solve.lua"
            script_file.write_text("function main() end\n", encoding="utf-8")
            script = load_lua_script(script_file)
            report = _make_v2_report(
                script_sha256=script["sha256"],
                combat_error="sample combat read error",
            )
            archive = root / "player-100-1-1.json"
            archive.write_text(
                json.dumps(
                    {
                        "pid": 100,
                        "session": 1,
                        "snapshot_sha256": "a" * 64,
                        "experiment_id": "exp123",
                        "input": {"seed": 1},
                    }
                ),
                encoding="utf-8",
            )
            archive.with_suffix(".lua.json").write_text(
                json.dumps(report), encoding="utf-8"
            )
            loaded = read_lua_report(
                {"pid": 100, "session": 1, "record": archive},
                {"seed": 1},
                script,
                experiment_id="exp123",
                params_sha256="c" * 64,
            )
            self.assertEqual(loaded["integrity"]["status"], "incomplete")
            self.assertIn("combat_error", loaded["integrity"]["reasons"])

    def test_recorder_error_marks_incomplete_even_with_terminal_summary(self):
        report = _make_v2_report(
            recorder_diagnostics={
                "first_error": {
                    "frame": 3055,
                    "callback": "SnapshotJson",
                    "unit_uid": 99,
                    "unit_id": "enemy_x",
                    "field": "buffs",
                    "message": "null reference",
                },
                "error_count": 1,
                "skipped_callbacks": {"SnapshotJson": 1},
                "last_tick_frame": 3055,
                "last_snapshot_frame": 3038,
                "terminal_present": True,
                "truncated_sections": [],
            }
        )
        integrity = evaluate_integrity(report)
        self.assertEqual(integrity["status"], "incomplete")
        self.assertIn("recorder_error", integrity["reasons"])


class GoalLossesAndDeparturesTests(unittest.TestCase):
    def test_loss_then_recover_temp_loss_and_same_frame_exits(self):
        report = _make_v2_report(
            events=[
                {
                    "frame": 100,
                    "kind": "enemy_leaked",
                    "instance_uid": 10,
                    "id": "enemy_cloak",
                    "hp": 100,
                    "life_point_before": 8,
                    "temp_life_point_before": 1,
                },
                {
                    "frame": 200,
                    "kind": "enemy_leaked",
                    "instance_uid": 11,
                    "id": "enemy_a",
                    "hp": 10,
                },
                {
                    "frame": 200,
                    "kind": "enemy_leaked",
                    "instance_uid": 12,
                    "id": "enemy_b",
                    "hp": 20,
                },
                {
                    "frame": 200,
                    "kind": "life_point_changed",
                    "before_life": 8,
                    "after_life": 6,
                    "before_temp": 1,
                    "after_temp": 0,
                    "delta_life": -2,
                    "delta_temp": -1,
                    "same_frame_exited_enemies": [
                        {"frame": 200, "instance_uid": 11, "id": "enemy_a"},
                        {"frame": 200, "instance_uid": 12, "id": "enemy_b"},
                    ],
                },
                {
                    "frame": 250,
                    "kind": "life_point_changed",
                    "before_life": 6,
                    "after_life": 8,
                    "before_temp": 0,
                    "after_temp": 0,
                    "delta_life": 2,
                    "delta_temp": 0,
                    "same_frame_exited_enemies": [],
                },
            ]
        )
        losses = analyze_goal_losses(report)
        self.assertEqual(losses["permanent_loss_total"], 2)
        self.assertEqual(losses["recovered_permanent_total"], 2)
        self.assertEqual(losses["net_permanent_change"], 0)
        self.assertEqual(losses["temp_loss_total"], 1)
        self.assertEqual(losses["no_loss_exit_count"], 1)
        self.assertFalse(losses["zero_loss_satisfied"])
        # Same-frame multi-exit preserves candidate list without fabricating single owner.
        self.assertEqual(len(losses["events"][0]["same_frame_exited_enemies"]), 2)

        # Pure shield loss fails default zero_loss, passes allow_temp_loss=True.
        shield_only = _make_v2_report(
            events=[
                {
                    "frame": 120,
                    "kind": "life_point_changed",
                    "before_life": 8,
                    "after_life": 8,
                    "before_temp": 2,
                    "after_temp": 1,
                    "delta_life": 0,
                    "delta_temp": -1,
                    "same_frame_exited_enemies": [],
                }
            ]
        )
        self.assertFalse(analyze_goal_losses(shield_only)["zero_loss_satisfied"])
        self.assertTrue(
            analyze_goal_losses(shield_only, allow_temp_loss=True)[
                "zero_loss_satisfied"
            ]
        )

    def test_departure_categories_collapse_normal_and_keep_operator_death(self):
        report = _make_v2_report(
            executed_axis=[
                {
                    "action_id": "w1",
                    "frame": 180,
                    "seq": 0,
                    "phase": "paused_ui",
                    "kind": "withdraw",
                    "target_id": "char_retreat",
                    "instance_uid": 5,
                    "card_uid": 0,
                    "row": None,
                    "col": None,
                    "direction": None,
                    "extra": None,
                    "reason": "",
                }
            ],
            events=[
                {
                    "frame": 10,
                    "kind": "unit_deployed",
                    "instance_uid": 1,
                    "id": "char_aglna2",
                    "unit_kind": "operator",
                },
                {
                    "frame": 100,
                    "kind": "unit_removed",
                    "instance_uid": 1,
                    "id": "char_aglna2",
                    "unit_kind": "operator",
                    "finish_reason": 11,
                },
                {
                    "frame": 100,
                    "kind": "unit_deployed",
                    "instance_uid": 2,
                    "id": "char_aglna2",
                    "unit_kind": "operator",
                },
                {
                    "frame": 120,
                    "kind": "unit_died",
                    "instance_uid": 3,
                    "id": "token_ghost",
                    "unit_kind": "token",
                    "owner_uid": 2,
                    "finish_reason": 2,
                },
                {
                    "frame": 180,
                    "kind": "unit_withdrawn",
                    "instance_uid": 5,
                    "id": "char_retreat",
                    "unit_kind": "operator",
                    "finish_reason": 4,
                },
                {
                    "frame": 200,
                    "kind": "unit_died",
                    "instance_uid": 2,
                    "id": "char_aglna2",
                    "unit_kind": "operator",
                    "finish_reason": 2,
                },
            ],
        )
        deps = classify_departures(report)
        self.assertEqual(deps["form_switch_or_reborn"], 1)
        self.assertEqual(deps["token_or_trap_removed"], 1)
        self.assertEqual(deps["operator_withdrawn"], 1)
        self.assertEqual(deps["operator_died"], 1)
        default_view = inspect_report(report, "summary")
        self.assertEqual(len(default_view["anomalies"]), 1)
        self.assertEqual(default_view["anomalies"][0]["category"], "operator_died")
        self.assertEqual(default_view["normal_collapsed_count"], 2)
        expanded = inspect_report(report, "summary", include_normal=True)
        self.assertEqual(len(expanded["anomalies"]), 3)


class _FakeCatalog:
    def __init__(self, operators, modules):
        self.data = {"operators": operators, "modules": modules, "templates": {}}


class ModuleResolutionTests(unittest.TestCase):
    def _case(self, raw_row, defaults, selected_mod, phase, level, modules, module_ids):
        catalog = _FakeCatalog(
            {
                "char_x": {
                    "id": "char_x",
                    "base_id": "char_x",
                    "name": "测试干员",
                    "module_ids": module_ids,
                }
            },
            modules,
        )
        op = {
            "id": "char_x",
            "template_id": None,
            "phase": phase,
            "level": level,
            "module": selected_mod,
        }
        return resolve_module_diagnostics(raw_row, defaults, op, catalog)

    def test_module_states(self):
        special_ok = {
            "name": "特限",
            "selectable": True,
            "char_id": "char_x",
            "template_id": None,
            "unlock_phase": 2,
            "unlock_level": 60,
            "max_level": 3,
            "raw": {"isSpecialEquip": True},
            "battle_data": {
                "phases": [
                    {"equipLevel": 3, "parts": [{"validInGameTag": "roguelike"}]}
                ]
            },
        }
        special_other = {
            **special_ok,
            "name": "他主题",
            "battle_data": {
                "phases": [{"equipLevel": 3, "parts": [{"validInGameTag": "sandbox"}]}]
            },
        }
        normal_mod = {
            "name": "常规X",
            "selectable": True,
            "char_id": "char_x",
            "template_id": None,
            "unlock_phase": 2,
            "unlock_level": 60,
            "max_level": 3,
            "raw": {"isSpecialEquip": False},
            "battle_data": {"phases": []},
        }
        # none_available
        res, warn = self._case({}, {}, None, 2, 60, {}, [])
        self.assertEqual(res["status"], "none_available")
        self.assertFalse(warn)
        # excluded_special_by_max
        res, warn = self._case(
            {}, {"module": "max"}, None, 2, 60, {"m_sp": special_ok}, ["m_sp"]
        )
        self.assertEqual(res["status"], "excluded_special_by_max")
        self.assertTrue(warn)
        # other theme special ignored, unlocked_insufficient
        res, warn = self._case(
            {}, {"module": "max"}, None, 2, 60, {"m_ot": special_other}, ["m_ot"]
        )
        self.assertEqual(res["status"], "unlocked_insufficient")
        self.assertFalse(warn)
        # unlocked_insufficient for normal
        res, warn = self._case(
            {}, {"module": "max"}, None, 1, 50, {"m_n": normal_mod}, ["m_n"]
        )
        self.assertEqual(res["status"], "unlocked_insufficient")
        self.assertFalse(warn)
        # explicit disabled
        res, warn = self._case(
            {"module": None},
            {"module": "max"},
            None,
            2,
            60,
            {"m_sp": special_ok},
            ["m_sp"],
        )
        self.assertEqual(res["status"], "disabled")
        self.assertFalse(warn)
        # normal equipped while special excluded by max
        res, warn = self._case(
            {},
            {"module": "max"},
            {"id": "m_n", "level": 3},
            2,
            60,
            {"m_n": normal_mod, "m_sp": special_ok},
            ["m_n", "m_sp"],
        )
        self.assertEqual(res["status"], "equipped")
        self.assertTrue(warn)

    def test_compare_operator_configs(self):
        summary = {
            "operators": [
                {
                    "id": "char_a",
                    "potential": 6,
                    "skill_index": 3,
                    "skill_level": 7,
                    "mastery": 3,
                    "module": {"id": "m1", "level": 3},
                }
            ]
        }
        archive = {
            "input": {
                "operators": [
                    {
                        "id": "char_a",
                        "potential_rank": 5,
                        "skill_index": 2,
                        "skill_level": 10,
                        "module": None,
                    }
                ]
            }
        }
        diff = compare_operator_configs(summary, archive)
        self.assertFalse(diff["matched"])
        self.assertEqual(diff["differences"][0]["differing_fields"], ["module"])

        raw_spec = {
            "defaults": {"potential": 6, "mastery": 3, "module": "max"},
            "operators": [
                {"id": "char_a", "skill": 3},
                {"id": "char_b", "skill": 3, "module": {"id": "m2", "level": 3}},
            ],
        }
        raw_archive = {
            "input": {
                "operators": [
                    {
                        "id": "char_a",
                        "potential_rank": 5,
                        "skill_index": 2,
                        "skill_level": 10,
                        "module": {"id": "m1", "level": 3},
                    },
                    {
                        "id": "char_b",
                        "potential_rank": 5,
                        "skill_index": 2,
                        "skill_level": 10,
                        "module": {"id": "m2", "level": 3},
                    },
                ]
            }
        }
        self.assertTrue(compare_operator_configs(raw_spec, raw_archive)["matched"])


class RecoveryAndTransportTests(unittest.TestCase):
    def _write_pair(
        self,
        directory: Path,
        pid: int,
        session: int,
        script_sha: str,
        frozen: dict,
        *,
        exp_id=None,
        params=None,
    ):
        snap_sha = sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()
        arch_path = directory / f"player-{pid}-999-{session}.json"
        rep_path = arch_path.with_suffix(".lua.json")
        arch = {
            "pid": pid,
            "session": session,
            "snapshot_sha256": snap_sha,
            "input": frozen,
        }
        if exp_id is not None:
            arch["experiment_id"] = exp_id
        rep = _make_v2_report(
            pid=pid,
            session=session,
            snapshot_sha256=snap_sha,
            script_sha256=script_sha,
            experiment_id=exp_id,
            params_sha256=canonical_params_sha256(params)
            if params is not None
            else None,
        )
        arch_path.write_text(json.dumps(arch), encoding="utf-8")
        rep_path.write_text(json.dumps(rep), encoding="utf-8")
        return arch_path, rep_path, snap_sha

    def test_preregister_recover_idempotent_and_concurrent(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            research_dir = root / "research"
            records_dir = root / "records"
            records_dir.mkdir()
            script = root / "solve.lua"
            script.write_text("function main() end\n", encoding="utf-8")
            script_sha = load_lua_script(script)["sha256"]
            frozen = {
                "stage": {"id": "s1"},
                "operators": [{"id": "char_a", "skill_index": 2, "module": None}],
                "roguelike": {"seed": 123},
            }

            store = ResearchStore(research_dir=research_dir)
            # Case 1: interrupted before start receipt
            req_before = store.preregister_run(
                script_path=script, frozen=frozen, params={"a": 1}, hypothesis="before"
            )
            # Case 2: bound and dual files flushed; script overwritten later at original path
            req_ok = store.preregister_run(
                script_path=script, frozen=frozen, params={"a": 2}, hypothesis="ok"
            )
            store.bind_run(req_ok["run_id"], pid=200, session=5, launch_id="L1")
            script.write_text(
                "function main() api.wait_seconds(1) end\n", encoding="utf-8"
            )
            self._write_pair(
                records_dir,
                200,
                5,
                script_sha,
                frozen,
                exp_id=req_ok["run_id"],
                params={"a": 2},
            )
            # Case 3: single file only (archive without lua report)
            single = records_dir / "player-300-999-6.json"
            single.write_text(json.dumps({"pid": 300, "session": 6}), encoding="utf-8")
            # Case 4: orphan same-input different-script (like sample B)
            self._write_pair(records_dir, 400, 7, "d" * 64, frozen, exp_id=None)

            # Concurrent recover calls must produce exactly 1 ledger row for req_ok.
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(
                    pool.map(
                        lambda _: recover_runs(
                            research_dir=research_dir, records_dir=records_dir
                        ),
                        range(2),
                    )
                )
            self.assertTrue(all(r["new_battles_started"] == 0 for r in results))
            entries = history(store.ledger_path, 20)
            ok_entries = [e for e in entries if e["run_id"] == req_ok["run_id"]]
            self.assertEqual(len(ok_entries), 1)
            self.assertIn("无模组", history_table(ok_entries))
            # Case 1 stays pending (missing_archives), Case 3 reported incomplete_pairs, Case 4 reported same_input_different_script.
            last = recover_runs(research_dir=research_dir, records_dir=records_dir)
            self.assertEqual(
                last["missing_archives"][0]["run_id"], req_before["run_id"]
            )
            self.assertEqual(len(last["incomplete_pairs"]), 1)
            orphan = [
                u
                for u in last["unmatched_archives"]
                if u["pid"] == 400 and u["session"] == 7
            ][0]
            self.assertEqual(orphan["relation"], "same_input_different_script")
            self.assertFalse(orphan["params_known"])

    def test_status_retries_transient_but_mutation_never_retries(self):
        calls = []

        def ok_status():
            return {
                "protocol_version": PROTOCOL_VERSION,
                "state": int(PlayerState.EnvironmentReady),
                "state_name": "EnvironmentReady",
                "result": "ok",
                "pid": 1,
                "session": 1,
                "phase": "idle",
                "presentation_complete": False,
                "failure_confirmation_ready": False,
                "next_sequence": 1,
                "stage_id": "",
                "snapshot_sha256": "",
                "last_record_session": 0,
                "last_record": "",
                "request_error": "",
                "record_decision": "unavailable",
                "record_error": "",
                "operation_record": "",
            }

        def flaky_transport(pid, message):
            calls.append(message.strip())
            if len(calls) == 1:
                err = OSError("pipe busy")
                err.winerror = 231
                raise err
            if message.startswith("start"):
                err = OSError("reset")
                err.winerror = 10054
                raise err
            return ok_status()

        client = PlayerClient(1, transport=flaky_transport)
        self.assertEqual(
            client.get_status(base_delay=0.01)["state"],
            int(PlayerState.EnvironmentReady),
        )
        self.assertEqual(calls, ["status", "status"])
        calls.clear()
        with self.assertRaises(OSError):
            client.start_battle(1, 1)
        # Only one preflight status + one start attempt (no mutation retry).
        self.assertEqual(sum(1 for c in calls if c.startswith("start")), 1)

    def test_wait_for_record_recovers_on_disconnect(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            frozen = {"seed": 1}
            self._write_pair(root, 55, 9, "b" * 64, frozen, exp_id="exp-rec")

            def broken_status():
                raise DomainError(
                    "disconnected",
                    code="player.communication_failed",
                    phase="status",
                )

            finished = wait_for_record(
                broken_status,
                55,
                9,
                records_dir=root,
                experiment_id="exp-rec",
                expected_script_sha256="b" * 64,
                expected_frozen=frozen,
                transient_retries=0,
            )
            self.assertTrue(finished["recovered"])
            self.assertEqual(finished["session"], 9)


class P0PolishRegressionTests(unittest.TestCase):
    def test_first_anomaly_frame_ignores_normal_token_and_no_loss_exit(self):
        report = _make_v2_report(
            outcome="lose",
            events=[
                {
                    "frame": 50,
                    "kind": "unit_deployed",
                    "instance_uid": 10,
                    "id": "token_10073_morphs_ghost",
                    "unit_kind": "token",
                },
                {
                    "frame": 80,
                    "kind": "unit_died",
                    "instance_uid": 10,
                    "id": "token_10073_morphs_ghost",
                    "unit_kind": "token",
                    "finish_reason": 2,
                },
                {
                    "frame": 100,
                    "kind": "enemy_leaked",
                    "instance_uid": 20,
                    "id": "enemy_cloak",
                    "hp": 500,
                    "no_life_loss": True,
                },
                {
                    "frame": 200,
                    "kind": "unit_died",
                    "instance_uid": 1,
                    "id": "char_1015_aglna2",
                    "unit_kind": "operator",
                    "finish_reason": 2,
                },
            ],
        )
        analysis = analyze_lua_report(report)
        self.assertEqual(analysis["progress"]["first_anomaly_frame"], 200)

    def test_enemy_exit_cross_frame_loss_and_incomplete_unverified(self):
        # Cross-frame (+1) attribution via same_frame_exited_enemies -> loss_exit
        report_cross = _make_v2_report(
            outcome="lose",
            events=[
                {
                    "frame": 120,
                    "kind": "enemy_leaked",
                    "instance_uid": 77,
                    "id": "enemy_ball",
                    "hp": 100,
                },
                {
                    "frame": 121,
                    "kind": "life_point_changed",
                    "before_life": 8,
                    "after_life": 7,
                    "before_temp": 0,
                    "after_temp": 0,
                    "delta_life": -1,
                    "delta_temp": 0,
                    "same_frame_exited_enemies": [
                        {"frame": 120, "instance_uid": 77, "id": "enemy_ball"}
                    ],
                },
            ],
        )
        analysis_cross = analyze_lua_report(report_cross)
        leak_row = next(
            a for a in analysis_cross["anomalies"] if a["kind"] == "enemy_leaked"
        )
        self.assertEqual(leak_row["category"], "loss_exit")
        self.assertFalse(leak_row["normal"])

        # Incomplete report with enemy_leaked at/after last observed life change -> unverified_exit
        report_inc = _make_v2_report(
            outcome="lose",
            duration_frames=200,
            battle_end_frame=None,
            terminal_summary=None,
            snapshots=[
                {
                    "frame": 100,
                    "tag": "before_exit",
                    "state": {"life_point": 8, "temp_life_point": 0, "characters": []},
                }
            ],
            events=[
                {
                    "frame": 100,
                    "kind": "life_point_changed",
                    "before_life": 8,
                    "after_life": 7,
                    "before_temp": 0,
                    "after_temp": 0,
                    "delta_life": -1,
                    "delta_temp": 0,
                    "same_frame_exited_enemies": [
                        {"frame": 100, "instance_uid": 50, "id": "enemy_a"}
                    ],
                },
                {
                    "frame": 190,
                    "kind": "enemy_leaked",
                    "instance_uid": 51,
                    "id": "enemy_b",
                    "hp": 500,
                },
            ],
        )
        analysis_inc = analyze_lua_report(report_inc)
        self.assertEqual(analysis_inc["integrity"]["status"], "incomplete")
        late_leak = next(
            a
            for a in analysis_inc["anomalies"]
            if a["kind"] == "enemy_leaked" and a["instance_uid"] == 51
        )
        self.assertEqual(late_leak["category"], "unverified_exit")
        self.assertFalse(late_leak["normal"])

    def test_session_result_schema_accepts_optional_experiment_id(self):
        with Path("schemas/player/session-result.schema.json").open(
            encoding="utf-8"
        ) as stream:
            schema = json.load(stream)
        self.assertIn("experiment_id", schema["properties"])
        self.assertNotIn("experiment_id", schema["required"])

    def test_history_table_semantic_columns_and_incomplete_guide_range(self):
        entries = [
            {
                "timestamp": "2026-12-19T00:00:00+00:00",
                "stage": "ro6_e_3_7",
                "mode": "run",
                "hypothesis": "test",
                "operators": [{"id": "char_4230_mcnist", "skill": 3, "module": None}],
                "params": {},
                "progress": {
                    "outcome": "lose",
                    "leaked_count": 18,
                    "died_unit_count": 156,
                    "action_count": 13,
                },
                "integrity": {"status": "incomplete"},
                "goal_losses": {"permanent_loss_total": 4, "temp_loss_total": 1},
                "departure_summary": {"operator_died": 2},
                "report": "runs/a/raw/r.lua.json",
            }
        ]
        table = history_table(entries)
        self.assertIn("耐久损 / 主力倒 / 操作", table)
        self.assertIn("lose (incomplete)", table)
        self.assertIn("4+1(部分) / 2 / 13", table)

        incomplete = _make_v2_report(
            outcome="lose",
            duration_frames=100,
            battle_end_frame=None,
            terminal_summary=None,
            snapshots=[{"frame": 80, "tag": "unit_died", "state": {"life_point": 8}}],
            executed_axis=[
                {
                    "action_id": "lua_1",
                    "frame": 150,
                    "seq": 0,
                    "phase": "paused_ui",
                    "kind": "skill",
                    "target_id": "char_a",
                    "instance_uid": 1,
                    "card_uid": 0,
                    "row": None,
                    "col": None,
                    "direction": None,
                    "extra": None,
                    "reason": "",
                }
            ],
        )
        guide = format_human_guide(incomplete)
        self.assertIn("缺失帧区间", guide)
        self.assertIn("[[81, 150]]", guide)


if __name__ == "__main__":
    unittest.main()
