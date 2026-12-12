from __future__ import annotations

import re
from pathlib import Path

from .models import Finding, Severity
from .permissions import ReadOnlyScope

RULES = (
    ("RSE-PY-001", re.compile(r"\bverify\s*=\s*False\b"), Severity.HIGH,
     "TLS certificate verification is disabled", "configuration", 0.94,
     "TLS peers may not be authenticated, enabling interception.",
     "The affected request path is executed in a real environment.",
     "Keep certificate verification enabled; configure a trusted CA when needed.",
     "Add a test asserting certificate verification remains enabled."),
    ("RSE-PY-002", re.compile(r"\bshell\s*=\s*True\b"), Severity.MEDIUM,
     "Subprocess uses a shell", "command-execution", 0.88,
     "Untrusted command arguments may become shell syntax.",
     "Attacker-controlled data reaches the subprocess command.",
     "Prefer argument arrays with shell=False and validate each argument.",
     "Test with metacharacters and verify they remain a single argument."),
    ("RSE-PY-003", re.compile(r"(?i)\b(password|secret|api_key|token)\s*=\s*['\"]([^'\"]{6,})['\"]"), Severity.HIGH,
     "Possible hard-coded credential", "secret-management", 0.72,
     "A committed credential may be exposed to repository readers and history.",
     "The string is a live credential rather than a placeholder or test fixture.",
     "Move secrets to a secret manager or environment configuration; rotate exposed credentials.",
     "Verify the value is not a placeholder and check repository history safely."),
    ("RSE-PY-004", re.compile(r"(?i)f['\"][^'\"]*\b(?:select|insert|update|delete)\b[^'\"]*\{[^}]+\}"), Severity.MEDIUM,
     "Possible SQL built with string interpolation", "injection", 0.78,
     "Interpolated values may alter SQL structure.",
     "Interpolated content includes untrusted input and is executed as SQL.",
     "Use bound parameters or ORM expressions; never interpolate untrusted values into SQL.",
     "Add tests with SQL metacharacters and inspect the executed parameterized query."),
)


def scan_file(scope: ReadOnlyScope, path: Path) -> list[Finding]:
    safe_path = scope.authorize(path)
    if safe_path.suffix.lower() not in {".py", ".pyi"}:
        return []
    try:
        source = safe_path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    findings: list[Finding] = []
    relative = safe_path.relative_to(scope.root).as_posix()
    for line_number, line in enumerate(source.splitlines(), start=1):
        for rule in RULES:
            rule_id, pattern, severity, title, category, confidence, impact, preconditions, recommendation, validation = rule
            match = pattern.search(line)
            if match:
                if rule_id == "RSE-PY-003":
                    value = match.group(2).strip().lower()
                    placeholders = {"sensitive", "redacted", "placeholder", "changeme", "example", "dummy", "none"}
                    if value in placeholders or value.startswith(("test_", "example_", "your_")):
                        continue
                # Evidence is intentionally limited to the matching source line.
                findings.append(Finding(
                    id=rule_id,
                    title=title,
                    severity=severity,
                    confidence=confidence,
                    category=category,
                    location=f"{relative}:{line_number}",
                    evidence=match.group(0)[:240],
                    impact=impact,
                    preconditions=preconditions,
                    recommendation=recommendation,
                    validation=validation,
                ))
    return findings


def scan_repository(root: Path) -> list[Finding]:
    scope = ReadOnlyScope(root)
    findings: list[Finding] = []
    for path in scope.iter_files():
        findings.extend(scan_file(scope, path))
    return sorted(findings, key=lambda finding: (finding.location, finding.id))
