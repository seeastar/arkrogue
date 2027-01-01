"""Unit tests for built-in Phantom & Crimson Solitaire (rogue_1) rules and catalog."""

import unittest

from arkrogue.core.contracts import BOX_TYPES
from arkrogue.materials.catalog.box_candidates import box_candidates
from arkrogue.materials.catalog.stage_selection import select_stages
from arkrogue.materials.catalog.topics import (
    has_catalog_validator,
    is_topic_catalog_stale,
)
from arkrogue.materials.catalog.topics.rogue_1 import (
    ID,
    extensions as rogue_1_extensions,
    stage_selection as rogue_1_stage_selection,
)
from arkrogue.spec.battle_configuration import ConfigurationError
from arkrogue.spec.compiler import compile_spec, inspect_spec
from arkrogue.spec.topics.registry import get_topic, list_topics
from arkrogue.spec.topics.rogue_1.effects import (
    CASUAL_RELIC_ID,
    development_effects,
)


def _node(key, kind, amount, parents=()):
    return dict(
        buffId=key,
        buffName=key,
        frontNodeId=list(parents),
        rawDesc=[f"{kind}:{amount}"],
        buffDisplayInfo=[dict(displayType=kind, displayNum=amount)],
    )


def _fake_topic_raw(nodes=None, *, need_all_front=True):
    dev_nodes = (
        nodes
        if nodes is not None
        else {
            "attack": _node("attack", "display_bat_attack", 1),
            "gold": _node("gold", "display_gold", 1),
            "second": _node("second", "display_bat_attack", 2, ["attack", "gold"]),
            "limit": _node("limit", "display_bat_char_limit", 1, ["second"]),
            "shield": _node("shield", "display_temp_hp", 1),
        }
    )
    difficulties = [
        {
            "modeDifficulty": 1,
            "grade": 0,
            "name": "古堡观光",
            "equivalentGrade": 0,
            "ruleDesc": "“静音小队”全程保驾护航",
            "addDesc": None,
        },
        *[
            {
                "modeDifficulty": 2,
                "grade": i,
                "name": "正式调查",
                "equivalentGrade": i,
                "ruleDesc": f"正式调查难度 {i}",
                "addDesc": None,
            }
            for i in range(16)
        ],
    ]
    return {
        "details": {
            ID: {
                "detailConst": {"needAllFrontNode": need_all_front},
                "gameConst": {"portalZones": ["portal_zone_1"]},
                "difficulties": difficulties,
                "difficultyUpgradeRelicGroups": {},
                "zones": {
                    "zone_1": {"name": "迷雾歧途"},
                    "portal_zone_1": {"name": "迷雾歧途"},
                },
                "stages": {
                    "ro1_n_1_1": {
                        "name": "与虫为伴",
                        "isElite": 0,
                        "isBoss": 0,
                        "difficulty": 0,
                        "code": "ISW-NO",
                        "levelId": "Obt/Roguelike/RO1/level_rogue1_1-1",
                        "levelReplaceIds": [],
                    },
                    "ro1_e_1_1": {
                        "name": "与虫为伴",
                        "isElite": 1,
                        "isBoss": 0,
                        "difficulty": 0,
                        "code": "ISW-NO",
                        "levelId": "Obt/Roguelike/RO1/level_rogue1_1-1",
                        "levelReplaceIds": [],
                    },
                    "ro1_b_6": {
                        "name": "覆水难收",
                        "isElite": 0,
                        "isBoss": 1,
                        "difficulty": 1,
                        "code": "ISW-DF",
                        "levelId": "Obt/Roguelike/RO1/level_rogue1_b-6",
                        "levelReplaceIds": [],
                    },
                    "ro1_b_7": {
                        "name": "别无所求",
                        "isElite": 0,
                        "isBoss": 1,
                        "difficulty": 1,
                        "code": "ISW-DF",
                        "levelId": "Obt/Roguelike/RO1/level_rogue1_b-7",
                        "levelReplaceIds": [],
                    },
                },
                "traps": {
                    "rogue_1_active_tool_1": {
                        "itemId": "rogue_1_active_tool_1",
                        "trapId": "trap_009_battery",
                        "trapDesc": "使角色或指挥终端额外获得技力",
                    }
                },
                "items": {
                    "rogue_1_active_tool_1": {
                        "type": 13,
                        "name": "支援补给站",
                        "usage": "获得装置",
                        "description": "",
                    },
                    "rogue_1_capsule_1": {
                        "name": "《凯旋颂》",
                        "usage": "本层下一次战斗中获得5点临时目标生命值",
                        "description": "",
                    },
                    "rogue_1_capsule_6": {
                        "name": "《霜牡与雪牝》",
                        "usage": "我方攻击力和生命值+15%",
                        "description": "",
                    },
                    "rogue_1_capsule_7": {
                        "name": "《赫里亚之辉》",
                        "usage": "本层下一次紧急作战中，一名随机精英干员临时加入编队支援作战",
                        "description": "",
                    },
                    "rogue_1_capsule_8": {
                        "name": "《七丘的狼母》",
                        "usage": "紧急作战中非领袖敌人移速-50%",
                        "description": "",
                    },
                    "rogue_1_capsule_15": {
                        "name": "猩红《湖中至宝》",
                        "usage": "宝箱被触碰目标生命-1",
                        "description": "",
                    },
                    "rogue_1_capsule_20": {
                        "name": "猩红《赫里亚之辉》",
                        "usage": "本层下一次紧急作战中出现新敌人，战斗后获得一件随机收藏品",
                        "description": "",
                    },
                    "rogue_1_capsule_4": {
                        "name": "《独行客》",
                        "usage": "商店消费赠藏品",
                        "description": "",
                    },
                },
                "relics": {
                    "rogue_1_active_tool_1": {
                        "buffs": [
                            {
                                "key": "misc_insert_token_card",
                                "blackboard": [
                                    {
                                        "key": "token_key",
                                        "valueStr": "trap_009_battery",
                                    },
                                    {"key": "cnt", "value": 1.0},
                                ],
                            }
                        ]
                    },
                },
                "variationData": {
                    "variation_1": {
                        "id": "variation_1",
                        "type": 1,
                        "innerName": "迷茫",
                        "functionDesc": "本层地图扩大",
                    },
                    "variation_6": {
                        "id": "variation_6",
                        "type": 2,
                        "innerName": "敏感",
                        "functionDesc": "在本层失去和获取的目标生命都大幅增加。",
                    },
                    "variation_7": {
                        "id": "variation_7",
                        "type": 3,
                        "innerName": "臆想",
                        "functionDesc": "敌人攻防血提升",
                    },
                    "variation_8": {
                        "id": "variation_8",
                        "type": 3,
                        "innerName": "生存",
                        "functionDesc": "所有我方单位和非领袖敌人都持续受到伤害，但攻击力与攻击速度提升。",
                    },
                    "variation_9": {
                        "id": "variation_9",
                        "type": 3,
                        "innerName": "谨慎",
                        "functionDesc": "可同时部署人数减少，但可携带干员增加。",
                    },
                    "variation_10": {
                        "id": "variation_10",
                        "type": 3,
                        "innerName": "焦虑",
                        "functionDesc": "敌人的移动速度增加，作战时获得临时生命",
                    },
                    "variation_12": {
                        "id": "variation_12",
                        "type": 3,
                        "innerName": "颓废",
                        "functionDesc": "干员的技力回复速度和技力消耗降低，初始技力增加",
                    },
                },
                "fusionData": {
                    "variation_14": {
                        "id": "variation_14",
                        "type": 3,
                        "name": "慎敏症",
                        "functionDesc": "所有敌人出现后攻击力逐渐提升",
                    },
                    "variation_16": {
                        "id": "variation_16",
                        "type": 3,
                        "name": "慎想症",
                        "functionDesc": "我方再部署+100%，生命+100%，防御+100%",
                    },
                    "variation_17": {
                        "id": "variation_17",
                        "type": 3,
                        "name": "怒想症",
                        "functionDesc": "本层的紧急作战中出现新的敌人",
                    },
                    "variation_20": {
                        "id": "variation_20",
                        "type": 3,
                        "name": "慎存症",
                        "functionDesc": "敌人出场和我方部署时冰冻10秒",
                    },
                    "variation_15": {
                        "id": "variation_15",
                        "type": 1,
                        "name": "迷执症",
                        "functionDesc": "商店定价+50%",
                    },
                },
                "capsuleDict": {
                    "rogue_1_capsule_1": {
                        "itemId": "rogue_1_capsule_1",
                        "maskType": 134217735,
                        "innerColor": "778995",
                    },
                    "rogue_1_capsule_6": {
                        "itemId": "rogue_1_capsule_6",
                        "maskType": 134217735,
                        "innerColor": "778995",
                    },
                    "rogue_1_capsule_7": {
                        "itemId": "rogue_1_capsule_7",
                        "maskType": 2,
                        "innerColor": "42515E",
                    },
                    "rogue_1_capsule_8": {
                        "itemId": "rogue_1_capsule_8",
                        "maskType": 2,
                        "innerColor": "42515E",
                    },
                    "rogue_1_capsule_15": {
                        "itemId": "rogue_1_capsule_15",
                        "maskType": 134217735,
                        "innerColor": "4f1616",
                    },
                    "rogue_1_capsule_20": {
                        "itemId": "rogue_1_capsule_20",
                        "maskType": 2,
                        "innerColor": "4f1616",
                    },
                    "rogue_1_capsule_4": {
                        "itemId": "rogue_1_capsule_4",
                        "maskType": 8,
                        "innerColor": "585755",
                    },
                },
            }
        },
        "customizeData": {
            "rl01": {
                "developments": dev_nodes,
                "difficulties": [
                    {
                        "modeDifficulty": d["modeDifficulty"],
                        "grade": d["grade"],
                        "buffDesc": [],
                    }
                    for d in difficulties
                ],
            }
        },
    }


