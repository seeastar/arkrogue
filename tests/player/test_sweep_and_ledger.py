import unittest

from arkrogue.player.sweep import grid_cases, encode_params, rank_key
from arkrogue.player.report_analysis import progress


class SweepTests(unittest.TestCase):
    def setUp(self):
        self.spec = {"operators": ["先锋", {"id": "输出", "level": 55}]}

    def test_grid(self):
        grid = {
            "operator_overrides": {
                "输出": [{"skill": 1}, {"skill": 2, "module": {"id": "a", "level": 2}}]
            },
            "params": {"pos": [[1, 2], [3, 4]], "delayed": [False, True]},
        }
        cases = list(grid_cases(self.spec, grid))
        self.assertEqual(len(cases), 8)
        self.assertEqual(
            cases[-1][0]["operators"][1],
            {"id": "输出", "level": 55, "skill": 2, "module": {"id": "a", "level": 2}},
        )
        self.assertEqual(cases[-1][2], {"pos": [3, 4], "delayed": True})
        self.assertEqual(self.spec["operators"][1], {"id": "输出", "level": 55})

    def test_reject_invalid_grid(self):
        for grid in [
            {"defaults": {}},
            {"params": {"x": []}},
            {"operator_overrides": {"未知": [{}]}},
            *[
                {"operator_overrides": {"输出": [{key: 2}]}}
                for key in ("id", "level", "mastery", "potential", "template")
            ],
        ]:
            with self.subTest(grid=grid), self.assertRaises(ValueError):
                list(grid_cases(self.spec, grid))
        with self.assertRaises(ValueError):
            encode_params({"x": "字" * 11000})

    def test_rank(self):
        def key(outcome, errors, actions):
            return rank_key(
                {
                    "progress": {
                        **progress({"outcome": outcome, "duration_frames": 0}),
                        "action_error_count": errors,
                        "action_count": actions,
                    }
                }
            )

        self.assertLess(key("win", 1, 10), key("lose", 0, 1))
        self.assertLess(key("win", 0, 10), key("win", 1, 1))
        self.assertLess(key("win", 0, 2), key("win", 0, 3))
