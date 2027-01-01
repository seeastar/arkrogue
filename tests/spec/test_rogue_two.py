"""水月与深蓝之树的难度、区域强化、灯火、骰子、启示、回响与宝箱单测。"""

import unittest

from arkrogue.materials.catalog.box_candidates import box_candidates
from arkrogue.materials.catalog.topics.rogue_2 import _is_catalog_stale, stage_selection
from arkrogue.spec import active_tools, brief_panels
from arkrogue.spec.battle_configuration import ConfigurationError
from arkrogue.spec.compiler import compile_spec, inspect_spec
from arkrogue.spec.topics.rogue_2 import topic
from arkrogue.spec.topics.rogue_2.effects import (
    ENROLL3_ENV_SYSTEM,
    RATES_ATK,
    RATES_HP,
    compile_effects,
    default_san,
    difficulty,
    growth,
    san_label,
    variation_buffs,
)
from tests.cli.test_spec_adapter import fixture_catalog, fixture_spec


def values(row):
    return {
        item["key"]: item.get("valueStr") or item["value"] for item in row["blackboard"]
    }


def _rogue2_catalog():
    catalog = fixture_catalog()
    data = catalog.data
    data["topic_id"] = "rogue_2"
    stage = data["stages"].pop("fixture_stage")
    stage.update(id="ro2_n_1_1", code="ISW-NO", name="共生", difficulty=1)
    data["stages"]["ro2_n_1_1"] = stage
    data["stage_selection"] = stage_selection(data["stages"])
    data["theme_inputs"]["init"] = [
        dict(
            modeId=1,
            modeGrade=0,
            initialHp=4,
            initialMaxHp=4,
            initialShield=0,
            initialGold=6,
            initialPopulation=6,
        ),
        *[
            dict(
                modeId=2,
                modeGrade=i,
                initialHp=4,
                initialMaxHp=4,
                initialShield=0,
                initialGold=6,
                initialPopulation=6,
            )
            for i in range(19)
        ],
    ]
    data["theme_inputs"]["charBuffData"] = {
        "rogue_2_mutation_1": {
            "id": "rogue_2_mutation_1",
            "outerName": "造血障碍",
            "innerName": "造血障碍",
            "buffType": 1,
            "functionDesc": "血量未满时流失生命值",
            "buffs": [],
        },
        "rogue_2_mutation_9": {
            "id": "rogue_2_mutation_9",
            "outerName": "造血障碍",
            "innerName": "造血障碍",
            "buffType": 1,
            "functionDesc": "血量未满时流失生命值",
            "buffs": [
                {
                    "key": "char_shared_data",
                    "blackboard": [
                        {
                            "key": "buff_key",
                            "value": 0.0,
                            "valueStr": "rogue_2_enroll_3_bleed[core]",
                        }
                    ],
                }
            ],
        },
        "rogue_2_mutation_19": {
            "id": "rogue_2_mutation_19",
            "outerName": "进化",
            "innerName": "进化",
            "buffType": 2,
            "functionDesc": "排异反应无效",
            "buffs": [
                {
                    "key": "char_shared_data",
                    "blackboard": [
                        {
                            "key": "buff_key",
                            "value": 0.0,
                            "valueStr": "rogue_2_enroll_3_ascension[core]",
                        }
                    ],
                }
            ],
        },
    }
    data["relics"]["rogue_2_relic_grace_52"] = {
        "id": "rogue_2_relic_grace_52",
        "name": "“静音小队”",
        "usage": "所有我方单位的攻击力和防御力+35%，生命+45%",
        "buffs": [],
    }
    data["relics"]["rogue_2_relic_grace_83"] = {
        "id": "rogue_2_relic_grace_83",
        "name": "海潮的气息",
        "usage": "可同时部署人数+1；获得后【猎潮的骑士】出现在战场，直至被击败",
        "buffs": [],
    }
    data["relics"]["rogue_2_relic_grace_84"] = {
        "id": "rogue_2_relic_grace_84",
        "name": "退行的罗辛南特",
        "usage": "【猎潮的骑士】不再出现在战场",
        "buffs": [],
    }
    data["relics"]["rogue_2_relic_grace_86"] = {
        "id": "rogue_2_relic_grace_86",
        "name": "骑士骨血",
        "usage": "【猎潮的骑士】的防御力-80%",
        "buffs": [],
    }
    data["relics"]["rogue_2_relic_curse_10"] = {
        "id": "rogue_2_relic_curse_10",
        "name": "深蓝之树",
        "usage": "所有敌人攻击速度+15；每次作战若未损失目标生命，战斗结束后灯火+15",
        "buffs": [],
    }
    data["relics"]["rogue_2_relic_grace_88"] = {
        "id": "rogue_2_relic_grace_88",
        "name": "“决心”",
        "usage": "所有我方干员阻挡数+2，防御力和生命+120%，法术抗性+20，让探索走向不同的结局",
        "buffs": [],
    }
    data["relics"]["rogue_2_relic_grace_89"] = {
        "id": "rogue_2_relic_grace_89",
        "name": "“观望”",
        "usage": "所有我方干员阻挡数+1，让探索走向不同的结局",
        "buffs": [],
    }
    data["relics"]["rogue_2_relic_grace_90"] = {
        "id": "rogue_2_relic_grace_90",
        "name": "“犹疑”",
        "usage": "所有我方干员阻挡数-1（不会低于1），让探索走向不同的结局",
        "buffs": [],
    }
    data["extensions"]["exploration"] = {
        "active_tools": {
            "rogue_2_active_tool_1": {
                "id": "rogue_2_active_tool_1",
                "name": "支援补给站",
                "trap_id": "trap_009_battery",
                "description": "使角色额外获得技力",
                "count": 1,
                "buffs": [],
            }
        },
        "difficulties": {
            f"2:{i}": {"definition": {"ruleDesc": f"规则{i}", "addDesc": f"追加{i}"}}
            for i in range(19)
        },
        "zones": {
            "zone_1": {"name": "天光海岸"},
            "zone_7": {"name": "绀碧摇篮"},
        },
        "portal_zones": ["zone_7"],
        "developments": {
            "parent": {
                "buffId": "parent",
                "buffName": "节点甲",
                "frontNodeId": [],
                "rawDesc": ["攻击+2%"],
                "buffDisplayInfo": [
                    {"displayType": "display_bat_attack", "displayNum": 2}
                ],
            },
            "child": {
                "buffId": "child",
                "buffName": "节点乙",
                "frontNodeId": ["parent"],
                "rawDesc": ["部署+1"],
                "buffDisplayInfo": [
                    {"displayType": "display_bat_char_limit", "displayNum": 1}
                ],
            },
        },
        "need_all_front": True,
        "char_buffs": data["theme_inputs"]["charBuffData"],
        "squad_buffs": {
            "rogue_2_virtue_5": {
                "innerName": "维多利亚的荣耀",
                "functionDesc": "近战闪避+35%",
                "buffs": [
                    {
                        "key": "global_buff_normal",
                        "blackboard": [
                            {"key": "key", "value": 0.0, "valueStr": "evade[non_pure]"},
                            {"key": "prob", "value": 0.35, "valueStr": None},
                        ],
                    }
                ],
            },
            "rogue_2_virtue_3": {
                "innerName": "哥伦比亚的创想",
                "functionDesc": "指挥经验+70",
                "buffs": [
                    {
                        "key": "battle_extra_exp",
                        "blackboard": [
                            {"key": "count", "value": 70.0, "valueStr": None}
                        ],
                    }
                ],
            },
        },
        "variations": {
            "rogue_2_variation_1": {
                "innerName": "回响：探索",
                "functionDesc": "仅探索",
            },
            "rogue_2_variation_2": {
                "innerName": "回响：争斗",
                "functionDesc": "攻速+50，治疗-70%",
            },
            "rogue_2_variation_5": {
                "innerName": "回响：给养",
                "functionDesc": "法抗+15",
            },
            "rogue_2_variation_6": {
                "innerName": "回响：众我",
                "functionDesc": "防御+50%",
            },
        },
        "san_ranges": [
            {"sanMax": 100, "description": "<通明>"},
            {"sanMax": 99, "description": "<摇曳>"},
            {"sanMax": 49, "description": "<暗淡>"},
            {"sanMax": 0, "description": "<寂灭>"},
        ],
        "dice": {
            "rogue_2_dice_1": {
                "diceId": "rogue_2_dice_1",
                "diceFaceCount": 6,
                "battleDiceId": "rogue_2_dice_battle1",
            }
        },
        "dice_battle_relics": {
            "rogue_2_dice_battle1": {
                "id": "rogue_2_dice_battle1",
                "name": "六面战斗骰子",
                "trap_id": "trap_067_dice",
                "description": "六面骰子",
                "buffs": [
                    {
                        "key": "misc_insert_token_card",
                        "blackboard": [
                            {
                                "key": "token_key",
                                "value": 0.0,
                                "valueStr": "trap_067_dice",
                            },
                            {"key": "cnt", "value": 1.0, "valueStr": None},
                        ],
                    }
                ],
            }
        },
        "extra_definitions": {
            "rogue_2_dice_battle1": {
                "id": "rogue_2_dice_battle1",
                "name": "六面战斗骰子",
                "trap_id": "trap_067_dice",
                "description": "六面骰子",
                "buffs": [
                    {
                        "key": "misc_insert_token_card",
                        "blackboard": [
                            {
                                "key": "token_key",
                                "value": 0.0,
                                "valueStr": "trap_067_dice",
                            },
                            {"key": "cnt", "value": 1.0, "valueStr": None},
                        ],
                    }
                ],
            }
        },
    }
    return catalog


