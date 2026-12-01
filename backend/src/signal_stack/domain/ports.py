from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Generic, Protocol, TypeVar
from uuid import UUID

from signal_stack.domain.entities import (
    ActionItem,
    AuditReport,
    Brief,
    BriefItem,
    Company,
    InterviewTurn,
    JobRun,
    JobSchedule,
    ProfileFact,
    Signal,
    Snapshot,
    Source,
)
from signal_stack.domain.value_objects import (
    ActionStatus,
    JobRunStatus,
    JobType,
    LLMTask,
    SourceHealthStatus,
)

T = TypeVar("T")


@dataclass(frozen=True)
class LLMAttemptLog:
    provider: str
    model: str
    status: str
    latency_ms: int
    error_type: str | None = None
    error_detail: str | None = None


@dataclass(frozen=True)
class LLMResult(Generic[T]):
    data: T
    provider: str
    model: str
    cached: bool
    attempts: list[LLMAttemptLog] = field(default_factory=list)


@dataclass(frozen=True)
class FetchedPage:
    url: str
    canonical_url: str
    status_code: int
    title: str
    text: str
    published_at: str | None = None
    blocked_reason: str | None = None
    error: str | None = None
    links: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str


class LLMRouterPort(Protocol):
    async def complete_structured(
        self,
        task: LLMTask,
        messages: list[dict[str, str]],
        schema: type[T],
        bypass_cache: bool = False,
    ) -> LLMResult[T]:
        ...


class LLMCachePort(Protocol):
    async def get(self, prompt_hash: str) -> dict[str, Any] | None:
        ...

    async def set(
        self,
        prompt_hash: str,
        task: str,
        provider: str,
        model: str,
        payload_json: dict[str, Any],
        ttl_seconds: int,
    ) -> None:
        ...


class WebCrawlerPort(Protocol):
    async def fetch_page(self, url: str) -> FetchedPage:
        ...

    async def crawl_company_site(self, root_url: str, max_pages: int = 5) -> list[FetchedPage]:
        ...


class SearchPort(Protocol):
    async def search(self, query: str, max_results: int = 8) -> list[SearchResult]:
        ...


class CompanyRepositoryPort(Protocol):
    async def create_or_get(self, name: str, website_url: str) -> tuple[Company, bool]:
        ...

    async def get_by_id(self, company_id: UUID) -> Company | None:
        ...

    async def list_all(self) -> list[Company]:
        ...

    async def update_profile_meta(
        self,
        company_id: UUID,
        *,
        name: str | None = None,
        summary: str | None = None,
        industry: str | None = None,
        settings: dict[str, Any] | None = None,
        increment_context_version: bool = False,
    ) -> Company:
        ...


class ProfileFactRepositoryPort(Protocol):
    async def list_by_company(self, company_id: UUID) -> list[ProfileFact]:
        ...

    async def replace_auto_facts(
        self, company_id: UUID, facts: list[ProfileFact]
    ) -> list[ProfileFact]:
        ...

    async def create_fact(self, fact: ProfileFact) -> ProfileFact:
        ...

    async def update_fact(
        self,
        company_id: UUID,
        fact_id: UUID,
        *,
        key: str | None = None,
        fact_text: str | None = None,
        fact_type: str | None = None,
        source_url: str | None = None,
        evidence_snippet: str | None = None,
    ) -> ProfileFact | None:
        ...

    async def delete_fact(self, company_id: UUID, fact_id: UUID) -> bool:
        ...


class InterviewRepositoryPort(Protocol):
    async def list_turns(self, company_id: UUID) -> list[InterviewTurn]:
        ...

    async def create_turn(self, turn: InterviewTurn) -> InterviewTurn:
        ...

    async def get_turn(self, company_id: UUID, turn_id: UUID) -> InterviewTurn | None:
        ...

    async def update_turn_answer(
        self,
        company_id: UUID,
        turn_id: UUID,
        *,
        answer: str | None,
        skipped: bool,
    ) -> InterviewTurn | None:
        ...


class SourceRepositoryPort(Protocol):
    async def list_by_company(
        self,
        company_id: UUID,
        *,
        category: str | None = None,
        status: str | None = None,
        approved_only: bool = False,
    ) -> list[Source]:
        ...

    async def get_by_id(self, company_id: UUID, source_id: UUID) -> Source | None:
        ...

    async def upsert_discovered(self, source: Source, canonical_url: str) -> tuple[Source, bool]:
        ...

    async def create_manual(self, source: Source, canonical_url: str) -> Source:
        ...

    async def update_approval_or_status(
        self,
        company_id: UUID,
        source_id: UUID,
        *,
        approved: bool | None = None,
        status: str | None = None,
        health_status: str | None = None,
        limitation_note: str | None = None,
        relevance_score: float | None = None,
        reason_for_inclusion: str | None = None,
    ) -> Source | None:
        ...

    async def record_check_result(
        self,
        source_id: UUID,
        *,
        health_status: SourceHealthStatus,
        limitation_note: str | None,
        checked_at: datetime,
        changed: bool,
        failure_increment: bool,
    ) -> None:
        ...

    async def bulk_approve(self, company_id: UUID, source_ids: list[UUID]) -> int:
        ...

    async def delete_source(self, company_id: UUID, source_id: UUID) -> bool:
        ...

    async def list_snapshots_for_source(
        self, company_id: UUID, source_id: UUID, limit: int = 20
    ) -> list[Snapshot]:
        ...


