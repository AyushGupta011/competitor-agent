from __future__ import annotations

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from signal_stack.application.schemas.llm_outputs import HealthProbeSchema
from signal_stack.domain.value_objects import LLMTask
from signal_stack.infrastructure.db.session import create_engine_and_sessionmaker
from signal_stack.infrastructure.llm.cache import PostgresLLMCache
from signal_stack.infrastructure.llm.config_loader import (
    CircuitBreakerSettings,
    LLMChainsConfig,
    ModelChainEntry,
    ProviderConfig,
    TaskChainConfig,
)
from signal_stack.infrastructure.llm.router import LiteLLMRouter
from signal_stack.interface.main import app


async def _check_db_or_skip() -> tuple[object, object]:
    engine, session_factory = create_engine_and_sessionmaker()
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return engine, session_factory
    except (OSError, SQLAlchemyError):
        await engine.dispose()
        pytest.skip("PostgreSQL not reachable")


async def test_health_endpoint_and_tables() -> None:
    engine, _ = await _check_db_or_skip()
    try:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT tablename FROM pg_tables "
                        "WHERE schemaname = 'public' ORDER BY tablename"
                    )
                )
            ).scalars().all()

        expected_tables = {
            "actions",
            "alembic_version",
            "audit_reports",
            "brief_items",
            "briefs",
            "companies",
            "interview_turns",
            "job_runs",
            "jobs",
            "llm_cache",
            "profile_facts",
            "signals",
            "snapshots",
            "sources",
        }
        assert expected_tables.issubset(set(rows))

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["database"] is True
        assert body["pgvector"] is True
    finally:
        await engine.dispose()


async def test_postgres_llm_cache_roundtrip() -> None:
    engine, session_factory = await _check_db_or_skip()
    try:
        config = LLMChainsConfig(
            providers={
                "gemini": ProviderConfig(
                    env_key="GEMINI_API_KEY",
                    rpm=60,
                    burst=5,
                    timeout_seconds=5,
                    circuit_breaker=CircuitBreakerSettings(),
                )
            },
            tasks={
                "extract": TaskChainConfig(
                    models=[ModelChainEntry(provider="gemini", model="gemini/gemini-2.5-flash-lite")]
                )
            },
        )
        calls = 0

        async def fake_completion(**kwargs: object) -> str:
            nonlocal calls
            calls += 1
            return '{"status": "ok", "echo": "pg-cached"}'

        cache = PostgresLLMCache(session_factory)
        router = LiteLLMRouter(
            config=config,
            cache=cache,
            cache_enabled=True,
            env_getter=lambda _: "dummy-key",
            completion_fn=fake_completion,
        )

        msg = [{"role": "user", "content": "integration-cache-check-v1"}]
        res1 = await router.complete_structured(
            task=LLMTask.EXTRACT, messages=msg, schema=HealthProbeSchema, bypass_cache=True
        )
        res2 = await router.complete_structured(
            task=LLMTask.EXTRACT, messages=msg, schema=HealthProbeSchema, bypass_cache=False
        )

        assert calls == 1
        assert res1.cached is False
        assert res2.cached is True
        assert res2.data.echo == "pg-cached"
    finally:
        await engine.dispose()
