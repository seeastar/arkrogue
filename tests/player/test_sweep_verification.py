import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from arkrogue.cli.lua_cmd import _BatchArchive, _original_strategy, _verify
from arkrogue.player.lua_runner import (
    first_divergence_frame,
    load_lua_script,
    summarize_verification,
)
from arkrogue.player.research_store import canonical_params_sha256
from arkrogue.player.sweep import (
    aggregate_seed_runs,
    annotate_neighbors,
    ranking_table,
    eligible,
    grid_cases,
    ranking_metrics,
    rank_key,
)
from arkrogue.player.report_analysis import progress


class SweepVerificationTests(TestCase):
    def test_numeric_neighbors_ignore_diagonals_and_other_skill_choices(self):
        rows = [
            dict(
                params={"x": x, "y": y},
                operator_overrides={"a": {"skill": skill}},
                integrity="complete",
                progress={"outcome": "win"},
                zero_loss_satisfied=zero,
            )
            for x, y, skill, zero in [
                (1, 0, 1, True),
                (3, 0, 1, True),
                (1, 2, 1, False),
                (3, 2, 1, False),
                (5, 2, 1, True),
                (5, 2, 2, True),
            ]
        ]
        annotate_neighbors(rows)
        self.assertEqual(rows[0]["neighbor_zero_loss_rate"], 0.5)
        self.assertEqual(rows[0]["robustness"], "平台")
        self.assertEqual(rows[4]["robustness"], "孤点")
        self.assertIsNone(rows[5]["neighbor_zero_loss_rate"])

    def test_explicit_cases(self):
        cases = list(
            grid_cases(
                {"operators": ["a"]},
                {
                    "cases": [
                        {"row": 1, "col": 2},
                        {
                            "params": {"row": 2, "col": 1},
                            "operator_overrides": {"a": {"skill": 2}},
                        },
                    ]
                },
            )
        )
        self.assertEqual(
            [c[2] for c in cases], [{"row": 1, "col": 2}, {"row": 2, "col": 1}]
        )
        self.assertEqual(cases[1][0]["operators"][0]["skill"], 2)

    def test_seed_expansion_preserves_stage_choices(self):
        spec = dict(
            operators=["a"],
            seed=9,
            box_layout={"boxes": []},
            special_enemies={"events": []},
            random_spawns={"selections": {"slot": "branch"}},
        )
        for dimensions in ({"cases": [{"x": 1}, {"x": 2}]}, {"params": {"x": [1, 2]}}):
            cases = list(grid_cases(spec, {**dimensions, "seeds": [0, 101]}))
            self.assertEqual(
                [(c["seed"], p["x"]) for c, _, p in cases],
                [(0, 1), (101, 1), (0, 2), (101, 2)],
            )
            for c, _, _ in cases:
                for key in ("box_layout", "special_enemies", "random_spawns"):
                    self.assertEqual(c[key], spec[key])
            self.assertEqual(next(grid_cases(spec, dimensions))[0]["seed"], 9)
        for seeds in ([], [False], [0, 0], ["1"], [-1], None):
            with self.assertRaises(ValueError):
                list(grid_cases(spec, {"seeds": seeds}))

    def test_seed_ranking_counts_incomplete_and_worst_single_game(self):
        def run(x, seed, loss, temp, integrity="complete"):
            return dict(
                case=x,
                seed=seed,
                params={"x": x},
                operator_overrides={},
                integrity=integrity,
                progress=dict(outcome="win", action_count=3),
                operator_deaths=0,
                permanent_loss_total=loss,
                temp_loss_total=temp,
                zero_loss_satisfied=not (loss or temp),
                first_loss_frame=50 if loss or temp else None,
            )

        rows = aggregate_seed_runs(
            [
                run(1, 1, 2, 0),
                run(1, 2, 0, 3),
                run(2, 1, 0, 0),
                run(2, 2, 4, 0),
                run(3, 1, 0, 0),
                run(3, 2, 0, 0, "incomplete"),
            ]
        )
        rows.sort(key=rank_key)
        self.assertEqual([row["case"] for row in rows], [2, 1, 3])
        self.assertEqual(rows[1]["worst_total_loss"], 3)
        self.assertEqual(rows[2]["complete_rate"], 0.5)
        self.assertEqual(rows[2]["win_rate"], 0.5)
        self.assertIn("1/2", ranking_table(rows))

    def test_ranking(self):
        base = {
            "integrity": "complete",
            "config_match": True,
            "progress": progress({"outcome": "lose", "duration_frames": 500}),
            "first_loss_frame": 100,
        }
        late = {
            **base,
            "progress": {**base["progress"], "action_count": 100},
            "first_loss_frame": 400,
        }
        self.assertLess(rank_key(late), rank_key(base))
        win = {**base, "progress": {**base["progress"], "outcome": "win"}}
        for row in ({**win, "integrity": "incomplete"}, {**win, "config_match": False}):
            self.assertFalse(eligible(row))
            self.assertLess(rank_key(base), rank_key(row))
        verified = {**win, "verification": {"passed": 3, "total": 3}}
        self.assertLess(rank_key(verified), rank_key(win))
        self.assertLess(
            rank_key({**win, "zero_loss_satisfied": True}), rank_key(verified)
        )

    def test_no_loss_exits_and_summons(self):
        row = ranking_metrics(
            {
                "integrity": {"status": "complete"},
                "goal_losses": {
                    "events": [
                        {"frame": 4, "delta_life": 1, "delta_temp": 0},
                        {"frame": 9, "delta_life": 0, "delta_temp": -1},
                    ],
                    "zero_loss_satisfied": False,
                    "permanent_loss_total": 0,
                    "temp_loss_total": 1,
                },
                "anomalies": [
                    {"category": c}
                    for c in ("operator_died", "no_loss_exit", "summon_died")
                ],
            }
        )
        self.assertEqual(
            (row["first_loss_frame"], row["operator_deaths"], row["loss_exit_count"]),
            (9, 1, 0),
        )

    def test_divergence_and_counts(self):
        for field in ("row", "col", "direction", "phase", "extra"):
            self.assertEqual(
                first_divergence_frame([{"frame": 5}], [{"frame": 5, field: 1}]), 5
            )
        self.assertEqual(
            first_divergence_frame(
                [],
                [],
                {"terminal_summary": {"frame": 8, "life_point": 1}},
                {"terminal_summary": {"frame": 8, "life_point": 0}},
            ),
            8,
        )
        summary = summarize_verification(
            [
                dict(outcome="win", integrity="incomplete"),
                dict(outcome="win", integrity="complete", zero_loss_satisfied=True),
                dict(
                    outcome="script_error",
                    integrity="complete",
                    progress={"action_error_count": 2},
                ),
            ]
        )
        self.assertEqual(
            [
                summary[k]
                for k in (
                    "total_attempts",
                    "valid_runs",
                    "wins",
                    "zero_loss_wins",
                    "action_errors",
                    "incomplete_runs",
                    "passed",
                )
            ],
            [3, 1, 1, 1, 2, 1, 1],
        )

    def test_original_script_archive_and_params(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "source.lua"
            script.write_bytes(b"function main() end")
            args = SimpleNamespace(
                report=root / "out.json",
                mode="script",
                params=None,
                script=None,
                research_dir=root,
                hypothesis="",
                speed_scale=16,
            )
            archive = _BatchArchive(args)
            params = {"col": 3}
            payload = archive.prepare(
                0, {}, dict(**load_lua_script(script), params_json=json.dumps(params))
            )
            archive.bind(payload, 123, 5)
            self.assertEqual(
                archive.store.load_request(payload["experiment_id"])["binding"][
                    "session"
                ],
                5,
            )
            script.write_bytes(b"changed")
            baseline = dict(
                script_path=str(script),
                script_sha256=payload["sha256"],
                params_sha256=canonical_params_sha256(params),
                experiment_id=payload["experiment_id"],
            )
            original, actual = _original_strategy(args, baseline, archive.store)
            self.assertEqual(original.read_bytes(), b"function main() end")
            self.assertEqual(actual, params)
            args.script = script
            with self.assertRaisesRegex(ValueError, "摘要"):
                _verify(None, args, baseline, {}, standard=False, jitter=1, samples=1)
            args.script = None
            args.params = '{"col":4}'
            with self.assertRaisesRegex(ValueError, "摘要"):
                _original_strategy(args, baseline, archive.store)
