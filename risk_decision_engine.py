"""Deterministic review routing. This module never authorizes or performs fixes."""
from __future__ import annotations

from skills.cpp_analyzer.ast_engine import CppASTAnalyzer

DB_NAME = "agent_memory.db"


class V9RiskDecisionEngine:
    def __init__(self, db_path=DB_NAME, analyzer=None):
        # db_path retained for backwards-compatible construction; no DB writes occur.
        self.db_path = db_path
        self.analyzer = analyzer or CppASTAnalyzer()

    def evaluate_and_decide(self, directory="."):
        issues = self.analyzer.analyze_directory(directory)
        decisions = []
        for issue in issues:
            issue_type = issue.get("type", "unknown")
            # Priority is an ordering aid, not a probability or calibrated risk score.
            priority = 3 if issue_type in {"unsafe_gets", "unsafe_strcpy", "unsafe_sprintf", "unsafe_vsprintf"} else 2
            decisions.append({
                "location": f"{issue.get('file', '<unknown>')}:{issue.get('line', 0)}",
                "code": issue.get("code", ""),
                "finding_type": issue_type,
                "priority": priority,
                "risk_score": None,
                "confidence": "unassessed",
                "decision": "HUMAN_REVIEW_REQUIRED",
                "action_plan": (
                    "Review the source, bounds, ownership, call context, and reachability. "
                    "No source change or external action is authorized."
                ),
                "evidence": {
                    "rule_id": issue.get("rule_id"),
                    "engine": issue.get("engine"),
                    "confidence_label": issue.get("confidence", "review"),
                    "message": issue.get("message", ""),
                },
            })
        return decisions


if __name__ == "__main__":
    for item in V9RiskDecisionEngine().evaluate_and_decide():
        print(item)
