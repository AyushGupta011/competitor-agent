from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

from signal_stack.application.schemas.llm_outputs import NextInterviewQuestionSchema
from signal_stack.domain.entities import InterviewTurn
from signal_stack.domain.exceptions import EntityNotFoundError, ValidationRuleError
from signal_stack.domain.ports import (
    CompanyRepositoryPort,
    InterviewRepositoryPort,
    LLMRouterPort,
    ProfileFactRepositoryPort,
)
from signal_stack.domain.value_objects import LLMTask

TOTAL_INTERVIEW_QUESTIONS = 10


@dataclass(frozen=True)
class InterviewState:
    company_id: UUID
    turns: list[InterviewTurn]
    answered_count: int
    skipped_count: int
    total_target: int
    completed: bool
    pending_turn: InterviewTurn | None


class AdaptiveInterviewUseCase:
    """Runs an adaptive 10-question interview tailored to company profile & prior answers."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        fact_repo: ProfileFactRepositoryPort,
        interview_repo: InterviewRepositoryPort,
        llm_router: LLMRouterPort,
    ) -> None:
        self._company_repo = company_repo
        self._fact_repo = fact_repo
        self._interview_repo = interview_repo
        self._llm = llm_router

    @staticmethod
    def _build_state(company_id: UUID, turns: list[InterviewTurn]) -> InterviewState:
        answered = sum(1 for t in turns if t.answer is not None and not t.skipped)
        skipped = sum(1 for t in turns if t.skipped)
        pending = next((t for t in turns if t.answer is None and not t.skipped), None)
        completed = len(turns) >= TOTAL_INTERVIEW_QUESTIONS and pending is None
        return InterviewState(
            company_id=company_id,
            turns=turns,
            answered_count=answered,
            skipped_count=skipped,
            total_target=TOTAL_INTERVIEW_QUESTIONS,
            completed=completed,
            pending_turn=pending,
        )

    async def get_state(self, company_id: UUID) -> InterviewState:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")
        turns = await self._interview_repo.list_turns(company_id)
        return self._build_state(company_id, turns)

    async def generate_next_question(self, company_id: UUID) -> tuple[InterviewState, str | None, str | None]:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")

        turns = await self._interview_repo.list_turns(company_id)
        state = self._build_state(company_id, turns)

        if state.pending_turn is not None:
            return state, None, None
        if state.completed:
            return state, None, None

        facts = await self._fact_repo.list_by_company(company_id)
        next_number = len(turns) + 1

        verified_lines = [
            f"- [{f.key}] {f.fact_text} (source: {f.source_url})"
            for f in facts
            if str(f.fact_type) == "verified"
        ]
        assumption_lines = [
            f"- [{f.key}] {f.fact_text}"
            for f in facts
            if str(f.fact_type) != "verified"
        ]
        history_lines = []
        for t in turns:
            status = "SKIPPED (confidential/declined)" if t.skipped else f"ANSWER: {t.answer}"
            history_lines.append(f"Turn {t.turn_number}: Q: {t.question}\n{status}")

        prompt = (
            f"Company: {company.name} ({company.website_url})\n"
            f"Industry: {company.industry or 'unknown'}\n"
            f"Summary: {company.summary or 'Not yet researched'}\n\n"
            "Verified Facts:\n"
            + ("\n".join(verified_lines) if verified_lines else "(none yet)")
            + "\n\nUnverified Assumptions:\n"
            + ("\n".join(assumption_lines) if assumption_lines else "(none yet)")
            + "\n\nPrevious Interview Turns:\n"
            + ("\n\n".join(history_lines) if history_lines else "(none yet)")
            + f"\n\nGenerate Question {next_number} of {TOTAL_INTERVIEW_QUESTIONS}.\n"
            "Requirements:\n"
            "1. Tailor the question specifically to this company, its industry, and gaps in the profile.\n"
            "2. Never repeat a question or topic already answered or skipped above.\n"
            "3. If a previous answer warrants a deeper follow-up (e.g., named a competitor segment, "
            "pricing friction, or buyer persona), ask a follow-up and set follow_up_of_turn_number "
            "to that turn's integer number.\n"
            "4. Focus across the 10-turn arc on: core ICP/customers, how they buy/churn, direct & "
            "indirect competitors/substitutes, distribution/channels, pricing/unit economics, "
            "biggest strategic risks, and what weekly external signals would change founder decisions."
        )

        llm_res = await self._llm.complete_structured(
            task=LLMTask.ANALYZE,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are conducting a sharp, company-specific founder discovery interview "
                        "to configure an intelligence monitoring stack. Ask one focused question at a time."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            schema=NextInterviewQuestionSchema,
            bypass_cache=True,
        )

        follow_up_id: UUID | None = None
        if llm_res.data.follow_up_of_turn_number is not None:
            ref_turn = next(
                (t for t in turns if t.turn_number == llm_res.data.follow_up_of_turn_number),
                None,
            )
            if ref_turn is not None:
                follow_up_id = ref_turn.id

        created = await self._interview_repo.create_turn(
            InterviewTurn(
                id=uuid4(),
                company_id=company_id,
                turn_number=next_number,
                question=llm_res.data.question.strip(),
                rationale=llm_res.data.rationale.strip(),
                follow_up_of=follow_up_id,
                editable=True,
            )
        )
        updated_turns = [*turns, created]
        return self._build_state(company_id, updated_turns), llm_res.provider, llm_res.model

    async def submit_answer(
        self,
        company_id: UUID,
        turn_id: UUID,
        *,
        answer: str | None = None,
        skip: bool = False,
    ) -> InterviewState:
        turn = await self._interview_repo.get_turn(company_id, turn_id)
        if turn is None:
            raise EntityNotFoundError(f"InterviewTurn {turn_id} not found")
        if not skip and not (answer and answer.strip()):
            raise ValidationRuleError("Provide a non-empty answer or set skip=true.")

        await self._interview_repo.update_turn_answer(
            company_id,
            turn_id,
            answer=None if skip else answer.strip() if answer else None,
            skipped=skip,
        )
        turns = await self._interview_repo.list_turns(company_id)
        return self._build_state(company_id, turns)
