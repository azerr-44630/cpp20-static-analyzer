"""Rule-based contextual review hints over the current C++ syntax findings."""
from __future__ import annotations

from skills.cpp_analyzer.ast_engine import CppASTAnalyzer
from knowledge_graph import V6KnowledgeGraph

DB_NAME = "agent_memory.db"


class V7InferenceEngine:
    def __init__(self, db_path=DB_NAME, analyzer=None, knowledge_graph=None):
        self.db_path = db_path
        self.analyzer = analyzer or CppASTAnalyzer()
        self.kg = knowledge_graph or V6KnowledgeGraph(db_path)

    def run_inference(self, directory="."):
        issues = self.analyzer.analyze_directory(directory)
        inferences = []
        for issue in issues:
            issue_type = issue.get("type", "unknown")
            knowledge_key = {"raw_new_array": "raw_pointer_array", "raw_new": "manual_memory_management"}.get(issue_type, issue_type)
            connected = {step["to"] for step in self.kg.traverse_graph(knowledge_key, max_depth=2)}
            inferences.append({
                "location": f"{issue.get('file', '<unknown>')}:{issue.get('line', 0)}",
                "rule_id": "RSE-CONTEXT-REVIEW",
                "severity": "REVIEW",
                "inference": f"Parser detected {issue_type}; inspect the surrounding function and data flow.",
                "risk": "The syntax finding alone does not prove exploitability, a leak, or exception unsafety.",
                "related_knowledge": sorted(connected),
                "action": "Human review only; no automatic refactoring or runtime action.",
            })
        return inferences


if __name__ == "__main__":
    print(V7InferenceEngine().run_inference())
