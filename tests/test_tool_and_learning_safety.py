import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from brain.learning_engine import LearningEngine
from brain.memory_manager import MemoryManager
from brain.tool_manager import ToolManager
from core.allowlist import is_allowed, load_allowlist, check_or_block
from core.safe_http import SafeHTTPError, safe_http_get


class FakeResponse:
    def __init__(self, status=200, headers=None, body=b"ok"):
        self.status = status
        self._headers = headers or {"Content-Type": "text/plain; charset=utf-8", "Content-Length": str(len(body))}
        self._body = body

    def getheaders(self):
        return list(self._headers.items())

    def read(self, _limit):
        return self._body


class FakeConnection:
    responses = []
    connected_ips = []

    def __init__(self, host, port, timeout=None, **kwargs):
        self.host = host
        self.port = port
        self.timeout = timeout

    def request(self, method, path, headers=None):
        self.connected_ips.append(self._create_connection((self.host, self.port), self.timeout, None))

    def getresponse(self):
        return self.responses.pop(0)

    def close(self):
        pass


class ToolAndLearningSafetyTests(unittest.TestCase):
    def test_calculator_accepts_only_bounded_arithmetic(self):
        self.assertEqual(ToolManager._safe_calculate("1 + 2 * (3 - 1)"), 5)
        self.assertEqual(ToolManager._safe_calculate("2 ** 8"), 256)

    def test_calculator_rejects_code_execution_and_names(self):
        for expression in (
            "__import__('os').system('id')",
            "open('/etc/passwd').read()",
            "x + 1",
            "[1, 2, 3]",
            "True",
        ):
            with self.subTest(expression=expression):
                with self.assertRaises((ValueError, SyntaxError)):
                    ToolManager._safe_calculate(expression)

    def test_calculator_bounds_large_exponents_and_division_by_zero(self):
        with self.assertRaises(ValueError):
            ToolManager._safe_calculate("2 ** 1000")
        with self.assertRaises(ZeroDivisionError):
            ToolManager._safe_calculate("10 / 0")

    def test_safe_http_rejects_private_and_local_targets(self):
        for url in (
            "http://127.0.0.1/",
            "http://10.0.0.1/",
            "http://[::1]/",
            "http://localhost/",
            "http://router.local/",
            "file:///etc/passwd",
            "http://user:pass@example.com/",
            "http://example.com:8080/",
        ):
            with self.subTest(url=url):
                with self.assertRaises(SafeHTTPError):
                    safe_http_get(url)

    def test_safe_http_rejects_dns_names_resolving_to_private_addresses(self):
        records = [(2, 1, 6, "", ("192.168.1.9", 80))]
        with patch("core.safe_http.socket.getaddrinfo", return_value=records):
            with self.assertRaisesRegex(SafeHTTPError, "private"):
                safe_http_get("http://internal.example")

    def test_safe_http_pins_connection_to_validated_public_ip(self):
        records = [(2, 1, 6, "", ("1.1.1.1", 80))]
        FakeConnection.responses = [FakeResponse()]
        FakeConnection.connected_ips = []
        with patch("core.safe_http.socket.getaddrinfo", return_value=records), \
             patch("core.safe_http.http.client.HTTPConnection", FakeConnection), \
             patch("core.safe_http.socket.create_connection", return_value=object()) as connect:
            response = safe_http_get("http://public.example")
        self.assertEqual(response.peer_ip, "1.1.1.1")
        self.assertEqual(response.content, b"ok")
        self.assertEqual(connect.call_args.args[0], ("1.1.1.1", 80))

    def test_safe_http_revalidates_redirect_destination(self):
        records = [(2, 1, 6, "", ("1.1.1.1", 80))]
        FakeConnection.responses = [
            FakeResponse(302, {"Location": "http://127.0.0.1/admin"}),
        ]
        with patch("core.safe_http.socket.getaddrinfo", return_value=records), \
             patch("core.safe_http.http.client.HTTPConnection", FakeConnection), \
             patch("core.safe_http.socket.create_connection", return_value=object()):
            with self.assertRaises(SafeHTTPError):
                safe_http_get("http://public.example")

    def test_allowlist_normalizes_urls_case_and_trailing_dot(self):
        self.assertTrue(is_allowed("https://API.Example.com.:443/path", {"example.com"}))
        self.assertTrue(is_allowed("example.com", {"example.com"}))
        self.assertFalse(is_allowed("example.com.attacker.invalid", {"example.com"}))
        self.assertFalse(is_allowed("https://example.com@attacker.invalid", {"example.com"}))
        self.assertFalse(is_allowed("127.0.0.2", {"127.0.0.1"}))

    def test_allowlist_rejects_invalid_entries_and_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "targets.txt"
            path.write_text("example.com\n", encoding="utf-8")
            self.assertEqual(load_allowlist(path), {"example.com"})
            path.write_text("https://user:pass@example.com\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_allowlist(path)
            if hasattr(Path, "symlink_to"):
                target = Path(directory) / "real.txt"
                target.write_text("example.com\n", encoding="utf-8")
                link = Path(directory) / "link.txt"
                try:
                    link.symlink_to(target)
                except OSError:
                    return
                with self.assertRaises(ValueError):
                    load_allowlist(link)

    def test_check_or_block_raises_instead_of_exiting_process(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "targets.txt"
            path.write_text("example.com\n", encoding="utf-8")
            self.assertTrue(check_or_block("api.example.com", path))
            with self.assertRaises(PermissionError):
                check_or_block("attacker.invalid", path)

    def test_repeated_teaching_does_not_increase_confidence_or_activate_rule(self):
        with tempfile.TemporaryDirectory() as directory:
            db = str(Path(directory) / "memory.sqlite")
            memory = MemoryManager(db)
            memory.add_rule("eval", "CODE_EXECUTION_RISK", confidence=0.99)
            memory.add_rule("eval", "CODE_EXECUTION_RISK", confidence=0.99)
            with sqlite3.connect(db) as conn:
                row = conn.execute("SELECT confidence,status,reviewed_by FROM rules").fetchone()
            self.assertEqual(row, (0.0, "PENDING_REVIEW", None))
            self.assertEqual(memory.get_rules(), [])

    def test_only_human_approved_rules_are_used_and_reproposal_resets_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = MemoryManager(str(Path(directory) / "memory.sqlite"))
            learning = LearningEngine(memory)
            proposal = learning.process_teach_input("eval təhlükəlidir")
            self.assertEqual(proposal["status"], "PENDING_REVIEW")
            self.assertEqual(learning.evaluate_code_against_rules("eval(user_input)"), [])
            memory.review_rule("eval", "APPROVED", "security-reviewer", "case://123")
            active = learning.evaluate_code_against_rules("eval(user_input)")
            self.assertEqual(active[0]["reviewed_by"], "security-reviewer")
            memory.add_rule("eval", "CODE_EXECUTION_RISK")
            self.assertEqual(learning.evaluate_code_against_rules("eval(user_input)"), [])

    def test_experience_outcome_is_unknown_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            db = str(Path(directory) / "memory.sqlite")
            memory = MemoryManager(db)
            memory.log_experience("action", "observe")
            with sqlite3.connect(db) as conn:
                score = conn.execute("SELECT outcome_score FROM experiences").fetchone()[0]
            self.assertIsNone(score)


if __name__ == "__main__":
    unittest.main()
