import sqlite3
import tempfile
import unittest
from pathlib import Path

from brain.conversation_engine import DynamicConversationEngine
from brain.cyber_defense_engine import CyberDefenseEngine
from brain.knowledge_engine import KnowledgeEngine
from brain.sandbox_simulator import SandboxSimulator
from brain.universal_code_engine import UniversalCodeEngine
from teach_dpapi import train_agent_dpapi
from teach_domains import seed_data


class KnowledgeReviewAndSandboxTests(unittest.TestCase):
    def test_legacy_facts_are_preserved_but_not_trusted(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "legacy.sqlite"
            with sqlite3.connect(db) as conn:
                conn.execute("CREATE TABLE facts(id INTEGER PRIMARY KEY, category TEXT, topic TEXT, content TEXT)")
                conn.execute("INSERT INTO facts VALUES(1,'OLD','legacy','preserve me')")
            engine = KnowledgeEngine(str(db))
            self.assertEqual(engine.query_facts(), [])
            with sqlite3.connect(db) as conn:
                row = conn.execute("SELECT content,status,confidence FROM facts WHERE id=1").fetchone()
            self.assertEqual(row, ("preserve me", "PENDING_REVIEW", 0.0))

    def test_fact_requires_explicit_review_before_search_or_conversation(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = KnowledgeEngine(str(Path(directory) / "facts.sqlite"))
            fact_id = engine.add_fact("CPP", "RAII", "RAII controls resource lifetime", confidence=1.0)
            self.assertEqual(engine.query_facts(), [])
            self.assertEqual(engine.search_facts("RAII"), [])
            engine.review_fact(fact_id, "APPROVED", "reviewer-1", "evidence://cpp-raii")
            self.assertEqual(engine.query_facts()[0][3], "OBSERVED")
            self.assertTrue(engine.search_facts("RAII"))

    def test_rejected_and_inconclusive_facts_never_enter_retrieval(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = KnowledgeEngine(str(Path(directory) / "facts.sqlite"))
            rejected = engine.add_fact("A", "bad", "untrusted claim")
            inconclusive = engine.add_fact("A", "unknown", "uncertain claim")
            engine.review_fact(rejected, "REJECTED", "reviewer")
            engine.review_fact(inconclusive, "INCONCLUSIVE", "reviewer")
            self.assertEqual(engine.query_facts(), [])

    def test_fact_review_requires_reviewer_and_valid_status(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = KnowledgeEngine(str(Path(directory) / "facts.sqlite"))
            fact_id = engine.add_fact("A", "B", "C")
            with self.assertRaises(ValueError):
                engine.review_fact(fact_id, "APPROVED", " ")
            with self.assertRaises(ValueError):
                engine.review_fact(fact_id, "TRUSTED", "reviewer")

    def test_teach_dpapi_adds_without_dropping_existing_facts(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "facts.sqlite"
            with sqlite3.connect(db) as conn:
                conn.execute("CREATE TABLE facts(id INTEGER PRIMARY KEY, category TEXT, topic TEXT, content TEXT)")
                conn.execute("INSERT INTO facts VALUES(1,'KEEP','old','must remain')")
            ids = train_agent_dpapi(str(db))
            engine = KnowledgeEngine(str(db))
            self.assertEqual(len(ids), 3)
            with sqlite3.connect(db) as conn:
                existing = conn.execute("SELECT content FROM facts WHERE id=1").fetchone()
                count = conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]
            self.assertEqual(existing[0], "must remain")
            self.assertEqual(count, 4)
            self.assertEqual(engine.query_facts(), [])

    def test_teaching_seed_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            db = str(Path(directory) / "facts.sqlite")
            first = seed_data(db)
            second = seed_data(db)
            self.assertEqual(first, second)
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0], 3)

    def test_conversation_engine_uses_approved_fact_query_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            db = str(Path(directory) / "facts.sqlite")
            engine = KnowledgeEngine(db)
            fact_id = engine.add_fact("SYSTEM", "status", "approved status fact", fact_type="OBSERVED")
            engine.review_fact(fact_id, "APPROVED", "reviewer")
            conversation = DynamicConversationEngine(db)
            response = conversation.generate_dynamic_response({
                "intent": "GENERAL_CHAT", "slots": {}, "raw_text": "hello"
            })
            self.assertIn("approved status fact", response)

    def test_syntax_errors_are_review_not_clean(self):
        result = UniversalCodeEngine().analyze_code("def broken(:", "python")
        self.assertEqual(result[0]["status"], "REVIEW")

    def test_successful_parse_is_not_a_clean_security_verdict(self):
        result = UniversalCodeEngine().analyze_code("x = 1", "python")
        self.assertEqual(result[0]["status"], "INFO")
        self.assertIn("CLEAN hökmü deyil", result[0]["details"])

    def test_cyber_defense_non_match_is_not_security_clearance(self):
        result = CyberDefenseEngine().inspect_payload("ordinary text")
        self.assertEqual(result["status"], "NO_PATTERN_MATCH")
        self.assertIn("not a security clearance", result["reason"])

    def test_simulation_does_not_erase_review_findings_or_claim_execution(self):
        simulator = SandboxSimulator(CyberDefenseEngine(), UniversalCodeEngine(), mode="SIMULATION")
        result = simulator.run_full_sandbox_test("eval(user_input)")
        self.assertFalse(result["passed"])
        self.assertEqual(result["verdict"], "REVIEW_REQUIRED")
        self.assertTrue(result["simulation_completed"])
        self.assertFalse(result["execution_performed"])


if __name__ == "__main__":
    unittest.main()
