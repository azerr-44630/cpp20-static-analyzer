from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from itertools import islice
from typing import Any, Iterable

from rse.audit import redact


_SCHEMA_VERSION = "1.0"
_POLICY_VERSION = "1.0"
_MAX_BATCH_EVENTS = 500
_MAX_BATCH_BYTES = 256 * 1024
_MAX_EVIDENCE_ITEMS = 500
_MAX_EVIDENCE_BYTES = 256 * 1024
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")


def _identifier(value: str, field: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{field} must be a bounded opaque identifier")
    return value


def _text(value: str, field: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} must be non-empty and at most {limit} characters")
    return value.strip()


def _aware(value: datetime, field: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")


class DecisionMode(StrEnum):
    OBSERVE_ONLY = "observe_only"


class PermittedAction(StrEnum):
    NONE = "none"


def _bounded_evidence(
    evidence: Iterable[Evidence], allowed_event_ids: set[str]
) -> tuple[Evidence, ...]:
    items = tuple(islice(evidence, _MAX_EVIDENCE_ITEMS + 1))
    if len(items) > _MAX_EVIDENCE_ITEMS:
        raise ValueError(f"evidence exceeds {_MAX_EVIDENCE_ITEMS} items")
    if any(not isinstance(item, Evidence) for item in items):
        raise ValueError("evidence collection may contain only Evidence values")
    if any(item.event_id not in allowed_event_ids for item in items):
        raise ValueError("evidence references an event outside the evaluation scope")
    payload = json.dumps(
        [item.to_dict() for item in items],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if len(payload) > _MAX_EVIDENCE_BYTES:
        raise ValueError(f"evidence exceeds {_MAX_EVIDENCE_BYTES} serialized bytes")
    return items


@dataclass(frozen=True, slots=True)
class SecurityEvent:
    """Minimal normalized event. Identifiers must be opaque/pseudonymous."""

    event_id: str
    observed_at: datetime
    received_at: datetime
    source: str
    tenant_ref: str
    asset_ref: str
    action: str
    outcome: str
    route_template: str | None = None
    schema_version: str = _SCHEMA_VERSION

    def __post_init__(self) -> None:
        _identifier(self.event_id, "event_id")
        _identifier(self.source, "source")
        _identifier(self.tenant_ref, "tenant_ref")
        _identifier(self.asset_ref, "asset_ref")
        _text(self.action, "action", 128)
        _text(self.outcome, "outcome", 64)
        if self.schema_version != _SCHEMA_VERSION:
            raise ValueError("unsupported event schema version")
        _aware(self.observed_at, "observed_at")
        _aware(self.received_at, "received_at")
        if self.route_template is not None:
            _text(self.route_template, "route_template", 256)

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "schema_version": self.schema_version,
            "event_id": self.event_id,
            "observed_at": self.observed_at.isoformat(),
            "received_at": self.received_at.isoformat(),
            "source": self.source,
            "tenant_ref": self.tenant_ref,
            "asset_ref": self.asset_ref,
            "action": self.action,
            "outcome": self.outcome,
            "route_template": self.route_template,
        }
        return redact(payload)


@dataclass(frozen=True, slots=True)
class EventBatch:
    """Bounded replayable batch; duplicate IDs are rejected within this batch."""

    batch_id: str
    created_at: datetime
    events: tuple[SecurityEvent, ...]
    schema_version: str = _SCHEMA_VERSION

    def __post_init__(self) -> None:
        _identifier(self.batch_id, "batch_id")
        _aware(self.created_at, "created_at")
        if self.schema_version != _SCHEMA_VERSION:
            raise ValueError("unsupported event batch schema version")
        normalized = tuple(islice(self.events, _MAX_BATCH_EVENTS + 1))
        if len(normalized) > _MAX_BATCH_EVENTS:
            raise ValueError(f"event batch exceeds {_MAX_BATCH_EVENTS} events")
        if not normalized:
            raise ValueError("event batch must not be empty")
        if any(not isinstance(item, SecurityEvent) for item in normalized):
            raise ValueError("event batch may contain only SecurityEvent values")
        event_ids = [item.event_id for item in normalized]
        if len(event_ids) != len(set(event_ids)):
            raise ValueError("duplicate event_id values are not allowed in a batch")
        object.__setattr__(self, "events", normalized)
        if len(self.to_json().encode("utf-8")) > _MAX_BATCH_BYTES:
            raise ValueError(f"event batch exceeds {_MAX_BATCH_BYTES} serialized bytes")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "batch_id": self.batch_id,
            "created_at": self.created_at.isoformat(),
            "events": [item.to_dict() for item in self.events],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True, slots=True)
class Evidence:
    """A bounded, attributable observation; not a verdict or instruction."""

    evidence_id: str
    event_id: str
    kind: str
    source: str
    summary: str
    observed_at: datetime

    def __post_init__(self) -> None:
        _identifier(self.evidence_id, "evidence_id")
        _identifier(self.event_id, "event_id")
        _identifier(self.source, "source")
        _text(self.kind, "kind", 64)
        _text(self.summary, "summary", 500)
        _aware(self.observed_at, "observed_at")

    def to_dict(self) -> dict[str, Any]:
        return redact({
            "evidence_id": self.evidence_id,
            "event_id": self.event_id,
            "kind": self.kind,
            "source": self.source,
            "summary": self.summary,
            "observed_at": self.observed_at.isoformat(),
        })


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    schema_version: str
    policy_version: str
    decision_id: str
    event_id: str
    decided_at: datetime
    mode: DecisionMode
    action: PermittedAction
    requires_human_review: bool
    evidence_ids: tuple[str, ...]
    reason_codes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "policy_version": self.policy_version,
            "decision_id": self.decision_id,
            "event_id": self.event_id,
            "decided_at": self.decided_at.isoformat(),
            "mode": self.mode.value,
            "action": self.action.value,
            "requires_human_review": self.requires_human_review,
            "evidence_ids": list(self.evidence_ids),
            "reason_codes": list(self.reason_codes),
        }


