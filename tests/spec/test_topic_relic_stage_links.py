"""Regression tests for five-topic relic/stage linkage, warnings and relic status classification."""

import unittest

from arkrogue.spec.relic_inputs import classify_relic_status
from arkrogue.spec.topics.rogue_1 import stages as r1_stages, topic as r1_topic
from arkrogue.spec.topics.rogue_2 import stages as r2_stages, topic as r2_topic
from arkrogue.spec.topics.rogue_3 import stages as r3_stages
from arkrogue.spec.topics.rogue_4 import (
    fragments as r4_fragments,
    stages as r4_stages,
    topic as r4_topic,
)
from arkrogue.spec.topics.rogue_5 import (
    effects as r5_effects,
    stages as r5_stages,
    topic as r5_topic,
)
from arkrogue.spec.topics.rogue_6 import topic as r6_topic


class _StubCatalog:
    def __init__(self, data):
        self.data = data


def _stage_selection_catalog(stage_ids):
    groups = {}
    entries = {}
    for sid in stage_ids:
        groups[sid] = {
            "id": sid,
            "name": sid,
            "layers": ["cross_layer"],
            "category": "b",
            "options": [
                {
                    "stage_id": sid,
                    "name": sid,
                    "variant": "original",
                    "difficulty": "normal",
                }
            ],
        }
        entries[sid] = {
            "stage_id": sid,
            "name": sid,
            "variant": "original",
            "difficulty": "normal",
            "category": "b",
            "layers": ["cross_layer"],
            "group_id": sid,
        }
    return {
        "layers": {"cross_layer": "跨层"},
        "categories": {"b": "首领"},
        "groups": groups,
        "entries": entries,
    }


def _selection(sid):
    return {
        "layer": "cross_layer",
        "category": "b",
        "group_id": sid,
        "difficulty": "normal",
        "variant": "original",
    }


