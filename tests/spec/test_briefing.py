"""Offline briefing uses deployment coordinates and resolved wave choices."""

import unittest

from arkrogue.core.contracts import validate
from arkrogue.spec.briefing import build_briefing


def _stage():
    start = {"row": 1, "col": 0}
    end = {"row": 0, "col": 0}
    spawn = {
        "actionType": 0,
        "key": "enemy",
        "count": 2,
        "interval": 1,
        "preDelay": 2,
        "routeIndex": 0,
        "managedByScheduler": True,
        "randomSpawnGroupKey": "choice",
    }
    return {
        "map_preview": {"grid": ["S", "E"]},
        "geometry": {
            "mapData": {
                "map": [[0], [1]],
                "tiles": [
                    {"tileKey": "tile_start", "buildableType": 0},
                    {"tileKey": "tile_end", "buildableType": 0},
                ],
            },
            "predefines": {
                "tokenInsts": [
                    {
                        "inst": {"characterKey": "box"},
                        "alias": "old",
                        "position": end,
                        "hidden": True,
                        "overrideSkillBlackboard": [
                            {"key": "branch_id", "valueStr": "source"}
                        ],
                    }
                ],
                "tokenCards": [{"inst": {"characterKey": "trap"}, "initialCnt": 5}],
            },
            "routes": [
                {
                    "startPosition": start,
                    "endPosition": end,
                    "checkpoints": [
                        {"type": 1, "time": 2},
                        {"type": 5, "time": 0},
                        {"type": 6, "time": 0, "position": {"row": 0, "col": 3}},
                    ],
                }
            ],
        },
        "devices": [],
        "waves": [
            {
                "preDelay": 1,
                "postDelay": 0,
                "fragments": [
                    {
                        "preDelay": 1,
                        "actions": [
                            spawn,
                            {**spawn, "key": "other"},
                            {**spawn, "actionType": 6, "key": "old"},
                        ],
                    }
                ],
            }
        ],
    }


class BriefingTest(unittest.TestCase):
    def setUp(self):
        self.details = _stage()
        self.panels = {
            "estimated": True,
            "enemies": [{"id": "enemy", "move_speed": 1}],
            "operators": [],
        }
        self.battle = {"stage": {"id": "demo", "difficulty": 1}}

    def test_selection_replaces_boxes_and_times_teleport(self):
        self.battle["roguelike"] = {
            "entry": {
                "random_spawns": {
                    "enable_actions": ["0:0:0"],
                    "disable_actions": ["0:0:1"],
                },
                "box_layout": {
                    "replace_types": ["box"],
                    "boxes": [
                        {
                            "type": "box",
                            "row": 1,
                            "col": 0,
                            "source_field": "predefines",
                            "source_alias": "old",
                            "branch_id": "source",
                        }
                    ],
                },
            }
        }
        brief = build_briefing(self.battle, self.details, self.panels)
        validate("cli/stage-briefing.schema.json", brief)
        self.assertEqual(brief["map"]["tiles"][0]["tile_key"], "tile_end")
        self.assertEqual(len(brief["devices"]), 1)
        device = brief["devices"][0]
        self.assertEqual((device["row"], device["hidden"]), (1, False))
        self.assertEqual(device["blackboard"][0]["valueStr"], device["alias"])
        self.assertEqual(brief["cards"][0]["id"], "trap")
        self.assertEqual(len(brief["waves"][0]["fragments"][0]["actions"]), 1)
        timeline = brief["timeline"]
        self.assertEqual(timeline["spawns"][0]["node_seconds"], [4, 6, 6, 6, 9])
        self.assertEqual(timeline["spawns"][1]["end_frame"], 300)
        self.assertEqual(timeline["peak"], {"count": 2, "seconds": [5]})

    def test_unlocked_candidates_and_unknown_wait(self):
        brief = build_briefing(self.battle, self.details, self.panels)
        self.assertEqual(brief["timeline"]["spawns"], [])
        self.assertTrue(brief["waves"][0]["fragments"][0]["actions"][0]["random"])
        self.details["geometry"]["routes"][0]["checkpoints"][0]["type"] = 9
        action = self.details["waves"][0]["fragments"][0]["actions"][0]
        action.update(randomSpawnGroupKey=None, hiddenGroup="extra")
        self.battle["roguelike"] = {
            "generated_effects": {
                "outer_buffs": [
                    {
                        "key": "level_hidden_group_enable",
                        "blackboard": [{"key": "key", "valueStr": "extra"}],
                    }
                ]
            }
        }
        timeline = build_briefing(self.battle, self.details, self.panels)["timeline"]
        self.assertEqual(len(timeline["spawns"]), 2)
        self.assertIsNone(timeline["spawns"][0]["end_seconds"])
        self.assertEqual(timeline["peak"]["count"], 0)
