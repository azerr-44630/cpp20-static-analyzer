"""Safe smoke test for current brain APIs; uses only a temporary SQLite database."""
import tempfile
from pathlib import Path

from brain.cyber_defense_engine import CyberDefenseEngine
from brain.knowledge_engine import KnowledgeEngine
from brain.universal_code_engine import UniversalCodeEngine


def test_brain_modules():
    with tempfile.TemporaryDirectory() as directory:
        engine = KnowledgeEngine(str(Path(directory) / "brain.sqlite"))
        fact_id = engine.add_fact("SYSTEM", "open_port", "Port 22 is configured", fact_type="OBSERVED")
        assert engine.query_facts() == []
        engine.review_fact(fact_id, "APPROVED", "smoke-test-reviewer")
        assert len(engine.query_facts(fact_type="OBSERVED")) == 1
        assert engine.search_facts("port 22")

    cyber = CyberDefenseEngine()
    assert cyber.inspect_payload("ordinary input")["status"] == "NO_PATTERN_MATCH"
    assert cyber.inspect_payload("eval(user_input)")["status"] == "REVIEW_REQUIRED"

    code = UniversalCodeEngine()
    assert code.analyze_code("x = 1")[0]["status"] == "INFO"
    assert code.analyze_code("def broken(:")[0]["status"] == "REVIEW"
    return True


if __name__ == "__main__":
    test_brain_modules()
    print("Brain smoke checks passed; no security clearance or automatic action was granted.")
