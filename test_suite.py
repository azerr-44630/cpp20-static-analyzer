"""Compatibility runner for the maintained unittest suite.

The old script created files and invoked a retired automatic source fixer.
This entrypoint now runs only the repository's isolated tests.
"""
import sys
import unittest


def run_test_suite():
    tests = unittest.defaultTestLoader.discover("tests")
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(run_test_suite())
