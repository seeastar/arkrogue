"""Crash-recovery contract for the local interactive journal (no game required)."""

from hashlib import sha256
import json
from multiprocessing import get_context
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arkrogue.core.battle_wire import encode_battle_input
from arkrogue.player.session_history import SessionHistory, read_session_result

FROZEN = {
    "stage": {"id": "fixture"},
    "roguelike": {"seed": 5},
    "operators": [],
    "private_value": "never-store-the-raw-input",
}
DIGEST = sha256(encode_battle_input(FROZEN)).hexdigest()


def _stop_after_receipt(state):
    history = SessionHistory.begin(state, pid=21, frozen=FROZEN)
    history.bind(1, prepared_input_sha256=DIGEST)
    history.record(
        "receipt",
        {
            "session": 1,
            "request_id": "fixture-a",
            "status": "applied",
            "accepted_frame": 0,
            "consumed_frame": 1,
            "effect_frame": 2,
        },
        frame=2,
    )
    # Exercise a real writer process exiting with no cleanup/end/result callback.
    os._exit(7)


class InteractiveHistoryTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name)

    def new(self):
        return SessionHistory.begin(self.state, pid=21, frozen=FROZEN)

    def test_input_summary_is_written_before_session_binding_without_raw_data(self):
        history = self.new()
        summary = read_session_result(self.state)
        self.assertEqual(summary["attempt_id"], history.attempt_id)
        self.assertEqual(summary["input_sha256"], DIGEST)
        self.assertEqual(summary["stage_id"], "fixture")
        self.assertEqual(summary["requested_seed"], 5)
        self.assertNotIn(
            FROZEN["private_value"],
            (history.directory / "input.json").read_text("utf-8"),
        )
        self.assertIsNone(summary["session"])
        self.assertIsNone(summary["last_complete_frame"])
        self.assertTrue(summary["tail_missing"])
        # A resource failure before binding does not count as a lost battle.
        result = history.finish("resource_or_start_error", outcome="lose")
        self.assertEqual(
            (result["end_reason"], result["outcome"]),
            ("resource_or_start_error", "unknown"),
        )
        self.assertFalse(result["tail_missing"])

    def test_normal_and_stopped_runs_isolate_the_same_pid_and_keep_first_result(self):
        first = self.new()
        first.bind(9, prepared_input_sha256=DIGEST)
        first.bind(9, prepared_input_sha256=DIGEST)
        with self.assertRaises(ValueError):
            first.bind(8, prepared_input_sha256=DIGEST)
        self.assertEqual(first.finish("completed", outcome="win")["outcome"], "win")
        self.assertEqual(first.finish("interrupted")["end_reason"], "completed")
        second = self.new()
        second.bind(10)
        self.assertFalse(
            second.record("event", {"session": 9, "event": "battle_finished"}, frame=8)
        )
        self.assertFalse(
            second.record("snapshot", {"pid": 22, "paused": True}, frame=0)
        )
        self.assertFalse(
            second.record("receipt", {"status": "applied"}, session_id=True)
        )
        result = second.finish("manual_stop", outcome="user_ended")
        self.assertEqual(result["outcome"], "unknown")
        self.assertEqual(
            read_session_result(self.state)["attempt_id"], second.attempt_id
        )
        self.assertEqual(
            read_session_result(self.state, first.attempt_id)["outcome"], "win"
        )

    def test_abrupt_exit_preserves_only_durable_evidence_not_a_terminal_verdict(self):
        worker = get_context("spawn").Process(
            target=_stop_after_receipt, args=(self.state,)
        )
        worker.start()
        try:
            worker.join(timeout=30)
            self.assertEqual(worker.exitcode, 7)
        finally:
            if worker.is_alive():
                worker.terminate()
                worker.join()
            worker.close()
        result = read_session_result(self.state)
        self.assertEqual(result["outcome"], "unknown")
        self.assertEqual(result["end_reason"], "not_finalized")
        self.assertTrue(result["tail_missing"])
        self.assertEqual(result["last_recorded_frame"], 2)
        self.assertIsNone(result["last_complete_frame"])
        self.assertEqual(result["last_receipt"]["effect_frame"], 2)
        self.assertEqual(result["last_receipt"]["status"], "applied")

    def test_do_not_infer_hit_kill_or_specific_leak_from_same_frame_observations(self):
        history = self.new()
        history.bind(1)
        history.record(
            "snapshot", {"frame": {"number": 4, "paused": True, "active_wave": 1}}
        )
        for sequence, (event, uid) in enumerate(
            [
                ("enemy_reached_exit", 8),
                ("enemy_reached_exit", 9),
                ("life_decreased", None),
                ("unit_left_collection", 2),
            ],
            start=1,
        ):
            self.assertTrue(
                history.record(
                    "event",
                    {"event": event, "sequence": sequence, "instance_uid": uid},
                    frame=5,
                )
            )
        self.assertFalse(
            history.record("event", {"event": "life_decreased", "sequence": 3}, frame=5)
        )
        history.record("gap", {"reason": "observer_cursor_lost"})
        result = history.finish("timeout")
        self.assertEqual(result["last_recorded_frame"], 5)
        self.assertEqual(result["last_complete_frame"], 4)
        self.assertEqual(
            result["first_observed_critical_event"]["event"], "enemy_reached_exit"
        )
        for key in (
            "leak_count",
            "kill_count",
            "total_damage",
            "first_confirmed_leak_frame",
            "confirmed_death_units",
        ):
            self.assertIsNone(result[key], key)
        self.assertEqual(result["gaps"], ["observer_cursor_lost"])

    def test_requested_and_queued_are_not_executed(self):
        history = self.new()
        history.bind(1)
        history.record(
            "operation",
            {"op": "deploy", "requested_frame": 190, "token": "my-secret"},
            frame=190,
        )
        history.record(
            "receipt",
            {"status": "queued", "accepted_frame": 2, "effect_frame": None},
            frame=2,
        )
        result = history.finish("interrupted")
        self.assertEqual(result["last_operation"]["requested_frame"], 190)
        self.assertEqual(result["last_receipt"]["status"], "queued")
        self.assertIsNone(result["last_receipt"]["effect_frame"])
        self.assertEqual(result["last_recorded_frame"], 2)
        self.assertNotIn("my-secret", Path(result["record_path"]).read_text("utf-8"))

    def test_later_queue_or_query_of_an_older_action_does_not_hide_last_effect(self):
        history = self.new()
        history.bind(1)
        for key, status, effect in [
            ("new", "applied", 4),
            ("old", "applied", 2),
            ("pending", "queued", None),
        ]:
            history.record(
                "receipt",
                {"request_id": key, "status": status, "effect_frame": effect},
                frame=effect,
            )
        result = history.finish("completed", outcome="user_ended")
        self.assertEqual(result["last_receipt"]["request_id"], "pending")
        self.assertEqual(result["last_applied_operation"]["request_id"], "new")
        self.assertEqual(result["last_applied_operation"]["record_sequence"], 2)
        self.assertEqual(
            (result["end_reason"], result["outcome"]), ("user_ended", "unknown")
        )

    def test_incomplete_or_out_of_sequence_rows_stop_recovery_before_later_terminal(
        self,
    ):
        for bad in (
            b'{"seq":2',
            b'{"seq":9,"kind":"gap","session":2,"frame":null,"data":{"reason":"missing"}}\n',
            b'{"seq":2,"kind":"snapshot","session":9,"frame":999,"data":{"paused":true}}\n',
            b"X" * 9000,
        ):
            with self.subTest(prefix=bad[:16]):
                history = self.new()
                history.bind(2)
                path = Path(read_session_result(self.state)["record_path"])
                header = b'{"attempt_id":"' + history.attempt_id.encode() + b'",'
                with path.open("ab") as log:
                    log.write(bad.replace(b"{", header, 1))
                    log.write(
                        header
                        + b'"seq":3,"kind":"end","session":2,"frame":null,"data":{"reason":"completed","outcome":"win"}}\n'
                    )
                result = read_session_result(self.state)
                self.assertEqual(
                    (result["last_sequence"], result["outcome"]), (1, "unknown")
                )
                self.assertTrue(result["tail_missing"])
                self.assertIn("invalid_or_incomplete_row", result["gaps"])

    def test_max_budget_preserves_gap_and_terminal_without_unbounded_appends(self):
        history = self.new()
        history.bind(1)
        with patch("arkrogue.player.session_history._MAX_RECORDS", 3):
            history.record("event", {"event": "battle_started"}, frame=0)
            history.record("snapshot", {"paused": False}, frame=8)
            for frame in range(10, 50):
                self.assertFalse(
                    history.record("snapshot", {"paused": False}, frame=frame)
                )
            result = history.finish("completed", outcome="lose")
            self.assertEqual(result["last_complete_frame"], 8)
            self.assertEqual(result["last_sequence"], 5)
            self.assertEqual(result["gaps"], ["journal_limit"])
            self.assertEqual(result["outcome"], "lose")

    def test_untrusted_attempt_id_and_redirected_file_cannot_select_another_path(self):
        history = self.new()
        with self.assertRaises(ValueError):
            read_session_result(self.state, "../elsewhere")
        result = history.finish("timeout")
        if os.name == "nt":
            # On Windows creating symlinks can require a privilege; exercise hard links.
            self_link = os.link
        else:
            self_link = os.symlink
        real = Path(result["record_path"])
        alternate = history.directory / "original"
        real.rename(alternate)
        self_link(alternate, real)
        with self.assertRaises(ValueError):
            read_session_result(self.state)

    def test_snapshot_digest_mismatch_and_unknown_fields_do_not_enter_journal(self):
        history = self.new()
        history.bind(1, prepared_input_sha256=DIGEST)
        self.assertFalse(
            history.record(
                "snapshot", {"paused": True, "snapshot_sha256": "a" * 64}, frame=9
            )
        )
        self.assertFalse(
            history.record("snapshot", {"private_payload": [1, 2, 3]}, frame=8)
        )
        result = history.finish("manual_stop")
        self.assertIsNone(result["last_complete_frame"])
        self.assertEqual(
            len(Path(result["record_path"]).read_text("utf-8").splitlines()), 2
        )

    def test_swapping_whole_journals_cannot_import_another_attempts_win(self):
        a = self.new()
        a.bind(1)
        first = a.finish("completed", outcome="win")
        b = self.new()
        b.bind(1)
        second = read_session_result(self.state)
        Path(second["record_path"]).write_bytes(Path(first["record_path"]).read_bytes())
        result = read_session_result(self.state, b.attempt_id)
        self.assertEqual(result["outcome"], "unknown")
        self.assertIsNone(result["session"])
        self.assertTrue(result["tail_missing"])
        self.assertIn("invalid_or_incomplete_row", result["gaps"])

    def test_trace_state_transition_and_capture_failure_persist_business_fields(self):
        history = self.new()
        history.bind(7)
        events = [
            {
                "event": "skill_state_changed",
                "sequence": 3,
                "phase": "post_fixed_observation",
                "in_skill_state": False,
                "from_frame": 4,
            },
            {
                "event": "enemy_mode_changed",
                "sequence": 4,
                "mode_index": 2,
                "evidence": "interval",
            },
            {
                "event": "capture_failed",
                "sequence": 5,
                "scope": "target",
                "instance_uid": 8,
            },
        ]
        for event in events:
            self.assertTrue(history.record("event", event, frame=6))
        result = history.finish("manual_stop")
        rows = [
            json.loads(line)["data"]
            for line in Path(result["record_path"]).read_text("utf-8").splitlines()
        ]
        self.assertIn(events[0], rows)
        self.assertIn(events[1], rows)
        self.assertIn(events[2], rows)
        self.assertIn("capture_failed", result["gaps"])
        self.assertIsNone(result["total_damage"])

    def test_latest_pointer_is_bounded_and_validated(self):
        with self.assertRaisesRegex(ValueError, "没有已记录"):
            read_session_result(self.state)
        history = self.new()
        pointer = history.directory.parent / "latest.json"
        pointer.write_text(json.dumps({"attempt_id": "../other"}), encoding="utf-8")
        with self.assertRaises(ValueError):
            read_session_result(self.state)
        self.assertEqual(
            read_session_result(self.state, history.attempt_id)["input_sha256"], DIGEST
        )
