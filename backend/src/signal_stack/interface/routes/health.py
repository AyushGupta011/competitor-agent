from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from signal_stack.application.schemas.llm_outputs import HealthProbeSchema
from signal_stack.domain.exceptions import LLMBadRequestError, LLMRoutingError
from signal_stack.domain.value_objects import LLMTask
from signal_stack.infrastructure.config import get_settings
from signal_stack.infrastructure.db.session import get_db_session
from signal_stack.infrastructure.llm.config_loader import load_llm_chains_config
from signal_stack.infrastructure.llm.router import LiteLLMRouter
from signal_stack.interface.deps import get_llm_router

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check(session: AsyncSession = Depends(get_db_session)) -> dict[str, object]:
    db_ok = False
    pgvector_ok = False
    try:
        await session.execute(text("SELECT 1"))
        db_ok = True
        ext = (
            await session.execute(
                text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
            )
        ).scalar_one_or_none()
        pgvector_ok = ext is not None
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database health check failed: {exc}") from exc

    settings = get_settings()
    chains = load_llm_chains_config(settings.llm_config_path)
    configured_providers = [
        name
        for name, cfg in chains.providers.items()
        if bool(
            str(getattr(settings, cfg.env_key.lower(), "") or os.getenv(cfg.env_key, "")).strip()
        )
    ]

    return {
        "status": "ok" if (db_ok and pgvector_ok) else "degraded",
        "database": db_ok,
        "pgvector": pgvector_ok,
        "configured_llm_providers": configured_providers,
    }


@router.post("/api/llm/probe")
async def llm_probe(
    task: LLMTask = LLMTask.EXTRACT,
    llm_router: LiteLLMRouter = Depends(get_llm_router),
) -> dict[str, object]:
    """Run a minimal structured-output check against the configured LLM router."""
    try:
        result = await llm_router.complete_structured(
            task=task,
            messages=[
                {
                    "role": "user",
                    "content": 'Return JSON with status="ok" and echo="signal-stack-ready".',
                }
            ],
            schema=HealthProbeSchema,
        )
        return {
            "data": result.data.model_dump(),
            "provider": result.provider,
            "model": result.model,
            "cached": result.cached,
            "attempts": [a.__dict__ for a in result.attempts],
        }
    except (LLMBadRequestError, LLMRoutingError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
