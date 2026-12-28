import sqlite3
import tempfile
import unittest
from pathlib import Path

from agent_loop import AgentCore
from experience_learner import V8ExperienceLearner
from inference_engine import V7InferenceEngine
from knowledge_graph import V6KnowledgeGraph
from risk_decision_engine import V9RiskDecisionEngine


class StubAnalyzer:
    def __init__(self, findings):
        self.findings = findings

    def analyze_directory(self, _directory):
        return list(self.findings)


class StubKnowledgeGraph:
    def traverse_graph(self, _key, max_depth=2):
        return [{"to": "review_context", "depth": 1}]


class AgentSafetyRegressionTests(unittest.TestCase):
    def test_legacy_success_rows_are_migrated_to_pending_review(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "legacy.sqlite"
            with sqlite3.connect(db) as conn:
                conn.execute("""
                    CREATE TABLE fix_experience (
                        id INTEGER PRIMARY KEY, file_path TEXT NOT NULL,
                        line_number INTEGER NOT NULL, original_code TEXT NOT NULL,
                        fixed_code TEXT NOT NULL, status TEXT DEFAULT 'SUCCESS',
                        confidence_score REAL DEFAULT 1.0
                    )
                """)
                conn.execute(
                    "INSERT INTO fix_experience(file_path,line_number,original_code,fixed_code) "
                    "VALUES('x.cpp',1,'new int[4]','std::vector<int> x')"
                )
            learner = V8ExperienceLearner(str(db))
            with sqlite3.connect(db) as conn:
                row = conn.execute(
                    "SELECT status,confidence_score,reviewed_by,reviewed_at FROM fix_experience"
                ).fetchone()
            self.assertEqual(row, ("PENDING_REVIEW", 0.0, None, None))
            self.assertIsNone(learner.recommend_fix("new int[4]"))

    def test_unreviewed_or_rejected_examples_never_become_recommendations(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "memory.sqlite"
            learner = V8ExperienceLearner(str(db))
            with sqlite3.connect(db) as conn:
                conn.execute(
                    "INSERT INTO fix_experience(file_path,line_number,original_code,fixed_code,status) "
                    "VALUES('x.cpp',1,'new int[4]','std::vector<int> x','PENDING_REVIEW')"
                )
                conn.execute(
                    "INSERT INTO fix_experience(file_path,line_number,original_code,fixed_code,status,reviewed_by,reviewed_at) "
                    "VALUES('y.cpp',2,'new int[8]','std::vector<int> y','REJECTED','reviewer',CURRENT_TIMESTAMP)"
                )
            self.assertIsNone(learner.recommend_fix("new int[4]"))

    def test_only_explicitly_reviewed_success_can_be_used_as_example(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "memory.sqlite"
            learner = V8ExperienceLearner(str(db))
            with sqlite3.connect(db) as conn:
                conn.execute(
                    "INSERT INTO fix_experience(file_path,line_number,original_code,fixed_code,status,reviewed_by,reviewed_at) "
                    "VALUES('x.cpp',1,'new int[4]','std::vector<int> x','VERIFIED_SUCCESS','human-reviewer',CURRENT_TIMESTAMP)"
                )
                record_id = conn.execute("SELECT id FROM fix_experience").fetchone()[0]
            self.assertEqual(learner.recommend_fix("new int[4]"), "std::vector<int> x")
            learner.record_review(record_id, "REJECTED", "second-reviewer", "review://case-2")
            self.assertIsNone(learner.recommend_fix("new int[4]"))

    def test_review_api_rejects_missing_reviewer_and_unknown_record(self):
        with tempfile.TemporaryDirectory() as directory:
            learner = V8ExperienceLearner(str(Path(directory) / "memory.sqlite"))
            with self.assertRaises(ValueError):
                learner.record_review(1, "VERIFIED_SUCCESS", " ")
            with self.assertRaises(LookupError):
                learner.record_review(999, "VERIFIED_SUCCESS", "reviewer")

    def test_graph_migration_preserves_incompatible_legacy_tables(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "legacy-graph.sqlite"
            with sqlite3.connect(db) as conn:
                conn.execute("CREATE TABLE agent_knowledge(fact_id TEXT PRIMARY KEY, fact_content TEXT)")
                conn.execute("INSERT INTO agent_knowledge VALUES('old-fact','keep this knowledge')")
                conn.execute("CREATE TABLE knowledge_links(source_id TEXT,target_id TEXT,relation_type TEXT)")
                conn.execute("INSERT INTO knowledge_links VALUES('old-fact','other','related')")
            graph = V6KnowledgeGraph(str(db))
            with sqlite3.connect(db) as conn:
                preserved = conn.execute(
                    "SELECT fact_content FROM agent_knowledge_legacy_1 WHERE fact_id='old-fact'"
                ).fetchone()
                preserved_link = conn.execute(
                    "SELECT relation_type FROM knowledge_links_legacy_1 WHERE source_id='old-fact'"
                ).fetchone()
                current = conn.execute(
                    "SELECT description FROM agent_knowledge WHERE key_name='raw_pointer_array'"
                ).fetchone()
            self.assertEqual(preserved[0], "keep this knowledge")
            self.assertEqual(preserved_link[0], "related")
            self.assertIsNotNone(current)
            self.assertTrue(graph.traverse_graph("raw_pointer_array"))

    def test_graph_initialization_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            db = str(Path(directory) / "graph.sqlite")
            V6KnowledgeGraph(db)
            V6KnowledgeGraph(db)
            with sqlite3.connect(db) as conn:
                count = conn.execute("SELECT COUNT(*) FROM agent_knowledge").fetchone()[0]
            self.assertEqual(count, 7)

    def test_risk_engine_never_claims_confidence_or_authorizes_auto_fix(self):
        finding = {
            "file": "sample.cpp", "line": 3, "type": "unsafe_gets",
            "code": "gets(buffer)", "rule_id": "RSE-CPP-UNSAFE_GETS",
            "engine": "tree-sitter-cpp", "confidence": "review",
            "message": "Review bounds",
        }
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "must-not-be-created.sqlite"
            engine = V9RiskDecisionEngine(str(db), analyzer=StubAnalyzer([finding]))
            result = engine.evaluate_and_decide(directory)
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0]["decision"], "HUMAN_REVIEW_REQUIRED")
            self.assertEqual(result[0]["confidence"], "unassessed")
            self.assertIsNone(result[0]["risk_score"])
            self.assertFalse(db.exists())

    def test_inference_uses_current_finding_contract_and_labels_review_only(self):
        finding = {"file": "a.cpp", "line": 9, "type": "raw_new_array"}
        engine = V7InferenceEngine(
            analyzer=StubAnalyzer([finding]), knowledge_graph=StubKnowledgeGraph()
        )
        result = engine.run_inference("unused")
        self.assertEqual(result[0]["severity"], "REVIEW")
        self.assertIn("review_context", result[0]["related_knowledge"])
        self.assertIn("does not prove", result[0]["risk"])
        self.assertIn("Human review only", result[0]["action"])

    def test_agent_loop_uses_current_parser_finding_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            db = str(Path(directory) / "agent.sqlite")
            agent = AgentCore(db_path=db)
            result = agent.run_agentic_analysis("int f(){ auto p = new int[5]; return 0; }")
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0]["finding"]["type"], "raw_new_array")
            self.assertEqual(result[0]["decision"], "HUMAN_REVIEW_REQUIRED")
            self.assertFalse(result[0]["automatic_changes_allowed"])
            self.assertIsNotNone(result[0]["knowledge"])
            self.assertTrue(result[0]["related"])


if __name__ == "__main__":
    unittest.main()
