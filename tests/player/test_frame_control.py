"""Control-wire evidence and negative cases; no original client/material required."""

import json
from pathlib import Path
import unittest

import jsonschema

from arkrogue.player.dev_control import BattleDevClient, DEV_SCHEMA, DevCommandError
from arkrogue.cli.app import _parser


ROOT = Path(__file__).resolve().parents[2]
PID = 3141


def ok(cmd, **extra):
    return {"schema": DEV_SCHEMA, "ok": True, "pid": PID, "cmd": cmd, **extra}


def make_receipt(req, **overrides):
    return {
        "request_id": req["request_id"],
        "session": 5,
        "operation": req["cmd"],
        "status": "accepted",
        "reason": "test_evidence",
        "accepted_frame": 20,
        "consumed_frame": None,
        "effect_frame": None,
        "trigger_frame": None,
        "paused_frame": None,
        "unit_uid": None,
        **overrides,
    }


class FrameControlTests(unittest.TestCase):
    def test_absolute_frame_and_stop_receipt_remain_in_same_session(self):
        calls = []

        def send(_pipe, wire):
            req = json.loads(wire)
            calls.append(req)
            if req["cmd"] == "capabilities":
                return ok("capabilities", control_contract="frame-evidence-v1")
            if req["cmd"] == "step":
                self.assertEqual(req["to_frame"], 20)
                self.assertEqual(req["session"], 5)
                return ok(
                    "step",
                    receipt=make_receipt(
                        req, status="applied", paused_frame=20, effect_frame=20
                    ),
                )
            self.assertEqual(req["cmd"], "state")
            return ok("state", session=5, frame=20, paused=True)

        client = BattleDevClient(PID, send, current_session=lambda: 5)
        self.assertTrue(client.step(to_frame=20)["confirmed"])
        self.assertEqual([x["cmd"] for x in calls], ["capabilities", "step", "state"])
        for options in (
            {"to_frame": -1},
            {"to_frame": 2**32},
            {"to_frame": True},
            {"to_frame": 0, "frames": 1},
        ):
            with self.assertRaises(ValueError):
                client.step(**options)
        self.assertEqual(len(calls), 3)

    def test_managed_player_reads_identity_from_its_dev_channel(self):
        calls = []

        def source(pipe, wire):
            self.assertIn("ArkRogueDev.", pipe)
            req = json.loads(wire)
            calls.append(req["cmd"])
            if req["cmd"] == "capabilities":
                return ok(
                    "capabilities", session=5, control_contract="frame-evidence-v1"
                )
            self.assertEqual(req["session"], 5)
            return ok("pause", receipt=make_receipt(req, status="applied"))

        client = BattleDevClient(
            PID, source, current_session=lambda: client.session_identity()
        )
        self.assertEqual(client.pause()["receipt"]["session"], 5)
        self.assertEqual(calls, ["capabilities", "pause"])

    def test_effect_wait_reads_only_same_request_and_does_not_step(self):
        calls = []
        original = {}

        def send(_pipe, wire):
            req = json.loads(wire)
            calls.append(req["cmd"])
            if req["cmd"] == "deploy":
                original.update(req)
                return ok(
                    "deploy", queued=True, receipt=make_receipt(req, status="queued")
                )
            self.assertEqual(req["cmd"], "receipt")
            self.assertEqual(req["id"], original["request_id"])
            return ok(
                "receipt",
                receipt=make_receipt(
                    original, status="applied", consumed_frame=21, effect_frame=21
                ),
            )

        client = BattleDevClient(PID, send)
        result = client.deploy("char_synthetic", 1, 2, "right", confirm=True, timeout=2)
        self.assertTrue(result["confirmed"])
        self.assertEqual(result["receipt"]["consumed_frame"], 21)
        self.assertEqual(calls, ["deploy", "receipt"])

    def test_no_downgrade_and_no_retry_after_lost_response(self):
        calls = []

        def old_player(_pipe, wire):
            req = json.loads(wire)
            calls.append(req["cmd"])
            return {
                **ok("capabilities"),
                "ok": False,
                "error": "invalid_command",
                "message": "legacy",
            }

        with self.assertRaises(DevCommandError) as error:
            BattleDevClient(PID, old_player).deploy(
                "char_synthetic", 0, 0, "up", while_paused=True
            )
        self.assertEqual(error.exception.code, "frame_control_unsupported")
        self.assertEqual(calls, ["capabilities"])

        def lost(_pipe, wire):
            req = json.loads(wire)
            calls.append(req["cmd"])
            raise OSError("closed after write")

        with self.assertRaises(DevCommandError) as error:
            BattleDevClient(PID, lost).withdraw(42)
        self.assertEqual(error.exception.code, "control_outcome_unknown")
        self.assertRegex(error.exception.response["request_id"], "^[a-f0-9]{32}$")
        self.assertEqual(calls, ["capabilities", "withdraw"])

    def test_false_receipt_or_wrong_session_not_treated_as_effect(self):
        for different in ({"request_id": "0" * 32}, {"session": 6}):

            def wrong(_pipe, wire):
                req = json.loads(wire)
                return ok(req["cmd"], receipt=make_receipt(req, **different))

            with self.assertRaises(DevCommandError) as error:
                BattleDevClient(PID, wrong, current_session=lambda: 5).pause()
            self.assertEqual(error.exception.code, "receipt_identity_mismatch")

    def test_birth_breakpoint_uses_direct_event_not_field_polling(self):
        seen = []

        def source(_pipe, wire):
            req = json.loads(wire)
            seen.append(req["cmd"])
            if req["cmd"] == "capabilities":
                return ok("capabilities", control_contract="frame-evidence-v1")
            self.assertEqual(req["kind"], "enemy_spawn")
            self.assertEqual(req["enemy_id"], "enemy_example")
            return ok(
                "breakpoint",
                receipt=make_receipt(
                    req,
                    status="applied",
                    reason="paused_after_spawn_frame",
                    trigger_frame=24,
                    paused_frame=25,
                    effect_frame=25,
                    unit_uid=88,
                ),
            )

        result = BattleDevClient(PID, source).wait_until("enemy_spawn:enemy_example")
        self.assertTrue(result["matched"])
        self.assertEqual(
            (result["receipt"]["trigger_frame"], result["receipt"]["paused_frame"]),
            (24, 25),
        )
        self.assertEqual(seen, ["capabilities", "breakpoint"])

    def test_leak_and_death_are_rejected_without_inventing_a_state_predicate(self):
        calls = []

        def refuse(_pipe, wire):
            req = json.loads(wire)
            calls.append(req["cmd"])
            if req["cmd"] == "capabilities":
                return ok("capabilities", control_contract="frame-evidence-v1")
            self.assertIn(req["kind"], {"leak", "unit_dead"})
            return {
                **ok("breakpoint"),
                "ok": False,
                "error": "event_evidence_unavailable",
                "message": "no direct evidence",
                "receipt": make_receipt(req, status="rejected", accepted_frame=None),
            }

        client = BattleDevClient(PID, refuse)
        for condition in ["leak>=1", "unit_dead:99"]:
            with self.assertRaises(DevCommandError) as err:
                client.wait_until(condition)
            self.assertEqual(err.exception.code, "event_evidence_unavailable")
        self.assertEqual(calls, ["capabilities", "breakpoint", "breakpoint"])

    def test_cli_exposes_forward_only_and_by_instance_options(self):
        def parse(*args):
            return _parser().parse_args(args)

        self.assertEqual(parse("control", "step", "--to-frame", "0").to_frame, 0)
        self.assertTrue(
            parse(
                "control", "deploy", "hero", "1", "2", "right", "--while-paused"
            ).while_paused
        )
        self.assertEqual(parse("session", "result", "--attempt", "a").attempt, "a")
        for command in ["unit", "track", "evidence"]:
            self.assertEqual(parse("observe", command, "enemy", "88").uid, 88)

    def test_first_frame_start_schema_does_not_change_frozen_input_or_allow_axis(self):
        schema = json.loads(
            (ROOT / "schemas/player/control-session-start.schema.json").read_bytes()
        )
        base = {
            "schema": "arkrogue-session-start-v3",
            "prepared": "C:/state/prepared.json",
            "pause_on_start": True,
        }
        check = jsonschema.Draft202012Validator(schema)
        self.assertTrue(check.is_valid(base))
        for extra in [{"pause_on_start": False}, {"axis": {}}, {"use_record": True}]:
            self.assertFalse(check.is_valid({**base, **extra}))
