import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from rse.cli import main


class CliTests(unittest.TestCase):
    def test_cli_requires_an_explicit_repository_argument(self):
        error = io.StringIO()
        with redirect_stderr(error), self.assertRaises(SystemExit) as raised:
            main([])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn('repository', error.getvalue())


    def test_cli_reports_missing_root_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / 'missing'
            error = io.StringIO()
            with redirect_stderr(error), self.assertRaises(SystemExit) as raised:
                main([str(missing), '--json'])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn('cannot scan repository', error.getvalue())
        self.assertNotIn('Traceback', error.getvalue())


    def test_cli_scans_only_the_explicit_root_and_emits_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'approved'
            root.mkdir()
            (root / 'sample.py').write_text('requests.get("https://example.invalid", verify=False)\n', encoding='utf-8')
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main([str(root), '--json']), 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]['id'], 'RSE-PY-001')
        self.assertEqual(payload[0]['location'], 'sample.py:1')


    @unittest.skipUnless(hasattr(os, 'symlink'), 'symlinks are unavailable')
    def test_cli_rejects_a_symlink_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'target'
            target.mkdir()
            link = Path(tmp) / 'link'
            link.symlink_to(target, target_is_directory=True)
            error = io.StringIO()
            with redirect_stderr(error), self.assertRaises(SystemExit) as raised:
                main([str(link), '--json'])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn('symlink', error.getvalue().lower())


if __name__ == '__main__':
    unittest.main()
