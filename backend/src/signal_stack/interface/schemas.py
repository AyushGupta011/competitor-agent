from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class CompanyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    website_url: str = Field(min_length=3, max_length=1024)


class CompanyResponse(BaseModel):
    id: UUID
    name: str
    website_url: str
    summary: str
    industry: str
    context_version: int
    settings: dict[str, Any]
    created_at: datetime | None = None
    updated_at: datetime | None = None


class CompanyCreateResponse(BaseModel):
    company: CompanyResponse
    created: bool


class ProfileFactResponse(BaseModel):
    id: UUID
    company_id: UUID
    key: str
    fact_text: str
    fact_type: Literal["verified", "assumption"]
    source_url: str | None = None
    evidence_snippet: str | None = None
    editable: bool


class CompanyProfileResponse(BaseModel):
    company: CompanyResponse
    verified_facts: list[ProfileFactResponse]
    assumptions: list[ProfileFactResponse]


class ProfileMetaUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    summary: str | None = None
    industry: str | None = None


class FactCreateRequest(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    fact_text: str = Field(min_length=1)
    fact_type: Literal["verified", "assumption"]
    source_url: str | None = None
    evidence_snippet: str | None = None


class FactUpdateRequest(BaseModel):
    key: str | None = Field(default=None, min_length=1, max_length=128)
    fact_text: str | None = Field(default=None, min_length=1)
    fact_type: Literal["verified", "assumption"] | None = None
    source_url: str | None = None
    evidence_snippet: str | None = None


class CrawledPageSummary(BaseModel):
    url: str
    status_code: int
    title: str
    chars_extracted: int
    blocked_reason: str | None = None
    error: str | None = None


class ResearchRunResponse(BaseModel):
    company: CompanyResponse
    verified_count: int
    assumption_count: int
    crawled_pages: list[CrawledPageSummary]
    search_results_count: int
    llm_provider: str
    llm_model: str


class InterviewTurnResponse(BaseModel):
    id: UUID
    company_id: UUID
    turn_number: int
    question: str
    answer: str | None = None
    skipped: bool
    follow_up_of: UUID | None = None
    rationale: str
    editable: bool


class InterviewStateResponse(BaseModel):
    company_id: UUID
    turns: list[InterviewTurnResponse]
    answered_count: int
    skipped_count: int
    total_target: int
    completed: bool
    pending_turn: InterviewTurnResponse | None = None
    llm_provider: str | None = None
    llm_model: str | None = None


class InterviewAnswerRequest(BaseModel):
    answer: str | None = None
    skip: bool = False


class SourceResponse(BaseModel):
    id: UUID
    company_id: UUID
    category: Literal["customers", "competitors", "market", "internal"]
    url: str
    title: str
    reason_for_inclusion: str
    specificity_note: str
    recency_note: str
    credibility_note: str
    status: str
    approved: bool
    health_status: str
    limitation_note: str | None = None
    relevance_score: float
    last_checked_at: datetime | None = None
    last_changed_at: datetime | None = None
    consecutive_failures: int = 0
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    duplicate_host_warning: bool = False


class SourceListResponse(BaseModel):
    sources: list[SourceResponse]
    total: int
    approved_count: int
    category_counts: dict[str, int]
    competitors_detected: list[str]


class DiscoveryRunResponse(BaseModel):
    company_id: UUID
    queries_generated: dict[str, list[str]]
    candidates_scanned: int
    sources_saved: int
    sources_created: int
    restricted_count: int
    competitors_found: list[str]
    llm_provider: str
    llm_model: str


class ManualSourceCreateRequest(BaseModel):
    category: Literal["customers", "competitors", "market", "internal"]
    url: str = Field(min_length=4, max_length=2048)
    title: str = Field(default="", max_length=512)
    reason_for_inclusion: str = Field(min_length=3)
    competitor_name: str | None = None
    approved: bool = True


class SourceApprovalRequest(BaseModel):
    approved: bool


class BulkApproveRequest(BaseModel):
    source_ids: list[UUID] = Field(min_length=1)


class SnapshotSummaryResponse(BaseModel):
    id: UUID
    source_id: UUID
    canonical_url: str
    content_hash: str
    fetched_at: datetime
    raw_title: str
    chars: int


class SourceMonitorDetailResponse(BaseModel):
    source_id: UUID
    url: str
    health_status: str
    snapshots_created: int
    duplicates_skipped: int
    dedup_stages: dict[str, int]
    note: str | None = None


class MonitorRunResponse(BaseModel):
    company_id: UUID
    sources_checked: int
    snapshots_created: int
    duplicates_skipped: int
    blocked_or_failed: int
    details: list[SourceMonitorDetailResponse]


class InternalUploadResponse(BaseModel):
    source_id: UUID
    filename: str
    chars_extracted: int
    snapshot_created: bool
    dedup_stage: str
    snapshot_id: UUID | None = None


class AnalyzeRunResponse(BaseModel):
    company_id: UUID
    snapshots_processed: int
    signals_created: int
    duplicates_skipped: int
    llm_provider: str | None = None
    llm_model: str | None = None


class SignalScoresResponse(BaseModel):
    source_reliability: float
    evidence_strength: float
    strategic_relevance: float


class PriorityBreakdownResponse(BaseModel):
    relevance_component: float
    impact_component: float
    urgency_component: float
    credibility_component: float
    recency_component: float
    novelty_component: float
    weights: dict[str, float]
    explanation: str


class SignalResponse(BaseModel):
    id: UUID
    company_id: UUID
    source_id: UUID | None = None
    snapshot_id: UUID | None = None
    what_happened: str
    published_at_text: str
    discovered_at: datetime
    source_url: str
    source_name: str
    evidence_snippet: str
    interpretation: str
    category: str
    impact_type: str
    urgency: str
    affected_business_area: str
    verified: bool
    scores: SignalScoresResponse
    priority_score: float
    score_breakdown: PriorityBreakdownResponse
    suggested_action: str
    llm_provider: str
    llm_model: str


class BriefItemResponse(BaseModel):
    id: UUID
    signal_id: UUID | None = None
    section: str
    claim_text: str
    evidence_snippet: str
    source_url: str
    sort_order: int


class BriefResponse(BaseModel):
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
    items: list[BriefItemResponse] = Field(default_factory=list)


class ActionResponse(BaseModel):
    id: UUID
    company_id: UUID
    brief_id: UUID | None = None
    signal_id: UUID | None = None
    title: str
    reason: str
    owner: str
    status: str
    due_date: datetime | None = None


class ActionUpdateRequest(BaseModel):
    status: Literal["open", "in_progress", "done", "dismissed"] | None = None
    owner: str | None = Field(default=None, min_length=1, max_length=128)


class CompanySettingsUpdateRequest(BaseModel):
    brief_day: Literal[
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
    ] | None = None
    brief_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    monitoring_frequency: Literal["hourly", "daily", "weekly"] | None = None
    source_refresh_frequency: Literal["weekly", "biweekly", "monthly"] | None = None
    monthly_audit_day: int | None = Field(default=None, ge=1, le=28)


class JobScheduleResponse(BaseModel):
    id: UUID
    company_id: UUID
    job_type: str
    cron_expression: str
    timezone: str
    enabled: bool
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None


class CompanySettingsResponse(BaseModel):
    company_id: UUID
    settings: dict[str, Any]
    schedules: list[JobScheduleResponse]


class JobRunRequest(BaseModel):
    job_type: Literal["weekly_brief", "monthly_audit", "monitor_sources"]
    simulate_failure: bool = False


class JobRunResponse(BaseModel):
    id: UUID
    company_id: UUID | None = None
    job_type: str
    status: str
    triggered_by: str
    started_at: datetime
    finished_at: datetime | None = None
    error_message: str | None = None
    details: dict[str, Any]


class AuditReportResponse(BaseModel):
    id: UUID
    company_id: UUID
    dead_urls: list[dict[str, Any]]
    duplicate_sources: list[dict[str, Any]]
    declining_sources: list[dict[str, Any]]
    recommended_additions: list[dict[str, Any]]
    recommended_removals: list[dict[str, Any]]
    summary: str
    created_at: datetime | None = None


class ContextChangeRequest(BaseModel):
    summary: str | None = None
    industry: str | None = None
    discover_new: bool = True


class SourceScoreDiffResponse(BaseModel):
    source_id: UUID
    title: str
    url: str
    old_score: float
    new_score: float
    old_status: str
    new_status: str
    flagged: bool
    reason: str


class ContextChangeResponse(BaseModel):
    company_id: UUID
    previous_context_version: int
    new_context_version: int
    summary: str
    rescored_sources: list[SourceScoreDiffResponse]
    flagged_count: int
    new_sources_added: int
    recommended_new_sources: list[dict[str, Any]]
    llm_provider: str | None = None
    llm_model: str | None = None
