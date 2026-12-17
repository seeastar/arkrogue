"""Client-free unit tests for Blackflow weather group selection and validation."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from arkrogue import ArkRogue
from arkrogue.spec.topics.rogue_6.blackflow import (
    BLACKFLOW_HOUND_ID,
    already_enabled_groups,
    blackflow_stage_groups,
    resolve_blackflow_group,
    scan_blackflow_candidates,
)
from arkrogue.spec.topics.rogue_6.effects import compile_background
from arkrogue.spec.topics.rogue_6.summary import summarize
from arkrogue.spec.topics.rogue_6.topic import requires_stage_details
from tests.cli.test_spec_adapter import fixture_spec, rules_catalog


def _action(
    key,
    *,
    hidden_group=None,
    count=1,
    route_index=0,
    use_extra=False,
    action_type=0,
):
    return {
        "actionType": action_type,
        "managedByScheduler": True,
        "key": key,
        "hiddenGroup": hidden_group,
        "count": count,
        "routeIndex": route_index,
        "useExtraRoute": use_extra,
    }


def _stage_details(actions, *, routes=None, extra_routes=None, runes=None, tags=()):
    return {
        "waves": [{"fragments": [{"actions": list(actions)}]}],
        "geometry": {
            "routes": [{}] if routes is None else routes,
            "extraRoutes": [] if extra_routes is None else extra_routes,
            "runes": [] if runes is None else runes,
            "mapData": {"tags": list(tags)},
        },
    }


class BlackflowWeatherTests(unittest.TestCase):
    def test_scan_filters_invalid_routes_counts_and_action_types(self):
        details = _stage_details(
            [
                _action(
                    BLACKFLOW_HOUND_ID, hidden_group="g_ok", count=2, route_index=0
                ),
                _action(
                    BLACKFLOW_HOUND_ID,
                    hidden_group="g_extra",
                    count=3,
                    route_index=1,
                    use_extra=True,
                ),
                _action(
                    BLACKFLOW_HOUND_ID,
                    hidden_group="g_bad_route",
                    count=5,
                    route_index=9,
                ),
                _action(
                    BLACKFLOW_HOUND_ID,
                    hidden_group="g_none_route",
                    count=4,
                    route_index=1,
                ),
                _action(
                    BLACKFLOW_HOUND_ID,
                    hidden_group="g_zero",
                    count=0,
                    route_index=0,
                ),
                _action(
                    BLACKFLOW_HOUND_ID,
                    hidden_group="g_dialog",
                    count=2,
                    route_index=0,
                    action_type=4,
                ),
                _action("enemy_other", hidden_group="g_other", count=6, route_index=0),
            ],
            routes=[{}, None],
            extra_routes=[None, {}],
        )
        candidates, all_counts = scan_blackflow_candidates(details)
        self.assertEqual(candidates, {"g_ok": 2, "g_extra": 3})
        self.assertEqual(all_counts, {"g_ok": 2, "g_extra": 3})

    def test_unsafe_action_disqualifies_the_whole_group(self):
        hound = _action(BLACKFLOW_HOUND_ID, hidden_group="mixed")
        safe = _action(BLACKFLOW_HOUND_ID, hidden_group="safe", count=2)
        for change in (
            {"managedByScheduler": False},
            {"randomSpawnGroupPackKey": "b"},
            {"randomSpawnGroupKey": "random"},
            {"routeIndex": 9},
            {"key": "other"},
            {"count": 0},
            {"actionType": 4},
        ):
            with self.subTest(change=change):
                details = _stage_details([hound, safe, {**hound, **change}])
                self.assertEqual(scan_blackflow_candidates(details)[0], {"safe": 2})
        details = _stage_details([hound, safe])
        details["geometry"]["branches"] = {"later": {"phases": [{"actions": [hound]}]}}
        self.assertEqual(scan_blackflow_candidates(details)[0], {"safe": 2})

    def test_already_enabled_groups_respects_runes_and_layer_features(self):
        details = _stage_details(
            [],
            runes=[
                {
                    "key": "level_hidden_group_enable",
                    "difficultyMask": 1,
                    "blackboard": [{"key": "key", "valueStr": "g_normal"}],
                },
                {
                    "key": "level_hidden_group_enable",
                    "difficultyMask": 2,
                    "blackboard": [{"key": "key", "valueStr": "g_elite"}],
                },
                {
                    "key": "level_hidden_group_enable",
                    "difficultyMask": 1,
                    "blackboard": [
                        {"key": "key", "valueStr": "g_excluded"},
                        {"key": "rune_alias", "valueStr": "skip_me"},
                    ],
                },
                {
                    "key": "exclude_other_rune",
                    "difficultyMask": 1,
                    "blackboard": [{"key": "key", "valueStr": "skip_me"}],
                },
                {
                    "key": "level_hidden_group_disable",
                    "difficultyMask": 1,
                    "blackboard": [{"key": "key", "valueStr": "g_relic_off"}],
                },
            ],
        )
        rogue = {
            "relics": [
                {
                    "layer": 1,
                    "features": [
                        {
                            "key": "level_hidden_group_enable_layer",
                            "blackboard": [
                                {"key": "group.1", "valueStr": "g_l1"},
                                {"key": "group.2", "valueStr": "g_l2"},
                            ],
                        },
                        {
                            "key": "level_hidden_group_enable",
                            "blackboard": [{"key": "key", "valueStr": "g_relic_off"}],
                        },
                    ],
                }
            ]
        }
        self.assertEqual(
            already_enabled_groups(details, 1, rogue=rogue),
            {"g_normal", "g_l1"},
        )
        rogue["relics"][0]["layer"] = 2
        self.assertEqual(
            already_enabled_groups(details, 2, rogue=rogue),
            {"g_elite", "g_l1", "g_l2", "g_relic_off"},
        )

    def test_manual_selection_respects_phase_bounds_and_omitted_stays_unselected(self):
        details = _stage_details(
            [
                _action(BLACKFLOW_HOUND_ID, hidden_group="g1a", count=1),
                _action(BLACKFLOW_HOUND_ID, hidden_group="g1b", count=1),
                _action(BLACKFLOW_HOUND_ID, hidden_group="g2", count=3),
                _action(BLACKFLOW_HOUND_ID, hidden_group="g4", count=5),
            ]
        )
        omitted_early = resolve_blackflow_group(
            "ro6_test", 1, 0, selected_group=None, stage_details=lambda _: details
        )
        self.assertIsNone(omitted_early["selected_group"])
        self.assertEqual(omitted_early["hound_count"], 0)
        self.assertEqual(omitted_early["selection_mode"], "unselected")
        self.assertEqual(omitted_early["candidate_counts"], {"g1a": 1, "g1b": 1})
        self.assertEqual(
            omitted_early["stage_candidate_counts"],
            {"g1a": 1, "g1b": 1, "g2": 3, "g4": 5},
        )

        # Early and mid phases allow any tied min-count group, rejecting larger ones.
        early_pick = resolve_blackflow_group(
            "ro6_test", 1, 0, selected_group="g1b", stage_details=lambda _: details
        )
        self.assertEqual(early_pick["selected_group"], "g1b")
        self.assertEqual(early_pick["hound_count"], 1)
        self.assertEqual(early_pick["selection_mode"], "manual")

        mid_pick = resolve_blackflow_group(
            "ro6_test", 1, 1, selected_group="g1a", stage_details=lambda _: details
        )
        self.assertEqual(mid_pick["selected_group"], "g1a")

        with self.assertRaisesRegex(ValueError, "不符合早期数量规则"):
            resolve_blackflow_group(
                "ro6_test", 1, 0, selected_group="g4", stage_details=lambda _: details
            )
        with self.assertRaisesRegex(ValueError, "不符合中期数量规则"):
            resolve_blackflow_group(
                "ro6_test", 1, 1, selected_group="g2", stage_details=lambda _: details
            )

        # Late phase only allows max-count groups.
        late_pick = resolve_blackflow_group(
            "ro6_test", 1, 2, selected_group="g4", stage_details=lambda _: details
        )
        self.assertEqual(late_pick["selected_group"], "g4")
        self.assertEqual(late_pick["hound_count"], 5)
        with self.assertRaisesRegex(ValueError, "不符合晚期数量规则"):
            resolve_blackflow_group(
                "ro6_test", 1, 2, selected_group="g1a", stage_details=lambda _: details
            )

        with self.assertRaisesRegex(ValueError, "不可用"):
            resolve_blackflow_group(
                "ro6_test",
                1,
                0,
                selected_group="missing",
                stage_details=lambda _: details,
            )

        enabled_details = _stage_details(
            [
                _action(BLACKFLOW_HOUND_ID, hidden_group="g_active", count=2),
                _action(BLACKFLOW_HOUND_ID, hidden_group="g_free", count=1),
            ],
            runes=[
                {
                    "key": "level_hidden_group_enable",
                    "difficultyMask": 1,
                    "blackboard": [{"key": "key", "valueStr": "g_active"}],
                }
            ],
        )
        with self.assertRaisesRegex(ValueError, "已由当前关卡或已有效果启用"):
            resolve_blackflow_group(
                "ro6_test",
                1,
                0,
                selected_group="g_active",
                stage_details=lambda _: enabled_details,
            )

        empty_details = _stage_details([_action("enemy_1007_slime", hidden_group="s1")])
        empty = resolve_blackflow_group(
            "ro6_empty",
            1,
            0,
            selected_group=None,
            stage_details=lambda _: empty_details,
        )
        self.assertIsNone(empty["selected_group"])
        self.assertEqual(empty["hound_count"], 0)
        self.assertEqual(empty["candidate_counts"], {})

    def test_blackflow_stage_groups_respects_hidden_groups_and_fallbacks(self):
        details = _stage_details(
            [
                _action(BLACKFLOW_HOUND_ID, hidden_group="g_b", count=3),
                _action(BLACKFLOW_HOUND_ID, hidden_group="g_a", count=1),
                _action(BLACKFLOW_HOUND_ID, hidden_group="g_on", count=2),
            ]
        )
        details["hidden_groups"] = {"g_on": True, "g_a": False}
        self.assertEqual(
            blackflow_stage_groups(details),
            [
                {"group": "g_a", "hound_count": 1},
                {"group": "g_b", "hound_count": 3},
            ],
        )
        self.assertEqual(blackflow_stage_groups({"enemies": []}), [])

    def test_missing_or_incomplete_stage_details_fail_preflight(self):
        with self.assertRaisesRegex(ValueError, "缺少"):
            resolve_blackflow_group("ro6_bad", 1, 0, stage_details=None)
        with self.assertRaisesRegex(ValueError, "完整波次或路线数据"):
            resolve_blackflow_group(
                "ro6_bad", 1, 0, stage_details=lambda _: {"waves": []}
            )

        def broken(_stage_id):
            raise OSError("boom")

        with self.assertRaisesRegex(ValueError, "读取关卡 ro6_bad 原图数据失败"):
            resolve_blackflow_group("ro6_bad", 1, 0, stage_details=broken)

    def test_compile_background_and_summary_use_blackflow_selection(self):
        catalog_obj = rules_catalog()
        catalog = catalog_obj.data
        catalog["extensions"]["exploration"]["main_weathers"]["rogue_6_weather_1_a"] = {
            "id": "rogue_6_weather_1_a",
            "name": "黑流地脉",
            "type": 1,
            "levelName": "早期",
            "functionDesc": "黑流地脉说明",
        }
        exploration = {
            "difficulty_id": "2:4",
            "floor": 1,
            "zone_id": "normal",
            "zone_index": None,
            "normal_zone_visits": None,
            "main_weather_id": "rogue_6_weather_1_a",
            "sub_weather_id": None,
            "in_weather": True,
            "is_weather_source": False,
            "variations": [],
            "developments": [],
        }
        details = _stage_details(
            [
                _action(BLACKFLOW_HOUND_ID, hidden_group="shsdgo", count=1),
                _action(BLACKFLOW_HOUND_ID, hidden_group="shsdgo2", count=3),
            ]
        )
        projection = {}
        effects, issues = compile_background(
            exploration,
            catalog,
            {"relics": [], "squad": None, "entry": {}, "topic_entry": {}},
            stage_id="ro6_x",
            difficulty=1,
            stage_details=lambda _: details,
            blackflow_group="shsdgo",
            projection=projection,
        )
        self.assertEqual(issues, [])
        self.assertEqual(
            [
                row["blackboard"][0]["valueStr"]
                for row in effects["outer_buffs"]
                if row["key"] == "level_hidden_group_enable"
            ],
            ["shsdgo"],
        )
        self.assertEqual(
            projection["blackflow_weather"]["candidate_counts"],
            {"shsdgo": 1},
        )
        summary_data = summarize(
            {},
            catalog_obj,
            (
                {
                    "roguelike": {
                        "exploration": exploration,
                        "topic_entry": {},
                    }
                },
                {
                    "triggered": [],
                    "scrap_shield": 0,
                    "heart_grass": 0,
                    "blackflow_weather": projection["blackflow_weather"],
                    "difficulty_effects": {"outer_buffs": [], "runes": []},
                },
            ),
            sources := [],
        )
        self.assertEqual(
            summary_data["preview_hidden_groups"],
            {"shsdgo": None},
        )
        self.assertIn("shsdgo", sources[-1]["description"])

        # Omitted blackflow_group leaves hidden groups disabled and keeps scaling.
        omitted_projection = {}
        omitted_effects, omitted_issues = compile_background(
            exploration,
            catalog,
            {"relics": [], "squad": None, "entry": {}, "topic_entry": {}},
            stage_id="ro6_x",
            difficulty=1,
            stage_details=lambda _: details,
            projection=omitted_projection,
        )
        self.assertEqual(omitted_issues, [])
        self.assertFalse(
            any(
                row["key"] == "level_hidden_group_enable"
                for row in omitted_effects["outer_buffs"]
            )
        )
        self.assertIsNone(omitted_projection["blackflow_weather"]["selected_group"])

        # Resource planning (stage_id=None) keeps attribute scaling without failing.
        no_stage, no_stage_issues = compile_background(
            exploration, catalog, {"relics": [], "squad": None}
        )
        self.assertEqual(no_stage_issues, [])
        self.assertEqual(
            [row["blackboard"][0]["valueStr"] for row in no_stage["outer_buffs"]],
            ["enemy_atk_down", "enemy_max_hp_down"],
        )

    def test_requires_stage_details_and_validate_manual_group_rules(self):
        spec = fixture_spec()
        spec["topic"] = {
            "exploration": {
                "grade": 4,
                "zone_id": "normal",
                "main_weather_id": "rogue_6_weather_1_a",
                "in_weather": True,
            }
        }
        self.assertTrue(requires_stage_details(spec))
        spec["topic"]["exploration"]["in_weather"] = False
        self.assertFalse(requires_stage_details(spec))

        spec["topic"]["exploration"]["in_weather"] = True
        catalog = rules_catalog()
        catalog.data["extensions"]["exploration"]["main_weathers"][
            "rogue_6_weather_1_a"
        ] = {
            "id": "rogue_6_weather_1_a",
            "name": "黑流地脉",
            "type": 1,
            "levelName": "早期",
            "functionDesc": "黑流地脉说明",
        }
        with TemporaryDirectory() as directory:
            service = ArkRogue(state=Path(directory))
            version = SimpleNamespace(
                directory="fixture",
                material_version="fixture",
                catalog_sha256="b" * 64,
                manifest_sha256="a" * 64,
            )
            full_details = {
                "enemies": [],
                "events": [],
                "hidden_groups": {"shsdgo": False, "shsdgo2": False},
                "box_candidates": [],
                "waves": [
                    {
                        "fragments": [
                            {
                                "actions": [
                                    _action(
                                        BLACKFLOW_HOUND_ID,
                                        hidden_group="shsdgo",
                                        count=2,
                                    ),
                                    _action(
                                        BLACKFLOW_HOUND_ID,
                                        hidden_group="shsdgo2",
                                        count=4,
                                    ),
                                ]
                            }
                        ]
                    }
                ],
                "geometry": {
                    "routes": [{}],
                    "extraRoutes": [],
                    "runes": [],
                    "mapData": {},
                },
            }
            with (
                patch.object(service, "_version", return_value=version),
                patch.object(service, "_catalogs") as catalogs,
                patch(
                    "arkrogue.materials.catalog.index_db.IndexedCatalogView",
                    type(catalog.data),
                ),
            ):
                catalogs.catalog.return_value = catalog
                catalogs.stage_details.return_value = full_details
                catalogs.stage_preview.side_effect = AssertionError(
                    "不应在黑流地脉启用时降级走 stage_preview"
                )
                omitted_result = service.validate(spec)
                self.assertTrue(omitted_result["valid"])
                self.assertTrue(
                    any(
                        row["code"] == "cli.blackflow_group"
                        and row["path"] == "/topic/blackflow_group"
                        for row in omitted_result["hints"]
                    )
                )
                catalogs.stage_details.assert_called()
                catalogs.stage_preview.assert_not_called()

                spec["topic"]["blackflow_group"] = "shsdgo"
                manual_result = service.validate(spec)
                self.assertTrue(manual_result["valid"])
                self.assertFalse(
                    any(
                        row["code"] == "cli.blackflow_group"
                        for row in manual_result["hints"]
                    )
                )
                self.assertIn(
                    "shsdgo",
                    [
                        row["blackboard"][0]["valueStr"]
                        for row in manual_result["battle_input"]["roguelike"][
                            "generated_effects"
                        ]["outer_buffs"]
                        if row["key"] == "level_hidden_group_enable"
                    ],
                )

                # Early phase rejects a non-minimum candidate group.
                spec["topic"]["blackflow_group"] = "shsdgo2"
                wrong_phase = service.validate(spec)
                self.assertFalse(wrong_phase["valid"])
                self.assertTrue(
                    any(
                        row["path"] == "/topic/blackflow_group"
                        for row in wrong_phase["errors"]
                    )
                )

                spec["topic"]["blackflow_group"] = "bad_group"
                invalid_group = service.validate(spec)
                self.assertFalse(invalid_group["valid"])
                self.assertTrue(
                    any(
                        row["path"] == "/topic/blackflow_group"
                        for row in invalid_group["errors"]
                    )
                )

                spec["topic"]["exploration"]["in_weather"] = False
                spec["topic"]["blackflow_group"] = "shsdgo"
                uncovered = service.validate(spec)
                self.assertFalse(uncovered["valid"])
                self.assertTrue(
                    any(
                        row["path"] == "/topic/blackflow_group"
                        for row in uncovered["errors"]
                    )
                )


if __name__ == "__main__":
    unittest.main()
