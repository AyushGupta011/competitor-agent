from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from signal_stack.domain.value_objects import (
    ActionStatus,
    FactType,
    ImpactType,
    JobRunStatus,
    JobType,
    PriorityBreakdown,
    SignalScores,
    SourceCategory,
    SourceHealthStatus,
    SourceStatus,
    UrgencyLevel,
)


@dataclass
class Company:
    id: UUID
    name: str
    website_url: str
    summary: str = ""
    industry: str = ""
    context_version: int = 1
    settings: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class ProfileFact:
    id: UUID
    company_id: UUID
    key: str
    fact_text: str
    fact_type: FactType
    source_url: str | None = None
    evidence_snippet: str | None = None
    editable: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class InterviewTurn:
    id: UUID
    company_id: UUID
    turn_number: int
    question: str
    answer: str | None = None
    skipped: bool = False
    follow_up_of: UUID | None = None
    rationale: str = ""
    editable: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class Source:
    id: UUID
    company_id: UUID
    category: SourceCategory
    url: str
    title: str
    reason_for_inclusion: str
    specificity_note: str
    recency_note: str
    credibility_note: str
    status: SourceStatus = SourceStatus.CANDIDATE
    approved: bool = False
    health_status: SourceHealthStatus = SourceHealthStatus.UNKNOWN
    limitation_note: str | None = None
    relevance_score: float = 0.0
    last_checked_at: datetime | None = None
    last_changed_at: datetime | None = None
    consecutive_failures: int = 0
    metadata_json: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class Snapshot:
    id: UUID
    source_id: UUID
    company_id: UUID
    canonical_url: str
    content_hash: str
    fetched_at: datetime
    published_at: datetime | None
    text: str
    raw_title: str = ""
    embedding: list[float] | None = None


@dataclass
class Signal:
    id: UUID
    company_id: UUID
    source_id: UUID | None
    snapshot_id: UUID | None
    what_happened: str
    published_at_text: str
    discovered_at: datetime
    source_url: str
    source_name: str
    evidence_snippet: str
    interpretation: str
    category: SourceCategory
    impact_type: ImpactType
    urgency: UrgencyLevel
    affected_business_area: str
    verified: bool
    scores: SignalScores
    priority_score: float
    score_breakdown: PriorityBreakdown
    suggested_action: str
    llm_provider: str
    llm_model: str
    dedup_fingerprint: str = ""
    embedding: list[float] | None = None


@dataclass
class Brief:
    id: UUID
    company_id: UUID
    title: str
    period_start: datetime
    period_end: datetime
    executive_summary: list[dict[str, Any]]
    sections: dict[str, Any]
    source_appendix: list[dict[str, Any]]
    llm_provider: str
    llm_model: str
    created_at: datetime | None = None


@dataclass
class BriefItem:
    id: UUID
    brief_id: UUID
    signal_id: UUID | None
    section: str
    claim_text: str
    evidence_snippet: str
    source_url: str
    sort_order: int = 0


@dataclass
class ActionItem:
    id: UUID
    company_id: UUID
    brief_id: UUID | None
    signal_id: UUID | None
    title: str
    reason: str
    owner: str
    status: ActionStatus = ActionStatus.OPEN
    due_date: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class JobSchedule:
    id: UUID
    company_id: UUID
    job_type: JobType
    cron_expression: str
    timezone: str = "UTC"
    enabled: bool = True
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    created_at: datetime | None = None


@dataclass
class JobRun:
    id: UUID
    company_id: UUID | None
    job_type: JobType
    status: JobRunStatus
    triggered_by: str
    started_at: datetime
    finished_at: datetime | None = None
    error_message: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class AuditReport:
    id: UUID
    company_id: UUID
    dead_urls: list[dict[str, Any]] = field(default_factory=list)
    duplicate_sources: list[dict[str, Any]] = field(default_factory=list)
    declining_sources: list[dict[str, Any]] = field(default_factory=list)
    recommended_additions: list[dict[str, Any]] = field(default_factory=list)
    recommended_removals: list[dict[str, Any]] = field(default_factory=list)
    summary: str = ""
    created_at: datetime | None = None
