"""Unit tests for general per-fragment random spawn selection and compilation."""

import unittest

from arkrogue.spec.random_spawns import (
    analyze_stage_spawns,
    random_spawn_groups,
    compile_spawn_actions,
    spawn_analysis_from_details,
)
from arkrogue.spec.battle_configuration import ConfigurationError
from arkrogue.spec.topics.shared import _entry_random_spawns, compile_entry_state
from tests.cli.test_spec_adapter import fixture_spec, inspect_spec, rules_catalog


def _action(
    key,
    *,
    rg="",
    rp="",
    count=1,
    action_type=0,
    route_index=0,
    delay=0.0,
    hidden_group=None,
):
    return {
        "actionType": action_type,
        "key": key,
        "randomSpawnGroupKey": rg,
        "randomSpawnGroupPackKey": rp,
        "count": count,
        "routeIndex": route_index,
        "preDelay": delay,
        "hiddenGroup": hidden_group,
    }


def _stage_details(fragments, *, routes=None, hidden_groups=None, enemies=None):
    return {
        "enemies": enemies
        or [
            {"id": "enemy_a", "name": "敌人甲"},
            {"id": "enemy_b", "name": "敌人乙"},
            {"id": "enemy_c", "name": "敌人丙"},
        ],
        "devices": [
            {
                "id": "trap_demo_device",
                "alias": "trap_demo_device#1",
                "name": "示例装置",
            }
        ],
        "events": [],
        "box_candidates": [],
        "hidden_groups": hidden_groups or {},
        "waves": [{"fragments": [{"actions": list(actions)} for actions in fragments]}],
        "geometry": {
            "routes": routes
            or [
                {"startPosition": {"row": 7, "col": 1}},
                {"startPosition": {"row": 0, "col": 1}},
            ],
            "extraRoutes": [],
            "mapData": {"map": [[0] * 10 for _ in range(8)]},
            "predefines": {
                "tokenInsts": [
                    {
                        "alias": "trap_demo_device#1",
                        "position": {"row": 3, "col": 4},
                    }
                ]
            },
        },
    }


