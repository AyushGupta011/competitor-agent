from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class FactType(StrEnum):
    VERIFIED = "verified"
    ASSUMPTION = "assumption"


class SourceCategory(StrEnum):
    CUSTOMERS = "customers"
    COMPETITORS = "competitors"
    MARKET = "market"
    INTERNAL = "internal"


class SourceStatus(StrEnum):
    CANDIDATE = "candidate"
    APPROVED = "approved"
    REJECTED = "rejected"
    FLAGGED_LOW_RELEVANCE = "flagged_low_relevance"
    DISABLED = "disabled"


class SourceHealthStatus(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    DEAD = "dead"
    BLOCKED_ROBOTS = "blocked_robots"
    BLOCKED_LEGAL_OR_PAYWALL = "blocked_legal_or_paywall"
    UNKNOWN = "unknown"


class ImpactType(StrEnum):
    OPPORTUNITY = "opportunity"
    THREAT = "threat"
    NEUTRAL = "neutral"


class UrgencyLevel(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ActionStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    DISMISSED = "dismissed"


class JobType(StrEnum):
    WEEKLY_BRIEF = "weekly_brief"
    MONTHLY_AUDIT = "monthly_audit"
    MONITOR_SOURCES = "monitor_sources"


class JobRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class LLMTask(StrEnum):
    EXTRACT = "extract"
    ANALYZE = "analyze"
    BRIEF = "brief"


@dataclass(frozen=True)
class SignalScores:
    """Three strictly separated confidence/relevance dimensions."""

    source_reliability: float
    evidence_strength: float
    strategic_relevance: float

    def __post_init__(self) -> None:
        for name, val in (
            ("source_reliability", self.source_reliability),
            ("evidence_strength", self.evidence_strength),
            ("strategic_relevance", self.strategic_relevance),
        ):
            if not 0.0 <= val <= 1.0:
                raise ValueError(f"{name} must be between 0.0 and 1.0, got {val}")


@dataclass(frozen=True)
class PriorityBreakdown:
    """Transparent breakdown explaining why a signal ranked high or low."""

    relevance_component: float
    impact_component: float
    urgency_component: float
    credibility_component: float
    recency_component: float
    novelty_component: float
    weights: dict[str, float] = field(default_factory=dict)
    explanation: str = ""
