"""Reasoning router with explicit consent for external information requests."""
import re

from core.skill_loader import load_skills
from brain.tool_manager import ToolManager


class ReasoningEngine:
    EXPLICIT_SEARCH_PHRASES = (
        "internetdə axtar", "internetde axtar", "web search",
        "search the web", "internetdə tap", "internetde tap",
        "axtarış et", "axtaris et",
    )

    def __init__(self, knowledge_engine):
        self.ke = knowledge_engine
        self.skills = load_skills()
        self._url_tool = ToolManager()
        self.last_skill_used = None

    def _process_single(self, prompt: str, intent_data: dict):
        steps = [{"type": "THOUGHT", "text": "Tapşırıq daxil oldu; xarici sorğu yalnız açıq istək olduqda göndəriləcək."}]
        output_payload = ""
        prompt_lower = prompt.lower()

        if "github.com/" in prompt_lower and prompt_lower.count("/") >= 2:
            repo_match = re.search(r"github\.com/([a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+)", prompt)
            if repo_match:
                repo_path = repo_match.group(1)
                output_payload = self._run_skill("repo_inspect", repo_path=repo_path)
                steps.append({"type": "OBSERVATION", "text": "İstifadəçinin göstərdiyi açıq GitHub reposu oxundu."})

        elif "github.com/" in prompt_lower or ("github" in prompt_lower and "/" in prompt):
            user_match = re.search(r"github\.com/([a-zA-Z0-9-]+)", prompt)
            username = user_match.group(1) if user_match else prompt
            output_payload = self._run_skill("github_osint", username=username)
            steps.append({"type": "OBSERVATION", "text": "İstifadəçinin istədiyi GitHub profil məlumatı alındı."})

        elif any(term in prompt_lower for term in ("sistem", "termux", "specs", "donanım", "sistem bilgisi")):
            output_payload = self._run_skill("system_info")
            steps.append({"type": "OBSERVATION", "text": "Yalnız lokal sistem məlumatı alındı."})

        elif re.search(r"(https?://[^\s\]\)]+|[a-zA-Z0-9-]+\.[a-zA-Z]{2,}(?:/[^\s\]\)]*)?)", prompt) and (
            "/" in prompt or "http" in prompt_lower or "oxu" in prompt_lower
        ):
            match = re.search(r"(https?://[^\s\]\)]+|[a-zA-Z0-9-]+\.[a-zA-Z]{2,}(?:/[^\s\]\)]*)?)", prompt)
            url = self._url_tool.clean_target_url(match.group(0))
            output_payload = self._run_skill("web_fetch", url=url)
            steps.append({"type": "OBSERVATION", "text": "İstifadəçinin verdiyi URL məhdud, public-only fetch qaydaları ilə oxundu."})

        elif any(term in prompt_lower for term in ("c++", "cpp", "c20")) and any(
            term in prompt_lower for term in ("skan", "scan", "yoxla", "audit", "analiz")
        ):
            output_payload = self._run_skill("cpp_scan", directory=".")
            steps.append({"type": "OBSERVATION", "text": "Cari açıq iş qovluğu read-only skan edildi."})

        elif any(term in prompt_lower for term in ("osint", "ip", "server", "header", "domen təhlil", "skan", "scan", "yoxla", "test et", "audit")):
            domains = re.findall(r"(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}", prompt)
            if domains:
                output_payload = self._run_skill("domain_osint", domain=domains[0])
                steps.append({"type": "OBSERVATION", "text": "İstifadəçinin göstərdiyi domen üzrə public OSINT sorğusu işlənildi."})
            else:
                output_payload = "OSINT sorğusu üçün konkret domen göstərilməyib; xarici sorğu göndərilmədi."
                steps.append({"type": "THOUGHT", "text": "Domen göstərilmədiyi üçün xarici sorğu dayandırıldı."})

        elif any(phrase in prompt_lower for phrase in self.EXPLICIT_SEARCH_PHRASES):
            query = prompt
            for phrase in self.EXPLICIT_SEARCH_PHRASES:
                query = re.sub(re.escape(phrase), "", query, flags=re.IGNORECASE).strip(" :,-")
            output_payload = self._run_skill("web_search", query=query or prompt)
            steps.append({"type": "OBSERVATION", "text": "İstifadəçinin açıq web axtarışı istəyi icra edildi."})

        else:
            facts = self.ke.search_facts(prompt) if hasattr(self.ke, "search_facts") else []
            if facts:
                output_payload = "\n".join(
                    f"[{category}] {topic}: {content}" for category, topic, content in facts[:5]
                )
                steps.append({"type": "OBSERVATION", "text": "Yalnız yoxlanmış lokal biliklərdən istifadə edildi."})
            else:
                output_payload = (
                    "Xarici axtarış aparılmadı və sorğu heç bir xarici xidmətə göndərilmədi. "
                    "İnternet axtarışı istənilirsə, bunu açıq şəkildə qeyd edin."
                )
                steps.append({"type": "THOUGHT", "text": "Məxfilik üçün avtomatik internet axtarışı atlandı."})

        steps.append({"type": "THOUGHT", "text": "Tapşırıq emalı tamamlandı."})
        return steps, output_payload

    def _run_skill(self, name, **kwargs):
        self.last_skill_used = name
        skill = self.skills[name]
        if getattr(skill, "risk", "low") in {"medium", "high"}:
            answer = input(f"'{name}' ({skill.risk}) alətini işə salmağa icazə verirsiniz? (bəli/xeyr): ").strip().lower()
            if answer not in {"bəli", "beli", "yes", "y"}:
                return "İstifadəçi tərəfindən ləğv edildi."
        return skill.run(**kwargs)

    def generate_thought_trace(self, prompt: str, intent_data: dict, max_steps: int = 5):
        parts = re.split(r"\bsonra\b|\bve sonra\b|;", prompt, flags=re.IGNORECASE)
        parts = [part.strip() for part in parts if part.strip()]
        if not parts:
            return [], "Boş sorğu."
        parts = parts[:max(1, min(max_steps, 5))]
        all_steps = []
        outputs = []
        if len(parts) > 1:
            all_steps.append({"type": "THOUGHT", "text": f"Tapşırıq {len(parts)} addıma bölündü."})
        for index, part in enumerate(parts, 1):
            sub_steps, output = self._process_single(part, intent_data)
            if len(parts) > 1:
                all_steps.append({"type": "THOUGHT", "text": f"[{index}/{len(parts)}] addım emal olunur."})
            all_steps.extend(sub_steps)
            outputs.append(output)
        return all_steps, "\n\n".join(outputs)
