import unittest

from core.target_extractor import extract_target


class TargetExtractorTests(unittest.TestCase):
    def test_extracts_valid_ipv4(self):
        self.assertEqual(extract_target("Check host 8.8.8.8 now"), "8.8.8.8")

    def test_rejects_invalid_ipv4_instead_of_returning_regex_match(self):
        self.assertIsNone(extract_target("Target 999.999.999.999"))

    def test_skips_invalid_ip_and_continues_to_valid_domain(self):
        self.assertEqual(extract_target("999.999.999.999 then example.com"), "example.com")

    def test_normalizes_valid_domain(self):
        self.assertEqual(extract_target("Audit API.Example.COM"), "api.example.com")

    def test_rejects_hyphenated_invalid_domain_labels(self):
        self.assertIsNone(extract_target("bad -evil.com"))
        self.assertIsNone(extract_target("bad evil-.com"))

    def test_rejects_empty_or_non_text_input(self):
        self.assertIsNone(extract_target(""))
        self.assertIsNone(extract_target(None))

    def test_rejects_oversized_input(self):
        self.assertIsNone(extract_target("x" * 100_001))


if __name__ == "__main__":
    unittest.main()
