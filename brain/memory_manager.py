"""Human-review-gated rule memory; repetition never increases confidence."""
from __future__ import annotations

import sqlite3
import time

REVIEW_STATES = {"PENDING_REVIEW", "APPROVED", "REJECTED", "INCONCLUSIVE"}


class MemoryManager:
    def __init__(self, db_path="agent_memory.db"):
        self.db_path = db_path
        self._init_tables()

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=10)

    def _init_tables(self):
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trigger_pattern TEXT NOT NULL UNIQUE,
                    risk_category TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 0.0,
                    source TEXT DEFAULT 'TEACH',
                    created_at REAL,
                    status TEXT NOT NULL DEFAULT 'PENDING_REVIEW',
                    reviewed_by TEXT,
                    reviewed_at REAL,
                    evidence_ref TEXT
                )
            """)
            columns = {row[1] for row in conn.execute("PRAGMA table_info(rules)")}
            additions = {
                "confidence": "REAL NOT NULL DEFAULT 0.0",
                "status": "TEXT NOT NULL DEFAULT 'PENDING_REVIEW'",
                "reviewed_by": "TEXT",
                "reviewed_at": "REAL",
                "evidence_ref": "TEXT",
            }
            for name, declaration in additions.items():
                if name not in columns:
                    conn.execute(f"ALTER TABLE rules ADD COLUMN {name} {declaration}")
            conn.execute(
                "UPDATE rules SET status='PENDING_REVIEW', confidence=0.0 "
                "WHERE status IS NULL OR status='' OR UPPER(status) NOT IN "
                "('PENDING_REVIEW','APPROVED','REJECTED','INCONCLUSIVE')"
            )
            conn.execute(
                "UPDATE rules SET confidence=0.0 WHERE status!='APPROVED' "
                "OR reviewed_by IS NULL OR reviewed_at IS NULL"
            )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS experiences (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    input_action TEXT NOT NULL,
                    decision_made TEXT NOT NULL,
                    outcome_score REAL,
                    timestamp REAL
                )
            """)
            experience_columns = {row[1] for row in conn.execute("PRAGMA table_info(experiences)")}
            if "outcome_score" not in experience_columns:
                conn.execute("ALTER TABLE experiences ADD COLUMN outcome_score REAL")

    def add_rule(self, trigger_pattern, risk_category, confidence=None, source="TEACH"):
        """Queue a proposed rule for review; legacy confidence argument is ignored."""
        if not isinstance(trigger_pattern, str) or not trigger_pattern.strip() or len(trigger_pattern) > 120:
            raise ValueError("trigger_pattern must contain 1-120 characters")
        if not isinstance(risk_category, str) or not risk_category.strip() or len(risk_category) > 80:
            raise ValueError("risk_category must contain 1-80 characters")
        if not isinstance(source, str) or len(source) > 80:
            raise ValueError("source must be a string of at most 80 characters")
        with self._connect() as conn:
            conn.execute("""
                INSERT INTO rules (
                    trigger_pattern,risk_category,confidence,source,created_at,status
                ) VALUES (?,?,0.0,?,?,'PENDING_REVIEW')
                ON CONFLICT(trigger_pattern) DO UPDATE SET
                    risk_category=excluded.risk_category,
                    confidence=0.0,
                    source=excluded.source,
                    status='PENDING_REVIEW',
                    reviewed_by=NULL,
                    reviewed_at=NULL,
                    evidence_ref=NULL
            """, (trigger_pattern.strip().lower(), risk_category.strip(), source, time.time()))
        return True

    def review_rule(self, trigger_pattern, status, reviewed_by, evidence_ref=None):
        state = str(status).upper()
        if state not in {"APPROVED", "REJECTED", "INCONCLUSIVE"}:
            raise ValueError("Review status must be APPROVED, REJECTED, or INCONCLUSIVE")
        if not isinstance(reviewed_by, str) or not reviewed_by.strip():
            raise ValueError("reviewed_by is required")
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE rules SET status=?, reviewed_by=?, reviewed_at=?, evidence_ref=?, confidence=0.0 "
                "WHERE trigger_pattern=?",
                (state, reviewed_by.strip(), time.time(), evidence_ref, trigger_pattern.strip().lower()),
            )
            if cursor.rowcount != 1:
                raise LookupError("Rule not found")

    def get_rules(self, min_confidence=None):
        """Return only explicitly approved rules with review provenance."""
        with self._connect() as conn:
            return conn.execute(
                "SELECT trigger_pattern,risk_category,reviewed_by FROM rules "
                "WHERE status='APPROVED' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL "
                "ORDER BY trigger_pattern"
            ).fetchall()

    def log_experience(self, action, decision, score=None):
        if score is not None and (not isinstance(score, (int, float)) or not 0 <= score <= 1):
            raise ValueError("score must be between 0 and 1 or None")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO experiences(input_action,decision_made,outcome_score,timestamp) VALUES(?,?,?,?)",
                (action, decision, score, time.time()),
            )
