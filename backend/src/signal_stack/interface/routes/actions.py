from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from signal_stack.domain.entities import ActionItem
from signal_stack.domain.value_objects import ActionStatus
from signal_stack.infrastructure.db.repositories import (
    PostgresActionRepository,
    PostgresCompanyRepository,
)
from signal_stack.interface.deps import get_action_repo, get_company_repo
from signal_stack.interface.schemas import ActionResponse, ActionUpdateRequest

router = APIRouter(prefix="/api/companies/{company_id}/actions", tags=["actions"])


def _action_to_response(a: ActionItem) -> ActionResponse:
    return ActionResponse(
        id=a.id,
        company_id=a.company_id,
        brief_id=a.brief_id,
        signal_id=a.signal_id,
        title=a.title,
        reason=a.reason,
        owner=a.owner,
        status=str(a.status),
        due_date=a.due_date,
    )


@router.get("", response_model=list[ActionResponse])
async def list_actions(
    company_id: UUID,
    status: str | None = Query(default=None),
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    action_repo: PostgresActionRepository = Depends(get_action_repo),
) -> list[ActionResponse]:
    company = await company_repo.get_by_id(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    actions = await action_repo.list_by_company(company_id, status=status)
    return [_action_to_response(a) for a in actions]


@router.patch("/{action_id}", response_model=ActionResponse)
async def update_action(
    company_id: UUID,
    action_id: UUID,
    payload: ActionUpdateRequest,
    action_repo: PostgresActionRepository = Depends(get_action_repo),
) -> ActionResponse:
    updated = await action_repo.update_action(
        company_id,
        action_id,
        status=ActionStatus(payload.status) if payload.status else None,
        owner=payload.owner,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return _action_to_response(updated)
