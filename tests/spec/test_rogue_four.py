"""Unit tests for the Sarkaz (rogue_4) catalog extractor, rules and compiler."""

import copy
import unittest
from types import MappingProxyType

from arkrogue.core.contracts import BOX_TYPES
from arkrogue.materials.catalog.box_candidates import box_candidates
from arkrogue.materials.catalog.data import Catalog
from arkrogue.materials.catalog.topics import (
    has_catalog_validator,
    is_topic_catalog_stale,
)
from arkrogue.materials.catalog.topics.rogue_4 import (
    ID,
    extensions as rogue_4_extensions,
    stage_selection as rogue_4_stage_selection,
)
from arkrogue.spec.battle_configuration import ConfigurationError, ENTRY_SCHEMA
from arkrogue.spec.brief_panels import _resource_amount
from arkrogue.spec.random_spawns import analyze_stage_spawns
from arkrogue.spec.topics.effects import CHAR_PROFESSIONS
from arkrogue.spec.topics.registry import get_topic
from arkrogue.spec.topics.rogue_4.effects import (
    GATES,
    battle_relics,
    RATES,
    compile_effects,
    resolve_relics,
)


def _bb(record):
    return {
        item["key"]: item["valueStr"] if item["valueStr"] is not None else item["value"]
        for item in record["blackboard"]
    }


