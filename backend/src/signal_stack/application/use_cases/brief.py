from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from signal_stack.application.schemas.llm_outputs import MondayBriefLLMSchema
from signal_stack.application.use_cases.discovery import _build_company_context_block
from signal_stack.domain.entities import ActionItem, Brief, BriefItem, Signal
from signal_stack.domain.exceptions import EntityNotFoundError, ValidationRuleError
from signal_stack.domain.ports import (
    ActionRepositoryPort,
    BriefRepositoryPort,
    CompanyRepositoryPort,
    InterviewRepositoryPort,
    LLMRouterPort,
    ProfileFactRepositoryPort,
    SignalRepositoryPort,
)
from signal_stack.domain.value_objects import ActionStatus, LLMTask


class GenerateMondayBriefUseCase:
    """Generates a Monday Morning Brief strictly grounded in stored DB signals."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        fact_repo: ProfileFactRepositoryPort,
        interview_repo: InterviewRepositoryPort,
        signal_repo: SignalRepositoryPort,
        brief_repo: BriefRepositoryPort,
        action_repo: ActionRepositoryPort,
        llm_router: LLMRouterPort,
    ) -> None:
        self._company_repo = company_repo
        self._fact_repo = fact_repo
        self._interview_repo = interview_repo
        self._signal_repo = signal_repo
        self._brief_repo = brief_repo
        self._action_repo = action_repo
        self._llm = llm_router

    async def execute(self, company_id: UUID, days_back: int = 14) -> tuple[Brief, list[BriefItem]]:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")

        now = datetime.now(UTC)
        period_start = now - timedelta(days=days_back)
        signals = await self._signal_repo.list_by_company(company_id, limit=40)
        if not signals:
            raise ValidationRuleError(
                "No stored signals exist in the database for this company. "
                "Run source monitoring and snapshot analysis first."
            )

        signals_by_id: dict[str, Signal] = {str(s.id): s for s in signals}
        facts = await self._fact_repo.list_by_company(company_id)
        turns = await self._interview_repo.list_turns(company_id)
        context_block = _build_company_context_block(company, facts, turns)

        signal_lines = [
            (
                f"- SIGNAL_ID: {s.id}\n"
                f"  Category: {s.category} | Impact: {s.impact_type} | Urgency: {s.urgency} | "
                f"Priority: {s.priority_score:.3f} | Verified: {s.verified}\n"
                f"  Source: {s.source_name} ({s.source_url})\n"
                f"  Published: {s.published_at_text} | Discovered: {s.discovered_at.date().isoformat()}\n"
                f"  What Happened (fact): {s.what_happened}\n"
                f"  Evidence Snippet: {s.evidence_snippet}\n"
                f"  Why It Matters (interpretation): {s.interpretation}\n"
                f"  Suggested Action: {s.suggested_action}"
            )
            for s in signals
        ]

        prompt = (
            f"{context_block}\n\n"
            f"STORED SIGNALS ({len(signals)} available, ordered by priority):\n"
            + "\n\n".join(signal_lines)
            + "\n\nGenerate the Executive Monday Morning Brief.\n"
            "STRICT GROUNDING RULES:\n"
            "1. Every single claim, bullet, opportunity, risk, action, and watch item MUST cite an exact SIGNAL_ID from the list above.\n"
            "2. Never invent signals, numbers, competitors, or events not present in STORED SIGNALS.\n"
            "3. If a category (customer_signals, competitor_intelligence, market_intelligence, internal_intelligence, risks_and_threats) has no relevant signals above, return an empty list [] for it — do NOT invent filler.\n"
            "4. executive_summary: up to 5 highest-priority takeaways.\n"
            "5. opportunities: include at least 3 if 3+ qualifying signals exist, each with evidence, impact, next_step, priority.\n"
            "6. recommended_actions: concrete weekly actions with reason and owner."
        )

        llm_res = await self._llm.complete_structured(
            task=LLMTask.BRIEF,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are writing an executive Monday Morning Brief. "
                        "Reference ONLY provided SIGNAL_IDs. Keep evidence separate from interpretation."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            schema=MondayBriefLLMSchema,
        )
        raw = llm_res.data
        brief_id = uuid4()

        referenced_ids: list[str] = []
        brief_items: list[BriefItem] = []

        def _filter_claims(
            section_name: str, items: list[Any]
        ) -> list[dict[str, Any]]:
            kept: list[dict[str, Any]] = []
            for idx, item in enumerate(items):
                sig = signals_by_id.get(item.signal_id.strip())
                if sig is None:
                    continue
                referenced_ids.append(str(sig.id))
                kept.append(
                    {
                        "signal_id": str(sig.id),
                        "claim": item.claim.strip(),
                        "verified": sig.verified,
                        "source_url": sig.source_url,
                        "evidence_snippet": sig.evidence_snippet,
                    }
                )
                brief_items.append(
                    BriefItem(
                        id=uuid4(),
                        brief_id=brief_id,
                        signal_id=sig.id,
                        section=section_name,
                        claim_text=item.claim.strip(),
                        evidence_snippet=sig.evidence_snippet,
                        source_url=sig.source_url,
                        sort_order=idx,
                    )
                )
            return kept

        exec_summary = _filter_claims("executive_summary", raw.executive_summary)
        customer_signals = _filter_claims("customer_signals", raw.customer_signals)
        competitor_intel = _filter_claims("competitor_intelligence", raw.competitor_intelligence)
        market_intel = _filter_claims("market_intelligence", raw.market_intelligence)
        internal_intel = _filter_claims("internal_intelligence", raw.internal_intelligence)
        risks = _filter_claims("risks_and_threats", raw.risks_and_threats)
        watch = _filter_claims("what_to_watch", raw.what_to_watch)

        opportunities: list[dict[str, Any]] = []
        for idx, opp in enumerate(raw.opportunities):
            sig = signals_by_id.get(opp.signal_id.strip())
            if sig is None:
                continue
            referenced_ids.append(str(sig.id))
            opportunities.append(
                {
                    "signal_id": str(sig.id),
                    "title": opp.title.strip(),
                    "evidence": opp.evidence.strip(),
                    "impact": opp.impact.strip(),
                    "next_step": opp.next_step.strip(),
                    "priority": opp.priority,
                    "verified": sig.verified,
                    "source_url": sig.source_url,
                }
            )
            brief_items.append(
                BriefItem(
                    id=uuid4(),
                    brief_id=brief_id,
                    signal_id=sig.id,
                    section="opportunities",
                    claim_text=f"{opp.title.strip()}: {opp.impact.strip()}",
                    evidence_snippet=sig.evidence_snippet,
                    source_url=sig.source_url,
                    sort_order=idx,
                )
            )

        actions_payload: list[dict[str, Any]] = []
        action_entities: list[ActionItem] = []
        for idx, act in enumerate(raw.recommended_actions):
            sig = signals_by_id.get(act.signal_id.strip())
            if sig is None:
                continue
            referenced_ids.append(str(sig.id))
            act_id = uuid4()
            actions_payload.append(
                {
                    "id": str(act_id),
                    "signal_id": str(sig.id),
                    "title": act.title.strip(),
                    "reason": act.reason.strip(),
                    "owner": act.owner.strip(),
                    "status": "open",
                }
            )
            action_entities.append(
                ActionItem(
                    id=act_id,
                    company_id=company_id,
                    brief_id=brief_id,
                    signal_id=sig.id,
                    title=act.title.strip(),
                    reason=act.reason.strip(),
                    owner=act.owner.strip(),
                    status=ActionStatus.OPEN,
                )
            )
            brief_items.append(
                BriefItem(
                    id=uuid4(),
                    brief_id=brief_id,
                    signal_id=sig.id,
                    section="recommended_actions",
                    claim_text=f"{act.title.strip()} ({act.owner.strip()})",
                    evidence_snippet=sig.evidence_snippet,
                    source_url=sig.source_url,
                    sort_order=idx,
                )
            )

        # Build Source Appendix strictly from DB signals referenced in the brief
        seen_appendix: set[str] = set()
        appendix: list[dict[str, Any]] = []
        for sid in referenced_ids:
            if sid in seen_appendix:
                continue
            seen_appendix.add(sid)
            sig = signals_by_id[sid]
            appendix.append(
                {
                    "signal_id": str(sig.id),
                    "source_name": sig.source_name,
                    "source_url": sig.source_url,
                    "published_date": sig.published_at_text,
                    "discovery_date": sig.discovered_at.isoformat(),
                    "evidence_snippet": sig.evidence_snippet,
                    "verified": sig.verified,
                    "source_reliability": sig.scores.source_reliability,
                    "evidence_strength": sig.scores.evidence_strength,
                    "strategic_relevance": sig.scores.strategic_relevance,
                    "priority_score": sig.priority_score,
                }
            )

        def _section_obj(items: list[dict[str, Any]], label: str) -> dict[str, Any]:
            return {
                "items": items,
                "empty_notice": (
                    None
                    if items
                    else f"No meaningful {label} signals were collected in the database during this period."
                ),
            }

        opp_notice = None
        if len(opportunities) < 3:
            opp_notice = (
                f"Only {len(opportunities)} opportunity signal(s) were supported by stored database records; "
                "no additional opportunities were invented."
            )

        sections: dict[str, Any] = {
            "customer_signals": _section_obj(customer_signals, "Customer"),
            "competitor_intelligence": _section_obj(competitor_intel, "Competitor"),
            "market_intelligence": _section_obj(market_intel, "Market"),
            "internal_intelligence": _section_obj(internal_intel, "Internal"),
            "opportunities": {
                "items": opportunities,
                "empty_notice": opp_notice,
            },
            "risks_and_threats": _section_obj(risks, "Risks & Threats"),
            "recommended_actions": _section_obj(actions_payload, "Recommended Actions"),
            "what_to_watch": _section_obj(watch, "What To Watch"),
        }

        brief = Brief(
            id=brief_id,
            company_id=company_id,
            title=raw.title.strip(),
            period_start=period_start,
            period_end=now,
            executive_summary=exec_summary,
            sections=sections,
            source_appendix=appendix,
            llm_provider=llm_res.provider,
            llm_model=llm_res.model,
            created_at=now,
        )
        saved_brief = await self._brief_repo.create_brief(brief, brief_items)
        if action_entities:
            await self._action_repo.create_many(action_entities)
        return saved_brief, brief_items
