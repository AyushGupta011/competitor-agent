from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx

from signal_stack.application.schemas.llm_outputs import ProfileExtractionSchema
from signal_stack.application.use_cases.research import ResearchCompanyUseCase
from signal_stack.domain.entities import Company, ProfileFact
from signal_stack.domain.ports import FetchedPage, LLMAttemptLog, LLMResult, SearchResult
from signal_stack.domain.value_objects import FactType, LLMTask
from signal_stack.infrastructure.crawling.fetcher import PoliteWebFetcher, canonicalize_url
from signal_stack.infrastructure.crawling.robots import RobotsTxtChecker


def test_canonicalize_url_strips_utm_and_trailing_slash() -> None:
    assert (
        canonicalize_url("https://www.MeetUniversity.com/about/?utm_source=x&ref=y#top")
        == "https://www.meetuniversity.com/about"
    )
    assert canonicalize_url("meetuniversity.com") == "https://meetuniversity.com/"


async def test_robots_txt_disallow_respected() -> None:
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private\n")
        return httpx.Response(200, text="<html><body>Secret</body></html>")

    transport = httpx.MockTransport(handler)
    checker = RobotsTxtChecker()

    async with httpx.AsyncClient(transport=transport) as client:
        allowed_priv, _, reason = await checker.can_fetch(
            client, "https://example.com/private/data"
        )
        allowed_pub, _, _ = await checker.can_fetch(client, "https://example.com/about")

    assert allowed_priv is False
    assert reason == "disallowed_by_robots_txt"
    assert allowed_pub is True
    assert requested_urls == ["https://example.com/robots.txt"]


async def test_research_downgrades_hallucinated_source_url_to_assumption() -> None:
    cid = uuid4()
    company = Company(
        id=cid,
        name="MeetUniversity",
        website_url="https://www.meetuniversity.com",
        created_at=datetime.now(UTC),
    )

    class _FakeCompanyRepo:
        async def create_or_get(self, name: str, website_url: str) -> tuple[Company, bool]:
            return company, False

        async def get_by_id(self, company_id: UUID) -> Company | None:
            return company if company_id == cid else None

        async def list_all(self) -> list[Company]:
            return [company]

        async def update_profile_meta(self, company_id: UUID, **kwargs: object) -> Company:
            company.summary = str(kwargs.get("summary") or "")
            company.industry = str(kwargs.get("industry") or "")
            return company

    class _FakeFactRepo:
        def __init__(self) -> None:
            self.saved: list[ProfileFact] = []

        async def list_by_company(self, company_id: UUID) -> list[ProfileFact]:
            return self.saved

        async def replace_auto_facts(
            self, company_id: UUID, facts: list[ProfileFact]
        ) -> list[ProfileFact]:
            self.saved = facts
            return facts

        async def create_fact(self, fact: ProfileFact) -> ProfileFact:
            return fact

        async def update_fact(self, *args: object, **kwargs: object) -> ProfileFact | None:
            return None

        async def delete_fact(self, *args: object) -> bool:
            return True

    class _FakeCrawler:
        async def fetch_page(self, url: str) -> FetchedPage:
            return FetchedPage(
                url=url,
                canonical_url=url,
                status_code=200,
                title="MeetUniversity",
                text="Study abroad platform connecting students with global universities.",
            )

        async def crawl_company_site(self, root_url: str, max_pages: int = 5) -> list[FetchedPage]:
            return [await self.fetch_page("https://www.meetuniversity.com/")]

    class _FakeSearch:
        async def search(self, query: str, max_results: int = 8) -> list[SearchResult]:
            return []

    class _FakeLLM:
        async def complete_structured(
            self,
            task: LLMTask,
            messages: list[dict[str, str]],
            schema: type[ProfileExtractionSchema],
            bypass_cache: bool = False,
        ) -> LLMResult[ProfileExtractionSchema]:
            parsed = schema.model_validate(
                {
                    "industry": "EdTech / Study Abroad",
                    "summary": "Connects aspiring students with international universities.",
                    "facts": [
                        {
                            "key": "offering",
                            "fact_text": "Provides study abroad counseling and university search.",
                            "fact_type": "verified",
                            "source_url": "https://www.meetuniversity.com/",
                            "evidence_snippet": "Study abroad platform connecting students",
                        },
                        {
                            "key": "revenue",
                            "fact_text": "Generates $10M ARR.",
                            "fact_type": "verified",
                            "source_url": "https://invented-url.example/not-crawled",
                            "evidence_snippet": "fake",
                        },
                    ],
                }
            )
            return LLMResult(
                data=parsed,
                provider="gemini",
                model="gemini/gemini-2.5-flash-lite",
                cached=False,
                attempts=[LLMAttemptLog("gemini", "gemini/gemini-2.5-flash-lite", "success", 12)],
            )

    fact_repo = _FakeFactRepo()
    uc = ResearchCompanyUseCase(
        company_repo=_FakeCompanyRepo(),
        fact_repo=fact_repo,
        crawler=_FakeCrawler(),
        search=_FakeSearch(),
        llm_router=_FakeLLM(),
    )

    res = await uc.execute(cid)
    assert len(res.facts) == 2
    by_key = {f.key: f for f in res.facts}
    assert by_key["offering"].fact_type == FactType.VERIFIED
    assert by_key["offering"].source_url == "https://www.meetuniversity.com/"
    # Invented source URL must be downgraded to assumption
    assert by_key["revenue"].fact_type == FactType.ASSUMPTION
    assert by_key["revenue"].source_url is None


def test_polite_web_fetcher_instantiation() -> None:
    fetcher = PoliteWebFetcher(min_host_delay_seconds=0.1)
    assert fetcher is not None