class MizukiTests(unittest.TestCase):
    def test_stage_pairs_and_catalog_stale(self):
        self.assertTrue(
            _is_catalog_stale({"extensions": {"exploration": {"developments": {}}}})
        )
        full_ext = dict(_rogue2_catalog().data["extensions"]["exploration"])
        self.assertFalse(_is_catalog_stale({"extensions": {"exploration": full_ext}}))
        without_extras = {k: v for k, v in full_ext.items() if k != "extra_definitions"}
        self.assertTrue(
            _is_catalog_stale({"extensions": {"exploration": without_extras}})
        )
        stages = {
            k: dict(name="共生", levelId=k, isElite="_e_" in k)
            for k in ("ro2_n_1_1", "ro2_e_1_1")
        }
        sel = stage_selection(stages)
        self.assertEqual(len(sel["groups"]), 1)
        self.assertEqual(sel["entries"]["ro2_e_1_1"]["difficulty"], "emergency")
        self.assertEqual(sel["entries"]["ro2_n_1_1"]["layers"], ["1"])
        self.assertNotIn("auto_variant_rules", sel["entries"]["ro2_n_1_1"])

    def test_asymmetric_zone_rates_and_thresholds(self):
        self.assertEqual(RATES_ATK[16:], (20, 20, 20))
        self.assertEqual(RATES_HP[16:], (20, 25, 30))
        outer, trace = [], []

        def log(rule, source="roguelike_topic_table", active=True):
            trace.append((rule, active))

        difficulty("normal", 0, None, outer, log)
        self.assertEqual(outer, [])
        with self.assertRaises(ConfigurationError):
            difficulty("normal", 1, None, [], log)
        difficulty("normal", 18, 2, outer, log)
        parsed = [(r["key"], values(r)) for r in outer]
        atk_row = next(
            v
            for k, v in parsed
            if v.get("key") == "enemy_atk_down"
            and "selector.enemy_level_type" not in v
            and v.get("selector.profession") != "trap"
        )
        hp_row = next(
            v
            for k, v in parsed
            if v.get("key") == "enemy_max_hp_down"
            and "selector.enemy_level_type" not in v
            and v.get("selector.profession") != "trap"
        )
        self.assertAlmostEqual(atk_row["atk"], 1.2**2)
        self.assertAlmostEqual(hp_row["max_hp"], 1.3**2)
        self.assertTrue(
            any(v.get("key") == "rogue_2_ep_damage_scale" for _, v in parsed)
        )
        self.assertTrue(
            any(v.get("key") == "rogue_2_enroll_3_difficulty_18" for _, v in parsed)
        )
        self.assertTrue(
            any(k == "level_char_limit_add" and v["value"] == -1 for k, v in parsed)
        )
        trap_ids = next(
            v["selector.char"]
            for _, v in parsed
            if v.get("selector.profession") == "trap"
        )
        self.assertIn("trap_065_normbox", trap_ids)
        self.assertIn("trap_066_rarebox", trap_ids)
        self.assertNotIn("trap_068_badbox", trap_ids)

    def test_casual_mode_applies_silent_squad_and_deduplicates_relic(self):
        outer, trace = [], []
        difficulty(
            "casual",
            18,
            None,
            outer,
            lambda rule, source="", active=True: trace.append(rule),
        )
        self.assertEqual(len(outer), 1)
        self.assertEqual(outer[0]["key"], "char_attribute_mul")
        self.assertEqual(values(outer[0]), {"atk": 0.35, "max_hp": 0.45, "def": 0.35})

        catalog = _rogue2_catalog()
        spec = dict(
            fixture_spec(),
            topic_id="rogue_2",
            stage="ro2_n_1_1",
            relics=["rogue_2_relic_grace_52"],
            topic={"mode": "casual", "exploration": {"grade": 18}},
        )
        result = inspect_spec(spec, catalog)
        self.assertTrue(result["valid"], result["errors"])
        warning_codes = {w["code"] for w in result["warnings"]}
        self.assertIn("cli.casual_duplicate_relic", warning_codes)
        self.assertIn("cli.casual_ignores_grade", warning_codes)
        frozen, _ = compile_spec(spec, catalog)
        outer_buffs = frozen["roguelike"]["generated_effects"]["outer_buffs"]
        self.assertEqual(outer_buffs, [])

    def test_san_defaults_and_labels(self):
        self.assertEqual(default_san("normal", 5), 100)
        self.assertEqual(default_san("normal", 6), 85)
        self.assertEqual(default_san("normal", 10), 70)
        self.assertEqual(default_san("casual", 18), 100)
        ranges = [
            {"sanMax": 100, "description": "<通明>"},
            {"sanMax": 99, "description": "<摇曳>"},
            {"sanMax": 49, "description": "<暗淡>"},
            {"sanMax": 0, "description": "<寂灭>"},
        ]
        self.assertEqual(san_label(ranges, 100), "<通明>")
        self.assertEqual(san_label(ranges, 70), "<摇曳>")
        self.assertEqual(san_label(ranges, 20), "<暗淡>")
        self.assertEqual(san_label(ranges, 0), "<寂灭>")

    def test_variations_and_squad_buffs(self):
        self.assertFalse(variation_buffs("rogue_2_variation_1"))
        self.assertEqual(len(variation_buffs("rogue_2_variation_2")), 3)
        self.assertEqual(
            values(variation_buffs("rogue_2_variation_5")[0])["magic_resistance"], 15
        )
        self.assertEqual(values(variation_buffs("rogue_2_variation_6")[0])["def"], 1.5)
        ext = _rogue2_catalog().data["extensions"]["exploration"]
        effects = compile_effects(
            ext,
            {
                "mode": "normal",
                "exploration": {"grade": 0, "developments": ["parent", "child"]},
                "squad_buffs": ["rogue_2_virtue_5", "rogue_2_virtue_3"],
                "variations": ["rogue_2_variation_1", "rogue_2_variation_2"],
            },
            {"material_version": "test"},
        )
        statuses = {r["rule"]: r["verification"] for r in effects["provenance"]}
        self.assertTrue(any("探索" in k and v == "不适用" for k, v in statuses.items()))
        self.assertTrue(any("创想" in k and v == "不适用" for k, v in statuses.items()))
        self.assertTrue(any("荣耀" in k and v == "实验性" for k, v in statuses.items()))

    def test_growth_prerequisites_and_override(self):
        ext = _rogue2_catalog().data["extensions"]["exploration"]
        with self.assertRaises(ConfigurationError):
            growth(ext, ["child"], None)
        records = growth(ext, ["parent", "child"], {"attack_percent": 10})
        self.assertEqual(values(records[0])["atk"], 0.1)
        self.assertEqual(values(records[1])["value"], 1)

    def test_compile_round_trip_and_san_dice_char_buffs(self):
        catalog = _rogue2_catalog()
        # 同名排异反应按中文名应报错提示冲突，按编号可准确区分。
        dup_spec = dict(
            fixture_spec(),
            topic_id="rogue_2",
            stage="ro2_n_1_1",
            entry={"char_buffs": [{"id": "造血障碍", "operators": ["测试干员"]}]},
        )
        dup_check = inspect_spec(dup_spec, catalog)
        self.assertFalse(dup_check["valid"])
        self.assertIn("rogue_2_mutation_1", dup_check["errors"][0]["message"])
        self.assertIn("rogue_2_mutation_9", dup_check["errors"][0]["message"])

        # 骰子点数超过所选战斗骰子面数应报错。
        dice_spec = dict(
            fixture_spec(),
            topic_id="rogue_2",
            stage="ro2_n_1_1",
            topic={"dice_roll": [12], "battle_dice": "rogue_2_dice_battle1"},
        )
        dice_check = inspect_spec(dice_spec, catalog)
        self.assertFalse(dice_check["valid"])
        self.assertEqual(dice_check["errors"][0]["path"], "/topic/dice_roll")

        rows = topic.catalog_rows("exploration", catalog)
        buff_names = {row["id"]: row["name"] for row in rows["char_buffs"]}
        self.assertEqual(buff_names["rogue_2_mutation_1"], "造血障碍")
        self.assertEqual(
            buff_names["rogue_2_mutation_9"], "造血障碍（同化进化 / N16+）"
        )
        zones_by_id = {row["id"]: row for row in rows["zones"]}
        self.assertFalse(zones_by_id["zone_1"]["is_special"])
        self.assertEqual(zones_by_id["zone_1"]["region_kind"], "normal")
        self.assertTrue(zones_by_id["zone_7"]["is_special"])
        self.assertEqual(zones_by_id["zone_7"]["region_kind"], "portal")
        self.assertEqual(rows["dice_battle_relics"][0]["face_count"], 6)

        spec = dict(
            fixture_spec(),
            topic_id="rogue_2",
            stage="ro2_n_1_1",
            entry={
                "char_buffs": [{"id": "rogue_2_mutation_1", "operators": ["测试干员"]}]
            },
            topic={
                "exploration": {
                    "grade": 10,
                    "normal_zone_visits": 2,
                    "developments": ["parent"],
                },
                "dice_roll": [4, 6],
                "battle_dice": "rogue_2_dice_battle1",
                "active_tool": "rogue_2_active_tool_1",
                "squad_buffs": ["rogue_2_virtue_5"],
                "variations": ["rogue_2_variation_5"],
            },
        )
        result = inspect_spec(spec, catalog)
        self.assertTrue(result["valid"], result["errors"])
        frozen, summary = compile_spec(spec, catalog)
        meta = frozen["roguelike"]["topic_entry"]
        self.assertEqual(meta["san"], 70)
        self.assertEqual(meta["dice_roll"], [4, 6])
        self.assertEqual(
            {item["id"] for item in meta["extra_buffs"]},
            {"rogue_2_dice_battle1", "rogue_2_active_tool_1"},
        )
        self.assertEqual(
            frozen["roguelike"]["entry"]["char_buffs"][0]["id"], "rogue_2_mutation_1"
        )
        self.assertTrue(summary["exploration"]["grade"] == 10)

    def test_box_candidates_and_allydonq_hint(self):
        geometry = {
            "predefines": {
                "tokenInsts": [
                    {
                        "alias": f"{kind}#1",
                        "inst": {"characterKey": kind},
                        "position": {"row": 1, "col": 3},
                        "hidden": True,
                    }
                    for kind in (
                        "trap_065_normbox",
                        "trap_066_rarebox",
                        "trap_068_badbox",
                    )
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
                                "key": f"{kind}#1",
                                "randomSpawnGroupKey": "g1",
                            }
                            for kind in (
                                "trap_065_normbox",
                                "trap_066_rarebox",
                                "trap_068_badbox",
                            )
                        ]
                    }
                ]
            }
        ]
        cands = box_candidates(geometry, waves, {}, hard=False)
        self.assertEqual(len(cands), 3)
        self.assertEqual({c["exclusive_group"] for c in cands}, {"0:0:g1"})

        catalog = _rogue2_catalog()
        hints = topic.stage_hints(
            catalog.data,
            {"stage_id": "ro2_n_1_1"},
            {"box_candidates": cands, "hidden_token_ids": ["trap_079_allydonq"]},
        )
        self.assertEqual(hints["box_candidate_count"], 3)
        self.assertEqual(
            [row["id"] for row in hints["ending_relic_hints"]["optional"]],
            ["rogue_2_relic_grace_83", "rogue_2_relic_grace_84"],
        )
        b5_hints = topic.stage_hints(
            catalog.data,
            {"stage_id": "ro2_b_5", "group_id": "ro2_b_5"},
            {"box_candidates": [], "hidden_token_ids": []},
        )
        self.assertEqual(
            [row["id"] for row in b5_hints["ending_relic_hints"]["recommended"]],
            ["rogue_2_relic_grace_83"],
        )
        self.assertEqual(
            [row["id"] for row in b5_hints["ending_relic_hints"]["optional"]],
            ["rogue_2_relic_grace_86"],
        )

        b6_hints = topic.stage_hints(
            catalog.data, {"stage_id": "ro2_b_6"}, {"id": "ro2_b_6"}
        )
        self.assertEqual(b6_hints["ending_relic_hints"]["recommended"], [])
        self.assertEqual(
            [row["id"] for row in b6_hints["ending_relic_hints"]["optional"]],
            ["rogue_2_relic_curse_10"],
        )

        b7_hints = topic.stage_hints(
            catalog.data, {"stage_id": "ro2_b_7"}, {"id": "ro2_b_7"}
        )
        self.assertEqual(b7_hints["ending_relic_hints"]["recommended"], [])
        self.assertEqual(
            [row["id"] for row in b7_hints["ending_relic_hints"]["optional"]],
            [
                "rogue_2_relic_grace_88",
                "rogue_2_relic_grace_89",
                "rogue_2_relic_grace_90",
            ],
        )

    def test_dice_roll_without_battle_dice_emits_warning(self):
        catalog = _rogue2_catalog()
        spec = dict(
            fixture_spec(),
            topic_id="rogue_2",
            stage="ro2_n_1_1",
            topic={"exploration": {"grade": 0}, "dice_roll": [4, 6]},
        )
        report = inspect_spec(spec, catalog)
        self.assertTrue(report["valid"], report["errors"])
        codes = [w["code"] for w in report["warnings"]]
        self.assertIn("cli.dice_roll_without_battle_dice", codes)

    def test_battle_dice_brief_panels_and_device_sources(self):
        catalog = _rogue2_catalog()
        for op in catalog.data["operators"].values():
            op.setdefault("profession", 512)
            op.setdefault("subProfessionId", "pioneer")
            op.setdefault("position", 1)
            op.setdefault(
                "phases",
                [{"rangeId": None, "attributesKeyFrames": []} for _ in range(3)],
            )
        spec = dict(
            fixture_spec(),
            topic_id="rogue_2",
            stage="ro2_n_1_1",
            topic={
                "exploration": {"grade": 18, "normal_zone_visits": 1},
                "battle_dice": "rogue_2_dice_battle1",
                "dice_roll": [6],
                "active_tool": "rogue_2_active_tool_1",
            },
        )
        frozen, _ = compile_spec(spec, catalog)
        details = {"enemies": [], "ranges": {}, "stage_devices": []}
        panels = brief_panels.build_panels(frozen, details, catalog)
        self.assertEqual(len(panels["operators"]), 1)
        devices = active_tools.device_sources(frozen, catalog, details)
        names = [item["name"] for item in devices]
        self.assertIn("六面战斗骰子", names)
        self.assertTrue(any(name.startswith("支援补给站") for name in names))

    def test_enroll3_env_system_injected_for_n16_and_shared_data_mutations(self):
        catalog = _rogue2_catalog()

        def env_keys(frozen):
            return [
                values(b).get("key")
                for b in frozen["roguelike"]["generated_effects"]["outer_buffs"]
                if b["key"] == "misc_add_env_system"
            ]

        # N16+ 自动注入一次 env_027_rogue2enroll3。
        n16_spec = dict(
            fixture_spec(),
            topic_id="rogue_2",
            stage="ro2_n_1_1",
            topic={"exploration": {"grade": 16, "normal_zone_visits": 1}},
        )
        n16_frozen, _ = compile_spec(n16_spec, catalog)
        self.assertEqual(env_keys(n16_frozen), [ENROLL3_ENV_SYSTEM])

        # N16+ 同时携带 N16+ 排异反应不重复注入。
        both_spec = dict(
            n16_spec,
            entry={
                "char_buffs": [{"id": "rogue_2_mutation_9", "operators": ["测试干员"]}]
            },
        )
        both_frozen, _ = compile_spec(both_spec, catalog)
        self.assertEqual(env_keys(both_frozen), [ENROLL3_ENV_SYSTEM])

        # N0 携带 char_shared_data 排异/进化时同样注入一次。
        for mutation_id in ("rogue_2_mutation_9", "rogue_2_mutation_19"):
            low_spec = dict(
                fixture_spec(),
                topic_id="rogue_2",
                stage="ro2_n_1_1",
                entry={"char_buffs": [{"id": mutation_id, "operators": ["测试干员"]}]},
            )
            low_frozen, _ = compile_spec(low_spec, catalog)
            self.assertEqual(env_keys(low_frozen), [ENROLL3_ENV_SYSTEM])

        # N0 未携带 char_shared_data 排异时不注入。
        plain_spec = dict(
            fixture_spec(),
            topic_id="rogue_2",
            stage="ro2_n_1_1",
            entry={
                "char_buffs": [{"id": "rogue_2_mutation_1", "operators": ["测试干员"]}]
            },
        )
        plain_frozen, _ = compile_spec(plain_spec, catalog)
        self.assertEqual(env_keys(plain_frozen), [])
