from __future__ import annotations

import ast

from ..models import Severity


class ApiRuleMixin:
    @classmethod
    def _has_dependency(cls, node: ast.AST) -> bool:
        """Return true only for dependencies that visibly establish identity/authentication.

        Generic FastAPI dependencies such as get_session/get_db are not access
        controls and must not suppress the unauthenticated-route review signal.
        """
        exact_auth_names = {
            "get_current_user", "get_current_active_user",
            "get_authenticated_user", "get_active_user", "get_request_user",
            "require_user", "require_auth", "require_authenticated",
            "require_school_user", "require_teacher", "require_student",
            "require_school_admin", "verify_token", "verify_access_token",
            "authenticate_user", "authenticated_user", "current_user",
        }
        auth_terms = (
            "authenticated", "current_user", "principal", "auth_user",
            "auth_required", "verify_token", "verify_access_token", "authenticate",
        )
        role_terms = (
            "user", "teacher", "student", "admin", "director", "principal",
            "role", "permission",
        )
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            if cls._call_name(child.func).rsplit(".", 1)[-1] not in {"Depends", "Security"}:
                continue
            for arg in child.args:
                dependency_name = cls._call_name(arg).rsplit(".", 1)[-1].lower()
                if dependency_name in exact_auth_names:
                    return True
                if dependency_name.startswith("require_") and any(
                    term in dependency_name for term in role_terms
                ):
                    return True
                if any(term in dependency_name for term in auth_terms):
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
    def _contains_access_denial(cls, nodes: list[ast.stmt]) -> bool:
        """Recognize only a direct denial in the branch being evaluated.

        A nested exception for an unrelated condition must not make an outer
        role comparison look like an authorization guard.
        """
        denial_calls = {"abort", "deny_access", "forbid", "raise_forbidden"}
        for statement in nodes:
            if isinstance(statement, ast.Raise):
                return True
            value = getattr(statement, "value", None)
            if isinstance(value, ast.Call):
                leaf = cls._call_name(value.func).rsplit(".", 1)[-1].lower()
                if leaf in denial_calls:
                    return True
        return False

    @classmethod
    def _condition_checks_role(cls, node: ast.AST) -> bool:
        role_attributes = {"role", "is_admin", "is_superuser", "permissions"}
        return any(
            isinstance(part, ast.Attribute) and part.attr.lower() in role_attributes
            for part in ast.walk(node)
        )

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

            if not isinstance(child, ast.If) or not cls._condition_checks_role(child.test):
                continue

            # A role comparison is only a guard when its rejecting branch
            # directly denies access. Merely mentioning current_user.role is
            # not enough, and nested unrelated exceptions do not count.
            if isinstance(child.test, ast.Compare) and child.test.ops:
                operator = child.test.ops[0]
                if isinstance(operator, (ast.NotEq, ast.NotIn)) and cls._contains_access_denial(child.body):
                    return True
                if isinstance(operator, (ast.Eq, ast.In)) and cls._contains_access_denial(child.orelse):
                    return True
            elif isinstance(child.test, ast.UnaryOp) and isinstance(child.test.op, ast.Not):
                if cls._contains_access_denial(child.body):
                    return True
            elif cls._contains_access_denial(child.orelse):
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
        sensitive_models = {
            "student", "submission", "grade", "assignment",
            "learningmemory", "learning_memory", "memory",
            "organization", "org", "profile", "profiles",
        }
        for child in ast.walk(node):
            if isinstance(child, ast.Name) and child.id.lower() in sensitive_models:
                return True
            if isinstance(child, ast.Attribute) and child.attr.lower() in sensitive_models:
                return True
        return False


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
                "memory", "learning_memory", "profile", "profiles",
                "organization", "organizations", "org", "user", "users",
            }):
                route_is_sensitive = True
                break
        if not route_is_sensitive:
            return
        has_tenant_helper = self._has_tenant_scope(node)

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
            has_id_lookup = (
                ".id" in lowered or "id=" in lowered or "id ==" in lowered
                or (call_leaf == "get" and bool(child.args))
            )
            if not has_id_lookup:
                continue

            user_owned_models = {"learningmemory", "learning_memory", "memory", "profile", "profiles"}
            is_user_owned_lookup = any(
                (isinstance(part, ast.Name) and part.id.lower() in user_owned_models)
                or (isinstance(part, ast.Attribute) and part.attr.lower() in user_owned_models)
                for part in ast.walk(child)
            )
            has_owner_scope = any(
                marker in lowered
                for marker in ("user_id", "owner_id", "student_id", "created_by_id", "account_id")
            )
            has_tenant_predicate = any(
                marker in lowered
                for marker in ("school_id", "tenant_id", "organization_id", "org_id")
            )

            if is_user_owned_lookup:
                if not has_owner_scope:
                    self._add(
                        "RSE-API-004", "User-owned learning resource lookup has no visible owner scope",
                        Severity.LOW, 0.62, "object-authorization", child,
                        "A learner may access another user's learning memory or profile if an identifier is accepted without checking ownership.",
                        "The lookup targets a memory/profile-like record by identifier and no user/owner/student/account ownership predicate is visible in the query.",
                        "Constrain user-owned resources to the authenticated user's immutable identity; organization membership alone is not object ownership.",
                        "Add negative tests proving user A cannot read, update, or delete user B's memory/profile, including same-school and same-organization cases.",
                    )
                else:
                    # For a user-owned record, an explicit owner predicate is
                    # the relevant object boundary; do not mislabel it as a
                    # tenant-only lookup.
                    continue

            if has_tenant_predicate or has_tenant_helper:
                continue
            self._add(
                "RSE-API-002", "Sensitive record lookup has no visible tenant scope",
                Severity.LOW, 0.62, "tenant-isolation", child,
                "If the lookup is reachable without a separate ownership check, a user may access another school's record.",
                "The route uses an ID-oriented lookup for a student, submission, grade, or assignment and no recognized tenant-scope predicate/helper is visible in this function.",
                "Scope the database lookup to the authenticated user's school and verify object-level role/ownership before returning or changing the record.",
                "Add negative tests proving a user from school A cannot read or modify school B records; confirm any external policy helper manually.",
            )

