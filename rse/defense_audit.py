from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from itertools import islice
from typing import Iterable

from rse.defense import (
    DecisionMode,
    Evidence,
    PermittedAction,
    PolicyDecision,
    SecurityEvent,
    _aware,
    _bounded_evidence,
)


AUDIT_SCHEMA_VERSION = "1.0"
GENESIS_HASH = "0" * 64
_MAX_CHAIN_RECORDS = 10_000
_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class AuditEnvelope:
    """Hash-chained, redacted decision record; not a signature or remote anchor."""

    sequence: int
    previous_hash: str
    event: SecurityEvent
    evidence: tuple[Evidence, ...]
    decision: PolicyDecision
    record_hash: str
    schema_version: str = AUDIT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if isinstance(self.sequence, bool) or not isinstance(self.sequence, int) or self.sequence < 1:
            raise ValueError("sequence must be a positive integer")
        if not isinstance(self.previous_hash, str) or not _HASH_PATTERN.fullmatch(self.previous_hash):
            raise ValueError("previous_hash must be a lowercase SHA-256 hex digest")
        if not isinstance(self.record_hash, str) or not _HASH_PATTERN.fullmatch(self.record_hash):
            raise ValueError("record_hash must be a lowercase SHA-256 hex digest")
        if self.schema_version != AUDIT_SCHEMA_VERSION:
            raise ValueError("unsupported audit schema version")
        if not isinstance(self.event, SecurityEvent) or not isinstance(self.decision, PolicyDecision):
            raise ValueError("audit envelope requires a SecurityEvent and PolicyDecision")
        _aware(self.event.received_at, "event.received_at")
        normalized = tuple(islice(self.evidence, 501))
        if len(normalized) > 500:
            raise ValueError("audit envelope exceeds 500 evidence items")
        if any(not isinstance(item, Evidence) for item in normalized):
            raise ValueError("audit evidence must contain only Evidence values")
        if len({item.evidence_id for item in normalized}) != len(normalized):
            raise ValueError("audit envelope contains duplicate evidence IDs")
        if any(item.event_id != self.event.event_id for item in normalized):
            raise ValueError("audit evidence must reference the envelope event")
        if self.decision.event_id != self.event.event_id:
            raise ValueError("audit decision must reference the envelope event")
        if self.decision.mode != DecisionMode.OBSERVE_ONLY or self.decision.action != PermittedAction.NONE:
            raise ValueError("audit envelope accepts observe-only decisions only")
        expected_ids = tuple(sorted(item.evidence_id for item in normalized))
        if self.decision.evidence_ids != expected_ids:
            raise ValueError("decision evidence IDs do not match audit evidence")
        expected_review = bool(expected_ids)
        expected_reasons = (
            ("EVIDENCE_REQUIRES_HUMAN_REVIEW",)
            if expected_review
            else ("NO_EVIDENCE",)
        )
        if self.decision.requires_human_review != expected_review or self.decision.reason_codes != expected_reasons:
            raise ValueError("decision review state does not match audit evidence")
        object.__setattr__(self, "evidence", tuple(sorted(normalized, key=lambda item: item.evidence_id)))

    @classmethod
    def create(
        cls,
        sequence: int,
        previous_hash: str,
        event: SecurityEvent,
        evidence: Iterable[Evidence],
        decision: PolicyDecision,
    ) -> "AuditEnvelope":
        if not isinstance(event, SecurityEvent):
            raise ValueError("event must be a SecurityEvent")
        if not isinstance(decision, PolicyDecision):
            raise ValueError("decision must be a PolicyDecision")
        items = _bounded_evidence(evidence, {event.event_id})
        provisional = cls(
            sequence=sequence,
            previous_hash=previous_hash,
            event=event,
            evidence=items,
            decision=decision,
            record_hash=GENESIS_HASH,
        )
        return replace(provisional, record_hash=provisional.calculate_record_hash())

    def _payload(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "sequence": self.sequence,
            "previous_hash": self.previous_hash,
            "event": self.event.to_dict(),
            "evidence": [item.to_dict() for item in self.evidence],
            "decision": self.decision.to_dict(),
        }

    def calculate_record_hash(self) -> str:
        canonical = json.dumps(
            self._payload(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    def to_dict(self) -> dict[str, object]:
        return {**self._payload(), "record_hash": self.record_hash}


def verify_audit_chain(
    records: Iterable[AuditEnvelope], expected_last_hash: str | None = None
) -> bool:
    """Verify sequence, linkage, and content hashes; optionally compare a trusted anchor."""
    if expected_last_hash is not None and (not isinstance(expected_last_hash, str) or not _HASH_PATTERN.fullmatch(expected_last_hash)):
        return False
    items = tuple(islice(records, _MAX_CHAIN_RECORDS + 1))
    if len(items) > _MAX_CHAIN_RECORDS:
        return False

    previous_hash = GENESIS_HASH
    for expected_sequence, record in enumerate(items, start=1):
        if not isinstance(record, AuditEnvelope):
            return False
        if record.sequence != expected_sequence or record.previous_hash != previous_hash:
            return False
        if record.record_hash != record.calculate_record_hash():
            return False
        previous_hash = record.record_hash

    return expected_last_hash is None or previous_hash == expected_last_hash
