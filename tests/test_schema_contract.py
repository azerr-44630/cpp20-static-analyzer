"""Draft 2020-12 validation for the public RSE v1 JSON contracts.

These tests validate the schemas themselves and exercise representative accepted
and rejected wire payloads. Runtime service behavior is tested separately.
"""
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "schemas"


def load_validator(name: str) -> Draft202012Validator:
    schema = json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


class SchemaContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.request = load_validator("analysis-job-request.v1.schema.json")
        cls.response = load_validator("analysis-job-response.v1.schema.json")

    def test_request_accepts_minimal_valid_python_snapshot(self):
        payload = {
            "schema_version": "1.0",
            "repository": {
                "repository_id": "azerr-44630/cpp20-static-analyzer",
                "revision": "a" * 40,
            },
            "files": [{"path": "src/main.py", "content": "print('safe')\n"}],
        }
        self.assertEqual(list(self.request.iter_errors(payload)), [])

    def test_request_rejects_unknown_fields_and_non_python_files(self):
        base = {
            "schema_version": "1.0",
            "repository": {"repository_id": "repo", "revision": "b" * 40},
            "files": [{"path": "README.md", "content": "text"}],
        }
        self.assertTrue(list(self.request.iter_errors(base)))
        base["files"] = [{"path": "src/main.py", "content": "pass"}]
        base["unexpected"] = True
        self.assertTrue(list(self.request.iter_errors(base)))

    def test_request_rejects_traversal_and_windows_paths(self):
        payload = {
            "schema_version": "1.0",
            "repository": {"repository_id": "repo", "revision": "c" * 40},
            "files": [{"path": "../outside.py", "content": "pass"}],
        }
        self.assertTrue(list(self.request.iter_errors(payload)))
        payload["files"] = [{"path": "C:/repo/main.py", "content": "pass"}]
        self.assertTrue(list(self.request.iter_errors(payload)))
        payload["files"] = [{"path": "backend/a:b.py", "content": "pass"}]
        self.assertTrue(list(self.request.iter_errors(payload)))
        payload["files"] = [{"path": "src\\\\main.py", "content": "pass"}]
        self.assertTrue(list(self.request.iter_errors(payload)))

    def test_request_rejects_invalid_revision_and_empty_snapshot(self):
        payload = {
            "schema_version": "1.0",
            "repository": {"repository_id": "repo", "revision": "not-a-sha"},
            "files": [],
        }
        self.assertTrue(list(self.request.iter_errors(payload)))

    def test_response_accepts_queued_job(self):
        payload = {
            "schema_version": "1.0",
            "job_id": "123e4567-e89b-12d3-a456-426614174000",
            "status": "queued",
            "created_at": "2026-12-14T00:00:00Z",
            "started_at": None,
            "completed_at": None,
            "analyzer_version": None,
            "rule_set_version": None,
            "source_revision": None,
            "findings": [],
            "error": None,
        }
        self.assertEqual(list(self.response.iter_errors(payload)), [])

    def test_response_rejects_failed_job_with_findings_or_without_error(self):
        payload = {
            "schema_version": "1.0",
            "job_id": "123e4567-e89b-12d3-a456-426614174000",
            "status": "failed",
            "created_at": "2026-12-14T00:00:00Z",
            "started_at": None,
            "completed_at": None,
            "analyzer_version": None,
            "rule_set_version": None,
            "source_revision": None,
            "findings": [],
            "error": None,
        }
        self.assertTrue(list(self.response.iter_errors(payload)))
        payload["error"] = {"code": "analysis_failed", "message": "Analysis failed"}
        self.assertEqual(list(self.response.iter_errors(payload)), [])


if __name__ == "__main__":
    unittest.main()
