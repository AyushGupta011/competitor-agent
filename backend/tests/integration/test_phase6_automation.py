from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from fastapi import Depends
from sqlalchemy import delete, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from signal_stack.application.schemas.llm_outputs import (
    DiscoveryQueryPlanSchema,
    SourceJustificationBatchSchema,
    SourceRescoreBatchSchema,
)
from signal_stack.application.services.dedup import SnapshotDedupService
from signal_stack.application.use_cases.analysis import AnalyzeSnapshotsUseCase
from signal_stack.application.use_cases.audit import MonthlyAuditUseCase
from signal_stack.application.use_cases.brief import GenerateMondayBriefUseCase
from signal_stack.application.use_cases.context_change import ContextChangeUseCase
from signal_stack.application.use_cases.discovery import SourceDiscoveryUseCase
from signal_stack.application.use_cases.jobs import JobRunnerUseCase
from signal_stack.application.use_cases.monitoring import MonitorSourcesUseCase
from signal_stack.domain.entities import Source
from signal_stack.domain.ports import (
    FeedRecord,
    FetchedPage,
    LLMAttemptLog,
    LLMResult,
    SearchResult,
)
from signal_stack.domain.value_objects import (
    LLMTask,
    SourceCategory,
    SourceHealthStatus,
    SourceStatus,
)
from signal_stack.infrastructure.config import get_settings
from signal_stack.infrastructure.crawling.fetcher import canonicalize_url
from signal_stack.infrastructure.db.models import CompanyModel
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
from signal_stack.infrastructure.db.session import create_engine_and_sessionmaker
from signal_stack.infrastructure.embeddings import HashedNgramEmbedder
from signal_stack.interface.deps import (
    get_audit_repo,
    get_company_repo,
    get_context_change_use_case,
    get_job_run_repo,
    get_job_runner_use_case,
    get_monthly_audit_use_case,
    get_session_factory,
)
from signal_stack.interface.main import app


async def _db_or_skip() -> tuple[Any, Any]:
    engine, session_factory = create_engine_and_sessionmaker()
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return engine, session_factory
    except (OSError, SQLAlchemyError):
        await engine.dispose()
        pytest.skip("PostgreSQL not reachable")


