import unittest

from arkrogue.spec.range_analysis import check_placement, find_placements


class ScoutCoverageTest(unittest.TestCase):
    def setUp(self):
        self.brief = {
            "map": {
                "tiles": [
                    dict(
                        row=0,
                        col=c,
                        buildable_type="RANGED",
                        deployment_forbidden=c != 0,
                    )
                    for c in range(3)
                ]
            },
            "routes": [],
            "devices": [],
            "panels": {
                "enemies": [{"id": "a", "name": "甲"}, {"id": "b", "name": "乙"}]
            },
        }
        self.profile = {
            "templates": {
                "normal": {"direction": 1, "grids": [dict(row=0, col=1)]},
                "skill": {"direction": 1, "grids": [dict(row=0, col=2)]},
            },
            "position": "RANGED",
            "extra_relative_tiles": [],
        }
        self.scout = {
            "sample_interval": 5,
            "duration_frames": 20,
            "events": [
                dict(kind="enemy_spawned", frame=0, instance_uid=1),
                dict(kind="enemy_leaked", frame=18, instance_uid=1),
            ],
            "samples": [
                dict(
                    frame=frame,
                    enemies=[dict(id="a", instance_uid=1, row=0, col=col)]
                    + (
                        [dict(id="b", instance_uid=2, row=0, col=1)]
                        if frame == 5
                        else []
                    ),
                )
                for frame, col in [(0, 1), (5, 1), (10, 2), (15, 1)]
            ],
        }

    def test_gaps_peak_and_leak(self):
        result = check_placement(
            self.brief, self.profile, row=0, col=0, direction="right", scout=self.scout
        )
        normal = result["normal"]
        self.assertEqual(normal["peak_concurrent_enemies"], 2)
        self.assertEqual(normal["peak_frame"], 5)
        self.assertEqual(normal["total_target_frames"], 18)
        self.assertEqual([row["frames"] for row in normal["enemy_windows"]], [10, 5, 3])
        self.assertEqual(result["skill"]["total_target_frames"], 5)

    def test_name_filter_and_sort(self):
        result = find_placements(
            self.brief,
            self.profile,
            scout=self.scout,
            target_enemy=["甲"],
            scope="normal",
            limit=1,
        )
        best = result["placements"][0]
        self.assertEqual(best["dir"], "right")
        self.assertEqual(best["total_target_frames"], 13)
        with self.assertRaises(ValueError):
            find_placements(self.brief, self.profile, sort_by="peak_enemies")
