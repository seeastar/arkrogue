import unittest

from arkrogue.spec.range_analysis import (
    check_placement,
    find_placements,
    rotate_offset,
    resolve_operator_ranges,
)
from .test_catalog_operator_search import catalog


class PlacementTest(unittest.TestCase):
    def setUp(self):
        self.board = {
            "map": {
                "tiles": [
                    dict(
                        row=r,
                        col=c,
                        buildable_type="RANGED",
                        deployment_forbidden=(c != 0 or r != 1),
                    )
                    for r in range(3)
                    for c in range(4)
                ]
            },
            "devices": [
                dict(
                    name="反弹",
                    id="box",
                    alias="a",
                    row=1,
                    col=2,
                    hidden=False,
                    description="反弹伤害",
                )
            ],
            "routes": [
                dict(
                    extra=False,
                    route_index=0,
                    nodes=[
                        dict(kind="START", row=0, col=1),
                        dict(kind="END", row=2, col=1),
                    ],
                )
            ],
        }
        self.ranges = {
            "normal": {"direction": 1, "grids": [dict(row=0, col=1)]},
            "extended": {"direction": 1, "grids": [dict(row=0, col=i) for i in (1, 2)]},
        }

    def test_rotation(self):
        self.assertEqual(
            [rotate_offset(1, 2, 1, d) for d in ("up", "right", "down", "left")],
            [(2, -1), (1, 2), (-2, 1), (-1, -2)],
        )
        self.assertEqual(rotate_offset(2, -1, 0, "right"), (1, 2))

    def test_module_and_route(self):
        p = resolve_operator_ranges(catalog(), "unit:1", ranges=self.ranges, module="m")
        self.assertEqual(p["range_source"], "module")
        hit = check_placement(self.board, p, row=1, col=0, direction="right")
        self.assertTrue(hit["hit_devices"][0]["normal"])
        self.assertEqual(hit["covered_routes"][0]["skill"], 1)
        self.assertFalse(
            find_placements(self.board, p, cover_route=[0], avoid_device=["反弹"])[
                "total"
            ]
        )
        self.assertEqual(find_placements(self.board, p, cover=[(1, 1)])["total"], 1)
        with self.assertRaises(ValueError):
            check_placement(self.board, p, row=1, col=1, direction="left")
        with self.assertRaises(ValueError):
            find_placements(self.board, p, avoid_device=["不存在"])

    def test_dynamic_skill_and_scope(self):
        data = catalog()
        phase = data.data["modules"]["m"]["battle_data"]["phases"][0]
        phase["parts"] = [
            {
                "overrideTraitDataBundle": {
                    "candidates": [
                        {"additionalDescription": "每有一个单位在场，攻击距离+1"}
                    ]
                }
            }
        ]
        data.data["skills"]["s"]["levels"][0]["rangeId"] = "extended"
        p = resolve_operator_ranges(data, "unit", ranges=self.ranges, module="m")
        self.assertEqual(p["range_id"], "normal")
        self.assertIn("攻击距离", p["dynamic_range_warnings"][0])
        args = dict(cover_route=[0], avoid=[(1, 2)])
        self.assertFalse(find_placements(self.board, p, **args)["total"])
        self.assertEqual(
            find_placements(self.board, p, scope="normal", **args)["total"], 1
        )
        self.board["routes"][0]["nodes"].insert(1, {"kind": "DISAPPEAR"})
        self.assertFalse(find_placements(self.board, p, cover_route=[0])["total"])
