"""Loopback HTTP tests for the replay library and resident request routing."""

from http.client import HTTPConnection
import json
from tempfile import TemporaryDirectory
import threading
import unittest

from arkrogue.app import ArkRogue
from arkrogue.player.replay_bundle import save_auto_replay
from arkrogue.ui.server import create_ui_server
from tests.player.test_replay_bundle import sample_bundle


class _RoutingService(ArkRogue):
    """Observe requests at the boundary with local materials and the resident."""

    def inspect_replay(self, bundle):
        self.inspected = bundle
        return {"warnings": ["材料版本不同"], **self.render_replay_guide(bundle)}

    def start_replay(self, bundle, *, pid=None):
        self.submitted = (bundle, pid)
        return {"session": 9, "warnings": []}


class UiReplayTests(unittest.TestCase):
    def setUp(self):
        self.service = self.enterContext(
            _RoutingService(self.enterContext(TemporaryDirectory()))
        )
        self.server = self.enterContext(create_ui_server(service=self.service))
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def request(self, suffix="", data=None, *, status=200, token=True, host=None):
        connection = HTTPConnection(*self.server.server_address, timeout=10)
        headers = {"X-ArkRogue-Token": self.server.token} if token else {}
        if host:
            headers["Host"] = host
        try:
            connection.request(
                "GET" if data is None else "POST",
                "/api/replays" + suffix,
                body=json.dumps(data).encode() if data is not None else None,
                headers=headers,
            )
            response = connection.getresponse()
            result = json.loads(response.read())
            self.assertEqual(response.status, status, result)
            return result
        finally:
            connection.close()

    def test_replay_read_and_write_require_token_and_loopback(self):
        for path in ("", "/auto/abc", "/saved/abc/guide"):
            self.request(path, token=False, status=403)
        self.request("/save", {}, token=False, status=403)
        self.request(host="example.org", status=403)
        self.request("/save", {"bundle": {}}, status=400)
        self.request("/delete", {"id": "abc", "bucket": ".."}, status=400)
        self.assertEqual(self.request(), {"auto": [], "saved": []})

    def test_library_lifecycle_and_downloads(self):
        bundle = save_auto_replay(self.service.state, sample_bundle())
        item = self.request()["auto"][0]
        path = "/auto/" + item["id"]
        self.assertEqual(
            self.request(path), {"bundle": bundle, "filename": item["filename"]}
        )
        guide = self.request(path + "/guide")
        self.assertTrue(guide["filename"].endswith(".axis.md"))
        self.assertIn("操作轴", guide["markdown"])
        self.assertIn("steps", guide["guide"])

        saved = self.request("/save", {})
        self.assertNotEqual(saved["id"], item["id"])
        ref = {"bucket": "saved", "id": saved["id"]}
        self.request("/rename", {**ref, "name": "测试归档"})
        renamed = self.request()["saved"][0]
        self.assertEqual(renamed["name"], "测试归档")
        self.assertIn("测试归档", renamed["filename"])
        self.assertEqual(self.request("/delete", ref), {"deleted": saved["id"]})
        self.assertEqual(self.request(), {"auto": [item], "saved": []})

    def test_import_inspect_save_and_start_by_id_or_bundle(self):
        bundle = sample_bundle()
        inspection = self.request("/inspect", {"bundle": bundle})
        self.assertEqual(self.service.inspected, bundle)
        self.assertIn("材料版本不同", inspection["warnings"])
        self.assertIn("操作轴", inspection["markdown"])
        imported = self.request("/save", {"bundle": bundle, "name": "外部记录"})
        self.assertEqual(imported["name"], "外部记录")
        self.request("/start", {"bucket": "saved", "id": imported["id"], "pid": "123"})
        self.assertEqual(self.service.submitted, (imported, 123))
        response = self.request("/start", {"bundle": bundle, "pid": 234})
        self.assertEqual(response["session"], 9)
        self.assertEqual(self.service.submitted, (bundle, 234))
