"""Regression cases for task evidence, including ambiguous and missing records."""

from unittest import TestCase

from arkrogue.player.tactical_facts import facts, query
from arkrogue.tasks.presentation import compare, event_text, report_text, summary_text


def report():
    operator = {"id": "char_a", "instance_uid": 7}
    enemy = {"id": "enemy_a", "instance_uid": 9}
    death = {**operator, "kind": "unit_died", "frame": 41, "finish_reason": 2}
    return {
        "schema": "arkrogue-lua-report-v2",
        "config_match": True,
        "outcome": "win",
        "duration_frames": 310,
        "failure_diagnosis": None,
        "snapshots": [
            {
                "frame": 30,
                "state": {
                    "characters": [
                        {**operator, "finish_reason": 0, "hp": 20, "max_hp": 100}
                    ]
                },
            },
            {
                "frame": 41,
                "state": {
                    "characters": [
                        {**operator, "finish_reason": 2, "hp": 0, "max_hp": 100}
                    ]
                },
            },
            {
                "frame": 310,
                "tag": "terminal",
                "state": {"life_point": 3, "temp_life_point": 0},
            },
        ],
        "executed_axis": [
            {"frame": frame, "kind": "skill", "target_id": "char_a"}
            for frame in (1, 300, 301)
        ],
        "events": [
            {**operator, "kind": "unit_deployed", "frame": 0},
            death,
            death.copy(),
            {
                **operator,
                "instance_uid": 8,
                "kind": "unit_withdrawn",
                "frame": 50,
                "finish_reason": 4,
            },
            {**enemy, "kind": "enemy_leaked", "frame": 60},
            {
                "kind": "life_point_changed",
                "frame": 60,
                "delta_life": 0,
                "delta_temp": -1,
                "same_frame_exited_enemies": [enemy],
            },
            {
                "kind": "life_point_changed",
                "frame": 61,
                "delta_life": -2,
                "delta_temp": 0,
            },
            {
                "kind": "life_point_changed",
                "frame": 90,
                "delta_life": 2,
                "delta_temp": 0,
            },
        ],
    }


class TaskEvidenceTests(TestCase):
    def test_life_events_remain_separate_and_derived_anomalies_are_deduplicated(self):
        raw = report()
        result = facts(raw)
        self.assertEqual(
            (result["permanent_loss"], result["permanent_recovered"]), (2, 2)
        )
        self.assertEqual(
            (result["first_temporary_loss"], result["first_permanent_loss"]), (60, 61)
        )
        self.assertEqual(
            (result["errors"], result["operator_deaths"], result["peak_actions"]),
            (0, 1, 2),
        )
        self.assertFalse(result["strict_zero_loss"])
        self.assertEqual(query(raw, event="death", frames=(41, 41))["total"], 1)
        self.assertEqual(
            query(raw, event="first-loss", instance=9)["items"][0]["frame"], 60
        )
        page = query(raw, event="loss", limit=1, offset=1)
        self.assertEqual((page["items"][0]["frame"], page["omitted"]), (61, 1))
        self.assertEqual(
            query(raw, unit="char_a", instance=7, below=0.5)["items"][0][
                "first_observed_below"
            ],
            30,
        )
        self.assertEqual(query(raw, event="hp")["total"], 1)
        self.assertEqual(query(raw, event="trace")["availability"], "not_recorded")

    def test_incomplete_and_aborted_are_independent(self):
        raw = report()
        raw.update(outcome="aborted", aborted={"frame": 310, "reason": "manual"})
        result = facts(raw)
        self.assertTrue(result["complete"])
        self.assertFalse(result["normal"])
        self.assertIsNone(result["win"])
        self.assertIsNone(result["strict_zero_loss"])
        raw["recorder_diagnostics"] = {"error_count": 1}
        result = facts(raw)
        self.assertFalse(result["complete"])
        self.assertIsNone(result["permanent_loss"])
        self.assertIsNone(result["operator_deaths"])
        self.assertEqual(query(raw, event="loss")["availability"], "incomplete")
        self.assertEqual(len(result["deaths"]), 1)

    def test_missing_life_data_is_not_a_clean_win(self):
        raw = report()
        raw["events"] = []
        self.assertTrue(facts(raw)["strict_zero_loss"])
        raw["snapshots"][-1]["state"] = {}
        result = facts(raw)
        self.assertIsNone(result["strict_zero_loss"])
        self.assertIsNone(result["permanent_loss"])
        self.assertEqual(result["availability"]["first_permanent_loss"], "not_recorded")

    def test_missing_temporary_changes_do_not_inherit_zero(self):
        raw = report()
        change = next(e for e in raw["events"] if e.get("delta_temp") == -1)
        change.pop("delta_temp")
        self.assertIsNone(facts(raw)["temporary_loss"])
        view = query(raw, event="death")
        self.assertIn(
            "第 41 帧 char_a（实例 7） 阵亡",
            event_text([dict(view, ref="2.1", seed=123)]),
        )

    def test_text_uses_common_observations_and_missing_seed_stays_in_denominator(self):
        sample = dict(
            facts(report()),
            ref="1.1",
            params={"delay": 33},
            seed=1,
            qualified=False,
            environment="A",
            frozen="A",
            script="A",
        )
        other = dict(sample, ref="1.2", params={"delay": 35}, first_permanent_loss=90)
        summary = dict(task="pot6", round=1, seeds=[1, 2], allow_temp_loss=True)
        rows = [sample, other]
        short = summary_text(summary, rows)
        self.assertEqual(len(short.splitlines()), 3)
        self.assertIn("第 90 帧", short)
        full = report_text(summary, rows)
        self.assertIn("达标 0/2", full)
        self.assertIn("delay=33", full)
        self.assertIn("首次永久扣点晚 29 帧", compare(rows))
        pairs = [
            sample,
            dict(sample, seed=2, first_permanent_loss=55),
            other,
            dict(other, seed=2),
        ]
        self.assertIn("首次永久扣点晚 35 帧", compare(pairs))
        self.assertIn("仅列观测值", compare([sample, dict(other, environment="B")]))
