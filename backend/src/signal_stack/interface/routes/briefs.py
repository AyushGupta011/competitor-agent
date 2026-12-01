from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from signal_stack.application.use_cases.brief import GenerateMondayBriefUseCase
from signal_stack.domain.entities import Brief, BriefItem
from signal_stack.domain.exceptions import (
    EntityNotFoundError,
    LLMBadRequestError,
    LLMRoutingError,
    ValidationRuleError,
)
from signal_stack.infrastructure.db.repositories import (
    PostgresBriefRepository,
    PostgresCompanyRepository,
)
from signal_stack.infrastructure.export.brief_exporter import (
    render_brief_email_text,
    render_brief_html,
    render_brief_pdf,
)
from signal_stack.interface.deps import get_brief_repo, get_brief_use_case, get_company_repo
from signal_stack.interface.schemas import BriefItemResponse, BriefResponse

router = APIRouter(prefix="/api/companies/{company_id}/briefs", tags=["briefs"])


def _brief_to_response(brief: Brief, items: list[BriefItem] | None = None) -> BriefResponse:
    return BriefResponse(
        id=brief.id,
        company_id=brief.company_id,
        title=brief.title,
        period_start=brief.period_start,
        period_end=brief.period_end,
        executive_summary=brief.executive_summary,
        sections=brief.sections,
        source_appendix=brief.source_appendix,
        llm_provider=brief.llm_provider,
        llm_model=brief.llm_model,
        created_at=brief.created_at,
        items=[
            BriefItemResponse(
                id=it.id,
                signal_id=it.signal_id,
                section=it.section,
                claim_text=it.claim_text,
                evidence_snippet=it.evidence_snippet,
                source_url=it.source_url,
                sort_order=it.sort_order,
            )
            for it in (items or [])
        ],
    )


@router.post("/generate", response_model=BriefResponse)
async def generate_monday_brief(
    company_id: UUID,
    days_back: int = Query(default=14, ge=1, le=90),
    use_case: GenerateMondayBriefUseCase = Depends(get_brief_use_case),
) -> BriefResponse:
    try:
        brief, items = await use_case.execute(company_id, days_back=days_back)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationRuleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMBadRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMRoutingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return _brief_to_response(brief, items)


@router.get("", response_model=list[BriefResponse])
async def list_briefs(
    company_id: UUID,
    limit: int = Query(default=20, ge=1, le=50),
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    brief_repo: PostgresBriefRepository = Depends(get_brief_repo),
) -> list[BriefResponse]:
    company = await company_repo.get_by_id(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    briefs = await brief_repo.list_by_company(company_id, limit=limit)
    return [_brief_to_response(b) for b in briefs]


@router.get("/{brief_id}", response_model=BriefResponse)
async def get_brief(
    company_id: UUID,
    brief_id: UUID,
    brief_repo: PostgresBriefRepository = Depends(get_brief_repo),
) -> BriefResponse:
    found = await brief_repo.get_by_id(company_id, brief_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Brief not found")
    brief, items = found
    return _brief_to_response(brief, items)


@router.get("/{brief_id}/export")
async def export_brief(
    company_id: UUID,
    brief_id: UUID,
    format: Literal["html", "email", "pdf"] = Query(default="html"),
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    brief_repo: PostgresBriefRepository = Depends(get_brief_repo),
) -> Response:
    company = await company_repo.get_by_id(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    found = await brief_repo.get_by_id(company_id, brief_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Brief not found")
    brief, _ = found

    if format == "html":
        return HTMLResponse(content=render_brief_html(company, brief))
    if format == "email":
        return PlainTextResponse(content=render_brief_email_text(company, brief))
    pdf_bytes = render_brief_pdf(company, brief)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="brief-{str(brief.id)[:8]}.pdf"'},
    )
