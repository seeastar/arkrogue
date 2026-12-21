"""Unit tests for Lua report schema, human guide formatting, jitter, and verification."""

import json
from pathlib import Path
import random
import tempfile
import unittest

from arkrogue.core.contracts import validate
from arkrogue.core.errors import DomainError
from arkrogue.player.lua_runner import (
    analyze_lua_report,
    compile_replay_lua,
    first_divergence_frame,
    format_human_guide,
    jitter_executed_axis,
    wrap_script_with_jitter,
    load_lua_script,
    read_lua_report,
    summarize_verification,
)


class LuaRunnerTests(unittest.TestCase):
    def setUp(self):
        self.digest = "a" * 64
        self.script_sha = "b" * 64
        self.executed_axis = [
            {
                "action_id": "lua_1",
                "frame": 90,
                "seq": 0,
                "phase": "paused_ui",
                "kind": "deploy",
                "target_id": "char_123_fang",
                "instance_uid": 101,
                "card_uid": 11,
                "row": 3,
                "col": 4,
                "direction": "right",
                "extra": None,
                "reason": "开局堵门",
            },
            {
                "action_id": "lua_2",
                "frame": 210,
                "seq": 0,
                "phase": "paused_ui",
                "kind": "skill",
                "target_id": "char_123_fang",
                "instance_uid": 101,
                "card_uid": 0,
                "row": None,
                "col": None,
                "direction": None,
                "extra": None,
                "reason": "回费",
            },
            {
                "action_id": "lua_3",
                "frame": 300,
                "seq": 0,
                "phase": "paused_ui",
                "kind": "withdraw",
                "target_id": "char_123_fang",
                "instance_uid": 101,
                "card_uid": 0,
                "row": None,
                "col": None,
                "direction": None,
                "extra": None,
                "reason": "腾部署位",
            },
            {
                "action_id": "lua_4",
                "frame": 330,
                "seq": 0,
                "phase": "paused_ui",
                "kind": "interact_device",
                "target_id": "trap_001_box",
                "instance_uid": 205,
                "card_uid": 0,
                "row": 4,
                "col": 6,
                "direction": None,
                "extra": None,
                "reason": "启动机关",
            },
        ]
        self.report = {
            "schema": "arkrogue-lua-report-v1",
            "pid": 42,
            "session": 2,
            "snapshot_sha256": self.digest,
            "script_path": "strategy.lua",
            "script_sha256": self.script_sha,
            "outcome": "win",
            "duration_frames": 600,
            "script_error": None,
            "failure_diagnosis": None,
            "executed_axis": self.executed_axis,
            "human_steps": [
                {
                    "frame": 90,
                    "time_seconds": 3.0,
                    "action": "deploy",
                    "target_id": "char_123_fang",
                    "row": 3,
                    "col": 4,
                    "direction": "right",
                    "reason": "开局堵门",
                },
                {
                    "frame": 210,
                    "time_seconds": 7.0,
                    "action": "skill",
                    "target_id": "char_123_fang",
                    "row": None,
                    "col": None,
                    "direction": None,
                    "reason": "回费",
                },
            ],
            "events": [],
            "snapshots": [],
        }

    def test_schemas_validate_and_reject_invalid(self):
        validate("cli/lua-report.schema.json", self.report)
        validate(
            "player/lua-session-start.schema.json",
            {
                "schema": "arkrogue-lua-session-start-v1",
                "prepared": "prepared.json",
                "lua_script": {
                    "path": "strategy.lua",
                    "sha256": self.script_sha,
                    "max_instructions_per_tick": 200000,
                },
            },
        )
        broken = json.loads(json.dumps(self.report))
        broken["outcome"] = "invalid_outcome"
        with self.assertRaises(DomainError):
            validate("cli/lua-report.schema.json", broken)

    def test_read_lua_report_verifies_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            script_file = root / "strat.lua"
            script_file.write_text("function main() end\n", encoding="utf-8")
            script_meta = load_lua_script(script_file)

            report = {**self.report, "script_sha256": script_meta["sha256"]}
            archive_path = root / "battle.json"
            archive_path.write_text(
                json.dumps(
                    {
                        "pid": 42,
                        "session": 2,
                        "snapshot_sha256": self.digest,
                        "input": {"seed": 7},
                    }
                ),
                encoding="utf-8",
            )
            archive_path.with_suffix(".lua.json").write_text(
                json.dumps(report), encoding="utf-8"
            )
            finished = {"pid": 42, "session": 2, "record": archive_path}
            loaded = read_lua_report(finished, {"seed": 7}, script_meta)
            self.assertEqual(loaded["outcome"], "win")
            with self.assertRaises(ValueError):
                read_lua_report(finished, {"seed": 8}, script_meta)

    def test_format_human_guide(self):
        guide = format_human_guide(self.report, names={"char_123_fang": "芬"})
        self.assertIn("在 `(3, 4)` 朝右部署 **芬**", guide)
        self.assertIn("开启/切换 **芬** 技能", guide)
        self.assertIn("`00:03`", guide)
        self.assertIn("开局堵门", guide)

    def test_jitter_preserves_monotonic_frames_and_bounds(self):
        rng = random.Random(123)
        jittered = jitter_executed_axis(self.executed_axis, jitter_frames=5, rng=rng)
        self.assertEqual(len(jittered), len(self.executed_axis))
        for prev, curr in zip(jittered, jittered[1:]):
            self.assertLessEqual(prev["frame"], curr["frame"])
        self.assertGreaterEqual(jittered[0]["frame"], 85)
        self.assertLessEqual(jittered[0]["frame"], 95)

    def test_replay_retries_only_readiness_before_committing(self):
        strict = compile_replay_lua(self.executed_axis)
        self.assertNotIn("_retry", strict)
        source = compile_replay_lua(self.executed_axis, retry_frames=6)
        self.assertIn("for i = 1, 6 do", source)
        self.assertLess(
            source.index("_retry(api.can_deploy"), source.index("api.deploy(")
        )
        self.assertLess(
            source.index("_retry(api.can_skill"), source.index("api.skill(")
        )
        self.assertIn("not pending[status.reason] then break", source)
        self.assertNotIn("tile_not_buildable", source)
        self.assertNotIn("unit_not_found", source)

    def test_dynamic_jitter_keeps_original_and_batch_boundary(self):
        original = "function main() api.paused_batch(function() api.skill(1) end) end"

        def wrap(seed):
            return wrap_script_with_jitter(original, jitter_frames=3, rng_seed=seed)

        script = wrap(7)
        self.assertEqual(script, wrap(7))
        self.assertNotEqual(script, wrap(8))
        self.assertTrue(script.endswith(original))
        self.assertNotIn("math.random", script)
        self.assertIn("if depth > 0 then return end", script)
        self.assertIn("delay()\n        depth = depth + 1", script)
        self.assertIn("coroutine.create(action)", script)
        self.assertEqual(
            wrap_script_with_jitter(original, jitter_frames=0, rng_seed=7), original
        )

    def test_compile_replay_lua_and_verify_summary(self):
        source = compile_replay_lua(self.executed_axis)
        self.assertIn("handles[101] = api.deploy(", source)
        self.assertIn("api.skill(handles[101] or", source)
        self.assertIn("api.withdraw(handles[101] or", source)
        self.assertIn("api.interact_device({ row = 4, col = 6 }", source)

        self.assertIsNone(
            first_divergence_frame(self.executed_axis, self.executed_axis)
        )
        altered = [dict(x) for x in self.executed_axis]
        altered[1]["frame"] = 212
        self.assertEqual(first_divergence_frame(self.executed_axis, altered), 210)

        summary = summarize_verification(
            [{"outcome": "win"}, {"outcome": "lose"}, {"outcome": "win"}]
        )
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["passed"], 2)
        self.assertAlmostEqual(summary["pass_rate"], 0.6667, places=4)

    def test_analyze_detects_unscripted_merge_departure_and_assertions(self):
        report = {
            **self.report,
            "executed_axis": [
                {
                    **self.executed_axis[0],
                    "action_id": "lua_1",
                    "frame": 391,
                    "kind": "deploy",
                    "target_id": "token_10020_ling_soul3",
                    "instance_uid": 57,
                },
                {
                    **self.executed_axis[0],
                    "action_id": "lua_2",
                    "frame": 992,
                    "kind": "deploy",
                    "target_id": "token_10020_ling_soul3",
                    "instance_uid": 61,
                },
                {
                    **self.executed_axis[2],
                    "action_id": "lua_3",
                    "frame": 2041,
                    "kind": "withdraw",
                    "target_id": "token_10020_ling_soul3",
                    "instance_uid": 61,
                },
            ],
            "events": [
                {
                    "frame": 391,
                    "kind": "unit_deployed",
                    "instance_uid": 57,
                    "id": "token_10020_ling_soul3",
                },
                {
                    "frame": 992,
                    "kind": "unit_deployed",
                    "instance_uid": 61,
                    "id": "token_10020_ling_soul3",
                },
                {
                    "frame": 995,
                    "kind": "unit_removed",
                    "instance_uid": 57,
                    "id": "token_10020_ling_soul3",
                    "finish_reason": 5,
                },
                {
                    "frame": 2041,
                    "kind": "unit_withdrawn",
                    "instance_uid": 61,
                    "id": "token_10020_ling_soul3",
                    "finish_reason": 4,
                },
                {
                    "frame": 2042,
                    "kind": "assertion_failed",
                    "message": "expected dragon1 alive [demo.lua:80]",
                },
            ],
        }
        analysis = analyze_lua_report(report)
        by_uid = {row["instance_uid"]: row for row in analysis["unit_lifecycle"]}
        self.assertFalse(by_uid[57]["by_script"])
        self.assertFalse(by_uid[57]["survived"])
        self.assertEqual(by_uid[57]["ended_frame"], 995)
        self.assertTrue(by_uid[61]["by_script"])

        anomalies = analysis["anomalies"]
        self.assertEqual(len(anomalies), 2)
        self.assertEqual(anomalies[0]["kind"], "unscripted_unit_departure")
        self.assertEqual(anomalies[0]["instance_uid"], 57)
        self.assertEqual(anomalies[0]["nearby_script_action"]["frame"], 992)
        self.assertEqual(anomalies[0]["nearby_script_action"]["instance_uid"], 61)
        self.assertEqual(anomalies[1]["kind"], "assertion_failed")

        guide = format_human_guide(report)
        self.assertIn("## 异常与机制告警", guide)
        self.assertIn("uid=57", guide)
        self.assertIn("finish_reason=5", guide)
        self.assertIn("## 场上单位生命周期", guide)


if __name__ == "__main__":
    unittest.main()