class RandomSpawnsTests(unittest.TestCase):
    def test_preview_retains_fixed_ids_without_offering_them_as_random_choices(self):
        from arkrogue.spec.topics.stage_view import stage_summary

        details = _stage_details([[_action("enemy_2002_bearmi")]])
        details["enemies"] = []
        details["events"] = [
            {
                "id": "0:0:0",
                "enemy_id": "enemy_2002_bearmi",
                "special": True,
                "special_selectable": False,
            }
        ]
        preview = stage_summary(details)
        self.assertEqual(preview["events"], [])
        self.assertEqual(
            spawn_analysis_from_details(preview), analyze_stage_spawns(details)
        )
        self.assertEqual(stage_summary(preview), preview)

    def test_preview_preserves_pack_members_in_selectable_special_group(self):
        from arkrogue.spec.topics.stage_view import stage_summary

        key = "enemy_2002_bearmi"
        details = _stage_details(
            [[_action(key, rg="group", rp="pack"), _action(key, rp="pack")]]
        )
        details["enemies"] = []
        details["events"] = [
            {
                "id": f"0:0:{i}",
                "enemy_id": key,
                "special": True,
                "special_selectable": i == 0,
            }
            for i in range(2)
        ]
        analysis = spawn_analysis_from_details(stage_summary(details))
        self.assertEqual(analysis["special_event_ids"], ["0:0:0", "0:0:1"])
        self.assertEqual(analysis["fixed_special_event_ids"], [])

    def test_fixed_special_selection_preserves_original_schedule(self):
        fixed = "0:0:0"
        key = "enemy_2002_bearmi"
        full = _stage_details(
            [
                [
                    _action(key),
                    _action(key, hidden_group="off"),
                    _action(key, action_type=6),
                ]
            ],
            hidden_groups={"off": False},
        )
        summary = {
            "events": [
                {"id": fixed, "special": True, "special_selectable": False},
                {"id": "0:0:1", "special": True, "special_selectable": False},
            ],
            "mixed_special_slots": {"0:0:1": "0:0:mix"},
        }
        for details in (full, summary):
            with self.subTest(waves="waves" in details):
                analysis = spawn_analysis_from_details(details)
                self.assertEqual(analysis["fixed_special_event_ids"], [fixed])
                for events in ([], [fixed]):
                    self.assertEqual(
                        compile_spawn_actions(
                            analysis, special_events=events, random_selections={}
                        ),
                        ([], []),
                    )
                with self.assertRaisesRegex(ConfigurationError, "出场动作重复"):
                    compile_spawn_actions(
                        analysis, special_events=[fixed, fixed], random_selections={}
                    )
                with self.assertRaisesRegex(
                    ConfigurationError,
                    "混合随机组" if details is summary else "不属于当前关卡",
                ):
                    compile_spawn_actions(
                        analysis, special_events=["0:0:1"], random_selections={}
                    )

    def test_scans_pack_action_trap_slots_and_filters_boxes_specials_singletons(self):
        details = _stage_details(
            [
                # fragment 0: box + special + single-option pseudo-random (all ignored)
                [
                    _action("", rg="t1", action_type=6),
                    _action("trap_323_shsbox#1", rg="t1", action_type=6),
                    _action("", rg="s1", action_type=13),
                    _action("enemy_2001_duckmi", rg="s1", action_type=0),
                    _action("enemy_a", rg="only_one", count=2),
                ],
                # fragment 1: pack slot g1 (with follow-up actions) + route-disambiguated n1 + trap f1
                [
                    _action("enemy_a", rg="g1", rp="p1", count=2, delay=5.0),
                    _action("enemy_a", rg="", rp="p1", count=3, delay=10.0),
                    _action("enemy_b", rg="g1", rp="p2", count=4, delay=5.0),
                    _action("enemy_c", rg="n1", count=2, route_index=0, delay=12.0),
                    _action("enemy_c", rg="n1", count=2, route_index=1, delay=12.0),
                    _action("", rg="f1", action_type=13, delay=0.0),
                    _action(
                        "trap_demo_device#1",
                        rg="f1",
                        action_type=6,
                        count=1,
                        delay=0.0,
                    ),
                ],
            ]
        )
        slots = random_spawn_groups(details)
        self.assertEqual([s["id"] for s in slots], ["0:1:g1", "0:1:n1", "0:1:f1"])

        g1, n1, f1 = slots
        self.assertEqual(g1["kind"], "pack")
        self.assertEqual(
            [(o["id"], o["label"], o["action_ids"]) for o in g1["options"]],
            [
                ("pack:p1", "敌人甲 ×5", ["0:1:0", "0:1:1"]),
                ("pack:p2", "敌人乙 ×4", ["0:1:2"]),
            ],
        )

        self.assertEqual(n1["kind"], "action")
        self.assertEqual(
            [(o["id"], o["label"]) for o in n1["options"]],
            [
                ("0:1:3", "敌人丙 ×2 · (7,1)上侧"),
                ("0:1:4", "敌人丙 ×2 · (0,1)下侧"),
            ],
        )

        self.assertEqual(
            [(o["id"], o["label"]) for o in f1["options"]],
            [
                ("0:1:5", "不刷新"),
                ("0:1:6", "装置：示例装置 (3,4)"),
            ],
        )

    def test_entry_random_spawns_compiles_enable_and_disable_actions(self):
        details = _stage_details(
            [
                [
                    _action("enemy_a", rg="g1", rp="p1", count=2),
                    _action("enemy_a", rg="", rp="p1", count=3),
                    _action("enemy_b", rg="g1", rp="p2", count=4),
                    _action("enemy_sheep", rg="n1", count=2, route_index=0),
                    _action("enemy_sheep", rg="n1", count=2, route_index=1),
                ]
            ]
        )
        compiled = _entry_random_spawns(
            {"stage_id": "ro6_x", "selections": {"0:0:g1": "pack:p1"}},
            "ro6_x",
            lambda _: details,
        )
        self.assertEqual(
            compiled,
            {
                "stage_id": "ro6_x",
                "enable_actions": ["0:0:0", "0:0:1"],
                "disable_actions": ["0:0:2"],
            },
        )

        with self.assertRaisesRegex(ConfigurationError, "属于其他地图"):
            _entry_random_spawns(
                {"stage_id": "other", "selections": {"0:0:g1": "pack:p1"}},
                "ro6_x",
                lambda _: details,
            )
        with self.assertRaisesRegex(ConfigurationError, "不属于当前关卡"):
            _entry_random_spawns(
                {"stage_id": "ro6_x", "selections": {"0:0:missing": "pack:p1"}},
                "ro6_x",
                lambda _: details,
            )
        with self.assertRaisesRegex(ConfigurationError, "不存在分支"):
            _entry_random_spawns(
                {"stage_id": "ro6_x", "selections": {"0:0:g1": "pack:bad"}},
                "ro6_x",
                lambda _: details,
            )

    def test_inspect_spec_emits_hint_and_compiles_random_spawns(self):
        catalog = rules_catalog()
        details = _stage_details(
            [
                [
                    _action("enemy_a", rg="g1", rp="p1", count=2),
                    _action("enemy_b", rg="g1", rp="p2", count=4),
                ]
            ]
        )
        spec = fixture_spec()
        spec["stage"]["id"] = "fixture_stage"
        omitted = inspect_spec(spec, catalog, stage_details=lambda _: details)
        self.assertTrue(omitted["valid"], omitted["errors"])
        self.assertTrue(
            any(
                row["code"] == "cli.random_spawns" and row["path"] == "/random_spawns"
                for row in omitted["hints"]
            )
        )

        spec["random_spawns"] = {
            "stage_id": "fixture_stage",
            "selections": {"0:0:g1": "pack:p2"},
        }
        selected = inspect_spec(spec, catalog, stage_details=lambda _: details)
        self.assertTrue(selected["valid"], selected["errors"])
        self.assertFalse(
            any(row["code"] == "cli.random_spawns" for row in selected["hints"])
        )
        self.assertEqual(
            selected["battle_input"]["roguelike"]["entry"]["random_spawns"],
            {
                "stage_id": "fixture_stage",
                "enable_actions": ["0:0:1"],
                "disable_actions": ["0:0:0"],
            },
        )

    def test_disambiguates_same_name_and_position_variants_by_target_or_branch_id(self):
        details_with_summon = _stage_details(
            [
                [
                    _action(
                        "enemy_demo_clone_a",
                        rg="t3",
                        rp="t3_a",
                        count=13,
                        route_index=0,
                        delay=30.0,
                    ),
                    _action(
                        "enemy_demo_clone_b",
                        rg="t3",
                        rp="t3_b",
                        count=13,
                        route_index=0,
                        delay=30.0,
                    ),
                ]
            ],
            enemies=[
                {
                    "id": "enemy_demo_clone_a",
                    "name": "测试分身",
                    "summon_target_name": "目标甲",
                },
                {
                    "id": "enemy_demo_clone_b",
                    "name": "测试分身",
                    "summon_target_name": "目标乙",
                },
            ],
        )
        slots_summon = random_spawn_groups(details_with_summon)
        self.assertEqual(len(slots_summon), 1)
        self.assertEqual(
            [(o["id"], o["label"]) for o in slots_summon[0]["options"]],
            [
                ("pack:t3_a", "测试分身 ×13 · (7,1)上侧（关联：目标甲）"),
                ("pack:t3_b", "测试分身 ×13 · (7,1)上侧（关联：目标乙）"),
            ],
        )

        details_fallback = _stage_details(
            [
                [
                    _action(
                        "enemy_demo_clone_a",
                        rg="t3",
                        rp="t3_a",
                        count=13,
                        route_index=0,
                        delay=30.0,
                    ),
                    _action(
                        "enemy_demo_clone_b",
                        rg="t3",
                        rp="t3_b",
                        count=13,
                        route_index=0,
                        delay=30.0,
                    ),
                ]
            ],
            enemies=[
                {"id": "enemy_demo_clone_a", "name": "测试分身"},
                {"id": "enemy_demo_clone_b", "name": "测试分身"},
            ],
        )
        slots_fallback = random_spawn_groups(details_fallback)
        self.assertEqual(
            [(o["id"], o["label"]) for o in slots_fallback[0]["options"]],
            [
                ("pack:t3_a", "测试分身 ×13 · (7,1)上侧（t3_a）"),
                ("pack:t3_b", "测试分身 ×13 · (7,1)上侧（t3_b）"),
            ],
        )

    def test_disambiguates_multi_enemy_packs_by_first_spawn_position(self):
        details = _stage_details(
            [
                [
                    _action("enemy_a", rg="t3", rp="t3_a", count=1, route_index=0),
                    _action("enemy_b", rg="", rp="t3_a", count=2, route_index=1),
                    _action("enemy_a", rg="t3", rp="t3_b", count=1, route_index=1),
                    _action("enemy_b", rg="", rp="t3_b", count=2, route_index=0),
                ]
            ]
        )
        slots = random_spawn_groups(details)
        self.assertEqual(len(slots), 1)
        self.assertEqual(
            [(o["id"], o["label"]) for o in slots[0]["options"]],
            [
                ("pack:t3_a", "敌人甲 ×1、敌人乙 ×2 · 敌人甲起点 (7,1)上侧"),
                ("pack:t3_b", "敌人甲 ×1、敌人乙 ×2 · 敌人甲起点 (0,1)下侧"),
            ],
        )

    def test_numbers_multiple_same_group_key_fragments_in_same_wave(self):
        details = _stage_details(
            [
                [
                    _action("enemy_a", rg="g1", rp="a", count=3, delay=5.0),
                    _action("enemy_b", rg="g1", rp="b", count=2, delay=6.0),
                ],
                [
                    _action("enemy_a", rg="g1", rp="a", count=4, delay=25.0),
                    _action("enemy_b", rg="g1", rp="b", count=2, delay=25.0),
                ],
                [
                    _action("enemy_a", rg="g1", rp="a", count=4, delay=15.0),
                    _action("enemy_b", rg="g1", rp="b", count=2, delay=15.0),
                ],
            ]
        )
        slots = random_spawn_groups(details)
        self.assertEqual(
            [s["label"] for s in slots],
            [
                "第 1 波 · 第 1 段（片段内 +5s）随机出怪",
                "第 1 波 · 第 2 段（片段内 +25s）随机出怪",
                "第 1 波 · 第 3 段（片段内 +15s）随机出怪",
            ],
        )

    def test_mixed_special_group_owned_by_random_spawns_and_isolated_from_special_enemies(
        self,
    ):
        details = _stage_details(
            [
                # Fragment 0: mixed pack (special enemy + normal enemies in same pack)
                [
                    _action("enemy_2085_skzjxd", rg="g1", rp="a1", count=1),
                    _action("enemy_a", rg="", rp="a1", count=2),
                    _action("enemy_b", rg="g1", rp="a2", count=1),
                    _action("enemy_2085_skzjxd", rg="", rp="a2", count=1),
                ],
                # Fragment 1: pure special random group + fixed special enemy
                [
                    _action("", rg="s1", action_type=13, count=1),
                    _action("enemy_2001_duckmi", rg="s1", count=1),
                    _action("enemy_2002_bearmi", rg="", count=1),
                ],
                # Fragment 2: unsupported actionType in random group
                [
                    _action("enemy_a", rg="u1", action_type=99, count=1),
                    _action("enemy_b", rg="u1", action_type=0, count=1),
                ],
            ]
        )
        analysis = analyze_stage_spawns(details)
        self.assertEqual(analysis["special_event_ids"], ["0:1:1"])
        self.assertEqual(analysis["fixed_special_event_ids"], ["0:1:2"])
        self.assertEqual(
            analysis["mixed_special_slots"], {"0:0:0": "0:0:g1", "0:0:3": "0:0:g1"}
        )
        self.assertEqual([s["id"] for s in analysis["slots"]], ["0:0:g1"])
        self.assertEqual([g["id"] for g in analysis["unsupported_groups"]], ["0:2:u1"])

        # Default compile: disables only pure special event 0:1:1, leaves mixed group untouched
        catalog = rules_catalog()
        compiled = compile_entry_state(
            {"char_buffs": []},
            [],
            [],
            catalog,
            "ro6_mixed",
            stage_details=lambda _: details,
        )
        self.assertEqual(
            compiled["random_spawns"],
            {
                "stage_id": "ro6_mixed",
                "enable_actions": [],
                "disable_actions": ["0:1:1"],
            },
        )

        # Misplacing mixed-group special enemy in special_enemies is rejected with slot hint
        with self.assertRaises(ConfigurationError) as ctx:
            compile_entry_state(
                {
                    "char_buffs": [],
                    "special_enemies": {"stage_id": "ro6_mixed", "events": ["0:0:0"]},
                },
                [],
                [],
                catalog,
                "ro6_mixed",
                stage_details=lambda _: details,
            )
        self.assertIn("0:0:g1", str(ctx.exception))

    def test_dlc1_afterglow_explorer_relics_hint_is_non_blocking(self):
        catalog = rules_catalog()
        catalog.data["relics"]["rogue_6_relic_final_7"] = {
            "id": "rogue_6_relic_final_7",
            "name": "谒日之祈",
            "usage": "开启探险者",
        }
        catalog.data["relics"]["rogue_6_relic_final_9"] = {
            "id": "rogue_6_relic_final_9",
            "name": "破碎噩兆",
            "usage": "探险者重新出现",
        }
        catalog.data["relics"]["rogue_6_relic_final_8"] = {
            "id": "rogue_6_relic_final_8",
            "name": "祭日之契",
            "usage": "不再出现探险者，再部署时间+50%",
        }
        details = _stage_details([])
        details["hidden_token_ids"] = ["trap_344_shadvr", "trap_348_shadvr2"]
        spec = fixture_spec()
        spec["stage"]["id"] = "fixture_stage"
        result = inspect_spec(spec, catalog, stage_details=lambda _: details)
        self.assertTrue(result["valid"], result["errors"])
        self.assertTrue(
            any(row["code"] == "cli.dlc1_explorer_relics" for row in result["hints"])
        )

    def test_merges_linked_pack_slots_within_same_wave_without_merging_same_group_key(
        self,
    ):
        details = _stage_details(
            [
                # Paired duel-style fragments with distinct group_keys and identical pack_keys
                [
                    _action("enemy_a", rg="g1", rp="r1", count=1, route_index=0),
                    _action("enemy_b", rg="g1", rp="r2", count=1, route_index=0),
                ],
                [
                    _action("enemy_c", rg="g2", rp="r1", count=1, route_index=1),
                    _action("enemy_a", rg="g2", rp="r2", count=1, route_index=1),
                ],
                # Separate fragments with same group_key (must NOT merge)
                [
                    _action("enemy_a", rg="dup", rp="p1", count=1, route_index=0),
                    _action("enemy_b", rg="dup", rp="p2", count=1, route_index=0),
                ],
                [
                    _action("enemy_a", rg="dup", rp="p1", count=2, route_index=1),
                    _action("enemy_b", rg="dup", rp="p2", count=2, route_index=1),
                ],
            ]
        )
        slots = random_spawn_groups(details)
        self.assertEqual([s["id"] for s in slots], ["0:0:g1+g2", "0:2:dup", "0:3:dup"])
        merged = slots[0]
        self.assertEqual(
            [(o["id"], o["label"], o["action_ids"]) for o in merged["options"]],
            [
                ("pack:r1", "敌人甲 ×1、敌人丙 ×1", ["0:0:0", "0:1:0"]),
                ("pack:r2", "敌人乙 ×1、敌人甲 ×1", ["0:0:1", "0:1:1"]),
            ],
        )

    def test_extract_map_preview_uses_css_compatible_tile_codes(self):
        from arkrogue.materials.catalog.battle_details import extract_map_preview

        geometry = {
            "mapData": {
                "map": [[0, 1, 2], [3, 4, 5]],
                "tiles": [
                    {"tileKey": "tile_start", "heightType": 0},
                    {"tileKey": "tile_road", "heightType": 0},
                    {"tileKey": "tile_wall", "heightType": 1},
                    {"tileKey": "tile_end", "heightType": 0},
                    {"tileKey": "tile_hole", "heightType": 0},
                    {"tileKey": "tile_forbidden", "heightType": 1},
                ],
            }
        }
        preview = extract_map_preview(geometry)
        self.assertEqual(preview, {"rows": 2, "cols": 3, "grid": ["SRW", "EHX"]})


if __name__ == "__main__":
    unittest.main()
