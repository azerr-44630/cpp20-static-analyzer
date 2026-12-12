import tempfile
import unittest
from pathlib import Path

from rse.permissions import ReadOnlyScope, ScopeViolation


class ReadOnlyScopeTests(unittest.TestCase):
    def test_allows_source_file_inside_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            file = root / "app.py"
            file.write_text("print('ok')", encoding="utf-8")
            self.assertEqual(ReadOnlyScope(root).authorize(file), file.resolve())

    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with tempfile.TemporaryDirectory() as outside:
                file = Path(outside) / "outside.py"
                file.write_text("x", encoding="utf-8")
                with self.assertRaises(ScopeViolation):
                    ReadOnlyScope(root).authorize(file)

    def test_rejects_env_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = root / ".env"
            env.write_text("TOKEN=do-not-read", encoding="utf-8")
            with self.assertRaises(ScopeViolation):
                ReadOnlyScope(root).authorize(env)

    def test_rejects_case_insensitive_env_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = root / ".ENV.PRODUCTION"
            env.write_text("TOKEN=do-not-read", encoding="utf-8")
            with self.assertRaises(ScopeViolation):
                ReadOnlyScope(root).authorize(env)

    def test_rejects_oversized_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "large.py"
            source.write_text("x" * 32, encoding="utf-8")
            with self.assertRaises(ScopeViolation):
                ReadOnlyScope(root, max_file_bytes=16).authorize(source)

    def test_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
            root, outside = Path(tmp), Path(other)
            target = outside / "safe.py"
            target.write_text("x", encoding="utf-8")
            link = root / "linked.py"
            link.symlink_to(target)
            with self.assertRaises(ScopeViolation):
                ReadOnlyScope(root).authorize(link)


if __name__ == "__main__":
    unittest.main()