def _fake_topic_raw():
    stages = {
        "ro4_n_1_1": {
            "id": "ro4_n_1_1",
            "name": "卡兹戴尔的残影",
            "code": "ISW-NO",
            "levelId": "Obt/Roguelike/RO4/level_rogue4_1-1",
            "levelReplaceIds": [
                "Obt/Roguelike/RO4/level_rogue4_1-1_r1",
                "Obt/Roguelike/RO4/level_rogue4_1-1_r2",
            ],
            "difficulty": 1,
            "isBoss": 0,
            "isElite": 0,
            "description": "",
        },
        "ro4_e_1_1": {
            "id": "ro4_e_1_1",
            "name": "卡兹戴尔的残影",
            "code": "ISW-NO",
            "levelId": "Obt/Roguelike/RO4/level_rogue4_1-1_e",
            "levelReplaceIds": [],
            "difficulty": 2,
            "isBoss": 0,
            "isElite": 1,
            "description": "",
        },
        "ro4_b_4": {
            "id": "ro4_b_4",
            "name": "紧急授课",
            "code": "ISW-DF",
            "levelId": "Obt/Roguelike/RO4/level_rogue4_b-4",
            "levelReplaceIds": [],
            "difficulty": 1,
            "isBoss": 1,
            "isElite": 0,
            "description": "",
        },
        "ro4_b_4_c": {
            "id": "ro4_b_4_c",
            "name": "紧急授课",
            "code": "ISW-DF",
            "levelId": "Obt/Roguelike/RO4/level_rogue4_b-4-c",
            "levelReplaceIds": [],
            "difficulty": 1,
            "isBoss": 1,
            "isElite": 0,
            "description": "",
        },
        "ro4_b_9": {
            "id": "ro4_b_9",
            "name": " ",
            "code": " ",
            "levelId": "Obt/Roguelike/RO4/level_rogue4_b-9",
            "levelReplaceIds": [],
            "difficulty": 1,
            "isBoss": 1,
            "isElite": 0,
            "description": "",
        },
        "ro4_duel_1": {
            "id": "ro4_duel_1",
            "name": "以血还血",
            "code": "ISW-DU",
            "levelId": "Obt/Roguelike/RO4/level_rogue4_duel_1",
            "levelReplaceIds": [],
            "difficulty": 1,
            "isBoss": 0,
            "isElite": 0,
            "description": "",
        },
    }
    disasters = {}
    for n in range(1, 10):
        for idx, suffix in enumerate(("a", "b", "c"), start=1):
            did = f"rogue_4_disaster_{n}_{suffix}"
            disasters[did] = {
                "id": did,
                "name": f"年代{n}",
                "level": idx,
                "levelName": ("成型期", "扩张期", "鼎盛期")[idx - 1],
                "functionDesc": f"描述{n}-{idx}",
            }
    fragment_buff_data = {}
    items = {}
    for n in range(1, 32):
        fid = f"rogue_4_fragment_F_{n:02d}"
        fragment_buff_data[fid] = {
            "itemId": fid,
            "maskType": 1,
            "desc": f"构想效果{n}",
        }
        items[fid] = {"name": f"构想{n}", "usage": f"构想用法{n}"}
    devs = {
        "rogue_4_outbuff_1": {
            "buffId": "rogue_4_outbuff_1",
            "buffName": "坚定心智I",
            "frontNodeId": [],
            "rawDesc": ["生命+1%"],
            "buffDisplayInfo": [{"displayType": "display_bat_max_hp", "displayNum": 1}],
        },
        "rogue_4_outbuff_2": {
            "buffId": "rogue_4_outbuff_2",
            "buffName": "安魂祭礼I",
            "frontNodeId": ["rogue_4_outbuff_1"],
            "rawDesc": ["防御+1%"],
            "buffDisplayInfo": [{"displayType": "display_bat_def", "displayNum": 1}],
        },
        "rogue_4_difficulty_1": {
            "buffId": "rogue_4_difficulty_1",
            "buffName": "五百翻页的笔记",
            "frontNodeId": [],
            "rawDesc": ["直面魂灵3升级指挥分队"],
            "buffDisplayInfo": [],
        },
        "rogue_4_difficulty_2": {
            "buffId": "rogue_4_difficulty_2",
            "buffName": "三千往返的构筑",
            "frontNodeId": [],
            "rawDesc": ["直面魂灵6升级后勤分队"],
            "buffDisplayInfo": [],
        },
        "rogue_4_difficulty_3": {
            "buffId": "rogue_4_difficulty_3",
            "buffName": "一万循环的通视",
            "frontNodeId": [],
            "rawDesc": ["直面魂灵9升级矛头分队"],
            "buffDisplayInfo": [],
        },
    }
    diff_infos = {
        "rogue_4_difficulty_1": {"enableGrade": 3},
        "rogue_4_difficulty_2": {"enableGrade": 6},
        "rogue_4_difficulty_3": {"enableGrade": 9},
    }
    relics = {
        "rogue_4_relic_test_0": {"id": "rogue_4_relic_test_0", "buffs": []},
        "rogue_4_relic_test_3": {"id": "rogue_4_relic_test_3", "buffs": []},
        "rogue_4_relic_final_1": {"id": "rogue_4_relic_final_1", "buffs": []},
    }
    items.update(
        {
            "rogue_4_relic_test_0": {"name": "多元奇物·基础", "usage": ""},
            "rogue_4_relic_test_3": {"name": "多元奇物·巧思", "usage": ""},
            "rogue_4_relic_final_1": {"name": "巴别塔誓言", "usage": "费用+3"},
        }
    )
    band_refs = {
        f"rogue_4_band_{i}": {
            "bandLevel": 1 if i in (2, 5, 7) else 0,
            "itemId": f"rogue_4_band_{i}",
        }
        for i in (1, 2, 4, 5, 6, 7, 14, 15, 24)
    }
    difficulties = [
        {
            "modeDifficulty": 2,
            "grade": g,
            "equivalentGrade": g,
            "name": f"N{g}",
            "ruleDesc": f"规则{g}",
        }
        for g in range(19)
    ]
    custom_diffs = [
        {
            "modeDifficulty": 2,
            "grade": g,
            "weightStatusLimitDesc": f"负荷{g}",
        }
        for g in range(19)
    ]
    init = [
        {
            "modeId": 2,
            "modeGrade": g,
            "initialHp": 8 if g == 0 else (6 if g < 8 else 4),
            "initialMaxHp": 8 if g == 0 else (6 if g < 8 else 4),
            "initialShield": 0,
            "initialGold": 6,
            "initialPopulation": 6,
        }
        for g in range(19)
    ]
    return {
        "details": {
            ID: {
                "stages": stages,
                "zones": {
                    "zone_1": {"id": "zone_1", "name": "熔魂之始"},
                    "zone_portal_normal_1": {
                        "id": "zone_portal_normal_1",
                        "name": "诡谲断章",
                    },
                },
                "difficulties": difficulties,
                "detailConst": {"needAllFrontNode": False},
                "init": init,
                "bandRef": band_refs,
                "relics": relics,
                "items": items,
                "difficultyUpgradeRelicGroups": {
                    "group_1": {
                        "relicData": [
                            {"equivalentGrade": 0, "relicId": "rogue_4_relic_test_0"},
                            {"equivalentGrade": 3, "relicId": "rogue_4_relic_test_3"},
                        ]
                    }
                },
            }
        },
        "customizeData": {
            "rl04": {
                "commonDevelopment": {
                    "developments": devs,
                    "developmentsDifficultyNodeInfos": diff_infos,
                },
                "difficulties": custom_diffs,
            }
        },
        "modules": {
            ID: {
                "disaster": {"disasterData": disasters},
                "fragment": {
                    "fragmentBuffData": fragment_buff_data,
                    "moduleConsts": {
                        "limitWeightThresholdValue": 5,
                        "charWeightSlot": 3,
                    },
                },
            }
        },
    }


def _fake_catalog():
    raw = _fake_topic_raw()
    detail = raw["details"][ID]
    ext = rogue_4_extensions(raw)
    sel = rogue_4_stage_selection(detail["stages"])
    squads = {
        k: {
            "id": k,
            "name": f"分队{k}",
            "buffs": [],
            "band_ref": detail["bandRef"][k],
        }
        for k in detail["bandRef"]
    }
    relics = {
        k: {
            "id": k,
            "name": detail["items"][k]["name"],
            "buffs": v["buffs"],
            "usage": detail["items"][k]["usage"],
        }
        for k, v in detail["relics"].items()
    }
    data = {
        "material_version": "test-version",
        "topic_id": ID,
        "stages": detail["stages"],
        "stage_selection": sel,
        "squads": squads,
        "relics": relics,
        "theme_inputs": {"init": detail["init"], "charBuffData": {}},
        "extensions": ext,
        "operators": {
            "char_a": {"id": "char_a", "name": "干员A", "skills": []},
            "char_b": {"id": "char_b", "name": "干员B", "skills": []},
        },
    }
    return Catalog(MappingProxyType(data), "0" * 64)


