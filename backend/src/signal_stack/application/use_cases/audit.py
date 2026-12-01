from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse
from uuid import UUID, uuid4

from signal_stack.application.use_cases.discovery import SourceDiscoveryUseCase
from signal_stack.domain.entities import AuditReport
from signal_stack.domain.exceptions import EntityNotFoundError, LLMRoutingError, ValidationRuleError
from signal_stack.domain.ports import (
    AuditReportRepositoryPort,
    CompanyRepositoryPort,
    SignalRepositoryPort,
    SnapshotRepositoryPort,
    SourceProbePort,
    SourceRepositoryPort,
)
from signal_stack.domain.value_objects import SourceHealthStatus, SourceStatus


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


class MonthlyAuditUseCase:
    """Audits source health, dead URLs, duplicates, declining relevance, and additions."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        source_repo: SourceRepositoryPort,
        snapshot_repo: SnapshotRepositoryPort,
        signal_repo: SignalRepositoryPort,
        audit_repo: AuditReportRepositoryPort,
        probe: SourceProbePort,
        discovery: SourceDiscoveryUseCase | None = None,
    ) -> None:
        self._company_repo = company_repo
        self._source_repo = source_repo
        self._snapshot_repo = snapshot_repo
        self._signal_repo = signal_repo
        self._audit_repo = audit_repo
        self._probe = probe
        self._discovery = discovery

    async def execute(
        self, company_id: UUID, *, discover_new: bool = False
    ) -> AuditReport:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")

        sources = await self._source_repo.list_by_company(company_id)
        snapshots = await self._snapshot_repo.list_by_company(company_id, limit=200)
        signals = await self._signal_repo.list_by_company(company_id, limit=200)

        snaps_by_source: dict[UUID, int] = defaultdict(int)
        latest_snap_by_source: dict[UUID, datetime] = {}
        for sn in snapshots:
            snaps_by_source[sn.source_id] += 1
            prev = latest_snap_by_source.get(sn.source_id)
            if prev is None or sn.fetched_at > prev:
                latest_snap_by_source[sn.source_id] = sn.fetched_at

        signals_by_source: dict[UUID, int] = defaultdict(int)
        for sig in signals:
            if sig.source_id is not None:
                signals_by_source[sig.source_id] += 1

        now = datetime.now(UTC)
        stale_cutoff = now - timedelta(days=45)

        dead_urls: list[dict[str, Any]] = []
        declining_sources: list[dict[str, Any]] = []
        recommended_removals: list[dict[str, Any]] = []
        host_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for src in sources:
            if str(src.status) == str(SourceStatus.REJECTED):
                continue

            host_groups[_host(src.url)].append(
                {
                    "source_id": str(src.id),
                    "url": src.url,
                    "title": src.title,
                    "approved": src.approved,
                }
            )

            if not src.url.startswith("internal://"):
                health, note = await self._probe.probe_health(src.url)
                await self._source_repo.record_check_result(
                    src.id,
                    health_status=health,
                    limitation_note=note,
                    checked_at=now,
                    changed=False,
                    failure_increment=(health in (SourceHealthStatus.DEAD, SourceHealthStatus.DEGRADED)),
                )
                if health == SourceHealthStatus.DEAD or src.consecutive_failures >= 3:
                    entry = {
                        "source_id": str(src.id),
                        "url": src.url,
                        "title": src.title,
                        "reason": note or f"{src.consecutive_failures} consecutive failures",
                    }
                    dead_urls.append(entry)
                    recommended_removals.append({**entry, "action": "remove_dead"})

            snap_count = snaps_by_source.get(src.id, 0)
            sig_count = signals_by_source.get(src.id, 0)
            last_snap = latest_snap_by_source.get(src.id)

            reasons: list[str] = []
            if src.relevance_score < 0.45:
                reasons.append(f"low relevance ({src.relevance_score:.2f})")
            if snap_count >= 2 and sig_count == 0:
                reasons.append(f"0 signals extracted across {snap_count} snapshots")
            if last_snap is not None:
                ref_last = last_snap if last_snap.tzinfo else last_snap.replace(tzinfo=UTC)
                if ref_last < stale_cutoff:
                    reasons.append("inactive > 45 days")

            if reasons:
                dec = {
                    "source_id": str(src.id),
                    "url": src.url,
                    "title": src.title,
                    "reason": "; ".join(reasons),
                }
                declining_sources.append(dec)
                if src.approved:
                    recommended_removals.append({**dec, "action": "review_or_disable"})

        duplicate_sources: list[dict[str, Any]] = []
        for host, group in host_groups.items():
            if len(group) > 1 and host not in ("news.google.com", "hn.algolia.com", "reddit.com"):
                duplicate_sources.append({"host": host, "count": len(group), "sources": group})

        recommended_additions: list[dict[str, Any]] = []
        if discover_new and self._discovery is not None:
            try:
                await self._discovery.execute(company_id)
            except (LLMRoutingError, ValidationRuleError):
                pass

        refreshed = await self._source_repo.list_by_company(company_id)
        for src in refreshed:
            if not src.approved and str(src.status) == str(SourceStatus.CANDIDATE) and src.relevance_score >= 0.7:
                recommended_additions.append(
                    {
                        "source_id": str(src.id),
                        "url": src.url,
                        "title": src.title,
                        "category": str(src.category),
                        "relevance_score": src.relevance_score,
                        "reason": src.reason_for_inclusion,
                    }
                )

        summary = (
            f"Audited {len(sources)} source(s): {len(dead_urls)} dead, "
            f"{len(duplicate_sources)} duplicate host group(s), "
            f"{len(declining_sources)} declining/low-yield, "
            f"{len(recommended_additions[:10])} recommended addition(s)."
        )

        report = AuditReport(
            id=uuid4(),
            company_id=company_id,
            dead_urls=dead_urls,
            duplicate_sources=duplicate_sources,
            declining_sources=declining_sources,
            recommended_additions=recommended_additions[:10],
            recommended_removals=recommended_removals,
            summary=summary,
            created_at=now,
        )
        return await self._audit_repo.create_report(report)
