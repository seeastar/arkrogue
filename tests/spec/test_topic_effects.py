"""Shared growth rules, stage diffing, relic inputs, and ending relic hints."""

from types import SimpleNamespace
import unittest

from arkrogue.spec.relic_inputs import relic_inputs
from arkrogue.spec.topics.effects import DevelopmentEffects, ZoneGrowth
from arkrogue.spec.topics.rogue_5.stages import (
    ending_relic_hints as rogue_5_ending_relic_hints,
)
from arkrogue.spec.topics.rogue_6.relic_rules import relic_rules as rogue_6_relic_rules
from arkrogue.spec.topics.rogue_6.stages import (
    ending_relic_hints as rogue_6_ending_relic_hints,
)
from arkrogue.spec.topics.stage_view import diff_emergency_stage, diff_stage_variants


class ZoneGrowthTests(unittest.TestCase):
    def test_separate_growth_rates_and_exclusions(self):
        growth = ZoneGrowth.from_percent(20, 30)
        total = growth.cumulative(2)
        self.assertAlmostEqual(total.atk, 1.44)
        self.assertAlmostEqual(total.max_hp, 1.69)
        buffs, traps = [], []
        growth.append_visit(
            buffs, traps, exclude_atk="first", exclude_hp="second", trap_ids="device"
        )

        def parameters(record):
            return {p["key"]: p["valueStr"] or p["value"] for p in record["blackboard"]}

        self.assertEqual(parameters(buffs[0])["selector.enemy_exclude"], "first")
        self.assertEqual(parameters(buffs[1])["selector.enemy_exclude"], "second")
        for attack, health in (buffs, traps):
            self.assertEqual(parameters(attack)["atk"], 1.2)
            self.assertEqual(parameters(health)["max_hp"], 1.3)

    def test_base_bonus_can_overflow_only_one_attribute(self):
        growth = ZoneGrowth.from_percent(0, 100)
        self.assertEqual(growth.cumulative(127).max_hp, 2**127)
        with self.assertRaises(OverflowError):
            growth.cumulative(127, base_hp=2)


class DevelopmentEffectsTests(unittest.TestCase):
    def test_percentage_accumulation_avoids_float_tail(self):
        bonuses = DevelopmentEffects()
        for _ in range(8):
            bonuses.add({"displayType": "display_bat_max_hp", "displayNum": 5})
        for num in (5, 5, 6, 10):
            bonuses.add({"displayType": "display_bat_attack", "displayNum": num})
        for _ in range(6):
            bonuses.add({"displayType": "display_bat_def", "displayNum": 5})
        self.assertEqual(bonuses.attributes, {"max_hp": 0.4, "atk": 0.26, "def": 0.3})


