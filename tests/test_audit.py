import json
import tempfile
import unittest
from pathlib import Path

from rse.audit import AuditLogger, redact


class AuditTests(unittest.TestCase):
    def test_redacts_sensitive_fields_and_inline_tokens(self):
        value = redact({"password": "abc", "message": "token=supersecret"})
        self.assertEqual(value["password"], "[REDACTED]")
        self.assertIn("[REDACTED]", value["message"])
        self.assertNotIn("supersecret", value["message"])

    def test_writes_jsonl_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "logs" / "audit.jsonl"
            AuditLogger(path).log("scan", token="sensitive")
            record = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(record["event"], "scan")
            self.assertEqual(record["details"]["token"], "[REDACTED]")


if __name__ == "__main__":
    unittest.main()
