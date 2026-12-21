"""Check reconstructed input units, scope and versioned provenance."""

import copy
import unittest

from arkrogue.materials.catalog.battle_details import BattleDetails
from arkrogue.materials.catalog.data import Catalog
from arkrogue.spec.battle_configuration import (
    ConfigurationError,
    default_configuration,
    freeze_configuration,
)


def context(**changes):
    result = {
        "difficulty_id": "2:8",
        "floor": 4,
        "zone_id": "zone_4",
        "zone_index": None,
        "normal_zone_visits": 2,
        "main_weather_id": None,
        "sub_weather_id": None,
        "in_weather": False,
        "is_weather_source": False,
        "variations": [],
        "developments": [],
    }
    result.update(changes)
    return result


def values(record):
    return {
        row["key"]: row["valueStr"] if row["valueStr"] is not None else row["value"]
        for row in record["blackboard"]
    }


class DifficultyInputTests(unittest.TestCase):
    def rows(self, grade, visits=0):
        from arkrogue.spec.topics.rogue_6.effects import compile_background

        difficulty_id = f"2:{grade}"
        data = {
            "difficulties": {
                difficulty_id: {"definition": {"modeDifficulty": 2, "grade": grade}}
            },
            "common_development": {"developments": {}},
        }
        generated, issues = compile_background(
            context(difficulty_id=difficulty_id, normal_zone_visits=visits),
            {"extensions": {"exploration": data}},
            {"entry": {}, "squad": None, "gold": 0},
        )
        self.assertEqual(issues, [])
        self.assertEqual(generated["runes"], [])
        return [values(r) for r in generated["outer_buffs"]]

    def test_damage_reduction_only_covers_three_types_on_bosses(self):
        for grade in (10, 11, 16):
            rows = [r for r in self.rows(grade) if "damage_scale" in r]
            keys = [
                "enemy_damage_scale[phy]",
                "enemy_damage_scale[mag]",
                "enemy_damage_scale[pure]",
            ]
            self.assertEqual([r["key"] for r in rows], keys if grade >= 11 else [])
            for row in rows:
                self.assertEqual(row["selector.enemy_level_type"], "BOSS")
                self.assertEqual(row["damage_scale"], 0.8)

    def test_special_targets_at_each_grade_boundary(self):
        for grade in range(12, 17):
            with self.subTest(grade=grade):
                rows = self.rows(grade)
                for threshold, key, enemy, field, amount in [
                    (13, "enemy_def_down", "enemy_2150_shchmr", "def", 1.5),
                    (
                        13,
                        "rogue_6_level_13",
                        "enemy_2150_shchmr",
                        "ep_damage_ratio",
                        0.1,
                    ),
                    (14, "value_damage", "enemy_2148_shorbb", "value", 100),
                    (14, "enemy_max_hp_down", "enemy_2148_shorbb", "max_hp", 2),
                    (15, "enemy_max_hp_down", "enemy_2137_shsdgo", "max_hp", 1.5),
                    (15, "rogue_6_level_15", "enemy_2137_shsdgo", "hp_ratio", 0.01),
                ]:
                    self.assertEqual(
                        [
                            r[field]
                            for r in rows
                            if r.get("key") == key and r.get("selector.enemy") == enemy
                        ],
                        [amount] if grade >= threshold else [],
                    )
                self.assertEqual(
                    [
                        r["selector.enemy"]
                        for r in rows
                        if r.get("key") == "rogue_6_level_11"
                    ],
                    ["enemy_2137_shsdgo"] if grade >= 14 else [],
                )

    def test_zone_visits_and_fixed_trap_use_separate_scopes(self):
        self.assertEqual(self.rows(4), [])
        for visits in (0, 2, 6):
            rows = self.rows(8, visits)
            traps = [r for r in rows if r.get("selector.profession") == "trap"]
            for r in traps:
                self.assertEqual(r["selector.side"], "ALL")
                self.assertEqual(r["selector.enemy"], r["selector.char"])
            self.assertIn("trap_480_roadblockxb", traps[0]["selector.char"])
            self.assertTrue(
                all("trap_480_roadblockxb" not in r["selector.char"] for r in traps[1:])
            )
            fixed = [r for r in traps if r["selector.char"] == "trap_324_shmbmb"]
            self.assertEqual(
                [r.get("atk", r.get("max_hp")) for r in fixed], [1.28, 1.28]
            )
            self.assertEqual(len(traps), 3 + visits * 2)
            enemies = [r for r in rows if "selector.enemy_exclude" in r]
            self.assertEqual(len(enemies), 1 + visits * 2)
            for r in enemies:
                excluded = r["selector.enemy_exclude"].split("|")
                self.assertEqual("enemy_2121_dyspl2" in excluded, "max_hp" in r)
                self.assertEqual(
                    "enemy_10062_cjblon" in excluded, r.get("max_hp") != 1.3
                )


class BackgroundRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.catalog = Catalog.load(topic_id="rogue_6")
        except FileNotFoundError as error:
            raise unittest.SkipTest("需要本地客户端生成的目录") from error
        cls.details = BattleDetails(cls.catalog)

    @classmethod
    def tearDownClass(cls):
        cls.details.close()

    def setUp(self):
        self.configuration = default_configuration(self.catalog)
        self.configuration["roguelike"]["topic_options"]["exploration"] = context()

    def test_resource_candidates_include_supported_background_consumers_without_a_battle(
        self,
    ):
        from arkrogue.spec.topics.rogue_6.effects import resource_candidates, RULE_SET

        candidates = resource_candidates(self.catalog.data)
        records = [record for row in candidates.values() for record in row["records"]]
        self.assertTrue(all(row["source"] == RULE_SET for row in candidates.values()))
        self.assertTrue(
            any(
                record["key"] == "misc_add_env_system"
                and values(record).get("key") == "env_047_rogue6_storm"
                for record in records
            )
        )
        self.assertTrue(
            any(
                record["key"] == "char_ability_new"
                and values(record).get("key") == "rogue_6_wooden_weather_4"
                for record in records
            )
        )
        self.assertTrue(
            all(
                "operators" not in row and "stage" not in row
                for row in candidates.values()
            )
        )

    def effects(self, *, with_details=True):
        frozen = freeze_configuration(
            self.configuration,
            self.catalog,
            stage_details=self.details.stage if with_details else None,
        )
        return frozen["roguelike"]["generated_effects"]

    def test_manual_wind_is_passed_as_original_direction_name(self):
        self.configuration["roguelike"]["topic_options"]["exploration"] = context(
            main_weather_id="rogue_6_weather_2_b",
            in_weather=True,
        )
        self.configuration["roguelike"]["topic_options"]["wind_direction"] = "LEFT"
        record = next(
            r
            for r in self.effects()["outer_buffs"]
            if r["key"] == "misc_add_env_system"
        )
        self.assertEqual(values(record)["direction"], "LEFT")
        self.assertEqual(values(record)["level"], 1)
        self.assertEqual(values(record)["atk"], -0.35)
        self.configuration["roguelike"]["topic_options"]["wind_direction"] = "invalid"
        with self.assertRaisesRegex(ConfigurationError, "风向"):
            self.effects()

    def test_grade_region_and_level_filters_are_distinct(self):
        before = copy.deepcopy(self.configuration)
        effects = self.effects()
        rows = [values(row) for row in effects["outer_buffs"]]
        normal = [r for r in rows if r.get("selector.profession") != "trap"]
        self.assertEqual([r["atk"] for r in normal if "atk" in r], [1.15, 1.05, 1.05])
        self.assertEqual(
            [r["max_hp"] for r in normal if "max_hp" in r], [1.3, 1.05, 1.05]
        )
        self.assertEqual(normal[1]["selector.enemy_level_type"], "ELITE|BOSS")
        self.assertEqual(effects["runes"], [])
        self.assertEqual(self.configuration, before)
        self.assertEqual(effects["rule_set"], "rl06-2026-12-16-v6")
        self.assertEqual(effects["provenance"][0]["origin"], "prts_reconstruction")
        self.assertEqual(effects["source_mode"], "reconstructed")
        self.assertEqual(
            effects["provenance"][0]["parameters"],
            {"grade": 8, "normal_zone_visits": 2},
        )

    def test_lower_grade_reductions_do_not_accumulate(self):
        for grade, atk, hp in [
            (0, 0.7, 0.6),
            (1, 0.8, 0.8),
            (2, 0.85, 0.85),
            (3, 0.9, 0.9),
        ]:
            with self.subTest(grade=grade):
                self.configuration["roguelike"]["topic_options"]["exploration"] = (
                    context(difficulty_id=f"2:{grade}", normal_zone_visits=None)
                )
                rows = [values(row) for row in self.effects()["outer_buffs"]]
                self.assertEqual([r["atk"] for r in rows if "atk" in r], [atk, atk])
                self.assertEqual([r["max_hp"] for r in rows if "max_hp" in r], [hp, hp])
                self.assertEqual(rows[-1]["selector.profession"], "trap")

    def test_region_history_is_required_and_float32_overflow_is_rejected(self):
        selected = self.configuration["roguelike"]["topic_options"]["exploration"]
        selected["normal_zone_visits"] = None
        with self.assertRaisesRegex(ConfigurationError, "normal_zone_visits"):
            self.effects()
        selected["normal_zone_visits"] = 20000
        with self.assertRaisesRegex(ConfigurationError, "Single输入范围"):
            self.effects()

    def test_recovery_efficiency_uses_inverse_time_interval(self):
        selected = self.configuration["roguelike"]["topic_options"]["exploration"]
        selected.update(
            main_weather_id="rogue_6_weather_7_a", in_weather=True, difficulty_id="2:3"
        )
        rune = self.effects()["outer_buffs"][-1]
        self.assertEqual(rune["key"], "level_cost_increase_time_mul")
        self.assertEqual(values(rune), {"scale": 1.25})
        selected["in_weather"] = False
        self.assertFalse(
            any(
                row["key"] == "level_cost_increase_time_mul"
                for row in self.effects()["outer_buffs"]
            )
        )

    def test_development_totals_and_settled_entry_resources(self):
        rogue = self.configuration["roguelike"]
        before = {k: rogue[k] for k in ("hp", "max_hp", "gold", "shield")}
        # 第一组的两个分支及其共同前置；同类属性只生成一条汇总。
        rogue["topic_options"]["exploration"]["developments"] = [
            f"rogue_6_outbuff_{i}" for i in range(1, 7)
        ]
        growth = [
            row
            for row in self.effects()["outer_buffs"]
            if row["key"] == "char_attribute_mul"
        ]
        self.assertEqual(len(growth), 1)
        self.assertEqual(values(growth[0]), {"atk": 0.02, "def": 0.02, "max_hp": 0.05})
        frozen = freeze_configuration(self.configuration, self.catalog)["roguelike"]
        self.assertEqual({k: frozen[k] for k in before}, before)
        rogue["topic_options"]["exploration"]["developments"] = ["rogue_6_outbuff_4"]
        with self.assertRaisesRegex(ConfigurationError, "前置节点"):
            self.effects()

    def test_skill_cost_and_gold_variation_use_original_input_units(self):
        rogue = self.configuration["roguelike"]
        rogue["topic_options"]["exploration"].update(
            zone_id=None, region_kind="portal", variations=["variation_2"]
        )
        rogue["gold"] = 150
        effects = self.effects()
        skill, movement = effects["outer_buffs"][-2:]
        self.assertEqual(values(skill), {"scale": 0.6})
        self.assertEqual(
            values(movement), {"key": "rogue_6_wooden_weather_2", "cooldown": 3}
        )
        rogue["topic_options"]["exploration"]["variations"] = ["variation_7"]
        self.assertEqual(
            values(self.effects()["outer_buffs"][-1]),
            {
                "key": "rogue_6_wooden_weather_7",
                "value": 1,
                "atk": 0.004,
                "max_hp": 0.01,
                "atk_max": 0.4,
                "max_hp_max": 1,
            },
        )

    def test_blackflow_weather_preserves_original_spawn_schedule(self):
        self.configuration["stage_id"] = "ro6_n_1_1"
        topic_options = self.configuration["roguelike"]["topic_options"]
        selected = topic_options["exploration"]
        for suffix, multiplier, chosen_group, expected_count in [
            ("a", 1.1, "shsdgo2", 1),
            ("b", 1.2, "shsdgo3", 1),
            ("c", 1.3, "shsdgo4", 2),
        ]:
            with self.subTest(suffix=suffix):
                selected.update(
                    main_weather_id=f"rogue_6_weather_1_{suffix}",
                    in_weather=True,
                    difficulty_id={"a": "2:3", "b": "2:8", "c": "2:12"}[suffix],
                )
                topic_options.pop("blackflow_group", None)
                omitted = self.effects()
                self.assertFalse(
                    any(
                        r["key"] == "level_hidden_group_enable"
                        for r in omitted["outer_buffs"]
                    )
                )
                omitted_selection = omitted["provenance"][-1]["parameters"][
                    "blackflow_selection"
                ]
                self.assertIsNone(omitted_selection["selected_group"])
                self.assertEqual(omitted_selection["selection_mode"], "unselected")

                topic_options["blackflow_group"] = chosen_group
                effects = self.effects()
                hidden = [
                    r
                    for r in effects["outer_buffs"]
                    if r["key"] == "level_hidden_group_enable"
                ]
                self.assertEqual([values(r) for r in hidden], [{"key": chosen_group}])
                self.assertEqual(
                    [values(r) for r in effects["outer_buffs"][-3:-1]],
                    [
                        {"key": "enemy_atk_down", "atk": multiplier},
                        {"key": "enemy_max_hp_down", "max_hp": multiplier},
                    ],
                )
                selection = effects["provenance"][-1]["parameters"][
                    "blackflow_selection"
                ]
                self.assertEqual(selection["selection_mode"], "manual")
                self.assertEqual(selection["selected_group"], chosen_group)
                self.assertEqual(selection["hound_count"], expected_count)
                self.assertIn(chosen_group, effects["provenance"][-1]["note"])
        with self.assertRaisesRegex(ConfigurationError, "波次与路线数据"):
            self.effects(with_details=False)
        topic_options.pop("blackflow_group", None)
        selected["in_weather"] = False
        self.assertFalse(
            any(
                r["key"] == "level_hidden_group_enable"
                for r in self.effects()["outer_buffs"]
            )
        )

    def test_blackflow_weather_does_not_add_spawn_groups_to_resident_battle(self):
        self.configuration["stage_id"] = "ro6_t_8"
        self.configuration["roguelike"]["topic_options"]["exploration"] = context(
            difficulty_id="2:4",
            main_weather_id="rogue_6_weather_1_a",
            in_weather=True,
        )
        effects = self.effects()
        self.assertFalse(
            any(
                row["key"] == "level_hidden_group_enable"
                for row in effects["outer_buffs"]
            )
        )
        self.assertEqual(
            [values(r) for r in effects["outer_buffs"]],
            [
                {"key": "enemy_atk_down", "atk": 1.1},
                {"key": "enemy_max_hp_down", "max_hp": 1.1},
            ],
        )

    def test_new_earth_uses_black_model_ability_without_targeting_changes(self):
        selected = self.configuration["roguelike"]["topic_options"]["exploration"]
        baseline = self.effects()["outer_buffs"]
        for suffix in ("a", "b", "c"):
            with self.subTest(suffix=suffix):
                selected.update(
                    main_weather_id=f"rogue_6_weather_10_{suffix}", in_weather=True
                )
                effects = self.effects()
                self.assertEqual(effects["outer_buffs"][:-1], baseline)
                self.assertEqual(effects["outer_buffs"][-1]["key"], "char_ability_new")
                self.assertEqual(
                    values(effects["outer_buffs"][-1]),
                    {"key": "rogue_3_setspinecolorbalck"},
                )
                self.assertIn("common_disturb", effects["provenance"][-1]["note"])
        selected["in_weather"] = False
        self.assertEqual(self.effects()["outer_buffs"], baseline)

    def test_special_difficulty_targets_preserve_database_identity(self):
        self.configuration["roguelike"]["topic_options"]["exploration"][
            "difficulty_id"
        ] = "2:16"
        effects = self.effects()
        self.assertEqual(effects["runes"], [])
        targeted = [
            values(r)
            for r in effects["outer_buffs"]
            if values(r).get("selector.enemy", "").startswith("enemy_")
        ]
        self.assertEqual(
            [r["selector.enemy"] for r in targeted],
            [
                "enemy_2150_shchmr",
                "enemy_2150_shchmr",
                "enemy_2137_shsdgo",
                "enemy_2148_shorbb",
                "enemy_2148_shorbb",
                "enemy_2137_shsdgo",
                "enemy_2137_shsdgo",
            ],
        )
        self.assertEqual(
            targeted[4],
            {
                "selector.enemy": "enemy_2148_shorbb",
                "talent_key": "Aura",
                "key": "value_damage",
                "value": 100,
            },
        )
        self.assertFalse(any("enemy" in r for r in targeted))
        self.assertEqual(
            [
                r["damage_scale"]
                for r in map(values, effects["outer_buffs"])
                if "damage_scale" in r
            ],
            [0.8] * 3,
        )

    def test_growth_squad_upgrade_preserves_the_selected_layer(self):
        rogue = self.configuration["roguelike"]
        rogue["squad"] = {"id": "rogue_6_band_1", "layer": 2}
        rogue["topic_options"]["exploration"]["developments"] = [
            "rogue_6_outbuff_1",
            "rogue_6_outbuff_2",
            "rogue_6_outbuff_4",
            "rogue_6_outbuff_7",
            "rogue_6_outbuff_10",
            "rogue_6_difficulty_1",
        ]
        frozen = freeze_configuration(self.configuration, self.catalog)["roguelike"]
        self.assertEqual(frozen["squad"]["id"], "rogue_6_band_2")
        self.assertEqual(frozen["squad"]["layer"], 2)
        self.assertEqual(rogue["squad"]["id"], "rogue_6_band_1")


if __name__ == "__main__":
    unittest.main()
