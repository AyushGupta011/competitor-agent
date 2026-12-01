from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from signal_stack.application.use_cases.interview import AdaptiveInterviewUseCase, InterviewState
from signal_stack.domain.entities import InterviewTurn
from signal_stack.domain.exceptions import (
    EntityNotFoundError,
    LLMBadRequestError,
    LLMRoutingError,
    ValidationRuleError,
)
from signal_stack.interface.deps import get_interview_use_case
from signal_stack.interface.schemas import (
    InterviewAnswerRequest,
    InterviewStateResponse,
    InterviewTurnResponse,
)

router = APIRouter(prefix="/api/companies/{company_id}/interview", tags=["interview"])


def _turn_to_response(t: InterviewTurn) -> InterviewTurnResponse:
    return InterviewTurnResponse(
        id=t.id,
        company_id=t.company_id,
        turn_number=t.turn_number,
        question=t.question,
        answer=t.answer,
        skipped=t.skipped,
        follow_up_of=t.follow_up_of,
        rationale=t.rationale,
        editable=t.editable,
    )


def _state_to_response(
    state: InterviewState,
    provider: str | None = None,
    model: str | None = None,
) -> InterviewStateResponse:
    return InterviewStateResponse(
        company_id=state.company_id,
        turns=[_turn_to_response(t) for t in state.turns],
        answered_count=state.answered_count,
        skipped_count=state.skipped_count,
        total_target=state.total_target,
        completed=state.completed,
        pending_turn=_turn_to_response(state.pending_turn) if state.pending_turn else None,
        llm_provider=provider,
        llm_model=model,
    )


@router.get("", response_model=InterviewStateResponse)
async def get_interview_state(
    company_id: UUID,
    use_case: AdaptiveInterviewUseCase = Depends(get_interview_use_case),
) -> InterviewStateResponse:
    try:
        state = await use_case.get_state(company_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _state_to_response(state)


@router.post("/next", response_model=InterviewStateResponse)
async def next_interview_question(
    company_id: UUID,
    use_case: AdaptiveInterviewUseCase = Depends(get_interview_use_case),
) -> InterviewStateResponse:
    try:
        state, provider, model = await use_case.generate_next_question(company_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMBadRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMRoutingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return _state_to_response(state, provider=provider, model=model)


@router.post("/turns/{turn_id}/answer", response_model=InterviewStateResponse)
async def answer_interview_turn(
    company_id: UUID,
    turn_id: UUID,
    payload: InterviewAnswerRequest,
    use_case: AdaptiveInterviewUseCase = Depends(get_interview_use_case),
) -> InterviewStateResponse:
    try:
        state = await use_case.submit_answer(
            company_id, turn_id, answer=payload.answer, skip=payload.skip
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationRuleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _state_to_response(state)


@router.patch("/turns/{turn_id}", response_model=InterviewStateResponse)
async def edit_interview_turn(
    company_id: UUID,
    turn_id: UUID,
    payload: InterviewAnswerRequest,
    use_case: AdaptiveInterviewUseCase = Depends(get_interview_use_case),
) -> InterviewStateResponse:
    try:
        state = await use_case.submit_answer(
            company_id, turn_id, answer=payload.answer, skip=payload.skip
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationRuleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _state_to_response(state)
