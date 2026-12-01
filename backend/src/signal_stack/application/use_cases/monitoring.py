from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from uuid import UUID, uuid4

from signal_stack.application.services.dedup import SnapshotDedupService
from signal_stack.domain.entities import Snapshot, Source
from signal_stack.domain.exceptions import EntityNotFoundError, ValidationRuleError
from signal_stack.domain.ports import (
    CompanyRepositoryPort,
    FeedReaderPort,
    SnapshotRepositoryPort,
    SourceProbePort,
    SourceRepositoryPort,
    WebCrawlerPort,
)
from signal_stack.domain.value_objects import (
    SourceCategory,
    SourceHealthStatus,
    SourceStatus,
)


@dataclass(frozen=True)
class SourceMonitorDetail:
    source_id: UUID
    url: str
    health_status: str
    snapshots_created: int
    duplicates_skipped: int
    dedup_stages: dict[str, int]
    note: str | None = None


@dataclass(frozen=True)
class MonitorRunResult:
    company_id: UUID
    sources_checked: int
    snapshots_created: int
    duplicates_skipped: int
    blocked_or_failed: int
    details: list[SourceMonitorDetail]


def _parse_published_dt(raw: str | None) -> datetime | None:
    if not raw or raw == "unknown":
        return None
    try:
        dt = datetime.fromisoformat(raw)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def _is_rss_url(url: str) -> bool:
    low = url.lower()
    return (
        "news.google.com/rss" in low
        or low.endswith((".rss", ".xml", "/feed", "/feed/", "/rss", "/atom.xml"))
        or "format=rss" in low
    )


