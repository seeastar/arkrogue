"""Exercise Python coordinator ownership and leases, without launching Unity."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest import TestCase
from unittest.mock import Mock, patch

from arkrogue.player.protocol import PlayerState
from arkrogue.player.resident import (
    ResidentEndpoint,
    discover_resident_pid,
    list_resident_sessions,
    submit,
)
from arkrogue.player.task_pool import close_task, task_pool, task_status


class TaskPoolTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.pid = os.getpid()
        self.host = Mock(runtime_directory=self.root)
        self.status = dict(
            pid=self.pid,
            launch_id="one",
            speed_scale=16,
            headless=True,
            state=PlayerState.EnvironmentReady,
            session=1,
        )
        self.host.snapshot.return_value = self.host.refresh.return_value = self.status
        self.endpoint = self.enterContext(
            ResidentEndpoint(
                self.root,
                self.pid,
                self.host,
                Mock(return_value={"session": 2}),
                topic_id="rogue_6",
                task_id="a",
            )
        )

    def serve(self):
        done = Event()

        def loop():
            while not done.is_set() and not self.endpoint.closing:
                self.endpoint.poll(self.status)

        thread = Thread(target=loop)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(done.set)

    def test_task_reuses_own_session_without_exposing_it_to_manual_calls(self):
        self.serve()
        self.assertEqual(list_resident_sessions(self.root), [])
        with self.assertRaises(RuntimeError):
            discover_resident_pid(self.root)
        with self.assertRaises(ValueError):
            submit(self.root, self.pid, dict(operation="quit"))
        self.assertEqual(close_task(self.root, "b")["closed"], [])
        with self.assertRaises(ValueError):
            task_status(self.root, "a", self.pid, "other")
        with patch(
            "arkrogue.player.task_pool.launch_detached",
            side_effect=RuntimeError("full"),
        ) as launch:
            for _ in range(2):
                with task_pool(
                    self.root,
                    "a",
                    "rogue_6",
                    2,
                    16,
                    records_directory=self.root / "a" / "records",
                ) as pids:
                    self.assertEqual(pids, [self.pid])
                    self.assertEqual(
                        pids.records_directory, self.root / "a" / "records"
                    )
                    args = launch.call_args.args[1]
                    self.assertEqual(
                        args[args.index("--task-records") + 1],
                        str(pids.records_directory),
                    )
                    binding = pids.bindings[self.pid]
                    self.assertNotIn("token", binding)
                    self.assertEqual(close_task(self.root, "a")["closed"], [])
                    self.assertEqual(
                        task_status(self.root, "a", self.pid, "one")["session"], 1
                    )
                    result = submit(
                        self.root,
                        self.pid,
                        dict(
                            operation="start",
                            task_binding=binding,
                            kind="frozen",
                            value={},
                        ),
                    )
                    self.assertEqual(result["session"], 2)
            for task, speed in [("a", 8), ("b", 16)]:
                with (
                    self.assertRaisesRegex(RuntimeError, "full"),
                    task_pool(
                        self.root,
                        task,
                        "rogue_6",
                        1,
                        speed,
                        records_directory=self.root / task / "records",
                    ),
                ):
                    self.fail("unrelated Player was reserved")
        self.host.close.assert_not_called()
        self.assertEqual(close_task(self.root, "a")["closed"], [self.pid])
        self.host.close.assert_called_once()

    def test_request_rechecks_guards_after_reservation(self):
        binding = dict(
            self.endpoint.task.identity, client_pid=self.pid, reservation="r"
        )
        self.endpoint.dispatch(dict(operation="reserve", task_binding=binding))
        request = dict(operation="start", kind="frozen", value={}, task_binding=binding)
        for field in (
            "state_root",
            "task_id",
            "launch_id",
            "speed_scale",
            "reservation",
        ):
            with self.assertRaises(ValueError):
                self.endpoint.dispatch(
                    dict(request, task_binding={**binding, field: "wrong"})
                )
        self.status.update(state=PlayerState.Running, active_session=2)
        with self.assertRaises(ValueError):
            self.endpoint.dispatch(request)
        with self.assertRaises(ValueError):
            self.endpoint.dispatch(
                dict(operation="end", task_binding=binding, session=1)
            )
        self.endpoint.start.assert_not_called()
        self.host.control.assert_not_called()

    def test_long_battle_and_reservation_do_not_consume_idle_timeout(self):
        binding = dict(
            self.endpoint.task.identity, client_pid=self.pid, reservation="r"
        )
        owner = self.endpoint.task
        with patch("arkrogue.player.task_pool.time.monotonic") as now:
            now.return_value = 50
            self.endpoint.dispatch(dict(operation="reserve", task_binding=binding))
            now.return_value += 601
            self.assertFalse(owner.expired(self.status))
            self.endpoint.dispatch(dict(operation="release", task_binding=binding))
            for changes in (
                dict(state=PlayerState.Running),
                dict(connection_uncertain=True),
                dict(pipe_busy=True),
            ):
                now.return_value += 601
                self.assertFalse(owner.expired({**self.status, **changes}))
            self.assertFalse(owner.expired(self.status))
            now.return_value += 599
            self.endpoint.dispatch(dict(operation="status", task_binding=binding))
            self.assertFalse(owner.expired(self.status))
            self.assertEqual(owner.expired(self.status), False)
            now.return_value += 1
            self.endpoint.poll(self.status)
        self.host.close.assert_called_once()

    def test_task_pool_isolates_runtime_fingerprint(self):
        from arkrogue.player.runtime_config import RuntimeOptions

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
        self.status["speed_scale"] = 1.0
        self.status["runtime_fingerprint"] = opts_visual.fingerprint()
        self.endpoint.__exit__(None, None, None)
        self.endpoint = self.enterContext(
            ResidentEndpoint(
                self.root,
                self.pid,
                self.host,
                Mock(return_value={"session": 3}),
                topic_id="rogue_6",
                task_id="a",
            )
        )
        self.serve()
        with patch(
            "arkrogue.player.task_pool.launch_detached",
            side_effect=RuntimeError("full"),
        ):
            with task_pool(
                self.root,
                "a",
                "rogue_6",
                1,
                1.0,
                records_directory=self.root / "a" / "records",
                runtime_options=opts_visual,
            ) as pids:
                self.assertEqual(pids, [self.pid])
            with (
                self.assertRaisesRegex(RuntimeError, "full"),
                task_pool(
                    self.root,
                    "a",
                    "rogue_6",
                    1,
                    1.0,
                    records_directory=self.root / "a" / "records",
                    runtime_options=opts_none,
                ),
            ):
                self.fail("mismatched runtime_fingerprint was reserved")