async def test_phase6_settings_jobs_failure_audit_and_context_change() -> None:
    engine, session_factory = await _db_or_skip()
    slug = uuid.uuid4().hex[:8]
    company_url = f"https://phase6-{slug}.example.com"
    dead_url = f"https://dead-{slug}.example.com/gone"
    alive_url = f"https://alive-{slug}.example.com/news"

    class _StubProbe:
        def canonicalize(self, url: str) -> str:
            return canonicalize_url(url)

        async def probe_health(self, url: str) -> tuple[SourceHealthStatus, str | None]:
            if "dead-" in url:
                return SourceHealthStatus.DEAD, "HTTP 404"
            return SourceHealthStatus.HEALTHY, None

        def build_google_news_rss(self, query: str) -> str:
            return f"https://news.google.com/rss/search?q={query.replace(' ', '+')}"

        def build_hn_algolia_feed(self, query: str) -> str:
            return f"https://hn.algolia.com/api/v1/search_by_date?query={query.replace(' ', '+')}"

    class _StubCrawler:
        async def fetch_page(self, url: str) -> FetchedPage:
            return FetchedPage(url=url, canonical_url=canonicalize_url(url), status_code=200, title="ok", text="ok")

        async def crawl_company_site(self, root_url: str, max_pages: int = 5) -> list[FetchedPage]:
            return []

    class _StubFeedReader:
        async def fetch_rss(self, url: str, max_items: int = 10) -> tuple[list[FeedRecord], str | None]:
            return [], None

        async def fetch_hn(self, url: str, max_items: int = 10) -> tuple[list[FeedRecord], str | None]:
            return [], None

    class _StubSearch:
        async def search(self, query: str, max_results: int = 8) -> list[SearchResult]:
            return [
                SearchResult(
                    title="Enterprise Pivot News",
                    url=f"https://enterprise-{slug}.example.com/feed",
                    snippet="Covers enterprise university software buyers.",
                )
            ]

    class _StubLLM:
        async def complete_structured(
            self,
            task: LLMTask,
            messages: list[dict[str, str]],
            schema: type[Any],
            bypass_cache: bool = False,
        ) -> LLMResult[Any]:
            user_msg = messages[-1]["content"]
            if schema is SourceRescoreBatchSchema:
                items = []
                for line in user_msg.splitlines():
                    if line.startswith("- SOURCE_ID: "):
                        sid = line.removeprefix("- SOURCE_ID: ").strip()
                        # Flag dead source low relevance, keep alive source
                        is_first_dead = "dead-" in user_msg.split(sid)[1].split("- SOURCE_ID:")[0]
                        items.append(
                            {
                                "source_id": sid,
                                "new_relevance_score": 0.2 if is_first_dead else 0.9,
                                "keep_in_stack": not is_first_dead,
                                "reason": "No longer fits enterprise pivot." if is_first_dead else "Still relevant.",
                            }
                        )
                data = schema.model_validate(
                    {"summary": "Re-scored sources for B2B enterprise pivot.", "items": items}
                )
            elif schema is DiscoveryQueryPlanSchema:
                data = schema.model_validate(
                    {
                        "customers_queries": ["enterprise university buyer", "b2b higher ed"],
                        "competitors_queries": ["enterprise edtech", "crm universities", "sis"],
                        "market_queries": ["higher ed software", "university procurement"],
                        "internal_queries": ["company blog"],
                        "news_rss_topics": ["university software"],
                        "hn_topics": [],
                    }
                )
            elif schema is SourceJustificationBatchSchema:
                items = []
                for line in user_msg.splitlines():
                    if line.startswith("- URL: "):
                        u = line.removeprefix("- URL: ").strip()
                        if "enterprise-" in u:
                            items.append(
                                {
                                    "url": u,
                                    "title": "Enterprise Pivot News",
                                    "category": "market",
                                    "keep": True,
                                    "competitor_name": None,
                                    "reason_for_inclusion": "Matches updated enterprise focus.",
                                    "specificity_note": "Targets university IT buyers.",
                                    "recency_note": "Active.",
                                    "credibility_note": "Trade publication.",
                                    "relevance_score": 0.88,
                                }
                            )
                data = schema.model_validate({"sources": items})
            else:
                raise AssertionError(f"Unexpected schema: {schema}")
            return LLMResult(
                data=data,
                provider="gemini",
                model="gemini/gemini-2.5-flash",
                cached=False,
                attempts=[LLMAttemptLog("gemini", "gemini/gemini-2.5-flash", "success", 7)],
            )

    async def _test_session():
        async with session_factory() as s:
            yield s

    stub_probe = _StubProbe()
    stub_llm = _StubLLM()
    embedder = HashedNgramEmbedder()

    def _c_repo(s: AsyncSession = Depends(_test_session)) -> PostgresCompanyRepository:
        return PostgresCompanyRepository(s)

    def _run_repo(s: AsyncSession = Depends(_test_session)) -> PostgresJobRunRepository:
        return PostgresJobRunRepository(s)

    def _audit_repo(s: AsyncSession = Depends(_test_session)) -> PostgresAuditReportRepository:
        return PostgresAuditReportRepository(s)

    def _audit_uc(s: AsyncSession = Depends(_test_session)) -> MonthlyAuditUseCase:
        return MonthlyAuditUseCase(
            PostgresCompanyRepository(s),
            PostgresSourceRepository(s),
            PostgresSnapshotRepository(s),
            PostgresSignalRepository(s),
            PostgresAuditReportRepository(s),
            stub_probe,
        )

    def _ctx_uc(s: AsyncSession = Depends(_test_session)) -> ContextChangeUseCase:
        disc = SourceDiscoveryUseCase(
            PostgresCompanyRepository(s),
            PostgresProfileFactRepository(s),
            PostgresInterviewRepository(s),
            PostgresSourceRepository(s),
            _StubCrawler(),
            _StubSearch(),
            stub_probe,
            stub_llm,
        )
        return ContextChangeUseCase(
            PostgresCompanyRepository(s),
            PostgresProfileFactRepository(s),
            PostgresInterviewRepository(s),
            PostgresSourceRepository(s),
            stub_llm,
            disc,
        )

    def _job_runner(s: AsyncSession = Depends(_test_session)) -> JobRunnerUseCase:
        crepo = PostgresCompanyRepository(s)
        frepo = PostgresProfileFactRepository(s)
        irepo = PostgresInterviewRepository(s)
        srepo = PostgresSourceRepository(s)
        snrepo = PostgresSnapshotRepository(s)
        sigrepo = PostgresSignalRepository(s)
        brepo = PostgresBriefRepository(s)
        arepo = PostgresActionRepository(s)
        return JobRunnerUseCase(
            company_repo=crepo,
            schedule_repo=PostgresJobScheduleRepository(s),
            run_repo=PostgresJobRunRepository(s),
            monitor_uc=MonitorSourcesUseCase(
                crepo,
                srepo,
                snrepo,
                _StubCrawler(),
                _StubFeedReader(),
                stub_probe,
                SnapshotDedupService(snrepo, embedder),
            ),
            analyze_uc=AnalyzeSnapshotsUseCase(
                crepo, frepo, irepo, srepo, snrepo, sigrepo, embedder, stub_llm
            ),
            brief_uc=GenerateMondayBriefUseCase(
                crepo, frepo, irepo, sigrepo, brepo, arepo, stub_llm
            ),
            audit_uc=_audit_uc(s),
        )

    app.dependency_overrides[get_company_repo] = _c_repo
    app.dependency_overrides[get_job_run_repo] = _run_repo
    app.dependency_overrides[get_audit_repo] = _audit_repo
    app.dependency_overrides[get_monthly_audit_use_case] = _audit_uc
    app.dependency_overrides[get_context_change_use_case] = _ctx_uc
    app.dependency_overrides[get_job_runner_use_case] = _job_runner
    app.dependency_overrides[get_session_factory] = lambda: session_factory

    created_company_id: str | None = None
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            c_resp = await client.post(
                "/api/companies",
                json={"name": "Phase6 Demo", "website_url": company_url},
            )
            created_company_id = c_resp.json()["company"]["id"]
            cid_uuid = uuid.UUID(created_company_id)

            # Update settings & verify DB schedules synced
            sett_resp = await client.patch(
                f"/api/companies/{created_company_id}/settings",
                json={"brief_day": "monday", "brief_time": "07:30", "timezone": "Asia/Kolkata"},
            )
            assert sett_resp.status_code == 200
            assert len(sett_resp.json()["schedules"]) == 2
            assert sett_resp.json()["schedules"][0]["timezone"] == "Asia/Kolkata"

            # Seed dead + alive sources
            async with session_factory() as s:
                srepo = PostgresSourceRepository(s)
                await srepo.create_manual(
                    Source(
                        id=uuid.uuid4(),
                        company_id=cid_uuid,
                        category=SourceCategory.MARKET,
                        url=dead_url,
                        title="Dead Blog",
                        reason_for_inclusion="Old link",
                        specificity_note="Direct",
                        recency_note="Unknown",
                        credibility_note="Unknown",
                        status=SourceStatus.APPROVED,
                        approved=True,
                        relevance_score=0.35,
                    ),
                    canonicalize_url(dead_url),
                )
                await srepo.create_manual(
                    Source(
                        id=uuid.uuid4(),
                        company_id=cid_uuid,
                        category=SourceCategory.MARKET,
                        url=alive_url,
                        title="Healthy News",
                        reason_for_inclusion="Sector coverage",
                        specificity_note="Direct",
                        recency_note="Active",
                        credibility_note="High",
                        status=SourceStatus.APPROVED,
                        approved=True,
                        relevance_score=0.85,
                    ),
                    canonicalize_url(alive_url),
                )

            # 1. Run monthly_audit job -> succeeds and records AuditReport
            audit_run = await client.post(
                f"/api/companies/{created_company_id}/jobs/run",
                json={"job_type": "monthly_audit", "simulate_failure": False},
            )
            assert audit_run.status_code == 200
            assert audit_run.json()["status"] == "succeeded"

            audits = (await client.get(f"/api/companies/{created_company_id}/audits")).json()
            assert len(audits) == 1
            assert len(audits[0]["dead_urls"]) == 1

            # 2. Trigger intentional failure -> logged to job_runs with status=failed & error_message
            fail_run = await client.post(
                f"/api/companies/{created_company_id}/jobs/run",
                json={"job_type": "weekly_brief", "simulate_failure": True},
            )
            assert fail_run.status_code == 200
            assert fail_run.json()["status"] == "failed"
            assert "Simulated weekly_brief job failure" in fail_run.json()["error_message"]

            runs = (await client.get(f"/api/companies/{created_company_id}/jobs/runs")).json()
            assert len(runs) == 2
            assert any(r["status"] == "failed" for r in runs)

            # 3. External cron secret enforcement
            bad_cron = await client.post("/api/cron/tick", headers={"X-Cron-Secret": "wrong"})
            assert bad_cron.status_code == 401
            ok_cron = await client.post(
                "/api/cron/tick",
                headers={"X-Cron-Secret": get_settings().cron_secret},
            )
            assert ok_cron.status_code == 200

            # 4. Context-change re-scoring -> bumps context_version, flags dead source, adds new
            ctx_resp = await client.post(
                f"/api/companies/{created_company_id}/context-change",
                json={
                    "industry": "B2B University SaaS",
                    "summary": "Pivoting to enterprise CRM software for university admissions teams.",
                    "discover_new": True,
                },
            )
            assert ctx_resp.status_code == 200
            ctx_body = ctx_resp.json()
            assert ctx_body["new_context_version"] > ctx_body["previous_context_version"]
            assert ctx_body["flagged_count"] == 1
            assert ctx_body["new_sources_added"] >= 1
    finally:
        app.dependency_overrides.clear()
        if created_company_id:
            async with session_factory() as s:
                await s.execute(
                    delete(CompanyModel).where(CompanyModel.id == uuid.UUID(created_company_id))
                )
                await s.commit()
        await engine.dispose()
