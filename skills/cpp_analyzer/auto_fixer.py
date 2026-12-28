"""Fail-closed legacy C++ rewrite preview.

The current C++ scanner is heuristic rather than parser-backed. Consequently,
automatic source edits are deliberately disabled until AST/type validation and
transactional write safeguards exist.
"""

from __future__ import annotations

from pathlib import Path

from skills.cpp_analyzer.ast_engine import CppASTAnalyzer


DB_NAME = "agent_memory.db"


class AutoFixer:
    """Show proposed legacy regex transformations without changing any files."""

    def __init__(self, db_path: str = DB_NAME, dry_run: bool = True):
        self.db_path = Path(db_path)
        self.dry_run = dry_run

    def fix_file(self, file_path: str, issues: list[dict]) -> bool:
        if not self.dry_run:
            raise RuntimeError(
                "Automatic C++ source rewriting is disabled: the current "
                "scanner is heuristic and has no AST/type-safe rewrite validation."
            )

        source_path = Path(file_path)
        try:
            lines = source_path.read_text(encoding="utf-8").splitlines(keepends=True)
        except (OSError, UnicodeError) as exc:
            print(f"  [x] Fayl oxunmadı ({file_path}): {exc}")
            return False

        proposed = False
        for issue in issues:
            if issue.get("file") != file_path:
                continue
            line_number = issue.get("line")
            if not isinstance(line_number, int) or line_number < 1 or line_number > len(lines):
                continue

            original = lines[line_number - 1]
            # Preview only: this deliberately remains a narrow legacy heuristic.
            import re

            match = re.search(
                r"(\\w+)\\s*\\*\\s*(\\w+)\\s*=\\s*new\\s+(\\w+)\\s*\\[\\s*(.*?)\\s*\\]",
                original,
            )
            if not match:
                continue

            _, variable_name, element_type, size_expression = match.groups()
            replacement = (
                f"    std::vector<{element_type}> {variable_name}"
                f"({size_expression}); // Proposed only; requires review\\n"
            )
            print(
                f"  [DRY-RUN] {file_path}:{line_number}: "
                f"{original.strip()} -> {replacement.strip()}"
            )
            proposed = True

        if proposed:
            print("  [DRY-RUN] Mənbə faylı və verilənlər bazası dəyişdirilmədi.")
        return proposed

    def run_fixes(self, directory: str = ".") -> None:
        if not self.dry_run:
            raise RuntimeError(
                "Automatic C++ source rewriting is disabled until parser-backed "
                "and type-checked transformations are implemented."
            )

        analyzer = CppASTAnalyzer()
        issues = analyzer.analyze_directory(directory)
        if not issues:
            print("  [✓] Düzəliş üçün namizəd tapılmadı.")
            return

        for file_path in sorted({item["file"] for item in issues}):
            self.fix_file(file_path, issues)


def apply_auto_fix(directory: str = ".", dry_run: bool = True) -> None:
    fixer = AutoFixer(dry_run=dry_run)
    fixer.run_fixes(directory)
    print("\\n[!] Yalnız təklif rejimi: heç bir mənbə faylı dəyişdirilmir.")


def show_fix_history(db_path: str = DB_NAME) -> None:
    # Read-only compatibility shim. Do not create a missing database.
    import sqlite3

    path = Path(db_path)
    if not path.is_file():
        print("\\n[FIX EXPERIENCE HISTORY]\\n  [!] Tarixçə bazası mövcud deyil.")
        return

    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    try:
        with sqlite3.connect(uri, uri=True) as connection:
            rows = connection.execute(
                "SELECT id, file_path, line_number, original_code, fixed_code, timestamp "
                "FROM fix_experience ORDER BY id"
            ).fetchall()
    except sqlite3.Error as exc:
        print(f"\\n[FIX EXPERIENCE HISTORY] Oxumaq mümkün olmadı: {exc}")
        return

    print("\\n[FIX EXPERIENCE HISTORY]")
    if not rows:
        print("  [!] Tarixçə boşdur.")
        return

    for row in rows:
        print(f" ID: {row[0]} | Fayl: {row[1]}:{row[2]} | Vaxt: {row[5]}")
        print(f"   Köhnə: {row[3]}")
        print(f"   Yeni : {row[4]}")
        print("-" * 60)


if __name__ == "__main__":
    apply_auto_fix()
