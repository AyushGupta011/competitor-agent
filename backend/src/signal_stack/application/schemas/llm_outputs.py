from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HealthProbeSchema(BaseModel):
    """Minimal schema used to verify structured LLM routing end-to-end."""

    status: Literal["ok"]
    echo: str = Field(min_length=1)


class ExtractedFactItem(BaseModel):
    key: str = Field(min_length=1, max_length=120)
    fact_text: str = Field(min_length=1)
    fact_type: Literal["verified", "assumption"]
    source_url: str | None = None
    evidence_snippet: str | None = None


class ProfileExtractionSchema(BaseModel):
    industry: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    facts: list[ExtractedFactItem] = Field(min_length=1)


class NextInterviewQuestionSchema(BaseModel):
    question: str = Field(min_length=10)
    rationale: str = Field(min_length=5)
    follow_up_of_turn_number: int | None = Field(default=None, ge=1, le=10)


class DiscoveryQueryPlanSchema(BaseModel):
    customers_queries: list[str] = Field(min_length=2, max_length=5)
    competitors_queries: list[str] = Field(min_length=3, max_length=6)
    market_queries: list[str] = Field(min_length=2, max_length=5)
    internal_queries: list[str] = Field(min_length=1, max_length=4)
    news_rss_topics: list[str] = Field(default_factory=list, max_length=6)
    hn_topics: list[str] = Field(default_factory=list, max_length=3)


class SourceJustificationItem(BaseModel):
    url: str = Field(min_length=4)
    title: str = Field(min_length=1)
    category: Literal["customers", "competitors", "market", "internal"]
    keep: bool
    competitor_name: str | None = None
    reason_for_inclusion: str = Field(min_length=5)
    specificity_note: str = Field(min_length=5)
    recency_note: str = Field(min_length=3)
    credibility_note: str = Field(min_length=5)
    relevance_score: float = Field(ge=0.0, le=1.0)


class SourceJustificationBatchSchema(BaseModel):
    sources: list[SourceJustificationItem] = Field(default_factory=list)


class ExtractedSignalItem(BaseModel):
    what_happened: str = Field(min_length=10)
    published_at_text: str = Field(default="unknown", min_length=1)
    evidence_snippet: str = Field(min_length=10)
    interpretation: str = Field(min_length=10)
    category: Literal["customers", "competitors", "market", "internal"]
    impact_type: Literal["opportunity", "threat", "neutral"]
    urgency: Literal["high", "medium", "low"]
    affected_business_area: str = Field(min_length=2, max_length=200)
    suggested_action: str = Field(min_length=5)
    source_reliability: float = Field(ge=0.0, le=1.0)
    evidence_strength: float = Field(ge=0.0, le=1.0)
    strategic_relevance: float = Field(ge=0.0, le=1.0)


class SnapshotSignalExtractionSchema(BaseModel):
    signals: list[ExtractedSignalItem] = Field(default_factory=list, max_length=4)


class BriefClaimItemSchema(BaseModel):
    signal_id: str = Field(min_length=8)
    claim: str = Field(min_length=5)


class BriefOpportunitySchema(BaseModel):
    signal_id: str = Field(min_length=8)
    title: str = Field(min_length=3)
    evidence: str = Field(min_length=5)
    impact: str = Field(min_length=5)
    next_step: str = Field(min_length=5)
    priority: Literal["high", "medium", "low"]


class BriefActionSchema(BaseModel):
    signal_id: str = Field(min_length=8)
    title: str = Field(min_length=5)
    reason: str = Field(min_length=5)
    owner: str = Field(default="Founder", min_length=2, max_length=100)


class MondayBriefLLMSchema(BaseModel):
    title: str = Field(min_length=5)
    executive_summary: list[BriefClaimItemSchema] = Field(default_factory=list, max_length=5)
    customer_signals: list[BriefClaimItemSchema] = Field(default_factory=list)
    competitor_intelligence: list[BriefClaimItemSchema] = Field(default_factory=list)
    market_intelligence: list[BriefClaimItemSchema] = Field(default_factory=list)
    internal_intelligence: list[BriefClaimItemSchema] = Field(default_factory=list)
    opportunities: list[BriefOpportunitySchema] = Field(default_factory=list)
    risks_and_threats: list[BriefClaimItemSchema] = Field(default_factory=list)
    recommended_actions: list[BriefActionSchema] = Field(default_factory=list)
    what_to_watch: list[BriefClaimItemSchema] = Field(default_factory=list)


class SourceRescoreItemSchema(BaseModel):
    source_id: str = Field(min_length=8)
    new_relevance_score: float = Field(ge=0.0, le=1.0)
    keep_in_stack: bool
    reason: str = Field(min_length=5)


class SourceRescoreBatchSchema(BaseModel):
    summary: str = Field(min_length=5)
    items: list[SourceRescoreItemSchema] = Field(default_factory=list)
