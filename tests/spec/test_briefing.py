"""Offline briefing uses deployment coordinates and resolved wave choices."""

import unittest

from arkrogue.core.contracts import validate
from arkrogue.spec.briefing import build_briefing
from arkrogue.spec.tactical import format_summary
from arkrogue.spec.topics.effects import _record
from types import SimpleNamespace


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

    def test_economy(self):
        brief = build_briefing(self.battle, self.details, self.panels)
        self.assertIsNone(brief.pop("economy"))
        validate("cli/stage-briefing.schema.json", brief)
        geometry = self.details["geometry"]
        geometry["options"] = dict(
            initialCost=10,
            maxCost=99,
            costIncreaseTime=1,
            characterLimit=6,
            maxLifePoint=3,
        )
        geometry["runes"] = [
            dict(_record("level_init_cost_add", value=1), difficultyMask=1),
            dict(_record("level_init_cost_add", value=80), difficultyMask=2),
        ]
        self.battle["roguelike"] = {
            "gold": 8,
            "entry": {"initial_cost": 13},
            "generated_effects": {
                "runes": [_record("level_cost_increase_time_mul", scale=1.25)],
                "outer_buffs": [
                    _record("level_max_cost_set", value=50),
                    _record("level_max_cost_add", max_cost=1),
                    _record("level_life_point_add", value=2),
                ],
            },
            "squad": {"id": "group"},
            "relics": [{"id": "r", "layer": 3}],
        }
        catalog = SimpleNamespace(
            data={
                "squads": {
                    "group": {"buffs": [_record("level_char_limit_add", value=-1)]}
                },
                "relics": {
                    "r": {
                        "buffs": [
                            _record(
                                "level_init_cost_add_by_layer",
                                value=3,
                                stack_by_res="rogue_6_gold",
                                stack_by_res_cnt=3,
                            ),
                            _record("layer_level_char_limit_add", value=1),
                        ]
                    }
                },
            }
        )
        brief = build_briefing(self.battle, self.details, self.panels, catalog)
        validate("cli/stage-briefing.schema.json", brief)
        self.assertEqual(brief["economy"]["base"]["initial_cost"], 10)
        self.assertEqual(
            brief["economy"]["effective"],
            dict(
                initial_cost=20,
                max_cost=51,
                cost_increase_time=1.25,
                character_limit=8,
                max_life_point=5,
                cost_per_second=0.8,
            ),
        )
        self.assertEqual(brief["economy"]["modifiers"][-1]["source"], "r")
        text = format_summary(brief)
        self.assertIn("费用 初始 20", text)
        self.assertIn("部署上限 8", text)
        self.assertIn("0.80/秒", text)
        self.assertLessEqual(len(text.encode()), 3072)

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
