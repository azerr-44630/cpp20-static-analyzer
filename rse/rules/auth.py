from __future__ import annotations

import ast

from ..models import Severity


class AuthRuleMixin:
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

