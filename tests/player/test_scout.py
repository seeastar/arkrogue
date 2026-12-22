import json
from pathlib import Path
import tempfile
import unittest

from arkrogue.core.contracts import validate
from arkrogue.core.errors import DomainError
from arkrogue.player.scout import read_report, wait_for_record
from arkrogue.player.protocol import PlayerState


class ScoutReportTests(unittest.TestCase):
    def setUp(self):
        self.identity = dict(
            pid=12, session=3, snapshot_sha256="a" * 64, outcome="lose"
        )
        state = dict(
            frame=30,
            elapsed_seconds=1,
            paused=False,
            active_wave=0,
            cost=2,
            life_point=0,
            characters=[],
            enemies=[],
            cards=[],
            devices=[],
        )
        self.report = {
            **self.identity,
            "schema": "arkrogue-scout-report-v1",
            "error": None,
            "sample_interval": 15,
            "duration_frames": 30,
            "events": [
                dict(frame=1, kind="enemy_spawned", instance_uid=1, id="enemy"),
                dict(frame=29, kind="enemy_leaked", instance_uid=1, id="enemy", hp=12),
            ],
            "samples": [
                dict(
                    frame=15,
                    enemies=[
                        dict(
                            instance_uid=1,
                            id="enemy",
                            world_x=0,
                            world_y=0,
                            row=1,
                            col=3,
                        )
                    ],
                )
            ],
            "snapshots": [dict(frame=30, tag="terminal", state=state)],
        }

    def test_exit_hook_life_values_are_optional_and_specific_to_leaks(self):
        event = self.report["events"][1]
        event.update(source="exit_hook", life_point_before=8, temp_life_point_before=0)
        validate("cli/scout-report.schema.json", self.report)
        self.report["events"][0]["life_point_before"] = 8
        with self.assertRaises(DomainError):
            validate("cli/scout-report.schema.json", self.report)

    def test_device_event_accepts_original_card_identity(self):
        event = dict(
            frame=2,
            kind="device_triggered",
            instance_uid=54,
            id="trap_011_ore",
            unit_kind="trap",
            card_uid=1,
        )
        self.report["events"].append(event)
        validate("cli/scout-report.schema.json", self.report)
        event["unit_kind"] = "unexpected"
        with self.assertRaises(DomainError):
            validate("cli/scout-report.schema.json", self.report)

    def test_record_matches_request_and_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "battle.json"
            path.write_text(
                json.dumps(dict(**self.identity, input={"seed": 2})), encoding="utf-8"
            )
            path.with_suffix(".scout.json").write_text(
                json.dumps(self.report), encoding="utf-8"
            )
            status = dict(
                pid=12,
                session=3,
                state=PlayerState.EnvironmentReady,
                last_record_session=3,
                last_record=path,
            )
            finished = wait_for_record(lambda: status, 12, 3)
            self.assertEqual(read_report(finished, {"seed": 2}, 15), self.report)
            with self.assertRaises(ValueError):
                read_report(finished, {"seed": 3}, 15)
            with self.assertRaises(RuntimeError):
                wait_for_record(lambda: status, 12, 2)

    def test_rejects_invalid_event_positions_and_incomplete_snapshot(self):
        for key in ("hp", "world_y", "life_point"):
            with self.subTest(key=key):
                data = json.loads(json.dumps(self.report))
                rows = [
                    data["events"][1],
                    data["samples"][0]["enemies"][0],
                    data["snapshots"][0]["state"],
                ]
                del next(row for row in rows if key in row)[key]
                with self.assertRaises(DomainError):
                    validate("cli/scout-report.schema.json", data)
