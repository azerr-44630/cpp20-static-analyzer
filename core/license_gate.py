"""Local license acknowledgement gate with symlink-safe marker handling."""
from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ACCEPT_FILE = PROJECT_ROOT / ".license_accepted"
LICENSE_FILE = PROJECT_ROOT / "LICENSE_AGREEMENT.txt"
ACCEPTANCE_MARKER = "accepted:v1"


def _has_valid_acceptance():
    if ACCEPT_FILE.is_symlink():
        raise PermissionError("License acceptance marker must not be a symlink")
    if not ACCEPT_FILE.exists():
        return False
    metadata = ACCEPT_FILE.stat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 64:
        return False
    return ACCEPT_FILE.read_text(encoding="utf-8").strip() == ACCEPTANCE_MARKER


def ensure_accepted():
    if _has_valid_acceptance():
        return True
    if LICENSE_FILE.is_symlink() or not LICENSE_FILE.is_file():
        raise PermissionError("License agreement file is missing or unsafe")
    print(LICENSE_FILE.read_text(encoding="utf-8"))
    answer = input("\nŞərtləri qəbul edirsinizmi? (bəli/xeyr): ").strip().lower()

    if answer not in {"bəli", "beli", "yes", "y"}:
        raise SystemExit("Şərtlər qəbul edilmədi. Proqram bağlanır.")

    if ACCEPT_FILE.is_symlink():
        raise PermissionError("License acceptance marker must not be a symlink")
    fd, temp_name = tempfile.mkstemp(prefix=".license_accepted.", dir=PROJECT_ROOT)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(ACCEPTANCE_MARKER + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, ACCEPT_FILE)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
    return True
