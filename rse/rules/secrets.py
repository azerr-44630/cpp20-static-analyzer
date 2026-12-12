from __future__ import annotations

import ast

from ..models import Severity

_PLACEHOLDERS = {
    "sensitive", "redacted", "placeholder", "changeme", "example",
    "dummy", "none", "password", "secret", "your_password",
}
_SECRET_NAME_PARTS = ("password", "passwd", "secret", "api_key", "apikey", "token")


class SecretRuleMixin:
    def visit_Assign(self, node: ast.Assign) -> None:
        self._check_secret_targets(node.targets, node.value, node)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self._check_secret_targets([node.target], node.value, node)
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

