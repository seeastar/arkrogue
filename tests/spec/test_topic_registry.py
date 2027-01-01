"""Check concurrent access before any built-in topic has been imported."""

import json
import subprocess
import sys
from textwrap import dedent
from unittest import TestCase


class TopicRegistryTests(TestCase):
    def test_concurrent_first_queries_return_all_builtin_topics(self):
        # A fresh interpreter keeps prior tests from warming up the registry.
        program = dedent("""
            from concurrent.futures import ThreadPoolExecutor
            import json
            from threading import Barrier
            from arkrogue import ArkRogue

            start = Barrier(6)

            def query():
                start.wait(timeout=10)
                return [topic["id"] for topic in app.list_topics()]

            with ArkRogue() as app, ThreadPoolExecutor(start.parties) as pool:
                queries = [pool.submit(query) for _ in range(start.parties)]
                print(json.dumps([query.result() for query in queries]))
        """)
        results = json.loads(
            subprocess.check_output([sys.executable, "-c", program], timeout=30)
        )
        expected = [f"rogue_{number}" for number in range(6, 0, -1)]
        self.assertEqual(results, [expected] * 6)