class StageVariantDiffTests(unittest.TestCase):
    def test_diff_stage_variants_detects_terrain_enemies_devices_and_groups(self):
        base = {
            "map_preview": {"rows": 2, "cols": 2, "grid": ["GG", "HG"]},
            "enemies": [
                {"id": "e1", "name": "敌人甲", "level": 0, "condition": None},
                {"id": "e2", "name": "敌人乙", "level": 0, "condition": None},
            ],
            "devices": [{"id": "d1", "name": "宝箱"}],
            "hidden_groups": {"g1": {}},
        }
        same = dict(base)
        self.assertIsNone(diff_stage_variants(base, same))

        variant = {
            "map_preview": {"rows": 2, "cols": 2, "grid": ["GG", "HH"]},
            "enemies": [
                {"id": "e1", "name": "敌人甲", "level": 1, "condition": None},
                {"id": "e3", "name": "敌人丙", "level": 0, "condition": None},
            ],
            "devices": [
                {"id": "d1", "name": "宝箱"},
                {"id": "d2", "name": "探险者"},
                {"id": "d3", "name": "隐藏装置"},
            ],
            "waves": [
                {
                    "fragments": [
                        {"actions": [{"actionType": 0, "key": "e1", "count": 4}]}
                    ]
                }
            ],
            "hidden_groups": {"g1": {}, "extra_enemy": {}},
        }
        base_with_waves = {
            **base,
            "waves": [
                {
                    "fragments": [
                        {"actions": [{"actionType": 0, "key": "e1", "count": 2}]}
                    ]
                }
            ],
        }
        diff = diff_stage_variants(base_with_waves, variant)
        self.assertTrue(diff["terrain_changed"])
        self.assertEqual([r["id"] for r in diff["enemies_added"]], ["e3"])
        self.assertEqual([r["id"] for r in diff["enemies_removed"]], ["e2"])
        self.assertEqual(diff["enemies_changed"][0]["to_level"], 1)
        self.assertEqual(
            diff["spawn_counts_changed"],
            [{"id": "e1", "name": "敌人甲", "from_count": 2, "to_count": 4}],
        )
        self.assertEqual(
            diff["devices_added"],
            [{"name": "探险者", "count": 1}, {"name": "隐藏装置", "count": 1}],
        )
        self.assertEqual(diff["hidden_groups_added"], ["extra_enemy"])

    def test_diff_emergency_stage_detects_elite_desc_runes_spawns_and_devices(self):
        waves = [
            {
                "fragments": [
                    {
                        "actions": [
                            {"actionType": 0, "key": "e1", "count": 2},
                            {
                                "actionType": 0,
                                "key": "e2",
                                "count": 3,
                                "hiddenGroup": "normal_only",
                            },
                            {
                                "actionType": 0,
                                "key": "e3",
                                "count": 2,
                                "hiddenGroup": "elite_only",
                            },
                            {
                                "actionType": 0,
                                "key": "e1",
                                "count": 2,
                                "hiddenGroup": "elite_only",
                            },
                            {
                                "actionType": 0,
                                "key": "trap_065_normbox",
                                "count": 1,
                                "hiddenGroup": "elite_only",
                            },
                        ]
                    }
                ]
            }
        ]
        runes = [
            {
                "key": "level_hidden_group_enable",
                "difficultyMask": 1,
                "blackboard": [{"key": "key", "valueStr": "normal_only"}],
            },
            {
                "key": "level_hidden_group_enable",
                "difficultyMask": 2,
                "blackboard": [{"key": "key", "valueStr": "elite_only"}],
            },
            {
                "key": "enemy_attribute_mul",
                "difficultyMask": 2,
                "blackboard": [
                    {"key": "max_hp", "value": 1.3},
                    {"key": "atk", "value": 1.2},
                ],
            },
            {
                "key": "enemy_attribute_add",
                "difficultyMask": 2,
                "blackboard": [
                    {"key": "enemy", "valueStr": "e3"},
                    {"key": "magic_resistance", "value": 15},
                ],
            },
            {
                "key": "level_enemy_replace",
                "difficultyMask": 2,
                "blackboard": [
                    {"key": "key", "valueStr": "e2"},
                    {"key": "value", "valueStr": "e3"},
                ],
            },
        ]
        enemies = [
            {"id": "e1", "name": "恐鱼", "level": 0, "condition": "正常波次"},
            {"id": "e2", "name": "普通怪", "level": 0, "condition": "条件出场"},
            {"id": "e3", "name": "精英怪", "level": 0, "condition": "条件出场"},
        ]
        normal = {
            "enemies": enemies,
            "waves": waves,
            "geometry": {"runes": runes, "mapData": {"tags": []}},
            "hidden_groups": {"normal_only": True, "elite_only": False},
            "stage_devices": [{"id": "trap_1", "name": "补给站", "count": 1}],
        }
        emergency = {
            "enemies": enemies,
            "waves": waves,
            "geometry": {"runes": runes, "mapData": {"tags": []}},
            "hidden_groups": {"normal_only": False, "elite_only": True},
            "stage_devices": [
                {"id": "trap_1", "name": "补给站", "count": 1},
                {"id": "trap_2", "name": "紧急装置", "count": 1},
            ],
        }
        diff = diff_emergency_stage(
            normal,
            emergency,
            elite_desc="附加条件：将会出现更多精英敌人，敌人的攻击力和生命值提升",
        )
        self.assertEqual(
            diff["elite_desc"], "将会出现更多精英敌人，敌人的攻击力和生命值提升"
        )
        self.assertEqual(
            diff["rune_notes"],
            [
                "全体敌人：生命 +30%，攻击 +20%",
                "精英怪：法抗 +15",
                "敌人替换：普通怪 → 精英怪",
            ],
        )
        self.assertEqual(
            diff["enemies_added"], [{"id": "e3", "name": "精英怪", "count": 2}]
        )
        self.assertEqual(
            diff["enemies_removed"], [{"id": "e2", "name": "普通怪", "count": 3}]
        )
        self.assertEqual(
            diff["spawn_counts_changed"],
            [{"id": "e1", "name": "恐鱼", "from_count": 2, "to_count": 4}],
        )
        self.assertEqual(diff["devices_added"], [{"name": "紧急装置", "count": 1}])
        self.assertNotIn("devices_removed", diff)


