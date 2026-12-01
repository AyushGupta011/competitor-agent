from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from signal_stack.application.schemas.llm_outputs import SourceRescoreBatchSchema
from signal_stack.application.use_cases.discovery import (
    SourceDiscoveryUseCase,
    _build_company_context_block,
)
from signal_stack.domain.exceptions import EntityNotFoundError, LLMRoutingError, ValidationRuleError
from signal_stack.domain.ports import (
    CompanyRepositoryPort,
    InterviewRepositoryPort,
    LLMRouterPort,
    ProfileFactRepositoryPort,
    SourceRepositoryPort,
)
from signal_stack.domain.value_objects import LLMTask, SourceStatus


@dataclass(frozen=True)
class SourceScoreDiffItem:
    source_id: UUID
    title: str
    url: str
    old_score: float
    new_score: float
    old_status: str
    new_status: str
    flagged: bool
    reason: str


@dataclass(frozen=True)
class ContextChangeResult:
    company_id: UUID
    previous_context_version: int
    new_context_version: int
    summary: str
    rescored_sources: list[SourceScoreDiffItem]
    flagged_count: int
    new_sources_added: int
    recommended_new_sources: list[dict[str, object]]
    llm_provider: str | None = None
    llm_model: str | None = None


class ContextChangeUseCase:
    """Re-scores existing sources on profile/context updates, flags stale ones, recommends new ones."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        fact_repo: ProfileFactRepositoryPort,
        interview_repo: InterviewRepositoryPort,
        source_repo: SourceRepositoryPort,
        llm_router: LLMRouterPort,
        discovery: SourceDiscoveryUseCase | None = None,
    ) -> None:
        self._company_repo = company_repo
        self._fact_repo = fact_repo
        self._interview_repo = interview_repo
        self._source_repo = source_repo
        self._llm = llm_router
        self._discovery = discovery

    async def execute(
        self,
        company_id: UUID,
        *,
        summary: str | None = None,
        industry: str | None = None,
        discover_new: bool = True,
    ) -> ContextChangeResult:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")

        prev_version = company.context_version
        if summary is not None or industry is not None:
            company = await self._company_repo.update_profile_meta(
                company_id,
                summary=summary,
                industry=industry,
                increment_context_version=True,
            )

        facts = await self._fact_repo.list_by_company(company_id)
        turns = await self._interview_repo.list_turns(company_id)
        existing_sources = await self._source_repo.list_by_company(company_id)
        existing_ids = {s.id for s in existing_sources}
        context_block = _build_company_context_block(company, facts, turns)

        diff_items: list[SourceScoreDiffItem] = []
        flagged_count = 0
        llm_provider: str | None = None
        llm_model: str | None = None
        llm_summary = "Context updated; no existing sources to re-score."

        active_sources = [
            s for s in existing_sources if str(s.status) != str(SourceStatus.REJECTED)
        ]
        if active_sources:
            src_lines = [
                (
                    f"- SOURCE_ID: {s.id}\n"
                    f"  Category: {s.category} | Title: {s.title}\n"
                    f"  URL: {s.url}\n"
                    f"  Previous Score: {s.relevance_score:.2f} | Reason: {s.reason_for_inclusion}"
                )
                for s in active_sources[:35]
            ]
            rescore_res = await self._llm.complete_structured(
                task=LLMTask.ANALYZE,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Re-evaluate monitoring sources against the company's updated strategic "
                            "context. Flag sources that no longer fit the updated ICP, product, or market."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"UPDATED COMPANY CONTEXT (v{company.context_version}):\n{context_block}\n\n"
                            "EXISTING SOURCES:\n" + "\n".join(src_lines) + "\n\n"
                            "Score each SOURCE_ID from 0.0 to 1.0 against the updated context. "
                            "Set keep_in_stack=false for sources below 0.40 or no longer relevant."
                        ),
                    },
                ],
                schema=SourceRescoreBatchSchema,
                bypass_cache=True,
            )
            llm_provider = rescore_res.provider
            llm_model = rescore_res.model
            llm_summary = rescore_res.data.summary

            by_id = {str(s.id): s for s in active_sources}
            for item in rescore_res.data.items:
                src = by_id.get(item.source_id.strip())
                if src is None:
                    continue
                old_score = src.relevance_score
                old_status = str(src.status)
                should_flag = (not item.keep_in_stack) or item.new_relevance_score < 0.40
                new_status = (
                    str(SourceStatus.FLAGGED_LOW_RELEVANCE)
                    if should_flag
                    else (str(SourceStatus.APPROVED) if src.approved else old_status)
                )
                new_approved = False if should_flag else src.approved
                await self._source_repo.update_approval_or_status(
                    company_id,
                    src.id,
                    approved=new_approved,
                    status=new_status,
                    relevance_score=item.new_relevance_score,
                )
                if should_flag:
                    flagged_count += 1
                diff_items.append(
                    SourceScoreDiffItem(
                        source_id=src.id,
                        title=src.title,
                        url=src.url,
                        old_score=old_score,
                        new_score=item.new_relevance_score,
                        old_status=old_status,
                        new_status=new_status,
                        flagged=should_flag,
                        reason=item.reason.strip(),
                    )
                )

        new_sources_added = 0
        recommended_new: list[dict[str, object]] = []
        if discover_new and self._discovery is not None:
            try:
                await self._discovery.execute(company_id)
                after_sources = await self._source_repo.list_by_company(company_id)
                for s in after_sources:
                    if s.id not in existing_ids:
                        new_sources_added += 1
                        recommended_new.append(
                            {
                                "source_id": str(s.id),
                                "title": s.title,
                                "url": s.url,
                                "category": str(s.category),
                                "relevance_score": s.relevance_score,
                                "reason": s.reason_for_inclusion,
                            }
                        )
            except (LLMRoutingError, ValidationRuleError):
                pass

        return ContextChangeResult(
            company_id=company_id,
            previous_context_version=prev_version,
            new_context_version=company.context_version,
            summary=llm_summary,
            rescored_sources=diff_items,
            flagged_count=flagged_count,
            new_sources_added=new_sources_added,
            recommended_new_sources=recommended_new,
            llm_provider=llm_provider,
            llm_model=llm_model,
        )
