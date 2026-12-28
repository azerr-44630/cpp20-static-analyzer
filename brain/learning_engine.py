"""Rule proposal and evaluation. Unreviewed teaching input is never activated."""
import re

from brain.memory_manager import MemoryManager


class LearningEngine:
    def __init__(self, memory_manager: MemoryManager):
        self.mm = memory_manager

    def process_teach_input(self, text: str):
        """Extract a candidate rule and queue it for explicit human review."""
        if not isinstance(text, str) or len(text) > 10_000:
            return {"status": "REJECTED_INPUT", "details": "Təlim mətni düzgün deyil və ya çox uzundur."}
        match = re.search(
            r"([\w\(\)\._]{1,120})\s+(istifadə etmək|təhlükəli|riskli|qadağandır)",
            text.lower(),
        )
        if not match:
            return {"status": "NO_RULE_EXTRACTED", "details": "Qayda şablonu aşkar edilmədi."}
        symbol = match.group(1).strip()
        category = "CODE_EXECUTION_RISK" if "eval" in symbol or "exec" in symbol else "SECURITY_WARNING"
        self.mm.add_rule(
            trigger_pattern=symbol,
            risk_category=category,
            source="HUMAN_PROPOSED",
        )
        return {
            "status": "PENDING_REVIEW",
            "rule": f"RULE: '{symbol}' -> {category}",
            "details": "Qayda təklif kimi saxlanıldı; yoxlanmadan aktiv analizdə istifadə edilməyəcək.",
        }

    def evaluate_code_against_rules(self, code_snippet: str):
        if not isinstance(code_snippet, str):
            return []
        detected = []
        for trigger, category, reviewer in self.mm.get_rules():
            if trigger in code_snippet.lower():
                detected.append({
                    "pattern": trigger,
                    "risk_category": category,
                    "review_status": "APPROVED",
                    "reviewed_by": reviewer,
                })
        return detected
