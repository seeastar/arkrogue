"""Sui rules under a synthetic local catalog."""

from pathlib import Path
import unittest
from types import SimpleNamespace

from jsonschema import Draft202012Validator
from arkrogue.assets.planning.planner import Planner
from arkrogue.materials.catalog.battle_details import BattleDetails
from arkrogue.materials.catalog.topics.rogue_5 import stage_selection
from arkrogue.materials.formats.index_reader import Materials
from arkrogue.spec.battle_configuration import ConfigurationError
from arkrogue.spec.compiler import resolve_stage
from arkrogue.spec.stage_selection import resolve_stage_selection
from arkrogue.spec.topics.effects import enemy_blackboard
from arkrogue.spec.topics.rogue_5.effects import compile_effects, extra_effects
from arkrogue.spec.topics.rogue_5.schema import SCHEMA
from arkrogue.spec.topics.rogue_5.topic import (
    DLC2_GRADE_18_STAGES,
    select_level_variant,
)
from arkrogue.spec.topics.rogue_5.wrath import WRATH_1_PROFESSIONS


def values(record):
    return {
        pair["key"]: pair["valueStr"]
        if pair.get("valueStr") is not None
        else pair["value"]
        for pair in record["blackboard"]
    }


def synthetic_wrath():
    rows = {
        "rogue_5_wrath_1_a": dict(
            id="rogue_5_wrath_1_a",
            group="rogue_5_wrath_1",
            level=1,
            isPacified=False,
            name="戌绘",
            levelName="朦胧",
            functionDesc="随机职业",
        ),
        "rogue_5_wrath_1_b": dict(
            id="rogue_5_wrath_1_b",
            group="rogue_5_wrath_1",
            level=2,
            isPacified=False,
            name="戌绘",
            levelName="真切",
            functionDesc="随机职业",
        ),
        "rogue_5_wrath_1_c": dict(
            id="rogue_5_wrath_1_c",
            group="rogue_5_wrath_1",
            level=3,
            isPacified=False,
            name="戌绘",
            levelName="入髓",
            functionDesc="随机职业",
        ),
        "rogue_5_wrath_1_d": dict(
            id="rogue_5_wrath_1_d",
            group="rogue_5_wrath_1",
            level=0,
            isPacified=True,
            name="戌绘",
            levelName="平息",
            functionDesc="平息",
        ),
    }
    for key in WRATH_1_PROFESSIONS:
        level = {"a": 1, "b": 2, "c": 3}[key.split("_")[4]]
        rows[key] = dict(
            id=key,
            group="rogue_5_wrath_1",
            level=level,
            isPacified=False,
            name="戌绘",
            levelName=f"L{level}",
            functionDesc=key,
        )
    for grp in range(2, 13):
        for suffix, level, pacified in (
            ("a", 1, False),
            ("b", 2, False),
            ("c", 3, False),
            ("d", 0, True),
        ):
            key = f"rogue_5_wrath_{grp}_{suffix}"
            rows[key] = dict(
                id=key,
                group=f"rogue_5_wrath_{grp}",
                level=level,
                isPacified=pacified,
                name=f"岁时{grp}",
                levelName="平息" if pacified else f"L{level}",
                functionDesc=key,
            )
    return rows


def compile_case(grade, visits=3, **options):
    settings = {
        "exploration": {"grade": grade, "normal_zone_visits": visits},
        **options,
    }
    ext = {
        "common_development": {
            "developments": {
                "rogue_5_outbuff_57": {
                    "frontNodeId": [],
                    "buffDisplayInfo": [],
                }
            },
            "developmentsDifficultyNodeInfos": {},
        },
        "need_all_front": False,
        "wrath": synthetic_wrath(),
        "zones": {},
        "copper": {},
        "extra_definitions": {},
    }
    return compile_effects(
        ext, settings, [], None, {"material_version": "fixture"}, [], "ro5_n_1_1"
    )


