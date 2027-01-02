"""Check direct source selection, durable output and resident cache propagation."""

from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from arkrogue.app import ArkRogue, prepare_battle_input
from arkrogue.assets.conversion import player_builder
from arkrogue.assets.conversion.selection import SourceDescriptor, prepare_selection
from arkrogue.assets.conversion.store import MUTABLE_MANIFEST, prepare_shared


def digest(data):
    return hashlib.sha256(data).hexdigest()


class DirectOfficialConversionTests(unittest.TestCase):
    def test_default_passes_official_descriptor_and_keeps_existing_plan(self):
        relative = "Arknights_Data/PersistentData/Bundles/a.ab"
        source = {
            "relative_path": relative,
            "path": "official/a.ab",
            "bytes": 6,
            "sha256": "a" * 64,
            "official_md5": "b" * 32,
            "official_digest_format": "md5",
        }
        plan = {
            "packages": [
                {"name": "a.ab", "status": "available_not_fixed", "source": source}
            ],
            "issues": [{"code": "content.source_not_fixed", "subject": "a.ab"}],
            "ready": False,
        }
        request = SimpleNamespace(
            materials=Path("materials"),
            python_tools=Path("python-tools"),
            codec_source=None,
        )
        with (
            patch(
                "arkrogue.assets.conversion.selection.select_fixed_paths",
                return_value=({relative}, "digest"),
            ),
            patch("arkrogue.assets.conversion.selection.fix_selected_sources") as fix,
            patch.object(
                player_builder, "prepare", return_value=Path("store")
            ) as convert,
        ):
            returned, paths, _, store = prepare_selection(
                plan,
                request,
                snapshot_sha256="input",
                staging=Path("staging"),
            )
        fix.assert_not_called()
        self.assertIs(returned, plan)
        self.assertEqual(paths, {relative})
        self.assertEqual(store, Path("store"))
        self.assertEqual(
            convert.call_args.kwargs["source_map"],
            {
                relative: SourceDescriptor(
                    "official", Path(source["path"]), "b" * 32, 6, "a" * 64
                )
            },
        )

    def test_direct_store_survives_source_removal_and_keeps_fixed_priority(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        materials = directory / "materials/version"
        official = directory / "official.ab"
        official.write_bytes(b"verified package")
        relative = "Arknights_Data/PersistentData/Bundles/a.ab"
        fixed = materials / "client" / relative
        rows = []
        for name in (
            MUTABLE_MANIFEST,
            "GameAssembly.dll",
            "Arknights_Data/il2cpp_data/Metadata/global-metadata.dat",
        ):
            path = materials / "client" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"{}")
            rows.append({"path": name, "size": 2, "sha256": digest(b"{}")})
        source = SourceDescriptor(
            "official", official, None, 16, digest(b"verified package")
        )
        manifest = {"hot_update_version": "fixture", "files": rows}
        raw = json.dumps(manifest).encode()
        converter = SimpleNamespace(
            __file__=player_builder.__file__,
            UNITY_VERSION=player_builder.UNITY_VERSION,
            load_manifest=lambda _: (manifest, raw),
            select_content_rows=player_builder.select_content_rows,
            reader_identity=lambda *_: {
                "unitypy_version": "test",
                "type_database_sha256": "test",
            },
            digest=digest,
            safe_path=player_builder.safe_path,
            serialized_core=lambda _: False,
            file_digest=player_builder.file_digest,
            prepare_offline_hot_update_list=lambda _, root, __: (
                root / MUTABLE_MANIFEST
            ).write_bytes(b"{}"),
        )

        def prepare(descriptor=source):
            return prepare_shared(
                materials,
                directory,
                None,
                {relative},
                None,
                converter,
                source_map={relative: descriptor},
            )

        root = prepare(
            SourceDescriptor(
                "official",
                official,
                hashlib.md5(b"verified package", usedforsecurity=False).hexdigest(),
                16,
                None,
            )
        )
        self.assertFalse(fixed.exists())
        self.assertEqual((root / relative).read_bytes(), b"verified package")
        (row,) = json.loads((root / "prepared.json").read_bytes())["files"]
        self.assertEqual(row["source_origin"], "official")
        self.assertEqual(row["source_sha256"], source.expected_sha256)
        official.unlink()
        self.assertEqual(prepare(), root)
        (root / relative).unlink()
        fixed.write_bytes(b"verified package")
        rows.append({"path": relative, "size": 16, "sha256": source.expected_sha256})
        self.assertEqual(prepare(), root)
        (row,) = json.loads((root / "prepared.json").read_bytes())["files"]
        self.assertEqual(row["source_origin"], "fixed")

    def test_resident_cache_objects_reach_assembly_and_are_closed(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = self.enterContext(ArkRogue(directory))
        host, resources = Mock(), Mock()
        host.snapshot.return_value = {"pid": 10}
        host.find_ready.return_value = None
        request = {"kind": "frozen", "value": {"roguelike": {"topic_id": "rogue_6"}}}
        host.start.return_value = {"session": 1}
        received = []

        def observe_wait(host, endpoint, accepted, resident, publish, **flags):
            received.append(accepted)
            start = endpoint.start
            received.append(start(request))

        def endpoint(_state, _pid, _host, start, **_):
            return nullcontext(SimpleNamespace(start=start))

        with (
            patch.object(app, "_version"),
            patch.object(app, "_topic", return_value=SimpleNamespace(ID="rogue_6")),
            patch.object(app, "_resources", return_value=resources),
            patch.object(app, "_host", return_value=nullcontext(host)),
            patch.object(app, "_frozen", return_value=request["value"]),
            patch.object(app, "_wait", side_effect=observe_wait),
            patch("arkrogue.core.state_access.state_lease", return_value=nullcontext()),
            patch("arkrogue.assets.deploy.unity_runtime.resolve_unity_runtime"),
            patch(
                "arkrogue.materials.verification.FileVerifier",
                return_value=nullcontext(Mock()),
            ),
            patch("arkrogue.player.resident.ResidentEndpoint", side_effect=endpoint),
            patch(
                "arkrogue.app.prepare_battle_input", return_value=Path("prepared.json")
            ) as prepare,
            patch(
                "arkrogue.assets.planning.planner.close_planning_cache"
            ) as close_plan,
            patch(
                "arkrogue.assets.conversion.store.close_conversion_session"
            ) as close_conversion,
        ):
            app._run(request, publish=None, resident=True)
        self.assertEqual(received, [{"session": 1}, {"session": 1}])
        first, second = [call.kwargs for call in prepare.call_args_list]
        for key, close in (
            ("planning_cache", close_plan),
            ("conversion_session", close_conversion),
        ):
            self.assertIs(first[key], second[key])
            self.assertIs(first[key], close.call_args.args[0])

        with (
            patch(
                "arkrogue.spec.resolution.ValidatedConfiguration.from_frozen"
            ) as freeze,
            patch("arkrogue.assets.planning.resolution.resolve") as resolve,
        ):
            freeze.return_value.battle_input.read.return_value = request["value"]
            resolved = Mock()
            resolve.side_effect = lambda payload, plan: (
                plan(payload),
                SimpleNamespace(battle=resolved),
            )[1]
            resources.prepare.return_value = {
                "ready": True,
                "battles": ["prepared.json"],
            }
            prepare_battle_input(resources, "version", request["value"], **first)
        self.assertIs(
            resources.plan_battle.call_args.kwargs["planning_cache"],
            first["planning_cache"],
        )
        self.assertIs(
            resources.prepare.call_args.kwargs["conversion_session"],
            first["conversion_session"],
        )

    def test_direct_store_reuses_source_md5_without_rehashing_official_file(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        materials = directory / "materials/version"
        official = directory / "official.ab"
        payload = b"verified package"
        official.write_bytes(payload)
        relative = "Arknights_Data/PersistentData/Bundles/a.ab"
        rows = []
        for name in (
            MUTABLE_MANIFEST,
            "GameAssembly.dll",
            "Arknights_Data/il2cpp_data/Metadata/global-metadata.dat",
        ):
            path = materials / "client" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"{}")
            rows.append({"path": name, "size": 2, "sha256": digest(b"{}")})
        md5_hex = hashlib.md5(payload, usedforsecurity=False).hexdigest()
        manifest = {"hot_update_version": "fixture", "files": rows}
        raw = json.dumps(manifest).encode()
        converter = SimpleNamespace(
            __file__=player_builder.__file__,
            UNITY_VERSION=player_builder.UNITY_VERSION,
            load_manifest=lambda _: (manifest, raw),
            select_content_rows=player_builder.select_content_rows,
            reader_identity=lambda *_: {
                "unitypy_version": "test",
                "type_database_sha256": "test",
            },
            digest=digest,
            safe_path=player_builder.safe_path,
            serialized_core=lambda _: False,
            file_digest=player_builder.file_digest,
            prepare_offline_hot_update_list=lambda _, root, __: (
                root / MUTABLE_MANIFEST
            ).write_bytes(b"{}"),
        )
        deferred = SourceDescriptor("official", official, md5_hex, len(payload), None)
        root = prepare_shared(
            materials,
            directory,
            None,
            {relative},
            None,
            converter,
            source_map={relative: deferred},
        )
        (entry,) = json.loads((root / "prepared.json").read_bytes())["files"]
        self.assertEqual(entry["source_md5"], md5_hex)
        self.assertEqual(entry["source_bytes"], len(payload))

        # 切新关传入 sha256=None 但匹配清单 MD5 时，无需重读官方原文件
        official.unlink()
        self.assertEqual(
            prepare_shared(
                materials,
                directory,
                None,
                {relative},
                None,
                converter,
                source_map={relative: deferred},
            ),
            root,
        )

        # 官方清单 MD5 变更时必须拒绝复用旧共享库存条目
        changed = SourceDescriptor("official", official, "0" * 32, len(payload), None)
        with self.assertRaisesRegex(ValueError, "来源改变"):
            prepare_shared(
                materials,
                directory,
                None,
                {relative},
                None,
                converter,
                source_map={relative: changed},
            )

        # 未提供 expected_md5 时应被延迟校验入口明确拒绝，而不是误判来源改变
        official.write_bytes(payload)
        no_md5 = SourceDescriptor("official", official, None, len(payload), None)
        with self.assertRaisesRegex(ValueError, "缺少有效 MD5"):
            prepare_shared(
                materials,
                directory,
                None,
                {relative},
                None,
                converter,
                source_map={relative: no_md5},
            )

        # force=True（--verify-all）时不跳过官方原文件校验
        from arkrogue.materials.verification import FileVerifier

        official.unlink()
        with (
            FileVerifier(directory, force=True) as forced_verifier,
            self.assertRaises(FileNotFoundError),
        ):
            prepare_shared(
                materials,
                directory,
                None,
                {relative},
                None,
                converter,
                verifier=forced_verifier,
                source_map={relative: deferred},
            )

        # 向后兼容：旧记录缺少 source_md5 时回退校验官方原文件
        stamp_path = root / "prepared.json"
        saved = json.loads(stamp_path.read_bytes())
        saved["files"][0].pop("source_md5")
        saved["files"][0].pop("source_bytes")
        stamp_path.write_text(json.dumps(saved), encoding="utf-8")
        official.write_bytes(payload)
        self.assertEqual(
            prepare_shared(
                materials,
                directory,
                None,
                {relative},
                None,
                converter,
                source_map={relative: deferred},
            ),
            root,
        )

    def test_battle_prep_reuses_prepared_selection_and_respects_verify_all(self):
        from arkrogue.assets.conversion.battle_prep import _prepare
        from arkrogue.assets.planning.resolution import ResolvedBattle
        from arkrogue.materials.verification import FileVerifier, file_identity

        directory = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        materials = directory / "materials/version"
        materials.mkdir(parents=True)
        manifest_path = materials / "manifest.json"
        manifest_path.write_bytes(b"{}")
        manifest_sha = digest(b"{}")
        store_root = directory / "cache/player-resources/store1"
        store_root.mkdir(parents=True)
        (store_root / "prepared.json").write_text(
            json.dumps(
                {
                    "store_id": "s" * 64,
                    "state_root": str(directory),
                    "resource_root": str(store_root / "Arknights_Data"),
                    "files": [],
                    "last_preparation": {"new_files": 1, "new_bytes": 10},
                }
            ),
            encoding="utf-8",
        )
        frozen = {"schema": "arkrogue-battle-input-v1", "config_sha256": "c" * 64}
        snapshot_path = directory / "input.json"
        snapshot_path.write_text(json.dumps(frozen), encoding="utf-8")
        snapshot_sha = digest(snapshot_path.read_bytes())
        plan = {
            "schema": "arkrogue-resource-plan-v1",
            "plan_id": "p" * 64,
            "material_version": "v1",
            "source_manifest_sha256": manifest_sha,
            "catalog_sha256": "a" * 64,
            "config_sha256": "c" * 64,
            "packages": [],
            "issues": [],
            "roots": [],
            "complete": True,
            "ready": True,
        }
        resolved = ResolvedBattle(
            json.dumps({"battle_input": frozen, "resource_plan": plan})
        )
        credential = {
            "plan_id": plan["plan_id"],
            "selected_paths": set(),
            "selection_digest": "d" * 64,
            "store_root": store_root,
            "store_stamp": file_identity((store_root / "prepared.json").stat()),
            "manifest_sha256": manifest_sha,
            "inventory_stamp": None,
        }

        with FileVerifier(directory) as verifier:
            args = SimpleNamespace(
                snapshot=snapshot_path,
                materials=materials,
                cache_root=directory / "cache/battle-resources",
                verifier=verifier,
                resolved_battles={snapshot_sha: resolved},
                prepared_selection=credential,
                verify_all=False,
            )
            with patch(
                "arkrogue.assets.conversion.battle_prep.prepare_selection",
                side_effect=AssertionError("应复用前置 prepare_selection 凭证"),
            ):
                timings = {"new_files": 1, "new_bytes": 10}
                result = _prepare(args, timings=timings)
            self.assertTrue(result["ready"])
            self.assertEqual(result["loading_seconds"]["new_files"], 1)

            args.verify_all = True
            with patch(
                "arkrogue.assets.conversion.battle_prep.prepare_selection",
                return_value=(plan, set(), "d" * 64, store_root),
            ) as prep:
                _prepare(args, timings={})
            prep.assert_called_once()
