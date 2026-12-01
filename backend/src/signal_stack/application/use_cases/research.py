from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

from signal_stack.application.schemas.llm_outputs import ProfileExtractionSchema
from signal_stack.domain.entities import Company, ProfileFact
from signal_stack.domain.exceptions import EntityNotFoundError, ValidationRuleError
from signal_stack.domain.ports import (
    CompanyRepositoryPort,
    FetchedPage,
    LLMRouterPort,
    ProfileFactRepositoryPort,
    SearchPort,
    SearchResult,
    WebCrawlerPort,
)
from signal_stack.domain.value_objects import FactType, LLMTask


@dataclass(frozen=True)
class ResearchResult:
    company: Company
    facts: list[ProfileFact]
    crawled_pages: list[FetchedPage]
    search_results: list[SearchResult]
    llm_provider: str
    llm_model: str


class ResearchCompanyUseCase:
    """Crawls the company site + public web and extracts verified vs assumption facts."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        fact_repo: ProfileFactRepositoryPort,
        crawler: WebCrawlerPort,
        search: SearchPort,
        llm_router: LLMRouterPort,
    ) -> None:
        self._company_repo = company_repo
        self._fact_repo = fact_repo
        self._crawler = crawler
        self._search = search
        self._llm = llm_router

    async def execute(self, company_id: UUID, max_pages: int = 5) -> ResearchResult:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")

        pages = await self._crawler.crawl_company_site(company.website_url, max_pages=max_pages)
        search_results = await self._search.search(
            f'"{company.name}" OR "{company.website_url}"', max_results=6
        )

        allowed_urls: set[str] = set()
        site_evidence_blocks: list[str] = []
        for p in pages:
            if p.text:
                allowed_urls.add(p.url)
                allowed_urls.add(p.canonical_url)
                site_evidence_blocks.append(
                    f"[SITE PAGE] URL: {p.url}\nTITLE: {p.title}\nCONTENT:\n{p.text[:3500]}"
                )
            elif p.blocked_reason:
                site_evidence_blocks.append(
                    f"[BLOCKED PAGE] URL: {p.url}\nREASON: {p.blocked_reason}"
                )

        search_blocks: list[str] = []
        for s in search_results:
            allowed_urls.add(s.url)
            search_blocks.append(
                f"[PUBLIC SEARCH] URL: {s.url}\nTITLE: {s.title}\nSNIPPET: {s.snippet}"
            )

        if not any(p.text for p in pages) and not search_results:
            raise ValidationRuleError(
                "Could not collect any readable pages or public search results for this company."
            )

        prompt = (
            f"Company Name: {company.name}\n"
            f"Website: {company.website_url}\n\n"
            "Analyze ONLY the collected evidence below and produce a structured company profile.\n"
            "Rules:\n"
            "1. Extract 6 to 12 concise facts covering: product/offering, target customers, "
            "business model/pricing, geography/markets, key value proposition, and market segment.\n"
            "2. Tag a fact as 'verified' ONLY when directly supported by one of the URLs below, "
            "and include that exact source_url and a short verbatim evidence_snippet.\n"
            "3. Tag inferences or unconfirmed positioning as 'assumption' with source_url=null.\n"
            "4. Never invent URLs or facts absent from the evidence.\n\n"
            "COLLECTED EVIDENCE:\n"
            + "\n\n---\n\n".join(site_evidence_blocks + search_blocks)
        )

        llm_res = await self._llm.complete_structured(
            task=LLMTask.EXTRACT,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a factual company intelligence researcher. "
                        "Strictly separate verified facts (with exact source_url and snippet) "
                        "from unverified assumptions."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            schema=ProfileExtractionSchema,
        )

        updated_company = await self._company_repo.update_profile_meta(
            company.id,
            summary=llm_res.data.summary,
            industry=llm_res.data.industry,
        )

        normalized_facts: list[ProfileFact] = []
        for item in llm_res.data.facts:
            is_verified = (
                item.fact_type == "verified"
                and item.source_url is not None
                and item.source_url.strip() in allowed_urls
                and bool((item.evidence_snippet or "").strip())
            )
            normalized_facts.append(
                ProfileFact(
                    id=uuid4(),
                    company_id=company.id,
                    key=item.key.strip(),
                    fact_text=item.fact_text.strip(),
                    fact_type=FactType.VERIFIED if is_verified else FactType.ASSUMPTION,
                    source_url=item.source_url.strip() if is_verified and item.source_url else None,
                    evidence_snippet=(
                        item.evidence_snippet.strip()
                        if is_verified and item.evidence_snippet
                        else None
                    ),
                    editable=True,
                )
            )

        stored_facts = await self._fact_repo.replace_auto_facts(company.id, normalized_facts)

        return ResearchResult(
            company=updated_company,
            facts=stored_facts,
            crawled_pages=pages,
            search_results=search_results,
            llm_provider=llm_res.provider,
            llm_model=llm_res.model,
        )
