from __future__ import annotations

from collections import Counter
from urllib.parse import urlparse
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from signal_stack.application.use_cases.discovery import (
    SourceDiscoveryUseCase,
    SourceManagerUseCase,
)
from signal_stack.domain.entities import Source
from signal_stack.domain.exceptions import (
    EntityNotFoundError,
    LLMBadRequestError,
    LLMRoutingError,
    ValidationRuleError,
)
from signal_stack.domain.value_objects import SourceCategory
from signal_stack.interface.deps import get_source_discovery_use_case, get_source_manager_use_case
from signal_stack.interface.schemas import (
    BulkApproveRequest,
    DiscoveryRunResponse,
    ManualSourceCreateRequest,
    SnapshotSummaryResponse,
    SourceApprovalRequest,
    SourceListResponse,
    SourceResponse,
)

router = APIRouter(prefix="/api/companies/{company_id}/sources", tags=["sources"])


def _host_key(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _source_to_response(s: Source, duplicate_host: bool = False) -> SourceResponse:
    cat = str(s.category)
    literal_cat = cat if cat in ("customers", "competitors", "market", "internal") else "market"
    return SourceResponse(
        id=s.id,
        company_id=s.company_id,
        category=literal_cat,  # type: ignore[arg-type]
        url=s.url,
        title=s.title,
        reason_for_inclusion=s.reason_for_inclusion,
        specificity_note=s.specificity_note,
        recency_note=s.recency_note,
        credibility_note=s.credibility_note,
        status=str(s.status),
        approved=s.approved,
        health_status=str(s.health_status),
        limitation_note=s.limitation_note,
        relevance_score=s.relevance_score,
        last_checked_at=s.last_checked_at,
        last_changed_at=s.last_changed_at,
        consecutive_failures=s.consecutive_failures,
        metadata_json=s.metadata_json,
        duplicate_host_warning=duplicate_host,
    )


@router.get("", response_model=SourceListResponse)
async def list_sources(
    company_id: UUID,
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
    approved_only: bool = Query(default=False),
    use_case: SourceManagerUseCase = Depends(get_source_manager_use_case),
) -> SourceListResponse:
    try:
        all_sources = await use_case.list_sources(company_id)
        filtered = (
            await use_case.list_sources(
                company_id, category=category, status=status, approved_only=approved_only
            )
            if (category or status or approved_only)
            else all_sources
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    host_counts = Counter(_host_key(s.url) for s in all_sources)
    cat_counts: dict[str, int] = {"customers": 0, "competitors": 0, "market": 0, "internal": 0}
    competitors: set[str] = set()
    approved_count = 0
    for s in all_sources:
        c_key = str(s.category)
        cat_counts[c_key] = cat_counts.get(c_key, 0) + 1
        if s.approved:
            approved_count += 1
        comp = s.metadata_json.get("competitor_name")
        if isinstance(comp, str) and comp.strip():
            competitors.add(comp.strip())

    return SourceListResponse(
        sources=[
            _source_to_response(s, duplicate_host=host_counts[_host_key(s.url)] > 1)
            for s in filtered
        ],
        total=len(all_sources),
        approved_count=approved_count,
        category_counts=cat_counts,
        competitors_detected=sorted(competitors),
    )


@router.post("/discover", response_model=DiscoveryRunResponse)
async def discover_sources(
    company_id: UUID,
    use_case: SourceDiscoveryUseCase = Depends(get_source_discovery_use_case),
) -> DiscoveryRunResponse:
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

    return DiscoveryRunResponse(
        company_id=res.company_id,
        queries_generated=res.queries_generated,
        candidates_scanned=res.candidates_scanned,
        sources_saved=res.sources_saved,
        sources_created=res.sources_created,
        restricted_count=res.restricted_count,
        competitors_found=res.competitors_found,
        llm_provider=res.llm_provider,
        llm_model=res.llm_model,
    )


@router.post("", response_model=SourceResponse)
async def add_manual_source(
    company_id: UUID,
    payload: ManualSourceCreateRequest,
    use_case: SourceManagerUseCase = Depends(get_source_manager_use_case),
) -> SourceResponse:
    try:
        src = await use_case.add_manual_source(
            company_id,
            category=SourceCategory(payload.category),
            url=payload.url,
            title=payload.title,
            reason_for_inclusion=payload.reason_for_inclusion,
            competitor_name=payload.competitor_name,
            approved=payload.approved,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _source_to_response(src)


@router.patch("/{source_id}", response_model=SourceResponse)
async def approve_or_reject_source(
    company_id: UUID,
    source_id: UUID,
    payload: SourceApprovalRequest,
    use_case: SourceManagerUseCase = Depends(get_source_manager_use_case),
) -> SourceResponse:
    try:
        src = await use_case.set_approval(company_id, source_id, approved=payload.approved)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _source_to_response(src)


@router.post("/bulk-approve")
async def bulk_approve_sources(
    company_id: UUID,
    payload: BulkApproveRequest,
    use_case: SourceManagerUseCase = Depends(get_source_manager_use_case),
) -> dict[str, int]:
    try:
        updated = await use_case.bulk_approve(company_id, payload.source_ids)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"approved": updated}


@router.delete("/{source_id}")
async def delete_source(
    company_id: UUID,
    source_id: UUID,
    use_case: SourceManagerUseCase = Depends(get_source_manager_use_case),
) -> dict[str, bool]:
    try:
        await use_case.delete_source(company_id, source_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"deleted": True}


@router.get("/{source_id}/history", response_model=list[SnapshotSummaryResponse])
async def get_source_history(
    company_id: UUID,
    source_id: UUID,
    use_case: SourceManagerUseCase = Depends(get_source_manager_use_case),
) -> list[SnapshotSummaryResponse]:
    try:
        snapshots = await use_case.get_history(company_id, source_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [
        SnapshotSummaryResponse(
            id=sn.id,
            source_id=sn.source_id,
            canonical_url=sn.canonical_url,
            content_hash=sn.content_hash,
            fetched_at=sn.fetched_at,
            raw_title=sn.raw_title,
            chars=len(sn.text),
        )
        for sn in snapshots
    ]
