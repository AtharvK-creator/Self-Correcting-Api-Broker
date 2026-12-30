import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import monitor
import scap


class DeploymentTests(unittest.TestCase):
    def test_secrets_are_distinct_and_existing_install_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "prod.env"
            args = file, "localhost", "example.org", "internal", "/copies"
            scap.configure(*args)
            first = file.read_text()
            self.assertEqual(len(set(line.split("=")[1] for line in first.splitlines()[:3])), 3)
            with self.assertRaises(FileExistsError):
                scap.configure(*args)
            self.assertEqual(file.read_text(), first)

    @patch("monitor.notify")
    def test_sustained_fault_delivery_retry_repeat_and_resolution(self, send):
        alerts = monitor.Alerts()
        bad = {"api": False}
        alerts.update(bad, "", 1)
        send.assert_not_called()
        send.side_effect = OSError()
        with self.assertRaises(OSError):
            alerts.update(bad, "", 31)
        send.side_effect = None
        alerts.update(bad, "", 61)
        alerts.update(bad, "", 91)
        self.assertEqual(send.call_count, 2)
        alerts.update(bad, "", 3661)
        self.assertEqual(send.call_count, 3)
        alerts.update({"api": True}, "", 3691)
        send.assert_called_with("", set())

    @patch("monitor.probe", return_value=True)
    def test_unfinished_and_stale_archives(self, _):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / ".partial-12345678").mkdir()
            self.assertFalse(monitor.inspect(path, 24)[0]["backup"])
            archive = path / "scap-20260201T011500Z-12345678"
            archive.mkdir()
            self.assertTrue(monitor.inspect(path, 24)[0]["backup"])
            with patch("monitor.time.time", return_value=archive.stat().st_mtime + 26 * 3600):
                self.assertFalse(monitor.inspect(path, 24)[0]["backup"])

    @patch("monitor.urllib.request.build_opener")
    def test_webhook_only_sends_service_and_failed_checks(self, build):
        import json
        endpoint = "https://alerts.example.org/receiver"
        monitor.notify(endpoint, {"backup", "proxy"})
        request = build.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, endpoint)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(json.loads(request.data), {
            "service": "scap", "status": "firing", "checks": ["backup", "proxy"]
        })

    def test_unsafe_webhook(self):
        with self.assertRaises(ValueError):
            monitor.notify("http://localhost", {"api"})

    def test_failed_pre_upgrade_backup_prevents_migration(self):
        calls = []

        def dc(*args, **kwargs):
            calls.append(args)
            if args[-1] == "backup" and args[0] == "run":
                raise RuntimeError("backup failed")
            return "t"

        with self.assertRaises(RuntimeError):
            scap.deploy(dc, "local")
        self.assertFalse(any("migrate" in cmd for cmd in calls))