class ObserveOnlyPolicy:
    """Deterministic safety gate. This version can never authorize a response."""

    def evaluate_batch(
        self, batch: EventBatch, evidence: Iterable[Evidence] = ()
    ) -> tuple[PolicyDecision, ...]:
        if not isinstance(batch, EventBatch):
            raise ValueError("batch must be an EventBatch")
        event_ids = {item.event_id for item in batch.events}
        items = _bounded_evidence(evidence, event_ids)
        evidence_ids = [item.evidence_id for item in items]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("duplicate evidence_id values are not allowed in a batch")
        grouped: dict[str, list[Evidence]] = {event_id: [] for event_id in event_ids}
        for item in items:
            grouped[item.event_id].append(item)
        return tuple(self.evaluate(event, grouped[event.event_id]) for event in batch.events)

    def evaluate(
        self, event: SecurityEvent, evidence: Iterable[Evidence] = ()
    ) -> PolicyDecision:
        if not isinstance(event, SecurityEvent):
            raise ValueError("event must be a SecurityEvent")
        items = _bounded_evidence(evidence, {event.event_id})
        ids = [item.evidence_id for item in items]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate evidence_id values are not allowed")
        if any(item.event_id != event.event_id for item in items):
            raise ValueError("evidence must reference the evaluated event")

        ordered_ids = tuple(sorted(ids))
        reasons = (
            ("NO_EVIDENCE",)
            if not items
            else ("EVIDENCE_REQUIRES_HUMAN_REVIEW",)
        )
        identity = json.dumps(
            {
                "schema_version": _SCHEMA_VERSION,
                "policy_version": _POLICY_VERSION,
                "event_id": event.event_id,
                "evidence_ids": ordered_ids,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        decision_id = "rse-dec-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
        return PolicyDecision(
            schema_version=_SCHEMA_VERSION,
            policy_version=_POLICY_VERSION,
            decision_id=decision_id,
            event_id=event.event_id,
            decided_at=event.received_at,
            mode=DecisionMode.OBSERVE_ONLY,
            action=PermittedAction.NONE,
            requires_human_review=bool(items),
            evidence_ids=ordered_ids,
            reason_codes=reasons,
        )
