import unittest
from copy import deepcopy

from arkrogue.core.contracts import validate
from arkrogue.spec.brief_panels import build_panels
from arkrogue.spec.briefing import build_briefing
from arkrogue.spec.tactical import format_summary

from .test_catalog_operator_search import catalog
from .test_briefing import _stage


class RosterOptionsTest(unittest.TestCase):
    def test_summary_uses_highest_level_totals_and_active_changes(self):
        brief = build_briefing(
            {"stage": {"id": "demo", "difficulty": 1}},
            _stage(),
            {
                "estimated": True,
                "enemies": [{"id": "enemy", "move_speed": 1}],
                "operators": [],
            },
        )
        base = format_summary(brief)
        first = {
            "level": 1,
            "attributes": [{"label": "生命", "value": 50}],
            "trait_changes": [{"active": True}],
            "talent_changes": [{"active": False}],
        }
        highest = {
            "level": 3,
            "attributes": [
                {"label": "生命", "value": 150.0},
                {"label": "防御", "value": 35.0},
            ],
            "trait_changes": [{"active": True}],
            "talent_changes": [{"active": True}],
        }
        brief["roster_options"] = [
            {
                "name": "干员",
                "skills": [],
                "modules": [
                    {"name": "甲", "max_level": 3, "levels": [highest, first]},
                    {"name": "乙", "max_level": 1, "levels": [first]},
                ],
            }
        ]
        summary = format_summary(brief)
        self.assertTrue(summary.startswith(base + "\n\n"))
        self.assertIn("甲（3级，生命 +150、防御 +35，改写特性和天赋）", summary)
        self.assertIn("乙（1级，生命 +50，改写特性）", summary)

    def test_skills_and_module_at_current_level(self):
        data = catalog()
        entry = data.data["operators"]["unit"]
        for key, level in (("second", 2), ("third", 3)):
            data.data["skills"][key] = deepcopy(data.data["skills"]["s"])
            data.data["skills"][key]["levels"][0]["name"] = key
            entry["skills"].append(
                {"skillId": key, "initialUnlockCond": {"phase": 0, "level": level}}
            )
            entry["skill_limits"].append(
                {"skill_id": key, "max_skill_level": 1, "max_mastery": 0}
            )
        operator = dict(
            id="unit",
            template_id=None,
            phase=0,
            level=2,
            potential_rank=0,
            favor_battle_phase=0,
            skill_index=0,
            skill_level=1,
            skill_id="s",
            module=None,
        )
        snapshot = {"stage": {"id": "demo", "difficulty": 1}, "operators": [operator]}
        details = _stage()
        details["enemies"] = []
        options = []
        panels = build_panels(snapshot, details, data, roster_options=options)
        self.assertEqual([row["index"] for row in options[0]["skills"]], [1, 2])
        self.assertEqual(options[0]["modules"][0]["levels"][0]["range_id"], "extended")
        self.assertEqual(panels["operators"][0]["skill"]["id"], "s")
        brief = build_briefing(snapshot, details, panels)
        brief["roster_options"] = options
        validate("cli/stage-briefing.schema.json", brief)
        summary = format_summary(brief)
        self.assertIn("2.second", summary)
        self.assertNotIn("third", summary)
        self.assertIn("延伸", summary)
