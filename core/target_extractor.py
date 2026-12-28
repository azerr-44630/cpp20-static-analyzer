"""Conservative extraction of syntactically valid IPv4/domain targets."""
from __future__ import annotations

import ipaddress
import re

IP_RE = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
DOMAIN_RE = re.compile(
    r"(?<![A-Za-z0-9.-])"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z]{2,63}"
    r"(?![A-Za-z0-9.-])"
)


def _valid_domain(candidate: str):
    try:
        normalized = candidate.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    labels = normalized.split(".")
    if len(labels) < 2 or len(normalized) > 253:
        return None
    for label in labels:
        if (
            not label or len(label) > 63
            or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        ):
            return None
    if not re.fullmatch(r"[a-z]{2,63}", labels[-1]):
        return None
    return normalized


def extract_target(text):
    if not isinstance(text, str) or len(text) > 100_000:
        return None
    for match in IP_RE.finditer(text):
        try:
            return str(ipaddress.IPv4Address(match.group()))
        except ipaddress.AddressValueError:
            continue
    for match in DOMAIN_RE.finditer(text):
        valid = _valid_domain(match.group())
        if valid:
            return valid
    return None
