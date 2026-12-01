from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from signal_stack.application.schemas.llm_outputs import (
    DiscoveryQueryPlanSchema,
    SourceJustificationBatchSchema,
)
from signal_stack.application.use_cases.discovery import SourceDiscoveryUseCase
from signal_stack.domain.entities import Company, InterviewTurn, ProfileFact, Snapshot, Source
from signal_stack.domain.ports import (
    FetchedPage,
    LLMAttemptLog,
    LLMResult,
    SearchResult,
)
from signal_stack.domain.value_objects import (
    FactType,
    LLMTask,
    SourceHealthStatus,
)
from signal_stack.infrastructure.crawling.fetcher import canonicalize_url
from signal_stack.infrastructure.crawling.restrictions import check_restricted_domain


def test_restricted_domains_record_limitation() -> None:
    assert check_restricted_domain("https://in.linkedin.com/school/meetuniversity/") is not None
    assert check_restricted_domain("https://www.g2.com/products/example/reviews") is not None
    assert check_restricted_domain("https://www.meetuniversity.com/about") is None


async def test_discovery_saves_20_plus_justified_sources_and_drops_hallucinated_urls() -> None:
    cid = uuid4()
    company = Company(
        id=cid,
        name="MeetUniversity",
        website_url="https://www.meetuniversity.com",
        industry="Study Abroad / EdTech",
        summary="Connects international students with global universities.",
    )

    class _FakeCompanyRepo:
        async def create_or_get(self, name: str, website_url: str) -> tuple[Company, bool]:
            return company, False

        async def get_by_id(self, company_id: UUID) -> Company | None:
            return company if company_id == cid else None

        async def list_all(self) -> list[Company]:
            return [company]

        async def update_profile_meta(self, company_id: UUID, **kwargs: object) -> Company:
            return company

    class _FakeFactRepo:
        async def list_by_company(self, company_id: UUID) -> list[ProfileFact]:
            return [
                ProfileFact(
                    id=uuid4(),
                    company_id=cid,
                    key="customers",
                    fact_text="Indian students seeking UK/US/Canada admissions.",
                    fact_type=FactType.VERIFIED,
                    source_url="https://www.meetuniversity.com/about",
                )
            ]

        async def replace_auto_facts(self, *a: object, **kw: object) -> list[ProfileFact]:
            return []

        async def create_fact(self, fact: ProfileFact) -> ProfileFact:
            return fact

        async def update_fact(self, *a: object, **kw: object) -> ProfileFact | None:
            return None

        async def delete_fact(self, *a: object) -> bool:
            return True

    class _FakeInterviewRepo:
        async def list_turns(self, company_id: UUID) -> list[InterviewTurn]:
            return [
                InterviewTurn(
                    id=uuid4(),
                    company_id=cid,
                    turn_number=1,
                    question="Who are your biggest competitors?",
                    answer="Leverage Edu, IDP, Yocket, Shiksha Study Abroad, ApplyBoard, UpGrad Abroad.",
                )
            ]

        async def create_turn(self, turn: InterviewTurn) -> InterviewTurn:
            return turn

        async def get_turn(self, *a: object) -> InterviewTurn | None:
            return None

        async def update_turn_answer(self, *a: object, **kw: object) -> InterviewTurn | None:
            return None

    class _MemSourceRepo:
        def __init__(self) -> None:
            self.items: dict[str, Source] = {}

        async def list_by_company(self, *a: object, **kw: object) -> list[Source]:
            return list(self.items.values())

        async def get_by_id(self, company_id: UUID, source_id: UUID) -> Source | None:
            return next((s for s in self.items.values() if s.id == source_id), None)

        async def upsert_discovered(
            self, source: Source, canonical_url: str
        ) -> tuple[Source, bool]:
            created = canonical_url not in self.items
            self.items[canonical_url] = source
            return source, created

        async def create_manual(self, source: Source, canonical_url: str) -> Source:
            self.items[canonical_url] = source
            return source

        async def update_approval_or_status(self, *a: object, **kw: object) -> Source | None:
            return None

        async def bulk_approve(self, *a: object) -> int:
            return 0

        async def delete_source(self, *a: object) -> bool:
            return True

        async def list_snapshots_for_source(self, *a: object, **kw: object) -> list[Snapshot]:
            return []

    class _FakeCrawler:
        async def fetch_page(self, url: str) -> FetchedPage:
            return FetchedPage(url=url, canonical_url=url, status_code=200, title="Home", text="ok")

        async def crawl_company_site(self, root_url: str, max_pages: int = 5) -> list[FetchedPage]:
            return [
                FetchedPage(
                    url=f"https://www.meetuniversity.com/p{i}",
                    canonical_url=f"https://www.meetuniversity.com/p{i}",
                    status_code=200,
                    title=f"MeetUniversity Page {i}",
                    text="Study abroad platform content.",
                )
                for i in range(1, 4)
            ]

    # Build 20+ real-looking search candidates across categories + 1 restricted LinkedIn URL
    def _build_results() -> list[SearchResult]:
        urls = [
            ("https://www.idp.com/india/blog/", "IDP India Blog"),
            ("https://www.leverageedu.com/blog/", "Leverage Edu Blog"),
            ("https://yocket.com/blog", "Yocket Blog"),
            ("https://www.applyboard.com/blog", "ApplyBoard Blog"),
            ("https://studyabroad.shiksha.com/news", "Shiksha Study Abroad News"),
            ("https://www.upgradabroad.com/articles/", "UpGrad Abroad Articles"),
            ("https://thepienews.com/", "The PIE News"),
            ("https://icef.com/monitor/", "ICEF Monitor"),
            ("https://monitor.icef.com/feed/", "ICEF Monitor RSS"),
            ("https://www.studyinternational.com/news/", "Study International"),
            ("https://www.reddit.com/r/Indian_Academia/", "r/Indian_Academia"),
            ("https://www.reddit.com/r/studyAbroad/", "r/studyAbroad"),
            ("https://www.ukcisa.org.uk/Information--Advice", "UKCISA Student Visa Updates"),
            ("https://www.canada.ca/en/immigration-refugees-citizenship/news.html", "IRCC News"),
            ("https://in.linkedin.com/school/meetuniversity/", "MeetUniversity LinkedIn"),
            ("https://entrackr.com/tag/edtech/", "Entrackr EdTech"),
            ("https://inc42.com/industry/edtech/", "Inc42 EdTech"),
            ("https://yourstory.com/category/edtech", "YourStory EdTech"),
            ("https://www.mastersportal.com/articles/", "Mastersportal"),
            ("https://www.hotcoursesabroad.com/study-abroad-news/", "Hotcourses Abroad"),
        ]
        return [SearchResult(title=t, url=u, snippet=f"Relevant info from {t}") for u, t in urls]

    class _FakeSearch:
        def __init__(self) -> None:
            self.called_queries: list[str] = []
            self._pool = _build_results()

        async def search(self, query: str, max_results: int = 8) -> list[SearchResult]:
            self.called_queries.append(query)
            idx = len(self.called_queries) - 1
            chunk = self._pool[(idx * 3) % len(self._pool) :] + self._pool[: (idx * 3) % len(self._pool)]
            return chunk[:max_results]

    class _FakeProbe:
        def canonicalize(self, url: str) -> str:
            return canonicalize_url(url)

        async def probe_health(self, url: str) -> tuple[SourceHealthStatus, str | None]:
            reason = check_restricted_domain(url)
            if reason:
                return SourceHealthStatus.BLOCKED_LEGAL_OR_PAYWALL, reason
            return SourceHealthStatus.HEALTHY, None

        def build_google_news_rss(self, query: str) -> str:
            return f"https://news.google.com/rss/search?q={query.replace(' ', '+')}"

        def build_hn_algolia_feed(self, query: str) -> str:
            return f"https://hn.algolia.com/api/v1/search_by_date?query={query.replace(' ', '+')}"

    competitor_domains = {
        "idp.com": "IDP",
        "leverageedu.com": "Leverage Edu",
        "yocket.com": "Yocket",
        "applyboard.com": "ApplyBoard",
        "shiksha.com": "Shiksha Study Abroad",
        "upgradabroad.com": "UpGrad Abroad",
    }

    class _FakeLLM:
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
                        "customers_queries": ["indian study abroad student forum", "study abroad counseling reviews"],
                        "competitors_queries": ["Leverage Edu blog", "IDP India news", "Yocket ApplyBoard"],
                        "market_queries": ["international student visa policy news", "global edtech news"],
                        "internal_queries": ["MeetUniversity blog"],
                        "news_rss_topics": ["study abroad India", "international student visa"],
                        "hn_topics": ["edtech"],
                    }
                )
            elif schema is SourceJustificationBatchSchema:
                user_msg = messages[-1]["content"]
                items = []
                for line in user_msg.splitlines():
                    if line.startswith("- URL: "):
                        u = line.removeprefix("- URL: ").strip()
                        comp_name = next(
                            (name for dom, name in competitor_domains.items() if dom in u), None
                        )
                        cat = (
                            "competitors"
                            if comp_name
                            else "internal"
                            if "meetuniversity.com" in u
                            else "customers"
                            if ("reddit.com" in u or "ukcisa" in u)
                            else "market"
                        )
                        items.append(
                            {
                                "url": u,
                                "title": u,
                                "category": cat,
                                "keep": True,
                                "competitor_name": comp_name,
                                "reason_for_inclusion": f"Monitors {cat} developments relevant to MeetUniversity.",
                                "specificity_note": "Directly targets international student admissions.",
                                "recency_note": "Active publication or live feed.",
                                "credibility_note": "Primary publisher or sector source.",
                                "relevance_score": 0.85,
                            }
                        )
                # Inject one hallucinated URL to verify anti-hallucination filter drops it
                items.append(
                    {
                        "url": "https://hallucinated.example.com/fake",
                        "title": "Fake",
                        "category": "market",
                        "keep": True,
                        "competitor_name": None,
                        "reason_for_inclusion": "Invented by model.",
                        "specificity_note": "Fake.",
                        "recency_note": "Fake.",
                        "credibility_note": "Fake.",
                        "relevance_score": 0.9,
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
                attempts=[LLMAttemptLog("gemini", "gemini/gemini-2.5-flash", "success", 10)],
            )

    source_repo = _MemSourceRepo()
    uc = SourceDiscoveryUseCase(
        company_repo=_FakeCompanyRepo(),
        fact_repo=_FakeFactRepo(),
        interview_repo=_FakeInterviewRepo(),
        source_repo=source_repo,
        crawler=_FakeCrawler(),
        search=_FakeSearch(),
        probe=_FakeProbe(),
        llm_router=_FakeLLM(),
    )

    res = await uc.execute(cid)
    assert res.sources_saved >= 20
    assert len(res.competitors_found) >= 5
    assert res.restricted_count >= 1
    assert "https://hallucinated.example.com/fake" not in source_repo.items

    li = source_repo.items.get("https://in.linkedin.com/school/meetuniversity")
    assert li is not None
    assert li.health_status == SourceHealthStatus.BLOCKED_LEGAL_OR_PAYWALL
    assert li.limitation_note is not None
