from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from signal_stack.application.use_cases.analysis import AnalyzeSnapshotsUseCase
from signal_stack.application.use_cases.audit import MonthlyAuditUseCase
from signal_stack.application.use_cases.brief import GenerateMondayBriefUseCase
from signal_stack.application.use_cases.monitoring import MonitorSourcesUseCase
from signal_stack.domain.entities import JobRun, JobSchedule
from signal_stack.domain.exceptions import EntityNotFoundError
from signal_stack.domain.ports import (
    CompanyRepositoryPort,
    JobRunRepositoryPort,
    JobScheduleRepositoryPort,
)
from signal_stack.domain.value_objects import JobRunStatus, JobType

_DAY_TO_CRON = {
    "sunday": "0",
    "monday": "1",
    "tuesday": "2",
    "wednesday": "3",
    "thursday": "4",
    "friday": "5",
    "saturday": "6",
}


def build_cron_from_settings(settings: dict[str, Any]) -> tuple[str, str, str]:
    brief_day = str(settings.get("brief_day", "monday")).lower()
    dow = _DAY_TO_CRON.get(brief_day, "1")
    brief_time = str(settings.get("brief_time", "08:00"))
    parts = brief_time.split(":")
    hour = int(parts[0]) if len(parts) == 2 and parts[0].isdigit() else 8
    minute = int(parts[1]) if len(parts) == 2 and parts[1].isdigit() else 0

    audit_day = int(settings.get("monthly_audit_day", 1) or 1)
    audit_day = max(1, min(28, audit_day))
    tz = str(settings.get("timezone", "UTC")) or "UTC"

    weekly_cron = f"{minute} {hour} * * {dow}"
    monthly_cron = f"{minute} {hour} {audit_day} * *"
    return weekly_cron, monthly_cron, tz


class JobRunnerUseCase:
    """Executes DB-backed weekly brief and monthly audit jobs with job_runs logging."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        schedule_repo: JobScheduleRepositoryPort,
        run_repo: JobRunRepositoryPort,
        monitor_uc: MonitorSourcesUseCase,
        analyze_uc: AnalyzeSnapshotsUseCase,
        brief_uc: GenerateMondayBriefUseCase,
        audit_uc: MonthlyAuditUseCase,
    ) -> None:
        self._company_repo = company_repo
        self._schedule_repo = schedule_repo
        self._run_repo = run_repo
        self._monitor = monitor_uc
        self._analyze = analyze_uc
        self._brief = brief_uc
        self._audit = audit_uc

    async def sync_company_schedules(self, company_id: UUID) -> list[JobSchedule]:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")
        weekly_cron, monthly_cron, tz = build_cron_from_settings(company.settings)
        now = datetime.now(UTC)
        weekly = await self._schedule_repo.upsert_schedule(
            company_id,
            JobType.WEEKLY_BRIEF,
            cron_expression=weekly_cron,
            timezone=tz,
            enabled=True,
            next_run_at=now + timedelta(days=7),
        )
        monthly = await self._schedule_repo.upsert_schedule(
            company_id,
            JobType.MONTHLY_AUDIT,
            cron_expression=monthly_cron,
            timezone=tz,
            enabled=True,
            next_run_at=now + timedelta(days=30),
        )
        return [weekly, monthly]

    async def run_job(
        self,
        company_id: UUID,
        job_type: JobType,
        *,
        triggered_by: str = "manual",
        simulate_failure: bool = False,
    ) -> JobRun:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")

        started = datetime.now(UTC)
        run = await self._run_repo.create_run(
            JobRun(
                id=uuid4(),
                company_id=company_id,
                job_type=job_type,
                status=JobRunStatus.RUNNING,
                triggered_by=triggered_by,
                started_at=started,
                details={"simulate_failure": simulate_failure},
            )
        )

        try:
            if simulate_failure:
                raise RuntimeError(
                    f"Simulated {job_type} job failure triggered for dashboard verification."
                )

            details: dict[str, Any] = {}
            if job_type == JobType.MONITOR_SOURCES:
                mon = await self._monitor.execute(company_id)
                details = {
                    "sources_checked": mon.sources_checked,
                    "snapshots_created": mon.snapshots_created,
                    "duplicates_skipped": mon.duplicates_skipped,
                }
            elif job_type == JobType.WEEKLY_BRIEF:
                mon = await self._monitor.execute(company_id)
                an = await self._analyze.execute(company_id)
                brief, items = await self._brief.execute(company_id)
                details = {
                    "sources_checked": mon.sources_checked,
                    "snapshots_created": mon.snapshots_created,
                    "signals_created": an.signals_created,
                    "brief_id": str(brief.id),
                    "brief_items": len(items),
                }
            elif job_type == JobType.MONTHLY_AUDIT:
                report = await self._audit.execute(company_id, discover_new=False)
                details = {
                    "audit_report_id": str(report.id),
                    "dead_urls": len(report.dead_urls),
                    "declining_sources": len(report.declining_sources),
                    "summary": report.summary,
                }
            else:
                raise ValueError(f"Unsupported job_type: {job_type}")

            return await self._run_repo.finish_run(
                run.id,
                status=JobRunStatus.SUCCEEDED,
                finished_at=datetime.now(UTC),
                details=details,
            )
        except Exception as exc:  # noqa: BLE001 - job runner persists any failure to job_runs
            return await self._run_repo.finish_run(
                run.id,
                status=JobRunStatus.FAILED,
                finished_at=datetime.now(UTC),
                error_message=str(exc)[:1000],
                details={"exception_type": type(exc).__name__},
            )
