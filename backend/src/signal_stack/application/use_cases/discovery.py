from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse
from uuid import UUID, uuid4

from signal_stack.application.schemas.llm_outputs import (
    DiscoveryQueryPlanSchema,
    SourceJustificationBatchSchema,
)
from signal_stack.domain.entities import Company, InterviewTurn, ProfileFact, Snapshot, Source
from signal_stack.domain.exceptions import EntityNotFoundError, ValidationRuleError
from signal_stack.domain.ports import (
    CompanyRepositoryPort,
    InterviewRepositoryPort,
    LLMRouterPort,
    ProfileFactRepositoryPort,
    SearchPort,
    SourceProbePort,
    SourceRepositoryPort,
    WebCrawlerPort,
)
from signal_stack.domain.value_objects import (
    LLMTask,
    SourceCategory,
    SourceHealthStatus,
    SourceStatus,
)


@dataclass(frozen=True)
class _CandidateRecord:
    url: str
    canonical_url: str
    title: str
    snippet: str
    suggested_category: SourceCategory
    source_kind: str


@dataclass(frozen=True)
class DiscoveryRunResult:
    company_id: UUID
    queries_generated: dict[str, list[str]]
    candidates_scanned: int
    sources_saved: int
    sources_created: int
    restricted_count: int
    competitors_found: list[str]
    llm_provider: str
    llm_model: str


def _build_company_context_block(
    company: Company,
    facts: list[ProfileFact],
    turns: list[InterviewTurn],
) -> str:
    verified = [
        f"- [{f.key}] {f.fact_text} (verified: {f.source_url})"
        for f in facts
        if str(f.fact_type) == "verified"
    ]
    assumptions = [
        f"- [{f.key}] {f.fact_text}"
        for f in facts
        if str(f.fact_type) != "verified"
    ]
    qa_lines = [
        f"Q{t.turn_number}: {t.question}\nA: {'[SKIPPED]' if t.skipped else t.answer}"
        for t in turns
        if t.answer or t.skipped
    ]
    return (
        f"Company: {company.name}\n"
        f"Website: {company.website_url}\n"
        f"Industry: {company.industry or 'unknown'}\n"
        f"Summary: {company.summary or 'Not yet researched'}\n\n"
        "Verified Profile Facts:\n"
        + ("\n".join(verified) if verified else "(none)")
        + "\n\nUnverified Assumptions:\n"
        + ("\n".join(assumptions) if assumptions else "(none)")
        + "\n\nFounder Interview Answers:\n"
        + ("\n\n".join(qa_lines) if qa_lines else "(none)")
    )


