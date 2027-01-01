"""Legacy development rules for the grade-zero verification pilot."""

import unittest

from arkrogue.materials.catalog.topics.grade_zero import extensions
from arkrogue.spec.battle_configuration import ConfigurationError
from arkrogue.spec.topics.grade_zero.effects import development_effects


def node(key, kind, amount, parents=()):
    return dict(
        buffId=key,
        frontNodeId=list(parents),
        buffDisplayInfo=[dict(displayType=kind, displayNum=amount)],
    )


class LegacyDevelopmentTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {
            "attack": node("attack", "display_bat_attack", 1),
            "gold": node("gold", "display_gold", 1),
            "second": node("second", "display_bat_attack", 2, ["attack", "gold"]),
            "limit": node("limit", "display_bat_char_limit", 1, ["second"]),
            "shield": node("shield", "display_temp_hp", 1),
        }
        self.raw = {
            "details": {"rogue_1": {"detailConst": {"needAllFrontNode": True}}},
            "customizeData": {"rl01": {"developments": self.nodes}},
        }
        self.tree = extensions(self.raw, "rogue_1")["exploration"]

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
            extensions(self.raw, "rogue_1")

    def test_unmapped_battle_effect_is_not_silently_ignored(self):
        self.nodes["other"] = node("other", "display_bat_other", 1)
        with self.assertRaisesRegex(ConfigurationError, "display_bat_other"):
            development_effects(self.tree, ["other"])

    def test_grade_zero_extension_registration_is_scoped(self):
        from arkrogue.spec.topics.extensions import activate_extension
        from arkrogue.spec.topics.registry import list_topics

        original = list_topics()
        for number in range(1, 4):
            with self.subTest(number=number):
                with activate_extension(f"rogue_{number}") as topic:
                    self.assertIn(topic, list_topics())
                    self.assertEqual(topic.DEFAULT_STAGE_ID, f"ro{number}_n_1_1")
                    self.assertEqual(topic.describe()["id"], f"rogue_{number}")
                self.assertEqual(list_topics(), original)

    def test_sarkaz_uses_nested_nodes_and_accepts_one_predecessor(self):
        from arkrogue.materials.catalog.topics.grade_zero import (
            extensions as grade_zero_extensions,
        )

        data = {
            "details": {"rogue_4": {"detailConst": {"needAllFrontNode": False}}},
            "customizeData": {
                "rl04": {"commonDevelopment": {"developments": self.nodes}}
            },
        }
        tree = grade_zero_extensions(data, "rogue_4")["exploration"]
        effects = development_effects(tree, ["attack", "second"], source="rl04")
        self.assertEqual(effects["outer_buffs"][0]["blackboard"][0]["value"], 0.03)
        self.assertEqual(
            effects["provenance"][0]["source"],
            "roguelike_topic_table.customizeData.rl04.commonDevelopment.developments",
        )
        with self.assertRaises(ConfigurationError):
            development_effects(tree, ["second"], source="rl04")

    def test_undocumented_nodes_are_reported_without_inventing_bonuses(self):
        self.nodes["attack"]["buffDisplayInfo"] = None
        effects = development_effects(self.tree, ["attack"], source="rl02")
        self.assertEqual(effects["outer_buffs"], [])
        self.assertEqual(
            effects["provenance"][0]["parameters"]["unresolved"], ["attack"]
        )