class RogueFourTests(unittest.TestCase):
    def test_topic_registered_and_ui_contract(self):
        topic = get_topic(ID)
        self.assertEqual(topic.ID, ID)
        desc = topic.describe()
        self.assertTrue(desc["ui"]["experimental"])
        self.assertTrue(desc["ui"]["supports_level_variants"])
        self.assertEqual(desc["ui"]["operator_flags"][0]["key"], "fragment_carrier")

    def test_catalog_validator_rejects_stale_grade_zero_payload(self):
        self.assertTrue(has_catalog_validator(ID))
        self.assertTrue(
            is_topic_catalog_stale(
                ID,
                {"extensions": {"exploration": {"developments": {"node": {}}}}},
            )
        )
        self.assertFalse(
            is_topic_catalog_stale(ID, {"extensions": {"exploration": {}}})
        )
        raw = _fake_topic_raw()
        fresh = {
            "extensions": rogue_4_extensions(raw),
            "stage_selection": rogue_4_stage_selection(raw["details"][ID]["stages"]),
        }
        self.assertFalse(is_topic_catalog_stale(ID, fresh))
        entry = fresh["stage_selection"]["entries"]["ro4_n_1_1"]
        self.assertEqual(
            entry.pop("auto_variant_rules"), [{"min_grade": 0, "variant": 2}]
        )
        self.assertTrue(is_topic_catalog_stale(ID, fresh))

    def test_box_group_offers_three_exclusive_boxes_instead_of_random_spawns(self):
        names = {
            "trap_757_skzbox": "宝箱",
            "trap_758_skzmbx": "停滞巧械",
            "trap_759_skzwyx": "垂死羽兽",
        }
        tokens = [
            {
                "alias": kind + "#1",
                "inst": {"characterKey": kind},
                "position": {"row": 1, "col": 1},
                "hidden": True,
            }
            for kind in names
        ]
        actions = [
            {"key": token["alias"], "actionType": 6, "randomSpawnGroupKey": "g1"}
            for token in tokens
        ]
        geometry = {"predefines": {"tokenInsts": tokens}}
        waves = [{"fragments": [{"actions": actions}]}]
        candidates = box_candidates(geometry, waves, {}, hard=False)
        self.assertEqual({c["type"]: BOX_TYPES[c["type"]] for c in candidates}, names)
        self.assertEqual({c["exclusive_group"] for c in candidates}, {"0:0:g1"})
        analysis = analyze_stage_spawns({"waves": waves, "geometry": geometry})
        self.assertEqual(analysis["slots"], [])
        self.assertEqual(analysis["unsupported_groups"], [])

    def test_stage_selection_handles_blank_name_variants_and_hard_boss(self):
        raw = _fake_topic_raw()
        sel = rogue_4_stage_selection(raw["details"][ID]["stages"])
        self.assertEqual(sel["entries"]["ro4_b_9"]["name"], "　（无名终战）")
        self.assertEqual(sel["entries"]["ro4_b_4_c"]["group_id"], "ro4_b_4")
        self.assertEqual(sel["entries"]["ro4_b_4_c"]["variant_label"], "加强态")
        self.assertEqual(len(sel["entries"]["ro4_n_1_1"]["level_variants"]), 3)
        self.assertEqual(sel["entries"]["ro4_duel_1"]["category"], "duel")
        self.assertEqual(sel["entries"]["ro4_e_1_1"]["group_id"], "ro4_n_1_1")

    def test_difficulty_rates_overload_and_zone_visits_validation(self):
        catalog = _fake_catalog()
        ext = catalog.data["extensions"]["exploration"]
        operators = [{"base_id": "char_a"}, {"base_id": "char_b"}]

        self.assertEqual(len(RATES), 19)
        self.assertEqual(RATES[4], 0)
        self.assertEqual(RATES[5], 1)

        with self.assertRaises(ConfigurationError):
            compile_effects(
                ext,
                {"exploration": {"grade": 5}},
                operators,
                None,
                catalog.data,
                [],
                "ro4_n_1_1",
            )

        effects_n18, meta_n18, _ = compile_effects(
            ext,
            {
                "exploration": {"grade": 18, "normal_zone_visits": 5},
                "fragment": {
                    "carry_operators": ["char_b"],
                    "is_weight_limit": True,
                    "count": 7,
                    "has_inspiration": True,
                },
            },
            operators,
            None,
            catalog.data,
            [],
            "ro4_n_1_1",
        )
        outer = effects_n18["outer_buffs"]
        keys = [item["key"] for item in outer]
        self.assertIn("char_attribute_add", keys)
        self.assertIn("char_attribute_mul", keys)
        self.assertIn("global_buff_normal", keys)
        global_keys = [
            _bb(item).get("key")
            for item in outer
            if item["key"] == "global_buff_normal"
        ]
        self.assertIn("ally_damage_scale[ep_dark]", global_keys)
        self.assertIn("rogue_4_difficulty_buff_11", global_keys)
        self.assertIn("rogue_4_modify_sp_recover[final_scale]", global_keys)
        self.assertEqual(meta_n18["fragment_carry_operator_indices"], [1])
        self.assertTrue(meta_n18["is_fragment_weight_limit"])
        self.assertEqual(meta_n18["fragment_count"], 7)
        self.assertTrue(meta_n18["has_inspiration"])

        # brief_panels reads fragment_count via topic_entry fallback with zero hardcoding
        amount = _resource_amount(
            {"topic_id": ID, "gold": 6, "shield": 0, "topic_entry": meta_n18},
            "rogue_4_fragment",
            catalog,
        )
        self.assertEqual(amount, 7)

    def test_disasters_and_fragments_compile_and_reject_duplicate_group(self):
        catalog = _fake_catalog()
        ext = catalog.data["extensions"]["exploration"]
        operators = [{"base_id": "char_a"}]

        with self.assertRaises(ConfigurationError):
            compile_effects(
                ext,
                {
                    "exploration": {"grade": 0},
                    "disasters": ["rogue_4_disaster_1_a", "rogue_4_disaster_1_b"],
                },
                operators,
                None,
                catalog.data,
                [],
                "ro4_n_1_1",
            )

        all_disasters = [f"rogue_4_disaster_{i}_a" for i in range(1, 10)]
        all_fragments = [f"rogue_4_fragment_F_{i:02d}" for i in range(1, 32)]
        effects, _, _ = compile_effects(
            ext,
            {
                "exploration": {"grade": 0},
                "disasters": all_disasters,
                "fragment": {"active_buffs": all_fragments},
            },
            operators,
            None,
            catalog.data,
            [],
            "ro4_n_1_1",
        )
        prov = effects["provenance"]
        not_applicable = [r for r in prov if r["verification"] == "不适用"]
        unwired = [r for r in prov if r["verification"] == "未接入"]
        # 哲学年代 + 5 条结算构想 (F_06/15/16/17/18) = 6
        self.assertEqual(len(not_applicable), 6)
        self.assertEqual(unwired, [])

    def test_fragment_summons_and_operator_attributes(self):
        catalog = _fake_catalog()
        selector = {"selector.profession": CHAR_PROFESSIONS}
        expected = {
            "05": ("char_attribute_add", {**selector, "base_force_level": 2}),
            "07": ("char_attribute_add", {**selector, "base_force_level": 1}),
            "08": ("level_hidden_group_enable", {"key": "hidden_door"}),
            "26": (
                "char_random_target_attribute",
                {
                    **selector,
                    "cnt": 3,
                    "addition@attack_speed": 100,
                    "multiplier@def": 0.5,
                    "addition@magic_resistance": 25,
                },
            ),
            "27": ("level_hidden_group_enable", {"key": "box_1"}),
            "28": ("level_hidden_group_enable", {"key": "box_3"}),
            "29": ("level_hidden_group_enable", {"key": "hidden_window"}),
        }
        for suffix, effect in expected.items():
            with self.subTest(fragment=suffix):
                effects, _, _ = compile_effects(
                    catalog.data["extensions"]["exploration"],
                    {"fragment": {"active_buffs": [f"rogue_4_fragment_F_{suffix}"]}},
                    [{"base_id": "char_a"}],
                    None,
                    catalog.data,
                    [],
                    "ro4_n_1_1",
                )
                self.assertIn(
                    effect,
                    [(item["key"], _bb(item)) for item in effects["outer_buffs"]],
                )

    def test_carrier_limits_apply_to_specs_and_frozen_entries(self):
        catalog = _fake_catalog()
        topic = get_topic(ID)
        ext = catalog.data["extensions"]["exploration"]
        ids = ["a", "b", "c", "d"]
        operators = [{"base_id": key} for key in ids]
        for overloaded in (False, True):
            fragment = {"carry_operators": ids[:3], "is_weight_limit": overloaded}

            def compile_entry():
                return compile_effects(
                    ext,
                    {"fragment": fragment},
                    operators,
                    None,
                    catalog.data,
                    [],
                    "ro4_n_1_1",
                )[1]

            entry = compile_entry()
            self.assertEqual(entry["fragment_carry_operator_indices"], [0, 1, 2])
            self.assertFalse(
                topic.validate_frozen_entry({"topic_entry": entry}, catalog)
            )
            entry["fragment_carry_operator_indices"].append(3)
            errors = topic.validate_frozen_entry({"topic_entry": entry}, catalog)
            self.assertEqual(
                errors[0]["path"],
                "/roguelike/topic_entry/fragment_carry_operator_indices",
            )
            fragment["carry_operators"] = ids
            with self.assertRaisesRegex(ConfigurationError, "最多 3 名") as error:
                compile_entry()
            self.assertEqual(error.exception.path, "/topic/fragment/carry_operators")
            for invalid in (["a", "a"], ["missing"]):
                fragment["carry_operators"] = invalid
                with self.assertRaises(ConfigurationError):
                    compile_entry()

    def test_initial_fragment_bonus_is_exploration_only(self):
        catalog = _fake_catalog()
        ext = catalog.data["extensions"]["exploration"]
        tree = ext["common_development"]["developments"]
        tree["bones"] = dict(
            buffName="土石遗骨",
            frontNodeId=["rogue_4_outbuff_1"],
            buffDisplayInfo=[dict(displayType="display_bat_conceive", displayNum=1)],
        )

        def compile_entry(nodes, fragment):
            return compile_effects(
                ext,
                dict(exploration=dict(developments=nodes), fragment=fragment),
                [],
                None,
                catalog.data,
                [],
                "ro4_n_1_1",
            )

        with self.assertRaisesRegex(ConfigurationError, "缺少前置"):
            compile_entry(["bones"], {})
        for fragment in ({}, {"count": 0}, {"count": 5}):
            nodes = ["rogue_4_outbuff_1"]
            before, meta, _ = compile_entry(nodes, fragment)
            after, changed, _ = compile_entry(nodes + ["bones"], fragment)
            self.assertEqual(changed, meta)
            self.assertEqual(
                changed, {"fragment_count": fragment["count"]} if fragment else {}
            )
            self.assertEqual(before["outer_buffs"], after["outer_buffs"])
            self.assertTrue(
                any(
                    row.get("kind") == "exploration_only" for row in after["provenance"]
                )
            )

    def test_calamity_requires_matching_map_action_and_hidden_spike(self):
        catalog = _fake_catalog()
        ext = catalog.data["extensions"]["exploration"]
        token = dict(
            alias="trap_760_skztzs#2",
            hidden=True,
            inst=dict(characterKey="trap_760_skztzs"),
        )
        action = dict(hiddenGroup="calamity", actionType=6, key=token["alias"])
        details = dict(
            geometry=dict(predefines=dict(tokenInsts=[token])),
            waves=[dict(fragments=[dict(actions=[action])])],
        )
        for phase in "abc":

            def buffs(data):
                effects, _, _ = compile_effects(
                    ext,
                    dict(disasters=["rogue_4_disaster_1_" + phase]),
                    [],
                    None,
                    catalog.data,
                    [],
                    "ro4_n_1_1",
                    map_details=data,
                )
                return effects["outer_buffs"]

            baseline = buffs(None)
            enabled = buffs(details)
            self.assertEqual(enabled[:-1], baseline)
            self.assertEqual(enabled[-1]["key"], "level_hidden_group_enable")
            self.assertEqual(_bb(enabled[-1])["key"], "calamity")
            self.assertEqual(buffs(dict(details, waves=[])), baseline)
            self.assertEqual(buffs(dict(details, geometry={})), baseline)

    def test_boss_effects_follow_actual_map_and_grade(self):
        catalog = _fake_catalog()
        ext = catalog.data["extensions"]["exploration"]
        for threshold, enemy in [
            (13, "enemy_2082_skzdd"),
            (14, "enemy_2081_skztxs"),
            (15, "enemy_2083_skzhg"),
        ]:
            for grade in (threshold - 1, threshold, 18):
                effects, _, _ = compile_effects(
                    ext,
                    dict(exploration=dict(grade=grade, normal_zone_visits=1)),
                    [],
                    None,
                    catalog.data,
                    [],
                    "boss",
                    map_details=dict(
                        enemy_references=[dict(id=enemy)],
                        geometry={"branches": {"spawn_skzddd_hard": {}}},
                    ),
                )
                targeted = [
                    r
                    for r in effects["outer_buffs"]
                    if _bb(r).get("selector.enemy")
                    in {"enemy_2082_skzdd", "enemy_2081_skztxs", "enemy_2083_skzhg"}
                ]
                self.assertEqual(len(targeted), int(grade >= threshold))
                if not targeted:
                    continue
                values = _bb(targeted[0])
                self.assertEqual(values["selector.enemy"], enemy)
                if threshold == 13:
                    self.assertEqual(
                        targeted[0]["key"], "enemy_skill_blackboard_assign"
                    )
                    self.assertEqual(values["skill_name"], "SpawnToken_S2")
                    self.assertEqual(values["key"], "branch_id")
                    self.assertEqual(values["value_str"], "spawn_skzddd_hard")
                else:
                    self.assertEqual(values["key"], "enemy_max_hp_down")
                    self.assertEqual(values["max_hp"], 1.5 if threshold == 14 else 2.0)

    def test_portal_relics_count_owned_but_only_apply_in_portals(self):
        catalog = _fake_catalog()
        catalog.data["theme_inputs"]["gameConst"] = {
            "portalZones": ["zone_portal_normal_1"]
        }
        secrets = [
            dict(id=name, layer=1, features=[dict(key="layer_portal_change_layer")])
            for name in ("a", "b")
        ]
        book = dict(
            id="book",
            layer=1,
            features=[
                dict(
                    key="layer_relic_owned",
                    blackboard=[dict(key="sub_type", valueStr="SECRET")],
                )
            ],
        )
        other = dict(id="other", layer=1, features=[])
        for zone, expected in [
            ("zone_1", ["book", "other"]),
            ("zone_portal_normal_1", ["a", "b", "book", "other"]),
        ]:
            entry = {"random_targets": [{"relic_index": 3}]}
            selected, _ = battle_relics(
                [*secrets, book, other], entry, {"zone_id": zone}, catalog.data
            )
            self.assertEqual([row["id"] for row in selected], expected)
            self.assertEqual(selected[-2]["layer"], 2)
            self.assertEqual(
                entry["random_targets"][0]["relic_index"], len(selected) - 1
            )
        self.assertEqual(book["layer"], 1)
        entry = {"random_targets": []}
        self.assertEqual(battle_relics([book], entry, {}, catalog.data)[0], [])
        with self.assertRaisesRegex(ConfigurationError, "指定当前区域"):
            battle_relics(secrets, entry, {}, catalog.data)

    def test_era_withdrawal_modifier_belongs_only_to_demon_king(self):
        catalog = _fake_catalog()
        ext = catalog.data["extensions"]["exploration"]
        for groups in ((2,), (8,), (2, 8)):
            for phase in "abc":
                effects, _, _ = compile_effects(
                    ext,
                    {"disasters": [f"rogue_4_disaster_{n}_{phase}" for n in groups]},
                    [],
                    None,
                    catalog.data,
                    [],
                    "ro4_n_1_1",
                )
                keys = [_bb(r).get("key") for r in effects["outer_buffs"]]
                self.assertEqual(
                    keys.count("rogue_4_disaster_buff_8"), int(2 in groups)
                )
                self.assertEqual(keys.count("enemy_atk_down"), int(2 in groups))

    def test_emergency_special_stage_uses_catalog_category(self):
        catalog = _fake_catalog()
        sid = "ro4_e_t_2"
        catalog.data["stage_selection"]["entries"][sid] = {"category": "t"}
        effects, _, _ = compile_effects(
            catalog.data["extensions"]["exploration"],
            {},
            [],
            None,
            catalog.data,
            [],
            sid,
        )
        hints = get_topic(ID).effect_hints(
            {}, catalog, {}, ({}, {"rules": effects["provenance"]}), None
        )
        self.assertEqual(hints[0]["code"], "cli.special_stage")

    def test_sarkaz_uses_nested_nodes_and_accepts_one_predecessor(self):
        raw = _fake_topic_raw()
        nodes = raw["customizeData"]["rl04"]["commonDevelopment"]["developments"]
        first, second = "rogue_4_outbuff_1", "rogue_4_outbuff_2"
        nodes["other"] = {**nodes[first], "buffId": "other"}
        nodes[second]["frontNodeId"] = [first, "other"]
        ext = rogue_4_extensions(raw)["exploration"]
        effects, _, _ = compile_effects(
            ext,
            {"exploration": {"developments": [first, second]}},
            [{"base_id": "char_a"}],
            None,
            _fake_catalog().data,
            [],
            "ro4_n_1_1",
        )
        attrs = [
            _bb(row)
            for row in effects["outer_buffs"]
            if row["key"] == "char_attribute_mul"
        ]
        self.assertIn({"max_hp": 0.01, "def": 0.01}, attrs)
        with self.assertRaisesRegex(ConfigurationError, "缺少前置节点"):
            compile_effects(
                ext,
                {"exploration": {"developments": [second]}},
                [{"base_id": "char_a"}],
                None,
                _fake_catalog().data,
                [],
                "ro4_n_1_1",
            )

    def test_development_tree_and_band_upgrades(self):
        catalog = _fake_catalog()
        ext = catalog.data["extensions"]["exploration"]
        operators = [{"base_id": "char_a"}]

        with self.assertRaises(ConfigurationError):
            compile_effects(
                ext,
                {"exploration": {"grade": 0, "developments": ["rogue_4_outbuff_2"]}},
                operators,
                None,
                catalog.data,
                [],
                "ro4_n_1_1",
            )

        for gate_id, (base_num, target_num) in GATES.items():
            grade = {
                "rogue_4_difficulty_1": 3,
                "rogue_4_difficulty_2": 6,
                "rogue_4_difficulty_3": 9,
            }[gate_id]
            squad = {"id": f"rogue_4_band_{base_num}", "layer": 1, "features": []}
            _, _, upgraded = compile_effects(
                ext,
                {
                    "exploration": {
                        "grade": grade,
                        "normal_zone_visits": 1,
                        "developments": [gate_id],
                    }
                },
                operators,
                copy.deepcopy(squad),
                catalog.data,
                [],
                "ro4_n_1_1",
            )
            self.assertEqual(upgraded["id"], f"rogue_4_band_{target_num}")

    def test_escort_upgrade(self):
        catalog = _fake_catalog()
        ext = catalog.data["extensions"]["exploration"]
        key = "rogue_4_outbuff_70"
        ext["common_development"]["developments"][key] = {
            "frontNodeId": [],
            "buffDisplayInfo": [],
        }
        for base in (14, 15, 24, 1):
            for selected in ([], [key]):
                with self.subTest(base=base, selected=selected):
                    changed = bool(selected) and base in (14, 15)
                    effects, _, squad = compile_effects(
                        ext,
                        {"exploration": {"developments": selected}},
                        [{"base_id": "char_a"}],
                        {"id": f"rogue_4_band_{base}", "layer": 2, "features": []},
                        catalog.data,
                        [],
                        "ro4_n_1_1",
                    )
                    self.assertEqual(
                        squad["id"], f"rogue_4_band_{24 if changed else base}"
                    )
                    self.assertEqual(squad["layer"], 2)
                    self.assertEqual(
                        str(effects["provenance"]).count("升至二阶"), int(changed)
                    )

    def test_relic_upgrade_and_conflict(self):
        catalog = _fake_catalog()
        ext = catalog.data["extensions"]["exploration"]
        upgraded, changes = resolve_relics(
            [{"id": "rogue_4_relic_test_0", "layer": 1, "features": []}],
            ext,
            3,
            catalog.data,
        )
        self.assertEqual(upgraded[0]["id"], "rogue_4_relic_test_3")
        self.assertEqual(len(changes), 1)

        with self.assertRaises(ConfigurationError):
            resolve_relics(
                [
                    {"id": "rogue_4_relic_test_0", "layer": 1, "features": []},
                    {"id": "rogue_4_relic_test_3", "layer": 1, "features": []},
                ],
                ext,
                3,
                catalog.data,
            )

    def test_duel_node_type_and_variant_selection(self):
        topic = get_topic(ID)
        catalog = _fake_catalog()
        duel_cfg = {
            "schema": ENTRY_SCHEMA,
            "material_version": "test-version",
            "topic_id": ID,
            "stage_id": "ro4_duel_1",
            "operators": [{"id": "char_a", "skill_index": 0}],
            "roguelike": {
                "seed": 1,
                "hp": 8,
                "max_hp": 8,
                "shield": 0,
                "gold": 6,
                "remain_population": 6,
                "relics": [],
                "squad": None,
                "topic_options": {"exploration": {"grade": 0}},
            },
        }
        # Verify expand uses duel node type 262144 and variant replaces level_id
        from unittest.mock import patch

        with patch(
            "arkrogue.spec.topics.shared.operator_input",
            return_value={"id": "char_a", "base_id": "char_a", "skill_id": None},
        ):
            compiled_duel, _, duel_meta = topic.expand(
                duel_cfg, catalog, stage_details=None
            )
            self.assertEqual(compiled_duel["stage"]["node_type"], 262144)
            self.assertFalse(duel_meta["auto_variant"])

            var_cfg = copy.deepcopy(duel_cfg)
            var_cfg["stage_id"] = "ro4_n_1_1"
            auto, _, meta = topic.expand(var_cfg, catalog, stage_details=None)
            self.assertTrue(auto["stage"]["level_id"].endswith("_r2"))
            summary = topic.summarize(var_cfg, catalog, (auto, meta), [])
            self.assertEqual(summary["variant"], 2)
            self.assertTrue(summary["auto_variant"])
            var_cfg["roguelike"]["topic_options"]["variant"] = 0
            original, _, meta = topic.expand(var_cfg, catalog, stage_details=None)
            self.assertEqual(
                original["stage"]["level_id"],
                catalog.data["stages"]["ro4_n_1_1"]["levelId"],
            )
            self.assertFalse(meta["auto_variant"])
            var_cfg["roguelike"]["topic_options"]["variant"] = 1
            compiled_var, _, meta = topic.expand(var_cfg, catalog, stage_details=None)
            self.assertTrue(compiled_var["stage"]["level_id"].endswith("_r1"))
            self.assertEqual(meta["variant"], 1)

    def test_exploration_catalog_rows_expose_grade_and_gate_metadata(self):
        topic = get_topic(ID)
        catalog = _fake_catalog()
        raw = _fake_topic_raw()
        for row in raw["customizeData"]["rl04"]["difficulties"]:
            row["leftOverweightDesc"] = "轻松" if row["grade"] < 5 else "标准"
            row["relicDevLevel"] = "实在的" if row["grade"] < 3 else "巧思的"
            row["buffDesc"] = ["测试加成"] if row["grade"] == 3 else []
        ext = rogue_4_extensions(raw)
        data = {**catalog.data, "extensions": ext}
        enriched = Catalog(MappingProxyType(data), catalog.sha256)

        rows = topic.catalog_rows("exploration", enriched)
        self.assertEqual(rows["grades"][0]["overweight_tier"], "轻松")
        self.assertEqual(rows["grades"][3]["relic_dev_level"], "巧思的")
        self.assertEqual(rows["grades"][3]["buff_desc"], ["测试加成"])
        by_dev = {item["id"]: item for item in rows["developments"]}
        self.assertIsNone(by_dev["rogue_4_outbuff_1"]["enable_grade"])
        self.assertEqual(by_dev["rogue_4_difficulty_1"]["enable_grade"], 3)
        by_frag = {item["id"]: item for item in rows["fragment_buffs"]}
        self.assertEqual(by_frag["rogue_4_fragment_F_06"]["status_tag"], "仅结算")
        for n in (1, 5, 7, 8, 26, 27, 28, 29):
            self.assertIsNone(by_frag[f"rogue_4_fragment_F_{n:02d}"]["status_tag"])

    def test_brief_modifiers_for_fragment_carrier_and_inspiration(self):
        from arkrogue.spec.brief_panels import _modifiers

        base = _fake_catalog().data
        relics = dict(base["relics"])
        relics["rogue_4_relic_curse_5"] = {
            "id": "rogue_4_relic_curse_5",
            "name": "未叙魔王残片",
            "buffs": [
                {
                    "key": "global_buff_normal",
                    "blackboard": [
                        {
                            "key": "key",
                            "value": 0.0,
                            "valueStr": "modify_fragment_carry_char_attribute[atk]",
                        },
                        {"key": "atk", "value": -0.3, "valueStr": None},
                        {
                            "key": "selector.profession",
                            "value": 0.0,
                            "valueStr": "warrior|sniper",
                        },
                    ],
                }
            ],
            "usage": "",
        }
        relics["rogue_4_relic_fight_9"] = {
            "id": "rogue_4_relic_fight_9",
            "name": "私人巫术终端",
            "buffs": [
                {
                    "key": "char_attribute_add",
                    "blackboard": [
                        {"key": "attack_speed", "value": 35.0, "valueStr": None},
                        {
                            "key": "condition_key",
                            "value": 0.0,
                            "valueStr": "FULLSTOMACH",
                        },
                        {
                            "key": "condition_value",
                            "value": 0.0,
                            "valueStr": "true",
                        },
                    ],
                }
            ],
            "usage": "",
        }
        relics["rogue_4_relic_fight_10"] = {
            "id": "rogue_4_relic_fight_10",
            "name": "原始痕迹",
            "buffs": [
                {
                    "key": "char_attribute_add",
                    "blackboard": [
                        {"key": "cost", "value": -6.0, "valueStr": None},
                        {
                            "key": "condition_key",
                            "value": 0.0,
                            "valueStr": "FULLSTOMACH",
                        },
                        {
                            "key": "condition_value",
                            "value": 0.0,
                            "valueStr": "false",
                        },
                    ],
                }
            ],
            "usage": "",
        }
        squads = dict(base["squads"])
        squads["rogue_4_band_24"] = {
            "id": "rogue_4_band_24",
            "name": "魂灵护送分队",
            "buffs": [
                {
                    "key": "char_attribute_add",
                    "blackboard": [
                        {"key": "respawn_time", "value": -12.0, "valueStr": None},
                        {
                            "key": "condition_key",
                            "value": 0.0,
                            "valueStr": "FULLSTOMACH",
                        },
                        {
                            "key": "condition_value",
                            "value": 0.0,
                            "valueStr": "true",
                        },
                    ],
                }
            ],
            "band_ref": {"bandLevel": 1, "itemId": "rogue_4_band_24"},
        }
        catalog = Catalog(
            MappingProxyType({**base, "relics": relics, "squads": squads}),
            "0" * 64,
        )

        # 未勾选灵感、无负荷干员：仅原始痕迹生效，无 skipped
        skipped = set()
        rogue_off = {
            "topic_id": ID,
            "squad": {"id": "rogue_4_band_24", "layer": 1},
            "relics": [
                {"id": "rogue_4_relic_curse_5", "layer": 1},
                {"id": "rogue_4_relic_fight_9", "layer": 1},
                {"id": "rogue_4_relic_fight_10", "layer": 1},
            ],
            "topic_entry": {"has_inspiration": False},
        }
        mods_off = list(_modifiers(rogue_off, catalog, skipped))
        self.assertEqual(skipped, set())
        self.assertEqual(len(mods_off), 1)
        self.assertEqual(mods_off[0][4], {"cost": -6.0})

        # 勾选灵感 + 指定 0 号槽位为负荷干员：残片 + 终端 + 魂灵护送分队生效，无 skipped
        skipped_on = set()
        rogue_on = {
            **rogue_off,
            "topic_entry": {
                "has_inspiration": True,
                "fragment_carry_operator_indices": [0],
            },
        }
        mods_on = list(_modifiers(rogue_on, catalog, skipped_on))
        self.assertEqual(skipped_on, set())
        stats_list = [m[4] for m in mods_on]
        self.assertIn({"atk": -0.3}, stats_list)
        self.assertIn({"attack_speed": 35.0}, stats_list)
        self.assertIn({"respawn_time": -12.0}, stats_list)
        carrier_mod = next(m for m in mods_on if m[4] == {"atk": -0.3})
        self.assertEqual(carrier_mod[1]["slot_indices"], {0})


if __name__ == "__main__":
    unittest.main()
