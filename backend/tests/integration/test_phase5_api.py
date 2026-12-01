from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import Depends
from sqlalchemy import delete, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from signal_stack.application.schemas.llm_outputs import (
    MondayBriefLLMSchema,
    SnapshotSignalExtractionSchema,
)
from signal_stack.application.use_cases.analysis import AnalyzeSnapshotsUseCase
from signal_stack.application.use_cases.brief import GenerateMondayBriefUseCase
from signal_stack.domain.entities import Snapshot, Source
from signal_stack.domain.ports import LLMAttemptLog, LLMResult
from signal_stack.domain.value_objects import (
    LLMTask,
    SourceCategory,
    SourceHealthStatus,
    SourceStatus,
)
from signal_stack.infrastructure.crawling.fetcher import canonicalize_url
from signal_stack.infrastructure.db.models import CompanyModel
from signal_stack.infrastructure.db.repositories import (
    PostgresActionRepository,
    PostgresBriefRepository,
    PostgresCompanyRepository,
    PostgresInterviewRepository,
    PostgresProfileFactRepository,
    PostgresSignalRepository,
    PostgresSnapshotRepository,
    PostgresSourceRepository,
)
from signal_stack.infrastructure.db.session import create_engine_and_sessionmaker
from signal_stack.infrastructure.embeddings import HashedNgramEmbedder
from signal_stack.interface.deps import (
    get_action_repo,
    get_analyze_use_case,
    get_brief_repo,
    get_brief_use_case,
    get_company_repo,
    get_signal_repo,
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


async def test_phase5_analyze_rank_brief_export_and_actions_api() -> None:
    engine, session_factory = await _db_or_skip()
    slug = uuid.uuid4().hex[:8]
    company_url = f"https://phase5-{slug}.example.com"
    news_url = f"https://news-{slug}.example.com/uk-visa"

    class _StubLLM:
        async def complete_structured(
            self,
            task: LLMTask,
            messages: list[dict[str, str]],
            schema: type[Any],
            bypass_cache: bool = False,
        ) -> LLMResult[Any]:
            if schema is SnapshotSignalExtractionSchema:
                data = schema.model_validate(
                    {
                        "signals": [
                            {
                                "what_happened": "UK confirmed 2-year post-study work visa stays unchanged.",
                                "published_at_text": "2026-11-28",
                                "evidence_snippet": "UK confirmed 2-year post-study work visa stays unchanged for graduates.",
                                "interpretation": "Supports MeetUniversity UK student recruitment pitch.",
                                "category": "market",
                                "impact_type": "opportunity",
                                "urgency": "high",
                                "affected_business_area": "UK Admissions",
                                "suggested_action": "Feature UK visa certainty in counselor outreach.",
                                "source_reliability": 0.9,
                                "evidence_strength": 0.92,
                                "strategic_relevance": 0.88,
                            }
                        ]
                    }
                )
            elif schema is MondayBriefLLMSchema:
                # Extract the stored signal UUID directly from the prompt
                sid = ""
                for line in messages[-1]["content"].splitlines():
                    if line.startswith("- SIGNAL_ID: "):
                        sid = line.removeprefix("- SIGNAL_ID: ").strip()
                        break
                assert sid
                data = schema.model_validate(
                    {
                        "title": "Monday Morning Brief - Phase 5 Integration",
                        "executive_summary": [
                            {"signal_id": sid, "claim": "UK 2-year post-study work visa remains open."}
                        ],
                        "customer_signals": [],
                        "competitor_intelligence": [],
                        "market_intelligence": [
                            {"signal_id": sid, "claim": "UK graduate visa policy confirmed stable."}
                        ],
                        "internal_intelligence": [],
                        "opportunities": [
                            {
                                "signal_id": sid,
                                "title": "UK Campaign Push",
                                "evidence": "UK confirmed 2-year post-study work visa stays unchanged",
                                "impact": "Boosts student confidence for UK intake",
                                "next_step": "Update UK counseling script",
                                "priority": "high",
                            }
                        ],
                        "risks_and_threats": [],
                        "recommended_actions": [
                            {
                                "signal_id": sid,
                                "title": "Launch UK visa certainty email to leads",
                                "reason": "Removes top hesitation for UK applicants",
                                "owner": "Growth Lead",
                            }
                        ],
                        "what_to_watch": [],
                    }
                )
            else:
                raise AssertionError(f"Unexpected schema: {schema}")
            return LLMResult(
                data=data,
                provider="gemini",
                model="gemini/gemini-2.5-flash",
                cached=False,
                attempts=[LLMAttemptLog("gemini", "gemini/gemini-2.5-flash", "success", 8)],
            )

    async def _test_session():
        async with session_factory() as s:
            yield s

    stub_llm = _StubLLM()
    embedder = HashedNgramEmbedder()

    def _c_repo(s: AsyncSession = Depends(_test_session)) -> PostgresCompanyRepository:
        return PostgresCompanyRepository(s)

    def _sig_repo(s: AsyncSession = Depends(_test_session)) -> PostgresSignalRepository:
        return PostgresSignalRepository(s)

    def _b_repo(s: AsyncSession = Depends(_test_session)) -> PostgresBriefRepository:
        return PostgresBriefRepository(s)

    def _a_repo(s: AsyncSession = Depends(_test_session)) -> PostgresActionRepository:
        return PostgresActionRepository(s)

    def _analyze_uc(s: AsyncSession = Depends(_test_session)) -> AnalyzeSnapshotsUseCase:
        return AnalyzeSnapshotsUseCase(
            PostgresCompanyRepository(s),
            PostgresProfileFactRepository(s),
            PostgresInterviewRepository(s),
            PostgresSourceRepository(s),
            PostgresSnapshotRepository(s),
            PostgresSignalRepository(s),
            embedder,
            stub_llm,
        )

    def _brief_uc(s: AsyncSession = Depends(_test_session)) -> GenerateMondayBriefUseCase:
        return GenerateMondayBriefUseCase(
            PostgresCompanyRepository(s),
            PostgresProfileFactRepository(s),
            PostgresInterviewRepository(s),
            PostgresSignalRepository(s),
            PostgresBriefRepository(s),
            PostgresActionRepository(s),
            stub_llm,
        )

    app.dependency_overrides[get_company_repo] = _c_repo
    app.dependency_overrides[get_signal_repo] = _sig_repo
    app.dependency_overrides[get_brief_repo] = _b_repo
    app.dependency_overrides[get_action_repo] = _a_repo
    app.dependency_overrides[get_analyze_use_case] = _analyze_uc
    app.dependency_overrides[get_brief_use_case] = _brief_uc

    created_company_id: str | None = None
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            c_resp = await client.post(
                "/api/companies",
                json={"name": "Phase5 Demo", "website_url": company_url},
            )
            created_company_id = c_resp.json()["company"]["id"]
            cid_uuid = uuid.UUID(created_company_id)

            # Seed one approved source and one snapshot directly in Postgres
            async with session_factory() as s:
                srepo = PostgresSourceRepository(s)
                snrepo = PostgresSnapshotRepository(s)
                src = await srepo.create_manual(
                    Source(
                        id=uuid.uuid4(),
                        company_id=cid_uuid,
                        category=SourceCategory.MARKET,
                        url=news_url,
                        title="UK Ed News",
                        reason_for_inclusion="Visa policy updates",
                        specificity_note="Direct",
                        recency_note="Recent",
                        credibility_note="Primary",
                        status=SourceStatus.APPROVED,
                        approved=True,
                        health_status=SourceHealthStatus.HEALTHY,
                    ),
                    canonicalize_url(news_url),
                )
                snap_text = (
                    "Official statement: UK confirmed 2-year post-study work visa stays unchanged "
                    "for graduates across all accredited universities."
                )
                await snrepo.create_snapshot(
                    Snapshot(
                        id=uuid.uuid4(),
                        source_id=src.id,
                        company_id=cid_uuid,
                        canonical_url=canonicalize_url(news_url),
                        content_hash="hash-" + slug,
                        fetched_at=datetime.now(UTC),
                        published_at=datetime.now(UTC),
                        text=snap_text,
                        raw_title="UK Visa Policy",
                        embedding=embedder.embed(snap_text),
                    )
                )

            an_resp = await client.post(f"/api/companies/{created_company_id}/signals/analyze")
            assert an_resp.status_code == 200
            assert an_resp.json()["signals_created"] == 1

            feed_resp = await client.get(
                f"/api/companies/{created_company_id}/signals?category=market&verified=true"
            )
            assert feed_resp.status_code == 200
            sigs = feed_resp.json()
            assert len(sigs) == 1
            assert sigs[0]["verified"] is True
            assert sigs[0]["priority_score"] > 0

            b_resp = await client.post(f"/api/companies/{created_company_id}/briefs/generate")
            assert b_resp.status_code == 200
            brief_body = b_resp.json()
            brief_id = brief_body["id"]
            assert len(brief_body["source_appendix"]) == 1
            assert all(it["signal_id"] == sigs[0]["id"] for it in brief_body["items"])

            # Exports: HTML, email, PDF
            for fmt, ctype in [
                ("html", "text/html"),
                ("email", "text/plain"),
                ("pdf", "application/pdf"),
            ]:
                exp = await client.get(
                    f"/api/companies/{created_company_id}/briefs/{brief_id}/export?format={fmt}"
                )
                assert exp.status_code == 200
                assert ctype in exp.headers["content-type"]
                if fmt == "pdf":
                    assert exp.content.startswith(b"%PDF")

            # Action tracking update
            acts = (await client.get(f"/api/companies/{created_company_id}/actions")).json()
            assert len(acts) == 1
            act_upd = await client.patch(
                f"/api/companies/{created_company_id}/actions/{acts[0]['id']}",
                json={"status": "done"},
            )
            assert act_upd.status_code == 200
            assert act_upd.json()["status"] == "done"
    finally:
        app.dependency_overrides.clear()
        if created_company_id:
            async with session_factory() as s:
                await s.execute(
                    delete(CompanyModel).where(CompanyModel.id == uuid.UUID(created_company_id))
                )
                await s.commit()
        await engine.dispose()
