from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from signal_stack.application.use_cases.audit import MonthlyAuditUseCase
from signal_stack.application.use_cases.context_change import ContextChangeUseCase
from signal_stack.application.use_cases.jobs import JobRunnerUseCase
from signal_stack.domain.entities import AuditReport, JobRun, JobSchedule
from signal_stack.domain.exceptions import (
    EntityNotFoundError,
    LLMBadRequestError,
    LLMRoutingError,
)
from signal_stack.domain.value_objects import JobType
from signal_stack.infrastructure.config import get_settings
from signal_stack.infrastructure.db.repositories import (
    PostgresAuditReportRepository,
    PostgresCompanyRepository,
    PostgresJobRunRepository,
)
from signal_stack.infrastructure.scheduling.scheduler import run_due_db_jobs
from signal_stack.interface.deps import (
    get_audit_repo,
    get_company_repo,
    get_context_change_use_case,
    get_job_run_repo,
    get_job_runner_use_case,
    get_monthly_audit_use_case,
    get_session_factory,
)
from signal_stack.interface.schemas import (
    AuditReportResponse,
    CompanySettingsResponse,
    CompanySettingsUpdateRequest,
    ContextChangeRequest,
    ContextChangeResponse,
    JobRunRequest,
    JobRunResponse,
    JobScheduleResponse,
    SourceScoreDiffResponse,
)

router = APIRouter(tags=["automation"])


def _sched_to_response(s: JobSchedule) -> JobScheduleResponse:
    return JobScheduleResponse(
        id=s.id,
        company_id=s.company_id,
        job_type=str(s.job_type),
        cron_expression=s.cron_expression,
        timezone=s.timezone,
        enabled=s.enabled,
        next_run_at=s.next_run_at,
        last_run_at=s.last_run_at,
    )


def _run_to_response(r: JobRun) -> JobRunResponse:
    return JobRunResponse(
        id=r.id,
        company_id=r.company_id,
        job_type=str(r.job_type),
        status=str(r.status),
        triggered_by=r.triggered_by,
        started_at=r.started_at,
        finished_at=r.finished_at,
        error_message=r.error_message,
        details=r.details,
    )


def _audit_to_response(a: AuditReport) -> AuditReportResponse:
    return AuditReportResponse(
        id=a.id,
        company_id=a.company_id,
        dead_urls=a.dead_urls,
        duplicate_sources=a.duplicate_sources,
        declining_sources=a.declining_sources,
        recommended_additions=a.recommended_additions,
        recommended_removals=a.recommended_removals,
        summary=a.summary,
        created_at=a.created_at,
    )


