from __future__ import annotations

import os
from functools import lru_cache

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from signal_stack.application.services.dedup import SnapshotDedupService
from signal_stack.application.use_cases.analysis import AnalyzeSnapshotsUseCase
from signal_stack.application.use_cases.audit import MonthlyAuditUseCase
from signal_stack.application.use_cases.brief import GenerateMondayBriefUseCase
from signal_stack.application.use_cases.context_change import ContextChangeUseCase
from signal_stack.application.use_cases.discovery import (
    SourceDiscoveryUseCase,
    SourceManagerUseCase,
)
from signal_stack.application.use_cases.interview import AdaptiveInterviewUseCase
from signal_stack.application.use_cases.jobs import JobRunnerUseCase
from signal_stack.application.use_cases.monitoring import MonitorSourcesUseCase
from signal_stack.application.use_cases.profile import CompanyProfileUseCase
from signal_stack.application.use_cases.research import ResearchCompanyUseCase
from signal_stack.infrastructure.config import Settings, get_settings
from signal_stack.infrastructure.crawling.feed_adapter import DefaultFeedReaderAdapter
from signal_stack.infrastructure.crawling.fetcher import PoliteWebFetcher
from signal_stack.infrastructure.crawling.probe_adapter import DefaultSourceProbeAdapter
from signal_stack.infrastructure.crawling.search import DuckDuckGoSearchAdapter
from signal_stack.infrastructure.db.repositories import (
    PostgresActionRepository,
    PostgresAuditReportRepository,
    PostgresBriefRepository,
    PostgresCompanyRepository,
    PostgresInterviewRepository,
    PostgresJobRunRepository,
    PostgresJobScheduleRepository,
    PostgresProfileFactRepository,
    PostgresSignalRepository,
    PostgresSnapshotRepository,
    PostgresSourceRepository,
)
from signal_stack.infrastructure.db.session import _session_factory, get_db_session
from signal_stack.infrastructure.embeddings import HashedNgramEmbedder
from signal_stack.infrastructure.llm.cache import PostgresLLMCache
from signal_stack.infrastructure.llm.config_loader import load_llm_chains_config
from signal_stack.infrastructure.llm.router import LiteLLMRouter


@lru_cache(maxsize=1)
def get_llm_router() -> LiteLLMRouter:
    settings: Settings = get_settings()
    chains_config = load_llm_chains_config(settings.llm_config_path)
    cache = PostgresLLMCache(_session_factory)
    return LiteLLMRouter(
        config=chains_config,
        cache=cache,
        cache_enabled=settings.llm_cache_enabled,
        cache_ttl_seconds=settings.llm_cache_ttl_seconds,
        env_getter=lambda k: str(getattr(settings, k.lower(), "") or os.getenv(k, "")),
        rate_limit_wait_seconds=3.0,
    )


@lru_cache(maxsize=1)
def get_web_crawler() -> PoliteWebFetcher:
    return PoliteWebFetcher()


@lru_cache(maxsize=1)
def get_search_adapter() -> DuckDuckGoSearchAdapter:
    return DuckDuckGoSearchAdapter()


@lru_cache(maxsize=1)
def get_source_probe() -> DefaultSourceProbeAdapter:
    return DefaultSourceProbeAdapter()


@lru_cache(maxsize=1)
def get_feed_reader() -> DefaultFeedReaderAdapter:
    return DefaultFeedReaderAdapter()


@lru_cache(maxsize=1)
def get_embedder() -> HashedNgramEmbedder:
    return HashedNgramEmbedder()


def get_session_factory():
    return _session_factory


def get_company_repo(session: AsyncSession = Depends(get_db_session)) -> PostgresCompanyRepository:
    return PostgresCompanyRepository(session)


def get_fact_repo(session: AsyncSession = Depends(get_db_session)) -> PostgresProfileFactRepository:
    return PostgresProfileFactRepository(session)


def get_interview_repo(
    session: AsyncSession = Depends(get_db_session),
) -> PostgresInterviewRepository:
    return PostgresInterviewRepository(session)


def get_source_repo(session: AsyncSession = Depends(get_db_session)) -> PostgresSourceRepository:
    return PostgresSourceRepository(session)


def get_snapshot_repo(
    session: AsyncSession = Depends(get_db_session),
) -> PostgresSnapshotRepository:
    return PostgresSnapshotRepository(session)


