"""Synthetic catalog tests independent of installed materials."""

import unittest
from types import SimpleNamespace

from arkrogue.spec.catalog_views import operator_rows
from arkrogue.spec.operator_query import operator_detail
from arkrogue.materials.catalog.index_db import _summary


def catalog():
    stats = dict(
        maxHp=100,
        atk=42,
        magicResistance=0,
        cost=10,
        blockCnt=1,
        attackSpeed=120,
        baseAttackTime=1.5,
        respawnTime=70,
    )
    stats["def"] = 2
    operator = {
        "id": "unit",
        "name": "测试员",
        "base_id": "unit",
        "profession": 32,
        "position": 2,
        "rarity": 4,
        "max_levels": {"0": 10},
        "max_potential": 1,
        "template_ids": [],
        "module_ids": ["m"],
        "skills": [{"skillId": "s", "initialUnlockCond": {"phase": 0, "level": 1}}],
        "skill_limits": [{"skill_id": "s", "max_skill_level": 1, "max_mastery": 0}],
        "phases": [
            {"rangeId": "normal", "attributesKeyFrames": [{"level": 1, "data": stats}]}
        ],
        "description": "<b>法术</>攻击",
        "talents": [{"candidates": [{"name": "侦测", "description": "反隐"}]}],
    }
    skill = {
        "levels": [
            {
                "name": "一击",
                "description": "造成{power}真实伤害",
                "blackboard": [{"key": "power", "value": 27}],
                "duration": 0,
                "skillType": 1,
                "spData": {"spCost": 4, "spType": 1},
            }
        ]
    }
    module = {
        "id": "m",
        "name": "延伸",
        "selectable": True,
        "unlock_phase": 0,
        "unlock_level": 1,
        "max_level": 1,
        "raw": {"isSpecialEquip": False, "unlockFavors": {}},
        "battle_data": {
            "phases": [
                {
                    "equipLevel": 1,
                    "parts": [
                        {
                            "addOrOverrideTalentDataBundle": {
                                "candidates": [
                                    {
                                        "rangeId": "extended",
                                        "displayRangeId": True,
                                        "isHideTalent": True,
                                    }
                                ]
                            }
                        }
                    ],
                }
            ]
        },
    }
    return SimpleNamespace(
        data={
            "operators": {"unit": operator},
            "templates": {},
            "skills": {"s": skill},
            "modules": {"m": module},
            "favor": {"by_percent": {"200": {"battle_phase": 0, "favor_point": 0}}},
        }
    )


class CatalogSearch(unittest.TestCase):
    def test_projected_mechanisms(self):
        data = catalog().data
        projected = {
            k: {key: _summary(k, v) for key, v in data[k].items()}
            for k in ("operators", "templates", "skills", "modules")
        }
        rows = operator_rows(
            projected, query="反隐 27真实伤害", profession="caster", position="ranged"
        )
        self.assertEqual(
            rows,
            operator_rows(
                data, query="反隐 27真实伤害", profession="caster", position="ranged"
            ),
        )
        self.assertEqual(rows[0]["attributes"]["attack_interval"], 1.25)
        skill = rows[0]["skills"][0]
        self.assertEqual(
            (skill["sp_type_name"], skill["sp_cost"], skill["description"]),
            ("time", 4, "造成27真实伤害"),
        )
        self.assertEqual(rows[0]["matched_in"], ["天赋1", "技能1"])
        self.assertEqual(rows[0]["match_source"], "description_fallback")
        self.assertEqual(rows[0]["rarity"], 5)
        self.assertEqual(rows[0]["trait_description"], "法术攻击")
        self.assertFalse(operator_rows(projected, position="MELEE"))
        self.assertFalse(operator_rows(projected, profession="medic"))

    def test_match_source_tag_description_and_blackboard(self):
        data = catalog().data
        data["operators"]["unit"]["tagList"] = ["输出", "群攻"]
        data["modules"]["m"]["battle_data"]["phases"][0]["parts"].append(
            {
                "overrideTraitDataBundle": {
                    "candidates": [
                        {
                            "upgradeDescription": "额外造成{splash_ratio:0%}溅射伤害",
                            "blackboard": [{"key": "splash_ratio", "value": 0.5}],
                        }
                    ]
                }
            }
        )
        projected = {
            k: {key: _summary(k, v) for key, v in data[k].items()}
            for k in ("operators", "templates", "skills", "modules")
        }

        tag_rows = operator_rows(projected, query="输出")
        self.assertEqual(tag_rows, operator_rows(data, query="输出"))
        self.assertEqual(tag_rows[0]["matched_in"], ["标签"])
        self.assertEqual(tag_rows[0]["match_source"], "structured_tag")

        mod_desc_rows = operator_rows(projected, query="50%溅射伤害")
        self.assertEqual(mod_desc_rows, operator_rows(data, query="50%溅射伤害"))
        self.assertEqual(mod_desc_rows[0]["matched_in"], ["模组 m"])
        self.assertEqual(mod_desc_rows[0]["match_source"], "description_fallback")

        bb_rows = operator_rows(projected, query="splash_ratio")
        self.assertEqual(bb_rows, operator_rows(data, query="splash_ratio"))
        self.assertEqual(bb_rows[0]["matched_in"], ["模组 m参数"])
        self.assertEqual(bb_rows[0]["match_source"], "blackboard")

        mixed_rows = operator_rows(projected, query="输出 power")
        self.assertEqual(mixed_rows, operator_rows(data, query="输出 power"))
        self.assertEqual(mixed_rows[0]["matched_in"], ["标签", "技能1参数"])
        self.assertEqual(mixed_rows[0]["match_source"], "blackboard")

    def test_operator_by_id_and_name(self):
        detail = operator_detail(catalog(), "测试员")
        self.assertEqual(detail, operator_detail(catalog(), "unit"))
        self.assertEqual(detail["attributes"]["atk"], 42)
        self.assertEqual(detail["skills"][0]["description"], "造成27真实伤害")
        self.assertEqual(detail["skills"][0]["sp_cost"], 4)
        self.assertEqual(detail["talents"][0]["name"], "侦测")
