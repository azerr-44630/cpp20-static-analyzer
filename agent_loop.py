"""Compatibility adapter from the current parser findings to the knowledge graph."""
from __future__ import annotations

from skills.cpp_analyzer.ast_engine import CppASTAnalyzer
from knowledge_graph import V6KnowledgeGraph

DB_NAME = "agent_memory.db"


class AgentCore:
    def __init__(self, db_path=DB_NAME, analyzer=None, knowledge_graph=None):
        self.db_path = db_path
        self.analyzer = analyzer or CppASTAnalyzer()
        self.knowledge_graph = knowledge_graph or V6KnowledgeGraph(db_path)

    def run_agentic_analysis(self, cpp_code: str):
        """Analyze supplied code and return evidence-backed review context."""
        findings = self.analyzer.analyze_code(cpp_code) if hasattr(self.analyzer, "analyze_code") else []
        # The production analyzer exposes analyze_file/analyze_directory, not analyze_code.
        # Use a temporary source file only when explicitly requested through this adapter.
        if not findings:
            import tempfile
            from pathlib import Path
            with tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / "snippet.cpp"
                source.write_text(cpp_code, encoding="utf-8")
                findings = self.analyzer.analyze_file(str(source))
        results = []
        for finding in findings:
            kind = finding.get("type", "unknown")
            knowledge_key = {"raw_new_array": "raw_pointer_array", "raw_new": "manual_memory_management"}.get(kind, kind)
            related = self.knowledge_graph.traverse_graph(knowledge_key, max_depth=2)
            results.append({
                "finding": finding,
                "knowledge": self._lookup_knowledge(knowledge_key),
                "related": related,
                "decision": "HUMAN_REVIEW_REQUIRED",
                "automatic_changes_allowed": False,
            })
        return results

    def _lookup_knowledge(self, key):
        import sqlite3
        with sqlite3.connect(self.db_path, timeout=10) as conn:
            row = conn.execute(
                "SELECT description FROM agent_knowledge WHERE key_name=?", (key,)
            ).fetchone()
        return row[0] if row else None


if __name__ == "__main__":
    sample = "int main(){ int* p = new int[8]; return 0; }"
    print(AgentCore().run_agentic_analysis(sample))
