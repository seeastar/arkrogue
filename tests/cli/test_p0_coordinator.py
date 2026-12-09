"""Coordinator coverage without a Windows Player or game material."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from arkrogue.app import ArkRogue
from arkrogue.cli.app import _parser
from arkrogue.player.host import PlayerHost
from arkrogue.player.protocol import PlayerState
from arkrogue.player.session_history import read_session_result
from arkrogue.player.session_journal import SessionJournal


class P0CoordinatorTests(unittest.TestCase):
    def test_start_inherits_or_explicitly_overrides_resident_default(self):
        parser = _parser()
        self.assertTrue(
            parser.parse_args(
                ["serve", "--pause-on-start", "--enable-control"]
            ).pause_on_start
        )
        self.assertIsNone(parser.parse_args(["start", "spec.json"]).pause_on_start)
        self.assertIs(
            parser.parse_args(
                ["start", "spec.json", "--no-pause-on-start"]
            ).pause_on_start,
            False,
        )

    def test_first_frame_request_is_rejected_before_host_side_effects(self):
        with TemporaryDirectory() as root:
            host = PlayerHost(
                state=root,
                resources=Mock(),
                resource_context=Mock(),
                process=Mock(),
            )
            with self.assertRaisesRegex(ValueError, "首帧接管"):
                host.start(Path(root) / "missing.json", pause_on_start=True)
            host._process.assert_not_called()

    def test_first_frame_request_uses_isolated_session_start_schema(self):
        with TemporaryDirectory() as root:
            host = PlayerHost(
                state=root,
                resources=Mock(),
                resource_context=Mock(),
                process=Mock(),
                enable_battle_commands=True,
            )
            prepared = Path(root).resolve() / "prepared.json"
            prepared.write_text(
                json.dumps(
                    {
                        "schema": "arkrogue-prepared-battle-v1",
                        "snapshot_sha256": "a" * 64,
                    }
                ),
                encoding="utf-8",
            )
            host._connections[prepared] = SimpleNamespace(complete=True)
            host._last["session"] = 3
            with (
                patch.object(host, "require_idle"),
                patch.object(host, "_valid_receipt", return_value=True),
                patch.object(host, "_send", return_value={"session": 4}) as send,
            ):
                host.start(prepared, pause_on_start=True)
            sent = send.call_args.args[1]
            self.assertEqual(
                json.loads(sent.read_bytes()),
                {
                    "schema": "arkrogue-session-start-v3",
                    "prepared": str(prepared),
                    "pause_on_start": True,
                },
            )
            self.assertTrue(host.snapshot()["control_enabled"])

    def test_native_frame_gate_reports_once_per_session_and_does_not_fake_zero(self):
        service = object.__new__(ArkRogue)
        host = Mock()
        host.snapshot.return_value = {"state": PlayerState.EnvironmentReady}
        ready = {
            "state": PlayerState.Running,
            "session": 4,
            "first_frame_gate": "ready",
            "ready_for_control": True,
            "control_frame": 0,
            "paused": True,
            "control_enabled": True,
        }
        FalseReady = {**ready, "session": 5, "control_frame": 3}
        Fail = {
            **FalseReady,
            "first_frame_gate": "failed",
            "control_error": "frame_passed",
        }
        host.refresh.side_effect = [
            ready,
            ready,
            FalseReady,
            Fail,
            {"state": "stopped"},
        ]
        endpoint = SimpleNamespace(pid=42, closing=False, journal=None, poll=Mock())
        events = []
        service._wait(
            host, endpoint, None, True, events.append, pause=False, review=False
        )
        self.assertEqual(
            [(event["event"], event.get("frame")) for event in events],
            [
                ("listening", None),
                ("ready_for_control", 0),
                ("first_frame_gate_failed", 3),
            ],
        )

    def test_headless_stops_on_matching_native_terminal_without_ui_completion(self):
        service = object.__new__(ArkRogue)
        host = Mock()
        # An unrelated archive must not end the current attempt.
        past = {
            "state": PlayerState.Finished,
            "session": 5,
            "last_record_session": 4,
            "last_record": "old.json",
            "presentation_complete": False,
        }
        current = {**past, "last_record_session": 5, "last_record": "current.json"}
        host.refresh.side_effect = [past, current]
        endpoint = SimpleNamespace(pid=42, closing=False, journal=None, poll=Mock())
        events = []
        service._wait(
            host,
            endpoint,
            {"session": 5},
            False,
            events.append,
            pause=False,
            review=False,
            axis_headless=True,
        )
        self.assertEqual(
            events,
            [{"event": "finished", "pid": 42, "session": 5, "record": "current.json"}],
        )
        endpoint.poll.assert_called_once()

    def test_history_keeps_matching_receipts_and_checks_original_result(self):
        with TemporaryDirectory() as root:
            state = Path(root)
            frozen = json.loads(
                (
                    Path(__file__).resolve().parents[2] / "schemas/player/examples.json"
                ).read_bytes()
            )["battle-input"]
            observer = Mock()
            observer.events.return_value = {
                "gap": False,
                "events": [],
                "next_cursor": 0,
                "latest_sequence": 0,
            }
            observer.snapshot.return_value = {
                "session": 7,
                "frame": {"number": 16, "paused": False},
            }
            journal = SessionJournal(state, 42, observer=observer)
            journal.begin(frozen)
            digest = "f" * 64
            journal.bind({"session": 7, "snapshot_sha256": digest})
            attempt = journal.descriptor()["attempt_id"]
            self.assertFalse(
                journal.receipt(
                    {"session": 7, "receipt": {"session": 6, "status": "applied"}},
                    attempt_id=attempt,
                    command="deploy",
                )
            )
            self.assertTrue(
                journal.receipt(
                    {
                        "receipt": {
                            "session": 7,
                            "status": "queued",
                            "accepted_frame": 10,
                        }
                    },
                    attempt_id=attempt,
                    command="deploy",
                )
            )
            record = state / "records" / "result.json"
            record.write_text(
                json.dumps(
                    {
                        "schema": "arkrogue-session-result-v1",
                        "pid": 42,
                        "session": 7,
                        "snapshot_sha256": digest,
                        "presentation_complete": True,
                        "outcome": "win",
                    }
                ),
                encoding="utf-8",
            )
            journal.update(
                {
                    "state": PlayerState.Finished,
                    "session": 7,
                    "snapshot_sha256": digest,
                    "last_record_session": 7,
                    "last_record": str(record),
                }
            )
            result = read_session_result(state, attempt)
            self.assertEqual(result["outcome"], "win")
            self.assertEqual(result["last_complete_frame"], 16)
            self.assertEqual(result["last_receipt"]["status"], "queued")
            self.assertEqual(result["last_receipt"]["accepted_frame"], 10)
            self.assertIsNone(result["leak_count"])
            self.assertIsNone(journal.history)


if __name__ == "__main__":
    unittest.main()
