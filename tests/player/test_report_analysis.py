"""Offline Lua diagnostics for original reports and reports with combat statistics."""

import unittest

from arkrogue.cli.app import _parser
from arkrogue.cli.lua_cmd import _trace_options
from arkrogue.player.report_analysis import diff_reports, inspect_report, progress


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.unit = {"id": "char_a", "instance_uid": 1}
        self.enemy = {"id": "enemy_a", "instance_uid": 2}
        death = {**self.unit, "kind": "unit_died", "frame": 50}
        leak = {**self.enemy, "kind": "enemy_leaked", "frame": 64, "hp": 125.5}
        self.report = {
            "outcome": "lose",
            "duration_frames": 100,
            "events": [
                {**self.unit, "kind": "unit_deployed", "frame": 0},
                {"kind": "script_log", "frame": 47, "message": "ready"},
                death,
                {"kind": "assertion_failed", "frame": 52},
                leak,
            ],
            "executed_axis": [
                {
                    **self.unit,
                    "kind": "deploy",
                    "target_id": "char_a",
                    "frame": 0,
                    "row": 2,
                    "col": 2,
                }
            ],
            "snapshots": [
                {
                    "frame": 47,
                    "state": {
                        "characters": [
                            {
                                **self.unit,
                                "hp": 23,
                                "row": 2,
                                "col": 2,
                                "can_trigger_skill": True,
                            }
                        ],
                        "enemies": [{**self.enemy, "row": 5, "col": 6}],
                    },
                },
                {
                    "frame": 50,
                    "tag": "unit_died",
                    "state": {"characters": [{**self.unit, "hp": 0}]},
                },
                {
                    "frame": 64,
                    "tag": "before_exit",
                    "state": {"enemies": [{**self.enemy, "hp": 125.5}]},
                },
            ],
            "failure_diagnosis": {
                "died_units": [death],
                "leaked_enemies": [leak],
                "action_errors": [{"frame": 43, "kind": "skill"}],
            },
        }

    def test_historical_progress_does_not_double_count_failure_diagnosis(self):
        self.assertEqual(
            progress(self.report),
            {
                "outcome": "lose",
                "duration_frames": 100,
                "leaked_count": 1,
                "loss_exit_count": 0,
                "no_loss_exit_count": 0,
                "operator_death_count": 1,
                "token_death_count": 0,
                "operator_action_count": 1,
                "token_action_count": 0,
                "peak_actions_10s": 1,
                "leaked_total_hp": 125.5,
                "died_unit_count": 1,
                "action_error_count": 1,
                "assertion_failed_count": 1,
                "action_count": 1,
                "first_anomaly_frame": 43,
            },
        )

    def test_summon_ownership_departure_and_peak_window(self):
        token = {"id": "token_a", "instance_uid": 3, "owner_uid": 1}
        report = {
            "events": [
                {**self.unit, "frame": 0, "kind": "unit_deployed"},
                {**token, "frame": 2, "kind": "unit_deployed"},
                {**token, "frame": 10, "kind": "unit_removed", "finish_reason": 6},
            ],
            "executed_axis": [
                {"frame": f, "target_id": "token_a", "kind": "deploy"}
                for f in (0, 299, 300)
            ],
            "combat_stats": [
                {
                    **token,
                    "friendly": True,
                    "damage_dealt": {"total": 42},
                    "damage_taken": {"total": 12},
                    "healing_done": 0,
                }
            ],
        }
        summary = inspect_report(report)
        self.assertEqual(summary["progress"]["peak_actions_10s"], 2)
        self.assertIsNone(summary["progress"]["first_anomaly_frame"])
        role = summary["roster_roles"][0]
        self.assertEqual(role["tokens"]["damage_dealt"]["total"], 42)
        self.assertEqual(role["total"]["damage_taken"]["share"], 1)
        report["events"][-1]["finish_reason"] = 5
        self.assertEqual(progress(report)["first_anomaly_frame"], 10)

    def test_leak_prefers_loss_snapshot_over_other_same_frame_events(self):
        snapshots = self.report["snapshots"]
        old = next(s for s in snapshots if s.get("tag") == "before_exit")
        snapshots.insert(0, {**old, "tag": "other"})
        for tag in ("life_lost", "before_exit", "at_exit"):
            old["tag"] = tag
            self.assertEqual(
                inspect_report(self.report, "leak")["incidents"][0]["at"]["tag"], tag
            )

    def test_incidents_and_combat(self):
        stats = {
            **self.unit,
            "friendly": True,
            "damage_dealt": {"total": 230},
            "damage_taken": {"total": 900},
            "healing_done": 52,
            "recent_hits": [{"frame": 50, "source_uid": 2, "damage": 23}],
        }
        self.report["combat_stats"] = [
            stats,
            {
                **stats,
                **self.enemy,
                "friendly": False,
                "damage_taken_by": [{"amount": 230}],
            },
        ]
        self.assertEqual(progress(self.report)["damage_dealt"], 230)
        self.assertEqual(progress(self.report)["top_damage_unit"]["share"], 1)
        death = inspect_report(self.report, "death")["incidents"][0]
        self.assertEqual(death["before"]["enemies"][0]["distance"], 5)
        self.assertTrue(death["before"]["subject"]["can_trigger_skill"])
        self.assertEqual(death["at"]["subject"]["hp"], 0)
        self.assertIsNone(death["after"]["subject"])
        self.assertEqual(death["combat_stats"]["recent_hits"][0]["damage"], 23)
        leak = inspect_report(self.report, "leak")["incidents"][0]
        self.assertEqual(leak["at"]["subject"]["hp"], 125.5)
        self.assertIsNone(leak["after"])
        self.assertEqual(leak["combat_stats"]["damage_taken_by"], [{"amount": 230}])

    def test_trace_filters(self):
        parser = _parser()

        def parse(*args):
            return _trace_options(
                parser.parse_args(
                    ["lua", "run", "solve.lua", "--spec", "spec.json", *args]
                )
            )

        self.assertIsNone(parse("--no-trace"))
        self.assertEqual(
            parse("--trace-unit", "a", "--trace-unit", "b", "--trace-window", "0-40"),
            {"enabled": True, "unit_ids": ["a", "b"], "window": [0, 40]},
        )
        with self.assertRaises(ValueError):
            parse("--trace-unit", "a", "--trace-window", "40-0")
        with self.assertRaises(ValueError):
            parse("--trace-window", "1-40")

    def test_window_coverage_and_projection(self):
        window = inspect_report(self.report, "window:30-120")
        self.assertEqual(window, inspect_report(self.report, "seconds:1-4"))
        self.assertEqual(window["available_range"], [30, 64])
        self.assertEqual(window["missing_ranges"], [[65, 120]])
        self.assertEqual(window["start_state"]["sampling_source"], "nearest_snapshot")
        self.assertEqual(window["start_state"]["frame"], 47)
        data = inspect_report(
            self.report, "seconds:1-4", fields="events,actions", limit=2, offset=1
        )
        self.assertEqual([r["frame"] for r in data["events"]], [50, 52])
        self.assertEqual(data["pagination"]["totals"], {"events": 4, "actions": 0})
        self.assertNotIn("snapshots", data)
        with self.assertRaises(ValueError):
            inspect_report(self.report, "timeline", fields="typo")
        with self.assertRaises(ValueError):
            inspect_report(self.report, "timeline", offset=-1)

    def test_life_and_optional_trace(self):
        self.report["events"].append(
            {"kind": "life_point_changed", "frame": 64, "delta_temp": -1}
        )
        self.report["attack_trace"] = [
            {**self.unit, "frame": 48, "kind": "attack_started"}
        ]
        life = inspect_report(self.report, "life")["life"][0]
        self.assertEqual(life["state"]["sampling_source"], "exact_frame")
        self.assertEqual(life["delta_temp"], -1)
        self.assertEqual(life["actions"], self.report["executed_axis"])
        self.assertEqual(
            inspect_report(self.report, "unit:1")["attack_trace"],
            self.report["attack_trace"],
        )
        self.report.update(
            snapshots=[],
            terminal_summary={"frame": 100},
            recorder_diagnostics={"truncated_sections": ["attack_trace"]},
        )
        data = inspect_report(self.report, "life")
        self.assertEqual(data["life"][0]["state"]["sampling_source"], "unavailable")
        self.assertIn("missing_terminal_snapshot", data["integrity"]["reasons"])
        self.report["snapshots"] = [{"frame": 100, "tag": "terminal", "state": {}}]
        data = inspect_report(self.report, "life")
        self.assertEqual(data["integrity"]["status"], "complete")
        self.assertIn("attack_trace", data["integrity"]["affected_metrics"])

    def test_window_and_unit_filters(self):
        view = inspect_report(self.report, "window:47-50")
        self.assertEqual(
            [e["kind"] for e in view["events"]], ["script_log", "unit_died"]
        )
        self.assertEqual(len(view["snapshots"]), 2)
        self.assertNotIn("state", view["snapshots"][0])
        self.assertFalse(view["actions"])
        self.assertEqual(
            inspect_report(self.report, "unit:char_a"),
            inspect_report(self.report, "unit:1"),
        )
        with self.assertRaises(ValueError):
            inspect_report(self.report, "window:13-12")

    def test_direction_and_changed_deployment(self):
        a = self.report
        b = {
            **a,
            "events": a["events"][:1],
            "failure_diagnosis": None,
            "executed_axis": [{**a["executed_axis"][0], "col": 1}],
        }
        change = diff_reports(a, b)
        self.assertEqual(change["first_divergence"]["frame"], 0)
        self.assertEqual(change["unit_changes"][0]["b"]["survived"], 1)
        self.assertEqual(change["delta"]["leaked_total_hp"], -125.5)
        self.assertEqual(change["direction"], "improved")
        self.assertEqual(diff_reports(b, a)["direction"], "regressed")
        self.assertEqual(
            diff_reports(a, {**b, "executed_axis": b["executed_axis"] * 2})[
                "direction"
            ],
            "mixed",
        )
