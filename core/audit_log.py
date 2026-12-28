"""Append-only local audit logging with symlink checks and secret redaction."""
from __future__ import annotations

import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = PROJECT_ROOT / "logs"
LOG_PATH = LOG_DIR / "audit.log"

_SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+"),
    re.compile(r"(?i)((?:password|passwd|secret|api[_-]?key|token)\s*[:=]\s*)[^\s,;]+"),
)


def _redact(value, limit=1000):
    text = str(value)[:limit]
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(r"\1[REDACTED]", text)
    return text


def log_action(skill_name, target, status, detail=""):
    if LOG_DIR.is_symlink():
        raise OSError("Audit log directory must not be a symlink")
    LOG_DIR.mkdir(mode=0o700, exist_ok=True)
    if LOG_PATH.is_symlink():
        raise OSError("Audit log file must not be a symlink")
    entry = {
        "time": datetime.now(timezone.utc).isoformat(),
        "skill": _redact(skill_name, 120),
        "target": _redact(target, 500),
        "status": _redact(status, 80),
        "detail": _redact(detail, 1000),
    }
    payload = (json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(LOG_PATH, flags, 0o600)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise OSError("Audit log target is not a regular file")
        remaining = memoryview(payload)
        while remaining:
            written = os.write(descriptor, remaining)
            if written <= 0:
                raise OSError("Audit log write did not make progress")
            remaining = remaining[written:]
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
