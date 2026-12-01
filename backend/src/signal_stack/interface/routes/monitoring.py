from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from signal_stack.application.use_cases.monitoring import MonitorSourcesUseCase
from signal_stack.domain.exceptions import EntityNotFoundError, ValidationRuleError
from signal_stack.infrastructure.db.repositories import PostgresSnapshotRepository
from signal_stack.infrastructure.parsing.internal_files import parse_internal_file
from signal_stack.interface.deps import get_monitor_use_case, get_snapshot_repo
from signal_stack.interface.schemas import (
    InternalUploadResponse,
    MonitorRunResponse,
    SnapshotSummaryResponse,
    SourceMonitorDetailResponse,
)

router = APIRouter(prefix="/api/companies/{company_id}", tags=["monitoring"])


@router.post("/monitor", response_model=MonitorRunResponse)
async def run_monitoring(
    company_id: UUID,
    source_id: UUID | None = Query(default=None),
    use_case: MonitorSourcesUseCase = Depends(get_monitor_use_case),
) -> MonitorRunResponse:
    try:
        res = await use_case.execute(company_id, source_id=source_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return MonitorRunResponse(
        company_id=res.company_id,
        sources_checked=res.sources_checked,
        snapshots_created=res.snapshots_created,
        duplicates_skipped=res.duplicates_skipped,
        blocked_or_failed=res.blocked_or_failed,
        details=[
            SourceMonitorDetailResponse(
                source_id=d.source_id,
                url=d.url,
                health_status=d.health_status,
                snapshots_created=d.snapshots_created,
                duplicates_skipped=d.duplicates_skipped,
                dedup_stages=d.dedup_stages,
                note=d.note,
            )
            for d in res.details
        ],
    )


@router.get("/snapshots", response_model=list[SnapshotSummaryResponse])
async def list_company_snapshots(
    company_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    repo: PostgresSnapshotRepository = Depends(get_snapshot_repo),
) -> list[SnapshotSummaryResponse]:
    snapshots = await repo.list_by_company(company_id, limit=limit)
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


@router.post("/internal/upload", response_model=InternalUploadResponse)
async def upload_internal_document(
    company_id: UUID,
    file: UploadFile = File(...),
    use_case: MonitorSourcesUseCase = Depends(get_monitor_use_case),
) -> InternalUploadResponse:
    raw_bytes = await file.read()
    filename = file.filename or "upload.txt"
    try:
        extracted_text = parse_internal_file(filename, raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        src, snap, dedup_stage = await use_case.ingest_internal_document(
            company_id, filename=filename, extracted_text=extracted_text
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationRuleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return InternalUploadResponse(
        source_id=src.id,
        filename=filename,
        chars_extracted=len(extracted_text),
        snapshot_created=snap is not None,
        dedup_stage=dedup_stage,
        snapshot_id=snap.id if snap is not None else None,
    )
