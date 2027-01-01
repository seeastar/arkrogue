"""Single-slot tactical tools and independent device sources."""

import unittest

from arkrogue.core.errors import DomainError
from arkrogue.materials.catalog.battle_details import stage_devices
from arkrogue.materials.catalog.topics.active_tools import active_tools
from arkrogue.spec.compiler import inspect_spec
from arkrogue.spec.resolution.models import ValidatedConfiguration
from tests.cli.test_spec_adapter import fixture_catalog, fixture_spec


class ActiveToolTests(unittest.TestCase):
    def setUp(self):
        self.key = "rogue_6_active_tool_2"
        detail = {
            "items": {
                self.key: {"type": 13, "name": "支援地雷组"},
                "other": {"type": 13},
            },
            "traps": {
                self.key: {
                    "itemId": self.key,
                    "trapId": "trap_012_mine",
                    "trapDesc": "地雷",
                }
            },
            "relics": {
                self.key: {
                    "buffs": [
                        {
                            "key": "misc_insert_token_card",
                            "blackboard": [
                                {"key": "cnt", "value": 3.0},
                                {"key": "token_key", "valueStr": "trap_012_mine"},
                            ],
                        }
                    ]
                }
            },
        }
        self.catalog = fixture_catalog()
        self.catalog.data["extensions"]["exploration"] = {
            "active_tools": active_tools(detail, "rogue_6")
        }
        self.spec = fixture_spec()

    def test_one_effect_for_three_mines_and_empty_slot(self):
        empty = inspect_spec(self.spec, self.catalog)
        self.assertNotIn(
            "extra_buffs", empty["battle_input"]["roguelike"]["topic_entry"]
        )
        self.spec["topic"] = {"active_tool": self.key}
        result = inspect_spec(self.spec, self.catalog)
        self.assertTrue(result["valid"], result["errors"])
        snapshot = result["battle_input"]
        extras = snapshot["roguelike"]["topic_entry"]["extra_buffs"]
        self.assertEqual(extras, [{"id": self.key, "layer": 1}])
        self.assertEqual(result["summary"]["effects"][0]["name"], "支援地雷组 ×3")
        ValidatedConfiguration.from_frozen(snapshot)
        for invalid in (
            [dict(id=self.key, layer=2)],
            extras * 2,
            [dict(id="rogue_4_active_tool_2", layer=1)],
        ):
            snapshot["roguelike"]["topic_entry"]["extra_buffs"] = invalid
            with self.assertRaises(DomainError):
                ValidatedConfiguration.from_frozen(snapshot)

    def test_wrong_topic_and_manual_counts_rejected(self):
        for value in (
            "rogue_5_active_tool_2",
            "rogue_6_active_tool_999",
            [self.key, self.key],
            {"id": self.key, "layer": 2},
        ):
            self.spec["topic"] = {"active_tool": value}
            result = inspect_spec(self.spec, self.catalog)
            self.assertFalse(result["valid"], value)

    def test_random_source_does_not_modify_selected_tool(self):
        from arkrogue.spec.active_tools import device_sources

        self.catalog.data["relics"]["random"] = {
            "name": "随机赠送",
            "buffs": [
                {
                    "key": "misc_random_insert_token_card",
                    "blackboard": [
                        {"key": "token_key", "valueStr": "trap_012_mine|second"},
                        {"key": "count", "value": 1},
                    ],
                }
            ],
        }
        snapshot = {
            "roguelike": {
                "topic_id": "rogue_6",
                "relics": [{"id": "random"}],
                "topic_entry": {"extra_buffs": [{"id": self.key, "layer": 1}]},
            }
        }
        sources = device_sources(snapshot, self.catalog, {})
        self.assertEqual([s["category"] for s in sources], ["战术道具", "藏品装置"])
        self.assertIn("支援地雷组、second", sources[1]["description"])
        self.assertEqual(sources, device_sources(snapshot, self.catalog, {}))
        self.assertEqual(len(snapshot["roguelike"]["topic_entry"]["extra_buffs"]), 1)

    def test_stage_cards_separate_from_placed_and_hidden_devices(self):
        token = {"inst": {"characterKey": "trap_012_mine"}}
        geometry = {
            "predefines": {
                "tokenInsts": [token, dict(token, hidden=True)],
                "tokenCards": [dict(token, initialCnt=3)],
            },
            "hardPredefines": {"tokenInsts": [token]},
        }
        normal = list(stage_devices(geometry, 1))
        self.assertEqual(
            [(r["placed"], r["count"]) for r in normal], [(False, 3), (True, 1)]
        )
        self.assertEqual(len(list(stage_devices(geometry, 2))), 3)
