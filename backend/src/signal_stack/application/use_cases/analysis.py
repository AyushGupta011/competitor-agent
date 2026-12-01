from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlparse
from uuid import UUID, uuid4

from signal_stack.application.schemas.llm_outputs import SnapshotSignalExtractionSchema
from signal_stack.application.services.ranking import compute_priority
from signal_stack.application.use_cases.discovery import _build_company_context_block
from signal_stack.domain.entities import Signal, Source
from signal_stack.domain.exceptions import EntityNotFoundError
from signal_stack.domain.ports import (
    CompanyRepositoryPort,
    EmbedderPort,
    InterviewRepositoryPort,
    LLMRouterPort,
    ProfileFactRepositoryPort,
    SignalRepositoryPort,
    SnapshotRepositoryPort,
    SourceRepositoryPort,
)
from signal_stack.domain.value_objects import (
    ImpactType,
    LLMTask,
    SignalScores,
    SourceCategory,
    UrgencyLevel,
)

_UNVERIFIED_FORUM_HOSTS = ("reddit.com", "news.ycombinator.com", "quora.com", "forum.")


@dataclass(frozen=True)
class AnalyzeRunResult:
    company_id: UUID
    snapshots_processed: int
    signals_created: int
    duplicates_skipped: int
    llm_provider: str | None = None
    llm_model: str | None = None


def _snippet_grounded_in_text(snippet: str, full_text: str) -> bool:
    norm_full = " ".join(full_text.lower().split())
    norm_snip = " ".join(snippet.lower().split())
    if not norm_snip or len(norm_snip) < 12:
        return False
    if norm_snip in norm_full:
        return True
    # Allow partial prefix/core phrase match (at least 25 chars) when punctuation varies
    probe = norm_snip[: min(len(norm_snip), 36)]
    return len(probe) >= 20 and probe in norm_full


def _is_verified_source_and_evidence(
    url: str,
    snippet: str,
    snapshot_text: str,
) -> bool:
    if not _snippet_grounded_in_text(snippet, snapshot_text):
        return False
    host = urlparse(url).netloc.lower()
    return not any(marker in host for marker in _UNVERIFIED_FORUM_HOSTS)


