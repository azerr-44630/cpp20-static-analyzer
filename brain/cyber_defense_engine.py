"""Heuristic payload review signals; this is not a blocking firewall."""
import re


class CyberDefenseEngine:
    def __init__(self):
        self.review_patterns = [
            r"(\bDROP\b|\bDELETE\b|\bINSERT\b).*\bFROM\b",
            r"<script.*?>.*?</script>",
            r"(\bexec\b|\beval\b|\bsystem\b)\s*\(",
            r"\.\./\.\./",
            r"(\bunion\b.*\bselect\b)",
        ]

    def inspect_payload(self, raw_input: str):
        if not isinstance(raw_input, str):
            return {"status": "REVIEW_REQUIRED", "reason": "Payload is not text; manual validation is required."}
        for pattern in self.review_patterns:
            if re.search(pattern, raw_input, re.IGNORECASE | re.DOTALL):
                return {
                    "status": "REVIEW_REQUIRED",
                    "reason": "A heuristic suspicious pattern matched; this is not proof of an attack.",
                    "matched_rule": pattern,
                }
        return {
            "status": "NO_PATTERN_MATCH",
            "reason": "No configured heuristic matched; this is not a security clearance.",
        }