def get_signal_repo(
    session: AsyncSession = Depends(get_db_session),
) -> PostgresSignalRepository:
    return PostgresSignalRepository(session)


def get_brief_repo(
    session: AsyncSession = Depends(get_db_session),
) -> PostgresBriefRepository:
    return PostgresBriefRepository(session)


def get_action_repo(
    session: AsyncSession = Depends(get_db_session),
) -> PostgresActionRepository:
    return PostgresActionRepository(session)


def get_job_schedule_repo(
    session: AsyncSession = Depends(get_db_session),
) -> PostgresJobScheduleRepository:
    return PostgresJobScheduleRepository(session)


def get_job_run_repo(
    session: AsyncSession = Depends(get_db_session),
) -> PostgresJobRunRepository:
    return PostgresJobRunRepository(session)


def get_audit_repo(
    session: AsyncSession = Depends(get_db_session),
) -> PostgresAuditReportRepository:
    return PostgresAuditReportRepository(session)


def get_research_use_case(
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    fact_repo: PostgresProfileFactRepository = Depends(get_fact_repo),
    crawler: PoliteWebFetcher = Depends(get_web_crawler),
    search: DuckDuckGoSearchAdapter = Depends(get_search_adapter),
    llm_router: LiteLLMRouter = Depends(get_llm_router),
) -> ResearchCompanyUseCase:
    return ResearchCompanyUseCase(
        company_repo=company_repo,
        fact_repo=fact_repo,
        crawler=crawler,
        search=search,
        llm_router=llm_router,
    )


def get_profile_use_case(
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    fact_repo: PostgresProfileFactRepository = Depends(get_fact_repo),
) -> CompanyProfileUseCase:
    return CompanyProfileUseCase(company_repo=company_repo, fact_repo=fact_repo)


def get_interview_use_case(
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    fact_repo: PostgresProfileFactRepository = Depends(get_fact_repo),
    interview_repo: PostgresInterviewRepository = Depends(get_interview_repo),
    llm_router: LiteLLMRouter = Depends(get_llm_router),
) -> AdaptiveInterviewUseCase:
    return AdaptiveInterviewUseCase(
        company_repo=company_repo,
        fact_repo=fact_repo,
        interview_repo=interview_repo,
        llm_router=llm_router,
    )


def get_source_discovery_use_case(
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    fact_repo: PostgresProfileFactRepository = Depends(get_fact_repo),
    interview_repo: PostgresInterviewRepository = Depends(get_interview_repo),
    source_repo: PostgresSourceRepository = Depends(get_source_repo),
    crawler: PoliteWebFetcher = Depends(get_web_crawler),
    search: DuckDuckGoSearchAdapter = Depends(get_search_adapter),
    probe: DefaultSourceProbeAdapter = Depends(get_source_probe),
    llm_router: LiteLLMRouter = Depends(get_llm_router),
) -> SourceDiscoveryUseCase:
    return SourceDiscoveryUseCase(
        company_repo=company_repo,
        fact_repo=fact_repo,
        interview_repo=interview_repo,
        source_repo=source_repo,
        crawler=crawler,
        search=search,
        probe=probe,
        llm_router=llm_router,
    )


def get_source_manager_use_case(
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    source_repo: PostgresSourceRepository = Depends(get_source_repo),
    probe: DefaultSourceProbeAdapter = Depends(get_source_probe),
) -> SourceManagerUseCase:
    return SourceManagerUseCase(
        company_repo=company_repo,
        source_repo=source_repo,
        probe=probe,
    )


def get_monitor_use_case(
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    source_repo: PostgresSourceRepository = Depends(get_source_repo),
    snapshot_repo: PostgresSnapshotRepository = Depends(get_snapshot_repo),
    crawler: PoliteWebFetcher = Depends(get_web_crawler),
    feed_reader: DefaultFeedReaderAdapter = Depends(get_feed_reader),
    probe: DefaultSourceProbeAdapter = Depends(get_source_probe),
    embedder: HashedNgramEmbedder = Depends(get_embedder),
) -> MonitorSourcesUseCase:
    return MonitorSourcesUseCase(
        company_repo=company_repo,
        source_repo=source_repo,
        snapshot_repo=snapshot_repo,
        crawler=crawler,
        feed_reader=feed_reader,
        probe=probe,
        dedup=SnapshotDedupService(snapshot_repo=snapshot_repo, embedder=embedder),
    )


