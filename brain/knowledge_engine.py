"""Knowledge store with provenance and human-review gates."""
from __future__ import annotations

import math
import re
import sqlite3
import time
from collections import Counter

DB_NAME = "agent_memory.db"
REVIEW_STATES = {"PENDING_REVIEW", "APPROVED", "REJECTED", "INCONCLUSIVE"}
FACT_TYPES = {"OBSERVED", "INFERRED", "TEACH"}


class KnowledgeEngine:
    def __init__(self, db_path=DB_NAME):
        self.db_path = db_path
        self._ensure_schema()

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=10)

    def _ensure_schema(self):
        """Additive migration; old facts remain present but become untrusted."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    content TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 0.0,
                    created_at REAL,
                    fact_type TEXT NOT NULL DEFAULT 'OBSERVED',
                    status TEXT NOT NULL DEFAULT 'PENDING_REVIEW',
                    reviewed_by TEXT,
                    reviewed_at REAL,
                    evidence_ref TEXT
                )
            """)
            columns = {row[1] for row in conn.execute("PRAGMA table_info(facts)")}
            additions = {
                "confidence": "REAL NOT NULL DEFAULT 0.0",
                "created_at": "REAL",
                "fact_type": "TEXT NOT NULL DEFAULT 'OBSERVED'",
                "status": "TEXT NOT NULL DEFAULT 'PENDING_REVIEW'",
                "reviewed_by": "TEXT",
                "reviewed_at": "REAL",
                "evidence_ref": "TEXT",
            }
            for name, declaration in additions.items():
                if name not in columns:
                    conn.execute(f"ALTER TABLE facts ADD COLUMN {name} {declaration}")
            conn.execute(
                "UPDATE facts SET status='PENDING_REVIEW', confidence=0.0 "
                "WHERE status IS NULL OR status='' OR UPPER(status) NOT IN "
                "('PENDING_REVIEW','APPROVED','REJECTED','INCONCLUSIVE')"
            )
            conn.execute(
                "UPDATE facts SET confidence=0.0 WHERE status!='APPROVED' "
                "OR reviewed_by IS NULL OR reviewed_at IS NULL"
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_facts_review ON facts(status, fact_type)")

    def add_fact(self, category, topic, content, fact_type="OBSERVED", confidence=None, source="HUMAN_PROPOSED"):
        """Store new knowledge as pending. Legacy confidence input is ignored."""
        values = (category, topic, content)
        if any(not isinstance(value, str) or not value.strip() or len(value) > 20_000 for value in values):
            raise ValueError("category, topic and content must be non-empty bounded strings")
        kind = str(fact_type).upper()
        if kind not in FACT_TYPES:
            raise ValueError("fact_type must be OBSERVED, INFERRED or TEACH")
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM facts WHERE category=? AND topic=? AND content=? "
                "AND status='PENDING_REVIEW' ORDER BY id LIMIT 1",
                (category.strip(), topic.strip(), content.strip()),
            ).fetchone()
            if existing:
                return existing[0]
            cursor = conn.execute(
                "INSERT INTO facts(category,topic,content,confidence,created_at,fact_type,status) "
                "VALUES(?,?,?,0.0,?,?, 'PENDING_REVIEW')",
                (category.strip(), topic.strip(), content.strip(), time.time(), kind),
            )
            return cursor.lastrowid

    def review_fact(self, fact_id, status, reviewed_by, evidence_ref=None):
        state = str(status).upper()
        if state not in {"APPROVED", "REJECTED", "INCONCLUSIVE"}:
            raise ValueError("Review status must be APPROVED, REJECTED or INCONCLUSIVE")
        if not isinstance(reviewed_by, str) or not reviewed_by.strip():
            raise ValueError("reviewed_by is required")
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE facts SET status=?, reviewed_by=?, reviewed_at=?, evidence_ref=?, confidence=0.0 "
                "WHERE id=?",
                (state, reviewed_by.strip(), time.time(), evidence_ref, int(fact_id)),
            )
            if cursor.rowcount != 1:
                raise LookupError("Fact not found")

    def query_facts(self, fact_type=None):
        """Return only approved facts with review provenance."""
        query = (
            "SELECT category,topic,content,fact_type FROM facts "
            "WHERE status='APPROVED' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL"
        )
        params = ()
        if fact_type is not None:
            kind = str(fact_type).upper()
            if kind not in FACT_TYPES:
                raise ValueError("Unknown fact_type")
            query += " AND fact_type=?"
            params = (kind,)
        query += " ORDER BY id"
        with self._connect() as conn:
            return conn.execute(query, params).fetchall()

    def _get_all_facts(self):
        return self.query_facts()

    @staticmethod
    def _tokenize(text: str):
        return re.findall(r"\w+", text.lower())

    @classmethod
    def _text_to_vector(cls, text: str):
        return Counter(cls._tokenize(text))

    @staticmethod
    def _cosine_similarity(vec1, vec2):
        intersection = set(vec1) & set(vec2)
        numerator = sum(vec1[key] * vec2[key] for key in intersection)
        sum1 = sum(value * value for value in vec1.values())
        sum2 = sum(value * value for value in vec2.values())
        denominator = math.sqrt(sum1) * math.sqrt(sum2)
        return float(numerator) / denominator if denominator else 0.0

    def search_facts(self, query: str, threshold=0.05):
        if not isinstance(query, str) or len(query) > 10_000:
            raise ValueError("query must be a bounded string")
        if not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1:
            raise ValueError("threshold must be between 0 and 1")
        facts = self._get_all_facts()
        query_vec = self._text_to_vector(query)
        scored = []
        for category, topic, content, fact_type in facts:
            full_text = f"{category} {topic} {content}"
            score = self._cosine_similarity(query_vec, self._text_to_vector(full_text))
            if score >= threshold:
                scored.append((score, category, topic, content, fact_type))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [(category, topic, content) for _, category, topic, content, _ in scored]
