from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from signal_stack.application.use_cases.profile import CompanyProfileUseCase
from signal_stack.domain.entities import ProfileFact
from signal_stack.domain.exceptions import EntityNotFoundError, ValidationRuleError
from signal_stack.domain.value_objects import FactType
from signal_stack.interface.deps import get_profile_use_case
from signal_stack.interface.routes.companies import company_to_response
from signal_stack.interface.schemas import (
    CompanyProfileResponse,
    CompanyResponse,
    FactCreateRequest,
    FactUpdateRequest,
    ProfileFactResponse,
    ProfileMetaUpdateRequest,
)

router = APIRouter(prefix="/api/companies/{company_id}/profile", tags=["profile"])


def _fact_to_response(f: ProfileFact) -> ProfileFactResponse:
    fact_type = "verified" if str(f.fact_type) == "verified" else "assumption"
    return ProfileFactResponse(
        id=f.id,
        company_id=f.company_id,
        key=f.key,
        fact_text=f.fact_text,
        fact_type=fact_type,
        source_url=f.source_url,
        evidence_snippet=f.evidence_snippet,
        editable=f.editable,
    )


@router.get("", response_model=CompanyProfileResponse)
async def get_profile(
    company_id: UUID,
    use_case: CompanyProfileUseCase = Depends(get_profile_use_case),
) -> CompanyProfileResponse:
    try:
        company, facts = await use_case.get_profile(company_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    verified = [_fact_to_response(f) for f in facts if str(f.fact_type) == "verified"]
    assumptions = [_fact_to_response(f) for f in facts if str(f.fact_type) != "verified"]
    return CompanyProfileResponse(
        company=company_to_response(company),
        verified_facts=verified,
        assumptions=assumptions,
    )


@router.patch("", response_model=CompanyResponse)
async def update_profile_meta(
    company_id: UUID,
    payload: ProfileMetaUpdateRequest,
    use_case: CompanyProfileUseCase = Depends(get_profile_use_case),
) -> CompanyResponse:
    try:
        updated = await use_case.update_company_meta(
            company_id,
            name=payload.name,
            summary=payload.summary,
            industry=payload.industry,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return company_to_response(updated)


@router.post("/facts", response_model=ProfileFactResponse)
async def add_profile_fact(
    company_id: UUID,
    payload: FactCreateRequest,
    use_case: CompanyProfileUseCase = Depends(get_profile_use_case),
) -> ProfileFactResponse:
    try:
        fact = await use_case.add_fact(
            company_id,
            key=payload.key,
            fact_text=payload.fact_text,
            fact_type=FactType(payload.fact_type),
            source_url=payload.source_url,
            evidence_snippet=payload.evidence_snippet,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationRuleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _fact_to_response(fact)


@router.patch("/facts/{fact_id}", response_model=ProfileFactResponse)
async def update_profile_fact(
    company_id: UUID,
    fact_id: UUID,
    payload: FactUpdateRequest,
    use_case: CompanyProfileUseCase = Depends(get_profile_use_case),
) -> ProfileFactResponse:
    try:
        fact = await use_case.update_fact(
            company_id,
            fact_id,
            key=payload.key,
            fact_text=payload.fact_text,
            fact_type=FactType(payload.fact_type) if payload.fact_type else None,
            source_url=payload.source_url,
            evidence_snippet=payload.evidence_snippet,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationRuleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _fact_to_response(fact)


@router.delete("/facts/{fact_id}")
async def delete_profile_fact(
    company_id: UUID,
    fact_id: UUID,
    use_case: CompanyProfileUseCase = Depends(get_profile_use_case),
) -> dict[str, bool]:
    try:
        await use_case.delete_fact(company_id, fact_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"deleted": True}