class MonitorSourcesUseCase:
    """Fetches approved sources, checks robots/health, detects changes, and deduplicates."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        source_repo: SourceRepositoryPort,
        snapshot_repo: SnapshotRepositoryPort,
        crawler: WebCrawlerPort,
        feed_reader: FeedReaderPort,
        probe: SourceProbePort,
        dedup: SnapshotDedupService,
    ) -> None:
        self._company_repo = company_repo
        self._source_repo = source_repo
        self._snapshot_repo = snapshot_repo
        self._crawler = crawler
        self._feed_reader = feed_reader
        self._probe = probe
        self._dedup = dedup

    async def execute(
        self, company_id: UUID, source_id: UUID | None = None
    ) -> MonitorRunResult:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")

        if source_id is not None:
            one = await self._source_repo.get_by_id(company_id, source_id)
            if one is None:
                raise EntityNotFoundError(f"Source {source_id} not found")
            targets = [one]
        else:
            targets = await self._source_repo.list_by_company(company_id, approved_only=True)

        total_created = 0
        total_dups = 0
        blocked_or_failed = 0
        details: list[SourceMonitorDetail] = []

        for src in targets:
            detail = await self._monitor_one(company_id, src)
            details.append(detail)
            total_created += detail.snapshots_created
            total_dups += detail.duplicates_skipped
            if detail.health_status in (
                SourceHealthStatus.BLOCKED_ROBOTS,
                SourceHealthStatus.BLOCKED_LEGAL_OR_PAYWALL,
                SourceHealthStatus.DEAD,
                SourceHealthStatus.DEGRADED,
            ):
                blocked_or_failed += 1

        return MonitorRunResult(
            company_id=company_id,
            sources_checked=len(targets),
            snapshots_created=total_created,
            duplicates_skipped=total_dups,
            blocked_or_failed=blocked_or_failed,
            details=details,
        )

    async def _monitor_one(self, company_id: UUID, src: Source) -> SourceMonitorDetail:
        now = datetime.now(UTC)
        dedup_counts: dict[str, int] = {}

        if src.url.startswith("internal://"):
            await self._source_repo.record_check_result(
                src.id,
                health_status=SourceHealthStatus.HEALTHY,
                limitation_note=None,
                checked_at=now,
                changed=False,
                failure_increment=False,
            )
            return SourceMonitorDetail(
                source_id=src.id,
                url=src.url,
                health_status=str(SourceHealthStatus.HEALTHY),
                snapshots_created=0,
                duplicates_skipped=0,
                dedup_stages={},
                note="Uploaded internal document source.",
            )

        items_to_store: list[tuple[str, str, str, datetime | None]] = []

        if "hn.algolia.com/" in src.url:
            feed_items, err = await self._feed_reader.fetch_hn(src.url, max_items=8)
            if err:
                await self._source_repo.record_check_result(
                    src.id,
                    health_status=SourceHealthStatus.DEGRADED,
                    limitation_note=err,
                    checked_at=now,
                    changed=False,
                    failure_increment=True,
                )
                return SourceMonitorDetail(
                    source_id=src.id,
                    url=src.url,
                    health_status=str(SourceHealthStatus.DEGRADED),
                    snapshots_created=0,
                    duplicates_skipped=0,
                    dedup_stages={},
                    note=err,
                )
            for it in feed_items:
                items_to_store.append(
                    (
                        self._probe.canonicalize(it.url),
                        it.title,
                        f"{it.title}\n\n{it.summary}".strip(),
                        _parse_published_dt(it.published_at),
                    )
                )

        elif _is_rss_url(src.url):
            feed_items, err = await self._feed_reader.fetch_rss(src.url, max_items=8)
            if err:
                status = (
                    SourceHealthStatus.BLOCKED_LEGAL_OR_PAYWALL
                    if "restricted" in err
                    else SourceHealthStatus.DEGRADED
                )
                await self._source_repo.record_check_result(
                    src.id,
                    health_status=status,
                    limitation_note=err,
                    checked_at=now,
                    changed=False,
                    failure_increment=True,
                )
                return SourceMonitorDetail(
                    source_id=src.id,
                    url=src.url,
                    health_status=str(status),
                    snapshots_created=0,
                    duplicates_skipped=0,
                    dedup_stages={},
                    note=err,
                )
            for it in feed_items:
                items_to_store.append(
                    (
                        self._probe.canonicalize(it.url),
                        it.title,
                        f"{it.title}\n\n{it.summary}".strip(),
                        _parse_published_dt(it.published_at),
                    )
                )

        else:
            # Check restricted domain list before fetching HTML
            page = await self._crawler.fetch_page(src.url)
            if page.blocked_reason:
                h_status = (
                    SourceHealthStatus.BLOCKED_ROBOTS
                    if "robots" in page.blocked_reason
                    else SourceHealthStatus.BLOCKED_LEGAL_OR_PAYWALL
                )
                await self._source_repo.record_check_result(
                    src.id,
                    health_status=h_status,
                    limitation_note=page.blocked_reason,
                    checked_at=now,
                    changed=False,
                    failure_increment=False,
                )
                return SourceMonitorDetail(
                    source_id=src.id,
                    url=src.url,
                    health_status=str(h_status),
                    snapshots_created=0,
                    duplicates_skipped=0,
                    dedup_stages={},
                    note=page.blocked_reason,
                )
            if page.error:
                h_status = (
                    SourceHealthStatus.DEAD
                    if page.status_code in (404, 410)
                    else SourceHealthStatus.DEGRADED
                )
                await self._source_repo.record_check_result(
                    src.id,
                    health_status=h_status,
                    limitation_note=page.error,
                    checked_at=now,
                    changed=False,
                    failure_increment=True,
                )
                return SourceMonitorDetail(
                    source_id=src.id,
                    url=src.url,
                    health_status=str(h_status),
                    snapshots_created=0,
                    duplicates_skipped=0,
                    dedup_stages={},
                    note=page.error,
                )
            if page.text.strip():
                items_to_store.append(
                    (
                        page.canonical_url,
                        page.title,
                        page.text.strip(),
                        _parse_published_dt(page.published_at),
                    )
                )

        created = 0
        dups = 0
        for canon_url, title, body, pub_dt in items_to_store:
            if not body:
                continue
            content_hash, decision = await self._dedup.check(company_id, canon_url, body)
            if decision.is_duplicate:
                dups += 1
                dedup_counts[decision.stage] = dedup_counts.get(decision.stage, 0) + 1
                continue

            await self._snapshot_repo.create_snapshot(
                Snapshot(
                    id=uuid4(),
                    source_id=src.id,
                    company_id=company_id,
                    canonical_url=canon_url,
                    content_hash=content_hash,
                    fetched_at=now,
                    published_at=pub_dt,
                    text=body,
                    raw_title=title[:500],
                    embedding=decision.embedding,
                )
            )
            created += 1

        await self._source_repo.record_check_result(
            src.id,
            health_status=SourceHealthStatus.HEALTHY,
            limitation_note=None,
            checked_at=now,
            changed=created > 0,
            failure_increment=False,
        )
        return SourceMonitorDetail(
            source_id=src.id,
            url=src.url,
            health_status=str(SourceHealthStatus.HEALTHY),
            snapshots_created=created,
            duplicates_skipped=dups,
            dedup_stages=dedup_counts,
        )

    async def ingest_internal_document(
        self,
        company_id: UUID,
        *,
        filename: str,
        extracted_text: str,
    ) -> tuple[Source, Snapshot | None, str]:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")
        if not extracted_text.strip():
            raise ValidationRuleError("Uploaded document contained no readable text.")

        now = datetime.now(UTC)
        canon_url = f"internal://{company_id}/uploads/{filename.strip()}"
        src, _ = await self._source_repo.upsert_discovered(
            Source(
                id=uuid4(),
                company_id=company_id,
                category=SourceCategory.INTERNAL,
                url=canon_url,
                title=f"Internal Upload: {filename}",
                reason_for_inclusion="Uploaded internal sales/customer/support document.",
                specificity_note="First-party company internal data.",
                recency_note=f"Uploaded on {now.date().isoformat()}.",
                credibility_note="Primary internal document.",
                status=SourceStatus.APPROVED,
                approved=True,
                health_status=SourceHealthStatus.HEALTHY,
                relevance_score=1.0,
                metadata_json={"source_kind": "internal_upload", "filename": filename},
            ),
            canon_url,
        )
        # Ensure it is marked approved even if it existed
        if not src.approved:
            updated = await self._source_repo.update_approval_or_status(
                company_id, src.id, approved=True, status=str(SourceStatus.APPROVED)
            )
            if updated is not None:
                src = updated

        content_hash, decision = await self._dedup.check(company_id, canon_url, extracted_text)
        if decision.is_duplicate:
            return src, None, decision.stage

        snap = await self._snapshot_repo.create_snapshot(
            Snapshot(
                id=uuid4(),
                source_id=src.id,
                company_id=company_id,
                canonical_url=canon_url,
                content_hash=content_hash,
                fetched_at=now,
                published_at=now,
                text=extracted_text,
                raw_title=filename[:500],
                embedding=decision.embedding,
            )
        )
        return src, snap, "unique"