class RogueOneDevelopmentTests(unittest.TestCase):
    def setUp(self):
        self.raw = _fake_topic_raw()
        self.nodes = self.raw["customizeData"]["rl01"]["developments"]
        self.tree = rogue_1_extensions(self.raw)["exploration"]

    def test_selected_nodes_apply_only_battle_bonuses(self):
        effects = development_effects(self.tree, list(reversed(self.nodes)))
        self.assertEqual(effects["runes"], [])
        attributes, limit = effects["outer_buffs"]
        self.assertEqual(attributes["key"], "char_attribute_mul")
        self.assertEqual(
            [(p["key"], p["value"]) for p in attributes["blackboard"]], [("atk", 0.03)]
        )
        self.assertEqual(limit["key"], "level_char_limit_add")
        self.assertEqual(limit["blackboard"][0]["value"], 1)
        excluded = effects["provenance"][0]["parameters"]["excluded"]
        self.assertEqual({item["node"] for item in excluded}, {"gold", "shield"})

    def test_manual_totals_replace_instead_of_stacking(self):
        effects = development_effects(
            self.tree, list(self.nodes), {"attack_percent": 8}
        )
        attributes, limit = effects["outer_buffs"]
        self.assertEqual(attributes["blackboard"][0]["value"], 0.08)
        self.assertEqual(limit["blackboard"][0]["value"], 1)
        source = effects["provenance"][-1]
        self.assertEqual(source["origin"], "manual_override")
        self.assertEqual(
            source["parameters"]["automatic"][0]["blackboard"][0]["value"], 0.03
        )
        cleared = development_effects(self.tree, ["attack"], {"attack_percent": 0})
        self.assertEqual(cleared["outer_buffs"], [])
        with self.assertRaises(ConfigurationError):
            development_effects(self.tree, ["second"], {"attack_percent": 8})

    def test_incomplete_and_duplicate_unlocks_are_rejected(self):
        for selected in (["attack", "second"], ["attack", "attack"], ["unknown"]):
            with self.subTest(selected=selected), self.assertRaises(ConfigurationError):
                development_effects(self.tree, selected)

    def test_missing_parent_in_source_is_a_catalog_error(self):
        del self.nodes["gold"]
        with self.assertRaisesRegex(ValueError, "second"):
            rogue_1_extensions(self.raw)

    def test_unmapped_battle_effect_is_not_silently_ignored(self):
        self.nodes["other"] = _node("other", "display_bat_other", 1)
        with self.assertRaisesRegex(ConfigurationError, "display_bat_other"):
            development_effects(self.tree, ["other"])

    def test_single_predecessor_mode_and_undocumented_nodes(self):
        raw_any = _fake_topic_raw(need_all_front=False)
        tree_any = rogue_1_extensions(raw_any)["exploration"]
        effects = development_effects(tree_any, ["attack", "second"], source="rl01")
        self.assertEqual(effects["outer_buffs"][0]["blackboard"][0]["value"], 0.03)
        with self.assertRaises(ConfigurationError):
            development_effects(tree_any, ["second"], source="rl01")

        self.nodes["attack"]["buffDisplayInfo"] = None
        undoc = development_effects(self.tree, ["attack"], source="rl01")
        self.assertEqual(undoc["outer_buffs"], [])
        self.assertEqual(undoc["provenance"][0]["parameters"]["unresolved"], ["attack"])


