"""银凇主题的难度、成长和单场状态。"""

import unittest

from arkrogue.materials.catalog.box_candidates import box_candidates
from arkrogue.spec.compiler import compile_spec, inspect_spec
from arkrogue.spec.topics.rogue_3 import topic
from tests.cli.test_spec_adapter import fixture_catalog, fixture_spec

from arkrogue.materials.catalog.topics.rogue_3 import _is_catalog_stale, stage_selection
from arkrogue.spec.battle_configuration import ConfigurationError
from arkrogue.spec.topics.rogue_3.effects import (
    chaos_buffs,
    compile_effects,
    difficulty,
    growth,
    variation_buffs,
    resolve_relics,
)


def values(row):
    return {
        item["key"]: item.get("valueStr") or item["value"] for item in row["blackboard"]
    }


class SamiTests(unittest.TestCase):
    def test_stage_pairs_and_catalog_upgrade(self):
        self.assertTrue(
            _is_catalog_stale({"extensions": {"exploration": {"developments": {}}}})
        )
        stages = {
            k: dict(name="死囚之夜", levelId=k, isElite="_e_" in k)
            for k in ["ro3_n_1_1", "ro3_e_1_1"]
        }
        selection = stage_selection(stages)
        self.assertEqual(len(selection["groups"]), 1)
        self.assertEqual(selection["entries"]["ro3_e_1_1"]["difficulty"], "emergency")

    def test_grade_thresholds(self):
        self.assertEqual(difficulty(3, None), [])
        self.assertEqual(
            values(difficulty(4, None)[0])["selector.enemy_level_type"], "ELITE"
        )
        with self.assertRaises(ConfigurationError):
            difficulty(5, None)
        for grade in range(5, 16):
            keys = [r["key"] for r in difficulty(grade, 1)]
            self.assertEqual(keys.count("level_char_limit_add"), int(grade >= 9))
        with self.assertRaises(ConfigurationError):
            difficulty(15, 2147483647)

    def test_grade_fifteen_first_floor(self):
        rows = [values(r) for r in difficulty(15, 1)]
        self.assertAlmostEqual(rows[0]["atk"] * 300, 469.8)
        self.assertAlmostEqual(rows[1]["atk"] * 240, 348)
        self.assertAlmostEqual(rows[2]["max_hp"] * 5500, 7656)
        self.assertAlmostEqual(rows[3]["def"] * 60, 75)
        self.assertAlmostEqual(
            next(
                r["damage_resistance"]
                for r in rows
                if r.get("selector.enemy_level_type") == "BOSS"
            ),
            0.15,
        )
        self.assertAlmostEqual(values(difficulty(12, 4)[1])["atk"], 1.15 * 1.1**4)

    def test_development_thresholds(self):
        for i, grade in enumerate((3, 6, 9), 1):
            key = f"rogue_3_difficulty_{i}"
            ext = {
                "developments": {key: {"frontNodeId": [], "buffDisplayInfo": []}},
                "gates": {key: {"enableGrade": grade}},
            }
            self.assertFalse(growth(ext, [key], grade - 1, None))
            self.assertEqual(
                list(values(growth(ext, [key], grade, None)[0]).values()), [0.03]
            )

    def test_exploration_and_battle_effects(self):
        for i in range(1, 11):
            for suffix in ("", "_a"):
                self.assertEqual(
                    bool(chaos_buffs(f"rogue_3_chaos_{i}{suffix}")), i not in (1, 5, 8)
                )
        self.assertEqual(values(variation_buffs("variation_3")[0])["value"], -4)
        self.assertFalse(variation_buffs("variation_shop"))
        self.assertFalse(variation_buffs("variation_shelter"))

    def test_chaos_exclusion_and_exploration_only(self):
        base = "rogue_3_chaos_1"
        ext = {
            "chaos": {
                base: dict(name="去量化"),
                base + "_a": dict(name="去量深化", prevChaosId=base),
            }
        }
        options = {"exploration": {}, "chaos": [base]}
        data = dict(material_version="test")
        result = compile_effects(ext, options, data, [])
        self.assertEqual(result["provenance"][-1]["verification"], "不适用")
        self.assertFalse(result["outer_buffs"])
        options["chaos"].append(base + "_a")
        with self.assertRaisesRegex(ConfigurationError, "同源"):
            compile_effects(ext, options, data, [])

    def test_relic_group_collision(self):
        ext = {
            "difficulties": {
                "2:9": {
                    "definition": {"grade": 9},
                    "relic_choices_by_table_equivalent_grade": {"group": "new"},
                }
            },
            "relic_groups": {
                "group": {"relicData": [dict(relicId="old"), dict(relicId="new")]}
            },
        }
        data = {"relics": {"new": {"name": "升级", "features": [], "buffs": []}}}
        with self.assertRaisesRegex(ConfigurationError, "只保留"):
            resolve_relics(
                [dict(id="new", layer=1), dict(id="old", layer=1)], ext, 9, data
            )

    def test_totem_effects_filter_rewards_and_preserve_blackboard(self):
        attack = {
            "key": "char_attribute_add",
            "blackboard": [{"key": "attack_speed", "value": 50}],
        }
        reward = {"key": "totem_effect_reward", "blackboard": []}
        ext = {
            "totem_effects": {
                "node_effect_R_E1_a": [attack],
                "node_effect_R_E3_a": [reward],
            }
        }
        options = {"exploration": {}, "totem_effects": list(ext["totem_effects"])}
        result = compile_effects(ext, options, dict(material_version="test"), [])
        self.assertEqual(result["outer_buffs"], [attack])
        self.assertEqual(result["provenance"][-1]["verification"], "不适用")

    def test_emergency_stage_without_base_remains_selectable(self):
        row = dict(name="紧急作战", levelId="test", isElite=True)
        selection = stage_selection({"ro3_e_1_1": row})
        self.assertIn("ro3_e_1_1", selection["groups"])

    def test_box_health_uses_only_zone_growth(self):
        def trap_health(grade, visits):
            return [
                v
                for row in difficulty(grade, visits)
                if (v := values(row)).get("selector.profession") == "trap"
                and "max_hp" in v
            ]

        self.assertEqual(trap_health(4, 1), [])
        for grade, visits, expected in [(5, 1, 1.01), (15, 1, 1.16), (15, 2, 1.16**2)]:
            with self.subTest(grade=grade, visits=visits):
                (buff,) = trap_health(grade, visits)
                self.assertAlmostEqual(buff["max_hp"], expected)
                for field in ("selector.char", "selector.enemy"):
                    ids = buff[field].split("|")
                    self.assertIn("trap_108_smbox", ids)
                    self.assertIn("trap_109_smrbox", ids)
                    self.assertNotIn("trap_110_smbbox", ids)


