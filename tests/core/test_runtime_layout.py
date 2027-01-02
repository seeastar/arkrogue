import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class DefaultStateRootTests(unittest.TestCase):
    def test_release_default_path_is_readable_as_utf8_under_gbk(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            program = root / "release"
            (program / "src/arkrogue/core").mkdir(parents=True)
            (program / "release.json").write_text("{}", encoding="utf-8")
            shutil.copyfile(
                Path(__file__).resolve().parents[2]
                / "src/arkrogue/core/runtime_paths.py",
                program / "src/arkrogue/core/runtime_paths.py",
            )
            local_app_data = root / "张三" / "AppData" / "Local"
            env = dict(os.environ)
            env.pop("ARKROGUE_STATE_ROOT", None)
            env.pop("ARKROGUE_SETTINGS_PATH", None)
            env["PYTHONPATH"] = str(program / "src")
            env["LOCALAPPDATA"] = str(local_app_data)
            env["PYTHONIOENCODING"] = "gbk"
            output = subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    "import json; from arkrogue.core.runtime_paths import resolve_runtime_paths; "
                    "print(json.dumps({'state_root': str(resolve_runtime_paths().state)}))",
                ],
                cwd=program,
                env=env,
            )
            self.assertEqual(
                json.loads(output.decode("utf-8")),
                {"state_root": str(local_app_data / "ArkRogue")},
            )
            self.assertFalse(local_app_data.exists())


class SafePathResolverTests(unittest.TestCase):
    def test_safe_path_resolver_matches_safe_path_and_blocks_escapes(self):
        from arkrogue.core.layout import SafePathResolver, os_path, safe_path

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            base = root / "base"
            outside = root / "outside"
            nested = base / "a" / "b"
            nested.mkdir(parents=True)
            outside.mkdir()
            first = nested / "first.ab"
            second = nested / "second.ab"
            first.write_bytes(b"1")
            second.write_bytes(b"2")
            (outside / "secret.ab").write_bytes(b"x")

            resolver = SafePathResolver(base)
            self.assertEqual(resolver("a/b/first.ab"), safe_path(base, "a/b/first.ab"))
            self.assertEqual(
                resolver("a/b/second.ab"), safe_path(base, "a/b/second.ab")
            )
            self.assertEqual(
                resolver("a/b/missing.ab"), safe_path(base, "a/b/missing.ab")
            )
            self.assertIn(("a", "b"), resolver._parents)

            for invalid in ("../outside/secret.ab", "/abs.ab", "a\\b.ab", "C:a.ab"):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    resolver(invalid)

            escape = base / "escape"
            if os.name == "nt":
                from _winapi import CreateJunction

                CreateJunction(str(outside), str(escape))
                self.addCleanup(
                    lambda: escape.rmdir() if escape.is_junction() else None
                )
            else:
                escape.symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "越出指定目录"):
                resolver("escape/secret.ab")

            self.assertEqual(os_path(first), Path(os.path.abspath(str(first))))
            self.assertEqual(
                os_path(str(first) + os.sep), Path(os.path.abspath(str(first) + os.sep))
            )
