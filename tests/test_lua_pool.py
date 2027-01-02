from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from arkrogue import ArkRogue
from arkrogue.cli.app import main
from arkrogue.cli.lua_cmd import _verify
from arkrogue.player.pool import run_lua_pool
from arkrogue.player.sweep import (
    grid_cases,
    ranking_table,
    aggregate_seed_runs,
    annotate_neighbors,
)


class PoolTests(TestCase):
    def setUp(self):
        self.service = Mock(state=Path("."))
        self.frozen = {"roguelike": {"topic_id": "rogue_6", "seed": 1}}
        self.jobs = [(self.frozen, {"sha256": str(i)}) for i in range(5)]
        self.results = []
        self.errors = []

    def execute(self, **options):
        run_lua_pool(
            self.service,
            self.jobs,
            lambda i, *args: self.results.append(i),
            on_error=lambda i, f, e: self.errors.append((i, e)),
            **options,
        )

    def test_parallel_and_ordered(self):
        barrier = Barrier(2, timeout=5)
        done = Event()

        def launch(*args, batch, **kwargs):
            batch(lambda request: {"session": 1}, lambda: {"pid": 42})

        def report(*args):
            index = int(args[-1]["sha256"])
            if index < 2:
                barrier.wait()
            if index == 0:
                self.assertTrue(done.wait(5))
            if index == 1:
                done.set()
            return {}, {}

        self.service._run.side_effect = launch
        with patch("arkrogue.player.pool._report", side_effect=report):
            self.execute(workers=2)
        self.assertEqual(self.results, list(range(5)))
        self.assertFalse(self.errors)

    def test_rebuild_after_disconnection(self):
        start = Mock(
            side_effect=[OSError("lost")] + [dict(session=i) for i in range(4)]
        )
        self.service._run.side_effect = lambda *a, batch, **kw: batch(
            start, lambda: dict(pid=1)
        )
        with patch("arkrogue.player.pool._report", return_value=({}, {})):
            self.execute()
        self.assertEqual(self.service._run.call_count, 2)
        self.assertEqual(self.results, [1, 2, 3, 4])
        self.assertEqual(self.errors[0][1]["integrity"], "incomplete")

    def test_resident_failure_and_recovery(self):
        barrier = Barrier(2, timeout=5)
        attempts = []

        def session(action="status", *, pid, **kwargs):
            if action == "start":
                attempts.append(pid)
                if len(attempts) <= 2:
                    barrier.wait()
                if pid == 1:
                    raise OSError("lost")
                return {"session": len(attempts)}
            if pid not in attempts:
                return dict(pid=pid)
            raise OSError("pipe closed")

        self.service.session.side_effect = session
        with (
            patch("arkrogue.player.pool.find_idle_residents", return_value=[1, 2]),
            patch(
                "arkrogue.player.run_recovery.recover_bound_run",
                return_value={"record": "report.json"},
            ) as recover,
            patch(
                "arkrogue.player.pool.read_lua_report", side_effect=lambda *a, **kw: {}
            ),
        ):
            self.execute(pids=[1, 2])
        self.assertEqual(len(self.errors), 1)
        self.assertEqual(attempts.count(1), 1)
        self.assertEqual(recover.call_count, 4)
        self.assertEqual(len(self.results), 4)
        self.service._run.assert_not_called()

    def test_recovered_job_does_not_send_next_case_to_dead_player(self):
        status = Mock(side_effect=[{"pid": 1}, OSError("closed"), {"pid": 2}])
        self.service._run.side_effect = lambda *args, batch, **kw: batch(
            lambda _: dict(session=1), status
        )
        with patch(
            "arkrogue.player.pool._report",
            side_effect=[({"recovered": True}, {})] + [({}, {})] * 4,
        ):
            self.execute()
        self.assertEqual(self.service._run.call_count, 2)
        self.assertEqual(self.results, list(range(5)))
        self.assertFalse(self.errors)

    def test_scripts_and_labels(self):
        spec = {"operators": ["a"]}
        grid = {
            "cases": [
                {"script": "left.lua", "label": "左", "params": {"x": 1}},
                {"script": "right.lua", "params": {"x": 2}},
            ],
            "seeds": [1, 2],
        }
        cases = list(grid_cases(spec, grid, default_script=None))
        self.assertEqual([c[0]["seed"] for c in cases], [1, 2, 1, 2])
        rows = [
            dict(
                case=i,
                script=path,
                label=label,
                params=params,
                operator_overrides=ops,
                integrity="incomplete",
                error="lost",
            )
            for i, (_, ops, params, path, label) in enumerate(cases)
        ]
        annotate_neighbors(rows)
        self.assertTrue(all(r["neighbor_zero_loss_rate"] is None for r in rows))
        rows = aggregate_seed_runs(rows)
        self.assertEqual(len(rows), 2)
        self.assertIn("思路/脚本", ranking_table(rows))
        self.assertIn("error", ranking_table(rows))
        with self.assertRaises(ValueError):
            list(grid_cases(spec, {"cases": [{}]}, default_script=None))

    def test_standard_precedes_headless_batch(self):
        with TemporaryDirectory() as tmp:
            self.service.state = Path(tmp)
            args = SimpleNamespace(workers=2, speed_scale=None)

            def batch(jobs, collect, **options):
                self.service.run_lua.assert_called_once()
                self.assertFalse(self.service.run_lua.call_args.kwargs["headless"])
                self.assertEqual(
                    self.service.run_lua.call_args.kwargs["runtime_options"].spine_skip,
                    "none",
                )
                self.assertEqual(options["workers"], 2)
                self.assertEqual(options["speed_scale"], 1.0)
                self.assertTrue(options["runtime_options"].client_clock)
                self.assertEqual(len(jobs), 4)
                for i, (current, _) in enumerate(jobs):
                    options["on_error"](
                        i, current, dict(error="lost", integrity="incomplete")
                    )

            self.service.run_lua_batch.side_effect = batch
            self.service.run_lua.return_value = dict(
                outcome="win",
                _report_path="standard.lua.json",
                duration_frames=1,
                progress={},
                integrity=dict(status="complete"),
                goal_losses=dict(zero_loss_satisfied=True),
                executed_axis=[],
            )
            with (
                patch("arkrogue.cli.lua_cmd.diagnosis_brief"),
                patch("arkrogue.cli.lua_cmd.first_divergence_frame", return_value=None),
            ):
                summary = _verify(
                    self.service,
                    args,
                    dict(executed_axis=[]),
                    self.frozen,
                    standard=True,
                    jitter=3,
                    samples=2,
                    seeds="2,3",
                )
            self.assertEqual(summary["runs"][0]["report"], "standard.lua.json")
            self.assertEqual(
                [r["mode"] for r in summary["runs"]],
                ["standard_render", "jitter", "jitter", "seed", "seed"],
            )

    def test_resident_cli(self):
        with (
            TemporaryDirectory() as state,
            ArkRogue(state=state) as service,
            patch("arkrogue.cli.app.ArkRogue", return_value=service),
            patch.object(service, "session") as session,
            patch("arkrogue.cli.app._publish"),
            patch("arkrogue.player.resident.launch_detached") as launch,
        ):
            self.assertEqual(
                main(["serve", "--count", "2", "--detach", "--headless"]), 0
            )
            launch.assert_called_once_with(
                service.state, ["serve", "--headless"], count=2
            )
            self.assertEqual(main(["session", "quit", "--all"]), 0)
            session.assert_called_once_with("quit", pid=None, all_sessions=True)
