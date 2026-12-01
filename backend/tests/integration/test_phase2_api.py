from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, text
from sqlalchemy.exc import SQLAlchemyError

from signal_stack.application.schemas.llm_outputs import (
    NextInterviewQuestionSchema,
    ProfileExtractionSchema,
)
from signal_stack.application.use_cases.interview import AdaptiveInterviewUseCase
from signal_stack.application.use_cases.profile import CompanyProfileUseCase
from signal_stack.application.use_cases.research import ResearchCompanyUseCase
from signal_stack.domain.ports import FetchedPage, LLMAttemptLog, LLMResult, SearchResult
from signal_stack.domain.value_objects import LLMTask
from signal_stack.infrastructure.db.models import CompanyModel
from signal_stack.infrastructure.db.repositories import (
    PostgresCompanyRepository,
    PostgresInterviewRepository,
    PostgresProfileFactRepository,
)
from signal_stack.infrastructure.db.session import create_engine_and_sessionmaker
from signal_stack.interface.deps import (
    get_interview_use_case,
    get_profile_use_case,
    get_research_use_case,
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


async def test_phase2_company_research_profile_and_interview_persistence() -> None:
    engine, session_factory = await _db_or_skip()
    unique_slug = uuid.uuid4().hex[:8]
    test_url = f"https://demo-{unique_slug}.example.com"

    class _StubCrawler:
        async def fetch_page(self, url: str) -> FetchedPage:
            return FetchedPage(
                url=test_url,
                canonical_url=test_url,
                status_code=200,
                title="Demo Co",
                text="Demo Co builds compliance monitoring for healthcare clinics.",
            )

        async def crawl_company_site(self, root_url: str, max_pages: int = 5) -> list[FetchedPage]:
            return [await self.fetch_page(root_url)]

    class _StubSearch:
        async def search(self, query: str, max_results: int = 8) -> list[SearchResult]:
            return []

    class _StubLLM:
        async def complete_structured(
            self,
            task: LLMTask,
            messages: list[dict[str, str]],
            schema: type[Any],
            bypass_cache: bool = False,
        ) -> LLMResult[Any]:
            if schema is ProfileExtractionSchema:
                data = schema.model_validate(
                    {
                        "industry": "Healthcare Compliance",
                        "summary": "Compliance software for outpatient clinics.",
                        "facts": [
                            {
                                "key": "product",
                                "fact_text": "Automates HIPAA policy tracking.",
                                "fact_type": "verified",
                                "source_url": test_url,
                                "evidence_snippet": "compliance monitoring for healthcare clinics",
                            },
                            {
                                "key": "pricing",
                                "fact_text": "Likely priced per clinic location.",
                                "fact_type": "assumption",
                            },
                        ],
                    }
                )
            elif schema is NextInterviewQuestionSchema:
                data = schema.model_validate(
                    {
                        "question": "Which clinic buyer role signs off on compliance tools?",
                        "rationale": "Clarifies ICP decision maker.",
                        "follow_up_of_turn_number": None,
                    }
                )
            else:
                raise AssertionError(f"Unexpected schema: {schema}")
            return LLMResult(
                data=data,
                provider="gemini",
                model="gemini/gemini-2.5-flash",
                cached=False,
                attempts=[LLMAttemptLog("gemini", "gemini/gemini-2.5-flash", "success", 5)],
            )

    stub_llm = _StubLLM()
    stub_crawler = _StubCrawler()
    stub_search = _StubSearch()

    # Use direct FastAPI overrides with a single session per request
    from fastapi import Depends
    from sqlalchemy.ext.asyncio import AsyncSession

    async def _test_session():
        async with session_factory() as s:
            yield s

    def _r_uc(s: AsyncSession = Depends(_test_session)) -> ResearchCompanyUseCase:
        return ResearchCompanyUseCase(
            PostgresCompanyRepository(s),
            PostgresProfileFactRepository(s),
            stub_crawler,
            stub_search,
            stub_llm,
        )

    def _p_uc(s: AsyncSession = Depends(_test_session)) -> CompanyProfileUseCase:
        return CompanyProfileUseCase(
            PostgresCompanyRepository(s),
            PostgresProfileFactRepository(s),
        )

    def _i_uc(s: AsyncSession = Depends(_test_session)) -> AdaptiveInterviewUseCase:
        return AdaptiveInterviewUseCase(
            PostgresCompanyRepository(s),
            PostgresProfileFactRepository(s),
            PostgresInterviewRepository(s),
            stub_llm,
        )

    from signal_stack.interface.deps import get_company_repo

    def _c_repo(s: AsyncSession = Depends(_test_session)) -> PostgresCompanyRepository:
        return PostgresCompanyRepository(s)

    app.dependency_overrides[get_company_repo] = _c_repo
    app.dependency_overrides[get_research_use_case] = _r_uc
    app.dependency_overrides[get_profile_use_case] = _p_uc
    app.dependency_overrides[get_interview_use_case] = _i_uc

    created_company_id: str | None = None
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            c_resp = await client.post(
                "/api/companies",
                json={"name": "Demo Clinic SaaS", "website_url": test_url},
            )
            assert c_resp.status_code == 200
            created_company_id = c_resp.json()["company"]["id"]

            r_resp = await client.post(f"/api/companies/{created_company_id}/research")
            assert r_resp.status_code == 200
            assert r_resp.json()["verified_count"] == 1
            assert r_resp.json()["assumption_count"] == 1

            p_resp = await client.get(f"/api/companies/{created_company_id}/profile")
            assert p_resp.status_code == 200
            assert len(p_resp.json()["verified_facts"]) == 1
            assert len(p_resp.json()["assumptions"]) == 1

            i_next = await client.post(f"/api/companies/{created_company_id}/interview/next")
            assert i_next.status_code == 200
            turn_id = i_next.json()["pending_turn"]["id"]

            i_ans = await client.post(
                f"/api/companies/{created_company_id}/interview/turns/{turn_id}/answer",
                json={"answer": "Practice Administrators", "skip": False},
            )
            assert i_ans.status_code == 200
            assert i_ans.json()["answered_count"] == 1
    finally:
        app.dependency_overrides.clear()
        if created_company_id:
            async with session_factory() as s:
                await s.execute(
                    delete(CompanyModel).where(CompanyModel.id == uuid.UUID(created_company_id))
                )
                await s.commit()
        await engine.dispose()