class SamiCompilationTests(unittest.TestCase):
    def setUp(self):
        self.catalog = fixture_catalog()
        data = self.catalog.data
        data["topic_id"] = topic.ID
        sid = topic.DEFAULT_STAGE_ID
        stage = data["stages"].pop("fixture_stage")
        stage["id"] = sid
        data["stages"][sid] = stage
        data["stage_selection"] = stage_selection(data["stages"])
        data["operators"]["temp"] = {
            **data["operators"]["fixture_operator"],
            "base_id": "temp",
            "name": "临时干员",
        }
        data["theme_inputs"]["init"] = [
            dict(
                modeId=2,
                modeGrade=i,
                initialHp=8 if i < 2 else 4,
                initialMaxHp=8 if i < 2 else 4,
                initialGold=6,
                initialShield=0,
                initialPopulation=6,
            )
            for i in range(16)
        ]
        data["squads"]["crew"] = dict(
            id="crew", name="指挥分队", band_ref=None, buffs=[], usage=""
        )
        self.ext = dict(
            active_tools={},
            difficulties={
                f"2:{i}": dict(
                    definition=dict(grade=i, ruleDesc=f"难度{i}"),
                    relic_choices_by_table_equivalent_grade={},
                )
                for i in range(16)
            },
            developments={
                "growth": dict(
                    buffName="成长",
                    frontNodeId=[],
                    buffDisplayInfo=[
                        dict(displayType="display_bat_max_hp", displayNum=3)
                    ],
                )
            },
            gates={},
            need_all_front=False,
            relic_groups={},
            chaos={},
            variations={},
            totem_effects={
                "node_effect_R_E1_a": [
                    dict(
                        key="char_attribute_add",
                        blackboard=[dict(key="attack_speed", value=50, valueStr=None)],
                    )
                ],
                "node_effect_R_E4_b": [dict(key="battle_temp_char", blackboard=[])],
            },
        )
        data["extensions"]["exploration"] = self.ext
        self.spec = dict(fixture_spec(), topic_id=topic.ID, stage=sid)

    def test_catalog_and_descriptor_match_the_compiled_grade(self):
        desc = topic.describe()
        self.assertTrue(desc["ui"]["supports_box_layout"])
        fields = {row["path"]: row["source"] for row in desc["fields"]}
        self.assertEqual(fields["/topic/totem_effects"], "exploration.totem_effects")
        rows = topic.catalog_rows("exploration", self.catalog)
        self.assertEqual([row["grade"] for row in rows["grades"]], list(range(16)))
        spec = dict(
            self.spec,
            squad="指挥分队",
            topic={
                "exploration": {"grade": 9, "normal_zone_visits": 3},
                "totem_effects": ["node_effect_R_E1_a"],
            },
        )
        battle, summary = compile_spec(spec, self.catalog)
        rogue = battle["roguelike"]
        self.assertEqual(rogue["hp"], rows["grades"][9]["entry"]["hp"])
        self.assertEqual(rogue["squad"]["relic_id"], "crew")
        label = next(
            r["name"] for r in rows["totem_effects"] if r["id"] == "node_effect_R_E1_a"
        )
        self.assertEqual(label, "攻击速度 +50")
        self.assertIn(label, [r["name"] for r in summary["effects"]])

    def test_legacy_developments_are_applied_once(self):
        legacy = {"developments": ["growth"]}
        current = {"exploration": {"grade": 0, **legacy}}
        battle, _ = compile_spec(dict(self.spec, topic=legacy), self.catalog)
        modern, _ = compile_spec(dict(self.spec, topic=current), self.catalog)
        self.assertEqual(battle["roguelike"], modern["roguelike"])
        self.assertEqual(
            values(battle["roguelike"]["generated_effects"]["outer_buffs"][0]),
            {"max_hp": 0.03},
        )
        report = inspect_spec(
            dict(self.spec, topic={**legacy, **current}), self.catalog
        )
        self.assertEqual(report["errors"][0]["path"], "/topic/developments")

    def test_temporary_operator_requires_matching_totem_in_both_directions(self):
        selection = {
            "temporary_operators": ["临时干员"],
            "totem_effects": ["node_effect_R_E4_b"],
        }
        for field in selection:
            with self.subTest(field=field):
                spec = dict(self.spec, topic={field: selection[field]})
                report = inspect_spec(spec, self.catalog)
                self.assertEqual(
                    report["errors"][0]["path"], "/topic/temporary_operators"
                )
        battle, _ = compile_spec(dict(self.spec, topic=selection), self.catalog)
        self.assertEqual(len(battle["operators"]), 1)
        (temp,) = battle["roguelike"]["topic_entry"]["temporary_operators"]
        self.assertEqual(temp["base_id"], "temp")
        self.assertEqual(temp["player_instance_id"], 2)

    def test_hints_follow_the_selected_map_and_selectable_events(self):
        self.catalog.data["relics"]["rogue_3_relic_boss_2b"] = {
            "name": "路网",
            "usage": "战斗出现额外敌人",
        }
        details = {
            "enemies": [{"hidden_groups": ["bossrelic"]}],
            "events": [
                dict(id="a", special=True),
                dict(id="b", special=True, special_selectable=False),
                dict(id="c", special=False),
            ],
        }
        hints = topic.stage_hints(self.catalog.data, {}, details)
        self.assertEqual(hints["special_enemy_event_count"], 1)
        self.assertEqual(hints["ending_relic_hints"]["optional"][0]["name"], "路网")
        details["enemies"] = []
        self.assertNotIn(
            "ending_relic_hints", topic.stage_hints(self.catalog.data, {}, details)
        )
        self.assertEqual(
            topic.stage_hints(self.catalog.data, {}, None)["box_candidate_count"], 0
        )

    def test_boxes_exclude_random_devices_and_enforce_original_group(self):
        kinds = ["trap_108_smbox", "trap_109_smrbox", "trap_110_smbbox"]
        tokens = [
            dict(
                alias=k + "#1",
                hidden=True,
                inst=dict(characterKey=k, phase=0),
                position=dict(row=1, col=i),
                skillIndex=0,
                mainSkillLvl=1,
            )
            for i, k in enumerate(kinds)
        ]
        actions = [
            dict(key=t["alias"], actionType=6, randomSpawnGroupKey="g1") for t in tokens
        ]
        geometry = {"predefines": {"tokenInsts": tokens}}
        waves = [{"fragments": [{"actions": actions}]}]
        candidates = box_candidates(geometry, waves, {}, hard=False)
        details = dict(
            geometry=geometry,
            waves=waves,
            box_candidates=candidates,
            enemies=[],
            events=[],
        )
        summary = topic.stage_summary(details)
        self.assertEqual(summary["random_spawn_groups"], [])
        self.assertEqual(
            [row["type_name"] for row in summary["box_candidates"]],
            ["宝箱", "尖刺宝箱", "巨壳藤蔓"],
        )
        self.assertEqual(
            topic.stage_hints(self.catalog.data, {}, details)["box_candidate_count"], 3
        )
        boxes = [dict(type=k, row=1, col=i) for i, k in enumerate(kinds)]
        for box in boxes:
            spec = dict(
                self.spec, box_layout=dict(stage_id=self.spec["stage"], boxes=[box])
            )
            battle, _ = compile_spec(
                spec, self.catalog, stage_details=lambda _: details
            )
            (selected,) = battle["roguelike"]["entry"]["box_layout"]["boxes"]
            self.assertEqual(selected["source_alias"], box["type"] + "#1")
        spec = dict(
            self.spec, box_layout=dict(stage_id=self.spec["stage"], boxes=boxes[:2])
        )
        with self.assertRaisesRegex(ConfigurationError, "互斥"):
            compile_spec(spec, self.catalog, stage_details=lambda _: details)
