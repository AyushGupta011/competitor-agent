from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from signal_stack.domain.ports import LLMCachePort
from signal_stack.infrastructure.db.models import LLMCacheModel


class InMemoryLLMCache(LLMCachePort):
    """Process-local TTL cache for tests or DB-less runs."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[datetime, dict[str, Any]]] = {}

    async def get(self, prompt_hash: str) -> dict[str, Any] | None:
        entry = self._store.get(prompt_hash)
        if entry is None:
            return None
        expires_at, payload = entry
        if datetime.now(UTC) >= expires_at:
            self._store.pop(prompt_hash, None)
            return None
        return payload

    async def set(
        self,
        prompt_hash: str,
        task: str,
        provider: str,
        model: str,
        payload_json: dict[str, Any],
        ttl_seconds: int,
    ) -> None:
        expires_at = datetime.now(UTC) + timedelta(seconds=ttl_seconds)
        self._store[prompt_hash] = (
            expires_at,
            {
                "task": task,
                "provider": provider,
                "model": model,
                "data": payload_json,
            },
        )


class PostgresLLMCache(LLMCachePort):
    """PostgreSQL-backed prompt-hash cache."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get(self, prompt_hash: str) -> dict[str, Any] | None:
        async with self._session_factory() as session:
            stmt = select(LLMCacheModel).where(LLMCacheModel.prompt_hash == prompt_hash)
            row = (await session.execute(stmt)).scalar_one_or_none()
            if row is None:
                return None
            if row.expires_at <= datetime.now(UTC):
                return None
            return {
                "task": row.task,
                "provider": row.provider,
                "model": row.model,
                "data": row.payload_json,
            }

    async def set(
        self,
        prompt_hash: str,
        task: str,
        provider: str,
        model: str,
        payload_json: dict[str, Any],
        ttl_seconds: int,
    ) -> None:
        expires_at = datetime.now(UTC) + timedelta(seconds=ttl_seconds)
        async with self._session_factory() as session:
            stmt = pg_insert(LLMCacheModel).values(
                prompt_hash=prompt_hash,
                task=task,
                provider=provider,
                model=model,
                payload_json=payload_json,
                expires_at=expires_at,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=[LLMCacheModel.prompt_hash],
                set_={
                    "provider": provider,
                    "model": model,
                    "payload_json": payload_json,
                    "expires_at": expires_at,
                },
            )
            await session.execute(stmt)
            await session.commit()
