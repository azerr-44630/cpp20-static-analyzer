import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from rse.audit import AuditLogger, redact


class AuditTests(unittest.TestCase):
    def test_redacts_sensitive_fields_and_inline_tokens(self):
        value = redact({"password": "abc", "passwd": "also-secret", "message": "token=supersecret"})
        self.assertEqual(value["password"], "[REDACTED]")
        self.assertEqual(value["passwd"], "[REDACTED]")
        self.assertIn("[REDACTED]", value["message"])
        self.assertNotIn("supersecret", value["message"])

    def test_writes_jsonl_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "logs" / "audit.jsonl"
            AuditLogger(path).log("scan", token="sensitive")
            record = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(record["event"], "scan")
            self.assertEqual(record["details"]["token"], "[REDACTED]")

    @unittest.skipUnless(hasattr(os, "fchmod"), "POSIX file permissions required")
    def test_restricts_permissions_of_existing_log_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            path.write_text("prior\n", encoding="utf-8")
            path.chmod(0o644)
            AuditLogger(path).log("scan")
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks required")
    def test_refuses_symlink_log_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.jsonl"
            target.write_text("keep\n", encoding="utf-8")
            link = Path(tmp) / "audit.jsonl"
            link.symlink_to(target)
            with self.assertRaises(OSError):
                AuditLogger(link).log("scan")
            self.assertEqual(target.read_text(encoding="utf-8"), "keep\n")


if __name__ == "__main__":
    unittest.main()
