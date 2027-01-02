"""Verify Lua parameters and recovery from on-disk Player records."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import json

from arkrogue.player.run_recovery import (
    canonical_params_sha256,
    match_archive_pair,
    recover_bound_run,
    verified_params,
    wait_for_stable_json,
)


class ParameterTests(TestCase):
    def test_canonical_digest_preserves_unicode_and_sorts_nested_keys(self):
        params = {"name": "先锋", "delay": {"b": 2, "a": 1}}
        expected = sha256('{"delay":{"a":1,"b":2},"name":"先锋"}'.encode()).hexdigest()
        self.assertEqual(canonical_params_sha256(params), expected)
        self.assertEqual(verified_params(params, expected), params)
        self.assertIsNone(canonical_params_sha256(None))
        with self.assertRaises(ValueError):
            canonical_params_sha256({"delay": float("nan")})

    def test_missing_params_require_empty_object_digest(self):
        self.assertEqual(verified_params(None, canonical_params_sha256({})), {})
        with self.assertRaisesRegex(ValueError, "缺失"):
            verified_params(None, None)
        with self.assertRaisesRegex(ValueError, "摘要"):
            verified_params({"col": 2}, canonical_params_sha256({"col": 1}))

    def test_size_limit_applies_without_digest(self):
        with self.assertRaisesRegex(ValueError, "32 KiB"):
            verified_params({"name": "字" * 11000}, None)


class ArchiveRecoveryTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.archive_path = self.root / "player-120-1-3.json"
        self.report_path = self.archive_path.with_suffix(".lua.json")
        self.frozen = {"roguelike": {"seed": 42}}
        identity = dict(pid=120, session=3, snapshot_sha256="a" * 64)
        self.archive = dict(identity, input=self.frozen, experiment_id="run")
        self.report = dict(
            identity,
            experiment_id="run",
            script_sha256="b" * 64,
            params_sha256="c" * 64,
        )

    def test_only_stable_json_objects_are_read(self):
        path = self.archive_path
        self.assertIsNone(wait_for_stable_json(path, timeout=0))
        for raw in (b"{", b"[]", b"null"):
            with self.subTest(raw=raw):
                path.write_bytes(raw)
                self.assertIsNone(wait_for_stable_json(path, timeout=0))
        path.write_bytes(b'{"pid":120}')
        temporary = path.with_suffix(".json.tmp")
        temporary.touch()
        self.assertIsNone(wait_for_stable_json(path, timeout=0))
        temporary.unlink()
        self.assertEqual(wait_for_stable_json(path, timeout=0), {"pid": 120})

    def test_missing_and_partial_pair(self):
        self.archive_path.write_bytes(json.dumps(self.archive).encode())
        self.assertEqual(
            match_archive_pair(self.archive_path, self.report_path),
            (False, "missing_pair_file", None, None),
        )
        self.report_path.write_bytes(b"{")
        self.assertEqual(
            match_archive_pair(self.archive_path, self.report_path),
            (False, "unreadable_or_incomplete_json", None, None),
        )

    def test_pair_and_expected_identity_must_agree(self):
        for change, expected, reason in (
            (dict(pid=121), {}, "pair_identity_mismatch"),
            (dict(session=4), {}, "pair_identity_mismatch"),
            (dict(snapshot_sha256="d" * 64), {}, "pair_identity_mismatch"),
            (
                dict(experiment_id="other"),
                dict(expected_experiment_id="run"),
                "experiment_id_mismatch",
            ),
            ({}, dict(expected_pid=121), "pid_mismatch"),
            ({}, dict(expected_session=4), "session_mismatch"),
            ({}, dict(expected_script_sha256="d" * 64), "different_script_sha256"),
            ({}, dict(expected_frozen={}), "frozen_input_mismatch"),
            ({}, dict(expected_params_sha256="d" * 64), "params_sha256_mismatch"),
        ):
            with self.subTest(change=change, expected=expected):
                report = self.report | change
                self.assertEqual(
                    match_archive_pair(
                        self.archive_path,
                        self.report_path,
                        archive=self.archive,
                        report=report,
                        **expected,
                    ),
                    (False, reason, self.archive, report),
                )

    def test_legacy_pair_without_experiment_id_requires_bound_input_and_script(self):
        del self.archive["experiment_id"]
        del self.report["experiment_id"]
        request = dict(run_id="run", script_sha256=self.report["script_sha256"])

        def match(**kwargs):
            return match_archive_pair(
                self.archive_path,
                self.report_path,
                request=request,
                archive=self.archive,
                report=self.report,
                **kwargs,
            )[:2]

        self.assertEqual(match(), (False, "insufficient_identity_evidence"))
        self.assertEqual(
            match(expected_frozen=self.frozen),
            (False, "unbound_request_missing_experiment_id"),
        )
        request["binding"] = dict(pid=120, session=3)
        self.assertEqual(match(expected_frozen=self.frozen), (True, "matched"))

    def test_recover_only_unique_bound_pair(self):
        def recover():
            return recover_bound_run(
                self.root,
                pid=120,
                session=3,
                experiment_id="run",
                expected_script_sha256=self.report["script_sha256"],
                expected_params_sha256=self.report["params_sha256"],
                expected_frozen=self.frozen,
                timeout=0,
            )

        archive = json.dumps(self.archive).encode()
        report = json.dumps(self.report).encode()
        self.archive_path.write_bytes(archive)
        other = self.root / "player-120-2-3.json"
        other_report = other.with_suffix(".lua.json")
        other_report.write_bytes(report)
        self.assertIsNone(recover())
        self.report_path.write_bytes(report)
        other.write_bytes(archive)
        other_report.write_bytes(
            json.dumps(self.report | {"script_sha256": "d" * 64}).encode()
        )
        self.assertEqual(
            recover(),
            dict(
                pid=120,
                session=3,
                record=str(self.archive_path),
                report_path=str(self.report_path),
                recovered=True,
            ),
        )
        other_report.write_bytes(report)
        self.assertIsNone(recover())
