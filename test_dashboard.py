import json
from datetime import datetime, timezone
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import dashboard


class SnapshotTest(unittest.TestCase):
    def test_partial_snapshot_falls_back_to_history_without_exposing_address(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            stamp = datetime.now(timezone.utc).isoformat()
            record = {"time": stamp, "warnings": [], "errors": [], "tailscale_ip": "100.64.0.25",
                      "wsl_memory_available_gib": 8, "windows_c_free_gib": 200}
            (path / "latest.json").write_text("{", encoding="utf-8")
            (path / "status.jsonl").write_text(json.dumps(record) + "\n{", encoding="utf-8")
            windows = {"boot_at": "2026-01-15T10:00:00.1234567Z", "model_status": 401}
            with patch.object(dashboard, "command", side_effect=[json.dumps(windows), "active", "100.64.0.25"]), \
                    patch.object(dashboard, "workbench_status", return_value=200):
                result = dashboard.collect_snapshot(path, path / "backup-status.json")

        self.assertEqual(result["sampled_at"], stamp)
        self.assertEqual(result["metrics"]["memory"]["samples"], [8])
        self.assertEqual([service["state"] for service in result["services"]], ["up", "up", "up"])
        self.assertEqual(result["timeline"][0]["title"], "Monitor check passed")
        self.assertNotIn("100.64.0.25", json.dumps(result))
        self.assertIsNone(result["backup"])

    def test_backup_status_exposes_only_verification_time_and_scope(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "backup-status.json"
            verified = "2026-01-15T10:00:00+00:00"
            path.write_text(json.dumps({"verified_at": verified, "scope": "local", "filename": "private.zip"}),
                            encoding="utf-8")
            self.assertEqual(dashboard.backup_status(path), {"verified_at": verified, "scope": "local"})
            path.write_text('{"verified_at":"not a date","scope":"local"}', encoding="utf-8")
            self.assertIsNone(dashboard.backup_status(path))


class DashboardRoutesTest(unittest.TestCase):
    def test_live_view_only_serves_allowed_routes_to_loopback_host(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), dashboard.DashboardHandler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            client = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                client.request("GET", "/")
                response = client.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn(b'data-mode="live"', response.read())
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                self.assert_status(client, "/api/snapshot", 403, headers={"Host": "other.invalid"})
                self.assert_status(client, "/demo.json", 404)
                self.assert_status(client, "/../monitor_lab.py", 404)
                with patch.object(dashboard, "collect_snapshot", return_value={"sampled_at": None}):
                    client.request("GET", "/api/snapshot")
                    response = client.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(json.load(response), {"sampled_at": None})
            finally:
                client.close()
                server.shutdown()
                thread.join()

    def assert_status(self, client, path, status, headers=None):
        client.request("GET", path, headers=headers or {})
        response = client.getresponse()
        self.assertEqual(response.status, status)
        response.read()
