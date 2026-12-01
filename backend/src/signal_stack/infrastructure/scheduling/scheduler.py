from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from signal_stack.application.services.dedup import SnapshotDedupService
from signal_stack.application.use_cases.analysis import AnalyzeSnapshotsUseCase
from signal_stack.application.use_cases.audit import MonthlyAuditUseCase
from signal_stack.application.use_cases.brief import GenerateMondayBriefUseCase
from signal_stack.application.use_cases.jobs import JobRunnerUseCase
from signal_stack.application.use_cases.monitoring import MonitorSourcesUseCase
from signal_stack.domain.entities import JobRun
from signal_stack.domain.value_objects import JobType
from signal_stack.infrastructure.config import get_settings
from signal_stack.infrastructure.crawling.feed_adapter import DefaultFeedReaderAdapter
from signal_stack.infrastructure.crawling.fetcher import PoliteWebFetcher
from signal_stack.infrastructure.crawling.probe_adapter import DefaultSourceProbeAdapter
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
from signal_stack.infrastructure.embeddings import HashedNgramEmbedder
from signal_stack.infrastructure.llm.cache import PostgresLLMCache
from signal_stack.infrastructure.llm.config_loader import load_llm_chains_config
from signal_stack.infrastructure.llm.router import LiteLLMRouter

logger = logging.getLogger(__name__)


def build_job_runner(
    session: AsyncSession, session_factory: async_sessionmaker[AsyncSession]
) -> JobRunnerUseCase:
    settings = get_settings()
    chains = load_llm_chains_config(settings.llm_config_path)
    llm_router = LiteLLMRouter(
        config=chains,
        cache=PostgresLLMCache(session_factory),
        cache_enabled=settings.llm_cache_enabled,
        cache_ttl_seconds=settings.llm_cache_ttl_seconds,
        env_getter=lambda k: str(getattr(settings, k.lower(), "") or os.getenv(k, "")),
        rate_limit_wait_seconds=3.0,
    )
    embedder = HashedNgramEmbedder()
    probe = DefaultSourceProbeAdapter()
    crawler = PoliteWebFetcher()
    feed_reader = DefaultFeedReaderAdapter()

    company_repo = PostgresCompanyRepository(session)
    fact_repo = PostgresProfileFactRepository(session)
    interview_repo = PostgresInterviewRepository(session)
    source_repo = PostgresSourceRepository(session)
    snapshot_repo = PostgresSnapshotRepository(session)
    signal_repo = PostgresSignalRepository(session)
    brief_repo = PostgresBriefRepository(session)
    action_repo = PostgresActionRepository(session)
    schedule_repo = PostgresJobScheduleRepository(session)
    run_repo = PostgresJobRunRepository(session)
    audit_repo = PostgresAuditReportRepository(session)

    monitor_uc = MonitorSourcesUseCase(
        company_repo=company_repo,
        source_repo=source_repo,
        snapshot_repo=snapshot_repo,
        crawler=crawler,
        feed_reader=feed_reader,
        probe=probe,
        dedup=SnapshotDedupService(snapshot_repo=snapshot_repo, embedder=embedder),
    )
    analyze_uc = AnalyzeSnapshotsUseCase(
        company_repo=company_repo,
        fact_repo=fact_repo,
        interview_repo=interview_repo,
        source_repo=source_repo,
        snapshot_repo=snapshot_repo,
        signal_repo=signal_repo,
        embedder=embedder,
        llm_router=llm_router,
    )
    brief_uc = GenerateMondayBriefUseCase(
        company_repo=company_repo,
        fact_repo=fact_repo,
        interview_repo=interview_repo,
        signal_repo=signal_repo,
        brief_repo=brief_repo,
        action_repo=action_repo,
        llm_router=llm_router,
    )
    audit_uc = MonthlyAuditUseCase(
        company_repo=company_repo,
        source_repo=source_repo,
        snapshot_repo=snapshot_repo,
        signal_repo=signal_repo,
        audit_repo=audit_repo,
        probe=probe,
    )
    return JobRunnerUseCase(
        company_repo=company_repo,
        schedule_repo=schedule_repo,
        run_repo=run_repo,
        monitor_uc=monitor_uc,
        analyze_uc=analyze_uc,
        brief_uc=brief_uc,
        audit_uc=audit_uc,
    )


async def run_due_db_jobs(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    triggered_by: str,
) -> list[JobRun]:
    now = datetime.now(UTC)
    runs: list[JobRun] = []
    async with session_factory() as session:
        schedule_repo = PostgresJobScheduleRepository(session)
        due = await schedule_repo.list_due_jobs(now)
        if not due:
            return []
        runner = build_job_runner(session, session_factory)
        for job in due:
            run = await runner.run_job(
                job.company_id,
                job.job_type,
                triggered_by=triggered_by,
            )
            runs.append(run)
            delta = timedelta(days=30 if job.job_type == JobType.MONTHLY_AUDIT else 7)
            await schedule_repo.mark_ran(job.id, now, now + delta)
    return runs


def create_local_scheduler(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")

    async def _tick() -> None:
        try:
            runs = await run_due_db_jobs(session_factory, triggered_by="apscheduler")
            if runs:
                logger.info("apscheduler_ran_jobs count=%d", len(runs))
        except Exception as exc:  # noqa: BLE001, pragma: no cover - background loop guard
            logger.error("apscheduler_tick_error err=%s", exc)

    scheduler.add_job(_tick, "interval", minutes=15, id="db_due_jobs_tick", replace_existing=True)
    return scheduler
