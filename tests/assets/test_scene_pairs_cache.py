"""Verify the scene mapping cache against signed material and runtime exports."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature

from arkrogue.core.layout import ResourceLayout
from arkrogue.assets.conversion.store import atomic_json
from arkrogue.assets.deploy.scene_pairs import (
    CACHE_SCHEMA,
    EXPORT_SCHEMA,
    TABLE_NAME,
    has_valid_scene_pairs,
    load_scene_pairs,
    publish_scene_pairs,
)
from arkrogue.assets.deploy.storage import cleanup_targets, storage_status
from tests.materials.test_signed_assets import sign, signing_key
from arkrogue.core.errors import DomainError


class ScenePairsCacheTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private_key, cls.public_key = signing_key()
        cls.raw = sign(cls.private_key, b"original table")

    def setUp(self):
        work = self.enterContext(TemporaryDirectory())
        self.layout = ResourceLayout(Path(work))
        self.version = SimpleNamespace(
            directory="26-11-27-15-08-30-14016618--" + "a" * 24,
            material_version="26-11-27-15-08-30-14016618",
        )
        self.exported = self.layout.staging / "export.json"
        self.source = {
            "relative_path": "Arknights_Data/PersistentData/Bundles/battle.ab",
            "bundle_sha256": "b" * 64,
        }

    def export(self, pairs, **fields):
        atomic_json(
            self.exported,
            {
                "schema": EXPORT_SCHEMA,
                "material_version": self.version.material_version,
                "pairs": pairs,
                **fields,
            },
        )

    def publish(self, raw=None):
        return publish_scene_pairs(
            self.layout,
            self.version,
            self.source,
            self.raw if raw is None else raw,
            self.public_key,
            self.exported,
        )

    def load(self, raw=None):
        return load_scene_pairs(
            self.layout, self.version, self.raw if raw is None else raw, self.public_key
        )

    def test_range_templates_are_bound_to_their_own_signed_table(self):
        from arkrogue.materials.catalog.range_templates import range_digest, read_ranges

        raw_range = sign(self.private_key, b"range table")

        def extract_text(name):
            self.assertEqual(name, "gamedata/excel/range_table")
            return raw_range, {}

        reader = SimpleNamespace(public_key=self.public_key, extract_text=extract_text)
        template = {"id": "r", "direction": 1, "grids": [{"row": -1, "col": 2}]}
        self.export({"a": "map-a"}, ranges={"r": template, "other": template})
        publish_scene_pairs(
            self.layout,
            self.version,
            self.source,
            self.raw,
            self.public_key,
            self.exported,
            range_table_sha256=range_digest(reader),
        )
        self.assertEqual(
            read_ranges(self.layout, self.version, reader), {"r": template}
        )
        raw_range = sign(self.private_key, b"new range table")
        self.assertEqual(read_ranges(self.layout, self.version, reader), {})
        self.assertEqual(self.load(), {"a": "map-a"})
        raw_range += b"modified"
        with self.assertRaises(InvalidSignature):
            read_ranges(self.layout, self.version, reader)

    def test_publishes_sorted_normalized_mapping_bound_to_signed_table(self):
        self.export({"Z": {"sceneId": "map-z", "levelId": "Z"}, "a": "map-a"})
        path = self.publish()
        self.assertEqual(path, self.layout.scene_pairs(self.version.directory))
        data = json.loads(path.read_bytes())
        self.assertEqual(
            data,
            {
                "schema": CACHE_SCHEMA,
                "material_version": self.version.material_version,
                "table_name": TABLE_NAME,
                "table_bundle": self.source["relative_path"],
                "table_bundle_sha256": self.source["bundle_sha256"],
                "table_raw_sha256": hashlib.sha256(self.raw).hexdigest(),
                "pairs": {"a": "map-a", "z": "map-z"},
            },
        )
        self.assertEqual(list(data["pairs"]), ["a", "z"])
        self.assertEqual(self.load(), data["pairs"])
        self.assertTrue(
            has_valid_scene_pairs(self.layout, self.version, self.raw, self.public_key)
        )

    def test_missing_corrupt_or_mismatched_cache_requests_initialization(self):
        def assert_missing(raw=self.raw):
            with self.assertRaises(DomainError) as caught:
                self.load(raw)
            self.assertEqual(caught.exception.code, "content.scene_pairs_missing")
            self.assertEqual(caught.exception.phase, "resource_planning")
            self.assertIn("初始化", caught.exception.recovery)
            self.assertFalse(
                has_valid_scene_pairs(self.layout, self.version, raw, self.public_key)
            )

        assert_missing()
        self.export({})
        path = self.publish()
        self.assertEqual(self.load(), {})
        assert_missing(sign(self.private_key, b"different signed table"))
        data = json.loads(path.read_bytes())
        atomic_json(path, {**data, "material_version": "another version"})
        assert_missing()
        path.write_bytes(b"{")
        assert_missing()

    def test_signature_failure_is_not_a_cache_miss(self):
        self.export({})
        bad = self.raw + b"x"
        with self.assertRaises(InvalidSignature):
            self.publish(bad)
        with self.assertRaises(InvalidSignature):
            has_valid_scene_pairs(self.layout, self.version, bad, self.public_key)

    def test_duplicate_or_wrong_version_export_preserves_previous_cache(self):
        self.export({"a": "map-a"})
        self.publish()
        self.export({"A": "map-a", "a": "map-b"})
        with self.assertRaisesRegex(DomainError, "关卡编号重复"):
            self.publish()
        self.export({}, material_version="another version")
        with self.assertRaisesRegex(DomainError, "材料版本"):
            self.publish()
        self.assertEqual(self.load(), {"a": "map-a"})

    def test_storage_recognizes_version_files_and_abandoned_exports(self):
        state = self.layout.state
        self.layout.materials(self.version.directory).mkdir(parents=True)
        self.export({})
        active = self.publish()
        old_version = "26-11-13-06-34-18-84612175"
        old = self.layout.scene_pairs(old_version)
        old.write_bytes(active.read_bytes())
        stage_root = self.layout.staging / "scene-pairs"
        abandoned = stage_root / ("123-" + "b" * 32 + ".json.tmp")
        live = stage_root / ("456-" + "a" * 32 + ".json")
        atomic_json(abandoned, {})
        atomic_json(live, {})
        with patch(
            "arkrogue.assets.deploy.storage.process_running",
            side_effect=lambda pid: pid == 456,
        ):
            status = storage_status(state)
        row = next(r for r in status["rows"] if r["path"] == "cache/scene-pairs")
        self.assertEqual(row["name"], "场景复用映射")
        self.assertCountEqual(
            status["cleanup_paths"],
            [self.layout.relative(old), self.layout.relative(abandoned)],
        )
        self.assertEqual(status["unknown_paths"], [])

        self.layout.materials(old_version).mkdir()
        with (
            patch(
                "arkrogue.materials.context.material_directory",
                return_value=self.version.directory,
            ),
            patch(
                "arkrogue.assets.deploy.storage.material_key",
                return_value=old_version,
            ),
        ):
            self.assertIn(
                self.layout.relative(old),
                cleanup_targets(
                    state,
                    active_store=None,
                    material=old_version,
                    include_obsolete=False,
                ),
            )

    def test_needs_scene_pairs_uses_verified_digest_without_catalog_reader(self):
        import sqlite3
        from contextlib import contextmanager
        from arkrogue.assets.manager import AssetManager
        from arkrogue.core.client_version import (
            LEGACY_BINARY_SHA256,
            METADATA_PATH,
            SUPPORTED_CLIENT,
        )
        from arkrogue.materials.catalog.store import PUBLIC_KEY_ASSET
        from arkrogue.materials.inventory import files_digest

        raw_range = sign(self.private_key, b"range table bytes")
        materials_dir = self.layout.materials(self.version.directory)
        catalog_dir = self.layout.catalog(self.version.directory)
        client_dir = materials_dir / "client"
        catalog_dir.mkdir(parents=True)

        rows = []

        def add_fixed(relative, payload):
            target = client_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            rows.append({"path": relative, "size": len(payload), "sha256": digest})
            return digest

        add_fixed("GameAssembly.dll", b"bin")
        add_fixed(METADATA_PATH, b"meta")
        add_fixed(PUBLIC_KEY_ASSET, b"pubkey-asset")
        idx_sha = add_fixed(
            "Arknights_Data/PersistentData/Bundles/resource.idx", b"idx"
        )
        misc_rel = "Arknights_Data/StreamingAssets/AB/Windows/misc.ab"
        misc_sha = add_fixed(misc_rel, b"misc-bundle")
        range_rel = "Arknights_Data/StreamingAssets/AB/Windows/range.ab"
        range_sha = add_fixed(range_rel, b"range-bundle")
        rows.sort(key=lambda r: r["path"])
        manifest = {
            "hot_update_version": self.version.material_version,
            "manifest_name": "resource.idx",
            "binary_pe_sha256": SUPPORTED_CLIENT["binary_pe_sha256"],
            "files": [
                {
                    **row,
                    "sha256": LEGACY_BINARY_SHA256
                    if row["path"] == "GameAssembly.dll"
                    else (
                        SUPPORTED_CLIENT["metadata_sha256"]
                        if row["path"] == METADATA_PATH
                        else row["sha256"]
                    ),
                }
                if row["path"] == "GameAssembly.dll"
                else row
                for row in rows
            ],
        }
        # 修正 metadata_sha256 与文件实际一致，确保 FileVerifier 校验通过
        manifest["files_digest_sha256"] = files_digest(manifest["files"])
        manifest_path = materials_dir / "manifest.json"
        atomic_json(manifest_path, manifest)
        manifest_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()

        res_db = catalog_dir / "resources.sqlite"
        with sqlite3.connect(res_db) as conn:
            conn.executescript(
                """
                CREATE TABLE source(sha256 TEXT);
                CREATE TABLE bundles(id INTEGER PRIMARY KEY, name TEXT);
                CREATE TABLE assets(id INTEGER PRIMARY KEY, logical_name TEXT, bundle_id INTEGER, object_name TEXT, original_path TEXT);
                """
            )
            conn.execute("INSERT INTO source VALUES (?)", (idx_sha,))
            conn.execute("INSERT INTO bundles VALUES (1, 'misc.ab'), (2, 'range.ab')")
            conn.execute(
                "INSERT INTO assets VALUES (1, ?, 1, 'battle_misc_table', 'dyn/misc.bytes')",
                (TABLE_NAME,),
            )
            conn.execute(
                "INSERT INTO assets VALUES (2, 'gamedata/excel/range_table', 2, 'range_table', 'dyn/range.bytes')"
            )
        conn.close()

        template = {"id": "r", "direction": 1, "grids": [{"row": 0, "col": 1}]}
        self.export({"a": "map-a"}, ranges={"r": template})
        publish_scene_pairs(
            self.layout,
            self.version,
            {"relative_path": misc_rel, "bundle_sha256": misc_sha},
            self.raw,
            self.public_key,
            self.exported,
            range_table_sha256=hashlib.sha256(raw_range).hexdigest(),
        )

        version = SimpleNamespace(
            directory=self.version.directory,
            material_version=self.version.material_version,
            manifest_sha256=manifest_sha,
        )
        manager = AssetManager(state=self.layout.state)
        self.addCleanup(manager.close)
        sig_sha = next(
            r["sha256"] for r in manifest["files"] if r["path"] == PUBLIC_KEY_ASSET
        )
        misc_source = {
            "logical_name": TABLE_NAME,
            "original_path": "dyn/misc.bytes",
            "bundle_id": 1,
            "relative_path": misc_rel,
            "bundle_sha256": misc_sha,
            "path_id": 10,
            "bytes": len(self.raw),
            "sha256": hashlib.sha256(self.raw).hexdigest(),
        }
        range_source = {
            "logical_name": "gamedata/excel/range_table",
            "original_path": "dyn/range.bytes",
            "bundle_id": 2,
            "relative_path": range_rel,
            "bundle_sha256": range_sha,
            "path_id": 11,
            "bytes": len(raw_range),
            "sha256": hashlib.sha256(raw_range).hexdigest(),
        }
        fake_reader = SimpleNamespace(
            public_key=self.public_key,
            signature_source_sha256=sig_sha,
            text_source=lambda stem: (
                (
                    {
                        "logical_name": TABLE_NAME,
                        "original_path": "dyn/misc.bytes",
                        "object_name": "battle_misc_table",
                    },
                    misc_rel,
                )
                if stem == TABLE_NAME
                else (
                    {
                        "logical_name": "gamedata/excel/range_table",
                        "original_path": "dyn/range.bytes",
                        "object_name": "range_table",
                    },
                    range_rel,
                )
            ),
            extract_text=lambda stem: (
                (self.raw, misc_source)
                if stem == TABLE_NAME
                else (raw_range, range_source)
            ),
        )
        source_calls = []

        @contextmanager
        def fake_source(_version):
            source_calls.append(1)
            yield self.raw, misc_source, fake_reader

        with patch.object(manager, "_scene_pairs_source", side_effect=fake_source):
            # publish_scene_pairs 发布同时即记录已验签摘要，后续首次 needs_scene_pairs 即零打开 CatalogReader
            manager.publish_scene_pairs(version, self.exported)
            self.assertEqual(len(source_calls), 1)
            self.assertFalse(manager.needs_scene_pairs(version, include_ranges=True))
            self.assertEqual(len(source_calls), 1)
            self.assertFalse(manager.needs_scene_pairs(version, include_ranges=True))
            self.assertEqual(len(source_calls), 1)
            # 缓存文件损坏时快路径直接判定需要重新导出，不打开 CatalogReader
            self.layout.scene_pairs(self.version.directory).write_bytes(b"{")
            self.assertTrue(manager.needs_scene_pairs(version, include_ranges=True))
            self.assertEqual(len(source_calls), 1)

            # 慢路径下 scene-pairs 缺失时应短路返回 True，不强行读取 range_table
            self.layout.scene_pairs(self.version.directory).unlink()
            self.layout.references.unlink()
            range_reads = []
            fake_reader.extract_text = lambda stem: (
                (self.raw, misc_source)
                if stem == TABLE_NAME
                else (
                    range_reads.append(stem)
                    or (_ for _ in ()).throw(AssertionError("不应读取 range_table"))
                )
            )
            self.assertTrue(manager.needs_scene_pairs(version, include_ranges=True))
            self.assertEqual(range_reads, [])
            self.assertEqual(len(source_calls), 2)
            # 此时仅缓存了 TABLE_NAME 未缓存 range_table；再次查询应由快路径直接短路返回 True
            self.assertTrue(manager.needs_scene_pairs(version, include_ranges=True))
            self.assertEqual(len(source_calls), 2)
