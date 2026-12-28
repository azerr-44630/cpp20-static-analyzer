from __future__ import annotations

import argparse
import json
from pathlib import Path

from .audit import AuditLogger
from .scanner import scan_repository


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Rahat Security Engine repository scan")
    parser.add_argument("repository", type=Path, help="explicit local repository directory to inspect")
    parser.add_argument("--json", action="store_true", help="emit findings as JSON")
    parser.add_argument("--audit-log", type=Path, help="optional local JSONL audit log path")
    args = parser.parse_args(argv)

    try:
        findings = scan_repository(args.repository)
    except (OSError, ValueError) as exc:
        parser.error(f"cannot scan repository: {exc}")
    if args.audit_log:
        AuditLogger(args.audit_log).log(
            "repository_scan_completed",
            root=str(args.repository.resolve()),
            findings=len(findings),
        )
    payload = [finding.to_dict() for finding in findings]
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"RSE findings: {len(findings)}")
        for finding in findings:
            print(f"[{finding.severity.value}] {finding.id} {finding.location} — {finding.title}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
