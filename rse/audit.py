from __future__ import annotations

import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SECRET_PATTERNS = (
    re.compile(r"(?i)(password|passwd|secret|token|api[_-]?key)(\s*[=:]\s*)([^\s,;]+)"),
    re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[A-Za-z0-9._~+/-]+=*"),
)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): (
                "[REDACTED]"
                if re.search(r"(?i)(password|passwd|secret|token|api[_-]?key|authorization)", str(key))
                else redact(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        result = value
        for pattern in _SECRET_PATTERNS:
            result = pattern.sub(
                lambda match: (
                    match.group(1) + match.group(2) + "[REDACTED]"
                    if match.lastindex and match.lastindex >= 3
                    else "[REDACTED]"
                ),
                result,
            )
        return result
    return value


class AuditLogger:
    """Append-only JSONL writer; refuses symlink targets and enforces 0600."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def log(self, event: str, **details: Any) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.is_symlink():
            raise OSError("audit log target must not be a symlink")

        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "details": redact(details),
        }
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
        flags |= getattr(os, "O_CLOEXEC", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(self.path, flags, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError("audit log target must be a regular file")
            # Creation mode does not restrict an already-existing file.
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as stream:
                fd = -1
                stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        finally:
            if fd >= 0:
                os.close(fd)
