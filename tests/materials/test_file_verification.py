"""Check that batches avoid SQLite lookups while changed files are rehashed."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from arkrogue.materials.verification import FileVerifier


class FileVerificationTests(unittest.TestCase):
    def test_batch_cache_reuses_only_unchanged_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "materials" / "first"
            second = first.with_name("second")
            first.parent.mkdir()
            for path in (first, second):
                path.write_bytes(b"original")
            expected = hashlib.sha256(b"original").hexdigest()
            with FileVerifier(root) as verifier:
                for path in (first, second):
                    verifier.verify(path, 8, expected)

            with FileVerifier(root) as verifier:
                queries = []
                verifier.connection.set_trace_callback(queries.append)
                for path in (first, second):
                    verifier.verify(path, 8, expected)
                self.assertEqual(
                    verifier.metrics(), {"checked_bytes": 0, "verification_hits": 2}
                )
                self.assertEqual(queries, [])
                replacement = second.with_name("replacement")
                replacement.write_bytes(b"replaced")
                replacement.replace(second)
                with self.assertRaisesRegex(ValueError, "身份不符"):
                    verifier.verify(second, 8, expected)
                self.assertEqual(verifier.checked_bytes, 8)

    def test_prefix_fast_path_rejects_sibling_directories_and_within_escapes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            controlled = root / "materials" / "a..b.ab"
            sibling = root / "materials2" / "other.ab"
            within = root / "cache" / "player-resources" / "store"
            inside = within / "ok.ab"
            within_sibling = root / "cache" / "player-resources" / "store2" / "bad.ab"
            for path in (controlled, sibling, inside, within_sibling):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"original")
            expected = hashlib.sha256(b"original").hexdigest()

            with FileVerifier(root) as verifier:
                verifier.verify(controlled, 8, expected)
                verifier.verify(controlled, 8, expected)
                self.assertEqual(verifier.cache_hits, 1)
                self.assertEqual(verifier.checked_bytes, 8)

                verifier.verify(sibling, 8, expected)
                verifier.verify(sibling, 8, expected)
                self.assertEqual(verifier.cache_hits, 1)
                self.assertEqual(verifier.checked_bytes, 24)

                verifier.verify(inside, 8, expected, within=within)
                verifier.verify(inside, 8, expected, within=within)
                self.assertEqual(verifier.cache_hits, 2)

                with self.assertRaisesRegex(ValueError, "越界"):
                    verifier.verify(within_sibling, 8, expected, within=within)