@router.get("/api/companies/{company_id}/settings", response_model=CompanySettingsResponse)
async def get_company_settings(
    company_id: UUID,
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    job_runner: JobRunnerUseCase = Depends(get_job_runner_use_case),
) -> CompanySettingsResponse:
    company = await company_repo.get_by_id(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    schedules = await job_runner.sync_company_schedules(company_id)
    return CompanySettingsResponse(
        company_id=company_id,
        settings=company.settings,
        schedules=[_sched_to_response(s) for s in schedules],
    )


@router.patch("/api/companies/{company_id}/settings", response_model=CompanySettingsResponse)
async def update_company_settings(
    company_id: UUID,
    payload: CompanySettingsUpdateRequest,
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    job_runner: JobRunnerUseCase = Depends(get_job_runner_use_case),
) -> CompanySettingsResponse:
    company = await company_repo.get_by_id(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    merged = dict(company.settings)
    for k, v in payload.model_dump(exclude_none=True).items():
        merged[k] = v
    updated = await company_repo.update_profile_meta(company_id, settings=merged)
    schedules = await job_runner.sync_company_schedules(company_id)
    return CompanySettingsResponse(
        company_id=company_id,
        settings=updated.settings,
        schedules=[_sched_to_response(s) for s in schedules],
    )


@router.post("/api/companies/{company_id}/jobs/run", response_model=JobRunResponse)
async def trigger_company_job(
    company_id: UUID,
    payload: JobRunRequest,
    job_runner: JobRunnerUseCase = Depends(get_job_runner_use_case),
) -> JobRunResponse:
    try:
        run = await job_runner.run_job(
            company_id,
            JobType(payload.job_type),
            triggered_by="manual",
            simulate_failure=payload.simulate_failure,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _run_to_response(run)


@router.get("/api/companies/{company_id}/jobs/runs", response_model=list[JobRunResponse])
async def list_company_job_runs(
    company_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    run_repo: PostgresJobRunRepository = Depends(get_job_run_repo),
) -> list[JobRunResponse]:
    company = await company_repo.get_by_id(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    runs = await run_repo.list_runs(company_id=company_id, limit=limit)
    return [_run_to_response(r) for r in runs]


@router.get("/api/jobs/runs", response_model=list[JobRunResponse])
async def list_all_job_runs(
    limit: int = Query(default=50, ge=1, le=200),
    run_repo: PostgresJobRunRepository = Depends(get_job_run_repo),
) -> list[JobRunResponse]:
    runs = await run_repo.list_runs(company_id=None, limit=limit)
    return [_run_to_response(r) for r in runs]


@router.post("/api/cron/tick", response_model=list[JobRunResponse])
async def external_cron_tick(
    x_cron_secret: str = Header(default=""),
    session_factory=Depends(get_session_factory),
) -> list[JobRunResponse]:
    settings = get_settings()
    if x_cron_secret != settings.cron_secret:
        raise HTTPException(status_code=401, detail="Invalid X-Cron-Secret")
    runs = await run_due_db_jobs(session_factory, triggered_by="external_cron")
    return [_run_to_response(r) for r in runs]


@router.post("/api/companies/{company_id}/audit", response_model=AuditReportResponse)
async def run_monthly_audit(
    company_id: UUID,
    discover_new: bool = Query(default=False),
    use_case: MonthlyAuditUseCase = Depends(get_monthly_audit_use_case),
) -> AuditReportResponse:
    try:
        report = await use_case.execute(company_id, discover_new=discover_new)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _audit_to_response(report)


@router.get("/api/companies/{company_id}/audits", response_model=list[AuditReportResponse])
async def list_company_audits(
    company_id: UUID,
    limit: int = Query(default=20, ge=1, le=50),
    company_repo: PostgresCompanyRepository = Depends(get_company_repo),
    audit_repo: PostgresAuditReportRepository = Depends(get_audit_repo),
) -> list[AuditReportResponse]:
    company = await company_repo.get_by_id(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    reports = await audit_repo.list_by_company(company_id, limit=limit)
    return [_audit_to_response(r) for r in reports]


@router.post("/api/companies/{company_id}/context-change", response_model=ContextChangeResponse)
async def trigger_context_change(
    company_id: UUID,
    payload: ContextChangeRequest,
    use_case: ContextChangeUseCase = Depends(get_context_change_use_case),
) -> ContextChangeResponse:
    try:
        res = await use_case.execute(
            company_id,
            summary=payload.summary,
            industry=payload.industry,
            discover_new=payload.discover_new,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMBadRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMRoutingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return ContextChangeResponse(
        company_id=res.company_id,
        previous_context_version=res.previous_context_version,
        new_context_version=res.new_context_version,
        summary=res.summary,
        rescored_sources=[
            SourceScoreDiffResponse(
                source_id=d.source_id,
                title=d.title,
                url=d.url,
                old_score=d.old_score,
                new_score=d.new_score,
                old_status=d.old_status,
                new_status=d.new_status,
                flagged=d.flagged,
                reason=d.reason,
            )
            for d in res.rescored_sources
        ],
        flagged_count=res.flagged_count,
        new_sources_added=res.new_sources_added,
        recommended_new_sources=res.recommended_new_sources,
        llm_provider=res.llm_provider,
        llm_model=res.llm_model,
    )
