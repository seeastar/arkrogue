import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from arkrogue.cli.app import _host_flags, _parser
from arkrogue.core.contracts import validate
from arkrogue.player.host import PlayerHost
from arkrogue.player.process import PlayerProcess
from arkrogue.player.protocol import PlayerState
from arkrogue.player.runtime_config import (
    RUNTIME_CONFIG_CONTRACT,
    RuntimeOptions,
    resolve_runtime_options,
)


class PlaybackTests(unittest.TestCase):
    def test_launch_flags(self):
        parser = _parser()
        for command in (["run", "battle.json"], ["serve", "--detach"]):
            default_args = parser.parse_args([*command, "--headless"])
            default_flags = _host_flags(default_args)
            self.assertTrue(default_flags["headless"])
            self.assertTrue(default_flags["client_clock"])
            self.assertEqual(default_flags["speed_scale"], 1.0)
            self.assertEqual(default_flags["runtime_options"].spine_skip, "visual")
            self.assertTrue(default_flags["runtime_options"].unlock_fps)
            self.assertFalse(default_flags["runtime_options"].fast_gc)

            args = parser.parse_args(
                [*command, "--headless", "--deterministic", "--speed-scale", "8.5"]
            )
            flags = _host_flags(args)
            self.assertTrue(flags["headless"])
            self.assertFalse(flags["client_clock"])
            self.assertEqual(flags["speed_scale"], 8.5)
            self.assertTrue(flags["runtime_options"].manual_tick)
            self.assertTrue(flags["runtime_options"].fast_gc)

            bad_default = parser.parse_args(
                [*command, "--headless", "--speed-scale", "8.5"]
            )
            with self.assertRaises(ValueError):
                _host_flags(bad_default)

        args_max = parser.parse_args(
            ["serve", "--headless", "--deterministic", "--speed-scale", "100"]
        )
        self.assertEqual(_host_flags(args_max)["speed_scale"], 100.0)
        for value in ("0.99", "100.1", "nan", "inf"):
            with (
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                parser.parse_args(["serve", "--deterministic", "--speed-scale", value])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parser.parse_args(["run", "battle.json", "--headless", "--review-result"])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parser.parse_args(
                ["run", "battle.json", "--client-clock", "--deterministic"]
            )

    @patch("arkrogue.player.process._apis")
    def test_engine_arguments(self, _apis):
        standard = PlayerProcess()._playback_arguments()
        self.assertIn("-screen-width", standard)
        self.assertIn("--client-clock", standard)
        self.assertIn("--no-unlock-fps", standard)
        self.assertIn("--spine-skip", standard)
        self.assertEqual(standard[standard.index("--spine-skip") + 1], "none")
        self.assertNotIn("--headless", standard)
        self.assertNotIn("--hidden-window", standard)

        direct = PlayerProcess(
            headless=True, speed_scale=16, client_clock=False, no_graphics=True
        )._playback_arguments()
        self.assertEqual(
            direct,
            [
                "--headless",
                "--deterministic",
                "--no-unlock-fps",
                "--skip-audio",
                "--spine-skip",
                "visual",
                "--fast-gc",
                "--manual-tick",
                "--manual-tick-budget",
                "64",
                "--speed-scale",
                "16.0",
                "-batchmode",
                "-nographics",
            ],
        )

        hidden_client = PlayerProcess(headless=True)._playback_arguments()
        self.assertEqual(hidden_client[0], "--hidden-window")
        self.assertIn("--client-clock", hidden_client)
        self.assertIn("--unlock-fps", hidden_client)
        self.assertIn("--skip-audio", hidden_client)
        self.assertEqual(
            hidden_client[hidden_client.index("--spine-skip") + 1], "visual"
        )
        self.assertIn("--no-fast-gc", hidden_client)
        self.assertIn("--no-manual-tick", hidden_client)
        self.assertIn("-batchmode", hidden_client)
        self.assertNotIn("--headless", hidden_client)
        self.assertNotIn("-nographics", hidden_client)

    @patch("arkrogue.player.process._apis")
    def test_graphics_fallback_requires_current_failure(self, _apis):
        with TemporaryDirectory() as directory:
            process = PlayerProcess(
                runtime_directory=directory, headless=True, no_graphics=True
            )
            log = Path(directory) / "engine.log"
            process.started_ns = 0
            log.write_bytes(b"ERROR: Shader is not supported on this GPU")
            self.assertFalse(process.graphics_initialization_failed())
            log.write_bytes(b"Failed to initialize graphics")
            self.assertTrue(process.graphics_initialization_failed())
            process.started_ns = log.stat().st_mtime_ns + 1
            self.assertFalse(process.graphics_initialization_failed())

    def test_mode_survives_session_changes(self):
        host = PlayerHost(
            resources=None,
            resource_context=None,
            version=None,
            process=object(),
            headless=True,
            speed_scale=8,
        )
        for session in (1, 2):
            for state in (
                PlayerState.Running,
                PlayerState.Cleaning,
                PlayerState.EnvironmentReady,
            ):
                host._accept_status({"state": state, "session": session})
                status = host.snapshot()
                self.assertEqual(status["session"], session)
                self.assertTrue(status["headless"])
                self.assertEqual(status["speed_scale"], 8)
                self.assertFalse(status["client_clock"])
                self.assertEqual(status["clock_mode"], "deterministic")
                self.assertIn("runtime_fingerprint", status)

    @patch("arkrogue.player.process._apis")
    def test_client_clock_flags_and_process_arguments(self, _apis):
        parser = _parser()
        for command in (["run", "battle.json"], ["serve", "--detach"]):
            args = parser.parse_args([*command, "--headless", "--client-clock"])
            flags = _host_flags(args)
            self.assertTrue(flags["client_clock"])
            self.assertEqual(flags["speed_scale"], 1.0)
            bad = parser.parse_args([*command, "--client-clock", "--speed-scale", "2"])
            with self.assertRaises(ValueError):
                _host_flags(bad)

        lua_args = parser.parse_args(
            ["lua", "run", "a.lua", "--spec", "b.json", "--client-clock"]
        )
        self.assertEqual(lua_args.clock_mode, "client")
        self.assertIsNone(lua_args.speed_scale)

        lua_det = parser.parse_args(
            ["lua", "run", "a.lua", "--spec", "b.json", "--deterministic"]
        )
        self.assertEqual(lua_det.clock_mode, "deterministic")
        self.assertIsNone(lua_det.speed_scale)

        verify_args = parser.parse_args(
            ["lua", "verify", "r.json", "--spec", "b.json", "--client-clock"]
        )
        self.assertTrue(verify_args.client_clock)
        self.assertFalse(verify_args.deterministic)

        proc = PlayerProcess(headless=True, speed_scale=1.0, client_clock=True)
        argv = proc._playback_arguments()
        self.assertIn("--client-clock", argv)
        self.assertIn("--hidden-window", argv)
        with self.assertRaises(ValueError):
            PlayerProcess(headless=True, speed_scale=2.0, client_clock=True)

        host = PlayerHost(
            resources=None,
            resource_context=None,
            version=None,
            process=object(),
            headless=True,
            speed_scale=1.0,
            client_clock=True,
        )
        snap = host.snapshot()
        self.assertTrue(snap["client_clock"])
        self.assertEqual(snap["clock_mode"], "client")
        self.assertEqual(snap["runtime_options"]["spine_skip"], "visual")

    def test_runtime_config_schema_precedence_and_guards(self):
        with TemporaryDirectory() as tmp:
            state = Path(tmp)
            default_cfg = state / "runtime-config.json"
            default_cfg.write_text(
                json.dumps(
                    {
                        "schema": "arkrogue-runtime-config-v1",
                        "clock_mode": "client",
                        "unlock_fps": True,
                        "skip_audio_middleware": False,
                        "spine_skip": "mesh",
                        "fast_gc": False,
                    }
                ),
                encoding="utf-8",
            )
            opts, speed = resolve_runtime_options(
                state=state, headless=True, default_det_speed=16.0
            )
            self.assertEqual(speed, 1.0)
            self.assertEqual(opts.clock_mode, "client")
            self.assertFalse(opts.skip_audio_middleware)
            self.assertEqual(opts.spine_skip, "mesh")

            # Explicit --runtime-config overrides <state>/runtime-config.json
            explicit = state / "det.json"
            explicit.write_text(
                json.dumps(
                    {
                        "schema": "arkrogue-runtime-config-v1",
                        "clock_mode": "deterministic",
                        "spine_skip": "none",
                        "manual_tick": True,
                        "manual_tick_budget": 32,
                    }
                ),
                encoding="utf-8",
            )
            det_opts, det_speed = resolve_runtime_options(
                state=state,
                config_path=explicit,
                headless=True,
                default_det_speed=16.0,
            )
            self.assertEqual(det_speed, 16.0)
            self.assertEqual(det_opts.clock_mode, "deterministic")
            self.assertEqual(det_opts.spine_skip, "none")
            self.assertEqual(det_opts.manual_tick_budget, 32)

            # CLI --client-clock overrides deterministic config file, but conflicts with manual_tick=true
            with self.assertRaises(ValueError):
                resolve_runtime_options(
                    state=state,
                    config_path=explicit,
                    headless=True,
                    clock_mode="client",
                )

            # Headed mode forces safe visual defaults
            headed_opts, headed_speed = resolve_runtime_options(
                state=state, headless=False, default_det_speed=16.0
            )
            self.assertEqual(headed_speed, 1.0)
            self.assertEqual(headed_opts.spine_skip, "none")
            self.assertFalse(headed_opts.skip_audio_middleware)
            self.assertFalse(headed_opts.fast_gc)

            # Diagnostics forces skip_audio_middleware=False
            diag_opts, _ = resolve_runtime_options(
                headless=True, enable_diagnostics=True
            )
            self.assertFalse(diag_opts.skip_audio_middleware)

            # Schema rejects removed spine_skip="all", unknown fields and out-of-range budget
            for invalid in (
                {"schema": "arkrogue-runtime-config-v1", "spine_skip": "all"},
                {"schema": "arkrogue-runtime-config-v1", "unknown_flag": True},
                {"schema": "arkrogue-runtime-config-v1", "manual_tick_budget": 0},
                {"schema": "arkrogue-runtime-config-v1", "manual_tick_budget": 257},
            ):
                with self.assertRaises(Exception):
                    validate(RUNTIME_CONFIG_CONTRACT, invalid)

    def test_resident_client_clock_and_fingerprint_isolation(self):
        from arkrogue.player.resident import find_idle_residents

        opts_visual = RuntimeOptions(
            clock_mode="client",
            unlock_fps=True,
            skip_audio_middleware=True,
            spine_skip="visual",
        )
        opts_none = RuntimeOptions(
            clock_mode="client",
            unlock_fps=True,
            skip_audio_middleware=False,
            spine_skip="none",
        )
        sessions = [
            {"pid": 101, "topic_id": "rogue_6", "client_clock": False},
            {
                "pid": 102,
                "topic_id": "rogue_6",
                "client_clock": True,
                "runtime_fingerprint": opts_visual.fingerprint(),
            },
            {
                "pid": 103,
                "topic_id": "rogue_6",
                "client_clock": True,
                "runtime_fingerprint": opts_none.fingerprint(),
            },
        ]
        statuses = {
            101: {
                "state": PlayerState.EnvironmentReady,
                "headless": True,
                "speed_scale": 1.0,
                "client_clock": False,
            },
            102: {
                "state": PlayerState.EnvironmentReady,
                "headless": True,
                "speed_scale": 1.0,
                "client_clock": True,
                "runtime_fingerprint": opts_visual.fingerprint(),
            },
            103: {
                "state": PlayerState.EnvironmentReady,
                "headless": True,
                "speed_scale": 1.0,
                "client_clock": True,
                "runtime_fingerprint": opts_none.fingerprint(),
            },
        }
        with (
            patch(
                "arkrogue.player.resident.list_resident_sessions",
                return_value=sessions,
            ),
            patch(
                "arkrogue.player.resident.submit",
                side_effect=lambda _state, pid, _req: statuses[pid],
            ),
        ):
            self.assertEqual(
                find_idle_residents(
                    Path("."),
                    topic_id="rogue_6",
                    speed_scale=1.0,
                    client_clock=False,
                ),
                [101],
            )
            self.assertEqual(
                find_idle_residents(
                    Path("."),
                    topic_id="rogue_6",
                    speed_scale=1.0,
                    runtime_options=opts_visual,
                ),
                [102],
            )
            self.assertEqual(
                find_idle_residents(
                    Path("."),
                    topic_id="rogue_6",
                    speed_scale=1.0,
                    runtime_options=opts_none,
                ),
                [103],
            )

    def test_lua_verify_client_clock_runs_isolated_comparison(self):
        from arkrogue.cli.lua_cmd import _verify
        from arkrogue.player.lua_runner import validate_lua_report

        with TemporaryDirectory() as tmp:
            service = Mock(state=Path(tmp))
            baseline = {
                "schema": "arkrogue-lua-report-v2",
                "pid": 1,
                "session": 1,
                "clock_mode": "deterministic",
                "deterministic": True,
                "runtime_options": {
                    "clock_mode": "deterministic",
                    "unlock_fps": False,
                    "skip_audio_middleware": True,
                    "spine_skip": "visual",
                    "fast_gc": True,
                    "manual_tick": True,
                    "manual_tick_budget": 64,
                },
                "snapshot_sha256": "a" * 64,
                "script_path": "s.lua",
                "script_sha256": "b" * 64,
                "outcome": "win",
                "duration_frames": 100,
                "battle_end_frame": 100,
                "terminal_summary": {
                    "frame": 100,
                    "outcome": "win",
                    "life_point": 3,
                    "temp_life_point": 0,
                    "max_life_point": 3,
                    "remaining_enemies": 0,
                    "snapshot_captured": True,
                },
                "recorder_diagnostics": {
                    "first_error": None,
                    "error_count": 0,
                    "skipped_callbacks": {},
                    "last_tick_frame": 100,
                    "last_snapshot_frame": 100,
                    "terminal_present": True,
                    "truncated_sections": [],
                },
                "script_error": None,
                "failure_diagnosis": None,
                "executed_axis": [],
                "human_steps": [],
                "events": [],
                "snapshots": [],
            }
            validate_lua_report(baseline)
            client_rep = {
                **baseline,
                "clock_mode": "client",
                "deterministic": False,
                "runtime_options": {
                    "clock_mode": "client",
                    "unlock_fps": True,
                    "skip_audio_middleware": True,
                    "spine_skip": "visual",
                    "fast_gc": False,
                    "manual_tick": False,
                    "manual_tick_budget": 64,
                },
                "progress": {"action_error_count": 0, "assertion_failed_count": 0},
                "integrity": {"status": "complete"},
                "goal_losses": {"zero_loss_satisfied": True, "events": []},
                "anomalies": [],
                "_report_path": str(Path(tmp) / "client.lua.json"),
            }
            validate_lua_report(
                {
                    k: v
                    for k, v in client_rep.items()
                    if k
                    not in {
                        "progress",
                        "integrity",
                        "goal_losses",
                        "anomalies",
                        "_report_path",
                    }
                }
            )
            service.run_lua.return_value = client_rep
            args = SimpleNamespace(
                mode="replay",
                lua_action="verify",
                script=None,
                params=None,
                speed_scale=None,
                deterministic=False,
                runtime_config=None,
                pid=None,
                pids=None,
                use_residents=False,
                workers=1,
            )
            summary = _verify(
                service,
                args,
                baseline,
                {"roguelike": {"seed": 7}},
                standard=False,
                client_clock=True,
                jitter=0,
                samples=1,
            )
            service.run_lua.assert_called_once()
            _, kwargs = service.run_lua.call_args
            self.assertTrue(kwargs["headless"])
            self.assertEqual(kwargs["speed_scale"], 1.0)
            self.assertTrue(kwargs["runtime_options"].client_clock)
            service.run_lua_batch.assert_called_once()
            self.assertEqual(service.run_lua_batch.call_args[0][0], [])
            self.assertEqual(summary["total"], 1)
            self.assertEqual(summary["passed"], 1)
            self.assertEqual(summary["runs"][0]["mode"], "client_clock")
            self.assertEqual(summary["runs"][0]["clock_mode"], "client")
            self.assertIsNone(summary["runs"][0]["first_divergence_frame"])
