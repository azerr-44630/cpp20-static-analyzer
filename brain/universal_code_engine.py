"""Conservative syntax triage; parsing success is not a security verdict."""
import ast


class UniversalCodeEngine:
    def __init__(self, db_path="agent_memory.db"):
        self.db_path = db_path

    def analyze_code(self, code_str: str, lang: str = "python"):
        if not isinstance(code_str, str) or len(code_str) > 1_000_000:
            return [{"status": "REVIEW", "details": "Giriş etibarsızdır və ya ölçü həddini aşır."}]
        if lang.lower() not in {"python", "py"}:
            return [{"status": "REVIEW", "details": "Bu mühərrik yalnız Python sintaksisini yoxlayır."}]
        indicators = ("def ", "import ", "class ", "=", "(", ")", ":", "return ", "sys.", "os.")
        if not any(marker in code_str for marker in indicators):
            return [{"status": "INFO", "details": "Giriş kod kimi təsnif edilmədi; təhlükəsiz olduğu təsdiqlənmir."}]
        try:
            ast.parse(code_str)
        except SyntaxError as exc:
            return [{
                "status": "REVIEW",
                "details": f"Python sintaksisi parse olunmadı (sətir {exc.lineno or 0}); təhlükəsiz nəticə çıxarmaq mümkün deyil.",
            }]
        return [{
            "status": "INFO",
            "details": "Python AST parse olundu; bu mərhələ təhlükəsizlik analizi və ya CLEAN hökmü deyil.",
        }]
