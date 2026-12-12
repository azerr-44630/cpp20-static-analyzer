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
_TLS_CLIENT_PREFIXES = ("requests.", "httpx.", "urllib3.")
_TLS_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "request"}
_SUBPROCESS_METHODS = {"run", "call", "Popen", "check_call", "check_output"}
_SQL_METHODS = {"execute", "executemany", "exec_driver_sql"}
_SQL_WORDS = ("select", "insert", "update", "delete")


class _PythonSecurityVisitor(ast.NodeVisitor):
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

    @classmethod
    def _has_dependency(cls, node: ast.AST) -> bool:
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                name = cls._call_name(child.func)
                if name.rsplit(".", 1)[-1] in {"Depends", "Security"}:
                    return True
        return False

    @classmethod
    def _find_protected_routers(cls, tree: ast.AST) -> set[str]:
        protected: set[str] = set()
        for node in ast.walk(tree):
            targets: list[ast.expr] = []
            value: ast.AST | None = None
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, ast.AnnAssign):
                targets, value = [node.target], node.value
            if not isinstance(value, ast.Call):
                continue
            if cls._call_name(value.func).rsplit(".", 1)[-1] != "APIRouter":
                continue
            if any(
                keyword.arg == "dependencies" and cls._has_dependency(keyword.value)
                for keyword in value.keywords
            ):
                for target in targets:
                    if isinstance(target, ast.Name):
                        protected.add(target.id)
        return protected

    @classmethod
    def _has_role_guard(cls, node: ast.AST) -> bool:
        guard_names = {
            "require_role", "require_admin", "require_teacher", "require_director",
            "check_permission", "authorize", "authorize_role", "has_role",
            "assert_role", "require_permission",
        }
        def is_guard_name(name: str) -> bool:
            lowered = name.lower()
            return lowered in guard_names or (
                lowered.startswith("require_")
                and any(term in lowered for term in ("admin", "teacher", "director", "role", "permission"))
            )

        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                leaf = cls._call_name(child.func).rsplit(".", 1)[-1].lower()
                if is_guard_name(leaf):
                    return True
                if leaf in {"depends", "security"} and any(
                    isinstance(part, ast.Name) and is_guard_name(part.id)
                    for part in ast.walk(child)
                ):
                    return True
            if isinstance(child, ast.Compare):
                compared = [child.left, *child.comparators]
                if any(
                    isinstance(part, ast.Attribute)
                    and part.attr.lower() in {"role", "is_admin", "is_superuser", "permissions"}
                    for expression in compared
                    for part in ast.walk(expression)
                ):
                    return True
        return False

    @classmethod
    def _find_role_protected_routers(cls, tree: ast.AST) -> set[str]:
        protected: set[str] = set()
        for node in ast.walk(tree):
            targets: list[ast.expr] = []
            value: ast.AST | None = None
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, ast.AnnAssign):
                targets, value = [node.target], node.value
            if not isinstance(value, ast.Call):
                continue
            if cls._call_name(value.func).rsplit(".", 1)[-1] != "APIRouter":
                continue
            for keyword in value.keywords:
                if keyword.arg == "dependencies" and cls._has_role_guard(keyword.value):
                    for target in targets:
                        if isinstance(target, ast.Name):
                            protected.add(target.id)
        return protected

    def _check_sensitive_write_role(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        write_methods = {"post", "put", "patch", "delete"}
        sensitive_segments = {
            "admin", "school", "schools", "teacher", "teachers", "student",
            "students", "class", "classes", "assignment", "assignments",
            "submission", "submissions", "grade", "grades", "user", "users",
        }
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                continue
            if decorator.func.attr.lower() not in write_methods:
                continue
            path = next(
                (arg.value for arg in decorator.args if isinstance(arg, ast.Constant) and isinstance(arg.value, str)),
                "",
            )
            segments = {part.strip("{}").lower() for part in path.strip("/").split("/") if part}
            if not segments.intersection(sensitive_segments):
                continue
            router = self._call_name(decorator.func.value).rsplit(".", 1)[-1]
            if self._has_role_guard(node) or router in self.role_protected_routers:
                continue
            self._add(
                "RSE-API-003", "Sensitive write route has no visible role/permission guard",
                Severity.LOW, 0.60, "authorization", node,
                "An authenticated user may perform an operation reserved for a school director, teacher, or administrator.",
                "The route is reachable and no external role policy, service-layer guard, or router-level role dependency enforces the required permission.",
                "Apply explicit server-side role and action checks derived from trusted membership; authentication-only dependencies are not sufficient.",
                "Add deny tests for student-to-teacher, teacher-to-director, and cross-school role boundaries for create/update/delete operations.",
            )
            break

    def _check_route_authorization(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        sensitive_segments = {
            "admin", "school", "schools", "teacher", "teachers", "student",
            "students", "class", "classes", "assignment", "assignments",
            "submission", "submissions", "grade", "grades", "user", "users",
        }
        methods = {"get", "post", "put", "patch", "delete"}
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                continue
            method = decorator.func.attr.lower()
            if method not in methods:
                continue
            path = next(
                (arg.value for arg in decorator.args if isinstance(arg, ast.Constant) and isinstance(arg.value, str)),
                "",
            )
            segments = {part.strip("{}").lower() for part in path.strip("/").split("/") if part}
            if not segments.intersection(sensitive_segments):
                continue
            receiver = self._call_name(decorator.func.value).rsplit(".", 1)[-1]
            locally_protected = (
                self._has_dependency(node)
                or self._has_dependency(decorator)
                or receiver in self.protected_routers
            )
            if locally_protected:
                continue
            self._add(
                "RSE-API-001", "Sensitive API route has no visible local authorization dependency",
                Severity.INFO, 0.58, "authorization", node,
                "If no router-level or middleware authorization exists, private records may be exposed.",
                "The route handles private school, user, class, assignment, submission, or grade data and is not protected elsewhere.",
                "Verify backend authentication, role checks, object ownership, and tenant scope; do not rely on frontend route guards.",
                "Add negative API tests for unauthenticated users and users from other schools.",
            )

    @classmethod
    def _has_tenant_scope(cls, node: ast.AST) -> bool:
        helper_names = {
            "require_school_scope", "ensure_school_access", "assert_school_access",
            "get_school_scoped", "tenant_scope", "authorize_school",
        }
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                call_name = cls._call_name(child.func).rsplit(".", 1)[-1].lower()
                if call_name in helper_names:
                    return True
        return False

    @staticmethod
    def _is_sensitive_model_lookup(node: ast.Call) -> bool:
        sensitive_models = {"student", "submission", "grade", "assignment"}
        for child in ast.walk(node):
            if isinstance(child, ast.Name) and child.id.lower() in sensitive_models:
                return True
            if isinstance(child, ast.Attribute) and child.attr.lower() in sensitive_models:
                return True
        return False

    def _check_auth_token_randomness(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        context = node.name.lower()
        for decorator in node.decorator_list:
            if isinstance(decorator, ast.Call):
                context += " " + " ".join(
                    arg.value.lower()
                    for arg in decorator.args
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                )
        if not any(term in context for term in ("reset", "verify", "verification")):
            return
        weak_random_calls = {"random", "randint", "randrange", "choice", "choices", "getrandbits"}
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            call_name = self._call_name(child.func).lower()
            if call_name.startswith("random.") and call_name.rsplit(".", 1)[-1] in weak_random_calls:
                self._add(
                    "RSE-AUTH-003", "Authentication token flow uses a non-cryptographic random generator",
                    Severity.MEDIUM, 0.84, "authentication",
                    child,
                    "Predictable reset or verification tokens may enable account recovery or verification abuse.",
                    "The generated value is used as a security token and is exposed to or guessable by an attacker.",
                    "Generate security tokens with Python secrets module and enforce single-use expiry.",
                    "Add tests for token entropy, unpredictability, expiry, and one-time use; confirm the generated value is the actual token.",
                )
                break

    def _check_tenant_lookup(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        route_is_sensitive = False
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                continue
            if decorator.func.attr.lower() not in {"get", "post", "put", "patch", "delete"}:
                continue
            path = next(
                (arg.value for arg in decorator.args if isinstance(arg, ast.Constant) and isinstance(arg.value, str)),
                "",
            )
            segments = {part.strip("{}").lower() for part in path.strip("/").split("/") if part}
            if segments.intersection({
                "school", "schools", "student", "students", "class", "classes",
                "assignment", "assignments", "submission", "submissions", "grade", "grades",
            }):
                route_is_sensitive = True
                break
        if not route_is_sensitive or self._has_tenant_scope(node):
            return

        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            call_leaf = self._call_name(child.func).rsplit(".", 1)[-1].lower()
            if call_leaf not in {"query", "filter", "filter_by", "where", "get", "first", "one", "one_or_none"}:
                continue
            if not self._is_sensitive_model_lookup(child):
                continue
            # An ID predicate alone is not tenant authorization. This check is
            # deliberately limited to visible query syntax and known scope helpers.
            source = ast.get_source_segment("\n".join(self.lines), child) or ""
            lowered = source.lower()
            has_id_lookup = ".id" in lowered or "id=" in lowered or "id ==" in lowered
            has_scope_predicate = any(
                marker in lowered
                for marker in ("school_id", "tenant_id", "organization_id", "org_id")
            )
            if not has_id_lookup or has_scope_predicate:
                continue
            self._add(
                "RSE-API-002", "Sensitive record lookup has no visible tenant scope",
                Severity.LOW, 0.62, "tenant-isolation", child,
                "If the lookup is reachable without a separate ownership check, a user may access another school's record.",
                "The route uses an ID-oriented lookup for a student, submission, grade, or assignment and no recognized tenant-scope predicate/helper is visible in this function.",
                "Scope the database lookup to the authenticated user's school and verify object-level role/ownership before returning or changing the record.",
                "Add negative tests proving a user from school A cannot read or modify school B records; confirm any external policy helper manually.",
            )

    def _check_auth_lifecycle_and_rate_limit(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        """Emit low-confidence review signals for visible auth lifecycle controls."""
        context = node.name.lower()
        route_path = ""
        route_method = ""
        for decorator in node.decorator_list:
            if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute):
                method = decorator.func.attr.lower()
                if method in {"get", "post", "put", "patch", "delete"}:
                    route_method = method
                    route_path = next(
                        (arg.value for arg in decorator.args
                         if isinstance(arg, ast.Constant) and isinstance(arg.value, str)),
                        "",
                    ).lower()
                    context += " " + route_path

        is_recovery_flow = bool(route_path) and any(term in route_path for term in (
            "password-reset", "password_reset", "forgot-password", "forgot_password",
            "reset-password", "reset_password", "verify-email", "verify_email",
            "email-verification", "email_verification",
        ))
        is_sensitive_route = any(term in route_path for term in (
            "login", "sign-in", "signin", "password-reset", "password_reset",
            "forgot-password", "forgot_password", "reset-password", "reset_password",
            "verify-email", "verify_email",
        ))
        if not is_recovery_flow and not is_sensitive_route:
            return

        source = ast.get_source_segment("".join(line + chr(10) for line in self.lines), node) or ""
        lowered = source.lower()
        decorator_source = " ".join(
            ast.get_source_segment("".join(line + chr(10) for line in self.lines), decorator) or ""
            for decorator in node.decorator_list
        ).lower()
        lowered_with_decorators = lowered + " " + decorator_source
        if is_recovery_flow:
            expiry_markers = (
                "expires_at", "expires", "expiry", "expiration", "valid_until",
                "expires_in", "max_age", "ttl", "verify_exp",
            )
            if not any(marker in lowered for marker in expiry_markers):
                self._add(
                    "RSE-AUTH-004", "Password reset or email verification flow has no visible token-expiry check",
                    Severity.LOW, 0.55, "authentication", node,
                    "A recovery or verification token without an enforced lifetime may remain usable longer than intended.",
                    "The handler validates or consumes a security token and expiry is not enforced in this function or an external service.",
                    "Enforce server-side expiry using a trusted timestamp and reject expired tokens; do not rely on client-provided time.",
                    "Trace token creation and validation end-to-end; test expired, boundary-time, and malformed tokens.",
                )

            single_use_markers = (
                "used_at", "consumed_at", "revoked_at", "is_used", "used =",
                "consume_", "revoke_", "invalidate_", "delete(", ".delete",
                "mark_used", "token_used", "is_consumed",
            )
            if not any(marker in lowered for marker in single_use_markers):
                self._add(
                    "RSE-AUTH-005", "Password reset or email verification flow has no visible single-use invalidation",
                    Severity.LOW, 0.52, "authentication", node,
                    "A reusable recovery token may be replayed after a successful reset or verification.",
                    "The token remains valid after successful use and no database/service layer invalidates it.",
                    "Atomically consume or revoke the token after successful use and prevent concurrent replay.",
                    "Test two submissions of the same token, including concurrent requests and transaction rollback.",
                )

        if is_sensitive_route:
            limiter_markers = (
                "limiter.limit", "rate_limit", "ratelimit", "rate_limiter",
                "ratelimiter", "slowapi", "throttle", "limit_req",
            )
            has_limiter = any(marker in lowered_with_decorators for marker in limiter_markers)
            has_limiter = has_limiter or any(
                isinstance(arg, ast.Name) and any(
                    marker in arg.id.lower() for marker in ("rate_limit", "limiter", "throttle")
                )
                for decorator in node.decorator_list
                if isinstance(decorator, ast.Call)
                for arg in decorator.args
            )
            if not has_limiter:
                self._add(
                    "RSE-AUTH-006", "Sensitive authentication route has no visible rate-limit control",
                    Severity.INFO, 0.50, "authentication",
                    node,
                    "Repeated login or recovery attempts may enable credential guessing, token abuse, or resource exhaustion.",
                    "No upstream gateway, middleware, shared limiter, or service-level throttle protects this route.",
                    "Apply distributed rate limits by account and network signal, add abuse monitoring, and avoid account-enumeration responses.",
                    "Verify effective limits across multiple app instances and test bursts, lockout behavior, and legitimate recovery.",
                )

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
