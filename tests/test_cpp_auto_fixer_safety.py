import tempfile
import unittest
from pathlib import Path

from skills.cpp_analyzer.auto_fixer import AutoFixer, show_fix_history


class AutoFixerSafetyTests(unittest.TestCase):
    def test_dry_run_previews_without_touching_source_or_database(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "sample.cpp"
            database = root / "agent-memory.sqlite"
            original = "int* values = new int[8];\n"
            source.write_text(original, encoding="utf-8")

            fixer = AutoFixer(db_path=str(database), dry_run=True)
            self.assertFalse(database.exists())
            self.assertTrue(
                fixer.fix_file(
                    str(source),
                    [{"file": str(source), "line": 1}],
                )
            )

            self.assertEqual(source.read_text(encoding="utf-8"), original)
            self.assertFalse(database.exists())

    def test_write_mode_fails_closed_without_mutating_source_or_database(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "sample.cpp"
            database = root / "agent-memory.sqlite"
            original = "int* values = new int[8];\n"
            source.write_text(original, encoding="utf-8")

            fixer = AutoFixer(db_path=str(database), dry_run=False)
            with self.assertRaisesRegex(RuntimeError, "Automatic C\\+\\+ source rewriting is disabled"):
                fixer.fix_file(
                    str(source),
                    [{"file": str(source), "line": 1}],
                )

            self.assertEqual(source.read_text(encoding="utf-8"), original)
            self.assertFalse(database.exists())

    def test_write_mode_is_rejected_before_scanning(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            fixer = AutoFixer(db_path=str(Path(temp_dir) / "agent-memory.sqlite"), dry_run=False)
            with self.assertRaisesRegex(RuntimeError, "Automatic C\\+\\+ source rewriting is disabled"):
                fixer.run_fixes(temp_dir)

    def test_fix_history_does_not_create_a_missing_database(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "missing.sqlite"
            show_fix_history(str(database))
            self.assertFalse(database.exists())


if __name__ == "__main__":
    unittest.main()
