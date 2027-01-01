"""Exercise briefing estimates against the compiled battle input shape."""

import unittest
from types import SimpleNamespace

from arkrogue.spec.brief_panels import build_panels
from arkrogue.spec.topics.effects import _enemy_buff, _record, _trap_buff, ZoneGrowth


class BriefPanelTests(unittest.TestCase):
    def test_zone_visits_exclusions_and_relics(self):
        buffs = [
            _enemy_buff("enemy_atk_down", level="ELITE|BOSS", atk=1.15),
            _trap_buff("enemy_atk_down", "trap_example", atk=100),
        ]
        for _ in range(2):
            ZoneGrowth(1.2, 1.1).append_visit(
                buffs, [], exclude_atk="excluded", exclude_hp="other", trap_ids=None
            )
        snapshot = {
            "roguelike": {
                "generated_effects": {"outer_buffs": buffs},
                "relics": [{"id": "speed"}],
            }
        }
        catalog = SimpleNamespace(
            data={
                "relics": {
                    "speed": {
                        "buffs": [_enemy_buff("enemy_move_speed_down", move_speed=0.8)]
                    }
                }
            }
        )
        details = {
            "enemies": [
                {
                    "id": "boss",
                    "class_type": 2,
                    "hp": 100,
                    "atk": 200,
                    "move_speed": 0.5,
                    "base_attack_time": 2,
                    "attack_speed": 80,
                },
                {"id": "excluded", "class_type": 0, "atk": 200},
                {"id": "other", "class_type": 1, "hp": 100},
            ]
        }
        boss, excluded, other = build_panels(snapshot, details, catalog)["enemies"]
        self.assertEqual(
            (boss["atk"], boss["hp"], boss["move_speed"]), (331.2, 121, 0.4)
        )
        self.assertEqual(boss["attack_interval"], 2.5)
        self.assertIsNone(other["attack_interval"])
        self.assertTrue(boss["is_boss"])
        self.assertEqual(excluded["atk"], 200)
        self.assertIsNone(excluded["hp"])
        self.assertEqual(other["hp"], 100)
        self.assertEqual(details["enemies"][0]["atk"], 200)

    def test_frozen_skill_and_filtered_operator_bonuses(self):
        operator = {
            "id": "char_a",
            "template_id": None,
            "phase": 0,
            "level": 1,
            "potential_rank": 0,
            "favor_battle_phase": 0,
            "module": None,
            "skill_id": "skill",
            "skill_level": 2,
        }
        attrs = {
            "maxHp": 1200,
            "atk": 300,
            "def": 150,
            "magicResistance": 0,
            "cost": 12,
            "blockCnt": 2,
            "attackSpeed": 100,
            "respawnTime": 70,
        }
        entry = {
            "profession": 1,
            "position": 1,
            "name": "A",
            "max_levels": {"0": 30},
            "max_potential": 6,
            "phases": [
                {"rangeId": "r", "attributesKeyFrames": [{"level": 1, "data": attrs}]}
            ],
        }
        skill = {
            "name": "Burst",
            "duration": 15,
            "rangeId": "s",
            "spData": {"initSp": 8, "spCost": 20},
        }
        relics = {
            "blade": {
                "buffs": [
                    _record(
                        "char_attribute_mul",
                        **{"selector.profession": "warrior", "atk": 0.25},
                    ),
                    _record(
                        "char_attribute_add",
                        **{"selector.buildable": "ranged", "atk": 100},
                    ),
                    _record(
                        "char_attribute_add", **{"selector.unknown": 1, "atk": 100}
                    ),
                ]
            }
        }
        catalog = SimpleNamespace(
            data={
                "operators": {"char_a": entry},
                "skills": {"skill": {"levels": [{}, skill]}},
                "favor": {"by_percent": {"0": {"battle_phase": 0}}},
                "relics": relics,
            }
        )
        snapshot = {"operators": [operator], "roguelike": {"relics": [{"id": "blade"}]}}
        panels = build_panels(snapshot, {"enemies": []}, catalog)
        row = panels["operators"][0]
        self.assertEqual(row["atk"], 375)
        self.assertEqual(row["skill"]["initial_sp"], 8)
        self.assertEqual((row["range_id"], row["skill"]["range_id"]), ("r", "s"))
        self.assertEqual(
            panels["unmodeled_effects"],
            [{"source": "blade", "key": "char_attribute_add"}],
        )

    def test_bound_dynamic_runes_and_two_stage_precision(self):
        attrs = {
            "maxHp": 1325,
            "baseAttackTime": 1.2,
            "atk": 325,
            "def": 310,
            "magicResistance": 0,
            "cost": 11,
            "blockCnt": 2,
            "attackSpeed": 100,
            "respawnTime": 70,
        }
        entry = {
            "profession": 512,
            "subProfessionId": "pioneer",
            "position": 1,
            "name": "芬",
            "max_levels": {"1": 55},
            "max_potential": 6,
            "phases": [
                {},
                {
                    "rangeId": "1-1",
                    "attributesKeyFrames": [{"level": 55, "data": attrs}],
                },
            ],
            "talents": [
                {
                    "candidates": [
                        {
                            "unlockCondition": {"phase": 1, "level": 1},
                            "requiredPotentialRank": 0,
                            "name": "轻量化",
                            "description": "部署费用-{cost}",
                            "blackboard": [{"key": "cost", "value": 1}],
                        }
                    ]
                }
            ],
        }
        operator = {
            "id": "char_123_fang",
            "base_id": "char_123_fang",
            "template_id": None,
            "phase": 1,
            "level": 55,
            "potential_rank": 0,
            "favor_battle_phase": 0,
            "module": None,
            "skill_id": "sk",
            "skill_level": 7,
        }
        skill = {
            "name": "Charge",
            "duration": None,
            "rangeId": None,
            "spData": {"initSp": 6, "spCost": 25, "spType": 1},
        }
        relics = {
            "band_6": {"buffs": [_record("char_attribute_mul", atk=0.15, def_=0.15)]},
            "hand": {
                "buffs": [
                    _record(
                        "char_skill_cost_mul",
                        **{"selector.sub_profession": "pioneer|charger", "scale": 0.5},
                    ),
                    _record(
                        "char_attribute_final_scaler",
                        **{"selector.profession": "pioneer", "respawn_time": -0.5},
                    ),
                ]
            },
            "gold_spd": {
                "buffs": [
                    _record(
                        "layer_char_attribute_add",
                        attack_speed=7,
                        stack_by_res="rogue_6_gold",
                        stack_by_res_cnt=5,
                    )
                ]
            },
            "cargo_inv": {
                "buffs": [
                    _record(
                        "global_buff_normal",
                        key="rogue_6_relic_inventory",
                        atk=0.08,
                        max_hp=0.08,
                    ),
                    _record(
                        "global_buff_normal",
                        key="rogue_6_relic_inventory_cost",
                        cnt=4,
                        value=-6,
                    ),
                    _record(
                        "global_buff_normal",
                        key="rogue_6_relic_employ",
                        atk=0.4,
                    ),
                ]
            },
            "rand": {
                "buffs": [
                    _record(
                        "char_random_target_attribute",
                        **{"cnt": 1, "multiplier@atk": 1.0, "multiplier@max_hp": 1.0},
                    )
                ]
            },
        }
        # Note: dict key `def_` isn't `def`; set `def` directly on blackboard.
        relics["band_6"]["buffs"][0]["blackboard"][1]["key"] = "def"
        catalog = SimpleNamespace(
            data={
                "operators": {"char_123_fang": entry},
                "skills": {"sk": {"levels": [skill] * 7}},
                "favor": {"by_percent": {"0": {"battle_phase": 0}}},
                "relics": relics,
                "squads": {"band_6": relics["band_6"]},
            }
        )
        snapshot = {
            "stage": {"id": "e1", "difficulty": 2},
            "operators": [operator],
            "roguelike": {
                "gold": 15,
                "squad": {"id": "band_6", "layer": 1},
                "relics": [
                    {"id": "hand", "layer": 1},
                    {"id": "gold_spd", "layer": 1},
                    {"id": "cargo_inv", "layer": 1},
                    {"id": "rand", "layer": 1},
                ],
                "topic_entry": {
                    "scrap_inventory": {"count": 3, "limit": 8, "value": 0}
                },
                "entry": {
                    "emergency_operators": ["char_123_fang"],
                    "char_buffs": [
                        {
                            "id": "cb1",
                            "operators": ["char_123_fang"],
                            "operator_indices": [0],
                            "features": [_record("char_attribute_add", def_=50)],
                        }
                    ],
                    "random_targets": [
                        {
                            "relic_id": "rand",
                            "relic_index": 3,
                            "feature_index": 0,
                            "feature_key": "char_random_target_attribute",
                            "operators": ["char_123_fang"],
                            "operator_indices": [0],
                        }
                    ],
                },
            },
        }
        snapshot["roguelike"]["entry"]["char_buffs"][0]["features"][0]["blackboard"][0][
            "key"
        ] = "def"
        details = {
            "geometry": {
                "mapData": {"tags": []},
                "runes": [
                    {
                        "difficultyMask": 2,
                        "key": "enemy_attribute_mul",
                        "professionMask": 1023,
                        "buildableMask": 3,
                        "blackboard": [
                            {"key": "max_hp", "value": 1.5, "valueStr": None},
                            {"key": "atk", "value": 1.2, "valueStr": None},
                        ],
                    },
                    {
                        "difficultyMask": 2,
                        "key": "enemy_weight_add",
                        "professionMask": 1023,
                        "buildableMask": 3,
                        "blackboard": [{"key": "value", "value": 1, "valueStr": None}],
                    },
                    {
                        "difficultyMask": 2,
                        "key": "enemy_attackradius_mul",
                        "professionMask": 1023,
                        "buildableMask": 3,
                        "blackboard": [
                            {"key": "scale", "value": 1.5, "valueStr": None}
                        ],
                    },
                    {
                        "difficultyMask": 15,
                        "key": "char_attribute_mul",
                        "professionMask": 1023,
                        "buildableMask": 3,
                        "blackboard": [
                            {"key": "char", "value": 0, "valueStr": "trap_324_shmbmb"},
                            {"key": "atk", "value": 2.0, "valueStr": None},
                        ],
                    },
                ],
            },
            "enemies": [
                {
                    "id": "boss",
                    "class_type": 2,
                    "hp": 1000,
                    "atk": 500,
                    "mass": 2,
                    "range_radius": 2.0,
                    "mode_count": 3,
                }
            ],
        }
        panels = build_panels(snapshot, details, catalog)
        self.assertEqual(panels["unmodeled_effects"], [])
        op = panels["operators"][0]
        self.assertEqual((op["base_attack_time"], op["attack_interval"]), (1.2, 0.9917))
        # stage1: hp=round(1325*2)=2650, atk=round(325*2.15)=699, def=round((310+50)*1.15)=414
        # stage2: hp=2650*(1+0.24)=3286, atk=699*(1+0.24+0.4)=1146.36
        self.assertEqual((op["hp"], op["atk"], op["def"]), (3286.0, 1146.36, 414.0))
        self.assertEqual(
            (op["attack_speed"], op["cost"], op["respawn_time"]), (121.0, 5.0, 35.0)
        )
        self.assertEqual(
            (op["skill"]["sp_cost"], op["skill"]["base_sp_cost"]), (12, 25)
        )
        self.assertEqual(op["talents"][0]["name"], "轻量化")
        en = panels["enemies"][0]
        self.assertEqual(
            (en["hp"], en["atk"], en["mass"], en["range_radius"], en["mode_count"]),
            (1500.0, 600.0, 3.0, 3.0, 3),
        )

    def test_skill_semantics_and_operator_trait_in_panels(self):
        entry = {
            "name": "维什戴尔",
            "profession": 2,
            "subProfessionId": "bombarder",
            "position": 2,
            "max_levels": {"0": 50},
            "max_potential": 6,
            "description": "攻击造成<@ba.kw>群体物理伤害</>",
            "phases": [
                {
                    "attributesKeyFrames": [
                        {
                            "level": 1,
                            "data": {
                                "maxHp": 1000,
                                "atk": 600,
                                "def": 100,
                                "magicResistance": 0,
                                "cost": 25,
                                "blockCnt": 1,
                                "attackSpeed": 100,
                                "baseAttackTime": 2.1,
                                "respawnTime": 70,
                            },
                        }
                    ]
                }
            ],
            "favorKeyFrames": [],
            "potentialRanks": [],
            "talents": [],
        }
        skill = {
            "name": "爆裂黎明",
            "description": "攻击装有{ammo}发弹药，打完后结束（可随时停止技能）",
            "skillType": 1,
            "durationType": 1,
            "duration": -1.0,
            "spData": {
                "spType": 1,
                "spCost": 50,
                "initSp": 40,
                "maxChargeTime": 1,
                "increment": 1.0,
            },
            "blackboard": [{"key": "ammo", "value": 6.0}],
        }
        catalog = SimpleNamespace(
            data={
                "operators": {"char_1035_wisdel": entry},
                "skills": {"skchr_wisdel_3": {"levels": [skill]}},
                "favor": {"by_percent": {"0": {"battle_phase": 0}}},
            }
        )
        snapshot = {
            "stage": {"id": "s1", "difficulty": 1},
            "operators": [
                {
                    "id": "char_1035_wisdel",
                    "template_id": None,
                    "phase": 0,
                    "level": 1,
                    "potential_rank": 0,
                    "favor_battle_phase": 0,
                    "skill_id": "skchr_wisdel_3",
                    "skill_level": 1,
                    "module": None,
                }
            ],
        }
        panels = build_panels(snapshot, {"geometry": {}, "enemies": []}, catalog)
        op = panels["operators"][0]
        self.assertEqual(op["trait_description"], "攻击造成群体物理伤害")
        self.assertEqual(op["skill"]["skill_type"], "manual")
        self.assertEqual(op["skill"]["duration_type"], "ammo")
        self.assertEqual(op["skill"]["duration_mode"], "ammo")
        self.assertTrue(op["skill"]["is_ammo"])
        self.assertEqual(op["skill"]["sp_type_name"], "time")
        self.assertEqual(op["skill"]["max_charges"], 1)
        self.assertIn("6发弹药", op["skill"]["description"])

    def test_char_attribute_final_scaler_positive_factor_and_negative_delta(self):
        entry = {
            "name": "芬",
            "profession": 1,
            "subProfessionId": "pioneer",
            "position": 1,
            "max_levels": {"0": 55},
            "max_potential": 6,
            "phases": [
                {
                    "attributesKeyFrames": [
                        {
                            "level": 1,
                            "data": {
                                "maxHp": 1000,
                                "atk": 300,
                                "def": 200,
                                "magicResistance": 0,
                                "cost": 10,
                                "blockCnt": 2,
                                "attackSpeed": 100,
                                "baseAttackTime": 1.0,
                                "respawnTime": 70,
                            },
                        }
                    ]
                }
            ],
            "favorKeyFrames": [],
            "potentialRanks": [],
            "talents": [],
        }
        catalog = SimpleNamespace(
            data={
                "operators": {"char_123_fang": entry},
                "skills": {},
                "favor": {"by_percent": {"0": {"battle_phase": 0}}},
                "relics": {
                    "r_pos": {
                        "buffs": [
                            {
                                "key": "char_attribute_final_scaler",
                                "blackboard": [{"key": "respawn_time", "value": 1.5}],
                            }
                        ]
                    },
                    "r_neg": {
                        "buffs": [
                            {
                                "key": "char_attribute_final_scaler",
                                "blackboard": [{"key": "respawn_time", "value": -0.5}],
                            }
                        ]
                    },
                },
            }
        )
        base_snapshot = {
            "stage": {"id": "s1", "difficulty": 1},
            "operators": [
                {
                    "id": "char_123_fang",
                    "template_id": None,
                    "phase": 0,
                    "level": 1,
                    "potential_rank": 0,
                    "favor_battle_phase": 0,
                    "skill_id": None,
                    "skill_level": 1,
                    "module": None,
                }
            ],
        }
        details = {"geometry": {}, "enemies": []}

        # 正值系数 0.5 直接作为倍率（如「血肉畸变」-50%）。
        mut_snap = {
            **base_snapshot,
            "roguelike": {
                "entry": {
                    "char_buffs": [
                        {
                            "id": "rogue_2_mutation_4",
                            "operators": ["char_123_fang"],
                            "features": [
                                {
                                    "key": "char_attribute_final_scaler",
                                    "blackboard": [
                                        {"key": "max_hp", "value": 0.5},
                                        {"key": "atk", "value": 0.5},
                                        {"key": "def", "value": 0.5},
                                        {"key": "cost", "value": 0.5},
                                        {"key": "respawn_time", "value": 0.5},
                                    ],
                                }
                            ],
                        }
                    ]
                }
            },
        }
        op_mut = build_panels(mut_snap, details, catalog)["operators"][0]
        self.assertEqual(
            (
                op_mut["hp"],
                op_mut["atk"],
                op_mut["def"],
                op_mut["cost"],
                op_mut["respawn_time"],
            ),
            (500.0, 150.0, 100.0, 5.0, 35.0),
        )

        # 正值系数 1.5 直接作为倍率（如「祭日之契」再部署时间 +50%）；负值 -0.5 按 1 + value。
        pos_snap = {
            **base_snapshot,
            "roguelike": {"relics": [{"id": "r_pos", "layer": 1}]},
        }
        self.assertEqual(
            build_panels(pos_snap, details, catalog)["operators"][0]["respawn_time"],
            105.0,
        )
        neg_snap = {
            **base_snapshot,
            "roguelike": {"relics": [{"id": "r_neg", "layer": 1}]},
        }
        self.assertEqual(
            build_panels(neg_snap, details, catalog)["operators"][0]["respawn_time"],
            35.0,
        )
