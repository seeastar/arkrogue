"""Check original box recipes and special-operator inputs without starting Player."""

import copy
import unittest

from arkrogue.materials.catalog.data import Catalog
from arkrogue.spec.battle_configuration import (
    default_configuration,
    freeze_configuration,
)
from arkrogue.spec.topics.rogue_6.box_layout import compile_boxes
from arkrogue.spec.operator_profiles import (
    default_operator,
    empty_profile,
    normalize_document,
    resolve_document,
)
from arkrogue.materials.catalog.battle_details import (
    BattleDetails,
    cached_stage_details,
)
from arkrogue.materials.catalog.battle_masters import imported_masters
from arkrogue.spec.compiler import inspect_spec
from arkrogue.spec.operator_masters import validate_masters


class PreparationSupplementsTests(unittest.TestCase):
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

    def test_box_layout_uses_same_level_type_and_position(self):
        stage = "ro6_n_1_2"
        before = copy.deepcopy(cached_stage_details(self.catalog.sha256, stage))
        layout = {
            "stage_id": stage,
            "boxes": [
                {"type": "trap_323_shsbox", "row": 5, "col": 4},
                {"type": "trap_321_shnbox", "row": 3, "col": 7},
            ],
        }
        result = compile_boxes(
            layout, stage, self.catalog, stage_details=self.details.stage
        )
        bad, normal = result["boxes"]
        self.assertTrue(bad["branch_id"])
        self.assertEqual(bad["source_alias"], "trap_323_shsbox#1")
        self.assertEqual(normal["source_alias"], "trap_321_shnbox#2")
        self.assertEqual(before, cached_stage_details(self.catalog.sha256, stage))
        self.assertEqual(set(layout["boxes"][0]), {"type", "row", "col"})

    def test_box_layout_rejects_illegal_type_position_and_random_group(self):
        stage = "ro6_n_4_9"
        treasure = {"type": "trap_320_shtlbx", "row": 1, "col": 5}
        normal = {"type": "trap_321_shnbox", "row": 3, "col": 8}
        self.assertEqual(
            compile_boxes(
                {"stage_id": stage, "boxes": [treasure]},
                stage,
                self.catalog,
                stage_details=self.details.stage,
            )["boxes"][0]["source_alias"],
            "trap_320_shtlbx#1",
        )
        for boxes in ([{**normal, "type": treasure["type"]}], [normal, treasure]):
            with self.subTest(boxes=boxes), self.assertRaises(ValueError):
                compile_boxes(
                    {"stage_id": stage, "boxes": boxes},
                    stage,
                    self.catalog,
                    stage_details=self.details.stage,
                )

    def test_box_scope_and_bounds_fail_explicitly(self):
        for value in (
            {"stage_id": "other", "boxes": []},
            {
                "stage_id": "ro6_n_1_1",
                "boxes": [{"type": "trap_321_shnbox", "row": 10000, "col": 0}],
            },
        ):
            with self.assertRaises(ValueError):
                compile_boxes(value, "ro6_n_1_1", self.catalog)

    def test_masters_survive_document_resolution_and_freeze(self):
        config = default_configuration(self.catalog)
        op = default_operator(self.catalog, "char_4230_mcnist")
        op["battle_masters"] = [
            {"id": "master_mcnist_2", "level": 3},
            {"id": "master_mcnist_3", "level": 2},
        ]
        config["operators"] = [op]
        document = normalize_document(config, self.catalog)
        resolved = resolve_document(document, empty_profile(), self.catalog)
        self.assertEqual(
            resolved["operators"][0]["battle_masters"], op["battle_masters"]
        )
        frozen = freeze_configuration(resolved, self.catalog)
        self.assertEqual(frozen["operators"][0]["battle_masters"], op["battle_masters"])

    def test_topic_battle_masters(self):
        for topic, stage, character, ids, other in (
            (
                "rogue_6",
                "ro6_n_1_2",
                "char_4230_mcnist",
                ["master_mcnist_2", "master_mcnist_3"],
                "char_4195_radian",
            ),
            (
                "rogue_5",
                "ro5_n_1_1",
                "char_4195_radian",
                ["master_radian_6"],
                "char_4230_mcnist",
            ),
        ):
            with self.subTest(topic=topic):
                catalog = Catalog.load(topic_id=topic)
                spec = {
                    "schema": "arkrogue-spec-v1",
                    "topic_id": topic,
                    "stage": stage,
                    "seed": 1,
                }
                full = [{"id": key, "level": 3} for key in ids]
                custom = [{"id": ids[0], "level": 2}]
                for fields, expected in (
                    ({}, full),
                    ({"battle_masters": "max"}, full),
                    ({"battle_masters": None}, []),
                    ({"battle_masters": []}, []),
                    ({"battle_masters": custom}, custom),
                ):
                    spec["operators"] = [{"id": character, **fields}]
                    result = inspect_spec(spec, catalog)
                    self.assertTrue(result["valid"], result["errors"])
                    for key in ("summary", "battle_input"):
                        self.assertEqual(
                            result[key]["operators"][0].get("battle_masters", []),
                            expected,
                        )
                for selection in ("max", custom):
                    spec["operators"] = [{"id": other, "battle_masters": selection}]
                    result = inspect_spec(spec, catalog)
                    self.assertIn(
                        "/operators/0/battle_masters",
                        [error["path"] for error in result["errors"]],
                    )

    def test_imported_radian_masters(self):
        row = {
            "charId": "char_4195_radian",
            "m_masterDict": {"master_radian_5": 3, "master_radian_6": 2},
        }
        self.assertEqual(
            imported_masters(row, self.catalog), [{"id": "master_radian_6", "level": 2}]
        )
        for key in ("master_mcnist_2", "master_radian_unknown"):
            with self.assertRaises(ValueError):
                imported_masters({**row, "m_masterDict": {key: 1}}, self.catalog)

    def test_imported_exploration_master_is_not_a_battle_talent(self):
        row = {
            "charId": "char_4230_mcnist",
            "m_masterDict": {
                "master_mcnist_1": 2,
                "master_mcnist_2": 3,
                "master_mcnist_6": 1,
            },
        }
        self.assertEqual(
            imported_masters(row, self.catalog), [{"id": "master_mcnist_2", "level": 3}]
        )
        with self.assertRaises(ValueError):
            validate_masters(
                {
                    "id": "char_123_fang",
                    "battle_masters": [{"id": "master_mcnist_2", "level": 3}],
                },
                self.catalog,
            )


if __name__ == "__main__":
    unittest.main()
