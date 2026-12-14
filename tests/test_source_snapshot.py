import unittest

from rse.scanner import scan_source_snapshot


class SourceSnapshotTests(unittest.TestCase):
    def test_scans_python_source_without_filesystem_access(self):
        findings = scan_source_snapshot([
            ("backend/api.py", "import requests\nrequests.get(url, verify=False)\n"),
            ("backend/types.pyi", "class User: ..."),
        ])
        self.assertEqual([finding.id for finding in findings], ["RSE-PY-001"])
        self.assertEqual(findings[0].location, "backend/api.py:2")

    def test_rejects_empty_snapshot(self):
        with self.assertRaisesRegex(ValueError, "at least one file"):
            scan_source_snapshot([])

    def test_rejects_unsafe_or_non_normalized_paths(self):
        paths = [
            "/etc/passwd.py",
            "../outside.py",
            "backend/../outside.py",
            "backend//api.py",
            "backend\\api.py",
            "C:/repo/api.py",
            "C:api.py",
            "backend/a:b.py",
            "backend/./api.py",
            "backend/" + chr(0) + "api.py",
        ]
        for path in paths:
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    scan_source_snapshot([(path, "pass")])

    def test_rejects_excluded_directories_and_sensitive_files(self):
        paths = [
            "node_modules/package/index.py",
            ".git/config.py",
            ".env",
            ".env.production",
            "secrets.json",
        ]
        for path in paths:
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    scan_source_snapshot([(path, "secret")])

    def test_rejects_disallowed_file_types_and_duplicate_paths(self):
        with self.assertRaisesRegex(ValueError, "Python source"):
            scan_source_snapshot([("README.md", "not Python source")])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            scan_source_snapshot([("src/api.py", "pass"), ("src/api.py", "pass")])

    def test_rejects_nul_and_oversized_file_content(self):
        with self.assertRaisesRegex(ValueError, "NUL"):
            scan_source_snapshot([("src/api.py", "bad\x00source")])
        with self.assertRaisesRegex(ValueError, "maximum size"):
            scan_source_snapshot([("src/api.py", "x" * 1_048_577)])

    def test_rejects_excessive_file_count_and_aggregate_size(self):
        too_many = [(f"src/file_{index}.py", "") for index in range(501)]
        with self.assertRaisesRegex(ValueError, "file count"):
            scan_source_snapshot(too_many)

        aggregate = [(f"src/file_{index}.py", "x" * 900_000) for index in range(6)]
        with self.assertRaisesRegex(ValueError, "aggregate size"):
            scan_source_snapshot(aggregate)


if __name__ == "__main__":
    unittest.main()
