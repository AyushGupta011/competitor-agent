from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from signal_stack.application.use_cases.research import ResearchCompanyUseCase
from signal_stack.domain.entities import Company
from signal_stack.domain.exceptions import (
    EntityNotFoundError,
    LLMBadRequestError,
    LLMRoutingError,
    ValidationRuleError,
)
from signal_stack.infrastructure.db.repositories import PostgresCompanyRepository
from signal_stack.interface.deps import get_company_repo, get_research_use_case
from signal_stack.interface.schemas import (
    CompanyCreateRequest,
    CompanyCreateResponse,
    CompanyResponse,
    CrawledPageSummary,
    ResearchRunResponse,
)

router = APIRouter(prefix="/api/companies", tags=["companies"])


def company_to_response(c: Company) -> CompanyResponse:
    return CompanyResponse(
        id=c.id,
        name=c.name,
        website_url=c.website_url,
        summary=c.summary,
        industry=c.industry,
        context_version=c.context_version,
        settings=c.settings,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


@router.post("", response_model=CompanyCreateResponse)
async def create_or_get_company(
    payload: CompanyCreateRequest,
    repo: PostgresCompanyRepository = Depends(get_company_repo),
) -> CompanyCreateResponse:
    company, created = await repo.create_or_get(payload.name, payload.website_url)
    return CompanyCreateResponse(company=company_to_response(company), created=created)


@router.get("", response_model=list[CompanyResponse])
async def list_companies(
    repo: PostgresCompanyRepository = Depends(get_company_repo),
) -> list[CompanyResponse]:
    companies = await repo.list_all()
    return [company_to_response(c) for c in companies]


@router.get("/{company_id}", response_model=CompanyResponse)
async def get_company(
    company_id: UUID,
    repo: PostgresCompanyRepository = Depends(get_company_repo),
) -> CompanyResponse:
    company = await repo.get_by_id(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    return company_to_response(company)


@router.post("/{company_id}/research", response_model=ResearchRunResponse)
async def run_company_research(
    company_id: UUID,
    use_case: ResearchCompanyUseCase = Depends(get_research_use_case),
) -> ResearchRunResponse:
    try:
        res = await use_case.execute(company_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationRuleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMBadRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMRoutingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    verified_count = sum(1 for f in res.facts if str(f.fact_type) == "verified")
    assumption_count = len(res.facts) - verified_count
    return ResearchRunResponse(
        company=company_to_response(res.company),
        verified_count=verified_count,
        assumption_count=assumption_count,
        crawled_pages=[
            CrawledPageSummary(
                url=p.url,
                status_code=p.status_code,
                title=p.title,
                chars_extracted=len(p.text),
                blocked_reason=p.blocked_reason,
                error=p.error,
            )
            for p in res.crawled_pages
        ],
        search_results_count=len(res.search_results),
        llm_provider=res.llm_provider,
        llm_model=res.llm_model,
    )