class GradeZeroItemTests(unittest.TestCase):
    def setUp(self):
        from arkrogue.materials.catalog.stage_selection import select_stages
        from arkrogue.spec.topics.extensions import activate_extension
        from tests.cli.test_spec_adapter import fixture_spec, rules_catalog

        topic = self.enterContext(activate_extension("rogue_2"))
        self.catalog = rules_catalog()
        data = self.catalog.data
        data["topic_id"] = topic.ID
        stage = data["stages"].pop("fixture_stage")
        stage["id"] = topic.DEFAULT_STAGE_ID
        data["stages"][stage["id"]] = stage
        data["stage_selection"] = select_stages(topic.ID, data["stages"])
        data["theme_inputs"]["init"] = [
            dict(
                modeId=2,
                modeGrade=0,
                initialHp=4,
                initialMaxHp=4,
                initialShield=0,
                initialGold=6,
                initialPopulation=6,
            )
        ]
        data["extensions"]["exploration"] = {
            "developments": {"limit": node("limit", "display_bat_char_limit", 1)},
            "need_all_front": True,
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
            topic_id=topic.ID,
            squad="测试分队",
            relics=["测试随机藏品"],
            topic={"developments": ["limit"]},
            entry={
                "random_targets": [
                    {"relic_id": "测试随机藏品", "operators": ["测试干员"]}
                ],
                "char_buffs": [{"id": "测试来源", "operators": ["测试干员"]}],
            },
        )

    def test_original_items_and_growth_remain_separate(self):
        from arkrogue.spec.compiler import compile_spec

        battle, _ = compile_spec(self.spec, self.catalog)
        rogue = battle["roguelike"]
        self.assertEqual(rogue["squad"]["relic_id"], "crew")
        self.assertEqual(rogue["squad"]["features"][0]["blackboard"][0]["value"], 2)
        buffs = rogue["generated_effects"]["outer_buffs"]
        self.assertEqual(len(buffs), 1)
        self.assertEqual(buffs[0]["blackboard"][0]["value"], 1)
        target = rogue["entry"]["random_targets"][0]
        self.assertEqual(rogue["relics"][target["relic_index"]]["id"], "random")
        self.assertEqual(target["operators"], [battle["operators"][0]["id"]])
        self.assertEqual(rogue["entry"]["char_buffs"][0]["id"], "buff")

    def test_invalid_mapping_and_unowned_target_are_rejected(self):
        from arkrogue.spec.compiler import inspect_spec

        result = inspect_spec({**self.spec, "relics": []}, self.catalog)
        self.assertFalse(result["valid"])
        self.assertEqual(
            result["errors"][0]["path"], "/entry/random_targets/0/relic_id"
        )
        self.catalog.data["squads"]["crew"]["band_ref"] = {"itemId": "different"}
        result = inspect_spec(self.spec, self.catalog)
        self.assertFalse(result["valid"])
        self.assertEqual(result["errors"][0]["path"], "/squad")

    def test_spawn_selections_from_other_stages_are_rejected(self):
        from arkrogue.spec.compiler import inspect_spec

        for key, selection in (
            ("random_spawns", {"selections": {"slot": "choice"}}),
            ("special_enemies", {"events": ["0:0:1"]}),
        ):
            with self.subTest(key=key):
                spec = {**self.spec, key: {"stage_id": "wrong", **selection}}
                result = inspect_spec(spec, self.catalog)
                self.assertFalse(result["valid"])
                self.assertIn("其他地图", result["errors"][0]["message"])

    def test_spawn_actions_come_from_selected_map_variant(self):
        from arkrogue.spec.compiler import compile_spec

        stage_id = "ro2_n_1_1"
        self.catalog.data["stages"][stage_id]["levelReplaceIds"] = ["fixture/alternate"]
        maps = {
            stage_id + "@1": {
                "events": [{"id": "1:0:0", "special": True}],
                "random_spawn_groups": [
                    {
                        "id": "0:0:g1",
                        "options": [
                            {"id": "a", "action_ids": ["0:0:0"]},
                            {"id": "b", "action_ids": ["0:0:1"]},
                        ],
                    }
                ],
            }
        }
        self.spec.update(
            topic={"variant": 1},
            special_enemies={"stage_id": stage_id, "events": ["1:0:0"]},
            random_spawns={"stage_id": stage_id, "selections": {"0:0:g1": "b"}},
        )
        battle, _ = compile_spec(
            self.spec, self.catalog, stage_details=maps.__getitem__
        )
        self.assertEqual(battle["stage"]["level_id"], "fixture/alternate")
        actions = battle["roguelike"]["entry"]["random_spawns"]
        self.assertEqual(actions["enable_actions"], ["0:0:1", "1:0:0"])
        self.assertEqual(actions["disable_actions"], ["0:0:0"])
