import unittest

from arkrogue.core.contracts import validate
from arkrogue.spec.briefing import build_briefing
from arkrogue.spec.tactical import format_summary
from .test_briefing import _stage


class DeviceTest(unittest.TestCase):
    def test_replaced_box_keeps_source_mechanics(self):
        details = _stage()
        details["tile_definitions"] = {
            "tile_start": {"name": "入口", "description": "敌人出现"}
        }
        details["devices"] = [
            dict(
                id="box",
                name="测试箱",
                field="predefines",
                alias="old",
                mechanics={
                    "description": "测试装置",
                    "frames": [{"level": 1, "data": {"maxHp": 450}}],
                    "talents": [
                        {
                            "description": "防御+{n}",
                            "blackboard": [{"key": "n", "value": 20}],
                        }
                    ],
                    "skills": [{"description": "反弹部分伤害"}],
                },
            )
        ]
        box = dict(
            type="box", row=1, col=0, source_field="predefines", source_alias="old"
        )
        snapshot = {
            "stage": {"id": "demo", "difficulty": 1},
            "roguelike": {
                "entry": {"box_layout": {"replace_types": ["box"], "boxes": [box]}}
            },
        }
        panels = {
            "estimated": True,
            "enemies": [
                {"id": "enemy", "move_speed": 1, "def": 1100, "motion_mode": "FLY"}
            ],
            "operators": [],
        }
        brief = build_briefing(snapshot, details, panels)
        validate("cli/stage-briefing.schema.json", brief)
        (device,) = brief["devices"]
        self.assertEqual(device["talents"][0]["description"], "防御+20")
        self.assertEqual(device["base_stats"]["hp"], 450)
        self.assertEqual(
            brief["tactical_summary"]["enemy_highlights"]["high_defense"], ["enemy"]
        )
        text = format_summary(brief)
        for phrase in ("测试箱 (1,0)", "反弹部分伤害", "敌人出现", "飞行"):
            self.assertIn(phrase, text)
        self.assertLess(len(text.encode()), 3072)

        panels["operators"] = [
            {"name": "候选", "skill": {"name": "技能", "description": "长描述" * 20}}
        ] * 12
        panels["enemies"] *= 40
        compact = format_summary(brief)
        self.assertLessEqual(len(compact.encode()), 3072)
        self.assertIn("反弹部分伤害", compact)
        self.assertIn("估算并发峰值", compact)
