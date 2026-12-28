import tempfile
import unittest
from pathlib import Path

from rse.scanner import scan_repository


class RoleGuardControlFlowTests(unittest.TestCase):
    def test_role_comparison_that_only_blocks_students_is_not_a_complete_guard(self):
        source = (
            '@router.delete("/schools/{school_id}/teachers/{teacher_id}")\n'
            'async def delete_teacher(teacher_id: int, current_user=Depends(get_current_user)):\n'
            '    if current_user.role == "student":\n'
            '        raise HTTPException(status_code=403)\n'
            '    return delete_record(teacher_id)\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(source, encoding="utf-8")
            findings = scan_repository(root)
        self.assertIn("RSE-API-003", {finding.id for finding in findings})

    def test_role_comparison_without_denial_does_not_count_as_guard(self):
        source = (
            '@router.delete("/schools/{school_id}/teachers/{teacher_id}")\n'
            'async def delete_teacher(teacher_id: int, current_user=Depends(get_current_user)):\n'
            '    if current_user.role != "teacher":\n'
            '        logger.warning("unexpected role")\n'
            '    return delete_record(teacher_id)\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(source, encoding="utf-8")
            findings = scan_repository(root)
        self.assertIn("RSE-API-003", {finding.id for finding in findings})

    def test_allowlisted_role_with_denied_else_branch_counts_as_guard(self):
        source = (
            '@router.delete("/schools/{school_id}/teachers/{teacher_id}")\n'
            'async def delete_teacher(teacher_id: int, current_user=Depends(get_current_user)):\n'
            '    if current_user.role == "director":\n'
            '        return delete_record(teacher_id)\n'
            '    else:\n'
            '        raise HTTPException(status_code=403)\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(source, encoding="utf-8")
            findings = scan_repository(root)
        self.assertNotIn("RSE-API-003", {finding.id for finding in findings})


    def test_nested_unrelated_exception_does_not_count_as_role_denial(self):
        source = (
            '@router.delete("/schools/{school_id}/teachers/{teacher_id}")\\n'
            'async def delete_teacher(teacher_id: int, current_user=Depends(get_current_user)):\\n'
            '    if current_user.role != "teacher":\\n'
            '        if not record_exists(teacher_id):\\n'
            '            raise HTTPException(status_code=404)\\n'
            '    return delete_record(teacher_id)\\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "routes.py").write_text(source, encoding="utf-8")
            findings = scan_repository(root)
        self.assertIn("RSE-API-003", {finding.id for finding in findings})

if __name__ == "__main__":
    unittest.main()