class SuiTests(unittest.TestCase):
    def test_region_is_stacked_per_visit_and_separate_from_elite_and_limit(self):
        effects, meta, _ = compile_case(9, visits=3)
        self.assertEqual(meta, {})
        self.assertEqual(effects["runes"], [])
        buffs = effects["outer_buffs"]
        zone_hp = [
            values(r)
            for r in buffs
            if r["key"] == "global_buff_normal"
            and values(r)["key"] == "enemy_max_hp_down"
            and values(r).get("max_hp") == 1.06
            and "selector.enemy_exclude" in values(r)
        ]
        self.assertEqual(len(zone_hp), 3)
        elite_def = [
            values(r)
            for r in buffs
            if r["key"] == "global_buff_normal"
            and values(r)["key"] == "enemy_def_down"
            and values(r).get("selector.enemy_level_type") == "ELITE|BOSS"
        ]
        self.assertEqual(len(elite_def), 1)
        self.assertEqual(elite_def[0]["def"], 1.2)
        self.assertEqual(
            [values(r)["value"] for r in buffs if r["key"] == "level_char_limit_add"],
            [-1],
        )
        with self.assertRaises(ConfigurationError):
            compile_case(4, None)

    def test_damage_resistance_uses_original_inf_buff(self):
        for grade in range(19):
            effects, _, _ = compile_case(grade)
            modifiers = [
                values(r)
                for r in effects["outer_buffs"]
                if r["key"] == "global_buff_normal"
                and values(r).get("key") == "enemy_damage_resistance[inf]"
            ]
            self.assertEqual(len(modifiers), 3 if grade >= 5 else 0)
            if modifiers:
                boss = next(
                    m for m in modifiers if m.get("selector.enemy_level_type") == "BOSS"
                )
                normal_elite = next(
                    m
                    for m in modifiers
                    if m.get("selector.enemy_level_type") == "NORMAL|ELITE"
                )
                self.assertEqual(normal_elite["damage_resistance"], 0.1)
                self.assertEqual(boss["damage_resistance"], 0.2 if grade >= 14 else 0.1)

    def test_sky_uses_sp_zone_buff_below_seven(self):
        for grade in (6, 7):
            special, meta, _ = compile_case(grade, sky={"sp_zone_node_type": "SKY"})
            self.assertEqual(meta["zone_type"], "SP")
            sp_buffs = [
                values(r)
                for r in special["outer_buffs"]
                if r["key"] == "global_buff_normal"
                and values(r).get("key") == "rogue_5_enemy_sp_zone_attri_up"
            ]
            trap_hp = [
                values(r)
                for r in special["outer_buffs"]
                if r["key"] == "global_buff_normal"
                and values(r).get("key") == "enemy_max_hp_down"
                and values(r).get("selector.profession") == "trap"
                and values(r).get("max_hp") == 0.5
            ]
            self.assertEqual(len(sp_buffs), 1 if grade < 7 else 0)
            self.assertEqual(len(trap_hp), 1 if grade < 7 else 0)

    def test_high_grade_mechanisms_have_no_unimplemented_gaps(self):
        effects, _, _ = compile_case(18, visits=1)
        self.assertFalse(
            any(row["verification"] == "未接入" for row in effects["provenance"])
        )
        buffs = effects["outer_buffs"]
        keys = {(r["key"], values(r).get("key")) for r in buffs}
        self.assertIn(("enemy_talent_blackboard_assign", "atk"), keys)
        self.assertIn(("enemy_skill_blackboard_assign", "hp_ratio"), keys)
        self.assertIn(("enemy_skill_blackboard_assign", "respawn_time"), keys)
        self.assertIn(("enemy_talent_blackboard_assign", "range_radius"), keys)
        self.assertIn(("enemy_talent_blackboard_assign", "is_hard_level"), keys)
        self.assertIn(("enemy_talent_blackboard_assign", "ep_damage_ratio"), keys)
        self.assertIn(("enemy_skill_blackboard_assign", "branch_id"), keys)
        self.assertIn(("enemy_skill_blackboard_assign", "cnt"), keys)
        self.assertIn(("level_hidden_group_enable", "extra_enemy"), keys)
        self.assertIn(("enemy_talent_blackboard_assign", "prob"), keys)

    def test_all_56_concrete_wrath_states_compile(self):
        wrath = synthetic_wrath()
        concrete = [
            key
            for key in wrath
            if not any(other.startswith(key + "_") for other in wrath)
        ]
        self.assertEqual(len(concrete), 56)
        for key in concrete:
            effects, _, _ = compile_case(9, visits=1, wrath=[key])
            self.assertFalse(
                any(row["verification"] == "未接入" for row in effects["provenance"]),
                msg=key,
            )
        # Verify corrected parameter names for wrath 9, 10, 12.
        w9 = compile_case(9, visits=1, wrath=["rogue_5_wrath_9_c"])[0]["outer_buffs"][
            -1
        ]
        self.assertEqual(values(w9)["stun"], 1.0)
        self.assertNotIn("duration", values(w9))
        w10 = compile_case(9, visits=1, wrath=["rogue_5_wrath_10_a"])[0]["outer_buffs"][
            -1
        ]
        self.assertEqual(values(w10)["sleep"], 5.0)
        self.assertNotIn("duration", values(w10))
        w12 = compile_case(9, visits=1, wrath=["rogue_5_wrath_12_b"])[0]["outer_buffs"][
            -1
        ]
        self.assertEqual(values(w12)["sp_value"], 1.0)
        self.assertEqual(values(w12)["interval"], 3.0)
        # Parent unresolved wrath_1 states must still be rejected.
        with self.assertRaises(ConfigurationError):
            compile_case(9, visits=1, wrath=["rogue_5_wrath_1_a"])

    def test_development_outbuff_57_adds_periodic_damage(self):
        effects, _, _ = compile_case(
            9,
            visits=1,
            exploration={
                "grade": 9,
                "normal_zone_visits": 1,
                "developments": ["rogue_5_outbuff_57"],
            },
        )
        self.assertFalse(
            any(row["verification"] == "未接入" for row in effects["provenance"])
        )
        matches = [
            values(r)
            for r in effects["outer_buffs"]
            if r["key"] == "global_buff_normal"
            and values(r).get("key") == "periodic_damage[enemy]"
            and values(r).get("selector.enemy") == "enemy_2101_dyspll"
        ]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["damage"], 1.0)

    def test_copper_allows_shared_gild_across_instances_while_manual_rejects_dup(self):
        ext = {
            "copper": {
                "B_02_b": {"buffItemIdList": ["effect_a", "gild_1"]},
                "B_03_b": {"buffItemIdList": ["effect_b", "gild_1"]},
            },
            "extra_definitions": {"effect_a": {}, "effect_b": {}, "gild_1": {}},
        }
        options = {
            "copper": {
                "active_effects": [
                    {"id": "B_02_b", "layer": 2},
                    {"id": "B_03_b", "layer": 1},
                ]
            }
        }
        self.assertEqual(
            extra_effects(ext, options),
            [
                {"id": "effect_a", "layer": 2},
                {"id": "gild_1", "layer": 2},
                {"id": "effect_b", "layer": 1},
                {"id": "gild_1", "layer": 1},
            ],
        )
        with self.assertRaises(ConfigurationError):
            extra_effects(ext, {**options, "extra_buffs": [{"id": "gild_1"}]})
        with self.assertRaises(ConfigurationError):
            extra_effects(
                ext, {"extra_buffs": [{"id": "effect_a"}, {"id": "effect_a"}]}
            )
        validator = Draft202012Validator(SCHEMA)
        self.assertTrue(validator.is_valid(options))
        self.assertFalse(
            validator.is_valid({"extra_buffs": [{"id": "effect_a", "layer": 0}]})
        )
        self.assertFalse(validator.is_valid({"exploration": {"grade": 19}}))

    def test_auto_level_variant_selection_and_explicit_override(self):
        self.assertEqual(len(DLC2_GRADE_18_STAGES), 38)
        two_variants = [
            "Obt/Roguelike/RO5/level_rogue5_4-1",
            "Obt/Roguelike/RO5/DLC1/level_rogue5_4-1_dlc1",
            "Obt/Roguelike/RO5/DLC2/level_rogue5_4-1_dlc2",
        ]
        boss_variants = [
            "Obt/Roguelike/RO5/level_rogue5_b-7",
            "Obt/Roguelike/RO5/DLC2/level_rogue5_b-7_dlc2",
        ]
        self.assertEqual(
            select_level_variant("ro5_b_7", 15, boss_variants, None), (0, False)
        )
        self.assertEqual(
            select_level_variant("ro5_b_7", 16, boss_variants, None), (1, True)
        )
        self.assertEqual(
            select_level_variant("ro5_b_7", 16, boss_variants, 0), (0, False)
        )
        self.assertEqual(
            select_level_variant("ro5_n_4_1", 17, two_variants, None), (0, False)
        )
        self.assertEqual(
            select_level_variant("ro5_n_4_1", 18, two_variants, None), (2, True)
        )
        self.assertEqual(
            select_level_variant("ro5_n_4_1", 18, two_variants, 1), (1, False)
        )

    def test_planner_summon_branch_and_ability_effect_routing(self):
        feature = enemy_blackboard(
            "enemy_2123_dyjsww",
            "branch_id",
            "dyjsww_summon_hard",
            skill="SummonBranchEnemy",
        )
        planner = Planner({}, {}, None, None, None, Path("unused"), "unused")
        planner.level_data = {
            "enemy_db_references": [{"id": "enemy_1000_other"}],
            "branches": {},
        }
        planner.features([{"id": "entry", "features": [feature]}])
        self.assertEqual(planner.issues, [])
        self.assertEqual(
            planner.feature_classifications[0]["resource_consumption"],
            "none_original_unmatched_enemy",
        )

        routed = []
        planner2 = Planner({}, {}, None, None, None, Path("unused"), "unused")
        planner2.route = lambda cat, key, reason: routed.append((cat, key))
        planner2.features(
            [
                {
                    "id": "wrath11",
                    "features": [
                        {
                            "key": "char_ability_new",
                            "blackboard": [
                                {"key": "key", "value": 0.0, "valueStr": "emptyeffect"},
                                {
                                    "key": "effect",
                                    "value": 0.0,
                                    "valueStr": "common_spine_hide",
                                },
                            ],
                        }
                    ],
                }
            ]
        )
        self.assertEqual(
            routed, [("ability", "emptyeffect"), ("effect", "common_spine_hide")]
        )

    def test_variants_only_resolve_through_declared_levels(self):
        row = {
            "name": "fixture",
            "levelId": "base",
            "levelReplaceIds": ["other"],
            "isElite": False,
        }
        stages = {"ro5_n_1_1": row, "ro5_e_1_1": {**row, "isElite": True}}
        catalog = {"stage_selection": stage_selection(stages)}
        for key in stages:
            selection = resolve_stage(key, catalog)
            self.assertEqual(
                resolve_stage_selection(catalog, selection)["stage_id"], key
            )
        source = SimpleNamespace(stages=stages)
        self.assertEqual(
            BattleDetails._level(source, "ro5_e_1_1@1")["levelId"], "other"
        )
        self.assertEqual(stages["ro5_e_1_1"]["levelId"], "base")
        with self.assertRaises(ValueError):
            BattleDetails._level(source, "ro5_e_1_1@2")

    def test_packaging_alias_requires_unique_matching_family_hash(self):
        current = {"name": "ui/topic.123456.ab", "hash": "same"}
        other = {**current, "name": "ui/topic.abcdef.ab", "md5": "f" * 32}

        def resolve(*rows):
            source = SimpleNamespace(streaming_entries={r["name"]: r for r in rows})
            return Materials.layer_entry(
                source, current["name"], current, "StreamingAssets/AB/Windows"
            )

        self.assertIs(resolve(other), other)
        self.assertIs(resolve(other, {**other, "name": "ui/topic.000000.ab"}), current)
        for update in (
            {"hash": "different"},
            {"name": "ui/other.abcdef.ab"},
            {"md5": ""},
        ):
            self.assertIs(resolve({**other, **update}), current)

    def test_stage_selection_merges_variants_and_assigns_layers(self):
        def make(name, *, elite=False):
            return {
                "name": name,
                "levelId": f"level/{name}",
                "levelReplaceIds": [],
                "isElite": elite,
            }

        stages = {
            "ro5_n_2_1": make("二层常关"),
            "ro5_e_2_1": make("二层常关", elite=True),
            "ro5_t_1": make("源源不断"),
            "ro5_e_t_1": make("源源不断", elite=True),
            "ro5_sv_1": make("地有四难"),
            "ro5_sv_1_b": make("地有四难"),
            "ro5_sv_1_dlc1": make("地有四难"),
            "ro5_sv_1_b_dlc1": make("地有四难"),
            "ro5_b_1": make("月华寒"),
            "ro5_b_1_b": make("夕娥忆"),
        }
        sel = stage_selection(stages)
        self.assertEqual(sel["entries"]["ro5_n_2_1"]["layers"], ["2"])
        self.assertEqual(sel["entries"]["ro5_e_2_1"]["group_id"], "ro5_n_2_1")
        self.assertEqual(sel["entries"]["ro5_e_t_1"]["category"], "t")
        self.assertEqual(sel["entries"]["ro5_e_t_1"]["group_id"], "ro5_t_1")
        self.assertEqual(sel["entries"]["ro5_e_t_1"]["difficulty"], "emergency")
        for sid, expected_var in (
            ("ro5_sv_1", "original"),
            ("ro5_sv_1_b", "alt_b"),
            ("ro5_sv_1_dlc1", "dlc1"),
            ("ro5_sv_1_b_dlc1", "dlc1_b"),
        ):
            self.assertEqual(sel["entries"][sid]["group_id"], "ro5_sv_1")
            self.assertEqual(sel["entries"][sid]["variant"], expected_var)
        # Different-name boss pair remains separate entries
        self.assertEqual(sel["entries"]["ro5_b_1"]["group_id"], "ro5_b_1")
        self.assertEqual(sel["entries"]["ro5_b_1_b"]["group_id"], "ro5_b_1_b")

    def test_describe_and_exploration_rows_align_with_rogue_six(self):
        from arkrogue.core.contracts import BOX_TYPES
        from arkrogue.spec.topics.rogue_5.topic import (
            catalog_rows,
            describe as describe_r5,
            wrath_phase,
        )
        from arkrogue.spec.topics.rogue_6.topic import describe as describe_r6

        for key, label in (
            ("trap_223_dynbox", "宝葫芦"),
            ("trap_224_dyrbox", "铁葫芦"),
            ("trap_225_dysbox", "怪葫芦"),
        ):
            self.assertEqual(BOX_TYPES[key], label)

        r5_desc = describe_r5()
        r6_desc = describe_r6()
        self.assertEqual(r5_desc["operator_flags"], ["candle_holders"])
        self.assertEqual(r6_desc["operator_flags"], ["emergency_operators"])
        self.assertIn("random_spawns", r5_desc["capabilities"])
        self.assertEqual(wrath_phase(0), "朦胧")
        self.assertEqual(wrath_phase(6), "真切")
        self.assertEqual(wrath_phase(12), "入髓")

        stub = SimpleNamespace(
            data={
                "theme_inputs": {
                    "init": [
                        {
                            "modeId": 2,
                            "modeGrade": i,
                            "initialHp": 8,
                            "initialMaxHp": 8,
                            "initialShield": 0,
                            "initialGold": 8,
                            "initialPopulation": 6,
                        }
                        for i in range(19)
                    ]
                },
                "extensions": {
                    "exploration": {
                        "difficulties": {
                            f"2:{i}": {"definition": {"ruleDesc": f"说明{i}"}}
                            for i in range(19)
                        },
                        "zones": {"z1": {"id": "z1", "name": "区域一"}},
                        "common_development": {
                            "developments": {
                                "d1": {
                                    "buffName": "《首篇》",
                                    "frontNodeId": [],
                                    "rawDesc": ["效果一"],
                                    "buffDisplayInfo": [],
                                },
                                "d2": {
                                    "buffName": "《次篇》",
                                    "frontNodeId": ["d1"],
                                    "rawDesc": ["效果二"],
                                    "buffDisplayInfo": [],
                                },
                            }
                        },
                        "wrath": {
                            "w1_a": {
                                "id": "w1_a",
                                "group": "w1",
                                "level": 1,
                                "name": "戌绘",
                                "levelName": "朦胧",
                                "functionDesc": "",
                                "isPacified": False,
                            },
                            "w1_a_1": {
                                "id": "w1_a_1",
                                "group": "w1",
                                "level": 1,
                                "name": "戌绘",
                                "levelName": "朦胧",
                                "functionDesc": "近卫干员首次部署受便符附着",
                                "isPacified": False,
                            },
                            "w1_d": {
                                "id": "w1_d",
                                "group": "w1",
                                "level": 0,
                                "name": "戌绘",
                                "levelName": "醒觉",
                                "functionDesc": "平息增益",
                                "isPacified": True,
                            },
                        },
                        "copper": {
                            "c1_a": {
                                "id": "c1_a",
                                "groupId": "c1",
                                "gildTypeId": None,
                                "buffItemIdList": ["b1"],
                            },
                            "c1_b": {
                                "id": "c1_b",
                                "groupId": "c1",
                                "gildTypeId": "g1",
                                "buffItemIdList": ["b1", "gb1"],
                            },
                        },
                        "copper_items": {
                            "c1": {
                                "name": "厉-法与律",
                                "usage": "再部署-65%",
                                "description": "诗句",
                                "rarity": 3,
                            }
                        },
                        "gild": {
                            "g1": {
                                "gildTypeId": "g1",
                                "gildName": "锈色",
                                "gildDesc": "每经过节点源石锭+1",
                            }
                        },
                        "extra_definitions": {},
                    }
                },
            }
        )
        rows = catalog_rows("exploration", stub)
        self.assertEqual(rows["grades"][0]["wrath_phase"], "朦胧")
        self.assertEqual(rows["grades"][6]["wrath_phase"], "真切")
        self.assertEqual(rows["grades"][12]["wrath_phase"], "入髓")
        self.assertEqual(rows["developments"][1]["front_names"], ["《首篇》"])
        self.assertEqual(len(rows["wrath_groups"]), 1)
        self.assertEqual(
            rows["wrath_groups"][0]["levels"]["1"][0]["branch_label"], "近卫"
        )
        self.assertEqual(rows["wrath_groups"][0]["pacified"]["id"], "w1_d")
        self.assertEqual(len(rows["copper_groups"]), 1)
        self.assertEqual(rows["copper_groups"][0]["name"], "厉-法与律")
        self.assertEqual(rows["copper_groups"][0]["base_id"], "c1_a")
        self.assertEqual(rows["copper_groups"][0]["variants_by_gild"], {"g1": "c1_b"})
        self.assertEqual(rows["gilds"][0]["name"], "锈色")

    def test_phase2_variant_labels_zones_squads_and_boss_relics(self):
        from arkrogue.spec.topics.rogue_5.stages import required_relics_for_stage
        from arkrogue.spec.topics.rogue_5.topic import _build_zones, catalog_rows

        stages = {
            "ro5_duel_1": {
                "name": "夕江对擂",
                "levelId": "l1",
                "levelReplaceIds": [],
                "isElite": False,
                "description": "使用远程位干员选择对手",
            },
            "ro5_duel_1_b": {
                "name": "夕江对擂",
                "levelId": "l2",
                "levelReplaceIds": [],
                "isElite": False,
                "description": "使用近战位干员选择对手",
            },
            "ro5_b_10": {
                "name": "定乾坤",
                "levelId": "l3",
                "levelReplaceIds": [],
                "isElite": False,
                "description": "",
            },
            "ro5_b_10_b": {
                "name": "定乾坤",
                "levelId": "l4",
                "levelReplaceIds": [],
                "isElite": False,
                "description": "",
            },
            "ro5_b_9_a": {
                "name": "止变",
                "levelId": "l5",
                "levelReplaceIds": [],
                "isElite": False,
                "description": "",
            },
            "ro5_b_9_e": {
                "name": "止变",
                "levelId": "l6",
                "levelReplaceIds": [],
                "isElite": False,
                "description": "",
            },
        }
        sel = stage_selection(stages)
        self.assertEqual(sel["entries"]["ro5_duel_1"]["variant_label"], "远程位")
        self.assertEqual(sel["entries"]["ro5_duel_1_b"]["variant_label"], "近战位")
        self.assertEqual(sel["entries"]["ro5_b_10_b"]["variant_label"], "加强态")
        self.assertEqual(sel["entries"]["ro5_b_9_e"]["variant_label"], "加强态")

        zones = _build_zones(
            {
                "zone_4": {"id": "zone_4", "name": "汝吾门"},
                "zone_4_b": {"id": "zone_4_b", "name": "汝吾门"},
                "zone_sky_1": {"id": "zone_sky_1", "name": "是非境"},
                "zone_sky_3": {"id": "zone_sky_3", "name": "是非境"},
            }
        )
        self.assertEqual(len(zones), 2)
        self.assertEqual(zones[0]["label"], "第 4 层 · 汝吾门")
        self.assertEqual(zones[0]["floor"], 4)
        self.assertFalse(zones[0]["is_sky"])
        self.assertEqual(zones[1]["label"], "岁兽残识 · 是非境")
        self.assertTrue(zones[1]["is_sky"])

        stub = SimpleNamespace(
            data={
                "relics": {
                    "rogue_5_relic_final_9": {
                        "id": "rogue_5_relic_final_9",
                        "name": "不赦",
                    },
                    "rogue_5_relic_final_10": {
                        "id": "rogue_5_relic_final_10",
                        "name": "不息",
                    },
                },
                "squads": {
                    "rogue_5_band_15": {
                        "id": "rogue_5_band_15",
                        "name": "游客分队",
                        "usage": "通宝+1",
                    },
                    "rogue_5_band_16": {
                        "id": "rogue_5_band_16",
                        "name": "游客分队",
                        "usage": "通宝+2",
                    },
                },
                "stage_selection": sel,
                "extensions": {
                    "exploration": {
                        "band_refs": {
                            "rogue_5_band_15": {"bandLevel": 0},
                            "rogue_5_band_16": {"bandLevel": 1},
                        }
                    }
                },
            }
        )
        reqs = required_relics_for_stage(stub.data, "ro5_b_10_b")
        self.assertEqual([r["name"] for r in reqs], ["不赦", "不息"])
        stage_rows = {r["stage_id"]: r for r in catalog_rows("stages", stub)}
        self.assertEqual(len(stage_rows["ro5_b_10_b"]["required_relics"]), 2)
        self.assertEqual(len(stage_rows["ro5_b_9_e"]["required_relics"]), 2)
        squad_rows = {r["id"]: r for r in catalog_rows("squads", stub)}
        self.assertEqual(squad_rows["rogue_5_band_15"]["band_level"], 0)
        self.assertEqual(squad_rows["rogue_5_band_16"]["band_level"], 1)

    def test_auto_variant_rules_and_localized_provenance_labels(self):
        from arkrogue.spec.topics.rogue_5.topic import auto_variant_rules
        from arkrogue.spec.topics.rogue_5.effects import (
            _extra_effect_labels,
            _format_attributes,
        )

        levels = [
            "Obt/Roguelike/RO5/level_rogue5_b-6",
            "Obt/Roguelike/RO5/DLC2/level_rogue5_b-6_dlc2",
        ]
        self.assertEqual(
            auto_variant_rules("ro5_b_6", levels), [{"min_grade": 18, "variant": 1}]
        )
        self.assertEqual(
            auto_variant_rules("ro5_b_7", levels), [{"min_grade": 16, "variant": 1}]
        )
        self.assertEqual(auto_variant_rules("ro5_n_1_1", levels), [])

        formatted = _format_attributes({"atk": 0.26, "def": 0.3, "max_hp": 0.4})
        self.assertEqual(formatted, "攻击 +26%、防御 +30%、生命 +40%")

        labels = _extra_effect_labels(
            {
                "copper": {
                    "rogue_5_copper_F_26_a": {
                        "groupId": "rogue_5_copper_F_26",
                        "gildTypeId": None,
                        "buffItemIdList": ["rogue_5_copper_buff_F_26_a"],
                    },
                    "rogue_5_copper_F_26_b": {
                        "groupId": "rogue_5_copper_F_26",
                        "gildTypeId": "gild_1",
                        "buffItemIdList": [
                            "rogue_5_copper_buff_F_26_a",
                            "rogue_5_gild_bat_1",
                        ],
                    },
                },
                "copper_items": {"rogue_5_copper_F_26": {"name": "厉-画人间"}},
                "gild": {"gild_1": {"name": "锈色"}},
            }
        )
        self.assertEqual(labels["rogue_5_copper_buff_F_26_a"], "厉-画人间")
        self.assertEqual(labels["rogue_5_gild_bat_1"], "品相·锈色")

    def test_relic_and_copper_effect_estimates(self):
        from arkrogue.spec.topics.effect_estimates import (
            estimate_copper_effect,
            estimate_relic_effect,
        )

        chalice = {
            "id": "rogue_5_relic_legacy_41",
            "name": "金酒之杯",
            "buffs": [
                {
                    "key": "layer_char_attribute_add",
                    "blackboard": [
                        {"key": "attack_speed", "value": 7.0, "valueStr": None},
                        {
                            "key": "stack_by_res",
                            "value": 0.0,
                            "valueStr": "rogue_5_gold",
                        },
                        {"key": "stack_by_res_cnt", "value": 5.0, "valueStr": None},
                    ],
                }
            ],
        }
        self.assertEqual(
            estimate_relic_effect(chalice, {"state_driven": True}, {"gold": 23}),
            "当前 23 源石锭（4 档）→ 预计 攻击速度 +28",
        )

        voucher = {
            "id": "rogue_5_relic_richg_1",
            "name": "鲍老板的凭证",
            "buffs": [
                {
                    "key": "level_init_cost_add_by_layer",
                    "blackboard": [
                        {
                            "key": "stack_by_res",
                            "value": 0.0,
                            "valueStr": "rogue_5_gold",
                        },
                        {"key": "stack_by_res_cnt", "value": 3.0, "valueStr": None},
                        {"key": "value", "value": 1.0, "valueStr": None},
                    ],
                }
            ],
        }
        self.assertEqual(
            estimate_relic_effect(voucher, {"state_driven": True}, {"gold": 15}),
            "当前 15 源石锭（5 档）→ 预计 初始部署费用 +5",
        )

        zhi_yu_sui = {
            "id": "rogue_5_copper_buff_F_13_a",
            "buffs": [
                {
                    "key": "char_attribute_add",
                    "blackboard": [{"key": "attack_speed", "value": 100.0}],
                },
                {
                    "key": "layer_char_attribute_add",
                    "blackboard": [{"key": "attack_speed", "value": -20.0}],
                },
                {
                    "key": "copper_unlock_layer",
                    "blackboard": [
                        {"key": "init", "value": 0.0},
                        {"key": "max", "value": 5.0},
                    ],
                },
            ],
        }
        self.assertEqual(
            estimate_copper_effect(zhi_yu_sui, 1, {}),
            "当前 1 层（上限 5 层）→ 预计 攻击速度 +80",
        )
        self.assertEqual(
            estimate_copper_effect(zhi_yu_sui, 7, {}),
            "当前 5 层（上限 5 层）→ 预计 攻击速度 +0",
        )

        wu_ren = {
            "id": "rogue_5_copper_buff_F_10_a",
            "buffs": [
                {
                    "key": "layer_char_attribute_mul",
                    "blackboard": [{"key": "atk", "value": 0.20000000298023224}],
                },
                {
                    "key": "copper_unlock_layer",
                    "blackboard": [
                        {"key": "init", "value": 0.0},
                        {"key": "max", "value": 3.0},
                    ],
                },
            ],
        }
        self.assertEqual(
            estimate_copper_effect(wu_ren, 2, {}),
            "当前 2 层（上限 3 层）→ 预计 攻击力 +40%",
        )

        han_chuang = {
            "id": "rogue_5_copper_buff_F_12_a",
            "buffs": [
                {
                    "key": "char_attribute_add",
                    "blackboard": [{"key": "def", "value": 100.0}],
                },
                {
                    "key": "layer_char_attribute_add",
                    "blackboard": [{"key": "def", "value": 100.0}],
                },
                {
                    "key": "copper_unlock_layer",
                    "blackboard": [{"key": "max", "value": 999.0}],
                },
            ],
        }
        self.assertEqual(
            estimate_copper_effect(han_chuang, 1, {}),
            "当前 1 层→ 预计 防御力 +200",
        )

        huo_shang = {
            "id": "rogue_5_copper_buff_R_11_a",
            "buffs": [
                {
                    "key": "layer_char_attribute_add",
                    "blackboard": [
                        {"key": "attack_speed", "value": 3.0},
                        {
                            "key": "stack_by_res",
                            "value": 0.0,
                            "valueStr": "rogue_5_gold",
                        },
                        {"key": "stack_by_res_cnt", "value": 2.0},
                    ],
                }
            ],
        }
        self.assertEqual(
            estimate_copper_effect(huo_shang, 1, {"gold": 10}),
            "当前 10 源石锭（5 档）→ 预计 攻击速度 +15",
        )

        ping_sha = {
            "id": "rogue_5_copper_buff_R_10_a",
            "buffs": [
                {
                    "key": "layer_char_attribute_mul",
                    "blackboard": [
                        {"key": "max_hp", "value": 0.05000000074505806},
                        {
                            "key": "stack_by_res",
                            "value": 0.0,
                            "valueStr": "rogue_5_shield",
                        },
                        {"key": "stack_by_res_cnt", "value": 1.0},
                    ],
                }
            ],
        }
        self.assertEqual(
            estimate_copper_effect(ping_sha, 1, {"shield": 4}),
            "当前 4 护盾（4 档）→ 预计 生命值 +20%",
        )

    def test_resolve_relics_allows_plain_duplicates_and_explains_difficulty_conflict(
        self,
    ):
        from arkrogue.spec.topics.rogue_5.effects import resolve_relics

        ext = {
            "difficulties": {
                "2:9": {
                    "definition": {"ruleDesc": ""},
                    "relic_choices_by_table_equivalent_grade": {
                        "grp_fruit": "rogue_5_relic_legacy_28_b"
                    },
                }
            },
            "relic_groups": {
                "grp_fruit": {
                    "relicData": [
                        {"relicId": "rogue_5_relic_legacy_28"},
                        {"relicId": "rogue_5_relic_legacy_28_a"},
                        {"relicId": "rogue_5_relic_legacy_28_b"},
                    ]
                }
            },
        }
        data = {
            "relics": {
                "rogue_5_relic_custog_12": {
                    "id": "rogue_5_relic_custog_12",
                    "name": "“岁厉”",
                    "buffs": [],
                },
                "rogue_5_relic_legacy_28": {
                    "id": "rogue_5_relic_legacy_28",
                    "name": "皮特水果什锦",
                    "buffs": [],
                },
                "rogue_5_relic_legacy_28_a": {
                    "id": "rogue_5_relic_legacy_28_a",
                    "name": "皮特水果什锦-α",
                    "buffs": [],
                },
                "rogue_5_relic_legacy_28_b": {
                    "id": "rogue_5_relic_legacy_28_b",
                    "name": "皮特水果什锦-β",
                    "buffs": [],
                },
            }
        }
        # Plain relic duplicates are allowed (matching underlying Player and rogue_6)
        plain_result, changes = resolve_relics(
            [
                {"id": "rogue_5_relic_custog_12", "layer": 0, "features": []},
                {"id": "rogue_5_relic_custog_12", "layer": 0, "features": []},
            ],
            ext,
            9,
            data,
        )
        self.assertEqual(len(plain_result), 2)
        self.assertEqual(changes, [])

        # Different versions in the same difficulty group colliding after conversion raise a clear localized error
        with self.assertRaises(ConfigurationError) as ctx:
            resolve_relics(
                [
                    {"id": "rogue_5_relic_legacy_28", "layer": 0, "features": []},
                    {"id": "rogue_5_relic_legacy_28_a", "layer": 0, "features": []},
                ],
                ext,
                9,
                data,
            )
        self.assertEqual(ctx.exception.path, "/relics")
        self.assertIn("皮特水果什锦", str(ctx.exception))
        self.assertIn("皮特水果什锦-α", str(ctx.exception))
        self.assertIn("皮特水果什锦-β", str(ctx.exception))

    def test_summary_deduplicates_relics_and_formats_copper_card(self):
        from arkrogue.spec.topics.rogue_5.topic import effect_warnings, summarize

        class StubCatalog:
            data = {
                "extensions": {
                    "exploration": {
                        "copper": {
                            "rogue_5_copper_F_13_a": {
                                "groupId": "rogue_5_copper_F_13",
                                "gildTypeId": None,
                                "buffItemIdList": ["rogue_5_copper_buff_F_13_a"],
                            }
                        },
                        "copper_items": {
                            "rogue_5_copper_F_13": {
                                "name": "衡-志欲遂",
                                "usage": "投出时，所有我方单位的攻击速度+80",
                            }
                        },
                        "gild": {},
                        "extra_definitions": {
                            "rogue_5_copper_buff_F_13_a": {
                                "id": "rogue_5_copper_buff_F_13_a",
                                "buffs": [
                                    {
                                        "key": "char_attribute_add",
                                        "blackboard": [
                                            {"key": "attack_speed", "value": 100.0}
                                        ],
                                    },
                                    {
                                        "key": "layer_char_attribute_add",
                                        "blackboard": [
                                            {"key": "attack_speed", "value": -20.0}
                                        ],
                                    },
                                    {
                                        "key": "copper_unlock_layer",
                                        "blackboard": [{"key": "max", "value": 5.0}],
                                    },
                                ],
                            }
                        },
                    }
                }
            }

        compiled = (
            {
                "roguelike": {
                    "exploration": {"grade": 9},
                    "topic_entry": {
                        "extra_buffs": [
                            {"id": "rogue_5_copper_buff_F_13_a", "layer": 2}
                        ]
                    },
                }
            },
            {
                "rules": [
                    {"rule": "请君入园难度 9", "verification": "实验性"},
                    {"rule": "金酒之杯", "verification": "实验性", "kind": "relic"},
                    {
                        "rule": "附加效果：衡-志欲遂 ×2",
                        "verification": "实验性",
                        "kind": "extra_buff",
                    },
                    {
                        "rule": "特殊节点的历史状态和原版结算条件尚未完整接入",
                        "verification": "未接入",
                    },
                ],
                "variant": 0,
                "auto_variant": False,
            },
        )
        self.assertEqual(effect_warnings({}, StubCatalog(), {}, compiled), [])
        sources = []
        summary = summarize({}, StubCatalog(), compiled, sources)
        self.assertTrue(summary["experimental"])
        self.assertEqual(len(sources), 2)
        self.assertEqual(sources[0]["category"], "界园")
        self.assertEqual(sources[0]["name"], "请君入园难度 9")
        self.assertEqual(sources[0]["description"], "")
        self.assertEqual(sources[1]["category"], "通宝")
        self.assertEqual(sources[1]["name"], "衡-志欲遂")
        self.assertEqual(sources[1]["layer"], 2)
        self.assertEqual(
            sources[1]["estimated_effect"],
            "当前 2 层（上限 5 层）→ 预计 攻击速度 +60",
        )
