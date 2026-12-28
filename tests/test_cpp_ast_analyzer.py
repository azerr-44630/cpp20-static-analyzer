import tempfile
import unittest
from pathlib import Path
from skills.cpp_analyzer.ast_engine import CppASTAnalyzer

class CppAstAnalyzerTests(unittest.TestCase):
    def scan(self, code):
        with tempfile.TemporaryDirectory() as temp_dir:
            source=Path(temp_dir)/"sample.cpp"
            source.write_text(code,encoding="utf-8")
            return CppASTAnalyzer().analyze_file(str(source))
    def test_detects_multiline_qualified_unsafe_call(self):
        findings=self.scan("#include <cstring>\nvoid f(char* a,const char* b){\n std::strcpy(\n a,\n b);\n}\n")
        self.assertEqual([x["type"] for x in findings],["unsafe_strcpy"])
        self.assertEqual(findings[0]["line"],3)
        self.assertEqual(findings[0]["engine"],"tree-sitter-cpp")
    def test_ignores_comments_and_string_literals(self):
        findings=self.scan('// strcpy(dst,src); new int[4];\nconst char* x="sprintf(dst,src)";\n/* gets(buffer); */\nint main(){return 0;}\n')
        self.assertEqual(findings,[])
    def test_detects_new_array_expression(self):
        self.assertEqual([x["type"] for x in self.scan("int main(){auto p=new int[12]; delete[] p;}\n")],["raw_new_array"])
    def test_detects_scalar_new_expression(self):
        self.assertEqual([x["type"] for x in self.scan("struct X{}; int main(){auto p=new X; delete p;}\n")],["raw_new"])
    def test_detects_template_and_namespace_calls(self):
        self.assertEqual([x["type"] for x in self.scan("namespace n { template<class T> void f(T* p) { ::gets(p); } }\n")],["unsafe_gets"])
    def test_detects_manual_allocation_family(self):
        findings=self.scan("#include <cstdlib>\nvoid f(){auto p=std::malloc(32); auto q=calloc(2,8);}\n")
        self.assertEqual([x["type"] for x in findings],["manual_malloc","manual_calloc"])
    def test_does_not_scan_non_cpp_files(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.py"; p.write_text("strcpy(a,b)",encoding="utf-8")
            self.assertEqual(CppASTAnalyzer().analyze_file(str(p)),[])
    def test_skips_malformed_translation_unit(self):
        self.assertEqual(self.scan("int main( { strcpy(a,b); "),[])
    def test_skips_oversized_files(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"large.cpp"; p.write_text(" "*100,encoding="utf-8")
            self.assertEqual(CppASTAnalyzer(max_file_bytes=10).analyze_file(str(p)),[])
    def test_rejects_symlink_scan_root(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"root"; root.mkdir()
            link=Path(d)/"link"; link.symlink_to(root,target_is_directory=True)
            with self.assertRaises(ValueError): CppASTAnalyzer().analyze_directory(link)
    def test_directory_scan_skips_symlink_files(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); target=root/"target.cpp"; target.write_text("void f(){gets(x);}",encoding="utf-8")
            (root/"linked.cpp").symlink_to(target)
            findings = CppASTAnalyzer().analyze_directory(root)
            self.assertEqual([item["type"] for item in findings], ["unsafe_gets"])
            self.assertEqual({Path(item["file"]).name for item in findings}, {"target.cpp"})
if __name__=="__main__": unittest.main()
