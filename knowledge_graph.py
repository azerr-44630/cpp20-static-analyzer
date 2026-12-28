"""SQLite-backed knowledge graph with non-destructive schema migration."""
from __future__ import annotations

import sqlite3
from collections import deque

DB_NAME = "agent_memory.db"


class V6KnowledgeGraph:
    def __init__(self, db_path=DB_NAME):
        self.db_path = db_path
        self._init_graph_tables()
        self._seed_cpp20_knowledge()

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=10)

    @staticmethod
    def _columns(conn, table):
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}

    @staticmethod
    def _preserve_incompatible_table(conn, table):
        """Rename incompatible legacy data instead of dropping it."""
        suffix = 1
        while True:
            backup = f"{table}_legacy_{suffix}"
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (backup,)
            ).fetchone()
            if not exists:
                break
            suffix += 1
        conn.execute(f'ALTER TABLE "{table}" RENAME TO "{backup}"')
        return backup

    def _init_graph_tables(self):
        required = {
            "agent_knowledge": {"id", "key_name", "description", "category"},
            "knowledge_links": {"id", "source_key", "target_key", "relation_type", "weight"},
        }
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for table, expected in required.items():
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
                ).fetchone()
                if exists and not expected.issubset(self._columns(conn, table)):
                    self._preserve_incompatible_table(conn, table)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS agent_knowledge (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key_name TEXT UNIQUE NOT NULL,
                    description TEXT NOT NULL,
                    category TEXT DEFAULT 'general'
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS knowledge_links (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_key TEXT NOT NULL,
                    target_key TEXT NOT NULL,
                    relation_type TEXT NOT NULL,
                    weight REAL DEFAULT 1.0,
                    UNIQUE(source_key, target_key, relation_type)
                )
            """)

    def _seed_cpp20_knowledge(self):
        nodes = [
            ("raw_pointer_array", "Raw pointer array allocation: review ownership and lifetime.", "review"),
            ("manual_memory_management", "Manual memory management requires ownership review.", "risk"),
            ("memory_leak", "Potential memory leak impact; requires path-sensitive evidence.", "impact"),
            ("exception_unsafe", "Potential exception-safety concern; requires semantic analysis.", "impact"),
            ("std_vector", "std::vector<T> provides RAII-managed contiguous storage.", "solution"),
            ("automatic_cleanup", "RAII provides automatic resource cleanup.", "benefit"),
            ("cache_locality", "Contiguous storage can improve locality.", "benefit"),
        ]
        links = [
            ("raw_pointer_array", "manual_memory_management", "REQUIRES_REVIEW", 1.0),
            ("manual_memory_management", "memory_leak", "MAY_CAUSE", 0.9),
            ("manual_memory_management", "exception_unsafe", "MAY_CAUSE", 0.85),
            ("raw_pointer_array", "std_vector", "POSSIBLE_ALTERNATIVE", 1.0),
            ("std_vector", "automatic_cleanup", "PROVIDES", 0.95),
            ("std_vector", "cache_locality", "MAY_PROVIDE", 0.9),
        ]
        with self._connect() as conn:
            for key, description, category in nodes:
                conn.execute(
                    "INSERT INTO agent_knowledge(key_name,description,category) VALUES(?,?,?) "
                    "ON CONFLICT(key_name) DO UPDATE SET description=excluded.description,category=excluded.category",
                    (key, description, category),
                )
            for source, target, relation, weight in links:
                conn.execute(
                    "INSERT INTO knowledge_links(source_key,target_key,relation_type,weight) VALUES(?,?,?,?) "
                    "ON CONFLICT(source_key,target_key,relation_type) DO UPDATE SET weight=excluded.weight",
                    (source, target, relation, weight),
                )

    def traverse_graph(self, start_key: str, max_depth: int = 2):
        if max_depth < 0:
            raise ValueError("max_depth must be non-negative")
        with self._connect() as conn:
            visited = {start_key}
            queue = deque([(start_key, 0)])
            results = []
            while queue:
                current, depth = queue.popleft()
                if depth >= max_depth:
                    continue
                rows = conn.execute("""
                    SELECT l.target_key,k.description,l.relation_type,l.weight,'OUT'
                    FROM knowledge_links l JOIN agent_knowledge k ON l.target_key=k.key_name
                    WHERE l.source_key=?
                    UNION ALL
                    SELECT l.source_key,k.description,l.relation_type,l.weight,'IN'
                    FROM knowledge_links l JOIN agent_knowledge k ON l.source_key=k.key_name
                    WHERE l.target_key=?
                """, (current, current)).fetchall()
                for target, description, relation, weight, direction in rows:
                    results.append({
                        "from": current, "direction": direction,
                        "relation": relation if direction == "OUT" else f"RELATED_BY ({relation})",
                        "to": target, "target_desc": description,
                        "weight": weight, "depth": depth + 1,
                    })
                    if target not in visited:
                        visited.add(target)
                        queue.append((target, depth + 1))
            return results

    def explain_impact(self, problem_type: str):
        results = self.traverse_graph(problem_type)
        if not results:
            print(f"No graph relationships found for {problem_type!r}.")
            return
        for step in results:
            print(f"{'  ' * step['depth']}[{step['relation']}] -> {step['to']}: {step['target_desc']}")


if __name__ == "__main__":
    V6KnowledgeGraph().explain_impact("memory_leak")
