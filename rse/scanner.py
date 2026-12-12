from __future__ import annotations

import ast
from pathlib import Path

from .models import Finding, Severity
from .permissions import ReadOnlyScope


_PLACEHOLDERS = {
    "sensitive", "redacted", "placeholder", "changeme", "example",
    "dummy", "none", "password", "secret", "your_password",
}
_SECRET_NAME_PARTS = ("password", "passwd", "secret", "api_key", "apikey", "token")
_SQL_WORDS = ("select", "insert", "update", "delete")


class _PythonSecurityVisitor(ast.NodeVisitor):
    """Collect syntax-aware signals without importing or executing scanned code."""

    def __init__(self, source: str, relative_path: str):
        self.lines = source.splitlines()
        self.relative_path = relative_path
        self.findings: list[Finding] = []

    def _add(
        self, rule_id: str, title: str, severity: Severity, confidence: float,
        category: str, node: ast.AST, impact: str, preconditions: str,
        recommendation: str, validation: str,
    ) -> None:
        line = getattr(node, "lineno", 1)
        evidence = self.lines[line - 1].strip() if 0 < line <= len(self.lines) else ""
        self.findings.append(Finding(
            id=rule_id, title=title, severity=severity, confidence=confidence,
            category=category, location=f"{self.relative_path}:{line}",
            evidence=evidence[:240], impact=impact, preconditions=preconditions,
            recommendation=recommendation, validation=validation,
        ))

    @staticmethod
    def _is_false(node: ast.AST) -> bool:
        return isinstance(node, ast.Constant) and node.value is False

    @staticmethod
    def _string_value(node: ast.AST) -> str | None:
        return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None

    def visit_Call(self, node: ast.Call) -> None:
        for keyword in node.keywords:
            if keyword.arg == "verify" and self._is_false(keyword.value):
                self._add(
                    "RSE-PY-001", "TLS certificate verification is disabled",
                    Severity.HIGH, 0.94, "configuration", node,
                    "TLS peers may not be authenticated, enabling interception.",
                    "The affected request path is executed in a real environment.",
                    "Keep certificate verification enabled; configure a trusted CA when needed.",
                    "Add a test asserting certificate verification remains enabled.",
                )
            elif keyword.arg == "shell" and self._is_false(keyword.value) is False:
                if isinstance(keyword.value, ast.Constant) and keyword.value.value is True:
                    self._add(
                        "RSE-PY-002", "Subprocess uses a shell", Severity.MEDIUM,
                        0.88, "command-execution", node,
                        "Untrusted command arguments may become shell syntax.",
                        "Attacker-controlled data reaches the subprocess command.",
                        "Prefer argument arrays with shell=False and validate each argument.",
                        "Test with metacharacters and verify they remain a single argument.",
                    )

        # A SQL-looking f-string is a signal, not proof that it reaches a database.
        if any(isinstance(arg, ast.JoinedStr) and self._looks_like_sql(arg) for arg in node.args):
            self._add_sql(node)
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        self._check_secret_targets(node.targets, node.value, node)
        if isinstance(node.value, ast.JoinedStr) and self._looks_like_sql(node.value):
            self._add_sql(node)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self._check_secret_targets([node.target], node.value, node)
            if isinstance(node.value, ast.JoinedStr) and self._looks_like_sql(node.value):
                self._add_sql(node)
        self.generic_visit(node)

    def _check_secret_targets(self, targets: list[ast.expr], value: ast.AST, node: ast.AST) -> None:
        literal = self._string_value(value)
        if literal is None or len(literal.strip()) < 6:
            return
        normalized = literal.strip().lower()
        if normalized in _PLACEHOLDERS or normalized.startswith(("test_", "example_", "your_")):
            return
        for target in targets:
            names = [part.id.lower() for part in ast.walk(target) if isinstance(part, ast.Name)]
            if any(part in name for name in names for part in _SECRET_NAME_PARTS):
                self._add(
                    "RSE-PY-003", "Possible hard-coded credential", Severity.HIGH,
                    0.72, "secret-management", node,
                    "A committed credential may be exposed to repository readers and history.",
                    "The string is a live credential rather than a placeholder or test fixture.",
                    "Move secrets to a secret manager or environment configuration; rotate exposed credentials.",
                    "Verify the value is not a placeholder and check repository history safely.",
                )
                return

    @staticmethod
    def _looks_like_sql(node: ast.JoinedStr) -> bool:
        literal = "".join(
            part.value for part in node.values
            if isinstance(part, ast.Constant) and isinstance(part.value, str)
        ).lower()
        return any(word in literal for word in _SQL_WORDS)

    def _add_sql(self, node: ast.AST) -> None:
        self._add(
            "RSE-PY-004", "Possible SQL built with string interpolation",
            Severity.MEDIUM, 0.78, "injection", node,
            "Interpolated values may alter SQL structure.",
            "Interpolated content includes untrusted input and is executed as SQL.",
            "Use bound parameters or ORM expressions; never interpolate untrusted values into SQL.",
            "Add tests with SQL metacharacters and inspect the executed parameterized query.",
        )


def scan_file(scope: ReadOnlyScope, path: Path) -> list[Finding]:
    safe_path = scope.authorize(path)
    if safe_path.suffix.lower() not in {".py", ".pyi"}:
        return []
    try:
        source = safe_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=safe_path.name)
    except (UnicodeDecodeError, OSError, SyntaxError, ValueError):
        return []
    relative = safe_path.relative_to(scope.root).as_posix()
    visitor = _PythonSecurityVisitor(source, relative)
    visitor.visit(tree)
    # Identical signals on the same line can arise from nested AST traversal.
    unique = {
        (item.id, item.location, item.evidence): item
        for item in visitor.findings
    }
    return list(unique.values())


def scan_repository(root: Path) -> list[Finding]:
    scope = ReadOnlyScope(root)
    findings: list[Finding] = []
    for path in scope.iter_files():
        findings.extend(scan_file(scope, path))
    return sorted(findings, key=lambda finding: (finding.location, finding.id))
