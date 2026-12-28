"""Parser-backed, read-only C/C++ source analysis using Tree-sitter."""
from __future__ import annotations
import os, re
from pathlib import Path
try:
    from tree_sitter import Language, Parser
    import tree_sitter_cpp
except ImportError as exc:
    raise RuntimeError("C++ AST analysis requires requirements-cpp.txt dependencies") from exc

CPP_LANGUAGE = Language(tree_sitter_cpp.language())
CPP_EXTENSIONS = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx"}
DEFAULT_MAX_FILE_BYTES = 2 * 1024 * 1024
DANGEROUS_CALLS = {
    "strcpy":"unsafe_strcpy", "strcat":"unsafe_strcat", "sprintf":"unsafe_sprintf",
    "vsprintf":"unsafe_vsprintf", "gets":"unsafe_gets", "scanf":"unbounded_scanf_review",
    "sscanf":"unbounded_sscanf_review", "malloc":"manual_malloc",
    "calloc":"manual_calloc", "realloc":"manual_realloc",
}
class CppASTAnalyzer:
    """Find selected C++ constructs from syntax nodes, never regex source matches."""
    def __init__(self, max_file_bytes: int = DEFAULT_MAX_FILE_BYTES):
        if max_file_bytes < 1: raise ValueError("max_file_bytes must be positive")
        self.max_file_bytes=max_file_bytes
        self.issues=[]
        self._parser=Parser(CPP_LANGUAGE)
    @staticmethod
    def _text(source,node):
        return source[node.start_byte:node.end_byte].decode("utf-8",errors="replace")
    @staticmethod
    def _walk(node):
        yield node
        for child in node.children: yield from CppASTAnalyzer._walk(child)
    @staticmethod
    def _callee_name(source,node):
        function=node.child_by_field_name("function")
        if function is None and node.named_children: function=node.named_children[0]
        if function is None: return ""
        spelling=source[function.start_byte:function.end_byte].decode("utf-8",errors="replace")
        return re.split(r"[^A-Za-z0-9_]",spelling)[-1]
    def _finding(self,file_path,node,rule,message,source):
        return {"file":file_path,"line":node.start_point.row+1,"column":node.start_point.column+1,
                "type":rule,"rule_id":f"RSE-CPP-{rule.upper()}","message":message,
                "code":self._text(source,node).strip()[:500],"engine":"tree-sitter-cpp",
                "confidence":"review"}
    def analyze_file(self,file_path):
        path=Path(file_path)
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in CPP_EXTENSIONS: return []
        try:
            if path.stat().st_size>self.max_file_bytes: return []
            source=path.read_bytes()
            if len(source)>self.max_file_bytes: return []
            source.decode("utf-8")
        except (OSError,UnicodeError): return []
        tree=self._parser.parse(source)
        if tree.root_node.has_error: return []
        findings=[]; seen=set()
        for node in self._walk(tree.root_node):
            if node.type=="new_expression":
                is_array="[" in self._text(source,node)
                rule="raw_new_array" if is_array else "raw_new"
                message=("Raw array allocation with new[]: review ownership and bounds." if is_array
                         else "Raw allocation with new: review ownership and exception safety.")
            elif node.type=="call_expression":
                name=self._callee_name(source,node)
                rule=DANGEROUS_CALLS.get(name)
                if not rule: continue
                message=f"Call to {name} requires bounds/ownership review; runtime safety is not proven."
            else: continue
            finding=self._finding(str(path),node,rule,message,source)
            key=(finding["line"],finding["column"],finding["type"])
            if key not in seen: seen.add(key); findings.append(finding)
        findings.sort(key=lambda x:(x["line"],x["column"],x["type"]))
        self.issues.extend(findings)
        return findings
    def analyze_directory(self,directory="."):
        self.issues=[]
        root=Path(directory)
        if root.is_symlink() or not root.is_dir():
            raise ValueError("C++ scan root must be an existing, non-symlink directory")
        root=root.resolve(strict=True)
        for current,dirs,files in os.walk(root,topdown=True,followlinks=False):
            current_path=Path(current)
            dirs[:]=sorted(n for n in dirs if n not in {".git","node_modules",".venv","venv","build","dist"}
                            and not (current_path/n).is_symlink())
            for name in sorted(files):
                path=current_path/name
                if path.suffix.lower() in CPP_EXTENSIONS and not path.is_symlink():
                    self.analyze_file(str(path))
        return list(self.issues)
def scan_code(directory="."):
    analyzer=CppASTAnalyzer()
    issues=analyzer.analyze_directory(directory)
    print(f"\n[C++ AST] '{directory}' qovluğu Tree-sitter C++ parser-i ilə yoxlanılır...")
    if not issues: print("  [✓] Seçilmiş təhlükəli konstruksiyalar tapılmadı.")
    else:
        for issue in issues:
            print(f"  [!] {issue['type']}: {issue['file']}:{issue['line']}:{issue['column']}")
            print(f"      Kod: {issue['code']}")
        print(f"  [!] Skan başa çatdı. Cəmi {len(issues)} review siqnalı tapıldı.")
    return issues
if __name__=="__main__": scan_code()
