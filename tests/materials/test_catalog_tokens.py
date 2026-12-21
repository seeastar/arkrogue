from unittest import TestCase

from arkrogue.materials.catalog.store import operator_token_ids, token_entry
from arkrogue.spec.brief_panels import skill_parameters


class CatalogTokenTests(TestCase):
    def test_references_ignore_blackboard_parameter_names(self):
        raw = dict(
            displayTokenDict={"token_a": True},
            skills=[{"overrideTokenKey": "token_b"}],
            talents=[
                {
                    "candidates": [
                        {
                            "tokenKey": "token_a",
                            "blackboard": [
                                {"key": "token_cost_modify", "valueStr": "token_c"}
                            ],
                        }
                    ]
                }
            ],
        )
        self.assertEqual(operator_token_ids(raw), ["token_a", "token_b", "token_c"])

    def test_last_phase_and_missing_deployment_rules(self):
        data = dict(
            name="召唤物",
            position=1,
            isNotObtainable=True,
            phases=[
                {},
                dict(
                    rangeId="r",
                    attributesKeyFrames=[
                        {},
                        dict(level=90, data=dict(maxHp=400, cost=0, respawnTime=2)),
                    ],
                ),
            ],
        )
        entry = token_entry("token_a", data, [dict(description="部署至该干员所在位置")])
        self.assertEqual(entry["attributes"]["hp"], 400)
        self.assertEqual(entry["attributes"]["cost"], 0)
        self.assertEqual(entry["deploy_target_hint"], "干员所在格")
        self.assertIsNone(entry["consumes_deploy_limit"])
        self.assertFalse(
            token_entry("token_b", dict(notCountInDeployLimit=True), [])[
                "consumes_deploy_limit"
            ]
        )

    def test_ammo_and_manual_stop_are_independent(self):
        skill = dict(
            name="技能",
            durationType=1,
            blackboard=[dict(key="attack@trigger_time", value=6)],
        )
        self.assertEqual(skill_parameters(skill)["ammo_count"], 6)
        self.assertFalse(skill_parameters(skill)["can_manual_stop"])
        self.assertTrue(
            skill_parameters(
                {**skill, "durationType": 0, "description": "可随时主动关闭"}
            )["can_manual_stop"]
        )
