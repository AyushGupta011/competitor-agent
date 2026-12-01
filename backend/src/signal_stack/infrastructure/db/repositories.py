from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from signal_stack.domain.entities import (
    ActionItem,
    AuditReport,
    Brief,
    BriefItem,
    Company,
    InterviewTurn,
    JobRun,
    JobSchedule,
    ProfileFact,
    Signal,
    Snapshot,
    Source,
)
from signal_stack.domain.ports import (
    ActionRepositoryPort,
    AuditReportRepositoryPort,
    BriefRepositoryPort,
    CompanyRepositoryPort,
    InterviewRepositoryPort,
    JobRunRepositoryPort,
    JobScheduleRepositoryPort,
    ProfileFactRepositoryPort,
    SignalRepositoryPort,
    SnapshotRepositoryPort,
    SourceRepositoryPort,
)
from signal_stack.domain.value_objects import (
    ActionStatus,
    FactType,
    ImpactType,
    JobRunStatus,
    JobType,
    PriorityBreakdown,
    SignalScores,
    SourceCategory,
    SourceHealthStatus,
    SourceStatus,
    UrgencyLevel,
)
from signal_stack.infrastructure.crawling.fetcher import canonicalize_url
from signal_stack.infrastructure.db.models import (
    ActionModel,
    AuditReportModel,
    BriefItemModel,
    BriefModel,
    CompanyModel,
    InterviewTurnModel,
    JobModel,
    JobRunModel,
    ProfileFactModel,
    SignalModel,
    SnapshotModel,
    SourceModel,
)


