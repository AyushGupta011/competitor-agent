from __future__ import annotations

from uuid import UUID, uuid4

from signal_stack.application.schemas.llm_outputs import NextInterviewQuestionSchema
from signal_stack.application.use_cases.interview import AdaptiveInterviewUseCase
from signal_stack.domain.entities import Company, InterviewTurn, ProfileFact
from signal_stack.domain.ports import LLMAttemptLog, LLMResult
from signal_stack.domain.value_objects import FactType, LLMTask


class _MemCompanyRepo:
    def __init__(self, companies: dict[UUID, Company]) -> None:
        self.companies = companies

    async def create_or_get(self, name: str, website_url: str) -> tuple[Company, bool]:
        raise NotImplementedError

    async def get_by_id(self, company_id: UUID) -> Company | None:
        return self.companies.get(company_id)

    async def list_all(self) -> list[Company]:
        return list(self.companies.values())

    async def update_profile_meta(self, company_id: UUID, **kwargs: object) -> Company:
        return self.companies[company_id]


class _MemFactRepo:
    def __init__(self, facts: dict[UUID, list[ProfileFact]]) -> None:
        self.facts = facts

    async def list_by_company(self, company_id: UUID) -> list[ProfileFact]:
        return self.facts.get(company_id, [])

    async def replace_auto_facts(
        self, company_id: UUID, facts: list[ProfileFact]
    ) -> list[ProfileFact]:
        self.facts[company_id] = facts
        return facts

    async def create_fact(self, fact: ProfileFact) -> ProfileFact:
        return fact

    async def update_fact(self, *args: object, **kwargs: object) -> ProfileFact | None:
        return None

    async def delete_fact(self, *args: object) -> bool:
        return True


class _MemInterviewRepo:
    def __init__(self) -> None:
        self.turns: dict[UUID, list[InterviewTurn]] = {}

    async def list_turns(self, company_id: UUID) -> list[InterviewTurn]:
        return list(self.turns.get(company_id, []))

    async def create_turn(self, turn: InterviewTurn) -> InterviewTurn:
        self.turns.setdefault(turn.company_id, []).append(turn)
        return turn

    async def get_turn(self, company_id: UUID, turn_id: UUID) -> InterviewTurn | None:
        return next((t for t in self.turns.get(company_id, []) if t.id == turn_id), None)

    async def update_turn_answer(
        self,
        company_id: UUID,
        turn_id: UUID,
        *,
        answer: str | None,
        skipped: bool,
    ) -> InterviewTurn | None:
        turn = await self.get_turn(company_id, turn_id)
        if turn is None:
            return None
        turn.answer = answer
        turn.skipped = skipped
        return turn


async def test_interview_differs_by_company_and_caps_at_10_turns() -> None:
    mu_id = uuid4()
    linear_id = uuid4()
    companies = {
        mu_id: Company(
            id=mu_id,
            name="MeetUniversity",
            website_url="https://www.meetuniversity.com",
            industry="International Higher Education",
            summary="Study abroad discovery and student counseling marketplace.",
        ),
        linear_id: Company(
            id=linear_id,
            name="Linear",
            website_url="https://linear.app",
            industry="B2B Developer Tools",
            summary="Issue tracking and product planning tool for software teams.",
        ),
    }
    facts = {
        mu_id: [
            ProfileFact(
                id=uuid4(),
                company_id=mu_id,
                key="customers",
                fact_text="Prospective international students and partner universities.",
                fact_type=FactType.VERIFIED,
                source_url="https://www.meetuniversity.com/",
            )
        ],
        linear_id: [
            ProfileFact(
                id=uuid4(),
                company_id=linear_id,
                key="customers",
                fact_text="Software engineering and product teams.",
                fact_type=FactType.VERIFIED,
                source_url="https://linear.app/",
            )
        ],
    }

    class _ContextAwareLLM:
        async def complete_structured(
            self,
            task: LLMTask,
            messages: list[dict[str, str]],
            schema: type[NextInterviewQuestionSchema],
            bypass_cache: bool = False,
        ) -> LLMResult[NextInterviewQuestionSchema]:
            user_prompt = messages[-1]["content"]
            if "MeetUniversity" in user_prompt:
                q = "Which destination countries drive most of MeetUniversity's student inquiries?"
                follow = 1 if "Turn 1:" in user_prompt and "Turn 2:" not in user_prompt else None
            else:
                q = "Which engineering workflow triggers teams to switch from Jira to Linear?"
                follow = None
            return LLMResult(
                data=schema.model_validate(
                    {
                        "question": f"{q} (prompt_len={len(user_prompt)})",
                        "rationale": "Tailored to company industry and profile facts.",
                        "follow_up_of_turn_number": follow,
                    }
                ),
                provider="groq",
                model="groq/llama-3.3-70b-versatile",
                cached=False,
                attempts=[LLMAttemptLog("groq", "groq/llama-3.3-70b-versatile", "success", 10)],
            )

    uc = AdaptiveInterviewUseCase(
        company_repo=_MemCompanyRepo(companies),
        fact_repo=_MemFactRepo(facts),
        interview_repo=_MemInterviewRepo(),
        llm_router=_ContextAwareLLM(),
    )

    # First question differs between MeetUniversity and Linear
    mu_s1, _, _ = await uc.generate_next_question(mu_id)
    lin_s1, _, _ = await uc.generate_next_question(linear_id)
    assert mu_s1.pending_turn is not None
    assert lin_s1.pending_turn is not None
    assert "destination countries" in mu_s1.pending_turn.question
    assert "Jira to Linear" in lin_s1.pending_turn.question

    # Complete all 10 turns for MeetUniversity (including 1 skip, 1 follow-up, 1 later edit)
    first_turn_id = mu_s1.pending_turn.id
    state = mu_s1
    for i in range(1, 11):
        pending = state.pending_turn
        assert pending is not None
        if i == 2:
            assert pending.follow_up_of == first_turn_id
        state = await uc.submit_answer(
            mu_id,
            pending.id,
            answer=None if i == 3 else f"Answer for turn {i}",
            skip=(i == 3),
        )
        if i < 10:
            state, _, _ = await uc.generate_next_question(mu_id)

    assert state.completed is True
    assert state.answered_count == 9
    assert state.skipped_count == 1
    assert len(state.turns) == 10

    # Calling next after 10 turns does not create an 11th turn
    state_after, _, _ = await uc.generate_next_question(mu_id)
    assert len(state_after.turns) == 10

    # Editing an earlier answer works
    edited = await uc.submit_answer(
        mu_id, first_turn_id, answer="Edited: UK, Canada, and Australia", skip=False
    )
    assert edited.turns[0].answer == "Edited: UK, Canada, and Australia"