def get_analyze_use_case(
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    fact_repo: PostgresProfileFactRepository = Depends(get_fact_repo),
    interview_repo: PostgresInterviewRepository = Depends(get_interview_repo),
    source_repo: PostgresSourceRepository = Depends(get_source_repo),
    snapshot_repo: PostgresSnapshotRepository = Depends(get_snapshot_repo),
    signal_repo: PostgresSignalRepository = Depends(get_signal_repo),
    embedder: HashedNgramEmbedder = Depends(get_embedder),
    llm_router: LiteLLMRouter = Depends(get_llm_router),
) -> AnalyzeSnapshotsUseCase:
    return AnalyzeSnapshotsUseCase(
        company_repo=company_repo,
        fact_repo=fact_repo,
        interview_repo=interview_repo,
        source_repo=source_repo,
        snapshot_repo=snapshot_repo,
        signal_repo=signal_repo,
        embedder=embedder,
        llm_router=llm_router,
    )


def get_brief_use_case(
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    fact_repo: PostgresProfileFactRepository = Depends(get_fact_repo),
    interview_repo: PostgresInterviewRepository = Depends(get_interview_repo),
    signal_repo: PostgresSignalRepository = Depends(get_signal_repo),
    brief_repo: PostgresBriefRepository = Depends(get_brief_repo),
    action_repo: PostgresActionRepository = Depends(get_action_repo),
    llm_router: LiteLLMRouter = Depends(get_llm_router),
) -> GenerateMondayBriefUseCase:
    return GenerateMondayBriefUseCase(
        company_repo=company_repo,
        fact_repo=fact_repo,
        interview_repo=interview_repo,
        signal_repo=signal_repo,
        brief_repo=brief_repo,
        action_repo=action_repo,
        llm_router=llm_router,
    )


def get_monthly_audit_use_case(
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    source_repo: PostgresSourceRepository = Depends(get_source_repo),
    snapshot_repo: PostgresSnapshotRepository = Depends(get_snapshot_repo),
    signal_repo: PostgresSignalRepository = Depends(get_signal_repo),
    audit_repo: PostgresAuditReportRepository = Depends(get_audit_repo),
    probe: DefaultSourceProbeAdapter = Depends(get_source_probe),
    discovery: SourceDiscoveryUseCase = Depends(get_source_discovery_use_case),
) -> MonthlyAuditUseCase:
    return MonthlyAuditUseCase(
        company_repo=company_repo,
        source_repo=source_repo,
        snapshot_repo=snapshot_repo,
        signal_repo=signal_repo,
        audit_repo=audit_repo,
        probe=probe,
        discovery=discovery,
    )


def get_context_change_use_case(
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    fact_repo: PostgresProfileFactRepository = Depends(get_fact_repo),
    interview_repo: PostgresInterviewRepository = Depends(get_interview_repo),
    source_repo: PostgresSourceRepository = Depends(get_source_repo),
    llm_router: LiteLLMRouter = Depends(get_llm_router),
    discovery: SourceDiscoveryUseCase = Depends(get_source_discovery_use_case),
) -> ContextChangeUseCase:
    return ContextChangeUseCase(
        company_repo=company_repo,
        fact_repo=fact_repo,
        interview_repo=interview_repo,
        source_repo=source_repo,
        llm_router=llm_router,
        discovery=discovery,
    )


def get_job_runner_use_case(
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    schedule_repo: PostgresJobScheduleRepository = Depends(get_job_schedule_repo),
    run_repo: PostgresJobRunRepository = Depends(get_job_run_repo),
    monitor_uc: MonitorSourcesUseCase = Depends(get_monitor_use_case),
    analyze_uc: AnalyzeSnapshotsUseCase = Depends(get_analyze_use_case),
    brief_uc: GenerateMondayBriefUseCase = Depends(get_brief_use_case),
    audit_uc: MonthlyAuditUseCase = Depends(get_monthly_audit_use_case),
) -> JobRunnerUseCase:
    return JobRunnerUseCase(
        company_repo=company_repo,
        schedule_repo=schedule_repo,
        run_repo=run_repo,
        monitor_uc=monitor_uc,
        analyze_uc=analyze_uc,
        brief_uc=brief_uc,
        audit_uc=audit_uc,
    )
