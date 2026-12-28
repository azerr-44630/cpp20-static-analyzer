import tempfile
import unittest
from pathlib import Path

from rse.scanner import scan_repository


class ScannerTests(unittest.TestCase):
    def test_detects_known_patterns_and_reports_relative_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "api.py").write_text(
                "import requests\nrequests.get(url, verify=False)\nsubprocess.run(cmd, shell=True)\n",
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual({finding.id for finding in findings}, {"RSE-PY-001", "RSE-PY-002"})
            self.assertTrue(all(finding.location.startswith("api.py:") for finding in findings))

    def test_ignores_env_and_dependency_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("password='abcdefghi'", encoding="utf-8")
            vendor = root / "node_modules"
            vendor.mkdir()
            (vendor / "bad.py").write_text("requests.get(url, verify=False)", encoding="utf-8")
            self.assertEqual(scan_repository(root), [])

    def test_detects_possible_hard_coded_credential_but_not_placeholder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "settings.py").write_text(
                'TOKEN = "sk_live_123456789"\nTEST_TOKEN = "sensitive"\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-PY-003"])

    def test_does_not_apply_python_rules_to_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "notes.md").write_text("requests.get(url, verify=False)\n", encoding="utf-8")
            self.assertEqual(scan_repository(root), [])

    def test_reports_interpolated_sql_only_at_execution_site(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "db.py").write_text(
                'query = f"SELECT * FROM users WHERE id = {user_id}"\n'
                'cursor.execute(f"SELECT * FROM users WHERE id = {user_id}")\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].id, "RSE-PY-004")
            self.assertEqual(findings[0].location, "db.py:2")


    def test_detects_sqlalchemy_text_wrapped_interpolated_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "db.py").write_text(
                'session.execute(text(f"SELECT * FROM students WHERE id={student_id}"))\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-PY-004"])

    def test_detects_multiline_calls_and_ignores_comments_and_plain_strings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "api.py").write_text(
                "# requests.get(url, verify=False)\n"
                "note = 'subprocess.run(cmd, shell=True)'\n"
                "requests.get(\n    url,\n    verify=False,\n)\n",
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-PY-001"])
            self.assertEqual(findings[0].location, "api.py:3")

    def test_detects_multiline_subprocess_and_sql_execute(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "db.py").write_text(
                "subprocess.run(\n    command,\n    shell=True,\n)\n"
                'cursor.execute(f"SELECT * FROM users WHERE id={user_id}")\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual(
                {finding.id for finding in findings},
                {"RSE-PY-002", "RSE-PY-004"},
            )

    def test_ignores_unrelated_functions_with_security_named_keywords(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "api.py").write_text(
                "custom_client.request(url, verify=False)\n"
                "custom_runner.run(command, shell=True)\n"
                "logger.execute(f'SELECT {value}')\n",
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root), [])


    def test_detects_jwt_signature_verification_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                'claims = jwt.decode(token, key, algorithms=["HS256"], '
                'options={"verify_signature": False})\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-PY-005"])
            self.assertEqual(findings[0].severity.value, "Critical")

    def test_does_not_flag_jwt_with_signature_verification_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                'claims = jwt.decode(token, key, algorithms=["HS256"], '
                'options={"verify_signature": True})\n',
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root), [])

    def test_detects_cors_wildcard_with_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text(
                'app.add_middleware(CORSMiddleware, allow_origins=["*"], '
                'allow_credentials=True, allow_methods=["*"], allow_headers=["*"])\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-PY-006"])

    def test_does_not_flag_explicit_cors_origins_or_disabled_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text(
                'app.add_middleware(CORSMiddleware, allow_origins=["https://school.example"], '
                'allow_credentials=True)\n'
                'app.add_middleware(CORSMiddleware, allow_origins=["*"], '
                'allow_credentials=False)\n',
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root), [])


    def test_flags_eval_and_exec_as_dynamic_code_execution_sinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "dynamic.py").write_text(
                "result = eval(user_input)\n"
                "exec(untrusted_source)\n",
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual(
                [finding.id for finding in findings],
                ["RSE-PY-008", "RSE-PY-008"],
            )
            self.assertTrue(all(finding.severity.value == "High" for finding in findings))

    def test_does_not_flag_ast_literal_eval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "parser.py").write_text(
                "value = ast.literal_eval(serialized_literal)\n",
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root), [])

    def test_detects_literal_jwt_signing_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                'token = jwt.encode(payload, "prod-signing-key-123", algorithm="HS256")\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-PY-007"])

    def test_does_not_flag_jwt_decode_public_key_literal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                'claims = jwt.decode(token, "public-key-material-123", algorithms=["RS256"])\n',
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root), [])


    def test_flags_sensitive_route_without_visible_authorization_dependency(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.get("/schools/{school_id}/students")\n'
                'async def list_students(school_id: int):\n'
                '    return []\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-API-001"])
            self.assertEqual(findings[0].severity.value, "Informational")

    def test_does_not_treat_raw_oauth_scheme_as_authentication(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.get("/schools/{school_id}/students")\n'
                'async def list_students(token=Security(oauth2_scheme)):\n'
                '    return []\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertIn("RSE-API-001", {finding.id for finding in findings})

    def test_flags_sensitive_route_with_database_dependency_but_no_authentication(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.get("/schools/{school_id}/students")\n'
                'async def list_students(session=Depends(get_session)):\n'
                '    return session.query(Student).all()\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertIn("RSE-API-001", {finding.id for finding in findings})

    def test_does_not_flag_route_with_dependency_or_router_level_dependency(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                'router = APIRouter(dependencies=[Depends(require_school_user)])\n'
                '@router.get("/schools/{school_id}/students")\n'
                'async def list_students(school_id: int):\n'
                '    return []\n'
                '@app.get("/grades")\n'
                'async def list_grades(user=Security(require_teacher)):\n'
                '    return []\n',
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root), [])

    def test_flags_id_only_sensitive_record_lookup_without_tenant_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.get("/schools/{school_id}/students/{student_id}")\n'
                'async def get_student(student_id: int, session=Depends(get_session)):\n'
                '    return session.query(Student).filter(Student.id == student_id).first()\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            tenant_findings = [finding for finding in findings if finding.id == "RSE-API-002"]
            self.assertEqual(len(tenant_findings), 1)
            self.assertEqual(tenant_findings[0].severity.value, "Low")
            self.assertEqual(tenant_findings[0].category, "tenant-isolation")

    def test_does_not_flag_sensitive_lookup_scoped_to_school(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.get("/students/{student_id}")\n'
                'async def get_student(student_id: int, current_user=Depends(get_current_user), session=Depends(get_session)):\n'
                '    return session.query(Student).filter(Student.id == student_id, Student.school_id == current_user.school_id).first()\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertNotIn("RSE-API-002", {finding.id for finding in findings})

    def test_does_not_flag_lookup_when_recognized_tenant_helper_is_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.get("/students/{student_id}")\n'
                'async def get_student(student_id: int, session=Depends(get_session)):\n'
                '    assert_school_access(current_user)\n'
                '    return session.query(Student).filter(Student.id == student_id).first()\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertNotIn("RSE-API-002", {finding.id for finding in findings})

    def test_flags_sensitive_write_route_with_authentication_but_no_role_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.post("/schools/{school_id}/teachers")\n'
                'async def create_teacher(payload: TeacherCreate, current_user=Depends(get_current_user)):\n'
                '    return create_user(payload)\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            role_findings = [finding for finding in findings if finding.id == "RSE-API-003"]
            self.assertEqual(len(role_findings), 1)
            self.assertEqual(role_findings[0].severity.value, "Low")
            self.assertEqual(role_findings[0].category, "authorization")

    def test_does_not_flag_sensitive_write_with_explicit_role_dependency(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.post("/schools/{school_id}/teachers")\n'
                'async def create_teacher(payload: TeacherCreate, current_user=Depends(require_director)):\n'
                '    return create_user(payload)\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertNotIn("RSE-API-003", {finding.id for finding in findings})

    def test_does_not_flag_sensitive_write_with_inline_role_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.patch("/students/{student_id}/grades")\n'
                'async def update_grade(student_id: int, current_user=Depends(get_current_user)):\n'
                '    if current_user.role != "teacher":\n'
                '        raise HTTPException(status_code=403)\n'
                '    return update_record(student_id)\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertNotIn("RSE-API-003", {finding.id for finding in findings})

    def test_does_not_flag_sensitive_write_with_router_level_role_dependency(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                'router = APIRouter(dependencies=[Depends(require_school_admin)])\n'
                '@router.delete("/schools/{school_id}/students/{student_id}")\n'
                'async def delete_student(student_id: int):\n'
                '    return delete_record(student_id)\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertNotIn("RSE-API-003", {finding.id for finding in findings})

    def test_detects_jwt_expiration_verification_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                'claims = jwt.decode(token, key, algorithms=["HS256"], options={"verify_exp": False})\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-AUTH-001"])
            self.assertEqual(findings[0].severity.value, "High")

    def test_detects_jwt_issuer_and_audience_verification_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                'claims = jwt.decode(token, key, algorithms=["HS256"], '
                'options={"verify_aud": False, "verify_iss": False})\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-AUTH-002"])

    def test_does_not_flag_jwt_with_expiry_issuer_and_audience_checks_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                'claims = jwt.decode(token, key, algorithms=["HS256"], '
                'options={"verify_exp": True, "verify_aud": True, "verify_iss": True})\n',
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root), [])

    def test_detects_noncryptographic_random_in_password_reset_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                'def create_password_reset_token():\n'
                '    return str(random.randint(100000, 999999))\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-AUTH-003"])
            self.assertEqual(findings[0].severity.value, "Medium")

    def test_detects_noncryptographic_random_in_async_email_verification_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                'async def create_email_verification_token():\n'
                '    return str(random.getrandbits(64))\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-AUTH-003"])

    def test_does_not_flag_secrets_token_in_password_reset_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                'def create_password_reset_token():\n'
                '    return secrets.token_urlsafe(32)\n',
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root), [])

    def test_does_not_flag_randomness_outside_authentication_token_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "reports.py").write_text(
                'def choose_random_report_sample():\n'
                '    return random.choice(records)\n',
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root), [])

    def test_skips_invalid_python_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "broken.py").write_text("def broken(:\n", encoding="utf-8")
            self.assertEqual(scan_repository(root), [])


    def test_flags_password_reset_flow_missing_expiry_and_single_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                '@router.post("/password-reset/confirm")\n'
                'async def confirm_password_reset(token: str):\n'
                '    user = find_user_by_reset_token(token)\n'
                '    update_password(user)\n'
                '    return {"ok": True}\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual(
                {finding.id for finding in findings},
                {"RSE-AUTH-004", "RSE-AUTH-005", "RSE-AUTH-006"},
            )

    def test_does_not_flag_visible_expiry_single_use_and_rate_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                '@router.post("/password-reset/confirm")\n'
                '@limiter.limit("5/minute")\n'
                'async def confirm_password_reset(token: str):\n'
                '    expires_at = token_record.expires_at\n'
                '    if expires_at < utcnow():\n'
                '        raise HTTPException(status_code=400)\n'
                '    token_record.used_at = utcnow()\n'
                '    return {"ok": True}\n',
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root), [])

    def test_flags_login_route_without_visible_rate_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "auth.py").write_text(
                '@router.post("/login")\n'
                'async def login(credentials):\n'
                '    return authenticate(credentials)\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertEqual([finding.id for finding in findings], ["RSE-AUTH-006"])

    def test_does_not_flag_unrelated_route_for_missing_rate_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.post("/health-check")\n'
                'async def create_assignment(payload):\n'
                '    return save(payload)\n',
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root), [])


    def test_flags_sqlalchemy_session_get_without_tenant_or_owner_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.get("/api/learning_memory/{memory_id}")\\n'
                'async def get_memory(memory_id: int, session=Depends(get_session)):\\n'
                '    return session.get(LearningMemory, memory_id)\\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            ids = {finding.id for finding in findings}
            self.assertIn("RSE-API-002", ids)
            self.assertIn("RSE-API-004", ids)

    def test_organization_scope_does_not_replace_learning_memory_owner_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.get("/api/learning_memory/{memory_id}")\\n'
                'async def get_memory(memory_id: int, current_user=Depends(get_current_user), session=Depends(get_session)):\\n'
                '    return session.query(LearningMemory).filter(LearningMemory.id == memory_id, LearningMemory.organization_id == current_user.organization_id).first()\\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            ids = {finding.id for finding in findings}
            self.assertNotIn("RSE-API-002", ids)
            self.assertIn("RSE-API-004", ids)

    def test_tenant_helper_does_not_replace_learning_memory_owner_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.get("/api/learning_memory/{memory_id}")\\n'
                'async def get_memory(memory_id: int, current_user=Depends(get_current_user), session=Depends(get_session)):\\n'
                '    assert_school_access(current_user)\\n'
                '    return session.get(LearningMemory, memory_id)\\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            ids = {finding.id for finding in findings}
            self.assertNotIn("RSE-API-002", ids)
            self.assertIn("RSE-API-004", ids)

    def test_does_not_flag_learning_memory_lookup_scoped_to_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.get("/api/learning_memory/{memory_id}")\\n'
                'async def get_memory(memory_id: int, current_user=Depends(get_current_user), session=Depends(get_session)):\\n'
                '    return session.query(LearningMemory).filter(LearningMemory.id == memory_id, LearningMemory.user_id == current_user.id).first()\\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            ids = {finding.id for finding in findings}
            self.assertNotIn("RSE-API-002", ids)
            self.assertNotIn("RSE-API-004", ids)

    def test_flags_session_get_for_student_without_school_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(
                '@router.get("/schools/{school_id}/students/{student_id}")\\n'
                'async def get_student(student_id: int, session=Depends(get_session)):\\n'
                '    return session.get(Student, student_id)\\n',
                encoding="utf-8",
            )
            findings = scan_repository(root)
            self.assertIn("RSE-API-002", {finding.id for finding in findings})


if __name__ == "__main__":
    unittest.main()
