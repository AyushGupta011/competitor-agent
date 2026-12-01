from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from signal_stack.application.schemas.llm_outputs import MondayBriefLLMSchema
from signal_stack.application.services.ranking import compute_priority
from signal_stack.application.use_cases.analysis import _is_verified_source_and_evidence
from signal_stack.application.use_cases.brief import GenerateMondayBriefUseCase
from signal_stack.domain.entities import (
    ActionItem,
    Brief,
    BriefItem,
    Company,
    InterviewTurn,
    ProfileFact,
    Signal,
)
from signal_stack.domain.exceptions import ValidationRuleError
from signal_stack.domain.ports import LLMAttemptLog, LLMResult
from signal_stack.domain.value_objects import (
    ActionStatus,
    ImpactType,
    LLMTask,
    PriorityBreakdown,
    SignalScores,
    SourceCategory,
    UrgencyLevel,
)


def test_priority_ranking_weights_and_recency_decay() -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    high_scores = SignalScores(
        source_reliability=0.9,
        evidence_strength=0.9,
        strategic_relevance=0.95,
    )
    p_recent, bd_recent = compute_priority(
        scores=high_scores,
        impact_type=ImpactType.OPPORTUNITY,
        urgency=UrgencyLevel.HIGH,
        reference_time=now - timedelta(days=1),
        now=now,
        max_existing_similarity=0.1,
    )
    p_old, _ = compute_priority(
        scores=high_scores,
        impact_type=ImpactType.OPPORTUNITY,
        urgency=UrgencyLevel.HIGH,
        reference_time=now - timedelta(days=30),
        now=now,
        max_existing_similarity=0.1,
    )
    assert p_recent > p_old
    assert abs(sum(bd_recent.weights.values()) - 1.0) < 1e-6
    assert "strong strategic relevance" in bd_recent.explanation


def test_verified_flag_requires_grounded_snippet_and_non_forum_host() -> None:
    snap_text = (
        "MeetUniversity partner universities in the UK announced faster conditional offer turnaround."
    )
    assert (
        _is_verified_source_and_evidence(
            "https://www.meetuniversity.com/news",
            "partner universities in the UK announced faster conditional offer turnaround",
            snap_text,
        )
        is True
    )
    # Forum chatter stays unverified even if snippet matches
    assert (
        _is_verified_source_and_evidence(
            "https://www.reddit.com/r/studyAbroad/comments/123",
            "partner universities in the UK announced faster conditional offer turnaround",
            snap_text,
        )
        is False
    )
    # Fabricated snippet not present in snapshot text -> unverified
    assert (
        _is_verified_source_and_evidence(
            "https://www.meetuniversity.com/news",
            "Totally invented quote never in snapshot text",
            snap_text,
        )
        is False
    )


