import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arkrogue.player import replay_bundle as library


def sample_bundle():
    log = dict(
        timestamp=8.5,
        signiture=dict(uniqueId=1, charId="char_123_fang"),
        op=0,
        direction=1,
        pos=dict(row=2, col=5),
        extraInfo=None,
    )
    journal = dict(
        logs=[log, dict(log, op=1)],
        randomSeed=12345,
        metadata=dict(standardPlayTime=30.5, gameResult=1, remainingLifePoint=5),
    )
    spec = dict(
        schema="arkrogue-spec-v1",
        topic_id="rogue_6",
        stage="ro6_n_3_7",
        operators=[dict(id="char_123_fang", skill=1)],
        seed=12345,
        topic=dict(exploration=dict(grade=16)),
    )
    source = dict(
        topic_id=spec["topic_id"],
        topic_name="沉沦者的黑流树海",
        stage_id=spec["stage"],
        stage_name="圆石技艺",
        stage_code="ISW-NO",
        grade=16,
        operator_count=1,
        relic_count=0,
        material_version="old",
        client_profile_id="profile",
        outcome="win",
        action_count=2,
        same_timestamp_pairs=1,
        play_time_seconds=30.5,
        remaining_life_point=5,
    )
    return dict(
        schema="arkrogue-replay-bundle-v1",
        id="abc123",
        created_utc="2026-12-31T00:00:00Z",
        spec=spec,
        frozen=None,
        source=source,
        replay=dict(topic_id=spec["topic_id"], stage_id=spec["stage"], journal=journal),
    )


class ReplayBundleTests(unittest.TestCase):
    def test_filename(self):
        bundle = sample_bundle()
        source = bundle["source"]
        self.assertEqual(library.default_replay_title(source), "圆石技艺_N16_1人_0藏")
        source.update(stage_name="a b*?/" + "关" * 70, stage_id="x" * 120)
        title = library.default_replay_title(source)
        self.assertEqual(len(title), 32)
        self.assertTrue(title.startswith("a-b关"))
        self.assertTrue(title.endswith("_N16_1人_0藏"))
        self.assertLessEqual(len(library.format_replay_filename(bundle)), 95)
        self.assertTrue(library.format_guide_filename(bundle).endswith(".axis.md"))

    def test_library(self):
        with TemporaryDirectory() as directory:
            state = Path(directory)
            bundle = sample_bundle()
            library.save_auto_replay(state, bundle)
            saved = library.promote_auto_replay(state, name="测试 /名称")
            for i in range(1, 7):
                library.save_auto_replay(
                    state,
                    dict(
                        bundle, id=f"item{i:02}", created_utc=f"2026-12-31T00:00:0{i}Z"
                    ),
                )
            records = library.list_replays(state)
            self.assertEqual(
                [r["id"] for r in records["auto"]],
                [f"item{i:02}" for i in range(6, 1, -1)],
            )
            self.assertEqual(len(records["saved"]), 1)
            renamed = library.rename_permanent_replay(state, saved["id"], "新标题")
            files = list((state / "records/replays/saved").iterdir())
            self.assertEqual(
                [p.name for p in files], [library.format_replay_filename(renamed)]
            )
            self.assertEqual(json.loads(files[0].read_bytes())["name"], "新标题")
            library.delete_replay(state, "saved", saved["id"])
            self.assertFalse(library.list_replays(state)["saved"])
            with self.assertRaises(ValueError):
                library.delete_replay(state, "../auto", "item06")

    def test_compatibility(self):
        bundle = sample_bundle()
        frozen = dict(
            roguelike=dict(topic_id="rogue_6"),
            stage=dict(id="ro6_n_3_7", node_type=1),
            operators=bundle["spec"]["operators"],
        )
        self.assertEqual(
            len(library.check_replay_compatibility(bundle, frozen, "new")), 2
        )
        frozen["operators"] = []
        with self.assertRaisesRegex(ValueError, "编队"):
            library.check_replay_compatibility(bundle, frozen, "old")
        bundle["source"]["outcome"] = "user_ended"
        with self.assertRaises(ValueError):
            library.validate_replay_bundle(bundle)

    def test_duel_confirmation_and_guide_integrity(self):
        bundle = sample_bundle()
        frozen = dict(
            roguelike=dict(topic_id="rogue_6"),
            stage=dict(id="ro6_n_3_7", node_type=262144),
            operators=bundle["spec"]["operators"],
        )
        with self.assertRaisesRegex(ValueError, "选敌确认"):
            library.check_replay_compatibility(bundle, frozen, "old")
        bundle["replay"]["duel_confirmation"] = {"frame": 0}
        bundle["guide"] = library.build_replay_guide(
            bundle["replay"], spec=bundle["spec"]
        )
        self.assertEqual(
            len(library.check_replay_compatibility(bundle, frozen, "old")), 1
        )
        bundle["guide"]["setup"]["duel_confirmation_frame"] = 1
        with self.assertRaisesRegex(ValueError, "选敌确认"):
            library.validate_replay_bundle(bundle)

    def test_offline_guide_and_save_from_cli(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from arkrogue.cli.app import main

        with TemporaryDirectory() as directory, redirect_stdout(StringIO()) as output:
            state = Path(directory)
            library.save_auto_replay(state, sample_bundle())
            path = state / "export.axis.md"
            self.assertEqual(
                main(
                    [
                        "--state",
                        directory,
                        "replay",
                        "--axis",
                        "--latest",
                        "--guide-out",
                        str(path),
                    ]
                ),
                0,
            )
            self.assertEqual(output.getvalue(), path.read_text())
            self.assertIn("与上步同时间戳", path.read_text())
            self.assertEqual(
                main(["--state", directory, "replay", "--save", "--name", "测试"]), 0
            )
            self.assertEqual(library.list_replays(state)["saved"][0]["name"], "测试")

    def test_long_paths_and_manual_end(self):
        from arkrogue.core.layout import os_path
        from arkrogue import ArkRogue

        with TemporaryDirectory() as directory:
            state = Path(directory) / ("a" * 100) / ("b" * 100) / "长目录"
            record = library.save_permanent_replay(state, sample_bundle(), name="CON")
            self.assertEqual(record["name"], "_CON")
            renamed = library.rename_permanent_replay(
                state, record["id"], "长标题" * 40
            )
            self.assertEqual(len(renamed["name"]), 32)
            self.assertEqual(library.load_replay(state, "saved", record["id"]), renamed)
            library.delete_replay(state, "saved", record["id"])
            path = Path(directory) / "record.json"
            path.write_text(json.dumps({"outcome": "user_ended"}))
            os_path(str(path) + ".ops.json").write_text("{}")
            with ArkRogue(directory) as service:
                self.assertIsNone(service._archive_replay(path, {}, None))
                self.assertEqual(service.list_replays()["auto"], [])