class AnalyzeSnapshotsUseCase:
    """Extracts verified/unverified signals from snapshots and computes priority scores."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        fact_repo: ProfileFactRepositoryPort,
        interview_repo: InterviewRepositoryPort,
        source_repo: SourceRepositoryPort,
        snapshot_repo: SnapshotRepositoryPort,
        signal_repo: SignalRepositoryPort,
        embedder: EmbedderPort,
        llm_router: LLMRouterPort,
    ) -> None:
        self._company_repo = company_repo
        self._fact_repo = fact_repo
        self._interview_repo = interview_repo
        self._source_repo = source_repo
        self._snapshot_repo = snapshot_repo
        self._signal_repo = signal_repo
        self._embedder = embedder
        self._llm = llm_router

    async def execute(self, company_id: UUID, limit: int = 20) -> AnalyzeRunResult:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")

        snapshots = await self._snapshot_repo.list_unanalyzed(company_id, limit=limit)
        if not snapshots:
            return AnalyzeRunResult(
                company_id=company_id,
                snapshots_processed=0,
                signals_created=0,
                duplicates_skipped=0,
            )

        facts = await self._fact_repo.list_by_company(company_id)
        turns = await self._interview_repo.list_turns(company_id)
        sources = await self._source_repo.list_by_company(company_id)
        sources_by_id: dict[UUID, Source] = {s.id: s for s in sources}

        context_block = _build_company_context_block(company, facts, turns)
        signals_created = 0
        duplicates_skipped = 0
        last_provider: str | None = None
        last_model: str | None = None

        for snap in snapshots:
            src = sources_by_id.get(snap.source_id)
            src_name = src.title if src else (snap.raw_title or snap.canonical_url)
            default_cat = str(src.category) if src else "market"
            comp_name = src.metadata_json.get("competitor_name") if src else None
            is_internal = default_cat == "internal" or snap.canonical_url.startswith("internal://")

            extra_internal_guidance = (
                "\nThis is an INTERNAL company document. Extract recurring customer objections, "
                "lost-deal reasons, product requests, sales patterns, and operational risks."
                if is_internal
                else ""
            )

            pub_hint = (
                snap.published_at.date().isoformat()
                if snap.published_at is not None
                else "unknown"
            )

            prompt = (
                f"{context_block}\n\n"
                f"SNAPSHOT METADATA:\n"
                f"- Source Name: {src_name}\n"
                f"- Source URL: {snap.canonical_url}\n"
                f"- Default Category: {default_cat}\n"
                f"- Competitor (if applicable): {comp_name or 'none'}\n"
                f"- Published Date Hint: {pub_hint}\n"
                f"- Discovered At: {snap.fetched_at.isoformat()}\n"
                f"{extra_internal_guidance}\n\n"
                f"SNAPSHOT TEXT:\n{snap.text[:6000]}\n\n"
                "Extract 0 to 3 significant developments or patterns from ONLY the snapshot text above.\n"
                "Rules:\n"
                "1. If the text has no meaningful development or actionable pattern, return signals: [].\n"
                "2. evidence_snippet MUST be a verbatim quote copied from SNAPSHOT TEXT.\n"
                "3. Keep what_happened strictly factual and separate from interpretation.\n"
                "4. In interpretation, explain WHY this matters specifically for this company, "
                "tying directly to the company's profile facts or interview answers.\n"
                "5. Set published_at_text to the date in the text/hint, or 'unknown' if unclear.\n"
                "6. Provide three separate scores in [0.0, 1.0]: source_reliability, "
                "evidence_strength, strategic_relevance."
            )

            llm_res = await self._llm.complete_structured(
                task=LLMTask.ANALYZE,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a strategic intelligence analyst. Never invent facts, "
                            "dates, or quotes. Separate verbatim evidence from interpretation."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                schema=SnapshotSignalExtractionSchema,
            )
            last_provider = llm_res.provider
            last_model = llm_res.model

            for item in llm_res.data.signals:
                fp_raw = f"{snap.canonical_url}|{' '.join(item.what_happened.lower().split())}"
                fingerprint = hashlib.sha256(fp_raw.encode("utf-8")).hexdigest()
                if await self._signal_repo.exists_by_fingerprint(company_id, fingerprint):
                    duplicates_skipped += 1
                    continue

                sig_text = f"{item.what_happened} {item.evidence_snippet}"
                embedding = self._embedder.embed(sig_text)
                max_sim = await self._signal_repo.max_similarity(company_id, embedding)

                scores = SignalScores(
                    source_reliability=item.source_reliability,
                    evidence_strength=item.evidence_strength,
                    strategic_relevance=item.strategic_relevance,
                )
                impact = ImpactType(item.impact_type)
                urgency = UrgencyLevel(item.urgency)
                ref_dt = snap.published_at or snap.fetched_at

                priority, breakdown = compute_priority(
                    scores=scores,
                    impact_type=impact,
                    urgency=urgency,
                    reference_time=ref_dt,
                    now=datetime.now(UTC),
                    max_existing_similarity=max_sim,
                )

                verified = _is_verified_source_and_evidence(
                    snap.canonical_url, item.evidence_snippet, snap.text
                )

                signal = Signal(
                    id=uuid4(),
                    company_id=company_id,
                    source_id=snap.source_id,
                    snapshot_id=snap.id,
                    what_happened=item.what_happened.strip(),
                    published_at_text=item.published_at_text.strip() or "unknown",
                    discovered_at=snap.fetched_at,
                    source_url=snap.canonical_url,
                    source_name=src_name,
                    evidence_snippet=item.evidence_snippet.strip(),
                    interpretation=item.interpretation.strip(),
                    category=SourceCategory(item.category),
                    impact_type=impact,
                    urgency=urgency,
                    affected_business_area=item.affected_business_area.strip(),
                    verified=verified,
                    scores=scores,
                    priority_score=priority,
                    score_breakdown=breakdown,
                    suggested_action=item.suggested_action.strip(),
                    llm_provider=llm_res.provider,
                    llm_model=llm_res.model,
                    dedup_fingerprint=fingerprint,
                    embedding=embedding,
                )
                await self._signal_repo.create_signal(signal)
                signals_created += 1

        return AnalyzeRunResult(
            company_id=company_id,
            snapshots_processed=len(snapshots),
            signals_created=signals_created,
            duplicates_skipped=duplicates_skipped,
            llm_provider=last_provider,
            llm_model=last_model,
        )
