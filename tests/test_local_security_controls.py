import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.audit_log import log_action
from core.license_gate import ensure_accepted, _has_valid_acceptance


class LocalSecurityControlsTests(unittest.TestCase):
    def test_license_gate_rejects_symlink_acceptance_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "target"
            target.write_text("accepted:v1\n", encoding="utf-8")
            link = root / ".license_accepted"
            try:
                link.symlink_to(target)
            except OSError:
                self.skipTest("symlinks unavailable")
            with patch("core.license_gate.ACCEPT_FILE", link):
                with self.assertRaises(PermissionError):
                    _has_valid_acceptance()

    def test_license_gate_writes_private_versioned_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            agreement = root / "LICENSE_AGREEMENT.txt"
            marker = root / ".license_accepted"
            agreement.write_text("Test license terms", encoding="utf-8")
            with patch("core.license_gate.PROJECT_ROOT", root), \
                 patch("core.license_gate.LICENSE_FILE", agreement), \
                 patch("core.license_gate.ACCEPT_FILE", marker), \
                 patch("builtins.input", return_value="bəli"):
                self.assertTrue(ensure_accepted())
            self.assertEqual(marker.read_text(encoding="utf-8").strip(), "accepted:v1")
            self.assertEqual(marker.stat().st_mode & 0o777, 0o600)

    def test_audit_log_redacts_credentials_and_writes_private_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log_dir = root / "logs"
            log_path = log_dir / "audit.log"
            with patch("core.audit_log.PROJECT_ROOT", root), \
                 patch("core.audit_log.LOG_DIR", log_dir), \
                 patch("core.audit_log.LOG_PATH", log_path):
                log_action(
                    "web_fetch", "https://example.com/?token=secret-value",
                    "ok", "Authorization: Bearer abc123 password=hidden",
                )
            record = json.loads(log_path.read_text(encoding="utf-8"))
            serialized = json.dumps(record)
            for secret in ("secret-value", "abc123", "hidden"):
                self.assertNotIn(secret, serialized)
            self.assertIn("[REDACTED]", serialized)
            self.assertEqual(log_path.stat().st_mode & 0o777, 0o600)


    def test_legacy_online_engine_uses_pinned_public_http_adapter(self):
        from brain.online_engine import OnlineEngine
        class Response:
            status_code = 200
            text = "<html><script>ignore()</script><p>Safe result text</p></html>"
        with patch("brain.online_engine.safe_http_get", return_value=Response()) as fetch:
            result = OnlineEngine().fetch_web_data("C++ security")
        self.assertIn("Safe result text", result)
        fetch.assert_called_once()
        self.assertEqual(fetch.call_args.kwargs["allowed_hosts"], {"html.duckduckgo.com"})
        self.assertEqual(fetch.call_args.kwargs["max_bytes"], 1_000_000)

    def test_legacy_online_engine_rejects_oversized_queries_without_network(self):
        from brain.online_engine import OnlineEngine
        with patch("brain.online_engine.safe_http_get") as fetch:
            result = OnlineEngine().fetch_web_data("x" * 1001)
        self.assertIn("çox uzundur", result)
        fetch.assert_not_called()

    def test_audit_log_rejects_symlink_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log_dir = root / "logs"
            log_dir.mkdir()
            target = root / "target.log"
            target.write_text("preserve", encoding="utf-8")
            link = log_dir / "audit.log"
            try:
                link.symlink_to(target)
            except OSError:
                self.skipTest("symlinks unavailable")
            with patch("core.audit_log.PROJECT_ROOT", root), \
                 patch("core.audit_log.LOG_DIR", log_dir), \
                 patch("core.audit_log.LOG_PATH", link):
                with self.assertRaises(OSError):
                    log_action("test", "target", "ok")
            self.assertEqual(target.read_text(encoding="utf-8"), "preserve")


if __name__ == "__main__":
    unittest.main()
