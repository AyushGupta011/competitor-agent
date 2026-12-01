from __future__ import annotations

from uuid import UUID, uuid4

from signal_stack.domain.entities import Company, ProfileFact
from signal_stack.domain.exceptions import EntityNotFoundError, ValidationRuleError
from signal_stack.domain.ports import CompanyRepositoryPort, ProfileFactRepositoryPort
from signal_stack.domain.value_objects import FactType


class CompanyProfileUseCase:
    """Reads and updates company profile metadata and verified/assumption facts."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        fact_repo: ProfileFactRepositoryPort,
    ) -> None:
        self._company_repo = company_repo
        self._fact_repo = fact_repo

    async def get_profile(self, company_id: UUID) -> tuple[Company, list[ProfileFact]]:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")
        facts = await self._fact_repo.list_by_company(company_id)
        return company, facts

    async def update_company_meta(
        self,
        company_id: UUID,
        *,
        name: str | None = None,
        summary: str | None = None,
        industry: str | None = None,
    ) -> Company:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")
        return await self._company_repo.update_profile_meta(
            company_id,
            name=name,
            summary=summary,
            industry=industry,
            increment_context_version=True,
        )

    async def add_fact(
        self,
        company_id: UUID,
        *,
        key: str,
        fact_text: str,
        fact_type: FactType,
        source_url: str | None = None,
        evidence_snippet: str | None = None,
    ) -> ProfileFact:
        company = await self._company_repo.get_by_id(company_id)
        if company is None:
            raise EntityNotFoundError(f"Company {company_id} not found")
        if fact_type == FactType.VERIFIED and not (source_url and source_url.strip()):
            raise ValidationRuleError("Verified facts must include a source_url.")
        fact = ProfileFact(
            id=uuid4(),
            company_id=company_id,
            key=key.strip(),
            fact_text=fact_text.strip(),
            fact_type=fact_type,
            source_url=source_url.strip() if source_url else None,
            evidence_snippet=evidence_snippet.strip() if evidence_snippet else None,
            editable=True,
        )
        created = await self._fact_repo.create_fact(fact)
        await self._company_repo.update_profile_meta(company_id, increment_context_version=True)
        return created

    async def update_fact(
        self,
        company_id: UUID,
        fact_id: UUID,
        *,
        key: str | None = None,
        fact_text: str | None = None,
        fact_type: FactType | None = None,
        source_url: str | None = None,
        evidence_snippet: str | None = None,
    ) -> ProfileFact:
        if fact_type == FactType.VERIFIED and source_url is not None and not source_url.strip():
            raise ValidationRuleError("Verified facts must include a source_url.")
        updated = await self._fact_repo.update_fact(
            company_id,
            fact_id,
            key=key,
            fact_text=fact_text,
            fact_type=str(fact_type) if fact_type else None,
            source_url=source_url,
            evidence_snippet=evidence_snippet,
        )
        if updated is None:
            raise EntityNotFoundError(f"ProfileFact {fact_id} not found")
        await self._company_repo.update_profile_meta(company_id, increment_context_version=True)
        return updated

    async def delete_fact(self, company_id: UUID, fact_id: UUID) -> None:
        deleted = await self._fact_repo.delete_fact(company_id, fact_id)
        if not deleted:
            raise EntityNotFoundError(f"ProfileFact {fact_id} not found")
        await self._company_repo.update_profile_meta(company_id, increment_context_version=True)
