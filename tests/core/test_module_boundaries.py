"""Check package dependencies and application entry points."""

import ast
from importlib.util import resolve_name
from pathlib import Path
import re
from unittest import TestCase

from arkrogue.spec.topics.registry import list_topics


PACKAGE = Path(__file__).resolve().parents[2] / "src" / "arkrogue"
ALLOWED_IMPORTS = {
    "core": set(),
    "materials": {"core"},
    "spec": {"core"},
    "player": {"core"},
    "tasks": {"core"},
    "assets": {"core", "materials"},
    "app": {"core", "materials", "spec", "assets", "player", "tasks"},
    "ui": {"core", "app"},
}
# C++ native capability guard in player/native/battle_record.inl is intentionally
# outside this Python/JS scan scope.
TOPIC_ID_PATTERN = re.compile(r"(?<![a-zA-Z0-9_])rogue_[1-6](?![0-9])")
REQUIRED_UI_KEYS = {
    "experimental",
    "advanced_subtitle",
    "grade_label",
    "grade_prefix",
    "entry_defaults",
    "preserve_empty_arrays",
    "operator_flags",
    "supports_level_variants",
    "auto_fill_zone_from_layer",
    "supports_box_layout",
    "error_path_hints",
}


def imported_modules(tree, package):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            if module == "arkrogue":
                for alias in node.names:
                    # The root package exposes the application through ArkRogue.
                    name = "app" if alias.name == "ArkRogue" else alias.name
                    yield node.lineno, f"arkrogue.{name}"
            else:
                yield node.lineno, module


class ModuleBoundaryTests(TestCase):
    def test_package_root_has_no_stray_modules(self):
        self.assertEqual(
            {path.name for path in PACKAGE.glob("*.py")},
            {"__init__.py", "__main__.py"},
        )

    def test_cli_imports_public_names(self):
        violations = []
        for path in sorted((PACKAGE / "cli").rglob("*.py")):
            relative = path.relative_to(PACKAGE.parent)
            package = ".".join(relative.parent.parts)
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    module = resolve_name(
                        "." * node.level + (node.module or ""), package
                    )
                    names = [f"{module}.{alias.name}" for alias in node.names]
                elif isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                else:
                    continue
                for name in names:
                    if name.startswith("arkrogue.") and any(
                        part.startswith("_") for part in name.split(".")
                    ):
                        violations.append(f"{relative}:{node.lineno} imports {name}")
        self.assertEqual(violations, [])

    def test_packages_only_import_allowed_modules(self):
        violations = []
        for layer, allowed in ALLOWED_IMPORTS.items():
            for path in sorted((PACKAGE / layer).rglob("*.py")):
                relative = path.relative_to(PACKAGE.parent)
                package = ".".join(relative.parent.parts)
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for line, module in imported_modules(tree, package):
                    root, _, remainder = module.partition(".")
                    target = remainder.partition(".")[0]
                    if root == "arkrogue" and target != layer and target not in allowed:
                        violations.append(f"{relative}:{line} imports {module}")
        self.assertEqual(violations, [])

    def test_no_hardcoded_topic_ids_outside_topics(self):
        violations = []
        for path in sorted(PACKAGE.rglob("*")):
            if path.suffix not in (".py", ".js") or "topics" in path.parts:
                continue
            relative = path.relative_to(PACKAGE.parent)
            text = path.read_text(encoding="utf-8")
            for lineno, line in enumerate(text.splitlines(), 1):
                if TOPIC_ID_PATTERN.search(line):
                    violations.append(f"{relative}:{lineno}: {line.strip()}")
        self.assertEqual(violations, [])

    def test_registered_topics_satisfy_ui_contract(self):
        topics = list_topics()
        self.assertGreaterEqual(len(topics), 1)
        for topic in topics:
            with self.subTest(topic=topic.ID):
                desc = topic.describe()
                ui = desc.get("ui")
                self.assertIsInstance(ui, dict)
                missing = REQUIRED_UI_KEYS - ui.keys()
                self.assertEqual(missing, set())
                self.assertIsInstance(ui["experimental"], bool)
                self.assertIsInstance(ui["preserve_empty_arrays"], list)
                self.assertIsInstance(ui["operator_flags"], list)
                self.assertIsInstance(ui["error_path_hints"], list)
                self.assertIsInstance(ui["supports_level_variants"], bool)
                self.assertIsInstance(ui["auto_fill_zone_from_layer"], bool)
                self.assertIsInstance(ui["supports_box_layout"], bool)
                entry_defaults = ui["entry_defaults"]
                self.assertTrue(
                    entry_defaults is None or isinstance(entry_defaults, dict)
                )
                for flag in ui["operator_flags"]:
                    self.assertIsInstance(flag, dict)
                    self.assertTrue(flag.get("key"))
                    self.assertTrue(flag.get("label"))
                    target = flag.get("target")
                    self.assertIsInstance(target, str)
                    self.assertTrue(
                        target.startswith("root:") or target.startswith("topic:")
                    )
