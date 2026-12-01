from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from fastapi import Depends
from sqlalchemy import delete, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from signal_stack.application.services.dedup import SnapshotDedupService
from signal_stack.application.use_cases.monitoring import MonitorSourcesUseCase
from signal_stack.domain.ports import FeedRecord, FetchedPage
from signal_stack.domain.value_objects import SourceHealthStatus
from signal_stack.infrastructure.crawling.fetcher import canonicalize_url
from signal_stack.infrastructure.db.models import CompanyModel
from signal_stack.infrastructure.db.repositories import (
    PostgresCompanyRepository,
    PostgresSnapshotRepository,
    PostgresSourceRepository,
)
from signal_stack.infrastructure.db.session import create_engine_and_sessionmaker
from signal_stack.infrastructure.embeddings import HashedNgramEmbedder
from signal_stack.interface.deps import (
    get_company_repo,
    get_monitor_use_case,
    get_snapshot_repo,
    get_source_manager_use_case,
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


async def test_phase4_monitoring_pgvector_dedup_and_internal_upload() -> None:
    engine, session_factory = await _db_or_skip()
    slug = uuid.uuid4().hex[:8]
    company_url = f"https://phase4-{slug}.example.com"
    blog_url = f"https://rival-{slug}.example.com/blog"
    mirror_url = f"https://mirror-{slug}.example.com/blog"
    blocked_url = f"https://www.linkedin.com/company/{slug}"

    class _StubCrawler:
        async def fetch_page(self, url: str) -> FetchedPage:
            if "linkedin.com" in url:
                return FetchedPage(
                    url=url,
                    canonical_url=canonicalize_url(url),
                    status_code=0,
                    title="",
                    text="",
                    blocked_reason="Login-gated social network; automated scraping disallowed.",
                )
            if "mirror-" in url:
                # Near-identical text to blog_url to exercise pgvector Stage 3 dedup
                return FetchedPage(
                    url=url,
                    canonical_url=canonicalize_url(url),
                    status_code=200,
                    title="Mirror Post",
                    text=(
                        "MeetUniversity competitor Leverage Edu launched an AI university shortlisting "
                        "assistant for Indian undergraduate applicants targeting UK and Canada today."
                    ),
                )
            return FetchedPage(
                url=url,
                canonical_url=canonicalize_url(url),
                status_code=200,
                title="Rival Blog Post",
                text=(
                    "MeetUniversity competitor Leverage Edu launched an AI university shortlisting "
                    "assistant for Indian undergraduate applicants targeting UK and Canada."
                ),
            )

        async def crawl_company_site(self, root_url: str, max_pages: int = 5) -> list[FetchedPage]:
            return []

    class _StubFeedReader:
        async def fetch_rss(self, url: str, max_items: int = 10) -> tuple[list[FeedRecord], str | None]:
            return [
                FeedRecord(
                    title="UK Visa Update",
                    url=f"https://news-{slug}.example.com/uk-visa",
                    published_at="2026-11-28T10:00:00Z",
                    summary="Graduate Route visa policy stays 2 years for international students.",
                )
            ], None

        async def fetch_hn(self, url: str, max_items: int = 10) -> tuple[list[FeedRecord], str | None]:
            return [], None

    class _StubProbe:
        def canonicalize(self, url: str) -> str:
            return canonicalize_url(url)

        async def probe_health(self, url: str) -> tuple[SourceHealthStatus, str | None]:
            if "linkedin.com" in url:
                return SourceHealthStatus.BLOCKED_LEGAL_OR_PAYWALL, "Login-gated social network"
            return SourceHealthStatus.HEALTHY, None

        def build_google_news_rss(self, query: str) -> str:
            return f"https://news.google.com/rss/search?q={query}"

        def build_hn_algolia_feed(self, query: str) -> str:
            return f"https://hn.algolia.com/api/v1/search_by_date?query={query}"

    async def _test_session():
        async with session_factory() as s:
            yield s

    embedder = HashedNgramEmbedder()
    stub_probe = _StubProbe()

    def _c_repo(s: AsyncSession = Depends(_test_session)) -> PostgresCompanyRepository:
        return PostgresCompanyRepository(s)

    def _snap_repo(s: AsyncSession = Depends(_test_session)) -> PostgresSnapshotRepository:
        return PostgresSnapshotRepository(s)

    def _mon_uc(s: AsyncSession = Depends(_test_session)) -> MonitorSourcesUseCase:
        snap_repo = PostgresSnapshotRepository(s)
        return MonitorSourcesUseCase(
            company_repo=PostgresCompanyRepository(s),
            source_repo=PostgresSourceRepository(s),
            snapshot_repo=snap_repo,
            crawler=_StubCrawler(),
            feed_reader=_StubFeedReader(),
            probe=stub_probe,
            dedup=SnapshotDedupService(snap_repo, embedder, similarity_threshold=0.90),
        )

    from signal_stack.application.use_cases.discovery import SourceManagerUseCase

    def _mgr_uc(s: AsyncSession = Depends(_test_session)) -> SourceManagerUseCase:
        return SourceManagerUseCase(
            PostgresCompanyRepository(s),
            PostgresSourceRepository(s),
            stub_probe,
        )

    app.dependency_overrides[get_company_repo] = _c_repo
    app.dependency_overrides[get_snapshot_repo] = _snap_repo
    app.dependency_overrides[get_monitor_use_case] = _mon_uc
    app.dependency_overrides[get_source_manager_use_case] = _mgr_uc

    created_company_id: str | None = None
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            c_resp = await client.post(
                "/api/companies",
                json={"name": "Phase4 Demo", "website_url": company_url},
            )
            created_company_id = c_resp.json()["company"]["id"]

            # Add 4 approved sources: blog, near-duplicate mirror, RSS feed, blocked LinkedIn
            for payload in [
                {
                    "category": "competitors",
                    "url": blog_url,
                    "title": "Rival Blog",
                    "reason_for_inclusion": "Competitor updates",
                    "approved": True,
                },
                {
                    "category": "market",
                    "url": mirror_url,
                    "title": "Mirror Blog",
                    "reason_for_inclusion": "Syndicated feed",
                    "approved": True,
                },
                {
                    "category": "market",
                    "url": "https://news.google.com/rss/search?q=study+abroad",
                    "title": "Google News RSS",
                    "reason_for_inclusion": "News feed",
                    "approved": True,
                },
                {
                    "category": "internal",
                    "url": blocked_url,
                    "title": "LinkedIn Page",
                    "reason_for_inclusion": "Company LinkedIn",
                    "approved": True,
                },
            ]:
                r = await client.post(f"/api/companies/{created_company_id}/sources", json=payload)
                assert r.status_code == 200

            # First monitor run: blog + RSS stored (2 snapshots), mirror deduped via pgvector (1), LinkedIn blocked (1)
            m1 = await client.post(f"/api/companies/{created_company_id}/monitor")
            assert m1.status_code == 200
            b1 = m1.json()
            assert b1["sources_checked"] == 4
            assert b1["snapshots_created"] == 2
            assert b1["duplicates_skipped"] == 1
            assert b1["blocked_or_failed"] == 1

            # Second monitor run: unchanged content should create 0 new snapshots
            m2 = await client.post(f"/api/companies/{created_company_id}/monitor")
            assert m2.status_code == 200
            b2 = m2.json()
            assert b2["snapshots_created"] == 0
            assert b2["duplicates_skipped"] >= 2

            # Internal CSV upload
            up = await client.post(
                f"/api/companies/{created_company_id}/internal/upload",
                files={
                    "file": (
                        "objections.csv",
                        b"objection,count\nHigh tuition fees,14\nScholarship delays,8\n",
                        "text/csv",
                    )
                },
            )
            assert up.status_code == 200
            assert up.json()["snapshot_created"] is True

            snaps = await client.get(f"/api/companies/{created_company_id}/snapshots")
            assert snaps.status_code == 200
            assert len(snaps.json()) == 3
    finally:
        app.dependency_overrides.clear()
        if created_company_id:
            async with session_factory() as s:
                await s.execute(
                    delete(CompanyModel).where(CompanyModel.id == uuid.UUID(created_company_id))
                )
                await s.commit()
        await engine.dispose()