class TopicRelicStageLinksTests(unittest.TestCase):
    def test_rogue_4_prophecy_follows_shadow_hidden_group_and_not_ro4_b_8(self):
        catalog_data = {
            "relics": {
                "rogue_4_relic_final_7": {"name": "预言显像", "usage": "终曲合声出现"},
                "rogue_4_relic_final_8": {"name": "终结的骨架", "usage": "费用+2"},
                "rogue_4_relic_final_9": {"name": "终结的躯体", "usage": "攻击+20%"},
                "rogue_4_relic_final_10": {"name": "终结的实相", "usage": "额外敌人"},
            }
        }
        # ro4_b_8 without shadow should not hint prophecy relic, but should expose exclusive final series
        b8_hints = r4_stages.ending_relic_hints(
            catalog_data, "ro4_b_8", details={"hidden_groups": {}}
        )
        self.assertIsNone(b8_hints)
        groups = r4_stages.exclusive_relic_groups(catalog_data, "ro4_b_8")
        self.assertEqual(len(groups), 1)
        self.assertEqual(
            [o["id"] for o in groups[0]["options"]],
            [
                "rogue_4_relic_final_8",
                "rogue_4_relic_final_9",
                "rogue_4_relic_final_10",
            ],
        )

        # Normal map with shadow hidden group must hint prophecy relic
        normal_hints = r4_stages.ending_relic_hints(
            catalog_data, "ro4_n_1_1", details={"hidden_groups": {"shadow": {}}}
        )
        self.assertIsNotNone(normal_hints)
        self.assertEqual(
            [r["id"] for r in normal_hints["optional"]], ["rogue_4_relic_final_7"]
        )

    def test_rogue_4_anasa_stage_swap_and_final_series_conflict_warning(self):
        catalog_data = {
            "stages": {
                "ro4_b_4": {"name": "紧急授课"},
                "ro4_b_4_c": {"name": "紧急授课"},
            },
            "stage_selection": _stage_selection_catalog(("ro4_b_4", "ro4_b_4_c")),
            "relics": {
                "rogue_4_relic_final_6": {"name": "阿纳萨羯磨", "buffs": []},
                "rogue_4_relic_final_8": {"name": "终结的骨架", "buffs": []},
                "rogue_4_relic_final_9": {"name": "终结的躯体", "buffs": []},
            },
        }
        # Forward swap when holding Anasa
        self.assertEqual(
            r4_stages.resolve_relic_stage(
                catalog_data, "ro4_b_4", [{"id": "rogue_4_relic_final_6"}]
            ),
            "ro4_b_4_c",
        )
        # Explicit enhanced stage without Anasa stays on ro4_b_4_c (non-blocking)
        self.assertEqual(
            r4_stages.resolve_relic_stage(catalog_data, "ro4_b_4_c", []),
            "ro4_b_4_c",
        )

        compiled = (
            {
                "stage": {"id": "ro4_b_4_c"},
                "roguelike": {
                    "relics": [
                        {"id": "rogue_4_relic_final_8"},
                        {"id": "rogue_4_relic_final_9"},
                    ],
                    "topic_entry": {},
                },
            },
            {"rules": []},
        )
        warnings = r4_topic.effect_warnings(
            {},
            _StubCatalog(catalog_data),
            {"stage_selection": _selection("ro4_b_4_c")},
            compiled,
        )
        codes = {w["code"] for w in warnings}
        self.assertIn("cli.stage_variant_relic_missing", codes)
        self.assertIn("cli.rogue_4_final_series_multiple", codes)

    def test_rogue_4_fragment_summon_checks_map_hidden_group(self):
        outer = []
        logs = []

        def log(rule, status="实验性", origin="original_definition", **params):
            logs.append((rule, status, params))

        row = {"id": "rogue_4_fragment_F_29", "name": "美愿", "desc": "出现窗"}
        r4_fragments.apply_fragment_buff(
            row, outer, log, map_details={"hidden_groups": {}}
        )
        self.assertEqual(outer, [])
        self.assertEqual(logs[0][1], "不适用")
        self.assertEqual(logs[0][2].get("kind"), "fragment_map_trigger")

        r4_fragments.apply_fragment_buff(
            row, outer, log, map_details={"hidden_groups": {"hidden_window": {}}}
        )
        self.assertEqual(len(outer), 1)
        self.assertEqual(outer[0]["key"], "level_hidden_group_enable")

    def test_rogue_5_sui_body_map_linkage_and_buxi_zone_debuffs(self):
        catalog_data = {
            "stages": {
                "ro5_b_10": {"name": "定乾坤"},
                "ro5_b_10_b": {"name": "定乾坤"},
            },
            "relics": {
                "rogue_5_relic_final_3": {"name": "隐蝶墨", "usage": "开启岁躯"},
                "rogue_5_relic_final_4": {"name": "墨化残碑", "usage": "关闭岁躯"},
                "rogue_5_relic_final_9": {"name": "不赦", "usage": ""},
                "rogue_5_relic_final_10": {"name": "不息", "usage": ""},
            },
        }
        # Map without copper_b has no sui_body group; map with copper_b has 2-option exclusive group
        self.assertEqual(
            r5_stages.exclusive_relic_groups(catalog_data, {"hidden_groups": {}}),
            [],
        )
        groups = r5_stages.exclusive_relic_groups(
            catalog_data, {"hidden_groups": {"copper_b": {}}}
        )
        self.assertEqual(len(groups), 1)
        self.assertEqual(
            [o["id"] for o in groups[0]["options"]],
            ["rogue_5_relic_final_3", "rogue_5_relic_final_4"],
        )

        # Forward swap for ro5_b_10 -> ro5_b_10_b when holding both final_9 & final_10
        self.assertEqual(
            r5_stages.resolve_relic_stage(
                catalog_data,
                "ro5_b_10",
                [{"id": "rogue_5_relic_final_9"}, {"id": "rogue_5_relic_final_10"}],
            ),
            "ro5_b_10_b",
        )

        # Buxi zone debuffs inject rogue_5_relic_final_7_a..c at zone_5 when in extra_definitions
        extras = []
        outer = []
        logs = []
        ext = {
            "extra_definitions": {
                f"rogue_5_relic_final_7_{c}": {"buffs": []} for c in "abcdef"
            }
        }
        r5_effects._apply_buxi_zone_debuffs(
            [{"id": "rogue_5_relic_final_10"}],
            "zone_5",
            False,
            ext,
            extras,
            outer,
            lambda rule, **kw: logs.append((rule, kw)),
        )
        self.assertEqual(
            [e["id"] for e in extras],
            [
                "rogue_5_relic_final_7_a",
                "rogue_5_relic_final_7_b",
                "rogue_5_relic_final_7_c",
            ],
        )
        self.assertEqual(outer, [])

        # In sky zone, Buxi candle debuffs must not be injected
        extras_sky = []
        r5_effects._apply_buxi_zone_debuffs(
            [{"id": "rogue_5_relic_final_10"}],
            "zone_sky_1",
            True,
            ext,
            extras_sky,
            outer,
            lambda rule, **kw: None,
        )
        self.assertEqual(extras_sky, [])

    def test_rogue_2_ending_stage_swaps_and_branch_conflict(self):
        catalog_data = {
            "stages": {
                "ro2_b_4": {"name": "认知即重担"},
                "ro2_b_5": {"name": "“命运的宠儿”"},
                "ro2_b_6": {"name": "大群所向"},
                "ro2_b_7": {"name": "人之光辉"},
            },
            "stage_selection": _stage_selection_catalog(
                ("ro2_b_4", "ro2_b_5", "ro2_b_6", "ro2_b_7")
            ),
            "relics": {
                "rogue_2_relic_grace_83": {"name": "海潮的气息"},
                "rogue_2_relic_grace_84": {"name": "退行的罗辛南特"},
                "rogue_2_relic_grace_88": {"name": "“决心”"},
                "rogue_2_relic_grace_89": {"name": "“观望”"},
            },
        }
        # Sea breath swaps ro2_b_4 -> ro2_b_5, unless Rocinante is also held
        self.assertEqual(
            r2_stages.resolve_relic_stage(
                catalog_data, "ro2_b_4", [{"id": "rogue_2_relic_grace_83"}]
            ),
            "ro2_b_5",
        )
        self.assertEqual(
            r2_stages.resolve_relic_stage(
                catalog_data,
                "ro2_b_4",
                [
                    {"id": "rogue_2_relic_grace_83"},
                    {"id": "rogue_2_relic_grace_84"},
                ],
            ),
            "ro2_b_4",
        )
        # Ending 4 branch relic swaps ro2_b_6 -> ro2_b_7
        self.assertEqual(
            r2_stages.resolve_relic_stage(
                catalog_data, "ro2_b_6", [{"id": "rogue_2_relic_grace_88"}]
            ),
            "ro2_b_7",
        )

        # Multiple ending 4 branch relics + N17 base mutation emit warnings
        compiled = (
            {
                "stage": {"id": "ro2_b_7"},
                "roguelike": {
                    "relics": [
                        {"id": "rogue_2_relic_grace_88"},
                        {"id": "rogue_2_relic_grace_89"},
                    ],
                    "exploration": {"grade": 17},
                    "entry": {"char_buffs": [{"id": "rogue_2_mutation_1"}]},
                },
            },
            {"rules": []},
        )
        warnings = r2_topic.effect_warnings(
            {"topic": {"mode": "normal"}},
            _StubCatalog(catalog_data),
            {"stage_selection": _selection("ro2_b_7")},
            compiled,
        )
        codes = {w["code"] for w in warnings}
        self.assertIn("cli.rogue_2_ending4_branch_multiple", codes)
        self.assertIn("cli.rogue_2_n17_base_mutation", codes)

    def test_rogue_3_ending_relic_hints_cover_all_boss_routes(self):
        catalog_data = {
            "relics": {
                "rogue_3_relic_boss_1": {"name": "树痕之盔", "usage": "希望+3"},
                "rogue_3_relic_boss_2": {"name": "无垠赠礼", "usage": "坍缩+3"},
                "rogue_3_relic_boss_2b": {"name": "路网", "usage": "额外敌人"},
                "rogue_3_relic_boss_4a": {"name": "视界邀约", "usage": "不同方向"},
                "rogue_3_relic_boss_4b": {"name": "维度流质", "usage": "不同方向"},
            }
        }
        h5 = r3_stages.stage_hints(catalog_data, {"stage_id": "ro3_b_5"}, {})
        self.assertEqual(
            [r["id"] for r in h5["ending_relic_hints"]["optional"]],
            ["rogue_3_relic_boss_1"],
        )
        h6 = r3_stages.stage_hints(catalog_data, {"stage_id": "ro3_b_6"}, {})
        self.assertEqual(
            [r["id"] for r in h6["ending_relic_hints"]["recommended"]],
            ["rogue_3_relic_boss_2b"],
        )
        h7 = r3_stages.stage_hints(catalog_data, {"stage_id": "ro3_b_7_b"}, {})
        self.assertEqual(
            [r["id"] for r in h7["ending_relic_hints"]["optional"]],
            ["rogue_3_relic_boss_4a", "rogue_3_relic_boss_4b"],
        )

    def test_rogue_6_sandbox_and_unstable_constant_warnings(self):
        catalog_data = {
            "stage_selection": _stage_selection_catalog(("ro6_b_5_b",)),
            "relics": {},
            "theme_inputs": {"charBuffData": {}},
        }
        compiled = (
            {
                "stage": {"id": "ro6_b_5_b", "is_hunting": False},
                "roguelike": {"relics": []},
            },
            {},
        )
        config = {
            "stage_selection": _selection("ro6_b_5_b"),
            "roguelike": {
                "relics": [],
                "squad": None,
                "entry": {"char_buffs": [], "random_targets": []},
            },
        }
        warnings = r6_topic.effect_warnings(
            {"topic": {}}, _StubCatalog(catalog_data), config, compiled
        )
        codes = {w["code"] for w in warnings}
        self.assertIn("cli.rogue_6_sandbox_relic_missing", codes)
        self.assertIn("cli.rogue_6_unstable_constant_relic_missing", codes)

    def test_classify_relic_status_distinguishes_modes(self):
        # Pure settlement / exploration relic
        status, _ = classify_relic_status(
            {"id": "r1", "buffs": [{"key": "immediate_reward", "blackboard": []}]},
            {},
            {},
        )
        self.assertEqual(status, "exploration_or_settlement")

        # Pure hidden-group toggle relic
        status, _ = classify_relic_status(
            {
                "id": "r2",
                "buffs": [{"key": "level_hidden_group_enable", "blackboard": []}],
            },
            {},
            {},
        )
        self.assertEqual(status, "needs_hidden_group")

        # History counter relic
        status, _ = classify_relic_status(
            {
                "id": "r3",
                "buffs": [{"key": "layer_char_attribute_mul", "blackboard": []}],
            },
            {"counter": "已累计层数"},
            {},
        )
        self.assertEqual(status, "needs_history")

        # Direct active combat relic
        status, _ = classify_relic_status(
            {"id": "r4", "buffs": [{"key": "char_attribute_add", "blackboard": []}]},
            {},
            {},
        )
        self.assertEqual(status, "active")

    def test_rogue_5_effect_hints_surface_special_stage_and_rescue_car(self):
        compiled = (
            {
                "stage": {"id": "ro5_duel_1"},
                "roguelike": {
                    "relics": [{"id": "rogue_5_relic_explore_4"}],
                    "exploration": {"zone_id": "zone_sky_1"},
                    "topic_entry": {"sp_zone_node_type": "SKY"},
                },
            },
            {
                "rules": [
                    {
                        "kind": "special_stage",
                        "rule": "特殊节点的历史状态和原版结算条件尚未完整接入",
                    }
                ]
            },
        )
        hints = r5_topic.effect_hints({}, _StubCatalog({}), {}, compiled, None)
        codes = {h["code"] for h in hints}
        self.assertIn("cli.special_stage", codes)
        self.assertIn("cli.rogue_5_rescue_car_temp_op", codes)

    def test_rogue_1_ending_stage_links_and_hints(self):
        catalog_data = {
            "stages": {
                "ro1_b_6": {"name": "覆水难收"},
                "ro1_b_7": {"name": "别无所求"},
                "ro1_b_8": {"name": "诸事不顺"},
                "ro1_b_9": {"name": "再启新篇"},
            },
            "stage_selection": _stage_selection_catalog(
                ("ro1_b_6", "ro1_b_7", "ro1_b_8", "ro1_b_9")
            ),
            "relics": {
                "rogue_1_relic_m16": {"name": "残破的玩偶", "usage": "改变结局"},
                "rogue_1_relic_m18": {"name": "空白遗书", "usage": "禁用大锁自愈"},
                "rogue_1_relic_m21": {"name": "恍悟", "usage": "费用-3"},
                "rogue_1_relic_n02": {"name": "初幕", "usage": "改变结局"},
            },
            "extensions": {"exploration": {"capsules": {}}},
        }
        self.assertEqual(
            r1_stages.resolve_relic_stage(
                catalog_data, "ro1_b_6", [{"id": "rogue_1_relic_m16"}]
            ),
            "ro1_b_7",
        )
        self.assertEqual(
            r1_stages.resolve_relic_stage(
                catalog_data, "ro1_b_8", [{"id": "rogue_1_relic_n02"}]
            ),
            "ro1_b_9",
        )
        hints_b7 = r1_stages.stage_hints(catalog_data, {"stage_id": "ro1_b_7"}, {})
        rec_b7 = [r["id"] for r in hints_b7["ending_relic_hints"]["recommended"]]
        opt_b7 = [r["id"] for r in hints_b7["ending_relic_hints"]["optional"]]
        self.assertEqual(rec_b7, ["rogue_1_relic_m16"])
        self.assertEqual(opt_b7, ["rogue_1_relic_m18"])

        hints_b9 = r1_stages.stage_hints(catalog_data, {"stage_id": "ro1_b_9"}, {})
        rec_b9 = [r["id"] for r in hints_b9["ending_relic_hints"]["recommended"]]
        opt_b9 = [r["id"] for r in hints_b9["ending_relic_hints"]["optional"]]
        self.assertEqual(rec_b9, ["rogue_1_relic_n02"])
        self.assertEqual(opt_b9, ["rogue_1_relic_m21"])

        compiled = (
            {
                "stage": {"id": "ro1_b_7", "node_type": 4},
                "roguelike": {"relics": [{"id": "rogue_1_relic_m16"}]},
            },
            {"rules": []},
        )
        warnings = r1_topic.effect_warnings(
            {},
            _StubCatalog(catalog_data),
            {"stage_selection": _selection("ro1_b_6")},
            compiled,
        )
        self.assertIn("cli.stage_variant_relic_active", {w["code"] for w in warnings})


if __name__ == "__main__":
    unittest.main()
