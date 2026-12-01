from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from fastapi import Depends
from sqlalchemy import delete, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from signal_stack.application.schemas.llm_outputs import DiscoveryQueryPlanSchema
from signal_stack.application.use_cases.discovery import (
    SourceDiscoveryUseCase,
    SourceManagerUseCase,
)
from signal_stack.domain.ports import FetchedPage, LLMAttemptLog, LLMResult, SearchResult
from signal_stack.domain.value_objects import LLMTask, SourceHealthStatus
from signal_stack.infrastructure.crawling.fetcher import canonicalize_url
from signal_stack.infrastructure.db.models import CompanyModel
from signal_stack.infrastructure.db.repositories import (
    PostgresCompanyRepository,
    PostgresInterviewRepository,
    PostgresProfileFactRepository,
    PostgresSourceRepository,
)
from signal_stack.infrastructure.db.session import create_engine_and_sessionmaker
from signal_stack.interface.deps import (
    get_company_repo,
    get_source_discovery_use_case,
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


async def test_phase3_source_discovery_and_manager_api() -> None:
    engine, session_factory = await _db_or_skip()
    slug = uuid.uuid4().hex[:8]
    company_url = f"https://phase3-{slug}.example.com"

    class _StubCrawler:
        async def fetch_page(self, url: str) -> FetchedPage:
            return FetchedPage(url=url, canonical_url=url, status_code=200, title="Site", text="info")

        async def crawl_company_site(self, root_url: str, max_pages: int = 5) -> list[FetchedPage]:
            return [await self.fetch_page(f"{company_url}/blog")]

    class _StubSearch:
        async def search(self, query: str, max_results: int = 8) -> list[SearchResult]:
            return [
                SearchResult(
                    title="Rival Blog",
                    url=f"https://rival-{slug}.example.com/blog",
                    snippet="Competitor updates",
                ),
                SearchResult(
                    title="Market Report",
                    url=f"https://market-{slug}.example.com/news",
                    snippet="Industry news",
                ),
            ]

    class _StubProbe:
        def canonicalize(self, url: str) -> str:
            return canonicalize_url(url)

        async def probe_health(self, url: str) -> tuple[SourceHealthStatus, str | None]:
            return SourceHealthStatus.HEALTHY, None

        def build_google_news_rss(self, query: str) -> str:
            return f"https://news.google.com/rss/search?q={query.replace(' ', '+')}"

        def build_hn_algolia_feed(self, query: str) -> str:
            return f"https://hn.algolia.com/api/v1/search_by_date?query={query.replace(' ', '+')}"

    class _StubLLM:
        async def complete_structured(
            self,
            task: LLMTask,
            messages: list[dict[str, str]],
            schema: type[Any],
            bypass_cache: bool = False,
        ) -> LLMResult[Any]:
            if schema is DiscoveryQueryPlanSchema:
                data = schema.model_validate(
                    {
                        "customers_queries": ["customer forum", "buyer pain"],
                        "competitors_queries": ["rival blog", "alternatives", "pricing"],
                        "market_queries": ["industry news", "regulation"],
                        "internal_queries": ["company blog"],
                        "news_rss_topics": ["sector news"],
                        "hn_topics": ["sector"],
                    }
                )
            else:
                items = []
                for line in messages[-1]["content"].splitlines():
                    if line.startswith("- URL: "):
                        u = line.removeprefix("- URL: ").strip()
                        cat = "competitors" if "rival-" in u else "market"
                        items.append(
                            {
                                "url": u,
                                "title": f"Source {u}",
                                "category": cat,
                                "keep": True,
                                "competitor_name": "RivalCo" if cat == "competitors" else None,
                                "reason_for_inclusion": "Covers relevant updates.",
                                "specificity_note": "Specific to sector.",
                                "recency_note": "Active feed.",
                                "credibility_note": "Primary publisher.",
                                "relevance_score": 0.9,
                            }
                        )
                data = schema.model_validate({"sources": items})
            return LLMResult(
                data=data,
                provider="gemini",
                model="gemini/gemini-2.5-flash",
                cached=False,
                attempts=[LLMAttemptLog("gemini", "gemini/gemini-2.5-flash", "success", 5)],
            )

    async def _test_session():
        async with session_factory() as s:
            yield s

    stub_probe = _StubProbe()

    def _c_repo(s: AsyncSession = Depends(_test_session)) -> PostgresCompanyRepository:
        return PostgresCompanyRepository(s)

    def _disc_uc(s: AsyncSession = Depends(_test_session)) -> SourceDiscoveryUseCase:
        return SourceDiscoveryUseCase(
            PostgresCompanyRepository(s),
            PostgresProfileFactRepository(s),
            PostgresInterviewRepository(s),
            PostgresSourceRepository(s),
            _StubCrawler(),
            _StubSearch(),
            stub_probe,
            _StubLLM(),
        )

    def _mgr_uc(s: AsyncSession = Depends(_test_session)) -> SourceManagerUseCase:
        return SourceManagerUseCase(
            PostgresCompanyRepository(s),
            PostgresSourceRepository(s),
            stub_probe,
        )

    app.dependency_overrides[get_company_repo] = _c_repo
    app.dependency_overrides[get_source_discovery_use_case] = _disc_uc
    app.dependency_overrides[get_source_manager_use_case] = _mgr_uc

    created_company_id: str | None = None
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            c_resp = await client.post(
                "/api/companies",
                json={"name": "Phase3 Demo", "website_url": company_url},
            )
            assert c_resp.status_code == 200
            created_company_id = c_resp.json()["company"]["id"]

            d_resp = await client.post(f"/api/companies/{created_company_id}/sources/discover")
            assert d_resp.status_code == 200
            d_body = d_resp.json()
            assert d_body["sources_saved"] >= 4
            assert "RivalCo" in d_body["competitors_found"]

            list_resp = await client.get(f"/api/companies/{created_company_id}/sources")
            assert list_resp.status_code == 200
            sources = list_resp.json()["sources"]
            first_id = sources[0]["id"]

            app_resp = await client.patch(
                f"/api/companies/{created_company_id}/sources/{first_id}",
                json={"approved": True},
            )
            assert app_resp.status_code == 200
            assert app_resp.json()["approved"] is True

            manual_resp = await client.post(
                f"/api/companies/{created_company_id}/sources",
                json={
                    "category": "customers",
                    "url": f"https://forum-{slug}.example.com/threads",
                    "title": "Customer Forum",
                    "reason_for_inclusion": "Tracks user pain points.",
                    "approved": True,
                },
            )
            assert manual_resp.status_code == 200
            manual_id = manual_resp.json()["id"]

            hist_resp = await client.get(
                f"/api/companies/{created_company_id}/sources/{manual_id}/history"
            )
            assert hist_resp.status_code == 200
            assert hist_resp.json() == []

            del_resp = await client.delete(
                f"/api/companies/{created_company_id}/sources/{manual_id}"
            )
            assert del_resp.status_code == 200
            assert del_resp.json()["deleted"] is True
    finally:
        app.dependency_overrides.clear()
        if created_company_id:
            async with session_factory() as s:
                await s.execute(
                    delete(CompanyModel).where(CompanyModel.id == uuid.UUID(created_company_id))
                )
                await s.commit()
        await engine.dispose()
