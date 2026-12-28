"""Deterministic sandbox triage simulator; it never executes supplied code."""
class SandboxSimulator:
    def __init__(self, cyber_engine, code_engine, mode="STRICT"):
        self.cde = cyber_engine
        self.uce = code_engine
        self.mode = mode
        self.virtual_fs = {
            "sandbox/demo.txt": "Bu virtual sandbox faylıdır.",
            "sandbox/config.json": '{"status": "isolated", "version": "1.0"}',
        }

    def set_mode(self, new_mode: str):
        if new_mode.upper() in {"STRICT", "SIMULATION"}:
            self.mode = new_mode.upper()
            return f"Sandbox rejimi dəyişdirildi: {self.mode}"
        return "Yanlış rejim! Seçimlər: STRICT, SIMULATION"

    def run_full_sandbox_test(self, raw_input: str):
        report = {
            "passed": True,
            "verdict": "NO_KNOWN_PATTERN_MATCH",
            "threat_level": "UNASSESSED",
            "mode": self.mode,
            "simulation_completed": False,
            "logs": [],
            "simulated_output": None,
            "execution_performed": False,
        }

        defense = self.cde.inspect_payload(raw_input)
        if defense.get("status") == "REVIEW_REQUIRED":
            report.update(passed=False, verdict="REVIEW_REQUIRED", threat_level="REVIEW")
            report["logs"].append(f"Heuristic review signal: {defense.get('reason')}")

        code_results = self.uce.analyze_code(raw_input, lang="python")
        violations = [item for item in code_results if item.get("status") == "REVIEW"]
        if violations:
            report.update(passed=False, verdict="REVIEW_REQUIRED", threat_level="REVIEW")
            for item in violations:
                report["logs"].append(f"Code syntax review: {item.get('details')}")

        # These are only textual review indicators, never proof of exploitability.
        for pattern in ("gets(", "strcpy(", "system(", "popen("):
            if pattern in raw_input:
                report.update(passed=False, verdict="REVIEW_REQUIRED", threat_level="REVIEW")
                report["logs"].append(f"Textual indicator '{pattern}' requires parser/context review.")

        if self.mode == "SIMULATION":
            report["logs"].append(
                "SIMULATION MODE: no code or command is executed; only a deterministic virtual response is produced."
            )
            report["simulated_output"] = self._simulate_request(raw_input)
            report["simulation_completed"] = True
            # Simulation never clears a review finding or changes the security verdict.

        return report

    def _simulate_request(self, command: str):
        lowered = command.lower()
        if any(word in lowered for word in ("fayl", " ls", "read")):
            return f"[VIRTUAL FS] Mövcud fayllar: {list(self.virtual_fs.keys())}"
        if any(word in lowered for word in ("rm", "delete", "system")):
            return "[VIRTUAL EXEC] Heç bir real əmr icra edilmədi."
        return "[VIRTUAL EXEC] Sorğu yalnız simulyasiya edildi."
