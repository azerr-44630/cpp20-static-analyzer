from __future__ import annotations

import ast
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from .models import Finding, Severity
from .rules.api import ApiRuleMixin
from .rules.auth import AuthRuleMixin
from .rules.secrets import SecretRuleMixin
from .permissions import (
    DEFAULT_EXCLUDED_DIRS,
    SENSITIVE_NAMES,
    ReadOnlyScope,
)


_PLACEHOLDERS = {
    "sensitive", "redacted", "placeholder", "changeme", "example",
    "dummy", "none", "password", "secret", "your_password",
}
_SECRET_NAME_PARTS = ("password", "passwd", "secret", "api_key", "apikey", "token")
_TLS_CLIENT_PREFIXES = ("requests.", "httpx.", "urllib3.")
_TLS_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "request"}
_SUBPROCESS_METHODS = {"run", "call", "Popen", "check_call", "check_output"}
_SQL_METHODS = {"execute", "executemany", "exec_driver_sql"}
_SQL_WORDS = ("select", "insert", "update", "delete")


class _PythonSecurityVisitor(ApiRuleMixin, AuthRuleMixin, SecretRuleMixin, ast.NodeVisitor):
    """Collect syntax-aware signals without importing or executing scanned code."""

    def __init__(self, source: str, relative_path: str):
        self.lines = source.splitlines()
        self.relative_path = relative_path
        self.findings: list[Finding] = []
        tree = ast.parse(source)
        self.protected_routers = self._find_protected_routers(tree)
        self.role_protected_routers = self._find_role_protected_routers(tree)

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
    def _call_name(node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            prefix = _PythonSecurityVisitor._call_name(node.value)
            return f"{prefix}.{node.attr}" if prefix else node.attr
        return ""

    @staticmethod
    def _is_false(node: ast.AST) -> bool:
        return isinstance(node, ast.Constant) and node.value is False

    @staticmethod
    def _string_value(node: ast.AST) -> str | None:
        return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None

    def visit_Call(self, node: ast.Call) -> None:
        call_name = self._call_name(node.func)
        leaf_name = call_name.rsplit(".", 1)[-1]

        if call_name in {"eval", "exec", "builtins.eval", "builtins.exec"}:
            operation = leaf_name
            self._add(
                "RSE-PY-008", "Dynamic Python code execution sink",
                Severity.HIGH, 0.90, "code-execution", node,
                "If untrusted input reaches this call, an attacker may execute arbitrary Python code with the process privileges.",
                "The evaluated or executed source is influenced by user-controlled, repository-controlled, or otherwise untrusted data.",
                "Avoid eval/exec for application input. Use a narrowly defined parser or an explicit allowlisted interpreter for the required operation.",
                "Trace data flow into the call and add negative tests with Python expressions, imports, attribute access, and builtins.",
            )

        is_tls_client = (
            call_name.startswith(_TLS_CLIENT_PREFIXES)
            and leaf_name in _TLS_METHODS
        )
        is_subprocess = (
            call_name.startswith("subprocess.")
            and leaf_name in _SUBPROCESS_METHODS
        )
        receiver_name = self._call_name(node.func.value) if isinstance(node.func, ast.Attribute) else ""
        receiver_leaf = receiver_name.rsplit(".", 1)[-1]
        is_sql_execution = (
            leaf_name in _SQL_METHODS
            and (
                leaf_name == "exec_driver_sql"
                or receiver_leaf.lower() in {"cursor", "conn", "connection", "db", "session", "engine"}
            )
        )

        for keyword in node.keywords:
            if is_tls_client and keyword.arg == "verify" and self._is_false(keyword.value):
                self._add(
                    "RSE-PY-001", "TLS certificate verification is disabled",
                    Severity.HIGH, 0.94, "configuration", node,
                    "TLS peers may not be authenticated, enabling interception.",
                    "The affected request path is executed in a real environment.",
                    "Keep certificate verification enabled; configure a trusted CA when needed.",
                    "Add a test asserting certificate verification remains enabled.",
                )
            elif (
                is_subprocess and keyword.arg == "shell"
                and isinstance(keyword.value, ast.Constant)
                and keyword.value.value is True
            ):
                self._add(
                    "RSE-PY-002", "Subprocess uses a shell", Severity.MEDIUM,
                    0.88, "command-execution", node,
                    "Untrusted command arguments may become shell syntax.",
                    "Attacker-controlled data reaches the subprocess command.",
                    "Prefer argument arrays with shell=False and validate each argument.",
                    "Test with metacharacters and verify they remain a single argument.",
                )

        # Only database-like execution calls are reported; assigning a query
        # string alone is not evidence that it is executed.
        if is_sql_execution and any(
            isinstance(child, ast.JoinedStr) and self._looks_like_sql(child)
            for arg in node.args
            for child in ast.walk(arg)
        ):
            self._add_sql(node)

        if self._is_jwt_encode(call_name) and self._has_literal_jwt_key(node):
            self._add(
                "RSE-PY-007", "JWT signing uses a literal key",
                Severity.HIGH, 0.91, "secret-management", node,
                "A key embedded in source may be exposed through repository access and history.",
                "The literal is an active signing or verification key rather than a placeholder or test fixture.",
                "Load the key from managed secret configuration, rotate any exposed key, and avoid logging it.",
                "Search repository history and deployment configuration for the key without printing its value.",
            )

        if self._is_jwt_decode(call_name) and self._jwt_signature_disabled(node):
            self._add(
                "RSE-PY-005", "JWT signature verification is explicitly disabled",
                Severity.CRITICAL, 0.98, "authentication", node,
                "Tokens may be accepted without verifying their cryptographic signature.",
                "The decode result is trusted for authentication or authorization decisions.",
                "Require signature verification and validate issuer, audience, expiry, and allowed algorithms.",
                "Add negative tests for unsigned and incorrectly signed tokens.",
            )

        if self._is_jwt_decode(call_name) and any(
            keyword.arg == "options" and self._contains_false_option(keyword.value, "verify_exp")
            for keyword in node.keywords
        ):
            self._add(
                "RSE-AUTH-001", "JWT expiration verification is explicitly disabled",
                Severity.HIGH, 0.95, "authentication", node,
                "Expired access tokens may remain accepted after their intended lifetime.",
                "The decoded token is used for authentication or authorization and no separate expiry enforcement compensates for this setting.",
                "Keep expiration verification enabled and require a short, explicit token lifetime.",
                "Add tests proving expired tokens are rejected at and after the expiry boundary.",
            )

        disabled_claims = [
            option for option in ("verify_aud", "verify_iss")
            if any(
                keyword.arg == "options" and self._contains_false_option(keyword.value, option)
                for keyword in node.keywords
            )
        ]
        if self._is_jwt_decode(call_name) and disabled_claims:
            self._add(
                "RSE-AUTH-002", "JWT issuer or audience validation is explicitly disabled",
                Severity.MEDIUM, 0.88, "authentication", node,
                "A token issued for another service or trust domain may be accepted if no separate claim validation exists.",
                "The application relies on issuer or audience claims to distinguish trusted tokens.",
                "Validate the expected issuer and audience for each token-consuming service.",
                "Add negative tests for tokens with unexpected issuer and audience claims.",
            )

        is_cors_middleware = (
            leaf_name == "CORSMiddleware"
            or (
                leaf_name == "add_middleware"
                and any(
                    isinstance(arg, ast.Name) and arg.id == "CORSMiddleware"
                    for arg in node.args
                )
            )
        )
        if is_cors_middleware and self._has_cors_wildcard_credentials(node):
            self._add(
                "RSE-PY-006", "CORS allows wildcard origins with credentials",
                Severity.HIGH, 0.96, "configuration", node,
                "Credentialed cross-origin requests may be exposed to unintended origins.",
                "The middleware configuration is active and browser credentials are included.",
                "Use an explicit trusted-origin allowlist when credentials are enabled.",
                "Test preflight and credentialed requests from both allowed and untrusted origins.",
            )
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._check_route_authorization(node)
        self._check_sensitive_write_role(node)
        self._check_auth_token_randomness(node)
        self._check_auth_lifecycle_and_rate_limit(node)
        self._check_tenant_lookup(node)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._check_route_authorization(node)
        self._check_sensitive_write_role(node)
        self._check_auth_token_randomness(node)
        self._check_auth_lifecycle_and_rate_limit(node)
        self._check_tenant_lookup(node)
        self.generic_visit(node)

    @staticmethod
    def _is_jwt_encode(call_name: str) -> bool:
        return call_name in {"jwt.encode", "jose.jwt.encode"} or call_name.endswith(".jwt.encode")

    @classmethod
    def _has_literal_jwt_key(cls, node: ast.Call) -> bool:
        if len(node.args) < 2:
            return False
        key = cls._string_value(node.args[1])
        if key is None or len(key.strip()) < 8:
            return False
        normalized = key.strip().lower()
        return normalized not in _PLACEHOLDERS and not normalized.startswith(
            ("test_", "example_", "your_", "changeme")
        )

    @staticmethod
    def _is_jwt_decode(call_name: str) -> bool:
        return call_name in {"jwt.decode", "jose.jwt.decode"} or call_name.endswith(".jwt.decode")

    @classmethod
    def _contains_false_option(cls, node: ast.AST, option: str) -> bool:
        for child in ast.walk(node):
            if isinstance(child, ast.Dict):
                for key, value in zip(child.keys, child.values):
                    if (
                        isinstance(key, ast.Constant) and key.value == option
                        and cls._is_false(value)
                    ):
                        return True
            elif isinstance(child, ast.Call):
                for keyword in child.keywords:
                    if keyword.arg == option and cls._is_false(keyword.value):
                        return True
        return False

    @classmethod
    def _jwt_signature_disabled(cls, node: ast.Call) -> bool:
        return any(
            keyword.arg == "options" and cls._contains_false_option(keyword.value, "verify_signature")
            for keyword in node.keywords
        )

    @classmethod
    def _has_cors_wildcard_credentials(cls, node: ast.Call) -> bool:
        wildcard_origins = False
        credentials = False
        for keyword in node.keywords:
            if keyword.arg == "allow_credentials":
                credentials = isinstance(keyword.value, ast.Constant) and keyword.value.value is True
            elif keyword.arg == "allow_origins" and isinstance(keyword.value, (ast.List, ast.Tuple, ast.Set)):
                wildcard_origins = any(
                    isinstance(item, ast.Constant) and item.value == "*"
                    for item in keyword.value.elts
                )
        return wildcard_origins and credentials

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
        source = scope.read_text(safe_path)
        tree = ast.parse(source, filename=safe_path.name)
    except (UnicodeDecodeError, OSError, SyntaxError, ValueError):
        return []
    relative = safe_path.relative_to(scope.root).as_posix()
    visitor = _PythonSecurityVisitor(source, relative)
    visitor.visit(tree)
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



def scan_source_snapshot(files: Iterable[tuple[str, str]]) -> list[Finding]:
    """Scan an explicitly supplied, bounded source snapshot without filesystem writes.

    The caller must supply a trusted repository revision and must reject symlinks
    while collecting the snapshot. This function validates repository-relative
    paths and content limits, then analyzes Python files using the existing
    read-only AST rules. It never imports or executes submitted source.
    """
    max_files = 500
    max_file_bytes = 1_048_576
    max_total_bytes = 5_242_880
    findings: list[Finding] = []
    seen_paths: set[str] = set()
    total_bytes = 0
    file_count = 0

    for raw_path, source in files:
        file_count += 1
        if file_count > max_files:
            raise ValueError("snapshot exceeds the maximum file count")
        if not isinstance(raw_path, str) or not isinstance(source, str):
            raise ValueError("snapshot paths and contents must be strings")
        if not raw_path or "\\" in raw_path or "\x00" in raw_path or raw_path.startswith("/"):
            raise ValueError("snapshot paths must be relative POSIX paths")
        parts = raw_path.split("/")
        if any(part in {"", ".", ".."} for part in parts):
            raise ValueError("snapshot path is not normalized")
        path = PurePosixPath(raw_path)
        if path.is_absolute() or path.as_posix() != raw_path:
            raise ValueError("snapshot path is not normalized")
        if any(":" in part for part in parts):
            raise ValueError("colon-containing path segments are not allowed")
        if any(part in DEFAULT_EXCLUDED_DIRS for part in parts[:-1]):
            raise ValueError("snapshot contains an excluded directory")
        normalized = path.as_posix()
        if normalized in seen_paths:
            raise ValueError("snapshot contains duplicate paths")
        seen_paths.add(normalized)

        filename = parts[-1].lower()
        if filename in SENSITIVE_NAMES or (filename.startswith(".env.") and filename != ".env.example"):
            raise ValueError("snapshot contains a sensitive file")
        if path.suffix.lower() not in {".py", ".pyi"}:
            raise ValueError("v1 snapshots accept Python source files only")

        if len(source) > max_file_bytes:
            raise ValueError("snapshot file exceeds the maximum size")
        try:
            encoded = source.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError("snapshot content must be valid UTF-8 text") from exc
        if b"\x00" in encoded:
            raise ValueError("snapshot files must not contain NUL bytes")
        if len(encoded) > max_file_bytes:
            raise ValueError("snapshot file exceeds the maximum size")
        total_bytes += len(encoded)
        if total_bytes > max_total_bytes:
            raise ValueError("snapshot exceeds the maximum aggregate size")

        try:
            visitor = _PythonSecurityVisitor(source, normalized)
            visitor.visit(ast.parse(source, filename=normalized))
        except (SyntaxError, ValueError):
            continue
        unique = {
            (item.id, item.location, item.evidence): item
            for item in visitor.findings
        }
        findings.extend(unique.values())

    if file_count == 0:
        raise ValueError("snapshot must contain at least one file")
    return sorted(findings, key=lambda finding: (finding.location, finding.id))