class SourceDiscoveryUseCase:
    """Generates search queries per category, discovers candidates, and justifies each source."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        fact_repo: ProfileFactRepositoryPort,
        interview_repo: InterviewRepositoryPort,
        source_repo: SourceRepositoryPort,
        crawler: WebCrawlerPort,
        search: SearchPort,
        probe: SourceProbePort,
        llm_router: LLMRouterPort,
    ) -> None:
        self._company_repo = company_repo
        self._fact_repo = fact_repo
        self._interview_repo = interview_repo
        self._source_repo = source_repo
        self._crawler = crawler
        self._search = search
        self._probe = probe
        self._llm = llm_router

    async def execute(self, company_id: UUID) -> DiscoveryRunResult:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")

        facts = await self._fact_repo.list_by_company(company_id)
        turns = await self._interview_repo.list_turns(company_id)
        context_block = _build_company_context_block(company, facts, turns)

        query_plan_res = await self._llm.complete_structured(
            task=LLMTask.ANALYZE,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Generate targeted, non-generic web search queries to discover monitorable "
                        "intelligence sources across Customers, Competitors/Substitutes, Market, "
                        "and Internal public channels for this specific company."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"{context_block}\n\n"
                        "Generate search queries for each category:\n"
                        "- customers_queries: 3-4 queries for customer discussions, buyer pain points, "
                        "communities, or reviews in this niche.\n"
                        "- competitors_queries: 4-6 queries to find 5-10 direct competitors and "
                        "substitutes (pricing, alternatives, product updates, comparisons).\n"
                        "- market_queries: 3-4 queries for industry news, regulations, macro trends, "
                        "and trade publications.\n"
                        "- internal_queries: 1-3 queries for the company's own blog, press releases, "
                        "changelog, docs, or help center.\n"
                        "- news_rss_topics: 3-5 concise Google News topic queries for ongoing alerts.\n"
                        "- hn_topics: 1-2 Hacker News search keywords if relevant."
                    ),
                },
            ],
            schema=DiscoveryQueryPlanSchema,
        )
        plan = query_plan_res.data

        candidates_by_canon: dict[str, _CandidateRecord] = {}

        def _add_candidate(
            url: str,
            title: str,
            snippet: str,
            cat: SourceCategory,
            kind: str,
        ) -> None:
            if not url.startswith(("http://", "https://")):
                return
            canon = self._probe.canonicalize(url)
            if canon not in candidates_by_canon:
                candidates_by_canon[canon] = _CandidateRecord(
                    url=url,
                    canonical_url=canon,
                    title=title or url,
                    snippet=snippet[:400],
                    suggested_category=cat,
                    source_kind=kind,
                )

        # 1. Company's own internal pages (blog, about, careers, news, etc.)
        site_pages = await self._crawler.crawl_company_site(company.website_url, max_pages=6)
        for p in site_pages:
            if p.text:
                _add_candidate(
                    p.url,
                    p.title or f"{company.name} ({urlparse(p.url).path or '/'})",
                    p.text[:250],
                    SourceCategory.INTERNAL,
                    "company_site",
                )

        # 2. Execute category search queries via DuckDuckGo
        category_queries: list[tuple[SourceCategory, list[str]]] = [
            (SourceCategory.CUSTOMERS, plan.customers_queries),
            (SourceCategory.COMPETITORS, plan.competitors_queries),
            (SourceCategory.MARKET, plan.market_queries),
            (SourceCategory.INTERNAL, plan.internal_queries),
        ]
        for cat, queries in category_queries:
            for q in queries:
                hits = await self._search.search(q, max_results=6)
                for h in hits:
                    _add_candidate(h.url, h.title, h.snippet, cat, "web_search")

        # 3. Monitorable Google News RSS & HN Algolia feeds from generated topics
        for idx, topic in enumerate(plan.news_rss_topics):
            rss_url = self._probe.build_google_news_rss(topic)
            cat = SourceCategory.COMPETITORS if idx == 0 else SourceCategory.MARKET
            _add_candidate(
                rss_url,
                f"Google News RSS: {topic}",
                f"Live Google News RSS feed tracking '{topic}'",
                cat,
                "google_news_rss",
            )

        for topic in plan.hn_topics:
            hn_url = self._probe.build_hn_algolia_feed(topic)
            _add_candidate(
                hn_url,
                f"Hacker News Algolia: {topic}",
                f"Live Hacker News API feed tracking '{topic}'",
                SourceCategory.MARKET,
                "hn_algolia",
            )

        all_candidates = list(candidates_by_canon.values())[:60]
        if not all_candidates:
            raise ValidationRuleError("No candidate URLs were returned by search or crawling.")

        # 4. Justify candidates in batches of 10 via LLM (smaller batches avoid JSON truncation)
        justified_items: list[tuple[_CandidateRecord, dict[str, Any]]] = []
        last_provider = query_plan_res.provider
        last_model = query_plan_res.model

        batch_size = 10
        for start in range(0, len(all_candidates), batch_size):
            batch = all_candidates[start : start + batch_size]
            candidate_lines = [
                (
                    f"- URL: {c.url}\n"
                    f"  SuggestedCategory: {c.suggested_category}\n"
                    f"  Kind: {c.source_kind}\n"
                    f"  Title: {c.title}\n"
                    f"  Snippet: {c.snippet}"
                )
                for c in batch
            ]
            just_res = await self._llm.complete_structured(
                task=LLMTask.ANALYZE,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Evaluate discovered candidate URLs as monitoring sources for the company. "
                            "Keep only genuinely relevant, specific, recent, credible sources. "
                            "Drop unrelated name collisions or spam. Never invent URLs."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"{context_block}\n\n"
                            "Evaluate each candidate below. For every kept source:\n"
                            "- Return its exact URL from the candidate list.\n"
                            "- Assign category: customers | competitors | market | internal.\n"
                            "- If category is competitors, set competitor_name to the competitor or substitute name.\n"
                            "- Explain reason_for_inclusion, specificity_note, recency_note, credibility_note.\n"
                            "- Score relevance_score from 0.0 to 1.0.\n\n"
                            "CANDIDATES:\n" + "\n".join(candidate_lines)
                        ),
                    },
                ],
                schema=SourceJustificationBatchSchema,
            )
            last_provider = just_res.provider
            last_model = just_res.model

            for item in just_res.data.sources:
                if not item.keep:
                    continue
                canon = self._probe.canonicalize(item.url)
                matched = candidates_by_canon.get(canon)
                if matched is None:
                    # Anti-hallucination: ignore URLs not present in candidate pool
                    continue
                justified_items.append((matched, item.model_dump()))

        # 5. Probe collectability (robots.txt + restricted domains) & persist
        saved_count = 0
        created_count = 0
        restricted_count = 0
        competitors_set: set[str] = set()

        for cand, meta in justified_items:
            health_status, limitation_note = await self._probe.probe_health(cand.url)
            if health_status in (
                SourceHealthStatus.BLOCKED_ROBOTS,
                SourceHealthStatus.BLOCKED_LEGAL_OR_PAYWALL,
            ):
                restricted_count += 1

            comp_name = (meta.get("competitor_name") or "").strip()
            if meta["category"] == "competitors" and comp_name:
                competitors_set.add(comp_name)

            source = Source(
                id=uuid4(),
                company_id=company_id,
                category=SourceCategory(meta["category"]),
                url=cand.url,
                title=str(meta["title"])[:500],
                reason_for_inclusion=str(meta["reason_for_inclusion"]),
                specificity_note=str(meta["specificity_note"]),
                recency_note=str(meta["recency_note"]),
                credibility_note=str(meta["credibility_note"]),
                status=SourceStatus.CANDIDATE,
                approved=False,
                health_status=health_status,
                limitation_note=limitation_note,
                relevance_score=float(meta["relevance_score"]),
                metadata_json={
                    "source_kind": cand.source_kind,
                    "competitor_name": comp_name or None,
                    "discovered_by_provider": last_provider,
                    "discovered_by_model": last_model,
                },
            )
            _, created = await self._source_repo.upsert_discovered(source, cand.canonical_url)
            saved_count += 1
            if created:
                created_count += 1

        return DiscoveryRunResult(
            company_id=company_id,
            queries_generated={
                "customers": plan.customers_queries,
                "competitors": plan.competitors_queries,
                "market": plan.market_queries,
                "internal": plan.internal_queries,
                "news_rss_topics": plan.news_rss_topics,
                "hn_topics": plan.hn_topics,
            },
            candidates_scanned=len(all_candidates),
            sources_saved=saved_count,
            sources_created=created_count,
            restricted_count=restricted_count,
            competitors_found=sorted(competitors_set),
            llm_provider=last_provider,
            llm_model=last_model,
        )


class SourceManagerUseCase:
    """CRUD, approval workflow, duplicate hints, and history for monitored sources."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        source_repo: SourceRepositoryPort,
        probe: SourceProbePort,
    ) -> None:
        self._company_repo = company_repo
        self._source_repo = source_repo
        self._probe = probe

    async def list_sources(
        self,
        company_id: UUID,
        *,
        category: str | None = None,
        status: str | None = None,
        approved_only: bool = False,
    ) -> list[Source]:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")
        return await self._source_repo.list_by_company(
            company_id, category=category, status=status, approved_only=approved_only
        )

    async def add_manual_source(
        self,
        company_id: UUID,
        *,
        category: SourceCategory,
        url: str,
        title: str,
        reason_for_inclusion: str,
        competitor_name: str | None = None,
        approved: bool = True,
    ) -> Source:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")
        canon = self._probe.canonicalize(url)
        health_status, limitation_note = await self._probe.probe_health(url)
        source = Source(
            id=uuid4(),
            company_id=company_id,
            category=category,
            url=url.strip(),
            title=title.strip() or url.strip(),
            reason_for_inclusion=reason_for_inclusion.strip(),
            specificity_note="Manually added by founder/analyst.",
            recency_note="Pending first monitor snapshot.",
            credibility_note="User-curated source.",
            status=SourceStatus.APPROVED if approved else SourceStatus.CANDIDATE,
            approved=approved,
            health_status=health_status,
            limitation_note=limitation_note,
            relevance_score=0.85,
            metadata_json={
                "source_kind": "manual",
                "competitor_name": competitor_name.strip() if competitor_name else None,
            },
        )
        return await self._source_repo.create_manual(source, canon)

    async def set_approval(
        self, company_id: UUID, source_id: UUID, *, approved: bool
    ) -> Source:
        status = SourceStatus.APPROVED if approved else SourceStatus.REJECTED
        updated = await self._source_repo.update_approval_or_status(
            company_id,
            source_id,
            approved=approved,
            status=str(status),
        )
        if updated is None:
            raise EntityNotFoundError(f"Source {source_id} not found")
        return updated

    async def bulk_approve(self, company_id: UUID, source_ids: list[UUID]) -> int:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")
        return await self._source_repo.bulk_approve(company_id, source_ids)

    async def delete_source(self, company_id: UUID, source_id: UUID) -> None:
        deleted = await self._source_repo.delete_source(company_id, source_id)
        if not deleted:
            raise EntityNotFoundError(f"Source {source_id} not found")

    async def get_history(self, company_id: UUID, source_id: UUID) -> list[Snapshot]:
        src = await self._source_repo.get_by_id(company_id, source_id)
        if src is None:
            raise EntityNotFoundError(f"Source {source_id} not found")
        return await self._source_repo.list_snapshots_for_source(company_id, source_id)
