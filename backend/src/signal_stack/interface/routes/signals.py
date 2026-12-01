from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from signal_stack.application.use_cases.analysis import AnalyzeSnapshotsUseCase
from signal_stack.domain.entities import Signal
from signal_stack.domain.exceptions import (
    EntityNotFoundError,
    LLMBadRequestError,
    LLMRoutingError,
)
from signal_stack.infrastructure.db.repositories import (
    PostgresCompanyRepository,
    PostgresSignalRepository,
)
from signal_stack.interface.deps import get_analyze_use_case, get_company_repo, get_signal_repo
from signal_stack.interface.schemas import (
    AnalyzeRunResponse,
    PriorityBreakdownResponse,
    SignalResponse,
    SignalScoresResponse,
)

router = APIRouter(prefix="/api/companies/{company_id}/signals", tags=["signals"])


def _signal_to_response(s: Signal) -> SignalResponse:
    bd = s.score_breakdown
    return SignalResponse(
        id=s.id,
        company_id=s.company_id,
        source_id=s.source_id,
        snapshot_id=s.snapshot_id,
        what_happened=s.what_happened,
        published_at_text=s.published_at_text,
        discovered_at=s.discovered_at,
        source_url=s.source_url,
        source_name=s.source_name,
        evidence_snippet=s.evidence_snippet,
        interpretation=s.interpretation,
        category=str(s.category),
        impact_type=str(s.impact_type),
        urgency=str(s.urgency),
        affected_business_area=s.affected_business_area,
        verified=s.verified,
        scores=SignalScoresResponse(
            source_reliability=s.scores.source_reliability,
            evidence_strength=s.scores.evidence_strength,
            strategic_relevance=s.scores.strategic_relevance,
        ),
        priority_score=s.priority_score,
        score_breakdown=PriorityBreakdownResponse(
            relevance_component=bd.relevance_component,
            impact_component=bd.impact_component,
            urgency_component=bd.urgency_component,
            credibility_component=bd.credibility_component,
            recency_component=bd.recency_component,
            novelty_component=bd.novelty_component,
            weights=bd.weights,
            explanation=bd.explanation,
        ),
        suggested_action=s.suggested_action,
        llm_provider=s.llm_provider,
        llm_model=s.llm_model,
    )


@router.post("/analyze", response_model=AnalyzeRunResponse)
async def analyze_unanalyzed_snapshots(
    company_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    use_case: AnalyzeSnapshotsUseCase = Depends(get_analyze_use_case),
) -> AnalyzeRunResponse:
    try:
        res = await use_case.execute(company_id, limit=limit)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMBadRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMRoutingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return AnalyzeRunResponse(
        company_id=res.company_id,
        snapshots_processed=res.snapshots_processed,
        signals_created=res.signals_created,
        duplicates_skipped=res.duplicates_skipped,
        llm_provider=res.llm_provider,
        llm_model=res.llm_model,
    )


@router.get("", response_model=list[SignalResponse])
async def list_signals(
    company_id: UUID,
    category: str | None = Query(default=None),
    impact_type: str | None = Query(default=None),
    verified: bool | None = Query(default=None),
    min_relevance: float | None = Query(default=None, ge=0.0, le=1.0),
    competitor: str | None = Query(default=None),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    signal_repo: PostgresSignalRepository = Depends(get_signal_repo),
) -> list[SignalResponse]:
    company = await company_repo.get_by_id(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    signals = await signal_repo.list_by_company(
        company_id,
        category=category,
        impact_type=impact_type,
        verified=verified,
        min_relevance=min_relevance,
        competitor=competitor,
        since=since,
        until=until,
        limit=limit,
    )
    return [_signal_to_response(s) for s in signals]