class RogueOneBuiltInTests(unittest.TestCase):
    def setUp(self):
        from tests.cli.test_spec_adapter import fixture_spec, rules_catalog

        self.raw = _fake_topic_raw()
        self.catalog = rules_catalog()
        data = self.catalog.data
        data["topic_id"] = ID
        base_stage = data["stages"].pop("fixture_stage")
        data["stages"] = {
            sid: {**base_stage, **row, "id": sid}
            for sid, row in self.raw["details"][ID]["stages"].items()
        }
        data["stage_selection"] = select_stages(ID, data["stages"])
        data["theme_inputs"]["init"] = [
            dict(
                modeId=1,
                modeGrade=0,
                initialHp=4,
                initialMaxHp=0,
                initialShield=0,
                initialGold=8,
                initialPopulation=6,
            ),
            *[
                dict(
                    modeId=2,
                    modeGrade=i,
                    initialHp=4,
                    initialMaxHp=0,
                    initialShield=0,
                    initialGold=6,
                    initialPopulation=6,
                )
                for i in range(16)
            ],
        ]
        data["extensions"] = rogue_1_extensions(self.raw)
        data["relics"][CASUAL_RELIC_ID] = {
            "id": CASUAL_RELIC_ID,
            "name": "“静音小队”",
            "usage": "我方攻防+35%，生命+45%",
            "buffs": [],
        }
        data["relics"]["rogue_1_relic_m16"] = {
            "id": "rogue_1_relic_m16",
            "name": "残破的玩偶",
            "usage": "让探索走向不同的结局",
            "buffs": [],
        }
        data["squads"]["crew"].update(
            id="crew",
            band_ref=None,
            buffs=[
                {
                    "key": "level_char_limit_add",
                    "blackboard": [{"key": "value", "value": 2}],
                }
            ],
        )
        self.spec = dict(
            fixture_spec(),
            topic_id=ID,
            stage="ro1_n_1_1",
            squad="测试分队",
            relics=["测试随机藏品"],
            topic={"developments": ["attack", "gold", "second", "limit"]},
            entry={
                "random_targets": [
                    {"relic_id": "测试随机藏品", "operators": ["测试干员"]}
                ],
                "char_buffs": [{"id": "测试来源", "operators": ["测试干员"]}],
            },
        )

    def test_topic_is_builtin_and_catalog_validator_catches_stale_payload(self):
        self.assertIn(ID, {t.ID for t in list_topics()})
        topic = get_topic(ID)
        self.assertEqual(topic.DEFAULT_STAGE_ID, "ro1_n_1_1")
        self.assertTrue(has_catalog_validator(ID))
        self.assertTrue(
            is_topic_catalog_stale(
                ID, {"extensions": {"exploration": {"developments": {"a": {}}}}}
            )
        )
        fresh = {
            "extensions": rogue_1_extensions(self.raw),
            "stage_selection": rogue_1_stage_selection(
                self.raw["details"][ID]["stages"]
            ),
        }
        self.assertFalse(is_topic_catalog_stale(ID, fresh))

    def test_vultres_box_is_registered_and_extracted(self):
        self.assertIn("trap_051_vultres", BOX_TYPES)
        geometry = {
            "predefines": {
                "tokenInsts": [
                    {
                        "alias": "trap_051_vultres#1",
                        "hidden": True,
                        "position": {"row": 3, "col": 5},
                        "inst": {"characterKey": "trap_051_vultres"},
                    }
                ]
            }
        }
        waves = [
            {
                "fragments": [
                    {
                        "actions": [
                            {
                                "actionType": 6,
                                "key": "trap_051_vultres#1",
                                "randomSpawnGroupKey": "g1",
                            }
                        ]
                    }
                ]
            }
        ]
        cands = box_candidates(geometry, waves, {}, hard=False)
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0]["type"], "trap_051_vultres")
        self.assertEqual(cands[0]["exclusive_group"], "0:0:g1")

    def test_legacy_top_level_developments_and_initial_max_hp_fallback(self):
        battle, _ = compile_spec(self.spec, self.catalog)
        rogue = battle["roguelike"]
        # initialMaxHp == 0 falls back to initialHp == 4
        self.assertEqual(rogue["hp"], 4)
        self.assertEqual(rogue["max_hp"], 4)
        keys = [b["key"] for b in rogue["generated_effects"]["outer_buffs"]]
        self.assertIn("char_attribute_mul", keys)
        self.assertIn("level_char_limit_add", keys)

    def test_casual_mode_applies_silent_squad_and_deduplicates_relic(self):
        spec_casual = {
            **self.spec,
            "relics": [],
            "entry": {},
            "topic": {"mode": "casual", "exploration": {"grade": 10}},
        }
        battle, _ = compile_spec(spec_casual, self.catalog)
        outer = battle["roguelike"]["generated_effects"]["outer_buffs"]
        self.assertEqual(len(outer), 1)
        self.assertEqual(outer[0]["key"], "char_attribute_mul")
        bb = {p["key"]: p["value"] for p in outer[0]["blackboard"]}
        self.assertEqual(bb, {"atk": 0.35, "def": 0.35, "max_hp": 0.45})

        report = inspect_spec(
            {**spec_casual, "relics": [CASUAL_RELIC_ID]}, self.catalog
        )
        self.assertTrue(report["valid"])
        codes = {w["code"] for w in report["warnings"]}
        self.assertIn("cli.casual_ignores_grade", codes)
        self.assertIn("cli.casual_duplicate_relic", codes)

    def test_n15_emergency_applies_n5_n10_n14_fusions_capsules_and_active_tool(self):
        spec_n15 = {
            **self.spec,
            "stage": "ro1_e_1_1",
            "relics": [],
            "entry": {},
            "topic": {
                "mode": "normal",
                "exploration": {"grade": 15, "zone_id": "zone_1"},
                "variations": ["variation_1", "variation_7"],
                "fusions": ["variation_16", "variation_15"],
                "capsules": [
                    "rogue_1_capsule_6",
                    "rogue_1_capsule_8",
                    "rogue_1_capsule_15",
                    "rogue_1_capsule_4",
                ],
                "active_tool": "rogue_1_active_tool_1",
            },
        }
        battle, _ = compile_spec(spec_n15, self.catalog)
        outer = battle["roguelike"]["generated_effects"]["outer_buffs"]
        global_keys = [
            next((p["valueStr"] for p in b["blackboard"] if p["key"] == "key"), "")
            for b in outer
            if b["key"] == "global_buff_normal"
        ]
        # N5 (ELITE|BOSS hp), N10 (atk + hp at 1.2), N14 (20s dr/atk), capsule_8 (move_speed), capsule_15 (vultres_kill)
        self.assertIn("rogue_2_enroll_3_difficulty_18", global_keys)
        self.assertIn("rogue_1_encore_vultres_kill", global_keys)
        self.assertIn("enemy_move_speed_down", global_keys)
        self.assertGreaterEqual(global_keys.count("enemy_max_hp_down"), 2)
        self.assertIn("enemy_atk_down", global_keys)
        self.assertEqual(
            battle["roguelike"]["topic_entry"]["extra_buffs"],
            [{"id": "rogue_1_active_tool_1", "layer": 1}],
        )

        # Verify N10 uses 1.2 per rogue_1_lv10_f and documents the +15% text discrepancy
        prov_rules = [
            p["rule"] for p in battle["roguelike"]["generated_effects"]["provenance"]
        ]
        self.assertTrue(
            any(
                "rogue_1_lv10_f" in r and "+20%" in r and "+15%" in r
                for r in prov_rules
            )
        )

        # On normal stage, elite_only capsule_8 emits a warning and does not inject move_speed_down
        spec_normal = {**spec_n15, "stage": "ro1_n_1_1"}
        report = inspect_spec(spec_normal, self.catalog)
        self.assertTrue(report["valid"])
        self.assertIn(
            "cli.rogue_1_capsule_elite_only", {w["code"] for w in report["warnings"]}
        )

    def test_relic_stage_forward_replacement_ro1_b_6_to_ro1_b_7(self):
        spec_boss = {
            **self.spec,
            "stage": "ro1_b_6",
            "relics": ["rogue_1_relic_m16"],
            "entry": {},
            "topic": {"mode": "normal", "exploration": {"grade": 0}},
        }
        battle, _ = compile_spec(spec_boss, self.catalog)
        self.assertEqual(battle["stage"]["id"], "ro1_b_7")

    def test_n12_enables_reforge_hidden_group_only_on_boss_stage(self):
        spec_boss = {
            **self.spec,
            "stage": "ro1_b_6",
            "relics": [],
            "entry": {},
            "topic": {"mode": "normal", "exploration": {"grade": 12}},
        }
        battle_boss, _ = compile_spec(spec_boss, self.catalog)
        outer_boss = battle_boss["roguelike"]["generated_effects"]["outer_buffs"]
        hidden_keys = [
            next((p["valueStr"] for p in b["blackboard"] if p["key"] == "key"), "")
            for b in outer_boss
            if b["key"] == "level_hidden_group_enable"
        ]
        self.assertEqual(hidden_keys, ["reforge"])

        spec_normal = {**spec_boss, "stage": "ro1_n_1_1"}
        battle_normal, _ = compile_spec(spec_normal, self.catalog)
        outer_normal = battle_normal["roguelike"]["generated_effects"]["outer_buffs"]
        self.assertFalse(
            any(b["key"] == "level_hidden_group_enable" for b in outer_normal)
        )

    def test_reconstructed_variations_fusions_and_capsules(self):
        spec = {
            **self.spec,
            "stage": "ro1_e_1_1",
            "relics": [],
            "entry": {},
            "topic": {
                "mode": "normal",
                "exploration": {"grade": 15},
                "variations": [
                    "variation_6",
                    "variation_7",
                    "variation_8",
                    "variation_9",
                    "variation_10",
                    "variation_12",
                ],
                "fusions": [
                    "variation_14",
                    "variation_16",
                    "variation_17",
                    "variation_20",
                ],
                "capsules": [
                    "rogue_1_capsule_1",
                    "rogue_1_capsule_7",
                    "rogue_1_capsule_15",
                    "rogue_1_capsule_20",
                ],
                "temporary_operators": ["测试干员"],
                "active_tool": "rogue_1_active_tool_1",
            },
        }
        battle, _ = compile_spec(spec, self.catalog)
        outer = battle["roguelike"]["generated_effects"]["outer_buffs"]
        by_key = {}
        for rec in outer:
            by_key.setdefault(rec["key"], []).append(
                {
                    p["key"]: p["valueStr"] if p["valueStr"] is not None else p["value"]
                    for p in rec["blackboard"]
                }
            )

        # variation_6 & variation_9 & variation_10 + capsule_1
        self.assertIn({"value": 2.0}, by_key["level_life_point_modify_scale"])
        self.assertIn({"value": -1.0}, by_key["level_char_limit_add"])
        self.assertEqual(
            by_key["level_life_point_add"], [{"value": 5.0}, {"value": 5.0}]
        )

        # variation_8 + variation_12 + variation_14 + capsule_15
        global_keys = [row["key"] for row in by_key["global_buff_normal"]]
        self.assertEqual(global_keys.count("rogue_1_encore_damage_pure"), 2)
        self.assertIn("rogue_4_modify_sp_recover[final_scale]", global_keys)
        self.assertIn("rogue_1_encore_atk_up_by_time", global_keys)
        self.assertIn(
            "modify_sp[born]", [row["key"] for row in by_key["global_buff_stack"]]
        )
        self.assertIn(
            {
                "key": "rogue_1_encore_vultres_kill",
                "value": -1.0,
                "selector.profession": "trap",
                "selector.char": "trap_051_vultres",
            },
            by_key["global_buff_normal"],
        )

        # variation_20 frozen abilities & variation_17 + capsule_20 extra hidden group
        self.assertIn(
            {"key": "rogue_2_frozen[limited]", "freeze": 10.0},
            by_key["char_ability_new"],
        )
        self.assertIn(
            {"key": "rogue_2_frozen[limited]", "freeze": 10.0},
            by_key["enemy_ability_new"],
        )
        self.assertEqual(
            by_key["level_hidden_group_enable"],
            [{"key": "extra"}, {"key": "extra"}],
        )

        # capsule_7 temporary_operators coexists with active_tool extra_buffs
        topic_entry = battle["roguelike"]["topic_entry"]
        self.assertEqual(len(topic_entry["temporary_operators"]), 1)
        self.assertEqual(
            topic_entry["extra_buffs"], [{"id": "rogue_1_active_tool_1", "layer": 1}]
        )

        # Non-emergency stage warns on variation_17 and capsule_7/20 and skips extra/tmpChar
        spec_normal = {**spec, "stage": "ro1_n_1_1"}
        report = inspect_spec(spec_normal, self.catalog)
        self.assertTrue(report["valid"])
        codes = {w["code"] for w in report["warnings"]}
        self.assertIn("cli.rogue_1_fusion_elite_only", codes)
        self.assertIn("cli.rogue_1_capsule_elite_only", codes)
        battle_normal, _ = compile_spec(spec_normal, self.catalog)
        self.assertNotIn(
            "temporary_operators", battle_normal["roguelike"]["topic_entry"]
        )

        # capsule_7 on emergency without temporary_operators is rejected
        spec_missing_tmp = {
            **spec,
            "topic": {
                "mode": "normal",
                "exploration": {"grade": 6},
                "capsules": ["rogue_1_capsule_7"],
            },
        }
        report_missing = inspect_spec(spec_missing_tmp, self.catalog)
        self.assertFalse(report_missing["valid"])

        # temporary_operators without capsule_7 is rejected
        spec_orphan_tmp = {
            **spec,
            "topic": {
                "mode": "normal",
                "exploration": {"grade": 6},
                "temporary_operators": ["测试干员"],
            },
        }
        report_orphan = inspect_spec(spec_orphan_tmp, self.catalog)
        self.assertFalse(report_orphan["valid"])


if __name__ == "__main__":
    unittest.main()
