"""Constrained tool adapters. No dynamic code execution or private-network fetches."""
from __future__ import annotations

import ast
import json
import math
import operator
import os
import platform
import re
from urllib.parse import quote

from bs4 import BeautifulSoup

from core.safe_http import SafeHTTPError, safe_http_get


class ToolManager:
    def __init__(self):
        self.headers = {"User-Agent": "RSE-SafeFetcher/1.0"}

    @staticmethod
    def _safe_calculate(expression: str):
        if not isinstance(expression, str) or not expression.strip() or len(expression) > 256:
            raise ValueError("Riyazi ifadə boş ola bilməz və 256 simvoldan uzun olmamalıdır.")
        tree = ast.parse(expression, mode="eval")
        nodes = list(ast.walk(tree))
        if len(nodes) > 32:
            raise ValueError("Riyazi ifadə çox mürəkkəbdir.")

        binary = {
            ast.Add: operator.add, ast.Sub: operator.sub,
            ast.Mult: operator.mul, ast.Div: operator.truediv,
            ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
            ast.Pow: operator.pow,
        }
        unary = {ast.UAdd: operator.pos, ast.USub: operator.neg}

        def evaluate(node):
            if isinstance(node, ast.Expression):
                return evaluate(node.body)
            if isinstance(node, ast.Constant) and type(node.value) in (int, float):
                value = node.value
            elif isinstance(node, ast.BinOp) and type(node.op) in binary:
                left, right = evaluate(node.left), evaluate(node.right)
                if isinstance(node.op, ast.Pow) and (abs(right) > 100 or abs(left) > 1_000_000):
                    raise ValueError("Qüvvət əməliyyatı icazə verilən həddi aşır.")
                value = binary[type(node.op)](left, right)
            elif isinstance(node, ast.UnaryOp) and type(node.op) in unary:
                value = unary[type(node.op)](evaluate(node.operand))
            else:
                raise ValueError("Yalnız ədədlər və +, -, *, /, //, %, ** əməliyyatları dəstəklənir.")
            if not isinstance(value, (int, float)):
                raise ValueError("Hesablama nəticəsi ədəd deyil.")
            if isinstance(value, int) and value.bit_length() > 333:
                raise ValueError("Hesablama nəticəsi icazə verilən həddi aşır.")
            if isinstance(value, float) and (not math.isfinite(value) or abs(value) > 1e100):
                raise ValueError("Hesablama nəticəsi icazə verilən həddi aşır.")
            return value

        return evaluate(tree)

    def execute_tool(self, tool_name: str, param: str) -> str:
        if tool_name == "web_search":
            return self.web_search(param)
        if tool_name == "web_fetch":
            return self.web_fetch(param)
        if tool_name == "domain_osint":
            return self.domain_osint(param)
        if tool_name == "github_osint":
            return self.github_osint(param)
        if tool_name == "repo_inspect":
            return self.repo_inspect(param)
        if tool_name == "system_info":
            return self.system_info()
        if tool_name == "calculator":
            try:
                return f"Nəticə: {self._safe_calculate(param)}"
            except (ValueError, SyntaxError, ZeroDivisionError, OverflowError) as exc:
                return f"Riyazi ifadə qəbul edilmədi: {exc}"
        return "Alət tapılmadı."

    @staticmethod
    def clean_target_url(raw_input: str) -> str:
        if not isinstance(raw_input, str):
            raise ValueError("URL mətn olmalıdır.")
        http_match = re.search(r"https?://[^\s\]\)]+", raw_input, re.IGNORECASE)
        if http_match:
            return http_match.group(0).rstrip(")]}>,")
        domain_match = re.search(r"[a-zA-Z0-9-]+\.[a-zA-Z]{2,}[^\s\]\)]*", raw_input)
        if domain_match:
            clean = domain_match.group(0).rstrip(")]}>,")
            return "https://" + clean
        return raw_input.strip()

    @staticmethod
    def _github_username(value: str) -> str:
        user = value.replace("https://github.com/", "").replace("http://github.com/", "")
        user = user.replace("github.com/", "").strip("/ ")
        if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", user):
            raise ValueError("GitHub istifadəçi adı düzgün formatda deyil.")
        return user

    @staticmethod
    def _github_repo(value: str) -> str:
        clean = value.replace("https://github.com/", "").replace("http://github.com/", "")
        clean = clean.replace("github.com/", "").strip("/ ")
        parts = clean.split("/")
        if len(parts) != 2 or not all(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", part) for part in parts):
            raise ValueError("GitHub repo ünvanı owner/repo formatında olmalıdır.")
        return "/".join(parts)

    def github_osint(self, username: str) -> str:
        try:
            user = self._github_username(username)
            response = safe_http_get(
                f"https://api.github.com/users/{quote(user, safe='')}",
                allowed_hosts={"api.github.com"},
                max_bytes=500_000,
            )
            if response.status_code != 200:
                return f"GitHub istifadəçisi tapılmadı ({user}). Status: {response.status_code}"
            data = json.loads(response.text)
            repos_url = data.get("repos_url", "")
            repos = []
            if repos_url:
                repos_response = safe_http_get(
                    repos_url, allowed_hosts={"api.github.com"}, max_bytes=1_000_000
                )
                if repos_response.status_code == 200:
                    repos = json.loads(repos_response.text)
            repo_names = [
                f"  • {item.get('name', 'unknown')} ({item.get('language') or 'Bilinmir'})"
                for item in repos[:10]
            ]
            return "\n".join([
                f"### GitHub Profil OSINT ({user}):",
                f"• Ad / Bio: {data.get('name') or 'Qeyd olunmayıb'} | {data.get('bio') or 'Bio yoxdur'}",
                f"• Yaradılma Tarixi: {str(data.get('created_at', ''))[:10]}",
                f"• İzləyici / İzlənən: {data.get('followers')} / {data.get('following')}",
                f"• İctimai repolar ({data.get('public_repos', 0)}):",
                "\n".join(repo_names) if repo_names else "  • Açıq repo tapılmadı.",
            ])
        except (SafeHTTPError, ValueError, json.JSONDecodeError, OSError) as exc:
            return f"GitHub OSINT sorğusu rədd edildi və ya uğursuz oldu: {exc}"

    def repo_inspect(self, repo_path: str) -> str:
        try:
            clean_path = self._github_repo(repo_path)
            readme_url = f"https://raw.githubusercontent.com/{clean_path}/HEAD/README.md"
            response = safe_http_get(
                readme_url, allowed_hosts={"raw.githubusercontent.com"}, max_bytes=500_000
            )
            if response.status_code == 200:
                text = response.text
                return f"### '{clean_path}' README məzmunu:\n\n{text[:1500]}{'...' if len(text) > 1500 else ''}"
            contents_url = f"https://api.github.com/repos/{clean_path}/contents"
            contents = safe_http_get(
                contents_url, allowed_hosts={"api.github.com"}, max_bytes=500_000
            )
            if contents.status_code == 200:
                files = json.loads(contents.text)
                listing = "\n".join(
                    f"  • {item.get('name', 'unknown')} ({item.get('type', 'unknown')})"
                    for item in files[:100]
                )
                return f"### '{clean_path}' repo faylları:\n{listing}"
            return f"Repo məlumatı alınmadı. Status: {contents.status_code}"
        except (SafeHTTPError, ValueError, json.JSONDecodeError, OSError) as exc:
            return f"Repo analizi rədd edildi və ya uğursuz oldu: {exc}"

    def system_info(self) -> str:
        uname = platform.uname()
        return (
            f"### Sistem məlumatı:\n• ƏS: {uname.system} {uname.release}"
            f"\n• Arxitektura: {uname.machine}\n• Cari qovluq: {os.getcwd()}"
        )

    @staticmethod
    def _clean_query(query: str) -> str:
        junk = [
            "haqqında məlumat ver", "haqqında ətraflı məlumat ver",
            "haqqında danış", "haqqında bilgi ver", "izah et",
            "haqqında", "nədir", "kimdir", "mənə de",
        ]
        cleaned = query.lower()
        for phrase in junk:
            cleaned = cleaned.replace(phrase, "")
        return cleaned.strip() or query

    def web_search(self, query: str, limit: int = 5) -> str:
        query = self._clean_query(query)
        try:
            response = safe_http_get(
                f"https://www.bing.com/search?q={quote(query)}",
                allowed_hosts={"www.bing.com"}, max_bytes=1_500_000,
            )
            if response.status_code != 200:
                return f"Axtarış xətası (Status kodu: {response.status_code})"
            soup = BeautifulSoup(response.text, "html.parser")
            results = soup.find_all("li", class_="b_algo", limit=max(1, min(limit, 10)))
            output = [f"### Canlı internet axtarış nəticələri ('{query}'):"] 
            for index, result in enumerate(results, 1):
                title_tag = result.find("h2")
                link_tag = title_tag.find("a") if title_tag else None
                title = title_tag.get_text(" ", strip=True) if title_tag else "Başlıq yoxdur"
                link = link_tag.get("href", "") if link_tag else ""
                snippet_tag = result.find("p")
                snippet = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""
                output.append(f"{index}. **{title}** {snippet} Keçid: {link}")
            return "\n".join(output) if results else f"'{query}' üzrə açıq məlumat tapılmadı."
        except (SafeHTTPError, OSError) as exc:
            return f"Axtarış sorğusu rədd edildi və ya uğursuz oldu: {exc}"

    def web_fetch(self, raw_input: str) -> str:
        try:
            url = self.clean_target_url(raw_input)
            response = safe_http_get(url, max_bytes=1_000_000)
            if response.status_code != 200:
                return f"Sayta qoşulmaq mümkün olmadı. Status kodu: {response.status_code}"
            soup = BeautifulSoup(response.text, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header", "form", "svg"]):
                tag.extract()
            main_content = soup.find("main") or soup.find("body")
            text = main_content.get_text(separator=" ", strip=True) if main_content else soup.get_text(separator=" ", strip=True)
            clean_text = " ".join(text.split())
            return f"### '{response.url}' səhifəsinin məzmunu:\n\n{clean_text[:1500]}{'...' if len(clean_text) > 1500 else ''}"
        except (SafeHTTPError, ValueError, OSError) as exc:
            return f"Sayt sorğusu təhlükəsizlik səbəbi ilə rədd edildi və ya uğursuz oldu: {exc}"

    def domain_osint(self, domain: str) -> str:
        try:
            raw = domain.strip()
            url = raw if raw.lower().startswith(("http://", "https://")) else "https://" + raw
            response = safe_http_get(url, max_bytes=250_000)
            return "\n".join([
                f"### Domen OSINT analizi ({response.url}):",
                f"• İctimai IP: {response.peer_ip}",
                f"• Web Server: {response.headers.get('Server', 'Gizlədilib/Bilinmir')}",
                f"• Content Type: {response.headers.get('Content-Type', 'Bilinmir')}",
                f"• HTTP cavab kodu: {response.status_code}",
            ])
        except (SafeHTTPError, ValueError, OSError) as exc:
            return f"OSINT sorğusu təhlükəsizlik səbəbi ilə rədd edildi və ya uğursuz oldu: {exc}"
