"""Synthetic evidence/CLI tests. None of these exercise a Unity or game runtime."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from arkrogue.cli.app import main
from arkrogue.player.axis_profiles import (
    apply_profile,
    check_profile,
    eligible_candidate,
    prepared_identity,
    profile,
    proof_gap,
    unity_display_args,
)
from tests.player.test_axis import applied, authored, FROZEN


def witness(render="headless", speed=1, **changes):
    h = render == "headless"
    return {
        "schema": "arkrogue-axis-execution-v1",
        "render_mode": render,
        "speed": speed,
        "batch_mode": h,
        "null_graphics": h,
        "window_present_last": not h,
        "visible_window_last": not h,
        "display_verified": True,
        "speed_verified": True,
        "speed_level_last": "standard" if speed == 1 else "fast",
        "unity_scale_min": 1,
        "unity_scale_max": 1,
        "unity_fixed_dt": 0.025,
        "observed_logic_dt": 0.025,
        "first_frame": 0,
        "last_frame": 25,
        "terminal_frame": 25,
        "logic_frames": 25,
        "clock_trace": "f" * 16,
        "battle_wall_ms": 1000,
        "gap": None,
        **changes,
    }


class AxisProfileTests(unittest.TestCase):
    def test_run_intent_is_not_proof(self):
        h = profile("headless", 1)
        self.assertEqual(unity_display_args(h), ["-batchmode", "-nographics"])
        self.assertNotIn("-nographics", unity_display_args(profile()))
        self.assertIsNone(proof_gap(h, witness()))
        for bad in (
            None,
            {},
            witness(null_graphics=False),
            witness(visible_window_last=True),
            witness(window_present_last=True),
            witness(unity_scale_max=2),
            witness(batch_mode=None),
            witness(speed_level_last="fast"),
            witness(gap="lost"),
            witness(first_frame=1),
            witness(logic_frames=24),
            witness(terminal_frame=26),
            witness(speed_verified=False),
            witness(display_verified=False),
            witness(logic_frames=True),
        ):
            with self.subTest(bad=bad):
                self.assertIsNotNone(proof_gap(h, bad))
        self.assertFalse(eligible_candidate({"axis_verdict": "pass"}))
        self.assertEqual(
            check_profile(profile("headless", 8), []), "uncalibrated_high_speed"
        )
        self.assertEqual(
            check_profile(profile("headless", 4), []), "uncalibrated_high_speed"
        )
        self.assertEqual(
            check_profile(profile("visible", 2), []), "visible_requires_standard_speed"
        )
        self.assertEqual(
            check_profile(h, [{"phase": "paused_ui"}]),
            "headless_ui_phase_not_supported",
        )

    def test_prepared_fingerprint_excludes_timing_but_not_selected_materials(self):
        r = {
            "schema": "arkrogue-prepared-battle-v1",
            "ready": True,
            **{
                k: "a" * 64
                for k in (
                    "snapshot_sha256",
                    "source_manifest_sha256",
                    "catalog_sha256",
                    "config_sha256",
                    "selected_paths_sha256",
                    "store_id",
                )
            },
        }
        expected = prepared_identity(r)
        self.assertRegex(expected, r"^[a-f0-9]{64}$")
        self.assertEqual(
            expected,
            prepared_identity({**r, "created_utc": "later", "loading_seconds": 77}),
        )
        self.assertNotEqual(expected, prepared_identity({**r, "store_id": "b" * 64}))
        self.assertNotEqual(
            expected, prepared_identity({**r, "selected_paths_sha256": "c" * 64})
        )
        self.assertIsNone(prepared_identity({**r, "store_id": None}))

    def test_lost_evidence_does_not_turn_into_a_headless_defeat(self):
        report = {
            "axis_verdict": "fail",
            "attempt_status": "finished",
            "battle_outcome": "lose",
        }
        result = apply_profile(report, profile("headless"), None, False)
        self.assertEqual(result["qualification"], "unknown")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.plan = self.root / "plan.json"
        self.frozen = self.root / "input.json"
        self.plan.write_text(json.dumps(authored()), encoding="utf-8")
        self.frozen.write_text(json.dumps(FROZEN), encoding="utf-8")
        self.calls = []
        self.mutate = lambda _mode, _identity, _execution: None

    def run_cli(self, *flags, executor="native-manual"):
        owner = self

        class SyntheticPlayer:
            def __init__(self, *args, **kw):
                pass

            def close(self):
                pass

            def replay_axis(self, frozen, context, *, publish, timeout):
                settings, ident = context["execution_profile"], context["identity"]
                owner.calls.append(settings.copy())
                h = settings["render_mode"] == "headless"
                ident.update(
                    pid=7 if h else 8,
                    session=1,
                    player_build_sha256="a" * 64,
                    prepared_input_sha256="b" * 64,
                    prepared_identity_sha256="c" * 64,
                )
                evidence = witness(settings["render_mode"], settings["speed"])
                owner.mutate(settings["render_mode"], ident, evidence)
                attempt = owner.root / "records/axis" / ident["attempt_id"]
                common = {
                    key: ident[key]
                    for key in (
                        "axis_sha256",
                        "executor",
                        "pid",
                        "session",
                        "attempt_id",
                    )
                }
                common["input_sha256"] = ident["prepared_input_sha256"]
                events = [{"status": "started"}]
                if ident["executor"] == "native-auto":
                    events.append({"status": "auto_active"})
                events += [
                    applied("A"),
                    applied("B"),
                    {
                        "status": "finished",
                        "effective_seed": frozen["roguelike"]["seed"],
                    },
                ]
                (attempt / "native.jsonl").write_text(
                    "".join(json.dumps({**common, **ev}) + "\n" for ev in events),
                    encoding="utf-8",
                )
                result = attempt / "fixture-result.json"
                result.write_text(
                    json.dumps(
                        {
                            "schema": "arkrogue-session-result-v1",
                            "pid": ident["pid"],
                            "session": 1,
                            "outcome": "win",
                            "snapshot_sha256": ident["prepared_input_sha256"],
                            "axis_execution": evidence,
                            "presentation_complete": not h,
                        }
                    ),
                    encoding="utf-8",
                )
                publish({"event": "ready", "session": 1})
                publish({"event": "finished", "session": 1, "record": str(result)})

        with (
            patch("arkrogue.cli.app.ArkRogue", SyntheticPlayer),
            patch("arkrogue.cli.axis_cmd.sys.platform", "win32"),
            contextlib.redirect_stdout(buf := io.StringIO()),
        ):
            rc = main(
                [
                    "--state",
                    self.tmp.name,
                    "axis",
                    "replay",
                    str(self.plan),
                    "--frozen",
                    str(self.frozen),
                    "--executor",
                    executor,
                    "--json",
                    *flags,
                ]
            )
        return rc, json.loads(buf.getvalue())

    def test_candidate_and_linked_visible_run_have_distinct_codes(self):
        rc, candidate = self.run_cli("--headless", "--speed", "2")
        self.assertEqual(rc, 3)
        self.assertEqual(candidate["qualification"], "candidate_pass")
        self.assertEqual(candidate["axis_verdict"], "candidate")
        self.assertFalse(candidate["presentation_complete"])
        self.assertIsNone(candidate["certificate"])
        rc, verified = self.run_cli("--confirm-of", candidate["report"])
        self.assertEqual(rc, 0)
        self.assertEqual(
            verified["certificate"]["candidate_attempt_id"], candidate["attempt_id"]
        )
        self.assertNotEqual(verified["attempt_id"], candidate["attempt_id"])
        self.assertEqual(verified["qualification"], "verified_visible_1x")
        self.assertTrue(verified["presentation_complete"])
        self.assertEqual(self.calls, [profile("headless", 2), profile()])

    def test_automatic_confirm_uses_two_fresh_attempts(self):
        rc, pair = self.run_cli("--headless", "--confirm", executor="native-auto")
        self.assertEqual(rc, 0)
        self.assertEqual(pair["qualification"], "verified_visible_1x")
        a, b = pair["screening"], pair["verification"]
        self.assertNotEqual(a["attempt_id"], b["attempt_id"])
        self.assertEqual(b["screening_reference"]["attempt_id"], a["attempt_id"])
        self.assertEqual(a["executor"], b["executor"])

    def test_preflight_rejection_does_not_spawn_battle(self):
        for flags in (("--headless", "--speed", "4", "--confirm"), ("--speed", "2")):
            rc, report = self.run_cli(*flags)
            self.assertEqual(rc, 1)
            self.assertEqual(report["qualification"], "unsupported")
        self.assertFalse(self.calls)
        case = authored()
        for a in case["actions"]:
            a["phase"] = "paused_ui"
        self.plan.write_text(json.dumps(case), encoding="utf-8")
        rc, report = self.run_cli("--headless", "--confirm")
        self.assertEqual((rc, report["detail"]), (1, "headless_ui_phase_not_supported"))
        self.assertFalse(self.calls)

    def test_report_is_not_certified_on_gap_or_changed_identity(self):
        for key in ("clock_trace", "prepared_identity_sha256", "player_build_sha256"):

            def mutate(mode, identity, proof):
                if mode == "visible":
                    if key == "clock_trace":
                        proof[key] = "d" * 16
                    else:
                        identity[key] = "d" * 64

            self.mutate = mutate
            rc, pair = self.run_cli("--headless", "--confirm")
            self.assertEqual(rc, 1)
            self.assertEqual(pair["qualification"], "not_confirmed")
            self.assertIsNone(pair["verification"]["certificate"])
        self.mutate = lambda mode, identity, proof: proof.update(gap="gap")
        n = len(self.calls)
        rc, report = self.run_cli("--headless", "--confirm")
        self.assertEqual(rc, 1)
        self.assertEqual(report["qualification"], "unknown")
        self.assertEqual(len(self.calls), n + 1)

    def test_different_input_or_executor_refuses_before_second_launch(self):
        _, candidate = self.run_cli("--headless")
        rc, report = self.run_cli(
            "--confirm-of", candidate["report"], executor="native-auto"
        )
        self.assertEqual(
            (rc, report["detail"]), (1, "candidate_input_or_executor_mismatch")
        )
        self.assertEqual(len(self.calls), 1)
        self.frozen.write_text(
            self.frozen.read_text(encoding="utf-8") + "\n", encoding="utf-8"
        )
        rc, report = self.run_cli("--confirm-of", candidate["report"])
        self.assertEqual(
            (rc, report["detail"]), (1, "candidate_input_or_executor_mismatch")
        )
        self.assertEqual(len(self.calls), 1)