class RelicLayerInferenceTests(unittest.TestCase):
    def test_relic_inputs_infers_layer_counters_limits_and_state_driven(self):
        catalog = SimpleNamespace(
            data={
                "relics": {
                    "suili": {
                        "name": "“岁厉”",
                        "buffs": [
                            {
                                "key": "layer_battle_get_candle",
                                "blackboard": [{"key": "max", "value": 15.0}],
                            },
                            {
                                "key": "global_buff_layer",
                                "blackboard": [{"key": "max_stack_cnt", "value": 15.0}],
                            },
                        ],
                    },
                    "qixin": {
                        "name": "契心聆铃",
                        "buffs": [
                            {
                                "key": "layer_battle_get_candle",
                                "blackboard": [{"key": "max", "value": 4.0}],
                            },
                            {"key": "global_buff_layer", "blackboard": []},
                        ],
                    },
                    "chalice": {
                        "name": "金酒之杯",
                        "buffs": [
                            {
                                "key": "layer_char_attribute_add",
                                "blackboard": [
                                    {"key": "stack_by_res", "valueStr": "rogue_5_gold"}
                                ],
                            }
                        ],
                    },
                    "voucher": {
                        "name": "鲍老板的凭证",
                        "buffs": [
                            {
                                "key": "level_init_cost_add_by_layer",
                                "blackboard": [
                                    {"key": "stack_by_res", "valueStr": "rogue_5_gold"}
                                ],
                            }
                        ],
                    },
                    "suihua": {
                        "name": "“岁花”",
                        "buffs": [{"key": "global_buff_normal", "blackboard": []}],
                    },
                    "lost_key": {
                        "name": "失落之钥",
                        "buffs": [{"key": "player_level_rewards", "blackboard": []}],
                    },
                    "altar": {
                        "name": "圆石祭坛",
                        "buffs": [
                            {
                                "key": "layer_after_battle_data",
                                "blackboard": [{"key": "max", "value": 10.0}],
                            },
                            {"key": "layer_char_attribute_mul", "blackboard": []},
                        ],
                    },
                },
                "theme_inputs": {},
            }
        )
        inferred = relic_inputs(catalog)
        self.assertEqual(inferred["suili"]["counter"], "通过作战成为伺烛客次数")
        self.assertEqual(inferred["suili"]["layer_max"], 15)
        self.assertEqual(inferred["qixin"]["layer_max"], 4)
        self.assertTrue(inferred["chalice"]["state_driven"])
        self.assertNotIn("counter", inferred["chalice"])
        self.assertTrue(inferred["voucher"]["state_driven"])
        self.assertNotIn("counter", inferred["voucher"])
        self.assertNotIn("counter", inferred["suihua"])
        self.assertNotIn("counter", inferred["lost_key"])

        with_r6 = relic_inputs(catalog, rules=rogue_6_relic_rules)
        self.assertEqual(with_r6["altar"]["counter"], "已有永久加成层数")
        self.assertEqual(with_r6["altar"]["layer_max"], 10)


class EndingRelicHintsTests(unittest.TestCase):
    def test_rogue_5_and_rogue_6_ending_hints_deduplicate_required_relics(self):
        r5_catalog = {
            "relics": {
                f"rogue_5_relic_final_{i}": {
                    "id": f"rogue_5_relic_final_{i}",
                    "name": f"界园结局藏品{i}",
                    "usage": f"效果{i}",
                }
                for i in range(1, 11)
            }
        }
        b6 = rogue_5_ending_relic_hints(r5_catalog, "ro5_b_6@1")
        self.assertEqual(
            [r["id"] for r in b6["recommended"]],
            ["rogue_5_relic_final_2", "rogue_5_relic_final_1"],
        )
        b10_b = rogue_5_ending_relic_hints(r5_catalog, "ro5_b_10_b")
        self.assertEqual(
            [r["id"] for r in b10_b["recommended"]], ["rogue_5_relic_final_8"]
        )
        self.assertEqual(
            [r["id"] for r in b10_b["optional"]], ["rogue_5_relic_final_4"]
        )

        r6_catalog = {
            "relics": {
                f"rogue_6_relic_final_{i}": {
                    "id": f"rogue_6_relic_final_{i}",
                    "name": f"树海结局藏品{i}",
                    "usage": f"效果{i}",
                }
                for i in range(1, 11)
            }
        }
        r6_b6 = rogue_6_ending_relic_hints(r6_catalog, "ro6_b_6")
        self.assertEqual(
            [r["id"] for r in r6_b6["recommended"]], ["rogue_6_relic_final_3"]
        )
        self.assertEqual(len(r6_b6["optional"]), 3)
        r6_b7_b = rogue_6_ending_relic_hints(r6_catalog, "ro6_b_7_b")
        self.assertEqual(
            [r["id"] for r in r6_b7_b["recommended"]], ["rogue_6_relic_final_8"]
        )
        self.assertEqual(r6_b7_b["optional"], [])