def _to_company(row: CompanyModel) -> Company:
    return Company(
        id=row.id,
        name=row.name,
        website_url=row.website_url,
        summary=row.summary,
        industry=row.industry,
        context_version=row.context_version,
        settings=dict(row.settings or {}),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_fact(row: ProfileFactModel) -> ProfileFact:
    return ProfileFact(
        id=row.id,
        company_id=row.company_id,
        key=row.key,
        fact_text=row.fact_text,
        fact_type=FactType(row.fact_type),
        source_url=row.source_url,
        evidence_snippet=row.evidence_snippet,
        editable=row.editable,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_turn(row: InterviewTurnModel) -> InterviewTurn:
    return InterviewTurn(
        id=row.id,
        company_id=row.company_id,
        turn_number=row.turn_number,
        question=row.question,
        answer=row.answer,
        skipped=row.skipped,
        follow_up_of=row.follow_up_of,
        rationale=row.rationale,
        editable=row.editable,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class PostgresCompanyRepository(CompanyRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_or_get(self, name: str, website_url: str) -> tuple[Company, bool]:
        norm_url = canonicalize_url(website_url)
        stmt = select(CompanyModel).where(CompanyModel.website_url == norm_url)
        existing = (await self._session.execute(stmt)).scalar_one_or_none()
        if existing is not None:
            return _to_company(existing), False

        row = CompanyModel(
            name=name.strip(),
            website_url=norm_url,
            settings={
                "brief_day": "monday",
                "brief_time": "08:00",
                "timezone": "UTC",
                "monitoring_frequency": "daily",
                "source_refresh_frequency": "weekly",
                "monthly_audit_day": 1,
            },
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_company(row), True

    async def get_by_id(self, company_id: UUID) -> Company | None:
        row = await self._session.get(CompanyModel, company_id)
        return _to_company(row) if row is not None else None

    async def list_all(self) -> list[Company]:
        stmt = select(CompanyModel).order_by(CompanyModel.created_at.desc())
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_company(r) for r in rows]

    async def update_profile_meta(
        self,
        company_id: UUID,
        *,
        name: str | None = None,
        summary: str | None = None,
        industry: str | None = None,
        settings: dict[str, Any] | None = None,
        increment_context_version: bool = False,
    ) -> Company:
        row = await self._session.get(CompanyModel, company_id)
        if row is None:
            raise ValueError(f"Company {company_id} not found")
        if name is not None:
            row.name = name.strip()
        if summary is not None:
            row.summary = summary.strip()
        if industry is not None:
            row.industry = industry.strip()
        if settings is not None:
            row.settings = settings
        if increment_context_version:
            row.context_version += 1
        await self._session.commit()
        await self._session.refresh(row)
        return _to_company(row)


class PostgresProfileFactRepository(ProfileFactRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_by_company(self, company_id: UUID) -> list[ProfileFact]:
        stmt = (
            select(ProfileFactModel)
            .where(ProfileFactModel.company_id == company_id)
            .order_by(ProfileFactModel.fact_type.desc(), ProfileFactModel.created_at.asc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_fact(r) for r in rows]

    async def replace_auto_facts(
        self, company_id: UUID, facts: list[ProfileFact]
    ) -> list[ProfileFact]:
        await self._session.execute(
            delete(ProfileFactModel).where(ProfileFactModel.company_id == company_id)
        )
        for fact in facts:
            self._session.add(
                ProfileFactModel(
                    id=fact.id,
                    company_id=company_id,
                    key=fact.key,
                    fact_text=fact.fact_text,
                    fact_type=str(fact.fact_type),
                    source_url=fact.source_url,
                    evidence_snippet=fact.evidence_snippet,
                    editable=fact.editable,
                )
            )
        await self._session.commit()
        return await self.list_by_company(company_id)

    async def create_fact(self, fact: ProfileFact) -> ProfileFact:
        row = ProfileFactModel(
            id=fact.id,
            company_id=fact.company_id,
            key=fact.key,
            fact_text=fact.fact_text,
            fact_type=str(fact.fact_type),
            source_url=fact.source_url,
            evidence_snippet=fact.evidence_snippet,
            editable=fact.editable,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_fact(row)

    async def update_fact(
        self,
        company_id: UUID,
        fact_id: UUID,
        *,
        key: str | None = None,
        fact_text: str | None = None,
        fact_type: str | None = None,
        source_url: str | None = None,
        evidence_snippet: str | None = None,
    ) -> ProfileFact | None:
        stmt = select(ProfileFactModel).where(
            ProfileFactModel.id == fact_id,
            ProfileFactModel.company_id == company_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        if key is not None:
            row.key = key.strip()
        if fact_text is not None:
            row.fact_text = fact_text.strip()
        if fact_type is not None:
            row.fact_type = fact_type
        if source_url is not None:
            row.source_url = source_url.strip() or None
        if evidence_snippet is not None:
            row.evidence_snippet = evidence_snippet.strip() or None
        await self._session.commit()
        await self._session.refresh(row)
        return _to_fact(row)

    async def delete_fact(self, company_id: UUID, fact_id: UUID) -> bool:
        stmt = select(ProfileFactModel).where(
            ProfileFactModel.id == fact_id,
            ProfileFactModel.company_id == company_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return False
        await self._session.delete(row)
        await self._session.commit()
        return True


class PostgresInterviewRepository(InterviewRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_turns(self, company_id: UUID) -> list[InterviewTurn]:
        stmt = (
            select(InterviewTurnModel)
            .where(InterviewTurnModel.company_id == company_id)
            .order_by(InterviewTurnModel.turn_number.asc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_turn(r) for r in rows]

    async def create_turn(self, turn: InterviewTurn) -> InterviewTurn:
        row = InterviewTurnModel(
            id=turn.id,
            company_id=turn.company_id,
            turn_number=turn.turn_number,
            question=turn.question,
            answer=turn.answer,
            skipped=turn.skipped,
            follow_up_of=turn.follow_up_of,
            rationale=turn.rationale,
            editable=turn.editable,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_turn(row)

    async def get_turn(self, company_id: UUID, turn_id: UUID) -> InterviewTurn | None:
        stmt = select(InterviewTurnModel).where(
            InterviewTurnModel.id == turn_id,
            InterviewTurnModel.company_id == company_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return _to_turn(row) if row is not None else None

    async def update_turn_answer(
        self,
        company_id: UUID,
        turn_id: UUID,
        *,
        answer: str | None,
        skipped: bool,
    ) -> InterviewTurn | None:
        stmt = select(InterviewTurnModel).where(
            InterviewTurnModel.id == turn_id,
            InterviewTurnModel.company_id == company_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        row.answer = answer
        row.skipped = skipped
        await self._session.commit()
        await self._session.refresh(row)
        return _to_turn(row)


def _to_source(row: SourceModel) -> Source:
    return Source(
        id=row.id,
        company_id=row.company_id,
        category=SourceCategory(row.category),
        url=row.url,
        title=row.title,
        reason_for_inclusion=row.reason_for_inclusion,
        specificity_note=row.specificity_note,
        recency_note=row.recency_note,
        credibility_note=row.credibility_note,
        status=SourceStatus(row.status),
        approved=row.approved,
        health_status=SourceHealthStatus(row.health_status),
        limitation_note=row.limitation_note,
        relevance_score=row.relevance_score,
        last_checked_at=row.last_checked_at,
        last_changed_at=row.last_changed_at,
        consecutive_failures=row.consecutive_failures,
        metadata_json=dict(row.metadata_json or {}),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_snapshot(row: SnapshotModel) -> Snapshot:
    return Snapshot(
        id=row.id,
        source_id=row.source_id,
        company_id=row.company_id,
        canonical_url=row.canonical_url,
        content_hash=row.content_hash,
        fetched_at=row.fetched_at,
        published_at=row.published_at,
        text=row.text,
        raw_title=row.raw_title,
        embedding=list(row.embedding) if row.embedding is not None else None,
    )


class PostgresSourceRepository(SourceRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_by_company(
        self,
        company_id: UUID,
        *,
        category: str | None = None,
        status: str | None = None,
        approved_only: bool = False,
    ) -> list[Source]:
        stmt = select(SourceModel).where(SourceModel.company_id == company_id)
        if category:
            stmt = stmt.where(SourceModel.category == category)
        if status:
            stmt = stmt.where(SourceModel.status == status)
        if approved_only:
            stmt = stmt.where(SourceModel.approved.is_(True))
        stmt = stmt.order_by(
            SourceModel.approved.desc(),
            SourceModel.relevance_score.desc(),
            SourceModel.created_at.desc(),
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_source(r) for r in rows]

    async def get_by_id(self, company_id: UUID, source_id: UUID) -> Source | None:
        stmt = select(SourceModel).where(
            SourceModel.id == source_id,
            SourceModel.company_id == company_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return _to_source(row) if row is not None else None

    async def upsert_discovered(self, source: Source, canonical_url: str) -> tuple[Source, bool]:
        stmt = select(SourceModel).where(
            SourceModel.company_id == source.company_id,
            SourceModel.canonical_url == canonical_url,
        )
        existing = (await self._session.execute(stmt)).scalar_one_or_none()
        if existing is not None:
            existing.title = source.title
            existing.reason_for_inclusion = source.reason_for_inclusion
            existing.specificity_note = source.specificity_note
            existing.recency_note = source.recency_note
            existing.credibility_note = source.credibility_note
            existing.relevance_score = source.relevance_score
            existing.health_status = str(source.health_status)
            existing.limitation_note = source.limitation_note
            existing.metadata_json = source.metadata_json
            await self._session.commit()
            await self._session.refresh(existing)
            return _to_source(existing), False

        row = SourceModel(
            id=source.id,
            company_id=source.company_id,
            category=str(source.category),
            url=source.url,
            canonical_url=canonical_url,
            title=source.title,
            reason_for_inclusion=source.reason_for_inclusion,
            specificity_note=source.specificity_note,
            recency_note=source.recency_note,
            credibility_note=source.credibility_note,
            status=str(source.status),
            approved=source.approved,
            health_status=str(source.health_status),
            limitation_note=source.limitation_note,
            relevance_score=source.relevance_score,
            metadata_json=source.metadata_json,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_source(row), True

    async def create_manual(self, source: Source, canonical_url: str) -> Source:
        saved, _ = await self.upsert_discovered(source, canonical_url)
        if source.approved and not saved.approved:
            updated = await self.update_approval_or_status(
                source.company_id,
                saved.id,
                approved=True,
                status=str(SourceStatus.APPROVED),
            )
            if updated is not None:
                return updated
        return saved

    async def update_approval_or_status(
        self,
        company_id: UUID,
        source_id: UUID,
        *,
        approved: bool | None = None,
        status: str | None = None,
        health_status: str | None = None,
        limitation_note: str | None = None,
        relevance_score: float | None = None,
        reason_for_inclusion: str | None = None,
    ) -> Source | None:
        stmt = select(SourceModel).where(
            SourceModel.id == source_id,
            SourceModel.company_id == company_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        if approved is not None:
            row.approved = approved
        if status is not None:
            row.status = status
        if health_status is not None:
            row.health_status = health_status
        if limitation_note is not None:
            row.limitation_note = limitation_note
        if relevance_score is not None:
            row.relevance_score = relevance_score
        if reason_for_inclusion is not None:
            row.reason_for_inclusion = reason_for_inclusion
        await self._session.commit()
        await self._session.refresh(row)
        return _to_source(row)

    async def bulk_approve(self, company_id: UUID, source_ids: list[UUID]) -> int:
        if not source_ids:
            return 0
        stmt = (
            update(SourceModel)
            .where(
                SourceModel.company_id == company_id,
                SourceModel.id.in_(source_ids),
            )
            .values(approved=True, status=str(SourceStatus.APPROVED))
        )
        res = await self._session.execute(stmt)
        await self._session.commit()
        return int(res.rowcount or 0)

    async def delete_source(self, company_id: UUID, source_id: UUID) -> bool:
        stmt = select(SourceModel).where(
            SourceModel.id == source_id,
            SourceModel.company_id == company_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return False
        await self._session.delete(row)
        await self._session.commit()
        return True

    async def list_snapshots_for_source(
        self, company_id: UUID, source_id: UUID, limit: int = 20
    ) -> list[Snapshot]:
        stmt = (
            select(SnapshotModel)
            .where(
                SnapshotModel.company_id == company_id,
                SnapshotModel.source_id == source_id,
            )
            .order_by(SnapshotModel.fetched_at.desc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_snapshot(r) for r in rows]

    async def record_check_result(
        self,
        source_id: UUID,
        *,
        health_status: SourceHealthStatus,
        limitation_note: str | None,
        checked_at: datetime,
        changed: bool,
        failure_increment: bool,
    ) -> None:
        row = await self._session.get(SourceModel, source_id)
        if row is None:
            return
        row.health_status = str(health_status)
        row.limitation_note = limitation_note
        row.last_checked_at = checked_at
        if changed:
            row.last_changed_at = checked_at
        if failure_increment:
            row.consecutive_failures += 1
        else:
            row.consecutive_failures = 0
        await self._session.commit()


class PostgresSnapshotRepository(SnapshotRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def exists_by_canonical_and_hash(
        self, company_id: UUID, canonical_url: str, content_hash: str
    ) -> bool:
        stmt = (
            select(SnapshotModel.id)
            .where(
                SnapshotModel.company_id == company_id,
                SnapshotModel.canonical_url == canonical_url,
                SnapshotModel.content_hash == content_hash,
            )
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def exists_by_content_hash(self, company_id: UUID, content_hash: str) -> bool:
        stmt = (
            select(SnapshotModel.id)
            .where(
                SnapshotModel.company_id == company_id,
                SnapshotModel.content_hash == content_hash,
            )
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def latest_for_source_and_url(
        self, source_id: UUID, canonical_url: str
    ) -> Snapshot | None:
        stmt = (
            select(SnapshotModel)
            .where(
                SnapshotModel.source_id == source_id,
                SnapshotModel.canonical_url == canonical_url,
            )
            .order_by(SnapshotModel.fetched_at.desc())
            .limit(1)
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return _to_snapshot(row) if row is not None else None

    async def find_similar_by_embedding(
        self, company_id: UUID, embedding: list[float], min_similarity: float = 0.92
    ) -> tuple[Snapshot, float] | None:
        distance_expr = SnapshotModel.embedding.cosine_distance(embedding)
        stmt = (
            select(SnapshotModel, distance_expr.label("dist"))
            .where(
                SnapshotModel.company_id == company_id,
                SnapshotModel.embedding.is_not(None),
            )
            .order_by(distance_expr.asc())
            .limit(1)
        )
        row = (await self._session.execute(stmt)).first()
        if row is None:
            return None
        snap_model, dist = row
        similarity = 1.0 - float(dist)
        if similarity >= min_similarity:
            return _to_snapshot(snap_model), similarity
        return None

    async def create_snapshot(self, snapshot: Snapshot) -> Snapshot:
        row = SnapshotModel(
            id=snapshot.id,
            source_id=snapshot.source_id,
            company_id=snapshot.company_id,
            canonical_url=snapshot.canonical_url,
            content_hash=snapshot.content_hash,
            fetched_at=snapshot.fetched_at,
            published_at=snapshot.published_at,
            raw_title=snapshot.raw_title,
            text=snapshot.text,
            embedding=snapshot.embedding,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_snapshot(row)

    async def list_by_company(self, company_id: UUID, limit: int = 50) -> list[Snapshot]:
        stmt = (
            select(SnapshotModel)
            .where(SnapshotModel.company_id == company_id)
            .order_by(SnapshotModel.fetched_at.desc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_snapshot(r) for r in rows]

    async def list_unanalyzed(self, company_id: UUID, limit: int = 40) -> list[Snapshot]:
        analyzed_subq = select(SignalModel.snapshot_id).where(
            SignalModel.company_id == company_id,
            SignalModel.snapshot_id.is_not(None),
        )
        stmt = (
            select(SnapshotModel)
            .where(
                SnapshotModel.company_id == company_id,
                ~SnapshotModel.id.in_(analyzed_subq),
            )
            .order_by(SnapshotModel.fetched_at.desc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_snapshot(r) for r in rows]


def _to_signal(row: SignalModel) -> Signal:
    bd = dict(row.score_breakdown or {})
    breakdown = PriorityBreakdown(
        relevance_component=float(bd.get("relevance_component", 0.0)),
        impact_component=float(bd.get("impact_component", 0.0)),
        urgency_component=float(bd.get("urgency_component", 0.0)),
        credibility_component=float(bd.get("credibility_component", 0.0)),
        recency_component=float(bd.get("recency_component", 0.0)),
        novelty_component=float(bd.get("novelty_component", 0.0)),
        weights=dict(bd.get("weights", {})),
        explanation=str(bd.get("explanation", "")),
    )
    return Signal(
        id=row.id,
        company_id=row.company_id,
        source_id=row.source_id,
        snapshot_id=row.snapshot_id,
        what_happened=row.what_happened,
        published_at_text=row.published_at_text,
        discovered_at=row.discovered_at,
        source_url=row.source_url,
        source_name=row.source_name,
        evidence_snippet=row.evidence_snippet,
        interpretation=row.interpretation,
        category=SourceCategory(row.category),
        impact_type=ImpactType(row.impact_type),
        urgency=UrgencyLevel(row.urgency),
        affected_business_area=row.affected_business_area,
        verified=row.verified,
        scores=SignalScores(
            source_reliability=row.source_reliability,
            evidence_strength=row.evidence_strength,
            strategic_relevance=row.strategic_relevance,
        ),
        priority_score=row.priority_score,
        score_breakdown=breakdown,
        suggested_action=row.suggested_action,
        llm_provider=row.llm_provider,
        llm_model=row.llm_model,
        dedup_fingerprint=row.dedup_fingerprint,
        embedding=list(row.embedding) if row.embedding is not None else None,
    )


class PostgresSignalRepository(SignalRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_by_company(
        self,
        company_id: UUID,
        *,
        category: str | None = None,
        impact_type: str | None = None,
        verified: bool | None = None,
        min_relevance: float | None = None,
        competitor: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 100,
    ) -> list[Signal]:
        stmt = select(SignalModel).where(SignalModel.company_id == company_id)
        if category:
            stmt = stmt.where(SignalModel.category == category)
        if impact_type:
            stmt = stmt.where(SignalModel.impact_type == impact_type)
        if verified is not None:
            stmt = stmt.where(SignalModel.verified.is_(verified))
        if min_relevance is not None:
            stmt = stmt.where(SignalModel.strategic_relevance >= min_relevance)
        if competitor:
            pattern = f"%{competitor.strip()}%"
            stmt = stmt.where(
                or_(
                    SignalModel.source_name.ilike(pattern),
                    SignalModel.what_happened.ilike(pattern),
                    SignalModel.interpretation.ilike(pattern),
                )
            )
        if since is not None:
            stmt = stmt.where(SignalModel.discovered_at >= since)
        if until is not None:
            stmt = stmt.where(SignalModel.discovered_at <= until)
        stmt = stmt.order_by(SignalModel.priority_score.desc(), SignalModel.discovered_at.desc()).limit(
            limit
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_signal(r) for r in rows]

    async def get_by_ids(self, company_id: UUID, signal_ids: list[UUID]) -> list[Signal]:
        if not signal_ids:
            return []
        stmt = select(SignalModel).where(
            SignalModel.company_id == company_id,
            SignalModel.id.in_(signal_ids),
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_signal(r) for r in rows]

    async def exists_by_fingerprint(self, company_id: UUID, dedup_fingerprint: str) -> bool:
        stmt = (
            select(SignalModel.id)
            .where(
                SignalModel.company_id == company_id,
                SignalModel.dedup_fingerprint == dedup_fingerprint,
            )
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none() is not None

    async def max_similarity(self, company_id: UUID, embedding: list[float]) -> float:
        distance_expr = SignalModel.embedding.cosine_distance(embedding)
        stmt = (
            select(distance_expr)
            .where(
                SignalModel.company_id == company_id,
                SignalModel.embedding.is_not(None),
            )
            .order_by(distance_expr.asc())
            .limit(1)
        )
        dist = (await self._session.execute(stmt)).scalar_one_or_none()
        if dist is None:
            return 0.0
        return max(0.0, 1.0 - float(dist))

    async def create_signal(self, signal: Signal) -> Signal:
        bd = signal.score_breakdown
        row = SignalModel(
            id=signal.id,
            company_id=signal.company_id,
            source_id=signal.source_id,
            snapshot_id=signal.snapshot_id,
            what_happened=signal.what_happened,
            published_at_text=signal.published_at_text,
            discovered_at=signal.discovered_at,
            source_url=signal.source_url,
            source_name=signal.source_name,
            evidence_snippet=signal.evidence_snippet,
            interpretation=signal.interpretation,
            category=str(signal.category),
            impact_type=str(signal.impact_type),
            urgency=str(signal.urgency),
            affected_business_area=signal.affected_business_area,
            verified=signal.verified,
            source_reliability=signal.scores.source_reliability,
            evidence_strength=signal.scores.evidence_strength,
            strategic_relevance=signal.scores.strategic_relevance,
            priority_score=signal.priority_score,
            score_breakdown={
                "relevance_component": bd.relevance_component,
                "impact_component": bd.impact_component,
                "urgency_component": bd.urgency_component,
                "credibility_component": bd.credibility_component,
                "recency_component": bd.recency_component,
                "novelty_component": bd.novelty_component,
                "weights": bd.weights,
                "explanation": bd.explanation,
            },
            suggested_action=signal.suggested_action,
            llm_provider=signal.llm_provider,
            llm_model=signal.llm_model,
            dedup_fingerprint=signal.dedup_fingerprint,
            embedding=signal.embedding,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_signal(row)


def _to_brief(row: BriefModel) -> Brief:
    return Brief(
        id=row.id,
        company_id=row.company_id,
        title=row.title,
        period_start=row.period_start,
        period_end=row.period_end,
        executive_summary=list(row.executive_summary or []),
        sections=dict(row.sections or {}),
        source_appendix=list(row.source_appendix or []),
        llm_provider=row.llm_provider,
        llm_model=row.llm_model,
        created_at=row.created_at,
    )


def _to_brief_item(row: BriefItemModel) -> BriefItem:
    return BriefItem(
        id=row.id,
        brief_id=row.brief_id,
        signal_id=row.signal_id,
        section=row.section,
        claim_text=row.claim_text,
        evidence_snippet=row.evidence_snippet,
        source_url=row.source_url,
        sort_order=row.sort_order,
    )


class PostgresBriefRepository(BriefRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_brief(self, brief: Brief, items: list[BriefItem]) -> Brief:
        row = BriefModel(
            id=brief.id,
            company_id=brief.company_id,
            title=brief.title,
            period_start=brief.period_start,
            period_end=brief.period_end,
            executive_summary=brief.executive_summary,
            sections=brief.sections,
            source_appendix=brief.source_appendix,
            llm_provider=brief.llm_provider,
            llm_model=brief.llm_model,
        )
        self._session.add(row)
        await self._session.flush()
        for it in items:
            self._session.add(
                BriefItemModel(
                    id=it.id,
                    brief_id=brief.id,
                    signal_id=it.signal_id,
                    section=it.section,
                    claim_text=it.claim_text,
                    evidence_snippet=it.evidence_snippet,
                    source_url=it.source_url,
                    sort_order=it.sort_order,
                )
            )
        await self._session.commit()
        await self._session.refresh(row)
        return _to_brief(row)

    async def list_by_company(self, company_id: UUID, limit: int = 20) -> list[Brief]:
        stmt = (
            select(BriefModel)
            .where(BriefModel.company_id == company_id)
            .order_by(BriefModel.created_at.desc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_brief(r) for r in rows]

    async def get_by_id(
        self, company_id: UUID, brief_id: UUID
    ) -> tuple[Brief, list[BriefItem]] | None:
        stmt = select(BriefModel).where(
            BriefModel.id == brief_id,
            BriefModel.company_id == company_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        items_stmt = (
            select(BriefItemModel)
            .where(BriefItemModel.brief_id == brief_id)
            .order_by(BriefItemModel.sort_order.asc())
        )
        item_rows = (await self._session.execute(items_stmt)).scalars().all()
        return _to_brief(row), [_to_brief_item(it) for it in item_rows]


def _to_action(row: ActionModel) -> ActionItem:
    return ActionItem(
        id=row.id,
        company_id=row.company_id,
        brief_id=row.brief_id,
        signal_id=row.signal_id,
        title=row.title,
        reason=row.reason,
        owner=row.owner,
        status=ActionStatus(row.status),
        due_date=row.due_date,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class PostgresActionRepository(ActionRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_many(self, actions: list[ActionItem]) -> list[ActionItem]:
        rows: list[ActionModel] = []
        for act in actions:
            row = ActionModel(
                id=act.id,
                company_id=act.company_id,
                brief_id=act.brief_id,
                signal_id=act.signal_id,
                title=act.title,
                reason=act.reason,
                owner=act.owner,
                status=str(act.status),
                due_date=act.due_date,
            )
            self._session.add(row)
            rows.append(row)
        await self._session.commit()
        for row in rows:
            await self._session.refresh(row)
        return [_to_action(r) for r in rows]

    async def list_by_company(
        self, company_id: UUID, status: str | None = None
    ) -> list[ActionItem]:
        stmt = select(ActionModel).where(ActionModel.company_id == company_id)
        if status:
            stmt = stmt.where(ActionModel.status == status)
        stmt = stmt.order_by(ActionModel.created_at.desc())
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_action(r) for r in rows]

    async def update_action(
        self,
        company_id: UUID,
        action_id: UUID,
        *,
        status: ActionStatus | None = None,
        owner: str | None = None,
    ) -> ActionItem | None:
        stmt = select(ActionModel).where(
            ActionModel.id == action_id,
            ActionModel.company_id == company_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        if status is not None:
            row.status = str(status)
        if owner is not None:
            row.owner = owner.strip()
        await self._session.commit()
        await self._session.refresh(row)
        return _to_action(row)


def _to_schedule(row: JobModel) -> JobSchedule:
    return JobSchedule(
        id=row.id,
        company_id=row.company_id,
        job_type=JobType(row.job_type),
        cron_expression=row.cron_expression,
        timezone=row.timezone,
        enabled=row.enabled,
        next_run_at=row.next_run_at,
        last_run_at=row.last_run_at,
        created_at=row.created_at,
    )


def _to_job_run(row: JobRunModel) -> JobRun:
    return JobRun(
        id=row.id,
        company_id=row.company_id,
        job_type=JobType(row.job_type),
        status=JobRunStatus(row.status),
        triggered_by=row.triggered_by,
        started_at=row.started_at,
        finished_at=row.finished_at,
        error_message=row.error_message,
        details=dict(row.details or {}),
    )


def _to_audit_report(row: AuditReportModel) -> AuditReport:
    return AuditReport(
        id=row.id,
        company_id=row.company_id,
        dead_urls=list(row.dead_urls or []),
        duplicate_sources=list(row.duplicate_sources or []),
        declining_sources=list(row.declining_sources or []),
        recommended_additions=list(row.recommended_additions or []),
        recommended_removals=list(row.recommended_removals or []),
        summary=row.summary,
        created_at=row.created_at,
    )


class PostgresJobScheduleRepository(JobScheduleRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert_schedule(
        self,
        company_id: UUID,
        job_type: JobType,
        *,
        cron_expression: str,
        timezone: str,
        enabled: bool = True,
        next_run_at: datetime | None = None,
    ) -> JobSchedule:
        stmt = select(JobModel).where(
            JobModel.company_id == company_id,
            JobModel.job_type == str(job_type),
        )
        existing = (await self._session.execute(stmt)).scalar_one_or_none()
        if existing is not None:
            existing.cron_expression = cron_expression
            existing.timezone = timezone
            existing.enabled = enabled
            if next_run_at is not None and existing.next_run_at is None:
                existing.next_run_at = next_run_at
            await self._session.commit()
            await self._session.refresh(existing)
            return _to_schedule(existing)

        row = JobModel(
            company_id=company_id,
            job_type=str(job_type),
            cron_expression=cron_expression,
            timezone=timezone,
            enabled=enabled,
            next_run_at=next_run_at,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_schedule(row)

    async def list_by_company(self, company_id: UUID) -> list[JobSchedule]:
        stmt = select(JobModel).where(JobModel.company_id == company_id).order_by(JobModel.job_type.asc())
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_schedule(r) for r in rows]

    async def list_due_jobs(self, now: datetime) -> list[JobSchedule]:
        stmt = select(JobModel).where(
            JobModel.enabled.is_(True),
            JobModel.next_run_at.is_not(None),
            JobModel.next_run_at <= now,
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_schedule(r) for r in rows]

    async def mark_ran(
        self, job_id: UUID, ran_at: datetime, next_run_at: datetime | None
    ) -> None:
        row = await self._session.get(JobModel, job_id)
        if row is None:
            return
        row.last_run_at = ran_at
        row.next_run_at = next_run_at
        await self._session.commit()


class PostgresJobRunRepository(JobRunRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_run(self, run: JobRun) -> JobRun:
        row = JobRunModel(
            id=run.id,
            company_id=run.company_id,
            job_type=str(run.job_type),
            status=str(run.status),
            triggered_by=run.triggered_by,
            started_at=run.started_at,
            finished_at=run.finished_at,
            error_message=run.error_message,
            details=run.details,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_job_run(row)

    async def finish_run(
        self,
        run_id: UUID,
        *,
        status: JobRunStatus,
        finished_at: datetime,
        error_message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> JobRun:
        row = await self._session.get(JobRunModel, run_id)
        if row is None:
            raise ValueError(f"JobRun {run_id} not found")
        row.status = str(status)
        row.finished_at = finished_at
        row.error_message = error_message
        if details is not None:
            row.details = details
        await self._session.commit()
        await self._session.refresh(row)
        return _to_job_run(row)

    async def list_runs(
        self, company_id: UUID | None = None, limit: int = 50
    ) -> list[JobRun]:
        stmt = select(JobRunModel)
        if company_id is not None:
            stmt = stmt.where(JobRunModel.company_id == company_id)
        stmt = stmt.order_by(JobRunModel.started_at.desc()).limit(limit)
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_job_run(r) for r in rows]


class PostgresAuditReportRepository(AuditReportRepositoryPort):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_report(self, report: AuditReport) -> AuditReport:
        row = AuditReportModel(
            id=report.id,
            company_id=report.company_id,
            dead_urls=report.dead_urls,
            duplicate_sources=report.duplicate_sources,
            declining_sources=report.declining_sources,
            recommended_additions=report.recommended_additions,
            recommended_removals=report.recommended_removals,
            summary=report.summary,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_audit_report(row)

    async def list_by_company(self, company_id: UUID, limit: int = 20) -> list[AuditReport]:
        stmt = (
            select(AuditReportModel)
            .where(AuditReportModel.company_id == company_id)
            .order_by(AuditReportModel.created_at.desc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_audit_report(r) for r in rows]
