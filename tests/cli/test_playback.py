import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arkrogue.cli.app import _host_flags, _parser
from arkrogue.player.host import PlayerHost
from arkrogue.player.process import PlayerProcess
from arkrogue.player.protocol import PlayerState


class PlaybackTests(unittest.TestCase):
    def test_launch_flags(self):
        parser = _parser()
        for command in (["run", "battle.json"], ["serve", "--detach"]):
            args = parser.parse_args([*command, "--headless", "--speed-scale", "8.5"])
            flags = _host_flags(args)
            self.assertTrue(flags["headless"])
            self.assertEqual(flags["speed_scale"], 8.5)
        args_max = parser.parse_args(["serve", "--headless", "--speed-scale", "100"])
        self.assertEqual(_host_flags(args_max)["speed_scale"], 100.0)
        for value in ("0.99", "100.1", "nan", "inf"):
            with (
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                parser.parse_args(["serve", "--speed-scale", value])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parser.parse_args(["run", "battle.json", "--headless", "--review-result"])

    @patch("arkrogue.player.process._apis")
    def test_engine_arguments(self, _apis):
        standard = PlayerProcess()._playback_arguments()
        self.assertIn("-screen-width", standard)
        self.assertNotIn("--headless", standard)
        self.assertNotIn("--hidden-window", standard)
        direct = PlayerProcess(
            headless=True, speed_scale=16, no_graphics=True
        )._playback_arguments()
        self.assertEqual(
            direct, ["--headless", "--speed-scale", "16.0", "-batchmode", "-nographics"]
        )
        hidden = PlayerProcess(headless=True, speed_scale=16)._playback_arguments()
        self.assertEqual(hidden[:3], ["--hidden-window", "--speed-scale", "16.0"])
        self.assertIn("--hidden-window", hidden)
        self.assertIn("-batchmode", hidden)
        self.assertNotIn("--headless", hidden)
        self.assertNotIn("-nographics", hidden)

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
