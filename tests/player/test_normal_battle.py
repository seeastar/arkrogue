"""Normal-stage catalog resolution, input freezing and CLI argument checks."""

from dataclasses import replace
from unittest import TestCase

from arkrogue.materials.catalog.discovery import Stage, StageCatalog
from arkrogue.player.normal import normal_input


class NormalBattleTests(TestCase):
    def test_variant_requires_explicit_identity_when_code_is_reused(self):
        normal = Stage(
            "stage", "A-1", "A", 0, 1, 0, "map", "hard", -1, False, False, False, True
        )
        hard = replace(normal, stage_id="hard", difficulty=2, hard_stage_id=None)
        story = replace(
            normal,
            stage_id="story",
            code="story",
            story_only=True,
            level_id=None,
            level_indexed=False,
        )
        unknown = replace(normal, stage_id="other", code="B", stage_type=999)
        missing = replace(normal, stage_id="missing", code="C", level_indexed=False)
        catalog = StageCatalog([normal, hard, story, unknown, missing], {})
        with self.assertRaisesRegex(ValueError, "stage, hard"):
            catalog.resolve("a-1")
        self.assertEqual(catalog.resolve("stage", hard=True), hard)
        self.assertEqual(
            catalog.summary()["counts"],
            {
                "indexed": 2,
                "story": 1,
                "special_mode": 1,
                "missing_level_index": 1,
            },
        )
        with self.assertRaisesRegex(ValueError, "突袭变体无效"):
            StageCatalog([normal], {}).resolve("stage", hard=True)

    def test_normal_input_separates_battle_identity_from_resource_selection(self):
        from arkrogue.assets.planning.mode_spec import battle_resource_mode
        from arkrogue.assets.planning.requirements import requirements_identity
        from arkrogue.core.errors import DomainError
        from arkrogue.spec.resolution import ValidatedConfiguration

        stage = Stage(
            "hard", "A-1", "A", 0, 2, 4, "map", None, 1, True, False, False, True
        )
        roster = [
            {
                "id": "char_test",
                "base_id": "char_test",
                "template_id": None,
                "skin_id": "skin",
                "phase": 1,
                "level": 1,
                "potential_rank": 0,
                "favor_battle_phase": 0,
                "skill_index": 0,
                "skill_level": 1,
                "module": None,
            }
        ]

        def build(row, seed=1):
            return normal_input(
                row,
                roster,
                seed,
                material_version="v",
                manifest_sha256="a" * 64,
                catalog_sha256="b" * 64,
            )

        first = build(stage)
        second = build(stage, 2)
        self.assertEqual(
            ValidatedConfiguration.from_frozen(first).battle_input.read(), first
        )
        self.assertEqual(battle_resource_mode(first), "normal")
        self.assertEqual(first["stage"]["diff_group"], 4)
        self.assertNotIn("roguelike", first)
        self.assertNotIn("node_type", first["stage"])
        self.assertNotEqual(first["config_sha256"], second["config_sha256"])
        catalog = {"operators": {}, "templates": {}}
        self.assertEqual(
            requirements_identity(first, catalog),
            requirements_identity(second, catalog),
        )
        with self.assertRaises(DomainError):
            ValidatedConfiguration.from_frozen({**first, "roguelike": {}})
        with self.assertRaises(DomainError):
            ValidatedConfiguration.from_frozen(
                {**first, "stage": {**first["stage"], "diff_group": 3}}
            )
        for field, value in (
            ("stage", {**first["stage"], "difficulty": 3}),
            ("stage", {**first["stage"], "node_type": 1}),
            ("seed", 2**31),
            ("config_sha256", "invalid"),
            ("operators", []),
            ("rune_packages", [{}]),
        ):
            with (
                self.subTest(field=field, value=value),
                self.assertRaises(DomainError) as error,
            ):
                ValidatedConfiguration.from_frozen({**first, field: value})
            self.assertEqual(error.exception.code, "configuration.frozen_input_invalid")
            self.assertTrue(error.exception.path.startswith(f"/{field}"))
        for invalid in (
            replace(stage, hard_predefined=True),
            replace(stage, level_indexed=False),
            replace(stage, story_only=True),
        ):
            with self.assertRaises(ValueError):
                build(invalid)
        with self.assertRaises(ValueError):
            build(stage, -1)

    def test_cli_frozen_inputs_and_extension_flags(self):
        from contextlib import redirect_stderr
        from io import StringIO

        from arkrogue.cli.app import _parser
        from arkrogue.core.contracts import SCHEMAS

        parser = _parser()
        for command in ("normal", "stages"):
            with self.subTest(command=command), redirect_stderr(StringIO()):
                self.assertNotIn(command, parser.format_help())
                with self.assertRaises(SystemExit):
                    parser.parse_args([command])
        self.assertFalse((SCHEMAS / "player/normal-battle-input.schema.json").exists())
        for command in ("run", "start", "serve"):
            args = parser.parse_args([command, "--frozen", "input.json"])
            self.assertEqual(args.frozen.name, "input.json")
        self.assertEqual(
            parser.parse_args(["serve", "--topic", "normal"]).topic, "normal"
        )

        args = parser.parse_args(
            ["--extension", "rogue_1", "validate", "examples/rogue1-normal.json"]
        )
        self.assertEqual(args.extension, "rogue_1")
        self.assertEqual(args.command, "validate")

    def test_frozen_normal_input_validates_and_formats_for_resident_flow(self):
        from contextlib import contextmanager
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch

        from arkrogue.app import ArkRogue
        from arkrogue.assets.planning.mode_spec import NORMAL_MODE
        from arkrogue.cli.report import (
            format_preflight_stderr,
            format_validation_report,
        )

        stage = Stage(
            "main_01-07",
            "1-7",
            "暴君",
            0,
            1,
            0,
            "obt/main/level_main_01-07",
            None,
            12,
            False,
            False,
            False,
            True,
        )
        roster = [
            {
                "id": "char_123_fang",
                "base_id": "char_123_fang",
                "template_id": None,
                "skin_id": "char_123_fang#1",
                "phase": 1,
                "level": 55,
                "potential_rank": 5,
                "favor_battle_phase": 1,
                "skill_index": 0,
                "skill_level": 7,
                "module": None,
            }
        ]
        snapshot = normal_input(
            stage,
            roster,
            0,
            material_version="v1",
            manifest_sha256="a" * 64,
            catalog_sha256="b" * 64,
        )
        service = object.__new__(ArkRogue)
        service.state = Path(".")
        service.progress = lambda *a, **k: None
        service._version = lambda: SimpleNamespace(
            material_version="v1", manifest_sha256="a" * 64
        )
        service._catalogs = SimpleNamespace(
            catalog_common=lambda version: SimpleNamespace(sha256="b" * 64)
        )

        for kind in ("normal", "frozen"):
            with self.subTest(kind=kind):
                result = service.validate_request({"kind": kind, "value": snapshot})
                self.assertTrue(result["valid"], result)
                self.assertEqual(result["summary"]["operator_count"], 1)
                self.assertIn("暴君", format_preflight_stderr(result))
                self.assertIn("char_123_fang", format_validation_report(result))

        bad = service.validate_request({"kind": "normal", "value": {"schema": "other"}})
        self.assertFalse(bad["valid"])
        self.assertEqual(bad["errors"][0]["code"], "cli.frozen_schema")

        seen = {}

        @contextmanager
        def fake_lease(*args, **kwargs):
            yield

        @contextmanager
        def fake_slot(*args, **kwargs):
            yield SimpleNamespace(index=0, directory=Path("."))

        @contextmanager
        def fake_verifier(*args, **kwargs):
            yield object()

        @contextmanager
        def fake_host(resources, version, *, topic_id, **kwargs):
            seen["topic_id"] = topic_id
            raise RuntimeError("stop_after_host")
            yield  # pragma: no cover

        service._topic = lambda *a, **k: self.fail(
            "NORMAL_MODE should not query topic registry"
        )
        service._resources = lambda *a, **k: SimpleNamespace(close=lambda: None)
        service._host = fake_host
        with (
            patch("arkrogue.core.state_access.state_lease", fake_lease),
            patch("arkrogue.core.state_access.acquire_runtime_slot", fake_slot),
            patch("arkrogue.materials.verification.FileVerifier", fake_verifier),
            patch(
                "arkrogue.assets.deploy.unity_runtime.resolve_unity_runtime",
                return_value=Path("."),
            ),
            self.assertRaisesRegex(RuntimeError, "stop_after_host"),
        ):
            service.serve(topic_id=NORMAL_MODE, headless=True)
        self.assertEqual(seen["topic_id"], NORMAL_MODE)