async def test_brief_generator_links_every_claim_to_db_signal_and_drops_invented_ids() -> None:
    cid = uuid4()
    now = datetime.now(UTC)
    s1_id = uuid4()
    s2_id = uuid4()
    invented_id = uuid4()

    company = Company(
        id=cid,
        name="MeetUniversity",
        website_url="https://www.meetuniversity.com",
        industry="Study Abroad",
        summary="Study abroad marketplace.",
    )
    bd = PriorityBreakdown(0.25, 0.18, 0.18, 0.1, 0.09, 0.07, {}, "High relevance")
    sig1 = Signal(
        id=s1_id,
        company_id=cid,
        source_id=uuid4(),
        snapshot_id=uuid4(),
        what_happened="Competitor Yocket launched automated SOP review pricing.",
        published_at_text="2026-11-28",
        discovered_at=now,
        source_url="https://yocket.com/blog",
        source_name="Yocket Blog",
        evidence_snippet="Yocket introduced automated SOP review tiers.",
        interpretation="Pressures MeetUniversity's counseling conversion funnel.",
        category=SourceCategory.COMPETITORS,
        impact_type=ImpactType.THREAT,
        urgency=UrgencyLevel.HIGH,
        affected_business_area="Student Conversion",
        verified=True,
        scores=SignalScores(0.85, 0.9, 0.88),
        priority_score=0.87,
        score_breakdown=bd,
        suggested_action="Audit MeetUniversity SOP feedback turnaround.",
        llm_provider="gemini",
        llm_model="gemini/gemini-2.5-flash",
    )
    sig2 = Signal(
        id=s2_id,
        company_id=cid,
        source_id=uuid4(),
        snapshot_id=uuid4(),
        what_happened="Sales log shows 14 students citing scholarship clarity delays.",
        published_at_text="2026-11-29",
        discovered_at=now,
        source_url=f"internal://{cid}/uploads/objections.csv",
        source_name="Internal Objections CSV",
        evidence_snippet="Need scholarship clarity | 14",
        interpretation="Directly impacts student counseling drop-off.",
        category=SourceCategory.INTERNAL,
        impact_type=ImpactType.OPPORTUNITY,
        urgency=UrgencyLevel.HIGH,
        affected_business_area="Counseling Ops",
        verified=True,
        scores=SignalScores(0.95, 0.95, 0.92),
        priority_score=0.91,
        score_breakdown=bd,
        suggested_action="Publish transparent scholarship eligibility checklist.",
        llm_provider="gemini",
        llm_model="gemini/gemini-2.5-flash",
    )

    class _FakeCompanyRepo:
        async def create_or_get(self, n: str, w: str) -> tuple[Company, bool]:
            return company, False

        async def get_by_id(self, company_id: UUID) -> Company | None:
            return company if company_id == cid else None

        async def list_all(self) -> list[Company]:
            return [company]

        async def update_profile_meta(self, *a: object, **kw: object) -> Company:
            return company

    class _FakeFactRepo:
        async def list_by_company(self, company_id: UUID) -> list[ProfileFact]:
            return []

        async def replace_auto_facts(self, *a: object, **kw: object) -> list[ProfileFact]:
            return []

        async def create_fact(self, f: ProfileFact) -> ProfileFact:
            return f

        async def update_fact(self, *a: object, **kw: object) -> ProfileFact | None:
            return None

        async def delete_fact(self, *a: object) -> bool:
            return True

    class _FakeInterviewRepo:
        async def list_turns(self, company_id: UUID) -> list[InterviewTurn]:
            return []

        async def create_turn(self, t: InterviewTurn) -> InterviewTurn:
            return t

        async def get_turn(self, *a: object) -> InterviewTurn | None:
            return None

        async def update_turn_answer(self, *a: object, **kw: object) -> InterviewTurn | None:
            return None

    class _FakeSignalRepo:
        def __init__(self, items: list[Signal]) -> None:
            self.items = items

        async def list_by_company(self, *a: object, **kw: object) -> list[Signal]:
            return self.items

        async def get_by_ids(self, *a: object) -> list[Signal]:
            return self.items

        async def exists_by_fingerprint(self, *a: object) -> bool:
            return False

        async def max_similarity(self, *a: object) -> float:
            return 0.0

        async def create_signal(self, s: Signal) -> Signal:
            return s

    class _FakeBriefRepo:
        def __init__(self) -> None:
            self.saved_items: list[BriefItem] = []

        async def create_brief(self, brief: Brief, items: list[BriefItem]) -> Brief:
            self.saved_items = items
            return brief

        async def list_by_company(self, *a: object, **kw: object) -> list[Brief]:
            return []

        async def get_by_id(self, *a: object) -> tuple[Brief, list[BriefItem]] | None:
            return None

    class _FakeActionRepo:
        def __init__(self) -> None:
            self.actions: list[ActionItem] = []

        async def create_many(self, actions: list[ActionItem]) -> list[ActionItem]:
            self.actions = actions
            return actions

        async def list_by_company(self, *a: object, **kw: object) -> list[ActionItem]:
            return self.actions

        async def update_action(self, *a: object, **kw: object) -> ActionItem | None:
            return None

    class _FakeLLM:
        async def complete_structured(
            self,
            task: LLMTask,
            messages: list[dict[str, str]],
            schema: type[MondayBriefLLMSchema],
            bypass_cache: bool = False,
        ) -> LLMResult[MondayBriefLLMSchema]:
            data = schema.model_validate(
                {
                    "title": "Monday Morning Brief - Dec 1, 2026",
                    "executive_summary": [
                        {"signal_id": str(s2_id), "claim": "14 lost-lead objections cite scholarship clarity."},
                        {"signal_id": str(invented_id), "claim": "Hallucinated claim referencing non-existent ID."},
                    ],
                    "customer_signals": [],
                    "competitor_intelligence": [
                        {"signal_id": str(s1_id), "claim": "Yocket added automated SOP review tiers."}
                    ],
                    "market_intelligence": [],
                    "internal_intelligence": [
                        {"signal_id": str(s2_id), "claim": "Scholarship clarity is top recurring sales objection."}
                    ],
                    "opportunities": [
                        {
                            "signal_id": str(s2_id),
                            "title": "Publish Scholarship Eligibility Checklist",
                            "evidence": "14 student logs cited scholarship delays",
                            "impact": "Improves counseling conversion",
                            "next_step": "Ship checklist on landing flow",
                            "priority": "high",
                        }
                    ],
                    "risks_and_threats": [
                        {"signal_id": str(s1_id), "claim": "Yocket automated SOP tier may draw early applicants."}
                    ],
                    "recommended_actions": [
                        {
                            "signal_id": str(s2_id),
                            "title": "Add scholarship clarity FAQ to onboarding",
                            "reason": "Addresses 14 logged objections",
                            "owner": "Head of Growth",
                        }
                    ],
                    "what_to_watch": [],
                }
            )
            return LLMResult(
                data=data,
                provider="gemini",
                model="gemini/gemini-2.5-pro",
                cached=False,
                attempts=[LLMAttemptLog("gemini", "gemini/gemini-2.5-pro", "success", 20)],
            )

    brief_repo = _FakeBriefRepo()
    action_repo = _FakeActionRepo()
    uc = GenerateMondayBriefUseCase(
        company_repo=_FakeCompanyRepo(),
        fact_repo=_FakeFactRepo(),
        interview_repo=_FakeInterviewRepo(),
        signal_repo=_FakeSignalRepo([sig1, sig2]),
        brief_repo=brief_repo,
        action_repo=action_repo,
        llm_router=_FakeLLM(),
    )

    brief, items = await uc.execute(cid)
    valid_ids = {s1_id, s2_id}

    # Every saved BriefItem must link to an actual DB signal ID; invented ID must be stripped
    assert all(it.signal_id in valid_ids for it in items)
    assert len(brief.executive_summary) == 1
    assert brief.executive_summary[0]["signal_id"] == str(s2_id)
    assert brief.sections["customer_signals"]["empty_notice"] is not None
    assert "Only 1 opportunity" in brief.sections["opportunities"]["empty_notice"]
    assert len(brief.source_appendix) == 2
    assert len(action_repo.actions) == 1
    assert action_repo.actions[0].status == ActionStatus.OPEN

    # Empty signals -> must refuse to invent a brief
    uc_empty = GenerateMondayBriefUseCase(
        company_repo=_FakeCompanyRepo(),
        fact_repo=_FakeFactRepo(),
        interview_repo=_FakeInterviewRepo(),
        signal_repo=_FakeSignalRepo([]),
        brief_repo=brief_repo,
        action_repo=action_repo,
        llm_router=_FakeLLM(),
    )
    with pytest.raises(ValidationRuleError):
        await uc_empty.execute(cid)