class SourceProbePort(Protocol):
    def canonicalize(self, url: str) -> str:
        ...

    async def probe_health(self, url: str) -> tuple[SourceHealthStatus, str | None]:
        ...

    def build_google_news_rss(self, query: str) -> str:
        ...

    def build_hn_algolia_feed(self, query: str) -> str:
        ...


@dataclass(frozen=True)
class FeedRecord:
    title: str
    url: str
    published_at: str
    summary: str


class FeedReaderPort(Protocol):
    async def fetch_rss(self, url: str, max_items: int = 10) -> tuple[list[FeedRecord], str | None]:
        ...

    async def fetch_hn(self, url: str, max_items: int = 10) -> tuple[list[FeedRecord], str | None]:
        ...


class EmbedderPort(Protocol):
    def embed(self, text: str) -> list[float]:
        ...


class SnapshotRepositoryPort(Protocol):
    async def exists_by_canonical_and_hash(
        self, company_id: UUID, canonical_url: str, content_hash: str
    ) -> bool:
        ...

    async def exists_by_content_hash(self, company_id: UUID, content_hash: str) -> bool:
        ...

    async def latest_for_source_and_url(
        self, source_id: UUID, canonical_url: str
    ) -> Snapshot | None:
        ...

    async def find_similar_by_embedding(
        self, company_id: UUID, embedding: list[float], min_similarity: float = 0.92
    ) -> tuple[Snapshot, float] | None:
        ...

    async def create_snapshot(self, snapshot: Snapshot) -> Snapshot:
        ...

    async def list_by_company(self, company_id: UUID, limit: int = 50) -> list[Snapshot]:
        ...

    async def list_unanalyzed(self, company_id: UUID, limit: int = 40) -> list[Snapshot]:
        ...


class SignalRepositoryPort(Protocol):
    async def list_by_company(
        self,
        company_id: UUID,
        *,
        category: str | None = None,
        impact_type: str | None = None,
        verified: bool | None = None,
        min_relevance: float | None = None,
        competitor: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 100,
    ) -> list[Signal]:
        ...

    async def get_by_ids(self, company_id: UUID, signal_ids: list[UUID]) -> list[Signal]:
        ...

    async def exists_by_fingerprint(self, company_id: UUID, dedup_fingerprint: str) -> bool:
        ...

    async def max_similarity(self, company_id: UUID, embedding: list[float]) -> float:
        ...

    async def create_signal(self, signal: Signal) -> Signal:
        ...


class BriefRepositoryPort(Protocol):
    async def create_brief(self, brief: Brief, items: list[BriefItem]) -> Brief:
        ...

    async def list_by_company(self, company_id: UUID, limit: int = 20) -> list[Brief]:
        ...

    async def get_by_id(
        self, company_id: UUID, brief_id: UUID
    ) -> tuple[Brief, list[BriefItem]] | None:
        ...


class ActionRepositoryPort(Protocol):
    async def create_many(self, actions: list[ActionItem]) -> list[ActionItem]:
        ...

    async def list_by_company(
        self, company_id: UUID, status: str | None = None
    ) -> list[ActionItem]:
        ...

    async def update_action(
        self,
        company_id: UUID,
        action_id: UUID,
        *,
        status: ActionStatus | None = None,
        owner: str | None = None,
    ) -> ActionItem | None:
        ...


class JobScheduleRepositoryPort(Protocol):
    async def upsert_schedule(
        self,
        company_id: UUID,
        job_type: JobType,
        *,
        cron_expression: str,
        timezone: str,
        enabled: bool = True,
        next_run_at: datetime | None = None,
    ) -> JobSchedule:
        ...

    async def list_by_company(self, company_id: UUID) -> list[JobSchedule]:
        ...

    async def list_due_jobs(self, now: datetime) -> list[JobSchedule]:
        ...

    async def mark_ran(
        self, job_id: UUID, ran_at: datetime, next_run_at: datetime | None
    ) -> None:
        ...


class JobRunRepositoryPort(Protocol):
    async def create_run(self, run: JobRun) -> JobRun:
        ...

    async def finish_run(
        self,
        run_id: UUID,
        *,
        status: JobRunStatus,
        finished_at: datetime,
        error_message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> JobRun:
        ...

    async def list_runs(
        self, company_id: UUID | None = None, limit: int = 50
    ) -> list[JobRun]:
        ...


class AuditReportRepositoryPort(Protocol):
    async def create_report(self, report: AuditReport) -> AuditReport:
        ...

    async def list_by_company(self, company_id: UUID, limit: int = 20) -> list[AuditReport]:
        ...
