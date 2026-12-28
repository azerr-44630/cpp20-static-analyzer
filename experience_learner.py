"""Review-gated experience storage; repetition is never treated as proof."""
from __future__ import annotations

import re
import sqlite3
from collections import defaultdict

DB_NAME = "agent_memory.db"
REVIEW_STATUSES = {"PENDING_REVIEW", "VERIFIED_SUCCESS", "REJECTED", "INCONCLUSIVE"}


class V8ExperienceLearner:
    def __init__(self, db_path=DB_NAME):
        self.db_path = db_path
        self._ensure_tables()

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=10)

    def _ensure_tables(self):
        """Additive, transactional migration. Legacy SUCCESS rows are unverified."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS fix_experience (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT NOT NULL,
                    line_number INTEGER NOT NULL,
                    original_code TEXT NOT NULL,
                    fixed_code TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'PENDING_REVIEW',
                    confidence_score REAL NOT NULL DEFAULT 0.0,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    reviewed_by TEXT,
                    reviewed_at DATETIME,
                    evidence_ref TEXT
                )
            """)
            columns = {row[1] for row in conn.execute("PRAGMA table_info(fix_experience)")}
            additions = {
                "status": "TEXT NOT NULL DEFAULT 'PENDING_REVIEW'",
                "confidence_score": "REAL NOT NULL DEFAULT 0.0",
                "reviewed_by": "TEXT",
                "reviewed_at": "DATETIME",
                "evidence_ref": "TEXT",
            }
            for name, declaration in additions.items():
                if name not in columns:
                    conn.execute(f"ALTER TABLE fix_experience ADD COLUMN {name} {declaration}")
            # A legacy SUCCESS value is not proof of human review.
            conn.execute(
                "UPDATE fix_experience SET status='PENDING_REVIEW', confidence_score=0.0 "
                "WHERE status IS NULL OR status='' OR UPPER(status)='SUCCESS'"
            )
            conn.execute(
                "UPDATE fix_experience SET status='PENDING_REVIEW', confidence_score=0.0 "
                "WHERE UPPER(status) NOT IN ('PENDING_REVIEW','VERIFIED_SUCCESS','REJECTED','INCONCLUSIVE')"
            )

    def record_review(self, experience_id, status, reviewed_by, evidence_ref=None):
        status = str(status).upper()
        if status not in REVIEW_STATUSES - {"PENDING_REVIEW"}:
            raise ValueError("Review status must be VERIFIED_SUCCESS, REJECTED, or INCONCLUSIVE")
        if not isinstance(reviewed_by, str) or not reviewed_by.strip():
            raise ValueError("reviewed_by is required")
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE fix_experience SET status=?, reviewed_by=?, reviewed_at=CURRENT_TIMESTAMP, "
                "evidence_ref=?, confidence_score=0.0 WHERE id=?",
                (status, reviewed_by.strip(), evidence_ref, int(experience_id)),
            )
            if cursor.rowcount != 1:
                raise LookupError("Experience record not found")

    def analyze_experiences(self):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT original_code, fixed_code, status, confidence_score "
                "FROM fix_experience ORDER BY id"
            ).fetchall()
        patterns = defaultdict(lambda: {"count": 0, "verified_successes": 0, "examples": []})
        for original, fixed, status, _stored_confidence in rows:
            key = "RAW_POINTER_TO_STD_VECTOR" if "new" in original and "std::vector" in fixed else "GENERIC_REFACTORING"
            patterns[key]["count"] += 1
            if status == "VERIFIED_SUCCESS":
                patterns[key]["verified_successes"] += 1
            patterns[key]["examples"].append((original, fixed, status))
        # Deliberately do not calculate or print a confidence score from frequency.
        return patterns

    def recommend_fix(self, code_snippet):
        """Return a human-reviewed historical example, never an auto-fix authorization."""
        if not isinstance(code_snippet, str) or not code_snippet.strip():
            return None
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT original_code, fixed_code, COUNT(*) AS frequency "
                "FROM fix_experience WHERE status='VERIFIED_SUCCESS' "
                "AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL "
                "GROUP BY original_code, fixed_code ORDER BY frequency DESC, original_code"
            ).fetchall()
        for original, fixed, _frequency in rows:
            if re.search(r"\bnew\b", code_snippet) and "std::vector" in fixed:
                return fixed
        return None


if __name__ == "__main__":
    learner = V8ExperienceLearner()
    print(learner.analyze_experiences())
