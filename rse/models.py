from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any


class Severity(StrEnum):
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"
    INFO = "Informational"


class FindingStatus(StrEnum):
    NEW = "New"
    CONFIRMED = "Confirmed"
    FALSE_POSITIVE = "False Positive"
    ACCEPTED_RISK = "Accepted Risk"
    RESOLVED = "Resolved"


@dataclass(frozen=True, slots=True)
class Finding:
    id: str
    title: str
    severity: Severity
    confidence: float
    category: str
    location: str
    evidence: str
    impact: str
    preconditions: str
    recommendation: str
    validation: str
    status: FindingStatus = FindingStatus.NEW

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.title.strip():
            raise ValueError("finding id and title are required")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["severity"] = self.severity.value
        result["status"] = self.status.value
        return result
