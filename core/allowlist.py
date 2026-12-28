"""Strict host allowlist checks for explicitly authorized targets."""
from __future__ import annotations

import ipaddress
from pathlib import Path
from urllib.parse import urlsplit


def _normalize_host(value: str) -> tuple[str, bool]:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Target must be a non-empty hostname or URL")
    raw = value.strip()
    parsed = urlsplit(raw if "://" in raw else "//" + raw)
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Credentials in target URLs are not allowed")
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError("Target port is invalid")
    host = parsed.hostname
    if not host or any(ch.isspace() for ch in host) or "%" in host:
        raise ValueError("Target hostname is invalid")
    try:
        normalized = host.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise ValueError("Target hostname is invalid") from exc
    try:
        ipaddress.ip_address(normalized)
        is_ip = True
    except ValueError:
        is_ip = False
        if len(normalized) > 253 or any(
            not label or len(label) > 63 or label.startswith("-") or label.endswith("-")
            for label in normalized.split(".")
        ):
            raise ValueError("Target hostname is invalid")
    return normalized, is_ip


def load_allowlist(path="targets.txt"):
    allowlist_path = Path(path)
    if allowlist_path.is_symlink():
        raise ValueError("Allowlist file must not be a symlink")
    if not allowlist_path.is_file():
        raise FileNotFoundError(f"Allowlist file not found: {allowlist_path}")
    targets = set()
    with allowlist_path.open(encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, 1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                host, _ = _normalize_host(line)
            except ValueError as exc:
                raise ValueError(f"Invalid allowlist entry on line {line_number}: {exc}") from exc
            targets.add(host)
    return targets


def is_allowed(target, allowlist):
    try:
        host, is_ip = _normalize_host(target)
        normalized_allowlist = {_normalize_host(item)[0] for item in allowlist}
    except (TypeError, ValueError):
        return False
    if host in normalized_allowlist:
        return True
    if is_ip:
        return False
    return any(host.endswith("." + allowed) for allowed in normalized_allowlist)


def check_or_block(target, allowlist_path="targets.txt"):
    allowlist = load_allowlist(allowlist_path)
    if not allowlist:
        raise PermissionError("Allowlist is empty; no target is authorized")
    if not is_allowed(target, allowlist):
        raise PermissionError(f"Target is not allowlisted: {target!r}")
    return True
