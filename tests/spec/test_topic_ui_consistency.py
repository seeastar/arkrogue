"""Regression tests for cross-topic catalog & UI consistency."""

from types import SimpleNamespace
import unittest

from arkrogue.spec.catalog_views import catalog_rows as common_catalog_rows
from arkrogue.spec.relic_inputs import classify_relic_status, has_battle_effect
from arkrogue.spec.topics.effect_estimates import estimate_relic_effect
from arkrogue.spec.topics.effects import (
    development_has_battle_effect,
    format_development_description,
)
from arkrogue.spec.topics.registry import list_topics
from arkrogue.spec.topics.rogue_5.topic import _build_copper_groups
from arkrogue.spec.topics.rogue_6 import catalog_views as r6_catalog_views
from arkrogue.spec.topics.rogue_6 import topic as r6_topic


class TopicUiConsistencyTests(unittest.TestCase):
    def test_has_battle_effect_distinguishes_combat_and_exploration_buffs(self):
        self.assertTrue(
            has_battle_effect(
                {
                    "buffs": [
                        {
                            "key": "char_attribute_mul",
                            "blackboard": [{"key": "atk", "value": 0.1}],
                        }
                    ]
                }
            )
        )
        self.assertTrue(
            has_battle_effect(
                {"buffs": [{"key": "misc_shuffle_deck_atk", "blackboard": []}]}
            )
        )
        self.assertTrue(
            has_battle_effect(
                {"buffs": [{"key": "misc_insert_token_card", "blackboard": []}]}
            )
        )
        self.assertFalse(
            has_battle_effect({"buffs": [{"key": "copper_exchange", "blackboard": []}]})
        )
        self.assertFalse(
            has_battle_effect(
                {
                    "buffs": [
                        {"key": "node_finish_reward", "blackboard": []},
                        {"key": "battle_extra_drop", "blackboard": []},
                    ]
                }
            )
        )
        status, _ = classify_relic_status(
            {"buffs": [{"key": "shop_discount_rarity", "blackboard": []}]},
            {},
            {},
        )
        self.assertEqual(status, "exploration_or_settlement")

    def test_common_relics_catalog_exposes_battle_effect(self):
        catalog = SimpleNamespace(
            data={
                "relics": {
                    "r_bat": {
                        "id": "r_bat",
                        "name": "战斗藏品",
                        "usage": "攻击+10%",
                        "buffs": [
                            {
                                "key": "char_attribute_mul",
                                "blackboard": [{"key": "atk", "value": 0.1}],
                            }
                        ],
                    },
                    "r_exp": {
                        "id": "r_exp",
                        "name": "探索藏品",
                        "usage": "源石锭+10",
                        "buffs": [{"key": "immediate_reward", "blackboard": []}],
                    },
                },
                "theme_inputs": {},
            }
        )
        rows = {row["id"]: row for row in common_catalog_rows("relics", catalog)}
        self.assertTrue(rows["r_bat"]["battle_effect"])
        self.assertFalse(rows["r_exp"]["battle_effect"])

    def test_estimate_relic_effect_supports_rogue_4_fragment_and_all_gold_keys(self):
        fragment_relic = {
            "buffs": [
                {
                    "key": "layer_char_attribute_mul",
                    "blackboard": [
                        {"key": "atk", "value": 0.03, "valueStr": None},
                        {
                            "key": "stack_by_res",
                            "value": 0.0,
                            "valueStr": "rogue_4_fragment",
                        },
                        {"key": "stack_by_res_cnt", "value": 1.0, "valueStr": None},
                    ],
                }
            ]
        }
        est = estimate_relic_effect(
            fragment_relic,
            {"state_driven": True},
            {"gold": 99, "topic_entry": {"fragment_count": 4}},
        )
        self.assertEqual(est, "当前 4 构想（4 档）→ 预计 攻击力 +12%")

        gold_relic = {
            "buffs": [
                {
                    "key": "layer_char_attribute_add",
                    "blackboard": [
                        {"key": "attack_speed", "value": 7.0, "valueStr": None},
                        {
                            "key": "stack_by_res",
                            "value": 0.0,
                            "valueStr": "rogue_1_gold",
                        },
                        {"key": "stack_by_res_cnt", "value": 5.0, "valueStr": None},
                    ],
                }
            ]
        }
        gold_est = estimate_relic_effect(
            gold_relic,
            {"state_driven": True},
            {"gold": 25},
        )
        self.assertEqual(gold_est, "当前 25 源石锭（5 档）→ 预计 攻击速度 +35")

    def test_development_helpers_handle_missing_raw_desc_and_battle_flag(self):
        node = {
            "buffDisplayInfo": [
                {
                    "displayType": "display_bat_attack",
                    "displayNum": 5,
                    "displayForm": 1,
                    "tokenDesc": "我方单位攻击力",
                }
            ]
        }
        self.assertEqual(format_development_description(node), "我方单位攻击力 +5%")
        self.assertTrue(development_has_battle_effect(node))

        explore_node = {
            "rawDesc": ["初始护盾值+1"],
            "buffDisplayInfo": [{"displayType": "display_pro", "displayNum": 1}],
        }
        self.assertEqual(format_development_description(explore_node), "初始护盾值+1")
        self.assertFalse(development_has_battle_effect(explore_node))
        self.assertTrue(development_has_battle_effect(explore_node, is_gate=True))

    def test_rogue_5_copper_groups_classify_battle_and_recover_un_gilded_base(self):
        ext = {
            "copper": {
                "rogue_5_copper_E_23_a": {
                    "groupId": "rogue_5_copper_E_23",
                    "gildTypeId": None,
                    "buffItemIdList": ["rogue_5_copper_buff_E_23_a"],
                },
                # Mimic original table where *_U_2_a carries groupId *_U_1
                "rogue_5_copper_U_2_a": {
                    "groupId": "rogue_5_copper_U_1",
                    "gildTypeId": None,
                    "buffItemIdList": ["rogue_5_copper_buff_U_2_a"],
                },
                "rogue_5_copper_U_2_e": {
                    "groupId": "rogue_5_copper_U_2",
                    "gildTypeId": "rogue_5_gild_4",
                    "buffItemIdList": [
                        "rogue_5_copper_buff_U_2_a",
                        "rogue_5_gild_bat_4",
                    ],
                },
            },
            "copper_items": {
                "rogue_5_copper_E_23": {"name": "衡-钱盒底板", "usage": "源石锭+2"},
                "rogue_5_copper_U_2": {"name": "衡-移山繁", "usage": "敌方防御+2000"},
            },
            "gild": {
                "rogue_5_gild_4": {"gildName": "引光", "gildDesc": "烛火+1"},
            },
            "extra_definitions": {
                "rogue_5_copper_buff_E_23_a": {
                    "buffs": [{"key": "immediate_reward", "blackboard": []}]
                },
                "rogue_5_copper_buff_U_2_a": {
                    "buffs": [
                        {
                            "key": "enemy_attribute_add",
                            "blackboard": [{"key": "def", "value": 2000}],
                        }
                    ]
                },
                "rogue_5_gild_bat_4": {
                    "buffs": [{"key": "immediate_reward", "blackboard": []}]
                },
            },
        }
        groups, gilds = _build_copper_groups(ext)
        by_id = {g["group_id"]: g for g in groups}
        # Battle copper sorted first
        self.assertTrue(groups[0]["battle_effect"])
        self.assertEqual(by_id["rogue_5_copper_U_2"]["base_id"], "rogue_5_copper_U_2_a")
        self.assertTrue(by_id["rogue_5_copper_U_2"]["battle_effect"])
        self.assertFalse(by_id["rogue_5_copper_E_23"]["battle_effect"])
        self.assertFalse(gilds[0]["battle_effect"])

    def test_rogue_6_catalog_and_descriptor_consistency(self):
        desc = r6_topic.describe()
        self.assertTrue(desc["ui"]["auto_fill_zone_from_layer"])
        hints = dict(desc["ui"]["error_path_hints"])
        self.assertEqual(hints["乌托邦"], "/topic/exploration/variations")
        self.assertTrue(all(f["description"] for f in desc["fields"]))

        sample_data = {
            "extensions": {
                "exploration": {
                    "active_tools": {},
                    "difficulties": {},
                    "zones": {
                        "zone_1": {"name": "一区", "buffDescription": ""},
                        "zone_portal_1": {"name": "黑潭", "buffDescription": ""},
                    },
                    "portal_zone_ids": ["zone_portal_1"],
                    "main_weathers": {
                        "rogue_6_weather_1_a": {
                            "name": "黑流地脉",
                            "levelName": "早期",
                            "type": "w1",
                            "functionDesc": "敌方加强",
                        },
                        "rogue_6_weather_5_a": {
                            "name": "储藏室",
                            "levelName": "早期",
                            "type": "w5",
                            "functionDesc": "售出价值降低",
                        },
                    },
                    "sub_weathers": {
                        "rogue_6_subweather_1": {
                            "name": "改良",
                            "functionDesc": "源石锭-2",
                        },
                    },
                    "variations": {
                        "variation_1": {
                            "outerName": "巨人摇篮",
                            "functionDesc": "我方攻击提升",
                        },
                        "variation_5": {
                            "outerName": "全知者盲区",
                            "functionDesc": "刷新未经过节点",
                        },
                    },
                    "common_development": {
                        "developments": {
                            "rogue_6_outbuff_1": {
                                "buffName": "骨架",
                                "frontNodeId": [],
                                "rawDesc": ["初始护盾值+1"],
                                "buffDisplayInfo": [
                                    {"displayType": "display_pro", "displayNum": 1}
                                ],
                            },
                            "rogue_6_difficulty_1": {
                                "buffName": "门槛1",
                                "frontNodeId": ["rogue_6_outbuff_1"],
                                "rawDesc": ["分队升级"],
                                "buffDisplayInfo": [],
                            },
                        },
                        "developmentsDifficultyNodeInfos": {
                            "rogue_6_difficulty_1": {
                                "enableGrade": 3,
                                "enableDesc": "保密等级3起",
                            },
                        },
                    },
                }
            },
            "theme_inputs": {"charBuffData": {}},
        }
        view = r6_catalog_views.exploration_catalog(sample_data)
        vars_by_id = {r["id"]: r for r in view["variations"]}
        self.assertTrue(vars_by_id["variation_1"]["battle_effect"])
        self.assertFalse(vars_by_id["variation_5"]["battle_effect"])

        mw_by_id = {r["id"]: r for r in view["main_weathers"]}
        self.assertTrue(mw_by_id["rogue_6_weather_1_a"]["battle_effect"])
        self.assertFalse(mw_by_id["rogue_6_weather_5_a"]["battle_effect"])
        self.assertFalse(view["sub_weathers"][0]["battle_effect"])

        zones_by_id = {r["id"]: r for r in view["zones"]}
        self.assertEqual(zones_by_id["zone_1"]["floor"], 1)
        self.assertIsNone(zones_by_id["zone_portal_1"]["floor"])

        devs_by_id = {r["id"]: r for r in view["developments"]}
        self.assertEqual(devs_by_id["rogue_6_outbuff_1"]["description"], "初始护盾值+1")
        self.assertFalse(devs_by_id["rogue_6_outbuff_1"]["battle_effect"])
        self.assertEqual(devs_by_id["rogue_6_difficulty_1"]["enable_grade"], 3)
        self.assertTrue(devs_by_id["rogue_6_difficulty_1"]["battle_effect"])

    def test_all_topics_share_unified_advanced_panel_group_order(self):
        topics = list_topics()
        self.assertEqual(
            {topic.ID for topic in topics},
            {"rogue_1", "rogue_2", "rogue_3", "rogue_4", "rogue_5", "rogue_6"},
        )
        for topic in topics:
            desc = topic.describe()
            hidden = {"/topic/is_hunting", "/topic/variant"}
            for flag in desc["ui"].get("operator_flags") or ():
                target = flag.get("target") or ""
                if target.startswith("topic:"):
                    hidden.add("/topic/" + target[6:])
            groups = []
            for field in desc["fields"]:
                if field["path"] in hidden:
                    continue
                group = field.get("group") or "主题扩展"
                if group not in groups:
                    groups.append(group)
            self.assertEqual(
                groups[0],
                "探索与成长",
                f"{topic.ID} 首分组应为 探索与成长，实际：{groups}",
            )
            self.assertEqual(
                groups[-1],
                "战术道具",
                f"{topic.ID} 战术道具应位于主题特色之后，实际：{groups}",
            )
            if topic.ID == "rogue_5":
                self.assertNotIn("干员", groups)
                temp_field = next(
                    f
                    for f in desc["fields"]
                    if f["path"] == "/topic/temporary_operators"
                )
                self.assertEqual(temp_field["group"], "探索与成长")
            if topic.ID == "rogue_6":
                weather_paths = [
                    f["path"] for f in desc["fields"] if f["group"] == "天气"
                ]
                self.assertLess(
                    weather_paths.index("/topic/exploration/main_weather_id"),
                    weather_paths.index("/topic/wind_direction"),
                )
                self.assertLess(
                    weather_paths.index("/topic/exploration/main_weather_id"),
                    weather_paths.index("/topic/blackflow_group"),
                )
